import re
import unicodedata
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import (
    AiJob,
    Claim,
    ClaimSource,
    Project,
    ProjectStatusHistory,
    RenderJob,
    Scene,
    ScriptVersion,
    Source,
    User,
)
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext, ChannelNotFound, ChannelRole, require_channel_role
from app.modules.content_schemas import (
    ClaimCreate,
    ProjectCreate,
    ProjectUpdate,
    ScriptVersionCreate,
)


def normalize_source_quote(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def source_contains_quote(source: Source, quote: str) -> bool:
    normalized_quote = normalize_source_quote(quote)
    if not normalized_quote:
        return False

    excerpt = getattr(source, "excerpt", "")
    if normalized_quote in normalize_source_quote(excerpt if isinstance(excerpt, str) else ""):
        return True

    metadata = getattr(source, "metadata_json", {})
    if not isinstance(metadata, dict):
        return False
    cleaned_article = metadata.get("cleanedArticle")
    if not isinstance(cleaned_article, dict):
        return False
    paragraphs = cleaned_article.get("paragraphs")
    if not isinstance(paragraphs, list):
        return False
    return any(
        isinstance(paragraph, dict)
        and isinstance(paragraph.get("text"), str)
        and normalized_quote in normalize_source_quote(paragraph["text"])
        for paragraph in paragraphs
    )


class ContentService:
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
            raise Conflict("Content data conflicts with an existing record or reference") from exc

    async def project(self, project_id: UUID, lock: bool = False) -> Project:
        statement = select(Project).where(
            Project.channel_id == self.context.channel_id,
            Project.id == project_id,
        )
        if lock:
            statement = statement.with_for_update()
        project = await self.session.scalar(statement)
        if project is None:
            raise ChannelNotFound
        # Every mutation locks the project first, so this keeps deleted projects read-only.
        if lock and project.deleted_at is not None:
            raise Conflict("Deleted projects are read-only")
        return project

    async def list_projects(self) -> list[Project]:
        await self.authorize()
        result = await self.session.scalars(
            select(Project)
            .where(Project.channel_id == self.context.channel_id)
            .order_by(Project.updated_at.desc(), Project.id)
        )
        return list(result)

    async def create_project(self, data: ProjectCreate) -> Project:
        await self.authorize("editor")
        project = Project(
            channel_id=self.context.channel_id,
            created_by=self.user.id,
            **data.model_dump(),
        )
        self.session.add(project)
        await self.session.flush()
        self.session.add(
            ProjectStatusHistory(
                channel_id=self.context.channel_id,
                project_id=project.id,
                from_status="",
                to_status="idea",
                actor_id=self.user.id,
                reason="Project created",
            )
        )
        await self.commit()
        return project

    async def update_project(self, project_id: UUID, data: ProjectUpdate) -> Project:
        await self.authorize("editor")
        project = await self.project(project_id, lock=True)
        if project.status in ("approved", "assets", "archived"):
            raise Conflict("Approved, asset-stage, or archived projects are read-only")
        for name, value in data.model_dump(exclude_unset=True).items():
            if value is not None:
                setattr(project, name, value)
        await self.commit()
        return project

    async def delete_project(self, project_id: UUID) -> None:
        await self.authorize("editor")
        # Checked before locking too: a running pipeline holds the row lock until it finishes.
        await self._ensure_no_active_jobs(project_id)
        project = await self.project(project_id, lock=True)
        await self._ensure_no_active_jobs(project_id)
        project.deleted_at = datetime.now(UTC)
        await self.commit()

    async def _ensure_no_active_jobs(self, project_id: UUID) -> None:
        for model, statuses in (
            (AiJob, ("queued", "running")),
            (RenderJob, ("queued", "running", "cancelling")),
        ):
            active = await self.session.scalar(
                select(model.id)
                .where(
                    model.channel_id == self.context.channel_id,
                    model.project_id == project_id,
                    model.status.in_(statuses),
                )
                .limit(1)
            )
            if active is not None:
                raise Conflict("Wait for the running job to finish before deleting this project")

    async def transition(self, project_id: UUID, target: str, reason: str = "") -> Project:
        role: ChannelRole = "reviewer" if target == "assets" else "editor"
        await self.authorize(role)
        project = await self.project(project_id, lock=True)
        allowed: dict[str, set[str]] = {
            "idea": {"research", "archived"},
            "research": {"script_draft", "archived"},
            "script_draft": {"in_review", "research", "archived"},
            "in_review": {"script_draft", "archived"},
            "approved": {"assets", "script_draft", "archived"},
            "assets": {"archived"},
            "archived": set(),
        }
        if target not in allowed.get(project.status, set()):
            raise Conflict(f"Invalid project transition: {project.status} -> {target}")
        if target == "assets" and project.approved_at is None:
            raise Conflict("Only an approved script can move to the assets stage")
        old_status = project.status
        project.status = target
        if target != "approved":
            project.approved_at = None
            project.approved_by = None
        self.session.add(
            ProjectStatusHistory(
                channel_id=self.context.channel_id,
                project_id=project.id,
                from_status=old_status,
                to_status=target,
                actor_id=self.user.id,
                reason=reason,
            )
        )
        await self.commit()
        return project

    async def history(self, project_id: UUID) -> list[ProjectStatusHistory]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(ProjectStatusHistory)
                .where(
                    ProjectStatusHistory.channel_id == self.context.channel_id,
                    ProjectStatusHistory.project_id == project_id,
                )
                .order_by(ProjectStatusHistory.created_at, ProjectStatusHistory.id)
            )
        )

    async def create_job(
        self,
        project_id: UUID,
        job_type: str,
        payload: dict[str, object],
        idempotency_key: str | None,
    ) -> AiJob:
        await self.authorize("editor")
        project = await self.project(project_id, lock=True)
        if project.status in ("approved", "assets", "archived"):
            raise Conflict("This project cannot start an AI content job")
        if idempotency_key:
            existing = await self.session.scalar(
                select(AiJob).where(
                    AiJob.channel_id == self.context.channel_id,
                    AiJob.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                if existing.project_id != project_id or existing.type != job_type:
                    raise Conflict("Idempotency key was already used for another job")
                return existing
        job = AiJob(
            channel_id=self.context.channel_id,
            project_id=project_id,
            type=job_type,
            input=payload,
            idempotency_key=idempotency_key,
        )
        self.session.add(job)
        if job_type in ("research", "pipeline"):
            previous_status = project.status
            project.status = "research"
            project.approved_at = None
            if previous_status != "research":
                self.session.add(
                    ProjectStatusHistory(
                        channel_id=self.context.channel_id,
                        project_id=project.id,
                        from_status=previous_status,
                        to_status="research",
                        actor_id=self.user.id,
                        reason="Research job queued",
                    )
                )
        await self.commit()
        return job

    async def job(self, job_id: UUID) -> AiJob:
        await self.authorize()
        job = await self.session.scalar(
            select(AiJob).where(
                AiJob.channel_id == self.context.channel_id,
                AiJob.id == job_id,
            )
        )
        if job is None:
            raise ChannelNotFound
        return job

    async def list_jobs(self, project_id: UUID) -> list[AiJob]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(AiJob)
                .where(
                    AiJob.channel_id == self.context.channel_id,
                    AiJob.project_id == project_id,
                )
                .order_by(AiJob.created_at.desc())
            )
        )

    async def sources(self, project_id: UUID) -> list[Source]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(Source)
                .where(
                    Source.channel_id == self.context.channel_id,
                    Source.project_id == project_id,
                )
                .order_by(Source.accessed_at.desc(), Source.id)
            )
        )

    async def delete_source(self, project_id: UUID, source_id: UUID) -> None:
        await self.authorize("editor")
        await self.project(project_id, lock=True)
        source = await self.session.scalar(
            select(Source).where(
                Source.channel_id == self.context.channel_id,
                Source.project_id == project_id,
                Source.id == source_id,
            )
        )
        if source is None:
            raise ChannelNotFound
        cited = await self.session.scalar(
            select(ClaimSource).where(
                ClaimSource.channel_id == self.context.channel_id,
                ClaimSource.source_id == source.id,
            )
        )
        if cited is not None:
            raise Conflict("A source linked to a claim cannot be deleted")
        await self.session.delete(source)
        await self.commit()

    async def claims(
        self, project_id: UUID
    ) -> list[tuple[Claim, list[tuple[Source, ClaimSource]]]]:
        await self.authorize()
        await self.project(project_id)
        claims = list(
            await self.session.scalars(
                select(Claim)
                .where(
                    Claim.channel_id == self.context.channel_id,
                    Claim.project_id == project_id,
                )
                .order_by(Claim.id)
            )
        )
        result = []
        for claim in claims:
            links = await self.session.execute(
                select(Source, ClaimSource)
                .join(
                    ClaimSource,
                    (ClaimSource.channel_id == Source.channel_id)
                    & (ClaimSource.source_id == Source.id),
                )
                .where(
                    ClaimSource.channel_id == self.context.channel_id,
                    ClaimSource.claim_id == claim.id,
                )
            )
            result.append((claim, [(source, link) for source, link in links]))
        return result

    async def create_claim(self, project_id: UUID, data: ClaimCreate) -> Claim:
        await self.authorize("editor")
        await self.project(project_id, lock=True)
        source = await self.session.scalar(
            select(Source).where(
                Source.channel_id == self.context.channel_id,
                Source.project_id == project_id,
                Source.id == data.source_id,
            )
        )
        if source is None:
            raise ChannelNotFound
        existing_claims = list(await self.session.scalars(
            select(Claim.text).where(
                Claim.channel_id == self.context.channel_id,
                Claim.project_id == project_id,
            )
        ))
        normalized_text = re.sub(r"\s+", " ", data.text.strip()).casefold()
        if any(
            re.sub(r"\s+", " ", existing_text.strip()).casefold() == normalized_text
            for existing_text in existing_claims
        ):
            raise Conflict("Claim này đã trùng nội dung với một claim hiện có trong dự án")
        if not source_contains_quote(source, data.quote):
            raise Conflict("Trích dẫn không khớp nguyên văn với nội dung nguồn đã crawl")
        claim = Claim(
            channel_id=self.context.channel_id,
            project_id=project_id,
            text=data.text.strip(),
            risk_level=data.risk_level,
            status="needs_review",
        )
        self.session.add(claim)
        await self.session.flush()
        self.session.add(
            ClaimSource(
                channel_id=self.context.channel_id,
                claim_id=claim.id,
                source_id=source.id,
                quote=data.quote.strip(),
            )
        )
        await self.commit()
        return claim

    async def review_claim(self, project_id: UUID, claim_id: UUID, status: str) -> Claim:
        await self.authorize("reviewer")
        await self.project(project_id, lock=True)
        claim = await self.session.scalar(
            select(Claim).where(
                Claim.channel_id == self.context.channel_id,
                Claim.project_id == project_id,
                Claim.id == claim_id,
            )
        )
        if claim is None:
            raise ChannelNotFound
        link = await self.session.scalar(
            select(ClaimSource).where(
                ClaimSource.channel_id == self.context.channel_id,
                ClaimSource.claim_id == claim.id,
            )
        )
        source = (
            await self.session.scalar(
                select(Source).where(
                    Source.channel_id == self.context.channel_id,
                    Source.id == link.source_id,
                )
            )
            if link is not None
            else None
        )
        if status == "supported":
            if link is None or source is None:
                raise Conflict("Claim chưa được gắn với nguồn trích dẫn")
            if source.credibility != "trusted":
                raise Conflict("Nguồn của claim chưa được đánh dấu Trusted")
            if not source_contains_quote(source, link.quote):
                raise Conflict("Trích dẫn không khớp nguyên văn với nội dung nguồn đã crawl")
        claim.status = status
        await self.commit()
        return claim

    async def versions(self, project_id: UUID) -> list[ScriptVersion]:
        await self.authorize()
        await self.project(project_id)
        return list(
            await self.session.scalars(
                select(ScriptVersion)
                .where(
                    ScriptVersion.channel_id == self.context.channel_id,
                    ScriptVersion.project_id == project_id,
                )
                .order_by(ScriptVersion.version_no.desc())
            )
        )

    async def version(self, project_id: UUID, version_id: UUID) -> ScriptVersion:
        await self.authorize()
        version = await self.session.scalar(
            select(ScriptVersion).where(
                ScriptVersion.channel_id == self.context.channel_id,
                ScriptVersion.project_id == project_id,
                ScriptVersion.id == version_id,
            )
        )
        if version is None:
            raise ChannelNotFound
        return version

    async def version_scenes(self, version_id: UUID) -> list[Scene]:
        return list(
            await self.session.scalars(
                select(Scene)
                .where(
                    Scene.channel_id == self.context.channel_id,
                    Scene.script_version_id == version_id,
                )
                .order_by(Scene.order_no)
            )
        )

    async def create_version(
        self, project_id: UUID, data: ScriptVersionCreate, origin: str = "human"
    ) -> ScriptVersion:
        await self.authorize("editor")
        project = await self.project(project_id, lock=True)
        if project.status in ("approved", "assets", "archived"):
            raise Conflict("Create a new editable draft before changing an approved script")
        claim_ids = {claim_id for scene in data.scenes for claim_id in scene.claim_ids}
        known_claims = set(
            await self.session.scalars(
                select(Claim.id).where(
                    Claim.channel_id == self.context.channel_id,
                    Claim.project_id == project_id,
                    Claim.id.in_(claim_ids),
                )
            )
        )
        if claim_ids != known_claims:
            raise Conflict("Every scene must reference claims belonging to this project")
        latest_no = await self.session.scalar(
            select(func.max(ScriptVersion.version_no)).where(
                ScriptVersion.channel_id == self.context.channel_id,
                ScriptVersion.project_id == project_id,
            )
        )
        narration = "\n\n".join(scene.narration_text.strip() for scene in data.scenes)
        version = ScriptVersion(
            channel_id=self.context.channel_id,
            project_id=project_id,
            version_no=(latest_no or 0) + 1,
            title=data.title.strip(),
            narration=narration,
            status="draft",
            origin=origin,
            notes=data.notes,
            created_by=self.user.id,
        )
        self.session.add(version)
        await self.session.flush()
        for order_no, scene_data in enumerate(data.scenes, 1):
            narration_text = scene_data.narration_text.strip()
            self.session.add(
                Scene(
                    channel_id=self.context.channel_id,
                    script_version_id=version.id,
                    order_no=order_no,
                    **scene_data.model_dump(
                        exclude={"claim_ids", "narration_text", "on_screen_text"}
                    ),
                    narration_text=narration_text,
                    on_screen_text=narration_text,
                    claim_ids=[str(claim_id) for claim_id in scene_data.claim_ids],
                )
            )
        project.current_script_version_id = version.id
        old_status = project.status
        project.status = "script_draft"
        project.approved_at = None
        project.approved_by = None
        if old_status != "script_draft":
            self.session.add(
                ProjectStatusHistory(
                    channel_id=self.context.channel_id,
                    project_id=project.id,
                    from_status=old_status,
                    to_status="script_draft",
                    actor_id=self.user.id,
                    reason=f"Created script version {version.version_no}",
                )
            )
        await self.commit()
        return version

    async def submit_version(self, project_id: UUID, version_id: UUID) -> ScriptVersion:
        await self.authorize("editor")
        project = await self.project(project_id, lock=True)
        version = await self.version(project_id, version_id)
        if project.current_script_version_id != version.id or version.status != "draft":
            raise Conflict("Only the current draft version can be submitted")
        version.status = "in_review"
        previous_status = project.status
        project.status = "in_review"
        self.session.add(
            ProjectStatusHistory(
                channel_id=self.context.channel_id,
                project_id=project.id,
                from_status=previous_status,
                to_status="in_review",
                actor_id=self.user.id,
                reason=f"Submitted script version {version.version_no} for review",
            )
        )
        await self.commit()
        return version

    async def decide_review(
        self, project_id: UUID, version_id: UUID, decision: str, comment: str = ""
    ) -> ScriptVersion:
        await self.authorize("reviewer")
        project = await self.project(project_id, lock=True)
        version = await self.version(project_id, version_id)
        if project.current_script_version_id != version.id or version.status != "in_review":
            raise Conflict("Only the current submitted version can be reviewed")
        if decision == "approve":
            scenes = await self.version_scenes(version.id)
            if not 6 <= len(scenes) <= 10:
                raise Conflict("An approved script must contain 6–10 scenes")
            total_duration = sum(scene.est_duration_ms for scene in scenes)
            if not 60_000 <= total_duration <= 90_000:
                raise Conflict("An approved script must be 60–90 seconds long")
            used_ids = {UUID(claim_id) for scene in scenes for claim_id in scene.claim_ids}
            claims = list(
                await self.session.scalars(
                    select(Claim).where(
                        Claim.channel_id == self.context.channel_id,
                        Claim.project_id == project_id,
                        Claim.id.in_(used_ids),
                    )
                )
            )
            if (
                not claims
                or len(claims) != len(used_ids)
                or any(claim.status != "supported" for claim in claims)
            ):
                raise Conflict("Every script claim must be confirmed by a reviewer")
            for claim in claims:
                evidence = await self.session.scalar(
                    select(ClaimSource).where(
                        ClaimSource.channel_id == self.context.channel_id,
                        ClaimSource.claim_id == claim.id,
                    )
                )
                source = (
                    await self.session.scalar(
                        select(Source).where(
                            Source.channel_id == self.context.channel_id,
                            Source.id == evidence.source_id,
                        )
                    )
                    if evidence is not None
                    else None
                )
                if (
                    evidence is None
                    or source is None
                    or source.credibility != "trusted"
                    or not source_contains_quote(source, evidence.quote)
                ):
                    raise Conflict(
                        "All approved script claims must retain verified source evidence"
                    )
            version.status = "approved"
            previous_status = project.status
            project.status = "approved"
            project.approved_by = self.user.id
            project.approved_at = datetime.now(UTC)
            self.session.add(
                ProjectStatusHistory(
                    channel_id=self.context.channel_id,
                    project_id=project.id,
                    from_status=previous_status,
                    to_status="approved",
                    actor_id=self.user.id,
                    reason=comment,
                )
            )
        else:
            version.status = "rejected"
            project.status = "script_draft"
            self.session.add(
                ProjectStatusHistory(
                    channel_id=self.context.channel_id,
                    project_id=project.id,
                    from_status="in_review",
                    to_status="script_draft",
                    actor_id=self.user.id,
                    reason=comment,
                )
            )
        await self.commit()
        return version
