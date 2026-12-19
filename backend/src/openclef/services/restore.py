"""Restoring a backup archive into an empty install (openclef#45).

An archive (services.backup) holds a pg_dump of OpenClef's database and a
manifest of the stored files; the files themselves stay in storage.
Restoring loads the dump in place of the install's empty tables.

It must never run over a library. One rule guards it, inside the same
transaction as the load: every table is locked and counted first, and if
any holds a row the restore stops before changing anything. The only
rows allowed are the one admin doing the restore (their account and
settings), since restoring from Settings needs someone signed in. Then
the empty tables are dropped and recreated from the dump, which adds the
foreign keys after the data, so no load order matters. A failure at any
point rolls the whole transaction back.

Only archives from the schema revision this build ships are accepted: a
dump is recreated exactly as it was, so an older one would leave the
database behind the code (and a newer one ahead of it).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import tarfile
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import structlog
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.config import Settings, get_settings
from openclef.services.backup import DUMP_NAME, FORMAT_VERSION, MANIFEST_NAME
from openclef.storage import Storage, StorageError

log = structlog.get_logger()

# Members larger than this aren't from an OpenClef archive.
MAX_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_DUMP_BYTES = 2 * 1024 * 1024 * 1024
# How many missing files the check names.
MISSING_SHOWN = 20

# Objects a restore recreates. Anything else in a dump (extensions,
# schemas, event triggers, languages) is left out: the install keeps its
# own, and an archive can't add more.
RESTORED_KINDS = (
    "TABLE DATA",
    "FK CONSTRAINT",
    "SEQUENCE OWNED BY",
    "SEQUENCE SET",
    "TABLE",
    "CONSTRAINT",
    "INDEX",
    "TYPE",
    "FUNCTION",
    "SEQUENCE",
    "DEFAULT",
    "TRIGGER",
)
_TOC_ENTRY = re.compile(
    r"^\d+; \d+ \d+ (?P<kind>" + "|".join(map(re.escape, RESTORED_KINDS)) + r") (?P<schema>\S+) "
)

# Tables whose rows never stop a restore: the migration marker, and the
# worker's own record of backups (a new install's worker writes one within
# minutes). The restore replaces both with the backup's.
NOT_COUNTED = ("alembic_version", "backup_runs")
_NOT_COUNTED_SQL = ", ".join(f"'{name}'" for name in NOT_COUNTED)

# How long the restore waits for other connections to let go of a table.
LOCK_WAIT = "30s"

# The guard's error, so the caller can tell it from any other failure.
NOT_EMPTY = "openclef_restore_not_empty"


class RestoreRefused(Exception):
    """The archive or the install can't be restored; nothing was changed."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class Archive:
    manifest: dict
    dump: Path


@dataclass
class Checked:
    created_at: str
    version: str
    schema_revision: str
    files_total: int
    files_found: int
    missing: list[str] = field(default_factory=list)


def read_archive(path: Path, folder: Path, *, expected_revision: str) -> Archive:
    """Take the manifest and dump out of an uploaded archive into `folder`
    and check they are an OpenClef backup this build can restore. Only
    those two members are read, by name; nothing else is extracted.

    Plain tar only, as `write_backup` writes it: a compressed archive would
    be decompressed whole before any size check (openclef#100). Blocking
    file work: call it from a thread."""
    try:
        with tarfile.open(path, mode="r:") as archive:
            members = {m.name: m for m in archive.getmembers()}
            manifest_member = members.get(MANIFEST_NAME)
            dump_member = members.get(DUMP_NAME)
            if manifest_member is None or dump_member is None:
                raise RestoreRefused("not_a_backup", "manifest.json or openclef.dump is missing")
            if not (manifest_member.isfile() and dump_member.isfile()):
                raise RestoreRefused(
                    "not_a_backup", "manifest.json and openclef.dump must be files"
                )
            if manifest_member.size > MAX_MANIFEST_BYTES or dump_member.size > MAX_DUMP_BYTES:
                raise RestoreRefused("not_a_backup", "a member is too large")
            source = archive.extractfile(manifest_member)
            if source is None:
                raise RestoreRefused("not_a_backup", "manifest.json can't be read")
            try:
                manifest = json.loads(source.read())
            except ValueError:
                raise RestoreRefused("not_a_backup", "manifest.json isn't JSON") from None
            dump = folder / DUMP_NAME
            source = archive.extractfile(dump_member)
            if source is None:
                raise RestoreRefused("not_a_backup", "openclef.dump can't be read")
            with open(dump, "wb") as out:
                while chunk := source.read(1024 * 1024):
                    out.write(chunk)
    except tarfile.TarError:
        raise RestoreRefused("not_a_backup", "not a tar archive") from None
    if not isinstance(manifest, dict) or manifest.get("app") != "openclef":
        raise RestoreRefused("not_a_backup", "not an OpenClef backup")
    if manifest.get("format") != FORMAT_VERSION:
        raise RestoreRefused("unknown_format", f"archive format {manifest.get('format')!r}")
    revision = manifest.get("schema_revision")
    if revision != expected_revision:
        raise RestoreRefused(
            "schema_mismatch",
            f"the backup is from database version {revision}, this OpenClef is on {expected_revision}",
        )
    if not isinstance(manifest.get("files"), list):
        raise RestoreRefused("not_a_backup", "manifest.json lists no files")
    return Archive(manifest=manifest, dump=dump)


async def check_files(storage: Storage, archive: Archive) -> Checked:
    """How many of the files the backup refers to are in storage now. The
    archive holds none of them: a missing upload means a piece that opens
    to nothing."""
    keys = [
        f["key"]
        for f in archive.manifest["files"]
        if isinstance(f, dict) and isinstance(f.get("key"), str)
    ]
    missing: list[str] = []
    found = 0
    for key in keys:
        try:
            present = await storage.exists(key)
        except StorageError:
            # Not a key this app writes (`../`, an absolute path): the
            # manifest wasn't made by a backup (openclef#100).
            raise RestoreRefused(
                "not_a_backup", f"manifest.json names an invalid file: {key!r}"
            ) from None
        if present:
            found += 1
        else:
            missing.append(key)
    manifest = archive.manifest
    return Checked(
        created_at=str(manifest.get("created_at") or ""),
        version=str(manifest.get("version") or ""),
        schema_revision=str(manifest.get("schema_revision") or ""),
        files_total=len(keys),
        files_found=found,
        missing=missing[:MISSING_SHOWN],
    )


def guard_sql(allowed_user: uuid.UUID | None) -> str:
    """The restore's first statement: lock every table, and stop the whole
    transaction if any row is in the way. The only rows allowed are the
    restoring admin's own account and settings."""
    # A uuid.UUID prints as hex digits and dashes only, so it is safe to
    # write into the SQL.
    allowed = f"'{uuid.UUID(str(allowed_user))}'::uuid" if allowed_user else "NULL::uuid"
    return f"""
DO $guard$
DECLARE r record; n bigint;
BEGIN
  FOR r IN SELECT tablename FROM pg_tables
           WHERE schemaname = 'public' AND tablename NOT IN ({_NOT_COUNTED_SQL})
           ORDER BY tablename LOOP
    EXECUTE format('LOCK TABLE %I IN ACCESS EXCLUSIVE MODE', r.tablename);
    IF r.tablename = 'users' THEN
      EXECUTE $q$SELECT count(*) FROM users WHERE id IS DISTINCT FROM {allowed}$q$ INTO n;
    ELSIF r.tablename = 'user_settings' THEN
      EXECUTE $q$SELECT count(*) FROM user_settings WHERE user_id IS DISTINCT FROM {allowed}$q$ INTO n;
    ELSE
      EXECUTE format('SELECT count(*) FROM %I', r.tablename) INTO n;
    END IF;
    IF n > 0 THEN
      RAISE EXCEPTION '{NOT_EMPTY}: %', r.tablename;
    END IF;
  END LOOP;
END
$guard$;
"""


async def rows_in_the_way(db: AsyncSession, allowed_user: uuid.UUID | None) -> list[str]:
    """Tables holding rows a restore would refuse over (no locks: for the
    check and for showing the option). The guard decides for real."""
    tables = (
        (
            await db.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                    f"AND tablename NOT IN ({_NOT_COUNTED_SQL}) ORDER BY tablename"
                )
            )
        )
        .scalars()
        .all()
    )
    busy: list[str] = []
    for table in tables:
        if table == "users":
            query, params = (
                "SELECT EXISTS (SELECT 1 FROM users WHERE id IS DISTINCT FROM :u)",
                {"u": allowed_user},
            )
        elif table == "user_settings":
            query = "SELECT EXISTS (SELECT 1 FROM user_settings WHERE user_id IS DISTINCT FROM :u)"
            params = {"u": allowed_user}
        else:
            query, params = f'SELECT EXISTS (SELECT 1 FROM "{table}")', {}
        if (await db.execute(text(query), params)).scalar_one():
            busy.append(table)
    return busy


def restore_list(toc: str) -> str:
    """The dump's table of contents with only the kinds a restore recreates."""
    kept = []
    for line in toc.splitlines():
        match = _TOC_ENTRY.match(line)
        if match and match["schema"] in ("public", "-"):
            kept.append(line)
    return "\n".join(kept) + "\n"


def _pg_env(settings: Settings) -> dict[str, str]:
    url = make_url(settings.database_url)
    env = {
        **os.environ,
        "PGHOST": url.host or "localhost",
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "",
        "PGDATABASE": url.database or "",
    }
    if url.password is not None:
        env["PGPASSWORD"] = str(url.password)
    return env


async def _run(args: list[str], env: dict[str, str], timeout: float) -> tuple[int, str, str]:
    try:
        process = await asyncio.create_subprocess_exec(
            *args, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except FileNotFoundError:
        raise RestoreRefused("tools_missing", f"{args[0]} not found") from None
    try:
        out, err = await asyncio.wait_for(process.communicate(), timeout)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise RestoreRefused("timed_out", f"{args[0]} took too long") from None
    return process.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


async def load_dump(
    archive: Archive,
    folder: Path,
    *,
    allowed_user: uuid.UUID | None,
    settings: Settings | None = None,
) -> None:
    """Replace the install's empty tables with the dump, in one transaction
    that starts with the guard. Raises RestoreRefused("not_empty") when the
    guard finds rows; any other failure is RestoreRefused("restore_failed").
    Either way nothing is left changed."""
    settings = settings or get_settings()
    env = _pg_env(settings)
    timeout = settings.backup_dump_timeout_seconds
    code, toc, err = await _run(
        [settings.pg_restore_path, "--list", str(archive.dump)], env, timeout
    )
    if code != 0:
        raise RestoreRefused("not_a_backup", f"openclef.dump can't be read: {err.strip()[-300:]}")
    listing = folder / "restore.list"
    listing.write_text(restore_list(toc))
    script = folder / "restore.sql"
    code, _, err = await _run(
        [
            settings.pg_restore_path,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            f"--use-list={listing}",
            f"--file={script}",
            str(archive.dump),
        ],
        env,
        timeout,
    )
    if code != 0:
        raise RestoreRefused("not_a_backup", f"openclef.dump can't be read: {err.strip()[-300:]}")
    guard = folder / "guard.sql"
    # Wait a little for other connections' locks, never forever.
    guard.write_text(f"SET LOCAL lock_timeout = '{LOCK_WAIT}';\n" + guard_sql(allowed_user))
    code, _, err = await _run(
        [
            settings.psql_path,
            "--no-psqlrc",
            "--quiet",
            "--single-transaction",
            "--set=ON_ERROR_STOP=1",
            f"--file={guard}",
            f"--file={script}",
        ],
        env,
        timeout,
    )
    if code != 0:
        if "lock timeout" in err:
            raise RestoreRefused("busy", "the database is in use; try again in a moment")
        if NOT_EMPTY in err:
            table = err.split(NOT_EMPTY + ":", 1)[1].split()[0] if NOT_EMPTY + ":" in err else ""
            raise RestoreRefused("not_empty", table)
        log.error("openclef.restore.failed", error=err.strip()[-2000:])
        raise RestoreRefused("restore_failed", err.strip()[-300:])
    log.info("openclef.restore.done", created_at=archive.manifest.get("created_at"))


async def restore_upload(
    upload_path: Path,
    db: AsyncSession,
    storage: Storage,
    *,
    allowed_user: uuid.UUID | None,
    expected_revision: str,
    dry_run: bool,
    settings: Settings | None = None,
) -> Checked:
    """Check an uploaded archive and, unless `dry_run`, restore it. The
    caller's session is ended before the load, so it holds no locks the
    guard would wait for."""
    busy = await rows_in_the_way(db, allowed_user)
    await db.rollback()
    if busy:
        raise RestoreRefused("not_empty", ", ".join(busy))
    with tempfile.TemporaryDirectory(prefix="openclef-restore-") as tmp:
        folder = Path(tmp)
        # Up to 2 GiB of tar reading and writing: off the event loop, so
        # every other request keeps being answered meanwhile.
        archive = await asyncio.to_thread(
            read_archive, upload_path, folder, expected_revision=expected_revision
        )
        checked = await check_files(storage, archive)
        if not dry_run:
            await load_dump(archive, folder, allowed_user=allowed_user, settings=settings)
    return checked
