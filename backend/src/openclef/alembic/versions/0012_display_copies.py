"""Viewing copies of oversized scans (openclef#87).

Revision ID: 0012_display_copies
Revises: 0011_part_flows
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_display_copies"
down_revision: str | None = "0011_part_flows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Null = not looked at yet; the backfill command queues those.
    op.add_column("parts", sa.Column("display_storage_key", sa.Text(), nullable=True))
    op.add_column("parts", sa.Column("display_size_bytes", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("parts", "display_size_bytes")
    op.drop_column("parts", "display_storage_key")
