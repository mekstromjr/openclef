"""Recoverable deletes and the worker's backups (openclef#45).

Revision ID: 0015_recoverable_deletes
Revises: 0014_display_left_oversized
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_recoverable_deletes"
down_revision: str | None = "0014_display_left_oversized"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A deleted piece keeps its row and files until the worker purges it.
    op.add_column(
        "arrangements", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "arrangements",
        sa.Column(
            "deleted_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
    )
    op.create_index(
        "ix_arrangements_deleted_at",
        "arrangements",
        ["deleted_at"],
        postgresql_where=sa.text("deleted_at IS NOT NULL"),
    )
    # Where a deleted entry pointed, so restoring the piece puts it back.
    # No foreign keys: the piece may be purged later, and the part may go.
    op.add_column("setlist_items", sa.Column("removed_arrangement_id", sa.Uuid(), nullable=True))
    op.add_column("setlist_items", sa.Column("removed_part_id", sa.Uuid(), nullable=True))
    op.create_index(
        "ix_setlist_items_removed_arrangement_id",
        "setlist_items",
        ["removed_arrangement_id"],
        postgresql_where=sa.text("removed_arrangement_id IS NOT NULL"),
    )
    # Files of removed parts, erased once purge_after has passed.
    op.create_table(
        "storage_purges",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("purge_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # One row per backup the worker writes (services.backup).
    op.create_table(
        "backup_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("files", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.BigInteger(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_backup_runs_started_at", "backup_runs", ["started_at"])


def downgrade() -> None:
    op.drop_index("ix_backup_runs_started_at", table_name="backup_runs")
    op.drop_table("backup_runs")
    op.drop_table("storage_purges")
    op.drop_index("ix_setlist_items_removed_arrangement_id", table_name="setlist_items")
    op.drop_column("setlist_items", "removed_part_id")
    op.drop_column("setlist_items", "removed_arrangement_id")
    op.drop_index("ix_arrangements_deleted_at", table_name="arrangements")
    op.drop_column("arrangements", "deleted_by")
    op.drop_column("arrangements", "deleted_at")
