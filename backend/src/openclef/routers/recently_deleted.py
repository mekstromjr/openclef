"""Recently deleted: pieces, parts and setlists waiting for their purge
(openclef#45, like a photos app's).

Anything deleted stays here for `deleted_retention_days`, then the worker
erases it (services.recovery). Who sees and restores what follows who
could have it in the first place:

- pieces, parts and tracks: every member, since the library is shared. A
  part is listed only while its piece is in the library; a deleted piece's
  parts come back with it. A track is listed only while its piece, and its
  part if pinned to one, are in the library (openclef#95).
- setlists: their owner only, the one person who may delete them. Those it
  was shared with get it back with its shares when it's restored.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.enums import PartType
from openclef.models.library import Arrangement, Part
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.track import Track
from openclef.models.user import User
from openclef.services.notifications import NotificationKind, notify
from openclef.services.recovery import (
    RestoreError,
    restore_part,
    restore_piece,
    restore_setlist,
    restore_track,
    retention,
)

router = APIRouter(prefix="/api/v1/recently-deleted", tags=["recently-deleted"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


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


@router.get("", response_model=RecentlyDeleted)
async def recently_deleted(user: CurrentUser, db: DbSession) -> RecentlyDeleted:
    """What `user` may restore, most recently deleted first."""
    keep = retention()
    deleter = aliased(User)
    parts = (
        select(func.count())
        .select_from(Part)
        .where(Part.arrangement_id == Arrangement.id, Part.deleted_at.is_(None))
        .scalar_subquery()
    )
    entries = (
        select(func.count())
        .select_from(SetlistItem)
        .where(SetlistItem.removed_arrangement_id == Arrangement.id)
        .scalar_subquery()
    )
    pieces = (
        await db.execute(
            select(Arrangement, deleter.username, parts, entries)
            .outerjoin(deleter, deleter.id == Arrangement.deleted_by)
            .where(Arrangement.deleted_at.is_not(None))
            .order_by(Arrangement.deleted_at.desc(), Arrangement.id)
        )
    ).all()
    part_rows = (
        await db.execute(
            select(Part, Arrangement.title, deleter.username)
            .join(Arrangement, Arrangement.id == Part.arrangement_id)
            .outerjoin(deleter, deleter.id == Part.deleted_by)
            .where(Part.deleted_at.is_not(None), Arrangement.deleted_at.is_(None))
            .order_by(Part.deleted_at.desc(), Part.id)
        )
    ).all()
    pinned = aliased(Part)
    track_rows = (
        await db.execute(
            select(Track, Arrangement.title, pinned.label, deleter.username)
            .join(Arrangement, Arrangement.id == Track.arrangement_id)
            .outerjoin(pinned, pinned.id == Track.part_id)
            .outerjoin(deleter, deleter.id == Track.deleted_by)
            .where(
                Track.deleted_at.is_not(None),
                Arrangement.deleted_at.is_(None),
                or_(Track.part_id.is_(None), and_(pinned.id.is_not(None), pinned.deleted_at.is_(None))),
            )
            .order_by(Track.deleted_at.desc(), Track.id)
        )
    ).all()
    items = (
        select(func.count()).select_from(SetlistItem).where(SetlistItem.setlist_id == Setlist.id).scalar_subquery()
    )
    setlists = (
        await db.execute(
            select(Setlist, items)
            .where(Setlist.owner_id == user.id, Setlist.deleted_at.is_not(None))
            .order_by(Setlist.deleted_at.desc(), Setlist.id)
        )
    ).all()
    return RecentlyDeleted(
        pieces=[
            DeletedPiece(
                id=piece.id,
                title=piece.title,
                composer=piece.composer,
                parts=part_count,
                setlist_entries=entry_count,
                deleted_at=piece.deleted_at,
                deleted_by_username=username,
                purge_after=piece.deleted_at + keep,
            )
            for piece, username, part_count, entry_count in pieces
        ],
        parts=[
            DeletedPart(
                id=part.id,
                label=part.label,
                part_type=part.part_type,
                arrangement_id=part.arrangement_id,
                arrangement_title=title,
                page_count=part.page_count,
                deleted_at=part.deleted_at,
                deleted_by_username=username,
                purge_after=part.deleted_at + keep,
            )
            for part, title, username in part_rows
        ],
        tracks=[
            DeletedTrack(
                id=track.id,
                label=track.label,
                format=track.format,
                arrangement_id=track.arrangement_id,
                arrangement_title=title,
                part_label=part_label,
                deleted_at=track.deleted_at,
                deleted_by_username=username,
                purge_after=track.deleted_at + keep,
            )
            for track, title, part_label, username in track_rows
        ],
        setlists=[
            DeletedSetlist(
                id=setlist.id,
                name=setlist.name,
                item_count=count,
                deleted_at=setlist.deleted_at,
                purge_after=setlist.deleted_at + keep,
            )
            for setlist, count in setlists
        ],
        retention_days=keep.days,
    )


def _not_found(exc: RestoreError) -> HTTPException:
    status = 409 if exc.code in ("piece_deleted", "part_deleted") else 404
    return HTTPException(status_code=status, detail=exc.code)


@router.post("/pieces/{arrangement_id}/restore", response_model=Restored)
async def restore_deleted_piece(arrangement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Restored:
    """Put a deleted piece back in the library, with its setlist entries.
    Any member may. The owners of setlists it's back on are told, since
    they were told when it went."""
    try:
        back = await restore_piece(db, arrangement_id)
    except RestoreError as exc:
        await db.rollback()
        raise _not_found(exc) from None
    title = (await db.execute(select(Arrangement.title).where(Arrangement.id == arrangement_id))).scalar_one()
    if back:
        holders = (
            await db.execute(
                select(Setlist.id, Setlist.name, Setlist.owner_id)
                .where(Setlist.id.in_(set(back)), Setlist.deleted_at.is_(None))
                .order_by(Setlist.id)
            )
        ).all()
        for setlist_id, name, owner_id in holders:
            notify(
                db, [owner_id], NotificationKind.SETLIST_PIECE_RESTORED,
                actor=user, arrangement=(arrangement_id, title), setlist=(setlist_id, name),
            )
    await db.commit()
    return Restored(id=arrangement_id, setlist_entries=len(back))


@router.post("/parts/{part_id}/restore", response_model=Restored)
async def restore_deleted_part(part_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Restored:
    """Put a deleted part back on its piece. Any member may, as with
    deleting one; 409 piece_deleted while its piece is deleted."""
    try:
        arrangement_id = await restore_part(db, part_id)
    except RestoreError as exc:
        await db.rollback()
        raise _not_found(exc) from None
    await db.commit()
    return Restored(id=part_id, arrangement_id=arrangement_id)


@router.post("/tracks/{track_id}/restore", response_model=Restored)
async def restore_deleted_track(track_id: uuid.UUID, _: CurrentUser, db: DbSession) -> Restored:
    """Put a deleted track back on its piece. Any member may; 409
    piece_deleted or part_deleted while what it belongs to is deleted."""
    try:
        arrangement_id = await restore_track(db, track_id)
    except RestoreError as exc:
        await db.rollback()
        raise _not_found(exc) from None
    await db.commit()
    return Restored(id=track_id, arrangement_id=arrangement_id)


@router.post("/setlists/{setlist_id}/restore", response_model=Restored)
async def restore_deleted_setlist(setlist_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Restored:
    """Put a deleted setlist back, for its owner. Anyone else gets 404, as
    if it weren't there."""
    try:
        await restore_setlist(db, setlist_id, user.id)
    except RestoreError as exc:
        await db.rollback()
        raise _not_found(exc) from None
    await db.commit()
    return Restored(id=setlist_id)
