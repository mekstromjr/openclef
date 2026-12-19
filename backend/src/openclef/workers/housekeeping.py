"""The worker's housekeeping loop (openclef#45).

A thread in the worker process wakes every `housekeeping_interval_seconds`
and runs `run_once`: it purges deleted pieces and removed files past their
retention, then takes a backup if one is due. A thread in the always-on
worker rather than a CronJob: it runs wherever the worker runs, restarts
with it, and its failures show in the worker's logs and in Settings.

A Postgres advisory lock makes sure only one runs at a time, should a
second worker ever start (or a deploy overlap the old pod and the new).

Run one pass by hand with `python -m openclef.workers.housekeeping`, adding
`--backup-now` to write a backup whether or not one is due.
"""

from __future__ import annotations

import asyncio
import threading

import dramatiq
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from openclef.config import get_settings
from openclef.services.backup import backup_step
from openclef.services.recovery import purge_deleted
from openclef.services.schema_guard import SchemaAhead, check_schema
from openclef.storage import build_storage

log = structlog.get_logger()

# pg_try_advisory_lock key: "openclef" + housekeeping, any stable bigint.
LOCK_KEY = 0x0C1EF_45


async def run_once(*, requested_backup: bool = False) -> bool:
    """One housekeeping pass: the purge, then a backup if one is due (or
    an admin asked for one). False when another pass holds the lock."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    storage = build_storage()
    try:
        async with engine.connect() as lock_conn:
            got = (
                await lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})
            ).scalar()
            if not got:
                log.info("openclef.housekeeping.busy")
                return False
            try:
                async with AsyncSession(engine, expire_on_commit=False) as session:
                    # A purge that fails outright (the database gone, say)
                    # must not cost the backup its turn (openclef#100).
                    try:
                        purged = await purge_deleted(session, storage)
                    except Exception:
                        await session.rollback()
                        log.exception("openclef.housekeeping.purge_failed")
                    else:
                        if any(vars(purged).values()):
                            log.info("openclef.housekeeping.purged", **vars(purged))
                    try:
                        await backup_step(session, storage, requested=requested_backup)
                    except Exception:
                        await session.rollback()
                        log.exception("openclef.housekeeping.backup_step_failed")
            finally:
                await lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
        return True
    finally:
        await engine.dispose()


class Housekeeping(dramatiq.Middleware):
    """Starts the loop when a worker process boots; stops it at shutdown."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def after_worker_boot(self, broker: dramatiq.Broker, worker: dramatiq.Worker) -> None:
        interval = get_settings().housekeeping_interval_seconds
        if interval <= 0:
            log.info("openclef.housekeeping.disabled")
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, args=(interval,), name="housekeeping", daemon=True
        )
        self._thread.start()

    def before_worker_shutdown(self, broker: dramatiq.Broker, worker: dramatiq.Worker) -> None:
        self._stop.set()

    def _loop(self, interval: int) -> None:
        # A short first wait lets the worker settle after a deploy.
        wait = min(60, interval)
        while not self._stop.wait(wait):
            try:
                asyncio.run(run_once())
            except Exception:
                log.exception("openclef.housekeeping.failed")
            wait = interval


if __name__ == "__main__":
    import sys

    requested = "--backup-now" in sys.argv[1:]
    print("ran" if asyncio.run(run_once(requested_backup=requested)) else "another pass is running")


class SchemaRefused(dramatiq.middleware.MiddlewareError):
    """Raised from before_worker_boot, the one hook whose errors Dramatiq
    lets through: the worker process stops instead of starting."""


async def _check_schema() -> None:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        await check_schema(engine, process="worker")
    finally:
        await engine.dispose()


class SchemaGuard(dramatiq.Middleware):
    """Refuse to start the worker on a database a newer release wrote
    (openclef#45). An unreachable database is left to the jobs to report."""

    def before_worker_boot(self, broker: dramatiq.Broker, worker: dramatiq.Worker) -> None:
        try:
            asyncio.run(_check_schema())
        except SchemaAhead as exc:
            log.critical("openclef.schema_check.refused", process="worker", error=str(exc))
            raise SchemaRefused(str(exc)) from exc
