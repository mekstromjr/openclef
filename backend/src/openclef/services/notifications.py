"""Writing notifications (openclef#83).

Each helper adds rows to the caller's session without committing, so a
notification lands in the same transaction as the change it reports, or
not at all. The person who made the change is never notified of it.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.notification import Notification
from openclef.models.sharing import GroupMember
from openclef.models.user import User


class NotificationKind(StrEnum):
    """The kinds written now. `kind` is stored as text, so older rows may
    hold kinds from before the shared library (library_shared,
    piece_shared, ...); the client still describes those."""

    GROUP_ADDED = "group_added"
    GROUP_REMOVED = "group_removed"
    GROUP_DELETED = "group_deleted"
    GROUP_LEFT = "group_left"
    SETLIST_SHARED = "setlist_shared"
    SETLIST_ACCESS_CHANGED = "setlist_access_changed"
    SETLIST_UNSHARED = "setlist_unshared"
    SETLIST_PIECE_DELETED = "setlist_piece_deleted"
    SETLIST_PIECE_RESTORED = "setlist_piece_restored"
    ITEMS_TRANSFERRED = "items_transferred"
    SHARE_REQUESTED = "share_requested"
    SHARE_REQUEST_APPROVED = "share_request_approved"
    SHARE_REQUEST_DECLINED = "share_request_declined"
    LOOKUPS_FINISHED = "lookups_finished"


Named = tuple[uuid.UUID, str] | None


def notify(
    db: AsyncSession,
    recipients: Iterable[uuid.UUID],
    kind: NotificationKind,
    *,
    actor: User | None = None,
    actor_name: str | None = None,
    arrangement: Named = None,
    setlist: Named = None,
    group: Named = None,
    data: dict[str, Any] | None = None,
) -> int:
    """Add one notification per recipient (each once, never the actor).
    Returns how many were added."""
    skip = {actor.id} if actor else set()
    added = 0
    for user_id in dict.fromkeys(recipients):
        if user_id in skip:
            continue
        db.add(
            Notification(
                user_id=user_id,
                kind=kind.value,
                actor_id=actor.id if actor else None,
                actor_name=actor.username if actor else actor_name,
                arrangement_id=arrangement[0] if arrangement else None,
                arrangement_name=arrangement[1] if arrangement else None,
                setlist_id=setlist[0] if setlist else None,
                setlist_name=setlist[1] if setlist else None,
                group_id=group[0] if group else None,
                group_name=group[1] if group else None,
                data=data,
            )
        )
        added += 1
    return added


async def group_members(db: AsyncSession, group_id: uuid.UUID) -> list[uuid.UUID]:
    """The group's members now, in a stable order."""
    return list(
        (
            await db.execute(
                select(GroupMember.user_id)
                .where(GroupMember.group_id == group_id)
                .order_by(GroupMember.user_id)
            )
        ).scalars()
    )
