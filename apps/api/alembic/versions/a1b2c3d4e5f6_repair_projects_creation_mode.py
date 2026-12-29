"""Repair missing projects creation mode.

Revision ID: a1b2c3d4e5f6
Revises: f6a1c2d3e4b5
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "f6a1c2d3e4b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE projects
        ADD COLUMN IF NOT EXISTS creation_mode varchar(20) NOT NULL DEFAULT 'manual'
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'ck_projects_creation_mode'
                  AND conrelid = 'projects'::regclass
            ) THEN
                ALTER TABLE projects
                ADD CONSTRAINT ck_projects_creation_mode
                CHECK (creation_mode IN ('manual', 'auto'));
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(
        'ALTER TABLE projects DROP CONSTRAINT IF EXISTS ck_projects_creation_mode'
    )
    op.execute("ALTER TABLE projects DROP COLUMN IF EXISTS creation_mode")
