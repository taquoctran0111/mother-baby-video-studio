"""content and research studio

Revision ID: 97a50fce2a31
Revises: b71abcad9a74
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "97a50fce2a31"
down_revision: str | Sequence[str] | None = "b71abcad9a74"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

jsonb = postgresql.JSONB()


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("idea", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(30), server_default="idea", nullable=False),
        sa.Column("target_duration_sec", sa.Integer(), server_default="60", nullable=False),
        sa.Column("current_script_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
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
        sa.CheckConstraint(
            "status IN ('idea', 'research', 'script_draft', 'in_review', "
            "'approved', 'assets', 'archived')",
            name="ck_projects_status",
        ),
        sa.CheckConstraint("target_duration_sec BETWEEN 60 AND 90", name="ck_project_duration"),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_projects_channel_id_id"),
    )
    op.create_index(
        "ix_projects_channel_status_created", "projects", ["channel_id", "status", "created_at"]
    )

    op.create_table(
        "ai_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("input", jsonb, server_default="{}", nullable=False),
        sa.Column("output", jsonb, nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("celery_task_id", sa.String(200), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("type IN ('research', 'script')", name="ck_ai_jobs_type"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_ai_jobs_status",
        ),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_ai_jobs_project_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_ai_jobs_channel_id_id"),
        sa.UniqueConstraint("channel_id", "idempotency_key", name="uq_ai_jobs_idempotency"),
    )
    op.create_index(
        "ix_ai_jobs_channel_status_created", "ai_jobs", ["channel_id", "status", "created_at"]
    )

    op.create_table(
        "script_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("narration", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("origin", sa.String(20), server_default="human", nullable=False),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'in_review', 'approved', 'rejected')",
            name="ck_script_version_status",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_script_versions_project_same_channel",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_script_versions_channel_id_id"),
        sa.UniqueConstraint("channel_id", "project_id", "version_no", name="uq_script_version_no"),
    )
    op.create_foreign_key(
        "fk_projects_current_script_same_channel",
        "projects",
        "script_versions",
        ["channel_id", "current_script_version_id"],
        ["channel_id", "id"],
    )

    op.create_table(
        "scenes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("script_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_no", sa.Integer(), nullable=False),
        sa.Column("narration_text", sa.Text(), nullable=False),
        sa.Column("on_screen_text", sa.Text(), server_default="", nullable=False),
        sa.Column("visual_brief", sa.Text(), server_default="", nullable=False),
        sa.Column("est_duration_ms", sa.Integer(), nullable=False),
        sa.Column("claim_ids", jsonb, server_default="[]", nullable=False),
        sa.CheckConstraint("order_no > 0", name="ck_scene_order_positive"),
        sa.CheckConstraint("est_duration_ms > 0", name="ck_scene_duration_positive"),
        sa.ForeignKeyConstraint(
            ["channel_id", "script_version_id"],
            ["script_versions.channel_id", "script_versions.id"],
            ondelete="CASCADE",
            name="fk_scenes_script_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_scenes_channel_id_id"),
        sa.UniqueConstraint("channel_id", "script_version_id", "order_no", name="uq_scene_order"),
    )

    op.create_table(
        "sources",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("publisher", sa.String(240), server_default="", nullable=False),
        sa.Column("source_type", sa.String(30), server_default="other", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "accessed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("excerpt", sa.Text(), server_default="", nullable=False),
        sa.Column("credibility", sa.String(20), server_default="review", nullable=False),
        sa.Column("metadata", jsonb, server_default="{}", nullable=False),
        sa.CheckConstraint(
            "source_type IN ('who', 'unicef', 'moh', 'hospital', 'association', 'paper', 'other')",
            name="ck_source_type",
        ),
        sa.CheckConstraint(
            "credibility IN ('trusted', 'review', 'untrusted')", name="ck_source_credibility"
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_sources_project_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_sources_channel_id_id"),
    )
    op.create_index("ix_sources_channel_project", "sources", ["channel_id", "project_id"])

    op.create_table(
        "claims",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.String(20), server_default="medium", nullable=False),
        sa.Column("status", sa.String(20), server_default="needs_review", nullable=False),
        sa.CheckConstraint("risk_level IN ('low', 'medium', 'high')", name="ck_claim_risk_level"),
        sa.CheckConstraint(
            "status IN ('supported', 'unsupported', 'needs_review')", name="ck_claim_status"
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_claims_project_same_channel",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("channel_id", "id", name="uq_claims_channel_id_id"),
    )

    op.create_table(
        "claim_sources",
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["channel_id", "claim_id"],
            ["claims.channel_id", "claims.id"],
            ondelete="CASCADE",
            name="fk_claim_sources_claim_same_channel",
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "source_id"],
            ["sources.channel_id", "sources.id"],
            ondelete="CASCADE",
            name="fk_claim_sources_source_same_channel",
        ),
        sa.PrimaryKeyConstraint("channel_id", "claim_id", "source_id"),
    )

    op.create_table(
        "project_status_history",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(30), nullable=False),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["channel_id", "project_id"],
            ["projects.channel_id", "projects.id"],
            ondelete="CASCADE",
            name="fk_project_history_same_channel",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_project_history_channel_project",
        "project_status_history",
        ["channel_id", "project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_projects_current_script_same_channel", "projects", type_="foreignkey")
    op.drop_index("ix_project_history_channel_project", table_name="project_status_history")
    op.drop_table("project_status_history")
    op.drop_table("claim_sources")
    op.drop_table("claims")
    op.drop_index("ix_sources_channel_project", table_name="sources")
    op.drop_table("sources")
    op.drop_table("scenes")
    op.drop_table("script_versions")
    op.drop_index("ix_ai_jobs_channel_status_created", table_name="ai_jobs")
    op.drop_table("ai_jobs")
    op.drop_index("ix_projects_channel_status_created", table_name="projects")
    op.drop_table("projects")
