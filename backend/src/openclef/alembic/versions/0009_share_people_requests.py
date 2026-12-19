"""Pieces shared with one person, and share requests (openclef#84).

Revision ID: 0009_share_people_requests
Revises: 0008_notifications
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_share_people_requests"
down_revision: str | None = "0008_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "arrangement_user_shares",
        sa.Column(
            "arrangement_id",
            sa.Uuid(),
            sa.ForeignKey("arrangements.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
    )
    op.create_index("ix_arrangement_user_shares_user_id", "arrangement_user_shares", ["user_id"])
    op.create_table(
        "share_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "arrangement_id",
            sa.Uuid(),
            sa.ForeignKey("arrangements.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "setlist_id", sa.Uuid(), sa.ForeignKey("setlists.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column(
            "requester_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "target_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(arrangement_id IS NULL) <> (setlist_id IS NULL)", name="ck_share_requests_one_item"
        ),
    )
    op.create_index(
        "ux_share_requests_arrangement",
        "share_requests",
        ["arrangement_id", "target_id"],
        unique=True,
        postgresql_where=sa.text("arrangement_id IS NOT NULL"),
    )
    op.create_index(
        "ux_share_requests_setlist",
        "share_requests",
        ["setlist_id", "target_id"],
        unique=True,
        postgresql_where=sa.text("setlist_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("share_requests")
    op.drop_index("ix_arrangement_user_shares_user_id", table_name="arrangement_user_shares")
    op.drop_table("arrangement_user_shares")
