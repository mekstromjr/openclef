"""Practice tracks: an audio or MIDI file on a piece (openclef#95).

A track always belongs to a piece, and may be pinned to one of its parts
("Cello line only"). It is hidden while its part or piece is deleted and
comes back with them, so deleting one never writes to its tracks; the
foreign keys cascade when the worker finally erases the part or piece. A
track deleted on its own keeps its own `deleted_at`, as a part does.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from openclef.db import Base
from openclef.models._types import utcnow_aware


class TrackFormat(StrEnum):
    """What the file is, decided from its bytes on upload (services.tracks)."""

    MP3 = "mp3"
    M4A = "m4a"
    OGG = "ogg"
    WAV = "wav"
    FLAC = "flac"
    MIDI = "midi"


FORMATS_SQL = ", ".join(f"'{value.value}'" for value in TrackFormat)


class Track(Base):
    __tablename__ = "tracks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    arrangement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("arrangements.id", ondelete="CASCADE"), nullable=False
    )
    # Pinned to one part of the piece, or null for the whole piece. Erased
    # with that part.
    part_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("parts.id", ondelete="CASCADE"), nullable=True
    )
    label: Mapped[str] = mapped_column(Text(), nullable=False)
    format: Mapped[str] = mapped_column(Text(), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger(), nullable=False)
    file_hash_sha256: Mapped[str] = mapped_column(Text(), nullable=False)
    storage_key: Mapped[str] = mapped_column(Text(), nullable=False)
    # As the uploader's browser measured it; shown in lists only.
    duration_ms: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=utcnow_aware(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(f"format IN ({FORMATS_SQL})", name="ck_tracks_format"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_tracks_duration"),
        Index("ix_tracks_arrangement_id", "arrangement_id"),
        Index("ix_tracks_part_id", "part_id"),
        Index(
            "ix_tracks_deleted_at", "deleted_at", postgresql_where=text("deleted_at IS NOT NULL")
        ),
    )
