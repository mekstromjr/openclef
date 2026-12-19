"""Setlists, their entries and their shares."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Discriminator, Field, Tag

from openclef.models.enums import SharePermission
from openclef.schemas._base import _LAX, _WRITE_CONFIG, _JsonDatetime, _JsonUuid
from openclef.schemas.refs import GroupRef, Person

# --- Setlist ----------------------------------------------------------


SETLIST_MAX_ITEMS = 200


class SetlistCreate(BaseModel):
    model_config = _WRITE_CONFIG

    name: str = Field(min_length=1, max_length=200)


class SetlistUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    name: str = Field(min_length=1, max_length=200)
    # Optimistic concurrency: the `updated_at` the client loaded. A stale
    # value gets 409 instead of overwriting someone else's edit.
    expected_updated_at: _JsonDatetime | None = None


class SetlistItemWrite(BaseModel):
    """A piece to add (append, or a new entry in a saved order)."""

    model_config = _WRITE_CONFIG

    arrangement_id: _JsonUuid
    # None opens the arrangement's cover (first-uploaded) part.
    part_id: _JsonUuid | None = None


class SetlistItemKeep(BaseModel):
    """An entry already on the setlist, by id. It keeps its piece and who
    added it; only the part can change, and only on an entry the editor can
    see. Leave `part_id` out to keep the part as it is."""

    model_config = _WRITE_CONFIG

    id: _JsonUuid
    part_id: _JsonUuid | None = None


def _entry_kind(value: Any) -> str:
    # By shape, not by trying each model: a plain union would validate both
    # in strict mode first, which refuses the JSON-string ids.
    return "keep" if isinstance(value, dict) and "id" in value else "new"


SetlistEntryWrite = Annotated[
    Annotated[SetlistItemKeep, Tag("keep")] | Annotated[SetlistItemWrite, Tag("new")],
    Discriminator(_entry_kind),
]


class SetlistItemsReplace(BaseModel):
    """The whole running order, first to last. Saving replaces it: entries
    left out are removed. Named `entries` (it was `items` before
    openclef#64) so a page still sending the old shape gets a 422 instead
    of re-adding every piece as new."""

    model_config = _WRITE_CONFIG

    entries: list[SetlistEntryWrite] = Field(max_length=SETLIST_MAX_ITEMS)
    expected_updated_at: _JsonDatetime | None = None


class SetlistEntry(BaseModel):
    """One position in a setlist, with what the editor and player show.

    `available` is false only for a piece that was deleted: `removed` is
    "deleted", `removed_by` who deleted it, with the title it had. (The
    library is shared, so every other entry opens, openclef#85.)"""

    id: uuid.UUID
    position: int
    # Added by the viewer: a contributor may remove only these.
    yours: bool = False
    available: bool = True
    removed: Literal["deleted"] | None = None
    removed_by: str | None = None
    arrangement_id: uuid.UUID | None = None
    title: str | None = None
    subtitle: str | None = None
    composer: list[str] = Field(default_factory=list)
    # What was chosen (None = cover), and the part that will actually open.
    part_id: uuid.UUID | None = None
    effective_part_id: uuid.UUID | None = None
    part_label: str | None = None
    page_count: int | None = None
    # Size of the file the viewer gets, so a device holding an older copy
    # (the original, before a lighter one was made) knows to fetch again.
    view_bytes: int | None = None
    # False while the worker hasn't decided the viewing copy yet, or when it
    # left oversized images at full size: the file may be too heavy to draw
    # ahead (openclef#90, #91).
    view_ready: bool = True
    thumbnail_ready: bool = False


class SetlistSummary(BaseModel):
    id: uuid.UUID
    name: str
    owner_id: uuid.UUID
    owner_username: str
    item_count: int
    created_at: datetime
    updated_at: datetime
    # Add pieces and reorder: the owner, or anyone with a contribute share.
    can_edit: bool
    # Rename, delete and share: the owner alone.
    can_manage: bool = False
    # Shared with anyone: the setlist has at least one share.
    shared: bool = False


class SetlistDetail(SetlistSummary):
    items: list[SetlistEntry]


class SetlistShareCreate(BaseModel):
    """Share a setlist with one person or one group you're in."""

    model_config = _WRITE_CONFIG

    user_id: _JsonUuid | None = None
    group_id: _JsonUuid | None = None
    permission: Annotated[SharePermission, _LAX]


class SetlistShareUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    permission: Annotated[SharePermission, _LAX]


class SetlistShareRead(BaseModel):
    id: uuid.UUID
    user: "Person | None" = None
    group: "GroupRef | None" = None
    permission: SharePermission


class HeldBackPiece(BaseModel):
    arrangement_id: uuid.UUID
    title: str


class SetlistShareCheck(BaseModel):
    """The dry run before sharing: pieces on the setlist that its audience
    won't get, because whoever added them doesn't own them. Pieces the
    owner can't see themselves are only counted."""

    held_back: list[HeldBackPiece]
    hidden_count: int = 0
