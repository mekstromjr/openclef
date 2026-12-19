"""Sharing a setlist with one person, shared by the Share dialog and
approved share requests (openclef#84), so both notify the same way."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.enums import SharePermission
from openclef.models.setlist import Setlist
from openclef.models.sharing import SetlistShare
from openclef.models.user import User
from openclef.services.notifications import NotificationKind, notify


async def share_setlist_with(
    db: AsyncSession, setlist: Setlist, user_id: uuid.UUID, permission: SharePermission, actor: User
) -> bool:
    """Share `setlist` with one person. False if they already had a share."""
    exists = await db.execute(
        select(SetlistShare.id).where(
            SetlistShare.setlist_id == setlist.id, SetlistShare.user_id == user_id
        )
    )
    if exists.first() is not None:
        return False
    db.add(SetlistShare(setlist_id=setlist.id, user_id=user_id, permission=permission))
    notify(
        db,
        [user_id],
        NotificationKind.SETLIST_SHARED,
        actor=actor,
        setlist=(setlist.id, setlist.name),
        data={"permission": permission.value},
    )
    return True
