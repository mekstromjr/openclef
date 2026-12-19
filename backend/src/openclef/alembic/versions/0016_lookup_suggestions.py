"""Background MusicBrainz lookups keep their suggestion (openclef#42).

Revision ID: 0016_lookup_suggestions
Revises: 0015_recoverable_deletes
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_lookup_suggestions"
down_revision: str | None = "0015_recoverable_deletes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The one candidate that passed the strict check, if any.
    op.add_column("enrichment_jobs", sa.Column("best_candidate_id", sa.Text(), nullable=True))
    # Uploads sent together share a batch: one notification when all are done.
    op.add_column("enrichment_jobs", sa.Column("batch_id", sa.Uuid(), nullable=True))
    op.add_column(
        "enrichment_jobs",
        sa.Column(
            "requested_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
    )
    # "Keep my details": the suggestion is put away without filling anything.
    op.add_column(
        "enrichment_jobs", sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_enrichment_jobs_batch_id",
        "enrichment_jobs",
        ["batch_id"],
        postgresql_where=sa.text("batch_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_enrichment_jobs_batch_id", table_name="enrichment_jobs")
    op.drop_column("enrichment_jobs", "dismissed_at")
    op.drop_column("enrichment_jobs", "requested_by")
    op.drop_column("enrichment_jobs", "batch_id")
    op.drop_column("enrichment_jobs", "best_candidate_id")
