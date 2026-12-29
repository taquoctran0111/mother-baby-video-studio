import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.models import (
    Asset,
    AuditLog,
    BrandProfile,
    ChannelSettings,
    Project,
    RenderJob,
    Scene,
    ScriptVersion,
    SubtitleTrack,
    User,
)
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext, ChannelNotFound, ChannelRole, require_channel_role
from app.modules.video_engine_version import engine_digest
from app.modules.video_spec import build_video_spec


class VideoService:
    def __init__(self, session: AsyncSession, user: User, context: ChannelContext):
        self.session = session
        self.user = user
        self.context = context

    async def authorize(self, role: ChannelRole = "viewer") -> None:
        await require_channel_role(self.session, self.user.id, self.context.channel_id, role)

    async def project(self, project_id: UUID, lock: bool = False) -> Project:
        query = select(Project).where(
            Project.channel_id == self.context.channel_id, Project.id == project_id
        )
        project = await self.session.scalar(query.with_for_update() if lock else query)
        if project is None:
            raise ChannelNotFound
        if lock and project.deleted_at is not None:
            raise Conflict("Deleted projects are read-only")
        return project

    async def spec(
        self, project_id: UUID, lock: bool = False
    ) -> tuple[dict[str, Any], dict[str, str]]:
        project = await self.project(project_id, lock=lock)
        version = await self.session.scalar(
            select(ScriptVersion).where(
                ScriptVersion.channel_id == self.context.channel_id,
                ScriptVersion.project_id == project_id,
                ScriptVersion.id == project.current_script_version_id,
                ScriptVersion.status == "approved",
            )
        )
        if version is None:
            raise Conflict("Current approved script is required")
        scenes = list(
            await self.session.scalars(
                select(Scene)
                .where(
                    Scene.channel_id == self.context.channel_id,
                    Scene.script_version_id == version.id,
                )
                .order_by(Scene.order_no)
            )
        )
        asset_query = (
            select(Asset)
            .where(
                Asset.channel_id == self.context.channel_id,
                Asset.project_id == project_id,
            )
            .order_by(Asset.created_at.desc(), Asset.id.desc())
        )
        track_query = select(SubtitleTrack).where(
            SubtitleTrack.channel_id == self.context.channel_id,
            SubtitleTrack.project_id == project_id,
        )
        assets = list(
            await self.session.scalars(asset_query.with_for_update() if lock else asset_query)
        )
        tracks = list(
            await self.session.scalars(track_query.with_for_update() if lock else track_query)
        )
        brand = await self.session.get(BrandProfile, self.context.channel_id, with_for_update=lock)
        channel_settings = await self.session.get(
            ChannelSettings, self.context.channel_id, with_for_update=lock
        )
        try:
            spec = build_video_spec(
                project,
                version,
                scenes,
                assets,
                tracks,
                brand,
                channel_settings.video if channel_settings else None,
            )
        except ValueError as exc:
            raise Conflict(str(exc)) from exc
        checksums = {
            str(item.id): item.checksum_sha256 for item in assets if str(item.id) in spec["assets"]
        }
        return spec, checksums

    async def job(self, project_id: UUID, job_id: UUID, lock: bool = False) -> RenderJob:
        query = select(RenderJob).where(
            RenderJob.channel_id == self.context.channel_id,
            RenderJob.project_id == project_id,
            RenderJob.id == job_id,
        )
        job = await self.session.scalar(query.with_for_update() if lock else query)
        if job is None:
            raise ChannelNotFound
        return job

    async def jobs(self, project_id: UUID) -> list[RenderJob]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(RenderJob)
                .where(
                    RenderJob.channel_id == self.context.channel_id,
                    RenderJob.project_id == project_id,
                )
                .order_by(RenderJob.created_at.desc(), RenderJob.id.desc())
            )
        )

    async def create(
        self,
        project_id: UUID,
        previous_id: UUID | None = None,
        retry: bool = False,
        idempotency_key: str | None = None,
    ) -> RenderJob:
        await self.authorize("editor")
        project = await self.project(project_id, lock=True)
        if project.status != "assets":
            raise Conflict("Project must be in the asset stage")
        operation = "retry" if retry else "rerender" if previous_id else "render"
        if idempotency_key:
            existing = await self.session.scalar(
                select(RenderJob).where(
                    RenderJob.channel_id == self.context.channel_id,
                    RenderJob.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                if (
                    existing.project_id != project_id
                    or existing.operation != operation
                    or existing.source_job_id != previous_id
                ):
                    raise Conflict("Idempotency key was already used for a different request")
                return existing
        digest = engine_digest()
        active = await self.session.scalar(
            select(RenderJob.id).where(
                RenderJob.channel_id == self.context.channel_id,
                RenderJob.project_id == project_id,
                RenderJob.status.in_(("queued", "running", "cancelling")),
            )
        )
        if active is not None:
            raise Conflict("A render job is already active for this project")
        if previous_id is None:
            spec, checksums = await self.spec(project_id, lock=True)
            attempt = 1
        else:
            previous = await self.job(project_id, previous_id, lock=True)
            if retry and (previous.status != "failed" or previous.error_code not in (4, 5)):
                raise Conflict("Only render or timeout failures can be retried")
            if retry and previous.attempt >= previous.max_attempts:
                raise Conflict("Render job has reached its retry limit")
            if (
                retry
                and await self.session.scalar(
                    select(RenderJob.id).where(RenderJob.retry_of_id == previous.id)
                )
                is not None
            ):
                raise Conflict("This render attempt has already been retried")
            spec, checksums = deepcopy(previous.video_spec), dict(previous.asset_checksums)
            attempt = previous.attempt + 1 if retry else 1
            if (
                previous.engine_version != settings.render_engine_version
                or previous.engine_digest != digest
            ):
                raise Conflict("The original engine version is unavailable")
        job = RenderJob(
            channel_id=self.context.channel_id,
            project_id=project_id,
            requested_by=self.user.id,
            status="queued",
            progress_pct=0,
            attempt=attempt,
            max_attempts=3,
            retry_of_id=previous_id if retry else None,
            source_job_id=previous_id,
            operation=operation,
            idempotency_key=idempotency_key,
            video_spec=spec,
            asset_checksums=checksums,
            engine_version=settings.render_engine_version,
            engine_digest=digest,
            cost_rate_per_minute=settings.render_cost_per_minute_usd,
        )
        self.session.add(job)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise Conflict("A render job is already active for this project") from exc
        await self.session.refresh(job)
        return job

    async def cancel(self, project_id: UUID, job_id: UUID) -> RenderJob:
        await self.authorize("editor")
        await self.project(project_id, lock=True)
        job = await self.job(project_id, job_id, lock=True)
        if job.status in ("cancelling", "cancelled"):
            return job
        if job.status not in ("queued", "running"):
            raise Conflict("Only an active render can be cancelled")
        if job.status == "queued":
            job.status = "cancelled"
            job.finished_at = datetime.now(UTC)
        else:
            job.status = "cancelling"
        self.session.add(
            AuditLog(
                channel_id=self.context.channel_id,
                actor_id=self.user.id,
                action="video.cancelled",
                entity_type="render_job",
                entity_id=job.id,
            )
        )
        await self.session.commit()
        return job

    async def _reviewable(self, project_id: UUID, job_id: UUID) -> RenderJob:
        project = await self.project(project_id, lock=True)
        job = await self.job(project_id, job_id, lock=True)
        if job.status != "succeeded" or not job.output_key:
            raise Conflict("Only a successfully rendered video can be reviewed")
        version = await self.session.scalar(
            select(ScriptVersion)
            .where(
                ScriptVersion.channel_id == self.context.channel_id,
                ScriptVersion.project_id == project_id,
                ScriptVersion.id == project.current_script_version_id,
                ScriptVersion.status == "approved",
            )
            .with_for_update()
        )
        if (
            project.status != "assets"
            or version is None
            or str(version.id) != job.video_spec["meta"]["scriptVersionId"]
        ):
            raise Conflict("The approved script for this render is no longer current")
        if set(job.asset_checksums) != set(job.video_spec["assets"]):
            raise Conflict("The render asset snapshot is incomplete")
        try:
            refs = [UUID(ref) for ref in job.asset_checksums]
        except ValueError as exc:
            raise Conflict("The render asset snapshot is invalid") from exc
        assets = list(
            await self.session.scalars(
                select(Asset)
                .where(
                    Asset.channel_id == self.context.channel_id,
                    Asset.project_id == project_id,
                    Asset.id.in_(refs),
                )
                .with_for_update()
            )
        )
        if len(assets) != len(refs) or any(
            asset.status != "approved"
            or asset.checksum_sha256 != job.asset_checksums[str(asset.id)]
            for asset in assets
        ):
            raise Conflict("The render's approved assets are no longer available")
        expected = f"{job.channel_id}/{job.project_id}/{job.id}.mp4"
        if job.output_key != expected or not job.output_checksum_sha256:
            raise Conflict("The rendered video metadata is invalid")
        path = (
            settings.render_storage_path
            / str(job.channel_id)
            / str(job.project_id)
            / f"{job.id}.mp4"
        )

        def checksum(file: Path) -> str:
            digest = sha256()
            with file.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest()

        try:
            actual = await asyncio.to_thread(checksum, path)
        except OSError as exc:
            raise Conflict("The rendered video file is unavailable") from exc
        if actual != job.output_checksum_sha256:
            raise Conflict("The rendered video file has changed")
        return job

    async def require_publishable(self, project_id: UUID, job_id: UUID) -> RenderJob:
        await self.authorize()
        job = await self._reviewable(project_id, job_id)
        if job.reviewed_by is None or job.reviewed_at is None:
            raise Conflict("The rendered video requires reviewer approval")
        return job

    async def video_status(self, project_id: UUID) -> dict[str, Any]:
        jobs = await self.jobs(project_id)
        if not jobs:
            return {"state": "not_rendered", "jobId": None, "publishable": False}
        job = jobs[0]
        state = job.status
        if state == "succeeded":
            state = "in_review"
            if job.reviewed_by is not None and job.reviewed_at is not None:
                try:
                    await self.require_publishable(project_id, job.id)
                except Conflict:
                    state = "stale"
                else:
                    state = "approved"
        return {"state": state, "jobId": str(job.id), "publishable": state == "approved"}

    async def approve(self, project_id: UUID, job_id: UUID) -> RenderJob:
        await self.authorize("reviewer")
        job = await self._reviewable(project_id, job_id)
        job.reviewed_by = self.user.id
        job.reviewed_at = datetime.now(UTC)
        self.session.add(
            AuditLog(
                channel_id=self.context.channel_id,
                actor_id=self.user.id,
                action="video.approved",
                entity_type="render_job",
                entity_id=job.id,
            )
        )
        await self.session.commit()
        return job
