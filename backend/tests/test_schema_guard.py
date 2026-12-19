"""Refusing to start on a database a newer release wrote (openclef#45)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from openclef.routers._restore import expected_revision
from openclef.services.schema_guard import (
    SchemaAhead,
    check_schema,
    database_revision,
    judge,
    known_revisions,
)
from openclef.workers import housekeeping
from openclef.workers.housekeeping import SchemaGuard, SchemaRefused


def test_every_migration_is_known():
    known = known_revisions()
    assert expected_revision() in known
    assert {"0001_baseline", "0015_recoverable_deletes"} <= known


def test_a_known_revision_or_none_is_fine():
    judge(None, frozenset({"a"}))
    judge("a", frozenset({"a"}))


def test_an_unknown_revision_is_refused():
    with pytest.raises(SchemaAhead, match="0099_future"):
        judge("0099_future", frozenset({"a"}))


async def test_the_test_database_is_on_this_builds_head(database_url, apply_migrations):
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        assert await database_revision(engine) == expected_revision()
        await check_schema(engine, process="test")
    finally:
        await engine.dispose()


async def test_a_database_on_a_newer_migration_is_refused(database_url, apply_migrations):
    engine = create_async_engine(database_url, poolclass=NullPool)
    head = expected_revision()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE alembic_version SET version_num = '0099_future'"))
        with pytest.raises(SchemaAhead):
            await check_schema(engine, process="test")
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": head})
        await engine.dispose()


async def test_a_fresh_database_with_no_migrations_starts(database_url, apply_migrations):
    """A database nobody has migrated yet has no revision table at all."""
    from sqlalchemy.engine import make_url

    admin = create_async_engine(database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    name = "openclef_guard_fresh"
    fresh = create_async_engine(make_url(database_url).set(database=name), poolclass=NullPool)
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f"DROP DATABASE IF EXISTS {name}"))
            await conn.execute(text(f"CREATE DATABASE {name}"))
        assert await database_revision(fresh) is None
        await check_schema(fresh, process="test")
    finally:
        await fresh.dispose()
        async with admin.connect() as conn:
            await conn.execute(text(f"DROP DATABASE IF EXISTS {name}"))
        await admin.dispose()


async def test_an_unreachable_database_never_stops_startup():
    """A short outage must not become a crash loop: /health reports it."""
    engine = create_async_engine(
        "postgresql+asyncpg://nobody:x@127.0.0.1:1/none", poolclass=NullPool
    )
    try:
        await check_schema(engine, process="test")
    finally:
        await engine.dispose()


def test_the_worker_stops_booting_on_a_newer_database(monkeypatch):
    async def ahead():
        raise SchemaAhead("newer")

    monkeypatch.setattr(housekeeping, "_check_schema", ahead)
    with pytest.raises(SchemaRefused):
        SchemaGuard().before_worker_boot(None, None)


def test_the_worker_boots_when_the_database_is_fine(monkeypatch):
    async def fine():
        return None

    monkeypatch.setattr(housekeeping, "_check_schema", fine)
    SchemaGuard().before_worker_boot(None, None)


def test_the_worker_carries_the_guard():
    import openclef.workers.tasks  # noqa: F401  (adds the middleware)
    from openclef.workers import broker

    assert any(isinstance(m, SchemaGuard) for m in broker.middleware)


def test_dramatiq_lets_a_before_worker_boot_refusal_through(monkeypatch):
    """Dramatiq logs and swallows most middleware errors; a MiddlewareError
    from a before_ hook is the one that stops the worker."""
    import dramatiq
    from dramatiq.brokers.stub import StubBroker

    async def ahead():
        raise SchemaAhead("newer")

    monkeypatch.setattr(housekeeping, "_check_schema", ahead)
    stub = StubBroker(middleware=[SchemaGuard()])
    with pytest.raises(SchemaRefused):
        dramatiq.Worker(stub, worker_threads=1).start()


async def test_the_app_refuses_to_start_on_a_newer_database(monkeypatch):
    from openclef import main

    async def ahead(_engine, *, process):
        assert process == "app"
        raise SchemaAhead("newer")

    monkeypatch.setattr(main, "check_schema", ahead)
    with pytest.raises(SchemaAhead):
        async with main.lifespan(main.app):
            pass


def test_the_entrypoint_check_explains_and_fails(monkeypatch, capsys):
    from openclef.services import schema_guard

    async def ahead(_engine, *, process):
        assert process == "entrypoint"
        raise SchemaAhead("The database is on migration 0099_future")

    monkeypatch.setattr(schema_guard, "check_schema", ahead)
    assert schema_guard.main() == 1
    assert "0099_future" in capsys.readouterr().err


def test_the_entrypoint_check_passes_quietly(monkeypatch):
    from openclef.services import schema_guard

    async def fine(_engine, *, process):
        return None

    monkeypatch.setattr(schema_guard, "check_schema", fine)
    assert schema_guard.main() == 0
