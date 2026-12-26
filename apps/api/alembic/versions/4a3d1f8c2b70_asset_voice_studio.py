"""asset and voice studio

Revision ID: 4a3d1f8c2b70
Revises: 97a50fce2a31
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "4a3d1f8c2b70"
down_revision: str | Sequence[str] | None = "97a50fce2a31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "voice_profiles",
        sa.Column("gender", sa.String(20), server_default="unspecified", nullable=False),
    )
    op.add_column(
        "voice_profiles",
        sa.Column("accent", sa.String(30), server_default="unspecified", nullable=False),
    )
    op.create_check_constraint(
        "ck_voices_gender", "voice_profiles", "gender IN ('female', 'male', 'unspecified')"
    )
    op.create_check_constraint(
        "ck_voices_accent",
        "voice_profiles",
        "accent IN ('northern', 'central', 'southern', 'unspecified')",
    )
    op.add_column("ai_jobs", sa.Column("attempt", sa.Integer(), server_default="0", nullable=False))
    op.add_column(
        "ai_jobs", sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False)
    )
    op.drop_constraint("ck_ai_jobs_type", "ai_jobs", type_="check")
    op.create_check_constraint(
        "ck_ai_jobs_type", "ai_jobs", "type IN ('research', 'script', 'image', 'tts', 'subtitle')"
    )
    op.create_check_constraint("ck_ai_jobs_attempt", "ai_jobs", "attempt >= 0 AND max_attempts > 0")

    op.create_table(
        "assets",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scene_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("generated_by_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("mime", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("checksum_sha256", sa.String(64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("origin", sa.String(20), server_default="ai", nullable=False),
        sa.Column("provider", sa.String(100), nullable=False),
        sa.Column("prompt", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="generated", nullable=False),
        sa.Column("reusable", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("license_note", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("type IN ('image', 'audio')", name="ck_assets_type"),
        sa.CheckConstraint(
            "status IN ('generated', 'approved', 'rejected')", name="ck_assets_status"
        ),
        sa.CheckConstraint("size_bytes > 0", name="ck_assets_size_positive"),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_assets_project_same_channel",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "scene_id"],
            ["scenes.channel_id", "scenes.id"],
            ondelete="CASCADE",
            name="fk_assets_scene_same_channel",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "generated_by_job_id"],
            ["ai_jobs.channel_id", "ai_jobs.id"],
            name="fk_assets_job_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_assets_channel_id_id"),
        sa.UniqueConstraint("storage_key", name="uq_assets_storage_key"),
    )
    op.create_index(
        "ix_assets_channel_project_scene", "assets", ["channel_id", "project_id", "scene_id"]
    )

    op.create_table(
        "subtitle_tracks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("audio_asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("language", sa.String(10), server_default="vi", nullable=False),
        sa.Column("cues", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("language = 'vi'", name="ck_subtitle_tracks_language"),
        sa.CheckConstraint(
            "source IN ('tts_alignment', 'manual')", name="ck_subtitle_tracks_source"
        ),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_subtitle_tracks_project_same_channel",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "audio_asset_id"],
            ["assets.channel_id", "assets.id"],
            ondelete="CASCADE",
            name="fk_subtitle_tracks_audio_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_subtitle_tracks_channel_id_id"),
        sa.UniqueConstraint("channel_id", "audio_asset_id", name="uq_subtitle_tracks_audio"),
    )

    op.create_table(
        "provider_usage_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(100), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="started", nullable=False),
        sa.Column("units", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("cost_amount", sa.Numeric(14, 4), nullable=True),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("pricing_snapshot", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("request_id", sa.String(200), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('image', 'tts')", name="ck_provider_usage_kind"),
        sa.CheckConstraint(
            "status IN ('started', 'completed', 'failed', 'unknown')",
            name="ck_provider_usage_status",
        ),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_provider_usage_project_same_channel",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "job_id"],
            ["ai_jobs.channel_id", "ai_jobs.id"],
            ondelete="CASCADE",
            name="fk_provider_usage_job_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_provider_usage_channel_id_id"),
    )
    op.create_index(
        "ix_provider_usage_channel_project",
        "provider_usage_records",
        ["channel_id", "project_id", "created_at"],
    )

    op.create_table(
        "production_costs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("amount", sa.Numeric(14, 4), nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("source", sa.String(30), server_default="usage_record", nullable=False),
        sa.Column("usage_record_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("category IN ('ai_image', 'tts')", name="ck_production_costs_category"),
        sa.CheckConstraint("source = 'usage_record'", name="ck_production_costs_source"),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_production_costs_project_same_channel",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "usage_record_id"],
            ["provider_usage_records.channel_id", "provider_usage_records.id"],
            ondelete="CASCADE",
            name="fk_production_costs_usage_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("usage_record_id", name="uq_production_costs_usage_record"),
    )
    op.create_index(
        "ix_production_costs_channel_project", "production_costs", ["channel_id", "project_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_production_costs_channel_project", table_name="production_costs")
    op.drop_table("production_costs")
    op.drop_index("ix_provider_usage_channel_project", table_name="provider_usage_records")
    op.drop_table("provider_usage_records")
    op.drop_table("subtitle_tracks")
    op.drop_index("ix_assets_channel_project_scene", table_name="assets")
    op.drop_table("assets")
    op.drop_constraint("ck_ai_jobs_attempt", "ai_jobs", type_="check")
    op.drop_constraint("ck_ai_jobs_type", "ai_jobs", type_="check")
    op.create_check_constraint("ck_ai_jobs_type", "ai_jobs", "type IN ('research', 'script')")
    op.drop_column("ai_jobs", "max_attempts")
    op.drop_column("ai_jobs", "attempt")
    op.drop_constraint("ck_voices_accent", "voice_profiles", type_="check")
    op.drop_constraint("ck_voices_gender", "voice_profiles", type_="check")
    op.drop_column("voice_profiles", "accent")
    op.drop_column("voice_profiles", "gender")
