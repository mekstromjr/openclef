"""The notifications bell (openclef#83): your notifications, newest first.

Opening the list marks what it showed as read; Clear all deletes up to the
newest one shown, so a notification that arrives meanwhile isn't cleared
unseen.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.notification import Notification
from openclef.models.user import User
from openclef.schemas import NotificationList, NotificationRead, NotificationsRead, UnreadCount

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


async def _unread(db: AsyncSession, user: User) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
    ).scalar_one()


@router.get("", response_model=NotificationList)
async def list_notifications(
    user: CurrentUser, db: DbSession, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> NotificationList:
    rows = (
        (
            await db.execute(
                select(Notification)
                .where(Notification.user_id == user.id)
                .order_by(Notification.created_at.desc(), Notification.id)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    total = (
        await db.execute(
            select(func.count()).select_from(Notification).where(Notification.user_id == user.id)
        )
    ).scalar_one()
    return NotificationList(
        items=[NotificationRead.from_row(row) for row in rows],
        unread=await _unread(db, user),
        total=total,
    )


@router.get("/unread", response_model=UnreadCount)
async def unread_count(user: CurrentUser, db: DbSession) -> UnreadCount:
    """What the bell polls: just the count for the red dot."""
    return UnreadCount(unread=await _unread(db, user))


@router.post("/read", response_model=UnreadCount)
async def mark_read(body: NotificationsRead, user: CurrentUser, db: DbSession) -> UnreadCount:
    """Mark these as read (the ones the open list showed)."""
    if body.ids:
        await db.execute(
            update(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.id.in_(body.ids),
                Notification.read_at.is_(None),
            )
            .values(read_at=func.now())
        )
        await db.commit()
    return UnreadCount(unread=await _unread(db, user))


@router.delete("", status_code=204)
async def clear_all(
    user: CurrentUser, db: DbSession, up_to: Annotated[datetime | None, Query()] = None
) -> Response:
    """Clear all: everything up to `up_to` (the newest shown), or everything."""
    condition = Notification.user_id == user.id
    if up_to is not None:
        condition = condition & (Notification.created_at <= up_to)
    await db.execute(delete(Notification).where(condition))
    await db.commit()
    return Response(status_code=204)


@router.delete("/{notification_id}", status_code=204)
async def dismiss(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    result = await db.execute(
        delete(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="notification_not_found")
    await db.commit()
    return Response(status_code=204)
