import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    # Fetch server-generated timestamps on write; async sessions cannot lazy-load them later.
    __mapper_args__ = {"eager_defaults": True}

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
        onupdate=text("now()"),
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Channel(TimestampMixin, Base):
    __tablename__ = "channels"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="ck_channels_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    language: Mapped[str] = mapped_column(String(20), nullable=False, server_default="vi")
    timezone: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="Asia/Ho_Chi_Minh"
    )
    default_currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="VND")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")


class ChannelMember(TimestampMixin, Base):
    __tablename__ = "channel_members"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'editor', 'reviewer', 'viewer')", name="ck_member_role"),
        Index("ix_channel_members_user_id", "user_id"),
    )

    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)


class BrandProfile(TimestampMixin, Base):
    __tablename__ = "brand_profiles"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True
    )
    colors: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    fonts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    tone: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    audience: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    disclaimer_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class ChannelSettings(TimestampMixin, Base):
    __tablename__ = "channel_settings"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    video: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    publishing: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    ai: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class ContentCategory(TimestampMixin, Base):
    __tablename__ = "content_categories"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_categories_channel_id_id"),
        UniqueConstraint("channel_id", "slug", name="uq_categories_channel_slug"),
        ForeignKeyConstraint(
            ["channel_id", "parent_id"],
            ["content_categories.channel_id", "content_categories.id"],
            name="fk_categories_parent_same_channel",
        ),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_category_not_own_parent"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class VoiceProfile(TimestampMixin, Base):
    __tablename__ = "voice_profiles"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_voices_channel_id_id"),
        CheckConstraint("gender IN ('female', 'male', 'unspecified')", name="ck_voices_gender"),
        CheckConstraint(
            "accent IN ('northern', 'central', 'southern', 'unspecified')",
            name="ck_voices_accent",
        ),
        Index(
            "uq_voices_channel_default",
            "channel_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_voice_id: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False, server_default="vi")
    gender: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unspecified")
    accent: Mapped[str] = mapped_column(String(30), nullable=False, server_default="unspecified")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class VideoTemplate(TimestampMixin, Base):
    __tablename__ = "video_templates"
    __table_args__ = (UniqueConstraint("channel_id", "id", name="uq_templates_channel_id_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    engine_template_key: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    default_spec: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class SocialAccount(TimestampMixin, Base):
    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_social_channel_id_id"),
        CheckConstraint("platform IN ('tiktok', 'facebook', 'youtube')", name="ck_social_platform"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    handle: Mapped[str] = mapped_column(String(200), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="manual")


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_projects_channel_id_id"),
        CheckConstraint(
            "status IN ('idea', 'research', 'script_draft', 'in_review', 'approved', "
            "'assets', 'archived')",
            name="ck_projects_status",
        ),
        CheckConstraint("target_duration_sec BETWEEN 60 AND 90", name="ck_project_duration"),
        CheckConstraint(
            "creation_mode IN ('manual', 'auto')",
            name="ck_projects_creation_mode",
        ),
        ForeignKeyConstraint(
            ["channel_id", "current_script_version_id"],
            ["script_versions.channel_id", "script_versions.id"],
            name="fk_projects_current_script_same_channel",
            use_alter=True,
        ),
        Index("ix_projects_channel_status_created", "channel_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    idea: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    creation_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="manual"
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="idea")
    target_duration_sec: Mapped[int] = mapped_column(nullable=False, server_default="60")
    current_script_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiJob(Base):
    __tablename__ = "ai_jobs"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_ai_jobs_channel_id_id"),
        UniqueConstraint("channel_id", "idempotency_key", name="uq_ai_jobs_idempotency"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_ai_jobs_project_same_channel",
        ),
        CheckConstraint(
            "type IN ('research', 'script', 'pipeline', 'image', 'tts', 'subtitle')",
            name="ck_ai_jobs_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_ai_jobs_status",
        ),
        CheckConstraint("attempt >= 0 AND max_attempts > 0", name="ck_ai_jobs_attempt"),
        Index("ix_ai_jobs_channel_status_created", "channel_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)
    celery_task_id: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    attempt: Mapped[int] = mapped_column(nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(nullable=False, server_default="3")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Asset(TimestampMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_assets_channel_id_id"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_assets_project_same_channel",
        ),
        ForeignKeyConstraint(
            ["channel_id", "scene_id"],
            ["scenes.channel_id", "scenes.id"],
            ondelete="CASCADE",
            name="fk_assets_scene_same_channel",
        ),
        ForeignKeyConstraint(
            ["channel_id", "generated_by_job_id"],
            ["ai_jobs.channel_id", "ai_jobs.id"],
            name="fk_assets_job_same_channel",
        ),
        CheckConstraint("type IN ('image', 'audio')", name="ck_assets_type"),
        CheckConstraint("status IN ('generated', 'approved', 'rejected')", name="ck_assets_status"),
        CheckConstraint("size_bytes > 0", name="ck_assets_size_positive"),
        Index("ix_assets_channel_project_scene", "channel_id", "project_id", "scene_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scene_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    generated_by_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    mime: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column()
    height: Mapped[int | None] = mapped_column()
    duration_ms: Mapped[int | None] = mapped_column()
    origin: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ai")
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="generated")
    reusable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    license_note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class SubtitleTrack(TimestampMixin, Base):
    __tablename__ = "subtitle_tracks"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_subtitle_tracks_channel_id_id"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_subtitle_tracks_project_same_channel",
        ),
        ForeignKeyConstraint(
            ["channel_id", "audio_asset_id"],
            ["assets.channel_id", "assets.id"],
            ondelete="CASCADE",
            name="fk_subtitle_tracks_audio_same_channel",
        ),
        UniqueConstraint("channel_id", "audio_asset_id", name="uq_subtitle_tracks_audio"),
        CheckConstraint("language = 'vi'", name="ck_subtitle_tracks_language"),
        CheckConstraint("source IN ('tts_alignment', 'manual')", name="ck_subtitle_tracks_source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    audio_asset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, server_default="vi")
    cues: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    source: Mapped[str] = mapped_column(String(30), nullable=False)


class RenderJob(Base):
    __tablename__ = "render_jobs"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_render_jobs_channel_id_id"),
        UniqueConstraint("channel_id", "idempotency_key", name="uq_render_jobs_idempotency"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_render_jobs_project_same_channel",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'cancelling', 'cancelled', 'succeeded', 'failed')",
            name="ck_render_jobs_status",
        ),
        CheckConstraint("progress_pct BETWEEN 0 AND 100", name="ck_render_jobs_progress"),
        CheckConstraint("attempt > 0 AND max_attempts > 0", name="ck_render_jobs_attempt"),
        Index(
            "uq_render_jobs_active_project",
            "channel_id",
            "project_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running', 'cancelling')"),
        ),
        Index("ix_render_jobs_channel_project_created", "channel_id", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    progress_pct: Mapped[int] = mapped_column(nullable=False, server_default="0")
    attempt: Mapped[int] = mapped_column(nullable=False, server_default="1")
    max_attempts: Mapped[int] = mapped_column(nullable=False, server_default="3")
    retry_of_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("render_jobs.id", ondelete="SET NULL"), unique=True
    )
    source_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("render_jobs.id", ondelete="SET NULL")
    )
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    video_spec: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    asset_checksums: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(40), nullable=False)
    engine_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    celery_task_id: Mapped[str | None] = mapped_column(String(200))
    error_code: Mapped[int | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column(Text)
    output_key: Mapped[str | None] = mapped_column(Text)
    output_size_bytes: Mapped[int | None] = mapped_column()
    output_checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    output_duration_ms: Mapped[int | None] = mapped_column()
    render_seconds: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    cost_rate_per_minute: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    cost_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProviderUsageRecord(Base):
    __tablename__ = "provider_usage_records"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_provider_usage_channel_id_id"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_provider_usage_project_same_channel",
        ),
        ForeignKeyConstraint(
            ["channel_id", "job_id"],
            ["ai_jobs.channel_id", "ai_jobs.id"],
            ondelete="CASCADE",
            name="fk_provider_usage_job_same_channel",
        ),
        CheckConstraint("kind IN ('image', 'tts')", name="ck_provider_usage_kind"),
        CheckConstraint(
            "status IN ('started', 'completed', 'failed', 'unknown')",
            name="ck_provider_usage_status",
        ),
        Index("ix_provider_usage_channel_project", "channel_id", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="started")
    units: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    cost_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="USD")
    pricing_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    request_id: Mapped[str | None] = mapped_column(String(200))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductionCost(Base):
    __tablename__ = "production_costs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_production_costs_project_same_channel",
        ),
        ForeignKeyConstraint(
            ["channel_id", "usage_record_id"],
            ["provider_usage_records.channel_id", "provider_usage_records.id"],
            ondelete="CASCADE",
            name="fk_production_costs_usage_same_channel",
        ),
        CheckConstraint("category IN ('ai_image', 'tts')", name="ck_production_costs_category"),
        CheckConstraint("source = 'usage_record'", name="ck_production_costs_source"),
        UniqueConstraint("usage_record_id", name="uq_production_costs_usage_record"),
        Index("ix_production_costs_channel_project", "channel_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="USD")
    source: Mapped[str] = mapped_column(String(30), nullable=False, server_default="usage_record")
    usage_record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ScriptVersion(Base):
    __tablename__ = "script_versions"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_script_versions_channel_id_id"),
        UniqueConstraint("channel_id", "project_id", "version_no", name="uq_script_version_no"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_script_versions_project_same_channel",
        ),
        CheckConstraint(
            "status IN ('draft', 'in_review', 'approved', 'rejected')",
            name="ck_script_version_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    narration: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    origin: Mapped[str] = mapped_column(String(20), nullable=False, server_default="human")
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Scene(Base):
    __tablename__ = "scenes"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_scenes_channel_id_id"),
        UniqueConstraint("channel_id", "script_version_id", "order_no", name="uq_scene_order"),
        ForeignKeyConstraint(
            ["channel_id", "script_version_id"],
            ["script_versions.channel_id", "script_versions.id"],
            ondelete="CASCADE",
            name="fk_scenes_script_same_channel",
        ),
        CheckConstraint("order_no > 0", name="ck_scene_order_positive"),
        CheckConstraint("est_duration_ms > 0", name="ck_scene_duration_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    script_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_no: Mapped[int] = mapped_column(nullable=False)
    narration_text: Mapped[str] = mapped_column(Text, nullable=False)
    on_screen_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    visual_brief: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    est_duration_ms: Mapped[int] = mapped_column(nullable=False)
    claim_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_sources_channel_id_id"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_sources_project_same_channel",
        ),
        Index("ix_sources_channel_project", "channel_id", "project_id"),
        CheckConstraint(
            "source_type IN ('who', 'unicef', 'moh', 'hospital', 'association', 'paper', 'other')",
            name="ck_source_type",
        ),
        CheckConstraint(
            "credibility IN ('trusted', 'review', 'untrusted')", name="ck_source_credibility"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    publisher: Mapped[str] = mapped_column(String(240), nullable=False, server_default="")
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, server_default="other")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    excerpt: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    credibility: Mapped[str] = mapped_column(String(20), nullable=False, server_default="review")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default="{}"
    )


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        UniqueConstraint("channel_id", "id", name="uq_claims_channel_id_id"),
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_claims_project_same_channel",
        ),
        CheckConstraint("risk_level IN ('low', 'medium', 'high')", name="ck_claim_risk_level"),
        CheckConstraint(
            "status IN ('supported', 'unsupported', 'needs_review')", name="ck_claim_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, server_default="medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="needs_review")


class ClaimSource(Base):
    __tablename__ = "claim_sources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "claim_id"],
            ["claims.channel_id", "claims.id"],
            ondelete="CASCADE",
            name="fk_claim_sources_claim_same_channel",
        ),
        ForeignKeyConstraint(
            ["channel_id", "source_id"],
            ["sources.channel_id", "sources.id"],
            ondelete="CASCADE",
            name="fk_claim_sources_source_same_channel",
        ),
    )

    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    quote: Mapped[str] = mapped_column(Text, nullable=False)


class ProjectStatusHistory(Base):
    __tablename__ = "project_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_project_history_same_channel",
        ),
        Index("ix_project_history_channel_project", "channel_id", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str] = mapped_column(String(30), nullable=False)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
