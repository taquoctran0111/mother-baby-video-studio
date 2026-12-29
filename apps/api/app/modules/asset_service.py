from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.models import (
    AiJob,
    Asset,
    AuditLog,
    BrandProfile,
    Project,
    ProviderUsageRecord,
    Scene,
    ScriptVersion,
    SubtitleTrack,
    User,
    VoiceProfile,
)
from app.modules.asset_schemas import AssetJobInput, SubtitleTrackInput
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext, ChannelNotFound, ChannelRole, require_channel_role
from app.modules.subtitle_timing import SubtitleCue, validate_cues
from app.providers.assets import infographic_prompt
from app.providers.storage import LocalStorageProvider


class AssetService:
    def __init__(self, session: AsyncSession, user: User, context: ChannelContext):
        self.session = session
        self.user = user
        self.context = context

    async def authorize(self, role: ChannelRole = "viewer") -> None:
        await require_channel_role(self.session, self.user.id, self.context.channel_id, role)

    async def commit(self) -> None:
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise Conflict("Asset data conflicts with an existing record or reference") from exc

    async def project(self, project_id: UUID, write: bool = False) -> Project:
        project = await self.session.scalar(
            select(Project).where(
                Project.channel_id == self.context.channel_id, Project.id == project_id
            )
        )
        if project is None:
            raise ChannelNotFound
        if write and project.deleted_at is not None:
            raise Conflict("Deleted projects are read-only")
        return project

    async def _approved_scene(self, project_id: UUID, scene_id: UUID) -> tuple[Project, Scene]:
        project = await self.project(project_id, write=True)
        if project.status != "assets" or project.current_script_version_id is None:
            raise Conflict("Move the approved project to the asset stage before generating assets")
        version = await self.session.scalar(
            select(ScriptVersion).where(
                ScriptVersion.channel_id == self.context.channel_id,
                ScriptVersion.project_id == project_id,
                ScriptVersion.id == project.current_script_version_id,
                ScriptVersion.status == "approved",
            )
        )
        scene = await self.session.scalar(
            select(Scene).where(
                Scene.channel_id == self.context.channel_id,
                Scene.script_version_id == project.current_script_version_id,
                Scene.id == scene_id,
            )
        )
        if version is None or scene is None:
            raise ChannelNotFound
        return project, scene

    async def create_job(
        self,
        project_id: UUID,
        kind: str,
        data: AssetJobInput,
        idempotency_key: str | None,
    ) -> AiJob:
        await self.authorize("editor")
        project, scene = await self._approved_scene(project_id, data.scene_id)
        if kind == "image":
            if data.voice_profile_id is not None:
                raise Conflict("Voice profile is only valid for voice generation")
            if not settings.openai_api_key.get_secret_value():
                raise Conflict("OpenAI image provider is not configured")
            if settings.openai_image_cost_usd is None:
                raise Conflict("OpenAI image pricing is not configured")
            brand = await self.session.get(BrandProfile, self.context.channel_id)
            colors = brand.colors if brand is not None else {}
            try:
                prompt = infographic_prompt(
                    data.visual_brief
                    or scene.visual_brief
                    or "Minh họa trung tính mẹ và bé trong sinh hoạt thường ngày.",
                    colors,
                )
            except ValueError as exc:
                raise Conflict("Channel brand colors must be valid hexadecimal values") from exc
            payload: dict[str, Any] = {"sceneId": str(scene.id), "prompt": prompt}
        elif kind == "tts":
            if data.visual_brief is not None:
                raise Conflict("Visual brief is only valid for image generation")
            if not settings.elevenlabs_api_key.get_secret_value():
                raise Conflict("ElevenLabs voice provider is not configured")
            if settings.elevenlabs_cost_per_1000_chars_usd is None:
                raise Conflict("ElevenLabs pricing is not configured")
            profile_id = data.voice_profile_id
            profile_statement = select(VoiceProfile).where(
                VoiceProfile.channel_id == self.context.channel_id,
                VoiceProfile.is_default.is_(True),
            )
            if profile_id is not None:
                profile_statement = select(VoiceProfile).where(
                    VoiceProfile.channel_id == self.context.channel_id,
                    VoiceProfile.id == profile_id,
                )
            profile = await self.session.scalar(profile_statement)
            if profile is None:
                raise Conflict("Configure a voice profile for this channel first")
            if (
                profile.provider != "elevenlabs"
                or profile.language.lower() not in ("vi", "vi-vn")
                or profile.gender != "female"
                or profile.accent != "northern"
            ):
                raise Conflict(
                    "Voice profile must be configured as an ElevenLabs "
                    "female Northern Vietnamese voice"
                )
            payload = {
                "sceneId": str(scene.id),
                "voiceProfileId": str(profile.id),
                "voiceProfileName": profile.name,
                "voiceId": profile.provider_voice_id,
                "voiceSettings": profile.settings,
                "voiceGender": profile.gender,
                "voiceAccent": profile.accent,
            }
        else:
            raise ValueError(f"Unsupported asset job type: {kind}")

        if idempotency_key:
            existing = await self.session.scalar(
                select(AiJob).where(
                    AiJob.channel_id == self.context.channel_id,
                    AiJob.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                if existing.project_id != project_id or existing.type != kind:
                    raise Conflict("Idempotency key was already used for another job")
                return existing
        job = AiJob(
            channel_id=self.context.channel_id,
            project_id=project.id,
            type=kind,
            input=payload,
            idempotency_key=idempotency_key,
            max_attempts=3,
        )
        self.session.add(job)
        await self.commit()
        return job

    async def retry_job(self, project_id: UUID, job_id: UUID) -> AiJob:
        await self.authorize("editor")
        await self.project(project_id, write=True)
        job = await self.session.scalar(
            select(AiJob)
            .where(
                AiJob.channel_id == self.context.channel_id,
                AiJob.project_id == project_id,
                AiJob.id == job_id,
            )
            .with_for_update()
        )
        if job is None or job.type not in ("image", "tts"):
            raise ChannelNotFound
        if job.status != "failed":
            raise Conflict("Only failed asset jobs may be retried")
        if job.attempt >= job.max_attempts:
            raise Conflict("Asset job has reached its retry limit")
        job.status = "queued"
        job.error_message = None
        job.finished_at = None
        job.celery_task_id = None
        await self.commit()
        return job

    async def jobs(self, project_id: UUID) -> list[AiJob]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(AiJob)
                .where(
                    AiJob.channel_id == self.context.channel_id,
                    AiJob.project_id == project_id,
                    AiJob.type.in_(("image", "tts")),
                )
                .order_by(AiJob.created_at.desc())
            )
        )

    async def assets(self, project_id: UUID) -> list[Asset]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(Asset)
                .where(
                    Asset.channel_id == self.context.channel_id,
                    Asset.project_id == project_id,
                )
                .order_by(Asset.created_at.desc(), Asset.id)
            )
        )

    async def upload(
        self,
        project_id: UUID,
        scene_id: UUID | None,
        data: bytes,
        mime: str,
        license_note: str,
        reusable: bool,
    ) -> Asset:
        await self.authorize("editor")
        project = await self.project(project_id, write=True)
        if project.status != "assets":
            raise Conflict("Move the approved project to the asset stage before uploading")
        if not license_note.strip():
            raise Conflict("A license or ownership note is required")
        if scene_id is not None:
            await self._approved_scene(project_id, scene_id)
        storage = LocalStorageProvider(settings.asset_storage_path, settings.asset_max_bytes)
        stored = storage.put(self.context.channel_id, project_id, data, mime)
        asset = Asset(
            channel_id=self.context.channel_id,
            project_id=project_id,
            scene_id=scene_id,
            type="image" if mime == "image/png" else "audio",
            storage_key=stored.key,
            mime=mime,
            size_bytes=stored.size_bytes,
            checksum_sha256=stored.checksum_sha256,
            width=stored.width,
            height=stored.height,
            duration_ms=stored.duration_ms,
            origin="upload",
            provider="local",
            prompt="",
            status="generated",
            reusable=reusable,
            license_note=license_note.strip(),
        )
        self.session.add(asset)
        try:
            await self.commit()
        except Conflict:
            storage.delete(stored.key)
            raise
        return asset

    async def asset(self, project_id: UUID, asset_id: UUID) -> Asset:
        await self.authorize()
        asset = await self.session.scalar(
            select(Asset).where(
                Asset.channel_id == self.context.channel_id,
                Asset.project_id == project_id,
                Asset.id == asset_id,
            )
        )
        if asset is None:
            raise ChannelNotFound
        return asset

    async def review_asset(self, project_id: UUID, asset_id: UUID, status: str) -> Asset:
        await self.authorize("reviewer")
        await self.project(project_id, write=True)
        asset = await self.asset(project_id, asset_id)
        asset.status = status
        self.session.add(
            AuditLog(
                channel_id=self.context.channel_id,
                actor_id=self.user.id,
                action=f"asset.{status}",
                entity_type="asset",
                entity_id=asset.id,
            )
        )
        await self.commit()
        return asset

    async def usage(self, project_id: UUID) -> list[ProviderUsageRecord]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(ProviderUsageRecord)
                .where(
                    ProviderUsageRecord.channel_id == self.context.channel_id,
                    ProviderUsageRecord.project_id == project_id,
                )
                .order_by(ProviderUsageRecord.created_at.desc())
            )
        )

    async def subtitle_tracks(self, project_id: UUID) -> list[SubtitleTrack]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(SubtitleTrack)
                .where(
                    SubtitleTrack.channel_id == self.context.channel_id,
                    SubtitleTrack.project_id == project_id,
                )
                .order_by(SubtitleTrack.created_at.desc())
            )
        )

    async def save_subtitles(
        self, project_id: UUID, audio_asset_id: UUID, data: SubtitleTrackInput
    ) -> SubtitleTrack:
        await self.authorize("editor")
        await self.project(project_id, write=True)
        audio = await self.session.scalar(
            select(Asset).where(
                Asset.channel_id == self.context.channel_id,
                Asset.project_id == project_id,
                Asset.id == audio_asset_id,
                Asset.type == "audio",
            )
        )
        if audio is None or audio.duration_ms is None:
            raise ChannelNotFound
        cues = [SubtitleCue(cue.start_ms, cue.end_ms, cue.text) for cue in data.cues]
        try:
            validate_cues(cues, audio.duration_ms)
        except ValueError as exc:
            raise Conflict(str(exc)) from exc
        track = await self.session.scalar(
            select(SubtitleTrack).where(
                SubtitleTrack.channel_id == self.context.channel_id,
                SubtitleTrack.audio_asset_id == audio_asset_id,
            )
        )
        serialized = [
            {"startMs": cue.start_ms, "endMs": cue.end_ms, "text": cue.text} for cue in cues
        ]
        if track is None:
            track = SubtitleTrack(
                channel_id=self.context.channel_id,
                project_id=project_id,
                audio_asset_id=audio_asset_id,
                cues=serialized,
                source="manual",
            )
            self.session.add(track)
        else:
            track.cues = serialized
            track.source = "manual"
        await self.commit()
        return track
