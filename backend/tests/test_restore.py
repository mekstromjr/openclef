"""Downloading backups and restoring one into an empty install (openclef#45).

The restore replaces tables, so most of these tests are about when it
must not run: over any library, it stops before changing a row.
"""

from __future__ import annotations

import io
import json
import shutil
import tarfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select, text, update

from openclef.config import get_settings
from openclef.db import Base
from openclef.models.annotation import Annotation, AnnotationRevision
from openclef.models.enums import UserRole
from openclef.models.operations import BackupRun
from openclef.models.user import User, UserSettings
from openclef.routers._restore import expected_revision
from openclef.services import restore as restore_mod
from openclef.services.backup import write_backup
from openclef.services.restore import RestoreRefused, guard_sql, read_archive, restore_list
from tests.test_backup import _library, _read_archive
from tests.test_routers_setlists import _login, _user
from tests.unavailable import needs

HAVE_PG_TOOLS = all(shutil.which(tool) for tool in ("pg_dump", "pg_restore", "psql"))
needs_pg_tools = needs(HAVE_PG_TOOLS, "needs pg_dump, pg_restore and psql on PATH")


async def _snapshot(kit) -> dict[str, list[tuple]]:
    """Every row of every table, in a fixed order, as text."""
    rows: dict[str, list[tuple]] = {}
    async with kit.sessionmaker() as s:
        for table in Base.metadata.sorted_tables:
            keys = [c.name for c in table.primary_key.columns] or [c.name for c in table.columns]
            result = await s.execute(select(table).order_by(*(table.c[k] for k in keys)))
            rows[table.name] = [tuple(str(v) for v in row) for row in result]
    return rows


async def _annotation_chain(kit) -> None:
    """A note with two revisions, the parent rewritten after its child so a
    dump holds the child's row first (a load in dump order would break)."""
    async with kit.sessionmaker() as s:
        user = (await s.execute(select(User))).scalars().first()
        part_id = (
            await s.execute(text("SELECT id FROM parts ORDER BY created_at LIMIT 1"))
        ).scalar_one()
        note = Annotation(user_id=user.id, part_id=part_id, page_number=1)
        s.add(note)
        await s.flush()
        parent = AnnotationRevision(annotation_id=note.id, payload_jsonb={"strokes": []})
        s.add(parent)
        await s.flush()
        child = AnnotationRevision(
            annotation_id=note.id, payload_jsonb={"strokes": [1]}, parent_revision_id=parent.id
        )
        s.add(child)
        await s.flush()
        note.current_revision_id = child.id
        await s.execute(
            update(AnnotationRevision)
            .where(AnnotationRevision.id == parent.id)
            .values(payload_jsonb={"strokes": [0]})
        )
        await s.commit()


async def _real_archive(kit) -> bytes:
    async with kit.sessionmaker() as s:
        run = await write_backup(s, kit.storage, reason="requested")
    assert run.status == "ok", run.error
    return b"".join([chunk async for chunk in await kit.storage.get(run.storage_key)])


async def _empty_the_install(kit) -> None:
    """What a brand-new install looks like: the schema, no rows."""
    async with kit.sessionmaker() as s:
        names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        await s.execute(text(f"TRUNCATE {names} CASCADE"))
        await s.commit()


def _archive(
    manifest: dict | None = None, dump: bytes = b"PGDMP", extra: dict[str, bytes] | None = None
) -> bytes:
    manifest = (
        manifest
        if manifest is not None
        else {
            "format": 1,
            "app": "openclef",
            "schema_revision": expected_revision(),
            "created_at": "2026-12-16T00:00:00+00:00",
            "version": "v1",
            "files": [],
        }
    )
    members = {
        "manifest.json": json.dumps(manifest).encode(),
        "openclef.dump": dump,
        **(extra or {}),
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, body in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    return buffer.getvalue()


async def _post(kit, path: str, archive: bytes, dry_run: bool = False):
    return await kit.client.post(
        path,
        params={"dry_run": "true"} if dry_run else None,
        files={"file": ("backup.tar", archive, "application/x-tar")},
    )


# --- The round trip -----------------------------------------------------------


@needs_pg_tools
async def test_a_backup_restores_into_an_empty_install_exactly(app_kit):
    await _library(app_kit)
    await _annotation_chain(app_kit)
    archive = await _real_archive(app_kit)
    before = await _snapshot(app_kit)
    await _empty_the_install(app_kit)
    app_kit.client.cookies.clear()

    assert (await app_kit.client.get("/api/v1/setup/status")).json() == {
        "users_exist": False,
        "can_restore": True,
    }
    check = await _post(app_kit, "/api/v1/setup/restore", archive, dry_run=True)
    assert check.status_code == 200, check.text
    body = check.json()
    assert body["restored"] is False and body["files_total"] > 0
    # Every stored file is there, the deleted part's and the one removed
    # before 0.41 included.
    assert (body["files_found"], body["missing"]) == (body["files_total"], [])
    assert (await _snapshot(app_kit))["users"] == []  # a check changes nothing

    r = await _post(app_kit, "/api/v1/setup/restore", archive)
    assert r.status_code == 200, r.text
    assert r.json()["restored"] is True
    after = await _snapshot(app_kit)
    # The run that wrote the archive finished after the dump was taken.
    before["backup_runs"] = after["backup_runs"]
    assert after == before
    # The old accounts sign in again.
    await _login(app_kit, "boss")
    assert (await app_kit.client.get("/api/v1/auth/me")).status_code == 200


@needs_pg_tools
async def test_a_lone_admin_can_restore_from_settings(app_kit):
    await _library(app_kit)
    archive = await _real_archive(app_kit)
    before = await _snapshot(app_kit)
    await _empty_the_install(app_kit)
    await _user(app_kit, "newadmin", role=UserRole.ADMIN)
    await _login(app_kit, "newadmin")
    async with app_kit.sessionmaker() as s:
        s.add(UserSettings(user_id=(await s.execute(select(User.id))).scalar_one()))
        await s.commit()
    assert (await app_kit.client.get("/api/v1/admin/operations")).json()[
        "restore_available"
    ] is True

    r = await _post(app_kit, "/api/v1/admin/restore", archive)
    assert r.status_code == 200, r.text
    after = await _snapshot(app_kit)
    before["backup_runs"] = after["backup_runs"]
    assert after == before  # the new admin's account is gone, the backup's are back


# --- Never over a library -------------------------------------------------------


@needs_pg_tools
async def test_restore_refuses_a_library_and_changes_nothing(app_kit):
    await _library(app_kit)
    archive = await _real_archive(app_kit)
    before = await _snapshot(app_kit)
    assert (await app_kit.client.get("/api/v1/admin/operations")).json()[
        "restore_available"
    ] is False
    r = await _post(app_kit, "/api/v1/admin/restore", archive)
    assert r.status_code == 409
    assert r.json()["detail"] == "not_empty"
    assert r.json()["message"]  # the reason for people, beside the code
    assert await _snapshot(app_kit) == before


@needs_pg_tools
async def test_the_guard_itself_refuses_when_the_first_check_is_skipped(
    app_kit, tmp_path, monkeypatch
):
    """The check before the load is only for a clear message: the guard in
    the load's own transaction is what protects a library."""
    await _library(app_kit)
    archive_bytes = await _real_archive(app_kit)
    before = await _snapshot(app_kit)
    path = tmp_path / "a.tar"
    path.write_bytes(archive_bytes)
    folder = tmp_path / "x"
    folder.mkdir()
    archive = read_archive(path, folder, expected_revision=expected_revision())
    with pytest.raises(RestoreRefused) as refused:
        await restore_mod.load_dump(archive, folder, allowed_user=None, settings=get_settings())
    assert refused.value.code == "not_empty"
    assert await _snapshot(app_kit) == before


@needs_pg_tools
@pytest.mark.parametrize("table", ["users", "user_settings", "storage_purges", "tags"])
async def test_the_guard_counts_every_table(app_kit, tmp_path, table):
    """One row anywhere stops it, the admin's own excepted."""
    await _library(app_kit)
    archive_bytes = await _real_archive(app_kit)
    await _empty_the_install(app_kit)
    admin_id = (await _user(app_kit, "solo", role=UserRole.ADMIN)).id
    async with app_kit.sessionmaker() as s:
        # The admin's own settings never count.
        s.add(UserSettings(user_id=admin_id))
        if table in ("users", "user_settings"):
            other = User(username="second", password_hash="x")
            s.add(other)
            await s.flush()
            if table == "user_settings":
                s.add(UserSettings(user_id=other.id))
        elif table == "storage_purges":
            await s.execute(
                text("INSERT INTO storage_purges (key, purge_after) VALUES ('x', now())")
            )
        elif table == "tags":
            await s.execute(text("INSERT INTO tags (id, name) VALUES (gen_random_uuid(), 'only')"))
        await s.commit()
    path = tmp_path / "a.tar"
    path.write_bytes(archive_bytes)
    folder = tmp_path / "x"
    folder.mkdir()
    archive = read_archive(path, folder, expected_revision=expected_revision())
    before = await _snapshot(app_kit)
    with pytest.raises(RestoreRefused) as refused:
        await restore_mod.load_dump(archive, folder, allowed_user=admin_id, settings=get_settings())
    assert refused.value.code == "not_empty" and refused.value.detail == table
    assert await _snapshot(app_kit) == before


async def test_setup_restore_needs_an_install_with_no_accounts(app_kit):
    await _user(app_kit, "someone")
    assert (await app_kit.client.get("/api/v1/setup/status")).json() == {
        "users_exist": True,
        "can_restore": False,
    }
    r = await _post(app_kit, "/api/v1/setup/restore", _archive())
    assert r.status_code == 409 and r.json()["detail"] == "setup_already_complete"


async def test_settings_restore_is_for_admins(app_kit):
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    assert (await _post(app_kit, "/api/v1/admin/restore", _archive())).status_code == 403


async def test_a_second_account_blocks_a_settings_restore(app_kit):
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _user(app_kit, "family")
    await _login(app_kit, "boss")
    r = await _post(app_kit, "/api/v1/admin/restore", _archive(), dry_run=True)
    assert r.status_code == 409 and r.json() == {"detail": "not_empty", "message": "users"}


# --- Checking the archive -----------------------------------------------------------


@pytest.mark.parametrize(
    ("archive", "code"),
    [
        (b"not a tar at all", "not_a_backup"),
        (_archive({"format": 1, "app": "something-else", "files": []}), "not_a_backup"),
        (_archive({"format": 2, "app": "openclef", "files": []}), "unknown_format"),
        (
            _archive(
                {"format": 1, "app": "openclef", "schema_revision": "0001_baseline", "files": []}
            ),
            "schema_mismatch",
        ),
        (
            _archive(
                {"format": 1, "app": "openclef", "schema_revision": "9999_future", "files": []}
            ),
            "schema_mismatch",
        ),
    ],
)
async def test_archives_this_build_cant_restore_are_refused(app_kit, archive, code):
    r = await _post(app_kit, "/api/v1/setup/restore", archive, dry_run=True)
    assert r.status_code == 422
    assert r.json()["detail"] == code


async def test_an_archive_missing_a_member_is_refused(app_kit, tmp_path):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        info = tarfile.TarInfo("manifest.json")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"{}"))
    r = await _post(app_kit, "/api/v1/setup/restore", buffer.getvalue(), dry_run=True)
    assert r.status_code == 422 and r.json()["detail"] == "not_a_backup"


def test_only_the_two_members_are_read(tmp_path):
    archive = tmp_path / "a.tar"
    archive.write_bytes(_archive(extra={"../escape.txt": b"x", "notes/other.txt": b"y"}))
    folder = tmp_path / "out"
    folder.mkdir()
    read_archive(archive, folder, expected_revision=expected_revision())
    assert sorted(p.name for p in folder.iterdir()) == ["openclef.dump"]
    assert not (tmp_path / "escape.txt").exists()


async def test_the_check_reports_files_storage_lacks(app_kit):
    files = [
        {"key": "scores/a/b.pdf", "kind": "upload"},
        {"key": "thumbnails/c.png", "kind": "thumbnail"},
    ]

    async def body():
        yield b"%PDF"

    await app_kit.storage.put("scores/a/b.pdf", body())
    manifest = {
        "format": 1,
        "app": "openclef",
        "schema_revision": expected_revision(),
        "created_at": "2026-12-16T00:00:00+00:00",
        "version": "v1",
        "files": files,
    }
    r = await _post(app_kit, "/api/v1/setup/restore", _archive(manifest), dry_run=True)
    assert r.status_code == 200, r.text
    body_json = r.json()
    assert (body_json["files_total"], body_json["files_found"]) == (2, 1)
    assert body_json["missing"] == ["thumbnails/c.png"]


def test_the_restore_leaves_out_extensions_and_schemas():
    toc = "\n".join(
        [
            ";",
            "; Archive created at 2026-12-16",
            "5; 3079 16385 EXTENSION - citext ",
            "6; 0 0 COMMENT - EXTENSION citext ",
            "7; 2615 2200 SCHEMA - public owner",
            "8; 1255 16400 FUNCTION public arrangements_search_vector() openclef",
            "9; 1259 16401 TABLE public users openclef",
            "10; 0 16401 TABLE DATA public users openclef",
            "11; 2606 16500 FK CONSTRAINT public parts fk_parts_arrangement openclef",
            "12; 3466 16600 EVENT TRIGGER - bad openclef",
            "13; 1259 16402 TABLE other sneaky openclef",
        ]
    )
    kept = restore_list(toc).splitlines()
    assert [line.split()[0] for line in kept] == ["8;", "9;", "10;", "11;"]


def test_the_guard_allows_only_the_admins_own_rows():
    admin = uuid.UUID("12345678-1234-5678-1234-567812345678")
    sql = guard_sql(admin)
    assert "LOCK TABLE %I IN ACCESS EXCLUSIVE MODE" in sql
    assert f"WHERE id IS DISTINCT FROM '{admin}'::uuid" in sql
    assert f"WHERE user_id IS DISTINCT FROM '{admin}'::uuid" in sql
    assert "IS DISTINCT FROM NULL::uuid" in guard_sql(None)


# --- Downloading -----------------------------------------------------------------------


async def test_an_admin_downloads_a_backup_by_its_run(app_kit):
    from tests.test_backup import _fake_dump

    await _library(app_kit)
    async with app_kit.sessionmaker() as s:
        run = await write_backup(s, app_kit.storage, reason="requested", dumper=_fake_dump)
    r = await app_kit.client.get(f"/api/v1/admin/operations/backups/{run.id}/download")
    assert r.status_code == 200
    assert (
        r.headers["content-disposition"] == f'attachment; filename="{Path(run.storage_key).name}"'
    )
    stored = await _read_archive(app_kit, run.storage_key)
    with tarfile.open(fileobj=io.BytesIO(r.content)) as tar:
        assert sorted(m.name for m in tar.getmembers()) == sorted(stored)


async def test_downloads_are_for_admins_and_finished_runs(app_kit):
    await _user(app_kit, "boss", role=UserRole.ADMIN)
    await _login(app_kit, "boss")
    async with app_kit.sessionmaker() as s:
        # A failed run that still names a stored file is not offered.
        async def body():
            yield b"partial"

        await app_kit.storage.put("backups/partial.tar", body())
        failed = BackupRun(
            status="failed",
            reason="changes",
            started_at=datetime.now(UTC),
            error="x",
            storage_key="backups/partial.tar",
        )
        s.add(failed)
        await s.commit()
    assert (
        await app_kit.client.get(f"/api/v1/admin/operations/backups/{failed.id}/download")
    ).status_code == 404
    assert (
        await app_kit.client.get(f"/api/v1/admin/operations/backups/{uuid.uuid4()}/download")
    ).status_code == 404
    await _user(app_kit, "member")
    await _login(app_kit, "member")
    assert (
        await app_kit.client.get(f"/api/v1/admin/operations/backups/{failed.id}/download")
    ).status_code == 403


@needs_pg_tools
async def test_a_row_written_while_the_restore_starts_stops_it(app_kit, tmp_path, database_url):
    """Someone adds a tag in a transaction still open when the restore
    starts. The guard's lock waits for it, then counts it and refuses;
    without the lock it would count nothing and drop the tag with its table."""
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    await _library(app_kit)
    archive_bytes = await _real_archive(app_kit)
    await _empty_the_install(app_kit)
    path = tmp_path / "a.tar"
    path.write_bytes(archive_bytes)
    folder = tmp_path / "x"
    folder.mkdir()
    archive = read_archive(path, folder, expected_revision=expected_revision())

    other = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with other.connect() as conn:
            transaction = await conn.begin()
            await conn.execute(
                text("INSERT INTO tags (id, name) VALUES (gen_random_uuid(), 'mid-restore')")
            )
            restoring = asyncio.create_task(
                restore_mod.load_dump(archive, folder, allowed_user=None, settings=get_settings())
            )
            await asyncio.sleep(1.5)
            assert not restoring.done(), "the restore should be waiting for the open transaction"
            await transaction.commit()
            with pytest.raises(RestoreRefused) as refused:
                await restoring
        assert refused.value.code == "not_empty"
        async with app_kit.sessionmaker() as s:
            names = (await s.execute(text("SELECT name FROM tags"))).scalars().all()
        assert names == ["mid-restore"]
    finally:
        await other.dispose()


@needs_pg_tools
async def test_a_load_that_fails_partway_leaves_nothing_behind(app_kit, tmp_path, monkeypatch):
    """The guard passes, the tables are recreated and filled, then a last
    statement fails: the one transaction undoes all of it."""
    await _library(app_kit)
    archive_bytes = await _real_archive(app_kit)
    await _empty_the_install(app_kit)
    path = tmp_path / "a.tar"
    path.write_bytes(archive_bytes)
    folder = tmp_path / "x"
    folder.mkdir()
    archive = read_archive(path, folder, expected_revision=expected_revision())
    real_run = restore_mod._run

    async def failing_at_the_end(args, env, timeout):
        if args[0] == get_settings().psql_path:
            args = [*args, "--command=SELECT 1/0"]
        return await real_run(args, env, timeout)

    monkeypatch.setattr(restore_mod, "_run", failing_at_the_end)
    with pytest.raises(RestoreRefused) as refused:
        await restore_mod.load_dump(archive, folder, allowed_user=None, settings=get_settings())
    assert refused.value.code == "restore_failed"
    snapshot = await _snapshot(app_kit)
    assert all(rows == [] for rows in snapshot.values()), {
        t: len(r) for t, r in snapshot.items() if r
    }


async def test_rows_without_accounts_still_rule_out_a_setup_restore(app_kit):
    async with app_kit.sessionmaker() as s:
        await s.execute(text("INSERT INTO tags (id, name) VALUES (gen_random_uuid(), 'left over')"))
        await s.commit()
    assert (await app_kit.client.get("/api/v1/setup/status")).json() == {
        "users_exist": False,
        "can_restore": False,
    }


async def test_the_workers_own_backups_never_stop_a_restore(app_kit):
    """A new install's worker writes a backup within minutes; restore must
    still be offered afterwards."""
    async with app_kit.sessionmaker() as s:
        s.add(BackupRun(status="ok", reason="changes", started_at=datetime.now(UTC)))
        await s.commit()
    assert (await app_kit.client.get("/api/v1/setup/status")).json() == {
        "users_exist": False,
        "can_restore": True,
    }


@needs_pg_tools
async def test_a_restore_replaces_the_new_installs_backup_record(app_kit):
    await _library(app_kit)
    archive = await _real_archive(app_kit)
    await _empty_the_install(app_kit)
    async with app_kit.sessionmaker() as s:
        s.add(
            BackupRun(
                status="ok",
                reason="changes",
                started_at=datetime.now(UTC),
                storage_key="backups/new.tar",
            )
        )
        await s.commit()
    app_kit.client.cookies.clear()
    r = await _post(app_kit, "/api/v1/setup/restore", archive)
    assert r.status_code == 200, r.text
    async with app_kit.sessionmaker() as s:
        keys = (await s.execute(select(BackupRun.storage_key))).scalars().all()
    assert "backups/new.tar" not in keys


@pytest.mark.parametrize("path", ["/api/v1/setup/restore", "/api/v1/admin/restore"])
async def test_an_oversized_restore_upload_is_refused_before_it_is_read(path):
    """The setup path needs no sign-in: its body must not be spooled to
    disk before anything checks it."""
    from openclef.main import UploadSizeLimit

    reached = []

    async def inner(scope, receive, send):
        reached.append(scope["path"])

    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b""}

    middleware = UploadSizeLimit(inner, max_bytes=10)
    big = str(10 + UploadSizeLimit.OVERHEAD_BYTES + 1).encode()
    scope = {"type": "http", "method": "POST", "path": path, "headers": [(b"content-length", big)]}
    await middleware(scope, receive, send)
    assert sent[0]["status"] == 413 and reached == []


# --- Archive safety (openclef#100) --------------------------------------------


async def test_a_compressed_archive_is_refused(app_kit):
    # Backups are plain tar. Reading a compressed one meant decompressing
    # all of it before any size check, from an anonymous upload.
    import gzip

    r = await _post(app_kit, "/api/v1/setup/restore", gzip.compress(_archive()), dry_run=True)
    assert r.status_code == 422 and r.json()["detail"] == "not_a_backup"


async def test_a_manifest_naming_an_invalid_file_is_refused(app_kit):
    manifest = {
        "format": 1,
        "app": "openclef",
        "schema_revision": expected_revision(),
        "created_at": "2026-12-16T00:00:00+00:00",
        "version": "v1",
        "files": [{"key": "../../etc/passwd", "kind": "upload"}],
    }
    r = await _post(app_kit, "/api/v1/setup/restore", _archive(manifest), dry_run=True)
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "not_a_backup"


async def test_the_archive_is_read_off_the_event_loop(app_kit, monkeypatch):
    import threading

    from openclef.services import restore

    threads = []
    real = restore.read_archive

    def spy(*args, **kwargs):
        threads.append(threading.current_thread() is threading.main_thread())
        return real(*args, **kwargs)

    monkeypatch.setattr(restore, "read_archive", spy)
    r = await _post(app_kit, "/api/v1/setup/restore", _archive(), dry_run=True)
    assert r.status_code == 200, r.text
    assert threads == [False]
