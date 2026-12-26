"""Support cooperative render cancellation.

Revision ID: e17c49b00231
Revises: d8a9e3f40520
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e17c49b00231"
down_revision: str | Sequence[str] | None = "d8a9e3f40520"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_render_jobs_status", "render_jobs", type_="check")
    op.create_check_constraint(
        "ck_render_jobs_status",
        "render_jobs",
        "status IN ('queued', 'running', 'cancelling', 'cancelled', 'succeeded', 'failed')",
    )
    op.drop_index("uq_render_jobs_active_project", table_name="render_jobs")
    op.create_index(
        "uq_render_jobs_active_project",
        "render_jobs",
        ["channel_id", "project_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running', 'cancelling')"),
    )


def downgrade() -> None:
    op.execute(
        "UPDATE render_jobs SET status = 'failed' WHERE status IN ('cancelling', 'cancelled')"
    )
    op.drop_index("uq_render_jobs_active_project", table_name="render_jobs")
    op.create_index(
        "uq_render_jobs_active_project",
        "render_jobs",
        ["channel_id", "project_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.drop_constraint("ck_render_jobs_status", "render_jobs", type_="check")
    op.create_check_constraint(
        "ck_render_jobs_status",
        "render_jobs",
        "status IN ('queued', 'running', 'succeeded', 'failed')",
    )
