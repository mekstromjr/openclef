"""Parts whose viewing copy kept oversized images (openclef#91).

Revision ID: 0014_display_left_oversized
Revises: 0013_flow_enabled
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_display_left_oversized"
down_revision: str | None = "0013_flow_enabled"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Parts decided before this left nothing oversized (checked in the
    # worker's logs when this shipped).
    op.add_column(
        "parts",
        sa.Column(
            "display_left_oversized", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("parts", "display_left_oversized")
