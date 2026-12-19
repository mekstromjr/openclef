"""Add a `Part` part type: one player's part (openclef#72).

Single-instrument parts, such as the cello part of a piece, had to be
saved as Other. `Part` goes after `Vocal Score`, before `Other`, so enum
order still reads from the whole score down to one player's sheet.

Revision ID: 0007_part_type_part
Revises: 0006_annotation_visibility
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007_part_type_part"
down_revision: str | None = "0006_annotation_visibility"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE part_type ADD VALUE IF NOT EXISTS 'Part' AFTER 'Vocal Score'")


def downgrade() -> None:
    # Postgres can't drop a value from an enum type. Leaving it is harmless
    # to 0006; a full downgrade drops the type anyway.
    pass
