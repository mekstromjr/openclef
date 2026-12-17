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
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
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
from openclef.routers._deps import get_storage
from openclef.services.recovery import RestoreError, restore_piece, retention
from openclef.services.restore import RestoreRefused, restore_upload, rows_in_the_way
from openclef.storage import KeyNotFoundError, Storage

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
    # Restoring a backup is offered only while this admin is the install's
    # only account and nothing else exists (openclef#45).
    restore_available: bool = False


@cache
def expected_revision() -> str:
    """The newest migration this build ships."""
    head = ScriptDirectory(str(Path(openclef.__file__).parent / "alembic")).get_current_head()
    return head or ""


def _run(run: BackupRun) -> BackupRunRead:
    return BackupRunRead.model_validate(run, from_attributes=True)


@router.get("/operations", response_model=Operations)
async def operations(user: AdminUser, db: DbSession) -> Operations:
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
        restore_available=await restore_available(db, user.id),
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


# --- Downloading and restoring backups (openclef#45 part 2) --------------

StorageDep = Annotated[Storage, Depends(get_storage)]


@router.get("/operations/backups/{run_id}/download")
async def download_backup(run_id: uuid.UUID, _: AdminUser, db: DbSession, storage: StorageDep) -> StreamingResponse:
    """One backup archive, found by its run: never by a key the browser
    names. It holds the catalogue and the file list, not the music."""
    run = await db.get(BackupRun, run_id)
    if run is None or run.status != "ok" or not run.storage_key:
        raise HTTPException(status_code=404, detail="backup_not_found")
    try:
        body = await storage.get(run.storage_key)
    except KeyNotFoundError:
        raise HTTPException(status_code=404, detail="backup_not_found") from None
    name = run.storage_key.rsplit("/", 1)[-1]
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    if run.size_bytes:
        headers["Content-Length"] = str(run.size_bytes)
    return StreamingResponse(body, media_type="application/x-tar", headers=headers)


class RestoreCheck(BaseModel):
    created_at: str
    version: str
    schema_revision: str
    files_total: int
    files_found: int
    # Some of the files the backup refers to that storage doesn't have.
    missing: list[str]
    restored: bool


# What each refusal is, to whoever asked. Problems with the archive are 422.
_REFUSED_STATUS = {"not_empty": 409, "busy": 503, "tools_missing": 503, "timed_out": 503, "restore_failed": 500}


async def _saved_upload(file: UploadFile, folder: Path) -> Path:
    """The uploaded archive on disk, refusing more than an upload may be."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    target = folder / "upload.tar"
    size = 0
    with open(target, "wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                raise HTTPException(status_code=413, detail="upload_too_large")
            out.write(chunk)
    return target


async def run_restore(
    file: UploadFile, db: AsyncSession, storage: Storage, *, allowed_user: uuid.UUID | None, dry_run: bool
) -> RestoreCheck:
    """Shared by Settings (a lone admin) and the setup wizard (no accounts)."""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="openclef-upload-") as tmp:
        path = await _saved_upload(file, Path(tmp))
        try:
            checked = await restore_upload(
                path,
                db,
                storage,
                allowed_user=allowed_user,
                expected_revision=await run_in_threadpool(expected_revision),
                dry_run=dry_run,
            )
        except RestoreRefused as refused:
            log.info("openclef.restore.refused", code=refused.code, detail=refused.detail, dry_run=dry_run)
            raise HTTPException(
                status_code=_REFUSED_STATUS.get(refused.code, 422),
                detail={"code": refused.code, "message": refused.detail},
            ) from None
    if not dry_run:
        # The tables were recreated: pooled connections hold statements
        # prepared against the old ones. Start afresh.
        engine = db.bind
        await db.close()
        if isinstance(engine, AsyncEngine):
            await engine.dispose()
    return RestoreCheck(**checked.__dict__, restored=not dry_run)


@router.post("/restore", response_model=RestoreCheck)
async def restore_backup(
    user: AdminUser,
    db: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    dry_run: Annotated[bool, Query()] = False,
) -> RestoreCheck:
    """Restore a backup into an install with no music yet, from Settings.
    Only while the signing-in admin is the only account and nothing else
    exists; their account is replaced by the backup's. `dry_run` checks
    the archive and the files without changing anything."""
    return await run_restore(file, db, storage, allowed_user=user.id, dry_run=dry_run)


async def restore_available(db: AsyncSession, user_id: uuid.UUID | None) -> bool:
    return not await rows_in_the_way(db, user_id)
