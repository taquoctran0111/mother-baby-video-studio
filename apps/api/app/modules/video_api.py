import asyncio
import json
from collections.abc import AsyncIterator
from copy import deepcopy
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from celery.exceptions import CeleryError
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from kombu.exceptions import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory, get_session
from app.core.models import RenderJob, User
from app.modules.auth import current_user
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelForbidden, ChannelNotFound, require_channel_role
from app.modules.video_service import VideoService
from app.workers.render_tasks import _output_path, run_render_job

router = APIRouter(prefix="/api/v1/channels/{channel_id}/projects/{project_id}", tags=["video"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]


async def get_service(channel_id: UUID, session: Session, user: CurrentUser) -> VideoService:
    context = await require_channel_role(session, user.id, channel_id, "viewer")
    return VideoService(session, user, context)


Service = Annotated[VideoService, Depends(get_service)]
IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=200)
]


def job_json(job: RenderJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "status": job.status,
        "progressPct": job.progress_pct,
        "attempt": job.attempt,
        "maxAttempts": job.max_attempts,
        "engineVersion": job.engine_version,
        "engineDigest": job.engine_digest,
        "errorCode": job.error_code,
        "errorMessage": job.error_message,
        "output": (
            {
                "durationMs": job.output_duration_ms,
                "sizeBytes": job.output_size_bytes,
                "checksumSha256": job.output_checksum_sha256,
            }
            if job.output_key
            else None
        ),
        "renderSeconds": str(job.render_seconds) if job.render_seconds is not None else None,
        "costAmount": str(job.cost_amount) if job.cost_amount is not None else None,
        "costRatePerMinute": str(job.cost_rate_per_minute)
        if job.cost_rate_per_minute is not None
        else None,
        "currency": "USD",
        "reviewedBy": str(job.reviewed_by) if job.reviewed_by else None,
        "reviewedAt": job.reviewed_at.isoformat() if job.reviewed_at else None,
        "createdAt": job.created_at.isoformat(),
    }


@router.get("/video-spec")
async def preview_spec(project_id: UUID, service: Service) -> dict[str, Any]:
    await service.authorize()
    spec, _ = await service.spec(project_id)
    preview = deepcopy(spec)
    for ref, asset in preview["assets"].items():
        asset["path"] = ref
    return preview


@router.get("/render-jobs")
async def list_render_jobs(project_id: UUID, service: Service) -> list[dict[str, Any]]:
    return [job_json(job) for job in await service.jobs(project_id)]


@router.get("/video-status")
async def video_status(project_id: UUID, service: Service) -> dict[str, Any]:
    return await service.video_status(project_id)


async def _enqueue(job: RenderJob, service: VideoService) -> dict[str, Any]:
    if job.status != "queued" or job.celery_task_id:
        return job_json(job)
    try:
        task = run_render_job.delay(str(job.id))
    except (CeleryError, OperationalError) as exc:
        job.status = "failed"
        job.error_code = 4
        job.error_message = "Could not enqueue render job"
        job.finished_at = datetime.now(UTC)
        await service.session.commit()
        raise HTTPException(status_code=503, detail="Render queue is unavailable") from exc
    job.celery_task_id = task.id
    await service.session.commit()
    await service.session.refresh(job)
    return job_json(job)


@router.post("/render-jobs", status_code=202)
async def create_render_job(
    project_id: UUID, service: Service, idempotency_key: IdempotencyKey = None
) -> dict[str, Any]:
    return await _enqueue(
        await service.create(project_id, idempotency_key=idempotency_key), service
    )


@router.post("/render-jobs/{job_id}/retry", status_code=202)
async def retry_render_job(
    project_id: UUID, job_id: UUID, service: Service, idempotency_key: IdempotencyKey = None
) -> dict[str, Any]:
    return await _enqueue(
        await service.create(project_id, job_id, retry=True, idempotency_key=idempotency_key),
        service,
    )


@router.post("/render-jobs/{job_id}/rerender", status_code=202)
async def rerender_job(
    project_id: UUID, job_id: UUID, service: Service, idempotency_key: IdempotencyKey = None
) -> dict[str, Any]:
    return await _enqueue(
        await service.create(project_id, job_id, idempotency_key=idempotency_key), service
    )


@router.post("/render-jobs/{job_id}/approve")
async def approve_render_job(project_id: UUID, job_id: UUID, service: Service) -> dict[str, Any]:
    return job_json(await service.approve(project_id, job_id))


@router.post("/render-jobs/{job_id}/cancel")
async def cancel_render_job(project_id: UUID, job_id: UUID, service: Service) -> dict[str, Any]:
    return job_json(await service.cancel(project_id, job_id))


@router.get("/render-jobs/{job_id}/file")
async def render_file(project_id: UUID, job_id: UUID, service: Service) -> FileResponse:
    await service.authorize()
    job = await service.job(project_id, job_id)
    if job.status != "succeeded" or not job.output_key:
        raise Conflict("Video output is not available")
    expected = f"{job.channel_id}/{job.project_id}/{job.id}.mp4"
    if job.output_key != expected or not _output_path(job).is_file():
        raise HTTPException(status_code=500, detail="Rendered file is unavailable")
    return FileResponse(_output_path(job), media_type="video/mp4", filename=f"{job.id}.mp4")


@router.get("/render-jobs/{job_id}/events")
async def render_events(
    channel_id: UUID, project_id: UUID, job_id: UUID, service: Service, user: CurrentUser
) -> StreamingResponse:
    await service.authorize()
    await service.job(project_id, job_id)
    user_id = user.id

    async def events() -> AsyncIterator[str]:
        previous = ""
        while True:
            async with SessionFactory() as session:
                try:
                    context = await require_channel_role(session, user_id, channel_id, "viewer")
                    video_service = VideoService(session, user, context)
                    job = await video_service.job(project_id, job_id)
                except (ChannelNotFound, ChannelForbidden):
                    yield 'event: error\ndata: {"message":"Access revoked"}\n\n'
                    return
                payload = json.dumps(job_json(job), ensure_ascii=False)
                if payload != previous:
                    yield f"event: job.updated\ndata: {payload}\n\n"
                    previous = payload
                else:
                    yield ": heartbeat\n\n"
                if job.status in ("succeeded", "failed", "cancelled"):
                    return
            await asyncio.sleep(2)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
