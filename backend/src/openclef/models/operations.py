"""Housekeeping state the worker keeps (openclef#45)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Integer, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from openclef.db import Base


class StoragePurge(Base):
    """A stored file nothing refers to any more, kept until `purge_after`
    so it can still be recovered (with a backup's database) after its part
    was removed. The worker erases it then."""

    __tablename__ = "storage_purges"

    key: Mapped[str] = mapped_column(Text(), primary_key=True)
    purge_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BackupRun(Base):
    """One backup the worker wrote, or tried to (services.backup).

    `status` is running, ok or failed. `reason` says why it ran: changes
    (the library changed since the last one) or requested (an admin's
    Back up now). `fingerprint` is the database change counter it saw, so
    the next run can tell whether anything changed since."""

    __tablename__ = "backup_runs"
    __table_args__ = (Index("ix_backup_runs_started_at", "started_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(Text(), nullable=False)
    reason: Mapped[str] = mapped_column(Text(), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(Text(), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger(), nullable=True)
    files: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    fingerprint: Mapped[int | None] = mapped_column(BigInteger(), nullable=True)
    error: Mapped[str | None] = mapped_column(Text(), nullable=True)


__all__ = ["BackupRun", "StoragePurge"]
