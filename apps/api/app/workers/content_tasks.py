import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory, engine
from app.core.models import AiJob, Claim, ClaimSource, Project, Source, User
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext
from app.modules.content_schemas import SceneInput, ScriptVersionCreate
from app.modules.content_service import ContentService
from app.providers.content import (
    ScriptInput,
    extract_claim_candidates,
    research_provider,
    script_provider,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


async def _fail_job(session: AsyncSession, job: AiJob, message: str) -> None:
    job.status = "failed"
    job.error_message = message[:2000]
    job.finished_at = datetime.now(UTC)
    await session.commit()


async def _process_job(session: AsyncSession, job_id: UUID) -> dict[str, object]:
    job = await session.get(AiJob, job_id)
    if job is None:
        raise ValueError("AI job does not exist")
    if job.status != "queued":
        return {"status": job.status}
    job.status = "running"
    job.started_at = datetime.now(UTC)
    await session.commit()
    try:
        project = await session.scalar(
            select(Project).where(
                Project.channel_id == job.channel_id,
                Project.id == job.project_id,
            )
        )
        if project is None:
            raise ValueError("AI job project does not exist")
        if job.type == "research":
            urls = job.input.get("urls")
            if not isinstance(urls, list) or not all(isinstance(url, str) for url in urls):
                raise ValueError("Research job must contain valid source URLs")
            provider = research_provider()
            documents = await provider.search(project.topic, urls)
            for document in documents:
                duplicate = await session.scalar(
                    select(Source.id).where(
                        Source.channel_id == job.channel_id,
                        Source.project_id == job.project_id,
                        Source.url == document.url,
                    )
                )
                if duplicate is None:
                    source_record = Source(
                        channel_id=job.channel_id,
                        project_id=job.project_id,
                        url=document.url,
                        title=document.title,
                        publisher=document.publisher,
                        source_type=document.source_type,
                        credibility=document.credibility,
                        excerpt=document.excerpt,
                        metadata_json={"retrievedBy": "allowlist-research-provider"},
                    )
                    session.add(source_record)
                    await session.flush()
                    for candidate in extract_claim_candidates(document.excerpt):
                        claim = Claim(
                            channel_id=job.channel_id,
                            project_id=job.project_id,
                            text=candidate,
                            risk_level=(
                                "high"
                                if any(
                                    term in candidate.lower()
                                    for term in (
                                        "thuốc",
                                        "liều",
                                        "sơ sinh",
                                        "trẻ sơ sinh",
                                        "thai kỳ",
                                    )
                                )
                                else "medium"
                            ),
                            status="needs_review",
                        )
                        session.add(claim)
                        await session.flush()
                        session.add(
                            ClaimSource(
                                channel_id=job.channel_id,
                                claim_id=claim.id,
                                source_id=source_record.id,
                                quote=candidate,
                            )
                        )
            job.output = {"sourcesFound": len(documents)}
        elif job.type == "script":
            grounded: list[ScriptInput] = []
            claims = list(
                await session.scalars(
                    select(Claim).where(
                        Claim.channel_id == job.channel_id,
                        Claim.project_id == job.project_id,
                        Claim.status == "supported",
                    )
                )
            )
            for claim in claims:
                evidence = await session.scalar(
                    select(ClaimSource).where(
                        ClaimSource.channel_id == job.channel_id,
                        ClaimSource.claim_id == claim.id,
                    )
                )
                cited_source = (
                    await session.scalar(
                        select(Source).where(
                            Source.channel_id == job.channel_id,
                            Source.id == evidence.source_id,
                        )
                    )
                    if evidence is not None
                    else None
                )
                if (
                    evidence is not None
                    and cited_source is not None
                    and cited_source.credibility == "trusted"
                ):
                    if evidence.quote in cited_source.excerpt:
                        grounded.append(ScriptInput(text=claim.text, claim_id=str(claim.id)))
            generated = script_provider().generate(grounded, project.target_duration_sec)
            creator = await session.get(User, project.created_by)
            if creator is None:
                raise ValueError("Project creator no longer exists")
            service = ContentService(
                session,
                creator,
                ChannelContext(channel_id=job.channel_id, user_id=creator.id, role="editor"),
            )
            payload = ScriptVersionCreate(
                title=project.title,
                notes="AI-assisted draft generated only from reviewer-confirmed, cited claims.",
                scenes=[
                    SceneInput(
                        narration_text=scene.narration,
                        on_screen_text=scene.on_screen_text,
                        visual_brief=scene.visual_brief,
                        est_duration_ms=scene.duration_ms,
                        claim_ids=[UUID(claim_id) for claim_id in scene.claim_ids],
                    )
                    for scene in generated
                ],
            )
            version = await service.create_version(job.project_id, payload, origin="ai")
            job.output = {"scriptVersionId": str(version.id), "versionNo": version.version_no}
        else:
            raise ValueError(f"Unsupported AI job type: {job.type}")
    except (ValueError, Conflict, httpx.HTTPError) as exc:
        await session.rollback()
        job = await session.get(AiJob, job_id)
        if job is None:
            raise ValueError("AI job disappeared while processing") from exc
        await _fail_job(session, job, str(exc))
        return {"status": "failed", "error": str(exc)}
    except Exception:
        logger.exception("Content job %s failed unexpectedly", job_id)
        await session.rollback()
        job = await session.get(AiJob, job_id)
        if job is not None:
            await _fail_job(session, job, "Unexpected content job error; check worker logs.")
        raise
    job.status = "succeeded"
    job.finished_at = datetime.now(UTC)
    await session.commit()
    return {"status": "succeeded", "output": job.output or {}}


@celery_app.task(name="content.run_job", bind=True, max_retries=2)  # type: ignore[misc]
def run_content_job(_task: object, job_id: str) -> dict[str, object]:
    async def run() -> dict[str, object]:
        try:
            async with SessionFactory() as session:
                return await _process_job(session, UUID(job_id))
        finally:
            await engine.dispose()

    return asyncio.run(run())
