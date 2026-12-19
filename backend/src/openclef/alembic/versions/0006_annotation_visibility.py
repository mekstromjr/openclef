"""Annotation layers get a visibility (openclef#59, #60).

- annotations.visibility: private (only the author, admins included) or
  general (everyone who can open the part). Existing rows are private.
- The unique key becomes (user_id, part_id, page_number, visibility), so a
  user can keep a private layer and a general one on the same page.
- ix_annotations_part_visibility serves "every general layer on a part".

Revision ID: 0006_annotation_visibility
Revises: 0005_setlist_entry_ids
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_annotation_visibility"
down_revision: str | None = "0005_setlist_entry_ids"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    visibility = postgresql.ENUM(
        "private", "general", name="annotation_visibility", create_type=False
    )
    visibility.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "annotations",
        sa.Column("visibility", visibility, nullable=False, server_default="private"),
    )
    op.drop_constraint("uq_annotations_user_part_page", "annotations", type_="unique")
    op.create_unique_constraint(
        "uq_annotations_user_part_page_visibility",
        "annotations",
        ["user_id", "part_id", "page_number", "visibility"],
    )
    op.create_index("ix_annotations_part_visibility", "annotations", ["part_id", "visibility"])


def downgrade() -> None:
    # The old schema has one layer per page, and no general ones: drop them.
    op.execute("DELETE FROM annotations WHERE visibility = 'general'")
    op.drop_index("ix_annotations_part_visibility", table_name="annotations")
    op.drop_constraint("uq_annotations_user_part_page_visibility", "annotations", type_="unique")
    op.create_unique_constraint(
        "uq_annotations_user_part_page", "annotations", ["user_id", "part_id", "page_number"]
    )
    op.drop_column("annotations", "visibility")
    postgresql.ENUM(name="annotation_visibility").drop(op.get_bind(), checkfirst=True)
