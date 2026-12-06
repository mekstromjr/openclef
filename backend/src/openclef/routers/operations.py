"""Admin operations (openclef#45): backups, schema status, library totals,
missing thumbnails, and recently deleted pieces.

A deleted piece is hidden from everyone until the worker purges it
`deleted_retention_days` after the delete (services.recovery). Only admins
see this list, since only admins delete pieces.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Annotated

import structlog
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

import openclef
from openclef.auth.deps import require_admin
from openclef.config import get_settings
from openclef.db import get_session
from openclef.models.library import Arrangement, Part
from openclef.models.operations import BackupRun
from openclef.models.setlist import SetlistItem
from openclef.models.user import User
from openclef.services.backup import change_counter
from openclef.services.recovery import RestoreError, restore_piece, retention

log = structlog.get_logger()

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

AdminUser = Annotated[User, Depends(require_admin)]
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


class DeletedPieceList(BaseModel):
    items: list[DeletedPiece]
    retention_days: int


class RestoreResult(BaseModel):
    id: uuid.UUID
    setlist_entries: int


@router.get("/deleted-pieces", response_model=DeletedPieceList)
async def list_deleted_pieces(_: AdminUser, db: DbSession) -> DeletedPieceList:
    """Deleted pieces not purged yet, most recently deleted first."""
    deleter = aliased(User)
    parts = (
        select(func.count()).select_from(Part).where(Part.arrangement_id == Arrangement.id).scalar_subquery()
    )
    entries = (
        select(func.count())
        .select_from(SetlistItem)
        .where(SetlistItem.removed_arrangement_id == Arrangement.id)
        .scalar_subquery()
    )
    rows = (
        await db.execute(
            select(Arrangement, deleter.username, parts, entries)
            .outerjoin(deleter, deleter.id == Arrangement.deleted_by)
            .where(Arrangement.deleted_at.is_not(None))
            .order_by(Arrangement.deleted_at.desc(), Arrangement.id)
        )
    ).all()
    keep = retention()
    return DeletedPieceList(
        items=[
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
            for piece, username, part_count, entry_count in rows
        ],
        retention_days=keep.days,
    )


@router.post("/deleted-pieces/{arrangement_id}/restore", response_model=RestoreResult)
async def restore_deleted_piece(arrangement_id: uuid.UUID, _: AdminUser, db: DbSession) -> RestoreResult:
    """Put a deleted piece back in the library, with its setlist entries."""
    try:
        count = await restore_piece(db, arrangement_id)
    except RestoreError as exc:
        await db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from None
    await db.commit()
    return RestoreResult(id=arrangement_id, setlist_entries=count)


# --- Operations panel ---------------------------------------------------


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


@cache
def expected_revision() -> str:
    """The newest migration this build ships."""
    head = ScriptDirectory(str(Path(openclef.__file__).parent / "alembic")).get_current_head()
    return head or ""


def _run(run: BackupRun) -> BackupRunRead:
    return BackupRunRead.model_validate(run, from_attributes=True)


@router.get("/operations", response_model=Operations)
async def operations(_: AdminUser, db: DbSession) -> Operations:
    settings = get_settings()
    current = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()
    expected = await run_in_threadpool(expected_revision)
    live = Arrangement.deleted_at.is_(None)
    pieces, deleted = (
        await db.execute(select(func.count().filter(live), func.count().filter(~live)).select_from(Arrangement))
    ).one()
    # Parts of pieces in the library; the stored size counts every file
    # kept, deleted pieces' included.
    parts, stored, no_thumb, no_copy = (
        await db.execute(
            select(
                func.count().filter(live),
                func.coalesce(func.sum(Part.file_size_bytes + func.coalesce(Part.display_size_bytes, 0)), 0),
                func.count().filter(Part.thumbnail_storage_key.is_(None)),
                func.count().filter(Part.display_storage_key.is_(None)),
            ).join(Arrangement, Arrangement.id == Part.arrangement_id)
        )
    ).one()
    runs = (
        await db.execute(select(BackupRun).order_by(BackupRun.started_at.desc()).limit(10))
    ).scalars().all()
    last_ok = (
        await db.execute(
            select(BackupRun).where(BackupRun.status == "ok").order_by(BackupRun.started_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    changed = last_ok is None or last_ok.fingerprint != await change_counter(db)
    return Operations(
        version=settings.version,
        schema_status=SchemaStatus(current=current, expected=expected, up_to_date=current == expected),
        totals=LibraryTotals(
            pieces=pieces,
            parts=parts,
            deleted_pieces=deleted,
            stored_bytes=int(stored),
            missing_thumbnails=no_thumb,
            missing_viewing_copies=no_copy,
        ),
        backups=BackupStatus(
            enabled=settings.backup_enabled,
            interval_hours=settings.backup_interval_hours,
            retention_days=settings.backup_retention_days,
            changed_since_last=changed,
            last_ok=_run(last_ok) if last_ok else None,
            recent=[_run(run) for run in runs],
        ),
    )


class Queued(BaseModel):
    thumbnails: int = 0
    viewing_copies: int = 0
    backup: bool = False


@router.post("/operations/backup", response_model=Queued, status_code=202)
async def back_up_now(_: AdminUser) -> Queued:
    """Ask the worker for a backup now, changed or not. It shows in the
    list once the worker has written it."""
    from openclef.workers.tasks import backup_now

    try:
        await run_in_threadpool(backup_now.send)
    except Exception as exc:
        log.warning("openclef.backup.enqueue_failed", error=str(exc))
        raise HTTPException(status_code=503, detail="worker_unreachable") from None
    return Queued(backup=True)


@router.post("/operations/fix-missing", response_model=Queued, status_code=202)
async def fix_missing(_: AdminUser, db: DbSession) -> Queued:
    """Queue the thumbnail and viewing-copy jobs again for parts that have
    none. A job is lost if Redis restarts before the worker takes it."""
    from openclef.workers.tasks import make_display_copy, render_thumbnail

    no_thumb = (await db.execute(select(Part.id).where(Part.thumbnail_storage_key.is_(None)))).scalars().all()
    no_copy = (await db.execute(select(Part.id).where(Part.display_storage_key.is_(None)))).scalars().all()
    try:
        for part_id in no_thumb:
            await run_in_threadpool(render_thumbnail.send, str(part_id))
        for part_id in no_copy:
            await run_in_threadpool(make_display_copy.send, str(part_id))
    except Exception as exc:
        log.warning("openclef.fix_missing.enqueue_failed", error=str(exc))
        raise HTTPException(status_code=503, detail="worker_unreachable") from None
    return Queued(thumbnails=len(no_thumb), viewing_copies=len(no_copy))
