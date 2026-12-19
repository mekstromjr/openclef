"""The admin Operations panel: backups, schema and library totals, restore."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class BackupRunRead(BaseModel):
    id: uuid.UUID
    started_at: datetime
    finished_at: datetime | None
    status: str
    reason: str
    storage_key: str | None
    size_bytes: int | None
    files: int | None
    error: str | None


class BackupStatus(BaseModel):
    enabled: bool
    interval_hours: int
    retention_days: int
    # Whether anything changed since the last good backup: if so, the next
    # one is written within interval_hours.
    changed_since_last: bool
    last_ok: BackupRunRead | None
    recent: list[BackupRunRead]


class SchemaStatus(BaseModel):
    current: str | None
    expected: str
    up_to_date: bool


class LibraryTotals(BaseModel):
    pieces: int
    parts: int
    deleted_pieces: int
    stored_bytes: int
    missing_thumbnails: int
    missing_viewing_copies: int


class Operations(BaseModel):
    version: str
    schema_status: SchemaStatus
    totals: LibraryTotals
    backups: BackupStatus
    # Restoring a backup is offered only while this admin is the install's
    # only account and nothing else exists (openclef#45).
    restore_available: bool = False


class Queued(BaseModel):
    thumbnails: int = 0
    viewing_copies: int = 0
    backup: bool = False


class RestoreCheck(BaseModel):
    created_at: str
    version: str
    schema_revision: str
    files_total: int
    files_found: int
    # Some of the files the backup refers to that storage doesn't have.
    missing: list[str]
    restored: bool
