"""Add pipeline AI job type.

Revision ID: f6a1c2d3e4b5
Revises: e17c49b00231
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f6a1c2d3e4b5"
down_revision: str | Sequence[str] | None = "e17c49b00231"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("creation_mode", sa.String(length=20), server_default="manual", nullable=False),
    )
    op.create_check_constraint(
        "ck_projects_creation_mode",
        "projects",
        "creation_mode IN ('manual', 'auto')",
    )
    op.drop_constraint("ck_ai_jobs_type", "ai_jobs", type_="check")
    op.create_check_constraint(
        "ck_ai_jobs_type",
        "ai_jobs",
        "type IN ('research', 'script', 'pipeline', 'image', 'tts', 'subtitle')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_projects_creation_mode", "projects", type_="check")
    op.drop_column("projects", "creation_mode")
    op.drop_constraint("ck_ai_jobs_type", "ai_jobs", type_="check")
    op.create_check_constraint(
        "ck_ai_jobs_type",
        "ai_jobs",
        "type IN ('research', 'script', 'image', 'tts', 'subtitle')",
    )
