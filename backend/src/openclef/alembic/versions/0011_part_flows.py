"""Page flows: a person's own play order for a part (openclef#86).

Revision ID: 0011_part_flows
Revises: 0010_one_library
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_part_flows"
down_revision: str | None = "0010_one_library"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "part_flows",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "part_id", sa.Uuid(), sa.ForeignKey("parts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("segments", postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("part_flows")
