"""Refusing to run on a database newer than the code (openclef#45).

Code that doesn't know the database's migration could misread or damage
data written by a newer release: after a rollback, say. The app's
entrypoint migrates first, and Alembic already stops there, but the
worker never runs it and an install may turn auto-migrate off. Both
processes call `check_schema` as they start.

It refuses only on a definite answer: the database names a revision this
build doesn't ship. No revision table yet (a fresh install, before its
first migration) is fine. A database that can't be reached is not this
check's business: the app starts and reports it on /health, as before, so
a short outage never turns into a crash loop.
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

import structlog
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

import openclef

log = structlog.get_logger()


class SchemaAhead(RuntimeError):
    """The database is on a migration this build doesn't know."""


@cache
def known_revisions() -> frozenset[str]:
    scripts = ScriptDirectory(str(Path(openclef.__file__).parent / "alembic"))
    return frozenset(revision.revision for revision in scripts.walk_revisions())


async def database_revision(engine: AsyncEngine) -> str | None:
    """The database's migration, or None when it has none yet. Raises
    OperationalError (and friends) when the database can't be reached."""
    async with engine.connect() as conn:
        exists = (await conn.execute(text("SELECT to_regclass('public.alembic_version')"))).scalar_one()
        if exists is None:
            return None
        return (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()


def judge(revision: str | None, known: frozenset[str]) -> None:
    """Raise SchemaAhead when the database's revision isn't one of ours."""
    if revision is not None and revision not in known:
        raise SchemaAhead(
            f"The database is on migration {revision}, which this OpenClef doesn't know: it was "
            "written by a newer release. Run that release (or newer) instead. Starting this one "
            "could damage the library."
        )


async def check_schema(engine: AsyncEngine, *, process: str) -> None:
    try:
        revision = await database_revision(engine)
    except (OperationalError, DBAPIError, ProgrammingError, OSError) as exc:
        log.warning("openclef.schema_check.skipped", process=process, error=str(exc)[:300])
        return
    judge(revision, known_revisions())
    log.info("openclef.schema_check.ok", process=process, revision=revision)
