"""Notifications: changes other people made that affect you (openclef#83).

One row per recipient. Names are copied in when the row is written, so a
piece that was since unshared or deleted still reads as it did; the ids
are kept (set null when the item goes) for links. Nothing here widens
access: every notification is written about something the recipient
could see, or just lost.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from openclef.db import Base


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # A NotificationKind value. Text, not a Postgres enum, so new kinds
    # don't need a migration.
    kind: Mapped[str] = mapped_column(Text(), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_name: Mapped[str | None] = mapped_column(Text(), nullable=True)
    arrangement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("arrangements.id", ondelete="SET NULL"), nullable=True
    )
    arrangement_name: Mapped[str | None] = mapped_column(Text(), nullable=True)
    setlist_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("setlists.id", ondelete="SET NULL"), nullable=True
    )
    setlist_name: Mapped[str | None] = mapped_column(Text(), nullable=True)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    group_name: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Kind-specific extras, e.g. {"permission": "contribute"}.
    data: Mapped[dict | None] = mapped_column(JSONB(), nullable=True)
    # clock_timestamp(), not now(): rows written late in a long transaction
    # must not sort before (and be cleared with) ones the reader already saw.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_notifications_user_created", "user_id", text("created_at DESC")),)
