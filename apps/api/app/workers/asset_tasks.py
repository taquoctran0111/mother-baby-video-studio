import asyncio
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionFactory, engine
from app.core.models import (
    AiJob,
    Asset,
    ProductionCost,
    Project,
    ProviderUsageRecord,
    Scene,
    SubtitleTrack,
    VoiceProfile,
)
from app.modules.subtitle_timing import subtitles_from_alignment
from app.providers.assets import (
    CharacterAlignment,
    ElevenLabsVoiceProvider,
    ImageResult,
    OpenAIImageProvider,
    ProviderError,
    VoiceResult,
)
from app.providers.storage import LocalStorageProvider
from app.workers.celery_app import celery_app

CENT = Decimal("0.0001")


async def _fail_job(
    session: AsyncSession, job: AiJob, message: str, count_attempt: bool = False
) -> None:
    if count_attempt:
        job.attempt += 1
    job.status = "failed"
    job.error_message = message[:2000]
    job.finished_at = datetime.now(UTC)
    await session.commit()


async def _process_asset_job(session: AsyncSession, job_id: UUID) -> dict[str, object]:
    job = await session.scalar(select(AiJob).where(AiJob.id == job_id).with_for_update())
    if job is None:
        raise ValueError("Asset job does not exist")
    if job.status != "queued":
        return {"status": job.status}
    if job.type not in ("image", "tts") or job.project_id is None:
        raise ValueError("AI job is not an asset generation job")

    project = await session.scalar(
        select(Project).where(Project.channel_id == job.channel_id, Project.id == job.project_id)
    )
    scene_id = job.input.get("sceneId")
    scene = (
        await session.scalar(
            select(Scene).where(
                Scene.channel_id == job.channel_id,
                Scene.script_version_id == project.current_script_version_id,
                Scene.id == UUID(scene_id),
            )
        )
        if project is not None and project.current_script_version_id and isinstance(scene_id, str)
        else None
    )
    if project is None or scene is None or project.status != "assets":
        await _fail_job(
            session, job, "Approved project scene is no longer available", count_attempt=True
        )
        return {"status": "failed", "error": "Approved project scene is no longer available"}

    is_image = job.type == "image"
    voice_language: str | None = None
    if is_image:
        if not settings.openai_api_key.get_secret_value():
            await _fail_job(
                session, job, "OpenAI image provider is not configured", count_attempt=True
            )
            return {"status": "failed", "error": "OpenAI image provider is not configured"}
        if settings.openai_image_cost_usd is None or settings.openai_image_cost_usd < 0:
            await _fail_job(
                session, job, "OpenAI image pricing is not configured", count_attempt=True
            )
            return {"status": "failed", "error": "OpenAI image pricing is not configured"}
        provider_name = "openai"
        model = settings.openai_image_model
        kind = "image"
        price = settings.openai_image_cost_usd
        pricing = {
            "configuredModel": model,
            "quality": "medium",
            "size": "1024x1792",
            "pricePerImageUsd": str(price),
        }
    else:
        if not settings.elevenlabs_api_key.get_secret_value():
            await _fail_job(
                session, job, "ElevenLabs voice provider is not configured", count_attempt=True
            )
            return {"status": "failed", "error": "ElevenLabs voice provider is not configured"}
        if (
            settings.elevenlabs_cost_per_1000_chars_usd is None
            or settings.elevenlabs_cost_per_1000_chars_usd < 0
        ):
            await _fail_job(
                session, job, "ElevenLabs pricing is not configured", count_attempt=True
            )
            return {"status": "failed", "error": "ElevenLabs pricing is not configured"}
        voice_id = job.input.get("voiceId")
        voice_settings = job.input.get("voiceSettings")
        profile_id = job.input.get("voiceProfileId")
        profile = (
            await session.scalar(
                select(VoiceProfile).where(
                    VoiceProfile.channel_id == job.channel_id,
                    VoiceProfile.id == UUID(profile_id),
                )
            )
            if isinstance(profile_id, str)
            else None
        )
        if (
            profile is None
            or profile.provider != "elevenlabs"
            or profile.language.lower() not in ("vi", "vi-vn")
            or profile.gender != "female"
            or profile.accent != "northern"
            or voice_id != profile.provider_voice_id
            or voice_settings != profile.settings
            or job.input.get("voiceGender") != profile.gender
            or job.input.get("voiceAccent") != profile.accent
        ):
            await _fail_job(
                session,
                job,
                "Channel voice profile changed; create a new voice job",
                count_attempt=True,
            )
            return {"status": "failed", "error": "Channel voice profile changed"}
        if not isinstance(voice_id, str) or not isinstance(voice_settings, dict):
            await _fail_job(session, job, "Invalid voice profile snapshot", count_attempt=True)
            return {"status": "failed", "error": "Invalid voice profile snapshot"}
        provider_name = "elevenlabs"
        model = settings.elevenlabs_model
        kind = "tts"
        price = settings.elevenlabs_cost_per_1000_chars_usd
        voice_language = profile.language
        pricing = {
            "configuredModel": model,
            "voiceProfileId": str(profile.id),
            "voiceId": voice_id,
            "language": voice_language,
            "pricePer1000CharactersUsd": str(price),
        }

    job.status = "running"
    job.attempt += 1
    job.started_at = datetime.now(UTC)
    usage = ProviderUsageRecord(
        id=uuid4(),
        channel_id=job.channel_id,
        project_id=job.project_id,
        job_id=job.id,
        provider=provider_name,
        model=model,
        kind=kind,
        status="started",
        pricing_snapshot=pricing,
    )
    session.add(usage)
    await session.commit()
    await session.refresh(job)
    await session.refresh(usage)

    try:
        alignment: CharacterAlignment | None = None
        duration_ms: int | None = None
        async with httpx.AsyncClient(
            timeout=120, follow_redirects=False, trust_env=False
        ) as client:
            if is_image:
                prompt = job.input.get("prompt")
                if not isinstance(prompt, str):
                    raise ValueError("Image job prompt is invalid")
                image_result: ImageResult = await OpenAIImageProvider(
                    client,
                    settings.openai_api_key,
                    settings.openai_image_model,
                ).generate(prompt)
                media_data = image_result.data
                mime = image_result.mime
                duration_ms = None
                units: dict[str, Any] = {
                    "images": 1,
                    "providerUsage": image_result.usage or {},
                }
                amount = price.quantize(CENT, rounding=ROUND_HALF_UP)
                provider_model = image_result.model
                request_id = image_result.request_id
                alignment = None
            else:
                narration = scene.narration_text
                if (
                    not isinstance(voice_id, str)
                    or not isinstance(voice_settings, dict)
                    or voice_language is None
                ):
                    raise ValueError("Voice profile snapshot is invalid")
                voice_result: VoiceResult = await ElevenLabsVoiceProvider(
                    client,
                    settings.elevenlabs_api_key,
                    settings.elevenlabs_model,
                ).synthesize(narration, voice_id, voice_settings, voice_language)
                media_data = voice_result.data
                mime = voice_result.mime
                duration_ms = voice_result.duration_ms
                billed_chars = (
                    voice_result.character_cost
                    if voice_result.character_cost is not None
                    else len(narration)
                )
                units = {
                    "characters": billed_chars,
                    "durationMs": voice_result.duration_ms,
                }
                amount = (price * billed_chars / 1000).quantize(CENT, rounding=ROUND_HALF_UP)
                provider_model = voice_result.model
                request_id = voice_result.request_id
                alignment = voice_result.alignment
        usage.status = "completed"
        usage.model = provider_model
        usage.units = units
        usage.cost_amount = amount
        usage.request_id = request_id
        usage.finished_at = datetime.now(UTC)
        session.add(
            ProductionCost(
                channel_id=job.channel_id,
                project_id=job.project_id,
                category="ai_image" if is_image else "tts",
                amount=amount,
                currency="USD",
                usage_record_id=usage.id,
                note=f"{provider_name} {provider_model} provider usage",
            )
        )
        await session.commit()
    except ProviderError as exc:
        usage.status = "unknown"
        usage.error_message = str(exc)[:2000]
        usage.finished_at = datetime.now(UTC)
        job.status = "failed"
        job.error_message = str(exc)[:2000]
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"status": "failed", "error": str(exc)}
    except (ValueError, OSError) as exc:
        usage.status = "failed"
        usage.error_message = str(exc)[:2000]
        usage.finished_at = datetime.now(UTC)
        job.status = "failed"
        job.error_message = str(exc)[:2000]
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"status": "failed", "error": str(exc)}

    storage = LocalStorageProvider(Path(settings.asset_storage_path), settings.asset_max_bytes)
    stored = None
    try:
        stored = storage.put(job.channel_id, job.project_id, media_data, mime)
        asset = Asset(
            id=uuid4(),
            channel_id=job.channel_id,
            project_id=job.project_id,
            scene_id=scene.id,
            generated_by_job_id=job.id,
            type="image" if is_image else "audio",
            storage_key=stored.key,
            mime=stored.mime,
            size_bytes=stored.size_bytes,
            checksum_sha256=stored.checksum_sha256,
            width=stored.width,
            height=stored.height,
            duration_ms=stored.duration_ms if stored.duration_ms is not None else duration_ms,
            origin="ai",
            provider=provider_name,
            prompt=str(job.input.get("prompt", "")) if is_image else "",
            status="generated",
            reusable=False,
            license_note="AI-generated; human review required before publication",
        )
        session.add(asset)
        await session.flush()
        output: dict[str, object] = {"assetId": str(asset.id), "sceneId": str(scene.id)}
        if not is_image and alignment is not None and duration_ms is not None:
            try:
                cues = subtitles_from_alignment(
                    scene.narration_text,
                    alignment.characters,
                    alignment.starts,
                    alignment.ends,
                    duration_ms,
                )
            except ValueError as exc:
                job.output = {**output, "subtitleTrackCreated": False}
                job.status = "failed"
                job.error_message = f"Audio saved, but subtitle alignment failed: {exc}"[:2000]
                job.finished_at = datetime.now(UTC)
                await session.commit()
                return {"status": "failed", "error": job.error_message, "output": job.output}
            cue_payload: list[dict[str, int | str]] = [
                {"startMs": cue.start_ms, "endMs": cue.end_ms, "text": cue.text} for cue in cues
            ]
            track = await session.scalar(
                select(SubtitleTrack).where(
                    SubtitleTrack.channel_id == job.channel_id,
                    SubtitleTrack.audio_asset_id == asset.id,
                )
            )
            if track is None:
                session.add(
                    SubtitleTrack(
                        channel_id=job.channel_id,
                        project_id=job.project_id,
                        audio_asset_id=asset.id,
                        cues=cue_payload,
                        source="tts_alignment",
                    )
                )
            else:
                track.cues = cue_payload
                track.source = "tts_alignment"
            output["subtitleTrackCreated"] = True
        job.output = output
        job.status = "succeeded"
        job.error_message = None
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return {"status": "succeeded", "output": output}
    except (ValueError, OSError) as exc:
        await session.rollback()
        if stored is not None:
            storage.delete(stored.key)
        job = await session.get(AiJob, job_id)
        if job is not None:
            await _fail_job(session, job, str(exc))
        return {"status": "failed", "error": str(exc)}
    except SQLAlchemyError:
        await session.rollback()
        if stored is not None:
            storage.delete(stored.key)
        raise


@celery_app.task(name="assets.run_job", bind=True, max_retries=0)  # type: ignore[misc]
def run_asset_job(_task: object, job_id: str) -> dict[str, object]:
    async def run() -> dict[str, object]:
        try:
            async with SessionFactory() as session:
                return await _process_asset_job(session, UUID(job_id))
        finally:
            await engine.dispose()

    return asyncio.run(run())
