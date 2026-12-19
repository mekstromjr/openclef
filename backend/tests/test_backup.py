"""The worker's backups (openclef#45)."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import select, text, update

import openclef
from openclef.models.enums import UserRole
from openclef.models.operations import BackupRun
from openclef.services import backup as backup_mod
from openclef.services.backup import BackupError, archive_key, backup_due, backup_step, write_backup
from tests.test_routers_setlists import _login, _piece, _user
from tests.unavailable import needs

# The newest migration, which the test database is migrated to.
HEAD = ScriptDirectory(str(Path(openclef.__file__).parent / "alembic")).get_current_head()

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
SIX_HOURS = timedelta(hours=6)


# --- When a backup is due ------------------------------------------------


def _due(**overrides):
    args = {
        "fingerprint": 10,
        "last_ok_fingerprint": 5,
        "last_attempt_at": NOW - SIX_HOURS,
        "now": NOW,
        "interval": SIX_HOURS,
    }
    return backup_due(**(args | overrides))


def test_the_first_backup_is_due_at_once():
    assert _due(last_ok_fingerprint=None, last_attempt_at=None).reason == "first"


def test_nothing_changed_means_no_backup_however_long_ago():
    decision = _due(fingerprint=5, last_attempt_at=NOW - timedelta(days=90))
    assert (decision.due, decision.reason) == (False, "unchanged")


def test_a_change_waits_for_the_interval():
    assert _due(last_attempt_at=NOW - SIX_HOURS + timedelta(seconds=1)).reason == "too_soon"
    assert _due(last_attempt_at=NOW - SIX_HOURS).due


def test_a_failed_attempt_also_waits_out_the_interval():
    # No good backup yet, but one was tried a minute ago: don't hammer.
    decision = _due(last_ok_fingerprint=None, last_attempt_at=NOW - timedelta(minutes=1))
    assert (decision.due, decision.reason) == (False, "too_soon")
    assert _due(last_ok_fingerprint=None, last_attempt_at=NOW - SIX_HOURS).due


def test_a_request_always_goes_ahead():
    assert _due(fingerprint=5, last_attempt_at=NOW, requested=True).reason == "requested"


# --- Writing one ---------------------------------------------------------


async def _fake_dump(target: Path) -> None:
    target.write_bytes(b"PGDMP fake dump")


LEGACY_REMOVED = "uploads/removed-before-0.41.pdf"


async def _library(kit):
    """An admin with a piece (two parts), a deleted piece, a deleted part,
    and the file of a part removed before 0.41 (row gone, file waiting in
    storage_purges)."""
    await _user(kit, "boss", role=UserRole.ADMIN)
    await _login(kit, "boss")
    piece, parts = await _piece(kit, "Kept", extra_part="Cello")
    gone, gone_parts = await _piece(kit, "Deleted")
    removed, removed_parts = await _piece(kit, "Has a removed part", extra_part="Viola")
    assert (await kit.client.delete(f"/api/v1/arrangements/{gone}")).status_code == 204
    r = await kit.client.delete(f"/api/v1/arrangements/{removed}/parts/{removed_parts[1]}")
    assert r.status_code == 204

    async def legacy():
        yield b"%PDF-1.4 legacy"

    await kit.storage.put(LEGACY_REMOVED, legacy())
    async with kit.sessionmaker() as s:
        await s.execute(
            text(
                "INSERT INTO storage_purges (key, purge_after) VALUES (:k, now() + interval '20 days')"
            ),
            {"k": LEGACY_REMOVED},
        )
        await s.commit()
    return parts, gone_parts, removed_parts


async def _read_archive(kit, key):
    chunks = [chunk async for chunk in await kit.storage.get(key)]
    with tarfile.open(fileobj=io.BytesIO(b"".join(chunks))) as tar:
        return {member.name: tar.extractfile(member).read() for member in tar.getmembers()}


async def test_an_archive_holds_the_dump_and_every_stored_file(app_kit):
    parts, gone_parts, removed_parts = await _library(app_kit)
    async with app_kit.sessionmaker() as s:
        run = await write_backup(s, app_kit.storage, reason="requested", dumper=_fake_dump)
    assert (run.status, run.error, run.reason) == ("ok", None, "requested")
    assert run.storage_key == archive_key(run.started_at, run.id)
    assert run.storage_key.startswith("backups/openclef-") and run.storage_key.endswith(".tar")
    assert run.fingerprint is not None and run.size_bytes > 0

    contents = await _read_archive(app_kit, run.storage_key)
    assert sorted(contents) == ["RESTORE.txt", "manifest.json", "openclef.dump"]
    assert contents["openclef.dump"] == b"PGDMP fake dump"
    listing = json.loads(contents["manifest.json"])
    assert (listing["format"], listing["app"], listing["schema_revision"]) == (1, "openclef", HEAD)
    uploads = {f["part_id"]: f for f in listing["files"] if f["kind"] == "upload"}
    # Parts waiting for their purge (or their piece's) are listed: they can
    # be restored.
    assert set(parts + gone_parts + removed_parts) == set(uploads)
    assert all(f["sha256"] and f["size"] > 0 for f in uploads.values())
    removed = [f for f in listing["files"] if f["kind"] == "removed"]
    assert [f["key"] for f in removed] == [LEGACY_REMOVED]
    assert run.files == len(listing["files"])
    for f in listing["files"]:
        if f["kind"] in ("upload", "removed") and "purge_after" not in f:
            assert await app_kit.storage.exists(f["key"]), f
    # The pepper and secret key are never in it.
    blob = b"".join(contents.values())
    assert b"test-pepper" not in blob and b"test-secret-do-not-use-in-prod" not in blob


async def test_a_failed_dump_is_recorded_and_stores_nothing(app_kit):
    async def broken(target: Path) -> None:
        raise BackupError("pg_dump failed: connection refused")

    async with app_kit.sessionmaker() as s:
        run = await write_backup(s, app_kit.storage, reason="changes", dumper=broken)
    assert (run.status, run.error, run.storage_key) == (
        "failed",
        "pg_dump failed: connection refused",
        None,
    )
    assert run.finished_at is not None
    assert not (Path(app_kit.storage._root) / "backups").exists()


async def test_an_empty_dump_is_a_failure(app_kit):
    async def empty(target: Path) -> None:
        target.write_bytes(b"")

    async with app_kit.sessionmaker() as s:
        run = await write_backup(s, app_kit.storage, reason="changes", dumper=empty)
    assert (run.status, run.error) == ("failed", "the dump is empty")


# --- The housekeeping step ------------------------------------------------


class Counter:
    def __init__(self, value: int = 100) -> None:
        self.value = value

    async def __call__(self, db) -> int:
        return self.value


async def _step(kit, now, **kwargs):
    async with kit.sessionmaker() as s:
        return await backup_step(s, kit.storage, dumper=_fake_dump, now=now, **kwargs)


async def test_backups_follow_changes_at_most_every_interval(app_kit, monkeypatch):
    counter = Counter()
    monkeypatch.setattr(backup_mod, "change_counter", counter)
    start = datetime.now(UTC)
    first = await _step(app_kit, start)
    assert first is not None and first.status == "ok" and first.fingerprint == 100

    assert await _step(app_kit, start + timedelta(days=3)) is None  # nothing changed
    counter.value = 101
    assert await _step(app_kit, start + timedelta(hours=1)) is None  # too soon
    # started_at is the database clock; pretend the first ran 7 hours ago.
    async with app_kit.sessionmaker() as s:
        await s.execute(update(BackupRun).values(started_at=start - timedelta(hours=7)))
        await s.commit()
    second = await _step(app_kit, start)
    assert second is not None and second.reason == "changes" and second.fingerprint == 101
    # An admin's request goes ahead though nothing changed.
    third = await _step(app_kit, start, requested=True)
    assert third is not None and third.reason == "requested"


async def test_backups_can_be_turned_off_but_a_request_still_runs(app_kit, monkeypatch):
    monkeypatch.setenv("OPENCLEF_BACKUP_ENABLED", "false")
    assert await _step(app_kit, datetime.now(UTC)) is None
    assert (await _step(app_kit, datetime.now(UTC), requested=True)).status == "ok"


async def test_old_archives_go_but_the_newest_good_one_stays(app_kit, monkeypatch):
    monkeypatch.setattr(backup_mod, "change_counter", Counter())
    now = datetime.now(UTC)
    async with app_kit.sessionmaker() as s:
        runs = [
            await write_backup(s, app_kit.storage, reason="changes", dumper=_fake_dump)
            for _ in range(3)
        ]
        # All three are older than the 30 days kept, the newest by a little.
        for age, run in zip((40, 35, 31), runs, strict=True):
            await s.execute(
                update(BackupRun)
                .where(BackupRun.id == run.id)
                .values(started_at=now - timedelta(days=age))
            )
        await s.commit()
    await _step(app_kit, now)  # unchanged: prunes, writes nothing
    async with app_kit.sessionmaker() as s:
        left = (await s.execute(select(BackupRun))).scalars().all()
    assert [run.id for run in left] == [runs[2].id]
    assert await app_kit.storage.exists(runs[2].storage_key)
    assert not await app_kit.storage.exists(runs[0].storage_key)
    assert not await app_kit.storage.exists(runs[1].storage_key)


async def test_a_run_cut_off_by_a_restart_is_marked_failed(app_kit, monkeypatch):
    monkeypatch.setattr(backup_mod, "change_counter", Counter())
    async with app_kit.sessionmaker() as s:
        s.add(BackupRun(status="running", reason="changes"))
        await s.commit()
    await _step(app_kit, datetime.now(UTC) + timedelta(days=1))
    async with app_kit.sessionmaker() as s:
        statuses = sorted(
            (r.status, r.error) for r in (await s.execute(select(BackupRun))).scalars()
        )
    assert ("failed", "interrupted") in statuses


# --- The real pg_dump -----------------------------------------------------


def _pg_dump_major() -> int | None:
    path = shutil.which("pg_dump")
    if path is None:
        return None
    out = subprocess.run([path, "--version"], capture_output=True, text=True, check=True).stdout
    # "pg_dump (PostgreSQL) 17.9 (Homebrew)" or "pg_dump (PostgreSQL) 16.6"
    match = re.search(r"\) (\d+)", out)
    return int(match.group(1)) if match else None


@needs((_pg_dump_major() or 0) >= 16, "needs pg_dump 16 or newer on PATH")
async def test_pg_dump_writes_a_restorable_dump(app_kit, tmp_path):
    from openclef.config import get_settings

    await _library(app_kit)
    target = tmp_path / "openclef.dump"
    await backup_mod.pg_dump_dumper(get_settings())(target)
    listing = subprocess.run(
        [shutil.which("pg_restore") or "pg_restore", "--list", str(target)],
        capture_output=True,
        text=True,
    )
    assert listing.returncode == 0, listing.stderr
    assert "TABLE DATA public arrangements" in listing.stdout
    assert "TABLE DATA public parts" in listing.stdout


async def test_a_missing_pg_dump_is_a_clear_failure(app_kit, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENCLEF_PG_DUMP_PATH", "/nonexistent/pg_dump")
    from openclef.config import get_settings

    with pytest.raises(BackupError, match="not found"):
        await backup_mod.pg_dump_dumper(get_settings())(tmp_path / "x.dump")


# --- The operations panel -------------------------------------------------


async def test_operations_reports_schema_totals_and_backups(app_kit):
    await _library(app_kit)
    async with app_kit.sessionmaker() as s:
        await write_backup(s, app_kit.storage, reason="requested", dumper=_fake_dump)
    body = (await app_kit.client.get("/api/v1/admin/operations")).json()
    assert body["schema_status"] == {
        "current": HEAD,
        "expected": HEAD,
        "up_to_date": True,
    }
    totals = body["totals"]
    assert (totals["pieces"], totals["deleted_pieces"], totals["parts"]) == (2, 1, 3)
    assert totals["stored_bytes"] > 0
    backups = body["backups"]
    assert (backups["interval_hours"], backups["retention_days"], backups["enabled"]) == (
        6,
        30,
        True,
    )
    assert backups["last_ok"]["status"] == "ok" and len(backups["recent"]) == 1


async def test_operations_are_for_admins(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    for method, path in (
        ("get", "/api/v1/admin/operations"),
        ("post", "/api/v1/admin/operations/backup"),
        ("post", "/api/v1/admin/operations/fix-missing"),
    ):
        assert (await getattr(app_kit.client, method)(path)).status_code == 403, path


async def test_back_up_now_and_fix_missing_queue_worker_jobs(app_kit):
    from openclef.workers import broker

    await _library(app_kit)
    broker.flush_all()
    r = await app_kit.client.post("/api/v1/admin/operations/backup")
    assert (r.status_code, r.json()["backup"]) == (202, True)
    assert broker.queues["housekeeping"].qsize() == 1

    broker.flush_all()
    r = await app_kit.client.post("/api/v1/admin/operations/fix-missing")
    # Nothing has run the jobs in this test, so every part is missing both,
    # deleted ones included: they may come back.
    assert (r.status_code, r.json()["thumbnails"], r.json()["viewing_copies"]) == (202, 5, 5)
    assert broker.queues["thumbnails"].qsize() == 5
