import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory, engine
from app.core.models import (
    AiJob,
    BrandProfile,
    Channel,
    ChannelSettings,
    Claim,
    ClaimSource,
    Project,
    Source,
    User,
)
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext
from app.modules.content_schemas import SceneInput, ScriptVersionCreate
from app.modules.content_service import ContentService, source_contains_quote
from app.providers.content import (
    CURATED_PIPELINE_URLS,
    ResearchDocument,
    ScriptInput,
    _validate_seed_url,
    claim_pipeline_provider,
    normalize_claim_text,
    pipeline_idea_provider,
    quote_in_paragraph,
    research_provider,
    run_claim_pipeline,
    script_provider,
    select_claims_for_target,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


async def _fail_job(session: AsyncSession, job: AiJob, message: str) -> None:
    job.status = "failed"
    job.error_message = message[:2000]
    job.finished_at = datetime.now(UTC)
    await session.commit()


async def _persist_claim_pipeline(
    session: AsyncSession,
    job: AiJob,
    documents: Sequence[ResearchDocument],
) -> dict[str, object]:
    pipeline_output: dict[str, object] = {}

    async def checkpoint(step: str, payload: dict[str, object]) -> None:
        pipeline_output[step] = payload
        job.output = {"claimPipeline": pipeline_output}
        await session.commit()

    pipeline_output = await run_claim_pipeline(
        documents,
        claim_pipeline_provider(),
        checkpoint,
    )
    job.output = {"claimPipeline": pipeline_output}

    key_points = pipeline_output.get("keyPoints", pipeline_output.get("key_points"))
    key_point_items = key_points if isinstance(key_points, list) else []
    validation = pipeline_output.get("thesisValidation", pipeline_output.get("thesis_validation"))
    validation_detail = validation if isinstance(validation, dict) else {}
    validation_passed = validation_detail.get("passed") is True
    if not pipeline_output.get("thesis") or (
        not validation_passed and len(key_point_items) < 3
    ):
        reason = str(validation_detail.get("reason") or "").strip()
        detailed_message = (
            "Nguồn không đạt gate claim: "
            + (reason or "thiếu thesis hoặc chưa đủ 3 key_point có evidence khớp nguồn.")
        )
        await session.commit()
        raise ValueError(detailed_message)

    persisted_claim_ids: list[str] = []
    claims_output = pipeline_output.get("claims")
    claim_items = claims_output if isinstance(claims_output, list) else []
    for item in claim_items:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        quote = str(item.get("quote") or "").strip()
        paragraph_id = str(
            item.get("paragraphId") or item.get("paragraph_id") or ""
        )
        if not text or not quote:
            continue

        source_record = None
        for document in documents:
            if quote_in_paragraph(quote, document.paragraphs, paragraph_id):
                source_record = await session.scalar(
                    select(Source).where(
                        Source.channel_id == job.channel_id,
                        Source.project_id == job.project_id,
                        Source.url == document.url,
                    )
                )
                if source_record is not None:
                    break
        if source_record is None:
            continue

        existing_texts = list(
            await session.scalars(
                select(Claim.text).where(
                    Claim.channel_id == job.channel_id,
                    Claim.project_id == job.project_id,
                )
            )
        )
        normalized_text = normalize_claim_text(text)
        if any(normalize_claim_text(existing) == normalized_text for existing in existing_texts):
            continue

        claim = Claim(
            channel_id=job.channel_id,
            project_id=job.project_id,
            text=text,
            risk_level=(
                "high"
                if any(
                    term in text.lower()
                    for term in ("thuốc", "liều", "sơ sinh", "trẻ sơ sinh", "thai kỳ")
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
                quote=quote,
            )
        )
        persisted_claim_ids.append(str(claim.id))

    await session.commit()
    pipeline_output["persistedClaimIds"] = persisted_claim_ids
    job.output = {"claimPipeline": pipeline_output}
    await session.commit()
    return pipeline_output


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
        if job.type == "pipeline":
            project.creation_mode = "auto"
            channel = await session.get(Channel, job.channel_id)
            brand = await session.get(BrandProfile, job.channel_id)
            channel_settings = await session.get(ChannelSettings, job.channel_id)
            if channel is None:
                raise ValueError("AI job channel does not exist")

            topic = job.input.get("topic")
            target_duration_sec = job.input.get("targetDurationSec")
            if not isinstance(topic, str) and topic is not None:
                raise ValueError("Pipeline topic is invalid")
            if not isinstance(target_duration_sec, int):
                target_duration_sec = project.target_duration_sec

            content_settings = (
                channel_settings.content
                if channel_settings is not None and isinstance(channel_settings.content, dict)
                else {}
            )
            tone = str(content_settings.get("style") or (brand.tone if brand else "") or "")
            audience = str(brand.audience if brand else "") or "gia đình mẹ và bé"

            initial_urls = list(CURATED_PIPELINE_URLS)
            research_provider_instance = research_provider()
            try:
                initial_documents = await research_provider_instance.search(
                    topic or "sức khỏe mẹ và bé",
                    initial_urls,
                )
            except (ValueError, httpx.HTTPError):
                initial_documents = []

            plan = await pipeline_idea_provider().generate(
                channel.name,
                audience,
                tone,
                topic,
                target_duration_sec,
                initial_documents,
            )

            project.title = plan.title
            project.topic = plan.topic
            project.idea = plan.idea
            project.target_duration_sec = target_duration_sec
            await session.flush()

            urls: list[str] = []
            for candidate in [*CURATED_PIPELINE_URLS, *plan.source_urls]:
                if candidate in urls:
                    continue
                try:
                    validated, _, _ = _validate_seed_url(candidate)
                    urls.append(validated)
                except (ValueError, httpx.HTTPError):
                    continue
                if len(urls) == 6:
                    break

            if not urls:
                raise ValueError("No approved source URLs are available for the pipeline")

            initial_urls_set = set(initial_urls)
            extra_urls = [url for url in urls if url not in initial_urls_set]
            documents = list(initial_documents)
            if extra_urls:
                try:
                    documents.extend(
                        await research_provider_instance.search(project.topic, extra_urls)
                    )
                except (ValueError, httpx.HTTPError):
                    pass
            for document in documents:
                duplicate = await session.scalar(
                    select(Source.id).where(
                        Source.channel_id == job.channel_id,
                        Source.project_id == job.project_id,
                        Source.url == document.url,
                    )
                )
                if duplicate is not None:
                    continue
                source_record = Source(
                    channel_id=job.channel_id,
                    project_id=job.project_id,
                    url=document.url,
                    title=document.title,
                    publisher=document.publisher,
                    source_type=document.source_type,
                    credibility=document.credibility,
                    excerpt=document.excerpt,
                    metadata_json={
                        "retrievedBy": "automatic-pipeline",
                        "cleanedArticle": document.cleaned_article,
                    },
                )
                session.add(source_record)
                await session.flush()
            pipeline_output = await _persist_claim_pipeline(session, job, documents)

            claims = list(
                await session.scalars(
                    select(Claim).where(
                        Claim.channel_id == job.channel_id,
                        Claim.project_id == job.project_id,
                        Claim.status.in_(("supported", "needs_review")),
                    )
                )
            )
            pipeline_grounded: list[ScriptInput] = []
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
                    and source_contains_quote(cited_source, evidence.quote)
                ):
                    pipeline_grounded.append(ScriptInput(text=claim.text, claim_id=str(claim.id)))

            selected_claims = select_claims_for_target(pipeline_grounded, target_duration_sec)
            generated = None
            try:
                generated = script_provider().generate(selected_claims, target_duration_sec)
            except ValueError:
                for count in range(6, min(10, len(selected_claims)) + 1):
                    try:
                        generated = script_provider().generate(
                            selected_claims[:count],
                            target_duration_sec,
                        )
                        break
                    except ValueError:
                        continue
            if generated is None:
                raise ValueError(
                    "The approved sources did not provide 6–10 claims suitable for "
                    "a 60–90 second script draft"
                )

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
                notes=(
                    "AI-assisted draft generated from allowlisted sources. "
                    "Claims require expert confirmation before approval."
                ),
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
            job.output = {
                "sourcesFound": len(documents),
                "claimsFound": len(claims),
                "claimPipeline": pipeline_output,
                "scriptVersionId": str(version.id),
                "versionNo": version.version_no,
                "manualReviewRequired": True,
            }
        elif job.type == "research":
            research_urls = job.input.get("urls")
            if not isinstance(research_urls, list) or not all(
                isinstance(url, str) for url in research_urls
            ):
                raise ValueError("Research job must contain valid source URLs")
            provider = research_provider()
            documents = await provider.search(project.topic, research_urls)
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
                        metadata_json={
                            "retrievedBy": "allowlist-research-provider",
                            "cleanedArticle": document.cleaned_article,
                        },
                    )
                    session.add(source_record)
                    await session.flush()
            pipeline_output = await _persist_claim_pipeline(session, job, documents)
            job.output = {
                "sourcesFound": len(documents),
                "claimPipeline": pipeline_output,
            }
        elif job.type == "script":
            script_grounded: list[ScriptInput] = []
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
                    if source_contains_quote(cited_source, evidence.quote):
                        script_grounded.append(
                            ScriptInput(text=claim.text, claim_id=str(claim.id))
                        )
            generated = script_provider().generate(script_grounded, project.target_duration_sec)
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
    except Exception as exc:
        logger.exception("Content job %s failed unexpectedly", job_id)
        await session.rollback()
        job = await session.get(AiJob, job_id)
        if job is not None:
            await _fail_job(
                session,
                job,
                f"Unexpected content job error: {type(exc).__name__}: {str(exc)[:1500]}",
            )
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
