"""render jobs

Revision ID: d8a9e3f40520
Revises: 4a3d1f8c2b70
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d8a9e3f40520"
down_revision: str | Sequence[str] | None = "4a3d1f8c2b70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "render_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "requested_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("progress_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column(
            "retry_of_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("render_jobs.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column(
            "source_job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("render_jobs.id", ondelete="SET NULL"),
        ),
        sa.Column("operation", sa.String(20), nullable=False),
        sa.Column("idempotency_key", sa.String(200)),
        sa.Column("video_spec", postgresql.JSONB(), nullable=False),
        sa.Column("asset_checksums", postgresql.JSONB(), nullable=False),
        sa.Column("engine_version", sa.String(40), nullable=False),
        sa.Column("engine_digest", sa.String(64), nullable=False),
        sa.Column("celery_task_id", sa.String(200)),
        sa.Column("error_code", sa.Integer()),
        sa.Column("error_message", sa.Text()),
        sa.Column("output_key", sa.Text()),
        sa.Column("output_size_bytes", sa.Integer()),
        sa.Column("output_checksum_sha256", sa.String(64)),
        sa.Column("output_duration_ms", sa.Integer()),
        sa.Column("render_seconds", sa.Numeric(14, 3)),
        sa.Column("cost_rate_per_minute", sa.Numeric(14, 4)),
        sa.Column("cost_amount", sa.Numeric(14, 4)),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_render_jobs_project_same_channel",
        ),
        sa.UniqueConstraint("channel_id", "id", name="uq_render_jobs_channel_id_id"),
        sa.UniqueConstraint("channel_id", "idempotency_key", name="uq_render_jobs_idempotency"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="ck_render_jobs_status"
        ),
        sa.CheckConstraint("progress_pct BETWEEN 0 AND 100", name="ck_render_jobs_progress"),
        sa.CheckConstraint("attempt > 0 AND max_attempts > 0", name="ck_render_jobs_attempt"),
    )
    op.create_index(
        "ix_render_jobs_channel_project_created",
        "render_jobs",
        ["channel_id", "project_id", "created_at"],
    )
    op.create_index(
        "uq_render_jobs_active_project",
        "render_jobs",
        ["channel_id", "project_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("uq_render_jobs_active_project", table_name="render_jobs")
    op.drop_index("ix_render_jobs_channel_project_created", table_name="render_jobs")
    op.drop_table("render_jobs")
