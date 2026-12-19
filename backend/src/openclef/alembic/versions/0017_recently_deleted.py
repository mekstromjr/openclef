"""Parts and setlists wait 30 days before they're erased, like pieces.

Deleting a part or a setlist hides it; anyone who could delete it may
restore it from Recently deleted until the worker purges it.

Revision ID: 0017_recently_deleted
Revises: 0016_lookup_suggestions
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_recently_deleted"
down_revision: str | None = "0016_lookup_suggestions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("parts", "setlists")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        op.add_column(
            table,
            sa.Column(
                "deleted_by",
                sa.Uuid(),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
        op.create_index(
            f"ix_{table}_deleted_at",
            table,
            ["deleted_at"],
            postgresql_where=sa.text("deleted_at IS NOT NULL"),
        )


def downgrade() -> None:
    # The previous release can't see a deleted mark, so anything waiting in
    # Recently deleted goes now rather than coming back to life. The parts'
    # files are handed to the previous release's purge list, as its own
    # part delete did.
    op.execute(
        """
        INSERT INTO storage_purges (key, purge_after)
        SELECT key, now() FROM parts,
               unnest(ARRAY[storage_key, thumbnail_storage_key, display_storage_key]) AS key
        WHERE deleted_at IS NOT NULL AND key IS NOT NULL
        ON CONFLICT (key) DO NOTHING
        """
    )
    op.execute("DELETE FROM setlists WHERE deleted_at IS NOT NULL")
    op.execute("DELETE FROM parts WHERE deleted_at IS NOT NULL")
    for table in TABLES:
        op.drop_index(f"ix_{table}_deleted_at", table_name=table)
        op.drop_column(table, "deleted_by")
        op.drop_column(table, "deleted_at")
