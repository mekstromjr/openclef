"""Sharing with one person, shared by the Share dialog and approved share
requests (openclef#84), so both notify the same way."""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.enums import SharePermission
from openclef.models.library import Arrangement
from openclef.models.setlist import Setlist
from openclef.models.sharing import ArrangementUserShare, SetlistShare
from openclef.models.user import User
from openclef.services.notifications import NotificationKind, notify

TOMBSTONE_USERNAME = "__deleted__"


async def real_people(db: AsyncSession, ids: set[uuid.UUID], owner_id: uuid.UUID) -> set[uuid.UUID]:
    """`ids`, refused with 422 if any isn't a person who could be shared
    with: an unknown or deleted account, or the owner."""
    if owner_id in ids:
        raise HTTPException(status_code=422, detail="cannot_share_with_owner")
    found = set(
        (
            await db.execute(select(User.id).where(User.id.in_(ids), User.username != TOMBSTONE_USERNAME))
        ).scalars()
    ) if ids else set()
    if found != ids:
        raise HTTPException(status_code=422, detail="user_not_found")
    return found


async def share_piece_with(db: AsyncSession, piece: Arrangement, user_id: uuid.UUID, actor: User) -> bool:
    """Share `piece` with one person. False if they already had this share."""
    added = await db.execute(
        insert(ArrangementUserShare)
        .values(arrangement_id=piece.id, user_id=user_id)
        .on_conflict_do_nothing()
        .returning(ArrangementUserShare.user_id)
    )
    if added.first() is None:
        return False
    notify(db, [user_id], NotificationKind.PIECE_SHARED, actor=actor, arrangement=(piece.id, piece.title))
    return True


async def share_setlist_with(
    db: AsyncSession, setlist: Setlist, user_id: uuid.UUID, permission: SharePermission, actor: User
) -> bool:
    """Share `setlist` with one person. False if they already had a share."""
    exists = await db.execute(
        select(SetlistShare.id).where(SetlistShare.setlist_id == setlist.id, SetlistShare.user_id == user_id)
    )
    if exists.first() is not None:
        return False
    db.add(SetlistShare(setlist_id=setlist.id, user_id=user_id, permission=permission))
    notify(
        db, [user_id], NotificationKind.SETLIST_SHARED, actor=actor,
        setlist=(setlist.id, setlist.name), data={"permission": permission.value},
    )
    return True
