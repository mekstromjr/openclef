"""The notifications bell."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from openclef.schemas._base import _WRITE_CONFIG, _JsonUuid

# --- Notifications (openclef#83) --------------------------------------


class NamedRef(BaseModel):
    """An item a notification is about, with its name when it was written.
    `id` is null once the item is gone."""

    id: uuid.UUID | None
    name: str


class NotificationRead(BaseModel):
    id: uuid.UUID
    kind: str
    created_at: datetime
    read: bool
    actor_id: uuid.UUID | None
    actor_name: str | None
    arrangement: NamedRef | None
    setlist: NamedRef | None
    group: NamedRef | None
    data: dict[str, Any] | None

    @classmethod
    def from_row(cls, row: Any) -> "NotificationRead":
        def ref(item_id: uuid.UUID | None, name: str | None) -> NamedRef | None:
            return NamedRef(id=item_id, name=name) if name is not None else None

        return cls(
            id=row.id,
            kind=row.kind,
            created_at=row.created_at,
            read=row.read_at is not None,
            actor_id=row.actor_id,
            actor_name=row.actor_name,
            arrangement=ref(row.arrangement_id, row.arrangement_name),
            setlist=ref(row.setlist_id, row.setlist_name),
            group=ref(row.group_id, row.group_name),
            data=row.data,
        )


class NotificationList(BaseModel):
    items: list[NotificationRead]
    unread: int
    total: int


class UnreadCount(BaseModel):
    unread: int


class NotificationsRead(BaseModel):
    model_config = _WRITE_CONFIG

    ids: list[_JsonUuid] = Field(max_length=100)
