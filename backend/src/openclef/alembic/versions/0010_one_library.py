"""One shared library (openclef#85).

Pieces no longer have owners or shares: every member sees the whole
library. `arrangements.owner_id` becomes `added_by`, kept for reference
only, and set to null when that account is deleted (as are who uploaded a
part and who added a tag). Partnerships, piece shares and piece share
requests go. Setlists, their shares, groups and setlist share requests
stay.

This drops data: a downgrade brings back the tables empty.

Revision ID: 0010_one_library
Revises: 0009_share_people_requests
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_one_library"
down_revision: str | None = "0009_share_people_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Columns that only record who did something, now kept when they go.
_PROVENANCE = [
    ("arrangements", "owner_id"),
    ("parts", "uploaded_by"),
    ("arrangement_tags", "added_by"),
]


def _user_fk(table: str, column: str) -> str:
    """The name of the foreign key from `table.column` to users."""
    return (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT con.conname FROM pg_constraint con "
                "JOIN pg_class rel ON rel.oid = con.conrelid "
                "JOIN pg_attribute att ON att.attrelid = rel.oid AND att.attnum = ANY(con.conkey) "
                "WHERE con.contype = 'f' AND rel.relname = :table AND att.attname = :column"
            ),
            {"table": table, "column": column},
        )
        .scalar_one()
    )


def _refer(table: str, column: str, ondelete: str, nullable: bool) -> None:
    op.drop_constraint(_user_fk(table, column), table, type_="foreignkey")
    op.alter_column(table, column, nullable=nullable)
    op.create_foreign_key(
        f"fk_{table}_{column}_users", table, "users", [column], ["id"], ondelete=ondelete
    )


def upgrade() -> None:
    op.drop_table("arrangement_user_shares")
    op.drop_table("arrangement_shares")
    op.drop_table("partnerships")

    op.execute("DELETE FROM share_requests WHERE arrangement_id IS NOT NULL")
    op.drop_index("ux_share_requests_arrangement", table_name="share_requests")
    op.drop_constraint("ck_share_requests_one_item", "share_requests", type_="check")
    op.drop_column("share_requests", "arrangement_id")
    op.alter_column("share_requests", "setlist_id", nullable=False)

    for table, column in _PROVENANCE:
        _refer(table, column, "SET NULL", nullable=True)
    op.alter_column("arrangements", "owner_id", new_column_name="added_by")
    op.execute("ALTER INDEX ix_arrangements_owner_id RENAME TO ix_arrangements_added_by")


def downgrade() -> None:
    op.execute("ALTER INDEX ix_arrangements_added_by RENAME TO ix_arrangements_owner_id")
    op.alter_column("arrangements", "added_by", new_column_name="owner_id")
    # Rows whose account was deleted need someone again: the oldest account,
    # or, with none left, the rows go.
    for table, column in _PROVENANCE:
        op.execute(
            f"UPDATE {table} SET {column} = (SELECT id FROM users ORDER BY created_at, id LIMIT 1) "
            f"WHERE {column} IS NULL"
        )
        op.execute(f"DELETE FROM {table} WHERE {column} IS NULL")
        _refer(table, column, "RESTRICT", nullable=False)

    op.alter_column("share_requests", "setlist_id", nullable=True)
    op.add_column(
        "share_requests",
        sa.Column(
            "arrangement_id",
            sa.Uuid(),
            sa.ForeignKey("arrangements.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "ck_share_requests_one_item",
        "share_requests",
        "(arrangement_id IS NULL) <> (setlist_id IS NULL)",
    )
    op.create_index(
        "ux_share_requests_arrangement",
        "share_requests",
        ["arrangement_id", "target_id"],
        unique=True,
        postgresql_where=sa.text("arrangement_id IS NOT NULL"),
    )

    op.create_table(
        "partnerships",
        sa.Column(
            "sharer_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "partner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("show_in_library", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("sharer_id <> partner_id", name="ck_partnerships_not_self"),
    )
    op.create_index("ix_partnerships_partner_id", "partnerships", ["partner_id"])
    op.create_table(
        "arrangement_shares",
        sa.Column(
            "arrangement_id",
            sa.Uuid(),
            sa.ForeignKey("arrangements.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "group_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
        ),
    )
    op.create_index("ix_arrangement_shares_group_id", "arrangement_shares", ["group_id"])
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
