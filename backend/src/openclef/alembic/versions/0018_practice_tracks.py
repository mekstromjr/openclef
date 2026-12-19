"""Practice tracks: audio or MIDI files on a piece, or on one of its parts.

Revision ID: 0018_practice_tracks
Revises: 0017_recently_deleted
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_practice_tracks"
down_revision: str | None = "0017_recently_deleted"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Spelled out, not imported: a migration must not change when the model does.
FORMATS = ("mp3", "m4a", "ogg", "wav", "flac", "midi")


def upgrade() -> None:
    op.create_table(
        "tracks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "arrangement_id",
            sa.Uuid(),
            sa.ForeignKey("arrangements.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "part_id", sa.Uuid(), sa.ForeignKey("parts.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("format", sa.Text(), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("file_hash_sha256", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "uploaded_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "deleted_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.CheckConstraint(
            "format IN (" + ", ".join(f"'{name}'" for name in FORMATS) + ")",
            name="ck_tracks_format",
        ),
        sa.CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_tracks_duration"),
    )
    op.create_index("ix_tracks_arrangement_id", "tracks", ["arrangement_id"])
    op.create_index("ix_tracks_part_id", "tracks", ["part_id"])
    op.create_index(
        "ix_tracks_deleted_at",
        "tracks",
        ["deleted_at"],
        postgresql_where=sa.text("deleted_at IS NOT NULL"),
    )


def downgrade() -> None:
    # The previous release has no tracks: their files go to its purge list,
    # so they're erased instead of left behind.
    op.execute(
        """
        INSERT INTO storage_purges (key, purge_after)
        SELECT storage_key, now() FROM tracks
        ON CONFLICT (key) DO NOTHING
        """
    )
    op.drop_table("tracks")
