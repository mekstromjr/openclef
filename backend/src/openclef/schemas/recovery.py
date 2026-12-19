"""Recently deleted: what can still be restored, and what a restore did."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from openclef.models.enums import PartType


class DeletedPiece(BaseModel):
    id: uuid.UUID
    title: str
    composer: list[str]
    parts: int
    setlist_entries: int
    deleted_at: datetime
    deleted_by_username: str | None
    # When the worker erases it (it runs every few minutes after this).
    purge_after: datetime


class DeletedPart(BaseModel):
    id: uuid.UUID
    label: str
    part_type: PartType
    arrangement_id: uuid.UUID
    arrangement_title: str
    page_count: int
    deleted_at: datetime
    deleted_by_username: str | None
    purge_after: datetime


class DeletedTrack(BaseModel):
    id: uuid.UUID
    label: str
    format: str
    arrangement_id: uuid.UUID
    arrangement_title: str
    # The part it's pinned to, if any.
    part_label: str | None
    deleted_at: datetime
    deleted_by_username: str | None
    purge_after: datetime


class DeletedSetlist(BaseModel):
    id: uuid.UUID
    name: str
    item_count: int
    deleted_at: datetime
    purge_after: datetime


class RecentlyDeleted(BaseModel):
    pieces: list[DeletedPiece]
    parts: list[DeletedPart]
    tracks: list[DeletedTrack] = []
    setlists: list[DeletedSetlist]
    retention_days: int


class Restored(BaseModel):
    id: uuid.UUID
    # Pieces: setlist entries that point at it again.
    setlist_entries: int = 0
    # Parts and tracks: the piece it's back on.
    arrangement_id: uuid.UUID | None = None
