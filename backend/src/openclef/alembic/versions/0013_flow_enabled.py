"""Page flows can be switched off and kept (openclef#88).

Revision ID: 0013_flow_enabled
Revises: 0012_display_copies
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_flow_enabled"
down_revision: str | None = "0012_display_copies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing flows stay on.
    op.add_column(
        "part_flows", sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False)
    )


def downgrade() -> None:
    op.drop_column("part_flows", "enabled")
