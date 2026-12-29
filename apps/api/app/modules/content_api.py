from typing import Annotated, Any
from uuid import UUID

from celery.exceptions import CeleryError
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from kombu.exceptions import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import (
    AiJob,
    Claim,
    Project,
    Scene,
    ScriptVersion,
    Source,
    User,
)
from app.modules.auth import current_user
from app.modules.channel_service import Conflict
from app.modules.channels import require_channel_role
from app.modules.content_schemas import (
    AutoPipelineInput,
    ClaimCreate,
    ClaimReview,
    ProjectCreate,
    ProjectUpdate,
    ResearchInput,
    ReviewInput,
    ScriptVersionCreate,
    TransitionInput,
)
from app.modules.content_service import ContentService
from app.workers.content_tasks import run_content_job

router = APIRouter(prefix="/api/v1/channels/{channel_id}/projects", tags=["content"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]


async def get_service(channel_id: UUID, session: Session, user: CurrentUser) -> ContentService:
    context = await require_channel_role(session, user.id, channel_id, "viewer")
    return ContentService(session, user, context)


Service = Annotated[ContentService, Depends(get_service)]


def _project_json(project: Project) -> dict[str, Any]:
    return {
        "id": str(project.id),
        "channelId": str(project.channel_id),
        "title": project.title,
        "topic": project.topic,
        "idea": project.idea,
        "creationMode": project.creation_mode,
        "status": project.status,
        "targetDurationSec": project.target_duration_sec,
        "currentScriptVersionId": (
            str(project.current_script_version_id) if project.current_script_version_id else None
        ),
        "approvedBy": str(project.approved_by) if project.approved_by else None,
        "approvedAt": project.approved_at.isoformat() if project.approved_at else None,
        "createdAt": project.created_at.isoformat(),
        "updatedAt": project.updated_at.isoformat(),
        "deletedAt": project.deleted_at.isoformat() if project.deleted_at else None,
    }


def _source_json(source: Source) -> dict[str, Any]:
    return {
        "id": str(source.id),
        "projectId": str(source.project_id),
        "url": source.url,
        "title": source.title,
        "publisher": source.publisher,
        "sourceType": source.source_type,
        "accessedAt": source.accessed_at.isoformat(),
        "excerpt": source.excerpt,
        "credibility": source.credibility,
        "metadata": source.metadata_json,
    }


def _claim_json(claim: Claim, links: list[tuple[Source, Any]]) -> dict[str, Any]:
    return {
        "id": str(claim.id),
        "projectId": str(claim.project_id),
        "text": claim.text,
        "riskLevel": claim.risk_level,
        "status": claim.status,
        "sources": [
            {"id": str(source.id), "title": source.title, "url": source.url, "quote": link.quote}
            for source, link in links
        ],
    }


def _version_json(version: ScriptVersion, scenes: list[Scene]) -> dict[str, Any]:
    return {
        "id": str(version.id),
        "projectId": str(version.project_id),
        "versionNo": version.version_no,
        "title": version.title,
        "narration": version.narration,
        "status": version.status,
        "origin": version.origin,
        "notes": version.notes,
        "createdAt": version.created_at.isoformat(),
        "scenes": [
            {
                "id": str(scene.id),
                "orderNo": scene.order_no,
                "narrationText": scene.narration_text,
                "onScreenText": scene.on_screen_text,
                "visualBrief": scene.visual_brief,
                "estDurationMs": scene.est_duration_ms,
                "claimIds": scene.claim_ids,
            }
            for scene in scenes
        ],
    }


def _job_json(job: AiJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "projectId": str(job.project_id),
        "type": job.type,
        "status": job.status,
        "input": job.input,
        "output": job.output,
        "errorMessage": job.error_message,
        "createdAt": job.created_at.isoformat(),
    }


@router.get("")
async def list_projects(svc: Service) -> list[dict[str, Any]]:
    return [_project_json(project) for project in await svc.list_projects()]


@router.post("", status_code=201)
async def create_project(data: ProjectCreate, svc: Service) -> dict[str, Any]:
    return _project_json(await svc.create_project(data))


@router.post("/auto-pipeline", status_code=202)
async def start_auto_pipeline(
    data: AutoPipelineInput,
    svc: Service,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    topic = (data.topic or "").strip()
    provisional_title = (
        f"Dự án nghiên cứu: {topic}"
        if topic
        else "Dự án mẹ và bé đang được nghiên cứu"
    )
    project = await svc.create_project(
        ProjectCreate(
            title=provisional_title[:240],
            topic=topic or "Đang xác định chủ đề từ nguồn nghiên cứu",
            idea="",
            target_duration_sec=data.target_duration_sec,
            creation_mode="auto",
        )
    )
    result = await _queue_job(
        project.id,
        "pipeline",
        {"topic": topic or None, "targetDurationSec": data.target_duration_sec},
        svc,
        idempotency_key,
    )
    result["project"] = _project_json(project)
    return result


@router.get("/{project_id}")
async def get_project(project_id: UUID, svc: Service) -> dict[str, Any]:
    return _project_json(await svc.project(project_id))


@router.patch("/{project_id}")
async def update_project(project_id: UUID, data: ProjectUpdate, svc: Service) -> dict[str, Any]:
    return _project_json(await svc.update_project(project_id, data))


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: UUID, svc: Service) -> Response:
    await svc.delete_project(project_id)
    return Response(status_code=204)


@router.post("/{project_id}/transitions")
async def transition_project(
    project_id: UUID, data: TransitionInput, svc: Service
) -> dict[str, Any]:
    return _project_json(await svc.transition(project_id, data.to, data.reason))


@router.get("/{project_id}/history")
async def project_history(project_id: UUID, svc: Service) -> list[dict[str, Any]]:
    return [
        {
            "id": str(item.id),
            "fromStatus": item.from_status,
            "toStatus": item.to_status,
            "reason": item.reason,
            "createdAt": item.created_at.isoformat(),
        }
        for item in await svc.history(project_id)
    ]


async def _queue_job(
    project_id: UUID,
    job_type: str,
    payload: dict[str, object],
    svc: ContentService,
    idempotency_key: str | None,
) -> dict[str, Any]:
    job = await svc.create_job(project_id, job_type, payload, idempotency_key)
    if job.celery_task_id is None and job.status == "queued":
        try:
            task = run_content_job.delay(str(job.id))
        except (CeleryError, OperationalError) as exc:
            job.status = "failed"
            job.error_message = "Could not enqueue job in Celery"
            await svc.session.commit()
            raise HTTPException(status_code=503, detail="AI job queue is unavailable") from exc
        job.celery_task_id = task.id
        await svc.session.commit()
    return {"jobId": str(job.id), "status": job.status}


@router.post("/{project_id}/research", status_code=202)
async def start_research(
    project_id: UUID,
    data: ResearchInput,
    svc: Service,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await _queue_job(
        project_id,
        "research",
        {"urls": data.urls},
        svc,
        idempotency_key,
    )


@router.get("/{project_id}/sources")
async def list_sources(project_id: UUID, svc: Service) -> list[dict[str, Any]]:
    return [_source_json(source) for source in await svc.sources(project_id)]


@router.delete("/{project_id}/sources/{source_id}", status_code=204)
async def delete_source(project_id: UUID, source_id: UUID, svc: Service) -> Response:
    await svc.delete_source(project_id, source_id)
    return Response(status_code=204)


@router.get("/{project_id}/claims")
async def list_claims(project_id: UUID, svc: Service) -> list[dict[str, Any]]:
    return [_claim_json(claim, links) for claim, links in await svc.claims(project_id)]


@router.post("/{project_id}/claims", status_code=201)
async def create_claim(project_id: UUID, data: ClaimCreate, svc: Service) -> dict[str, Any]:
    claim = await svc.create_claim(project_id, data)
    claims = await svc.claims(project_id)
    links = next((items for item, items in claims if item.id == claim.id), [])
    return _claim_json(claim, links)


@router.patch("/{project_id}/claims/{claim_id}")
async def review_claim(
    project_id: UUID, claim_id: UUID, data: ClaimReview, svc: Service
) -> dict[str, Any]:
    claim = await svc.review_claim(project_id, claim_id, data.status)
    links = next((items for item, items in await svc.claims(project_id) if item.id == claim.id), [])
    return _claim_json(claim, links)


@router.post("/{project_id}/script:generate", status_code=202)
async def generate_script(
    project_id: UUID,
    svc: Service,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    return await _queue_job(project_id, "script", {}, svc, idempotency_key)


@router.get("/{project_id}/jobs")
async def list_jobs(project_id: UUID, svc: Service) -> list[dict[str, Any]]:
    return [_job_json(job) for job in await svc.list_jobs(project_id)]


@router.get("/{project_id}/jobs/{job_id}")
async def get_job(project_id: UUID, job_id: UUID, svc: Service) -> dict[str, Any]:
    job = await svc.job(job_id)
    if job.project_id != project_id:
        raise HTTPException(status_code=404, detail="AI job not found")
    return _job_json(job)


@router.get("/{project_id}/script-versions")
async def list_versions(project_id: UUID, svc: Service) -> list[dict[str, Any]]:
    return [
        _version_json(version, await svc.version_scenes(version.id))
        for version in await svc.versions(project_id)
    ]


@router.post("/{project_id}/script-versions", status_code=201)
async def create_version(
    project_id: UUID, data: ScriptVersionCreate, svc: Service
) -> dict[str, Any]:
    version = await svc.create_version(project_id, data)
    return _version_json(version, await svc.version_scenes(version.id))


@router.get("/{project_id}/script-versions/{version_id}")
async def get_version(project_id: UUID, version_id: UUID, svc: Service) -> dict[str, Any]:
    version = await svc.version(project_id, version_id)
    return _version_json(version, await svc.version_scenes(version.id))


@router.post("/{project_id}/script-versions/{version_id}/submit")
async def submit_version(project_id: UUID, version_id: UUID, svc: Service) -> dict[str, Any]:
    version = await svc.submit_version(project_id, version_id)
    return _version_json(version, await svc.version_scenes(version.id))


@router.post("/{project_id}/script-versions/{version_id}/approve")
async def approve_version(
    project_id: UUID, version_id: UUID, data: ReviewInput, svc: Service
) -> dict[str, Any]:
    version = await svc.decide_review(project_id, version_id, "approve", data.comment)
    return _version_json(version, await svc.version_scenes(version.id))


@router.post("/{project_id}/script-versions/{version_id}/reject")
async def reject_version(
    project_id: UUID, version_id: UUID, data: ReviewInput, svc: Service
) -> dict[str, Any]:
    version = await svc.decide_review(project_id, version_id, "reject", data.comment)
    return _version_json(version, await svc.version_scenes(version.id))


@router.post("/{project_id}/assets:generate")
async def authorize_asset_generation(project_id: UUID, svc: Service) -> dict[str, str]:
    await svc.authorize("reviewer")
    project = await svc.project(project_id)
    if project.status != "approved" or project.approved_at is None:
        raise Conflict("Only an approved script can proceed to asset generation")
    await svc.transition(project_id, "assets", "Approved content moved to asset production")
    return {"status": "assets", "message": "Project is approved for asset generation"}
