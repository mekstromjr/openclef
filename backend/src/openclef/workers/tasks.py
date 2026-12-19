"""Dramatiq actors. The API enqueues; `dramatiq openclef.workers.tasks` runs them.

Each job runs its async body under a fresh `asyncio.run()`, so the DB
engine and storage client are created inside that loop and disposed
before it closes. Never reuse `openclef.db.engine` here: asyncpg
connections belong to the loop that opened them.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from collections.abc import AsyncIterator

import dramatiq
import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from openclef import workers
from openclef.config import get_settings
from openclef.models.library import Part
from openclef.services.display_copy import build_display_copy
from openclef.services.lookups import TryLater, give_up, run_lookup
from openclef.services.musicbrainz import MusicBrainz
from openclef.services.uploads import display_key, thumbnail_key
from openclef.storage import KeyNotFoundError, build_storage
from openclef.workers.housekeeping import Housekeeping, SchemaGuard, run_once
from openclef.workers.thumbnails import render_first_page_png

log = structlog.get_logger()

# Purges and backups on a timer inside the worker process (openclef#45).
workers.broker.add_middleware(Housekeeping())

# The worker never runs the entrypoint's migration, yet it purges and
# writes backups: it must not start on a database a newer release wrote.
workers.broker.add_middleware(SchemaGuard())


async def _single_chunk(payload: bytes) -> AsyncIterator[bytes]:
    yield payload


async def _file_chunks(path: str, size: int = 1024 * 1024) -> AsyncIterator[bytes]:
    with open(path, "rb") as source:
        while chunk := source.read(size):
            yield chunk


async def generate_thumbnail(part_id: uuid.UUID) -> bool:
    """Render and store the part's thumbnail. Returns False when the part
    (or its PDF) no longer exists, which is not an error worth retrying."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    storage = build_storage()
    try:
        async with AsyncSession(engine) as session:
            storage_key = (
                await session.execute(select(Part.storage_key).where(Part.id == part_id))
            ).scalar_one_or_none()
            if storage_key is None:
                log.info("openclef.thumbnail.part_gone", part_id=str(part_id))
                return False
            # End the read now: no transaction stays open while the PDF is
            # downloaded, rendered and uploaded (openclef#100).
            await session.commit()
            try:
                body = await storage.get(storage_key)
            except KeyNotFoundError:
                log.warning("openclef.thumbnail.pdf_missing", part_id=str(part_id))
                return False
            with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp:
                async for chunk in body:
                    tmp.write(chunk)
                tmp.flush()
                png = render_first_page_png(tmp.name, settings.thumbnail_width_px)

            key = thumbnail_key(part_id)
            await storage.put(key, _single_chunk(png))
            result = await session.execute(
                update(Part).where(Part.id == part_id).values(thumbnail_storage_key=key)
            )
            await session.commit()
            if result.rowcount == 0:
                # Part deleted while rendering: don't leave an unreachable PNG.
                await storage.delete(key)
                return False
        log.info("openclef.thumbnail.done", part_id=str(part_id), bytes=len(png))
        return True
    finally:
        await engine.dispose()


@dramatiq.actor(queue_name="thumbnails", max_retries=3, time_limit=120_000)
def render_thumbnail(part_id: str) -> None:
    asyncio.run(generate_thumbnail(uuid.UUID(part_id)))


async def generate_display_copy(part_id: uuid.UUID) -> bool:
    """Decide what the viewer gets for a part (openclef#87): a smaller copy
    when its scan is oversized, else the original. Returns False when the
    part (or its PDF) no longer exists. A part already decided is left."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    storage = build_storage()
    try:
        async with AsyncSession(engine) as session:
            row = (
                await session.execute(
                    select(Part.storage_key, Part.file_size_bytes, Part.display_storage_key).where(
                        Part.id == part_id
                    )
                )
            ).one_or_none()
            if row is None:
                log.info("openclef.display_copy.part_gone", part_id=str(part_id))
                return False
            storage_key, size, decided = row
            if decided is not None:
                return True
            # End the read now. The copy can take minutes, and an open
            # transaction would hold a lock on `parts` all that time: a
            # migration altering `parts`, and every query queued behind it,
            # would wait for the job (openclef#100).
            await session.commit()
            try:
                body = await storage.get(storage_key)
            except KeyNotFoundError:
                log.warning("openclef.display_copy.pdf_missing", part_id=str(part_id))
                return False
            key, key_size = storage_key, size
            with tempfile.TemporaryDirectory() as folder:
                source = os.path.join(folder, "source.pdf")
                target = os.path.join(folder, "display.pdf")
                with open(source, "wb") as out:
                    async for chunk in body:
                        out.write(chunk)
                try:
                    result = build_display_copy(
                        source,
                        target,
                        max_dpi=settings.display_max_dpi,
                        max_pixels=settings.display_max_image_pixels,
                    )
                except Exception as exc:
                    # A PDF pypdf can't rewrite is viewed as it is; pdf.js
                    # may still read it. Deciding it stops the backfill
                    # trying again.
                    log.warning(
                        "openclef.display_copy.failed", part_id=str(part_id), error=str(exc)
                    )
                    result = None
                if result is not None and result.shrunk:
                    key, key_size = display_key(part_id), os.path.getsize(target)
                    await storage.put(key, _file_chunks(target))
            updated = await session.execute(
                update(Part)
                .where(Part.id == part_id, Part.display_storage_key.is_(None))
                .values(
                    display_storage_key=key,
                    display_size_bytes=key_size,
                    # Unread PDFs count too: nothing says they're light.
                    display_left_oversized=result is None or bool(result.skipped),
                )
            )
            await session.commit()
            if updated.rowcount == 0 and key != storage_key:
                # Part deleted meanwhile: don't leave an unreachable copy.
                # (Decided by another run instead: that run wrote this same
                # key, which must stay.)
                gone = (
                    await session.execute(select(Part.id).where(Part.id == part_id))
                ).first() is None
                if gone:
                    await storage.delete(key)
        log.info(
            "openclef.display_copy.done",
            part_id=str(part_id),
            shrunk=result.shrunk if result else 0,
            skipped=result.skipped if result else {},
            bytes=key_size,
            original_bytes=size,
        )
        return True
    finally:
        await engine.dispose()


# Long scores take a while: the Messiah's 262 1200-dpi pages took ~30 s
# on a laptop core; the worker pod has far less CPU.
@dramatiq.actor(queue_name="display", max_retries=2, time_limit=30 * 60_000)
def make_display_copy(part_id: str) -> None:
    asyncio.run(generate_display_copy(uuid.UUID(part_id)))


async def look_up(job_id: uuid.UUID) -> None:
    """One background MusicBrainz lookup (openclef#42). Raises `TryLater`
    when MusicBrainz didn't answer and the job has tries left."""
    from redis.asyncio import Redis

    settings = get_settings()
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    redis = Redis.from_url(settings.redis_url)
    try:
        musicbrainz = MusicBrainz(
            redis, settings, timeout=settings.background_lookup_timeout_seconds
        )
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await run_lookup(
                session, musicbrainz, job_id, attempts_allowed=settings.background_lookup_attempts
            )
    finally:
        await redis.aclose()
        await engine.dispose()


def _retry_lookup(retries: int, exc: Exception) -> bool:
    """Busy MusicBrainz (TryLater): always, since the job counts its own
    tries and marks itself failed after the last. Anything else (the
    database restarting, say): three more goes. With `retry_when` set,
    Dramatiq ignores `max_retries`, so this is the whole rule."""
    return isinstance(exc, TryLater) or retries < 3


# Tried again 2, 4, 8, 16, then 30 minutes later. When the rule above says
# no, `lookup_gave_up` marks the job failed.
@dramatiq.actor(
    queue_name="lookups",
    min_backoff=120_000,
    max_backoff=30 * 60_000,
    time_limit=10 * 60_000,
    retry_when=_retry_lookup,
    on_retry_exhausted="lookup_gave_up",
)
def look_up_piece(job_id: str) -> None:
    asyncio.run(look_up(uuid.UUID(job_id)))


async def finish_given_up(job_id: uuid.UUID) -> None:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await give_up(session, job_id, error="the lookup kept failing")
    finally:
        await engine.dispose()


@dramatiq.actor(queue_name="lookups", max_retries=3)
def lookup_gave_up(message: dict, retry_info: dict) -> None:
    """Dramatiq sends this when `look_up_piece` runs out of retries: the
    original message, and how many tries it had."""
    asyncio.run(finish_given_up(uuid.UUID(message["args"][0])))


class HousekeepingBusy(Exception):
    """Another pass holds the lock; Dramatiq retries the message."""


@dramatiq.actor(queue_name="housekeeping", max_retries=6, min_backoff=30_000, time_limit=3_600_000)
def backup_now() -> None:
    """An admin's Back up now (openclef#45): one housekeeping pass that
    writes a backup whether or not one is due."""
    if not asyncio.run(run_once(requested_backup=True)):
        raise HousekeepingBusy
