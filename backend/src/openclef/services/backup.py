"""Backups the worker writes by itself (openclef#45).

After the library changes, the worker's housekeeping pass writes one
archive at most every `backup_interval_hours`:

    backups/openclef-<UTC time>-<run id>.tar
        openclef.dump    pg_dump of OpenClef's database (custom format)
        manifest.json    every stored file the database refers to, with
                         sizes and the original upload's SHA-256
        RESTORE.txt      how to restore it

The archive goes into OpenClef's own storage. It is not a second copy of
the files: back up that storage (bucket or data directory) too, and keep
copies of it newer than the archive you'd restore from. What it adds is a
database dump that matches a known list of files, written by the app
whatever database server it runs on.

It never holds the secret key, the pepper or the OIDC client secret: they
come from the environment. Restoring without the same pepper leaves every
password unusable.

"Changed" means Postgres's own counters of inserted, updated and deleted
rows (pg_stat_user_tables) moved since the last good backup, so no write
path needs to remember to mark anything.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import tarfile
import tempfile
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.config import Settings, get_settings
from openclef.models.library import Part
from openclef.models.operations import BackupRun, StoragePurge
from openclef.models.track import Track
from openclef.storage import Storage

log = structlog.get_logger()

FORMAT_VERSION = 1
PREFIX = "backups/"
DUMP_NAME = "openclef.dump"
MANIFEST_NAME = "manifest.json"

# Writes a database dump to the given path.
Dumper = Callable[[Path], Awaitable[None]]

RESTORE_TEXT = """\
Restoring this OpenClef backup
==============================

1. Create an empty database for OpenClef. Don't start OpenClef yet: it
   would create empty tables of its own.
2. Load the dump:
       pg_restore --no-owner --role=<db user> -d <database> openclef.dump
3. Put the stored files back: every key in manifest.json must exist in
   OpenClef's storage. Use a copy of the storage taken AFTER this
   archive's created_at. Files newer than the dump are harmless leftovers;
   a file missing from the copy can't be recovered from this archive.
4. Set the same OPENCLEF_PEPPER (and secret key) as before: without the
   pepper no password works. Then start OpenClef with auto-migrate on, so
   an older dump is brought up to the current schema.
"""


class BackupError(Exception):
    pass


@dataclass
class BackupDue:
    due: bool
    reason: str  # "first", "changes", "unchanged", "too_soon", "requested"


def backup_due(
    *,
    fingerprint: int,
    last_ok_fingerprint: int | None,
    last_attempt_at: datetime | None,
    now: datetime,
    interval: timedelta,
    requested: bool = False,
) -> BackupDue:
    """Whether to write a backup now. Nothing changed since the last good
    one: no. Changed, but the last attempt (good or failed) was less than
    `interval` ago: not yet. A request from an admin always goes ahead."""
    if requested:
        return BackupDue(True, "requested")
    if last_ok_fingerprint is None and last_attempt_at is None:
        return BackupDue(True, "first")
    if last_ok_fingerprint is not None and fingerprint == last_ok_fingerprint:
        return BackupDue(False, "unchanged")
    if last_attempt_at is not None and now - last_attempt_at < interval:
        return BackupDue(False, "too_soon")
    return BackupDue(True, "changes")


async def change_counter(db: AsyncSession) -> int:
    """Rows inserted, updated and deleted in this database since the
    server's statistics were last reset, leaving out the backup's own
    bookkeeping. A reset only causes one extra backup."""
    return int(
        (
            await db.execute(
                text(
                    "SELECT COALESCE(SUM(n_tup_ins + n_tup_upd + n_tup_del), 0)::bigint "
                    "FROM pg_stat_user_tables WHERE relname <> 'backup_runs'"
                )
            )
        ).scalar_one()
    )


def pg_dump_dumper(settings: Settings | None = None) -> Dumper:
    """The real dumper: pg_dump with the connection from
    OPENCLEF_DATABASE_URL, the password passed in the environment."""
    settings = settings or get_settings()
    url = make_url(settings.database_url)

    async def dump(target: Path) -> None:
        env = {
            **os.environ,
            "PGHOST": url.host or "localhost",
            "PGPORT": str(url.port or 5432),
            "PGUSER": url.username or "",
            "PGDATABASE": url.database or "",
        }
        if url.password is not None:
            env["PGPASSWORD"] = str(url.password)
        try:
            process = await asyncio.create_subprocess_exec(
                settings.pg_dump_path,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                f"--file={target}",
                env=env,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            raise BackupError(f"{settings.pg_dump_path} not found") from None
        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(), settings.backup_dump_timeout_seconds
            )
        except TimeoutError:
            process.kill()
            await process.wait()
            raise BackupError("pg_dump timed out") from None
        if process.returncode != 0:
            raise BackupError(f"pg_dump failed: {stderr.decode(errors='replace').strip()[-500:]}")

    return dump


async def manifest(db: AsyncSession, *, created_at: datetime, version: str) -> dict:
    """Every stored file the database refers to: each part's upload,
    thumbnail and viewing copy, each practice track (those waiting in
    Recently deleted included), and removed parts' files still waiting to
    be erased."""
    revision = (
        await db.execute(text("SELECT version_num FROM alembic_version"))
    ).scalar_one_or_none()
    files: dict[str, dict] = {}
    rows = await db.execute(
        select(
            Part.id,
            Part.storage_key,
            Part.file_size_bytes,
            Part.file_hash_sha256,
            Part.thumbnail_storage_key,
            Part.display_storage_key,
            Part.display_size_bytes,
        ).order_by(Part.created_at, Part.id)
    )
    for part_id, key, size, sha256, thumb, display, display_size in rows:
        files[key] = {
            "key": key,
            "kind": "upload",
            "part_id": str(part_id),
            "size": size,
            "sha256": sha256,
        }
        if thumb and thumb not in files:
            files[thumb] = {"key": thumb, "kind": "thumbnail", "part_id": str(part_id)}
        if display and display not in files:
            files[display] = {
                "key": display,
                "kind": "viewing_copy",
                "part_id": str(part_id),
                "size": display_size,
            }
    for track_id, key, size, sha256 in await db.execute(
        select(Track.id, Track.storage_key, Track.file_size_bytes, Track.file_hash_sha256).order_by(
            Track.created_at, Track.id
        )
    ):
        files.setdefault(
            key,
            {
                "key": key,
                "kind": "track",
                "track_id": str(track_id),
                "size": size,
                "sha256": sha256,
            },
        )
    for key, purge_after in await db.execute(select(StoragePurge.key, StoragePurge.purge_after)):
        files.setdefault(
            key, {"key": key, "kind": "removed", "purge_after": purge_after.isoformat()}
        )
    return {
        "format": FORMAT_VERSION,
        "app": "openclef",
        "version": version,
        "schema_revision": revision,
        "created_at": created_at.isoformat(),
        "database": DUMP_NAME,
        "files": list(files.values()),
    }


def archive_key(created_at: datetime, run_id: uuid.UUID) -> str:
    """Sorts by time; the run id keeps two in the same second apart."""
    return f"{PREFIX}openclef-{created_at.astimezone(UTC):%Y%m%dT%H%M%SZ}-{run_id.hex[:8]}.tar"


async def _file_chunks(path: Path, size: int = 1024 * 1024) -> AsyncIterator[bytes]:
    with open(path, "rb") as source:
        while chunk := source.read(size):
            yield chunk


async def write_backup(
    db: AsyncSession,
    storage: Storage,
    *,
    reason: str,
    dumper: Dumper | None = None,
    settings: Settings | None = None,
) -> BackupRun:
    """Write one archive and record it. Raises nothing: a failure is
    recorded on the run (status failed, error) and logged."""
    settings = settings or get_settings()
    dumper = dumper or pg_dump_dumper(settings)
    started = (await db.execute(select(func.now()))).scalar_one()
    # Read before the dump: a change made during it then counts as not
    # yet backed up, and the next pass takes it.
    fingerprint = await change_counter(db)
    run = BackupRun(id=uuid.uuid4(), started_at=started, status="running", reason=reason)
    db.add(run)
    await db.commit()
    try:
        with tempfile.TemporaryDirectory(prefix="openclef-backup-") as tmp:
            dump_path = Path(tmp) / DUMP_NAME
            await dumper(dump_path)
            if not dump_path.is_file() or dump_path.stat().st_size == 0:
                raise BackupError("the dump is empty")
            listing = await manifest(db, created_at=started, version=settings.version)
            tar_path = Path(tmp) / "backup.tar"
            with tarfile.open(tar_path, "w") as tar:
                tar.add(dump_path, arcname=DUMP_NAME)
                for name, payload in (
                    (MANIFEST_NAME, json.dumps(listing, indent=2).encode()),
                    ("RESTORE.txt", RESTORE_TEXT.encode()),
                ):
                    info = tarfile.TarInfo(name)
                    info.size = len(payload)
                    info.mtime = int(started.timestamp())
                    tar.addfile(info, io.BytesIO(payload))
            key = archive_key(started, run.id)
            size = tar_path.stat().st_size
            await storage.put(key, _file_chunks(tar_path))
        await db.execute(
            update(BackupRun)
            .where(BackupRun.id == run.id)
            .values(
                status="ok",
                finished_at=func.now(),
                storage_key=key,
                size_bytes=size,
                files=len(listing["files"]),
                fingerprint=fingerprint,
            )
        )
        await db.commit()
        log.info(
            "openclef.backup.done", key=key, bytes=size, files=len(listing["files"]), reason=reason
        )
    except Exception as exc:
        await db.rollback()
        message = str(exc) if isinstance(exc, BackupError) else f"{type(exc).__name__}: {exc}"
        await db.execute(
            update(BackupRun)
            .where(BackupRun.id == run.id)
            .values(status="failed", finished_at=func.now(), error=message[:1000])
        )
        await db.commit()
        log.error("openclef.backup.failed", error=message, reason=reason)
    return (await db.execute(select(BackupRun).where(BackupRun.id == run.id))).scalar_one()


async def prune_backups(
    db: AsyncSession, storage: Storage, *, now: datetime, keep: timedelta
) -> int:
    """Delete archives older than `keep`, but never the newest good one:
    a library that hasn't changed in months still has a backup."""
    newest_ok = (
        select(BackupRun.id)
        .where(BackupRun.status == "ok")
        .order_by(BackupRun.started_at.desc())
        .limit(1)
    ).scalar_subquery()
    old = (
        await db.execute(
            select(BackupRun.id, BackupRun.storage_key).where(
                BackupRun.started_at < now - keep,
                or_(BackupRun.id != newest_ok, newest_ok.is_(None)),
            )
        )
    ).all()
    removed = 0
    for run_id, key in old:
        if key:
            try:
                await storage.delete(key)
            except Exception as exc:  # tried again next pass
                log.warning("openclef.backup.prune_failed", key=key, error=str(exc))
                continue
        await db.execute(delete(BackupRun).where(BackupRun.id == run_id))
        await db.commit()
        removed += 1
    return removed


async def backup_step(
    db: AsyncSession,
    storage: Storage,
    *,
    requested: bool = False,
    dumper: Dumper | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> BackupRun | None:
    """The housekeeping pass's backup: tidy up, then write one if due.
    Runs under the housekeeping lock, so never twice at once."""
    settings = settings or get_settings()
    if not settings.backup_enabled and not requested:
        return None
    clock = now or (await db.execute(select(func.now()))).scalar_one()
    # A run still "running" here was cut off (the worker restarted).
    await db.execute(
        update(BackupRun)
        .where(BackupRun.status == "running")
        .values(status="failed", finished_at=func.now(), error="interrupted")
    )
    await db.commit()
    await prune_backups(db, storage, now=clock, keep=timedelta(days=settings.backup_retention_days))

    last_ok = (
        await db.execute(
            select(BackupRun.fingerprint)
            .where(BackupRun.status == "ok")
            .order_by(BackupRun.started_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    last_attempt = (await db.execute(select(func.max(BackupRun.started_at)))).scalar_one()
    decision = backup_due(
        fingerprint=await change_counter(db),
        last_ok_fingerprint=last_ok,
        last_attempt_at=last_attempt,
        now=clock,
        interval=timedelta(hours=settings.backup_interval_hours),
        requested=requested,
    )
    if not decision.due:
        return None
    return await write_backup(
        db,
        storage,
        reason="requested" if requested else "changes",
        dumper=dumper,
        settings=settings,
    )


__all__ = [
    "BackupDue",
    "BackupError",
    "archive_key",
    "backup_due",
    "backup_step",
    "change_counter",
    "manifest",
    "pg_dump_dumper",
    "prune_backups",
    "write_backup",
]
