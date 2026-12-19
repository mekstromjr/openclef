"""Changing the shared library: what an upload records, filling a piece
from a MusicBrainz work, and deleting a piece."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.enums import KeySignature
from openclef.models.library import Arrangement
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.user import User
from openclef.schemas import ArrangementUploadMetadata, WorkProposal
from openclef.services import work_match
from openclef.services.errors import Refused
from openclef.services.notifications import NotificationKind, notify
from openclef.services.pdf_meta import PdfInfo
from openclef.services.setlist_entries import mark_entries_deleted

# --- Uploads ---------------------------------------------------------------


_NOT_TYPED = {"musicbrainz_work_id", "external_links_jsonb"}


def _origin_hints(raw: str | None) -> list[str]:
    """Field names from the upload's `origins` hint; anything malformed is
    ignored (it only labels where a value came from)."""
    if not raw:
        return []
    try:
        names = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(names, list):
        return []
    return [n for n in names if isinstance(n, str) and n in work_match.FILLABLE]


def upload_fields(
    meta: ArrangementUploadMetadata, origins_hint: str | None, pdf: PdfInfo, filename: str | None
) -> tuple[dict, list[str], dict[str, str]]:
    """The new piece's columns, its tags, and where each value came from:
    what the uploader typed wins, then the PDF's own title and author, then
    the file's name for the title."""
    fields = meta.model_dump(exclude_unset=True)
    # Tags are rows of their own, not an Arrangement column.
    tags = fields.pop("tags", [])
    # The work id and its links aren't values anyone fills in by hand.
    origins = {name: "user" for name in fields if name not in _NOT_TYPED}
    # The dialog says which values it took from a MusicBrainz lookup
    # (openclef#42), so a later lookup may still replace them.
    for name in _origin_hints(origins_hint):
        if name in fields:
            origins[name] = "musicbrainz"
    if not fields.get("title"):
        if pdf.title:
            fields["title"], origins["title"] = pdf.title, "pdf"
        else:
            fields["title"] = Path(filename or "").stem or "Untitled"
            origins["title"] = "filename"
    if not fields.get("composer") and pdf.author:
        fields["composer"], origins["composer"] = [pdf.author], "pdf"
    return fields, tags, origins


# --- MusicBrainz -------------------------------------------------------------


def _empty(value: object) -> bool:
    return value is None or value == "" or value == []


def apply_work(arrangement: Arrangement, found: WorkProposal, names: list[str]) -> None:
    """Fill the named fields from a MusicBrainz work: only where the piece
    has nothing or a value nobody typed. The work's id and links are always
    kept."""
    origins = dict(arrangement.field_origins_jsonb or {})
    for name in names:
        # The proposal only ever holds fields a lookup may fill.
        if name not in found.fields:
            continue
        current = getattr(arrangement, name)
        if origins.get(name) == "user" and not _empty(current):
            continue
        value = found.fields[name]
        if name == "key_signature":
            value = KeySignature(value)
        setattr(arrangement, name, value)
        origins[name] = "musicbrainz"
    arrangement.field_origins_jsonb = origins
    arrangement.musicbrainz_work_id = uuid.UUID(found.work_id)
    arrangement.external_links_jsonb = work_match.merge_links(
        arrangement.external_links_jsonb, found.links
    )


# --- Deleting a piece --------------------------------------------------------


async def notify_setlist_owners(
    db: AsyncSession, arrangement: Arrangement, user: User, setlist_ids: set[uuid.UUID]
) -> None:
    """Tell the owners of setlists holding a piece being deleted."""
    if not setlist_ids:
        return
    rows = (
        await db.execute(
            select(Setlist.id, Setlist.name, Setlist.owner_id)
            # A deleted setlist's entry is still marked (it may come back),
            # but its owner isn't told about something they can't see.
            .where(
                Setlist.id.in_(setlist_ids),
                Setlist.owner_id != user.id,
                Setlist.deleted_at.is_(None),
            )
            .order_by(Setlist.id)
        )
    ).all()
    for setlist_id, name, owner_id in rows:
        notify(
            db,
            [owner_id],
            NotificationKind.SETLIST_PIECE_DELETED,
            actor=user,
            arrangement=(arrangement.id, arrangement.title),
            setlist=(setlist_id, name),
        )


async def delete_piece(db: AsyncSession, arrangement: Arrangement, user: User) -> None:
    """Hide a piece and mark the setlist entries that hold it, taking locks
    in the order saves and appends take them. The caller commits."""
    arrangement_id = arrangement.id
    # Locks in the order saves and appends take them, setlist then piece, so
    # a delete racing a save waits instead of deadlocking. First the setlists
    # holding the piece (by id, so two deletes agree on the order).
    holding = select(SetlistItem.setlist_id).where(SetlistItem.arrangement_id == arrangement_id)
    locked = set(
        (
            await db.execute(
                select(Setlist.id)
                .where(Setlist.id.in_(holding))
                .order_by(Setlist.id)
                .with_for_update()
            )
        ).scalars()
    )
    # Then the piece, so an add can't land between marking its entries and
    # hiding it: the add waits on this lock, then finds the piece hidden
    # (409 arrangement_not_found) instead of adding an entry to it.
    still_there = (
        await db.execute(
            select(Arrangement.id)
            .where(Arrangement.id == arrangement_id, Arrangement.deleted_at.is_(None))
            .with_for_update()
        )
    ).first()
    if still_there is None:  # another admin deleted it while we waited
        raise Refused(404, "arrangement_not_found")
    await notify_setlist_owners(db, arrangement, user, locked)
    await mark_entries_deleted(db, [arrangement_id], deleted_by=user.id, locked_setlists=locked)
    await db.execute(
        update(Arrangement)
        .where(Arrangement.id == arrangement_id)
        .values(deleted_at=func.now(), deleted_by=user.id)
        .execution_options(synchronize_session=False)
    )
