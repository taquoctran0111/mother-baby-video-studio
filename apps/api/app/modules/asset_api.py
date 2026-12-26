from typing import Annotated, Any
from uuid import UUID

from celery.exceptions import CeleryError
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from kombu.exceptions import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import AiJob, Asset, ProviderUsageRecord, SubtitleTrack, User
from app.modules.asset_schemas import AssetJobInput, AssetReviewInput, SubtitleTrackInput
from app.modules.asset_service import AssetService
from app.modules.auth import current_user
from app.modules.channels import require_channel_role
from app.providers.storage import LocalStorageProvider
from app.workers.asset_tasks import run_asset_job

router = APIRouter(
    prefix="/api/v1/channels/{channel_id}/projects/{project_id}/assets",
    tags=["assets"],
)
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]


async def get_service(channel_id: UUID, session: Session, user: CurrentUser) -> AssetService:
    context = await require_channel_role(session, user.id, channel_id, "viewer")
    return AssetService(session, user, context)


Service = Annotated[AssetService, Depends(get_service)]


def asset_json(asset: Asset) -> dict[str, Any]:
    return {
        "id": str(asset.id),
        "channelId": str(asset.channel_id),
        "projectId": str(asset.project_id),
        "sceneId": str(asset.scene_id) if asset.scene_id else None,
        "type": asset.type,
        "mime": asset.mime,
        "sizeBytes": asset.size_bytes,
        "width": asset.width,
        "height": asset.height,
        "checksumSha256": asset.checksum_sha256,
        "durationMs": asset.duration_ms,
        "provider": asset.provider,
        "prompt": asset.prompt,
        "status": asset.status,
        "reusable": asset.reusable,
        "licenseNote": asset.license_note,
        "createdAt": asset.created_at.isoformat(),
    }


def job_json(job: AiJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "type": job.type,
        "status": job.status,
        "attempt": job.attempt,
        "maxAttempts": job.max_attempts,
        "input": job.input,
        "output": job.output,
        "errorMessage": job.error_message,
        "createdAt": job.created_at.isoformat(),
    }


def usage_json(record: ProviderUsageRecord) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "provider": record.provider,
        "model": record.model,
        "kind": record.kind,
        "status": record.status,
        "units": record.units,
        "costAmount": str(record.cost_amount) if record.cost_amount is not None else None,
        "currency": record.currency,
        "pricingSnapshot": record.pricing_snapshot,
        "requestId": record.request_id,
        "errorMessage": record.error_message,
        "createdAt": record.created_at.isoformat(),
        "finishedAt": record.finished_at.isoformat() if record.finished_at else None,
    }


def subtitle_json(track: SubtitleTrack) -> dict[str, Any]:
    return {
        "id": str(track.id),
        "audioAssetId": str(track.audio_asset_id),
        "language": track.language,
        "cues": track.cues,
        "source": track.source,
        "updatedAt": track.updated_at.isoformat(),
    }


async def _queue_job(
    project_id: UUID,
    kind: str,
    data: AssetJobInput,
    service: AssetService,
    idempotency_key: str | None,
) -> dict[str, str]:
    job = await service.create_job(project_id, kind, data, idempotency_key)
    if job.celery_task_id is None and job.status == "queued":
        try:
            task = run_asset_job.delay(str(job.id))
        except (CeleryError, OperationalError) as exc:
            job.status = "failed"
            job.error_message = "Could not enqueue asset job in Celery"
            await service.session.commit()
            raise HTTPException(status_code=503, detail="Asset job queue is unavailable") from exc
        job.celery_task_id = task.id
        await service.session.commit()
    return {"jobId": str(job.id), "status": job.status}


@router.get("")
async def list_assets(project_id: UUID, service: Service) -> list[dict[str, Any]]:
    return [asset_json(asset) for asset in await service.assets(project_id)]


@router.get("/jobs")
async def list_asset_jobs(project_id: UUID, service: Service) -> list[dict[str, Any]]:
    return [job_json(job) for job in await service.jobs(project_id)]


@router.post("/upload", status_code=201)
async def upload_asset(
    project_id: UUID,
    request: Request,
    service: Service,
    scene_id: UUID | None = None,
    license_note: Annotated[
        str, Header(alias="X-Asset-License", min_length=5, max_length=1000)
    ] = "",
    reusable: bool = False,
) -> dict[str, Any]:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > settings.asset_max_bytes:
                raise HTTPException(status_code=413, detail="Asset exceeds the upload size limit")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header") from exc
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > settings.asset_max_bytes:
            raise HTTPException(status_code=413, detail="Asset exceeds the upload size limit")
        content.extend(chunk)
    mime = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    try:
        asset = await service.upload(
            project_id, scene_id, bytes(content), mime, license_note, reusable
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return asset_json(asset)


@router.post("/jobs/image", status_code=202)
async def generate_image(
    project_id: UUID,
    data: AssetJobInput,
    service: Service,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, str]:
    return await _queue_job(project_id, "image", data, service, idempotency_key)


@router.post("/jobs/voice", status_code=202)
async def generate_voice(
    project_id: UUID,
    data: AssetJobInput,
    service: Service,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, str]:
    return await _queue_job(project_id, "tts", data, service, idempotency_key)


@router.post("/jobs/{job_id}/retry", status_code=202)
async def retry_asset_job(project_id: UUID, job_id: UUID, service: Service) -> dict[str, str]:
    job = await service.retry_job(project_id, job_id)
    try:
        task = run_asset_job.delay(str(job.id))
    except (CeleryError, OperationalError) as exc:
        job.status = "failed"
        job.error_message = "Could not enqueue asset retry in Celery"
        await service.session.commit()
        raise HTTPException(status_code=503, detail="Asset job queue is unavailable") from exc
    job.celery_task_id = task.id
    await service.session.commit()
    return {"jobId": str(job.id), "status": job.status}


@router.get("/usage")
async def list_usage(project_id: UUID, service: Service) -> list[dict[str, Any]]:
    return [usage_json(record) for record in await service.usage(project_id)]


@router.get("/subtitles")
async def list_subtitles(project_id: UUID, service: Service) -> list[dict[str, Any]]:
    return [subtitle_json(track) for track in await service.subtitle_tracks(project_id)]


@router.put("/audio/{audio_asset_id}/subtitles")
async def save_subtitles(
    project_id: UUID,
    audio_asset_id: UUID,
    data: SubtitleTrackInput,
    service: Service,
) -> dict[str, Any]:
    return subtitle_json(await service.save_subtitles(project_id, audio_asset_id, data))


@router.get("/{asset_id}/file")
async def get_asset_file(project_id: UUID, asset_id: UUID, service: Service) -> Response:
    asset = await service.asset(project_id, asset_id)
    storage = LocalStorageProvider(settings.asset_storage_path, settings.asset_max_bytes)
    try:
        content = storage.get(asset.storage_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail="Stored asset file is unavailable") from exc
    return Response(
        content=content,
        media_type=asset.mime,
        headers={"Content-Disposition": "inline", "Cache-Control": "private, max-age=60"},
    )


@router.patch("/{asset_id}/review")
async def review_asset(
    project_id: UUID,
    asset_id: UUID,
    data: AssetReviewInput,
    service: Service,
) -> dict[str, Any]:
    return asset_json(await service.review_asset(project_id, asset_id, data.status))
