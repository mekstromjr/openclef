"""Background MusicBrainz lookups after a multi-file upload (openclef#42).

The upload makes one `EnrichmentJob` per piece; the worker runs
`run_lookup` for each. A lookup never changes the piece: it keeps the
ranked candidates as a suggestion, which the piece page offers until
someone fills the piece from MusicBrainz or puts the suggestion away.

A busy or unreachable MusicBrainz is tried again, minutes apart, up to
`background_lookup_attempts` times; then the job is marked failed and the
piece keeps the details it has. Uploads sent together share a batch, and
the person who sent them hears once, when the batch's last lookup ends.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import ColumnElement, and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.enrichment import EnrichmentJob
from openclef.models.enums import EnrichmentJobStatus as Status
from openclef.models.library import Arrangement
from openclef.services.musicbrainz import LookupUnavailable, MusicBrainz
from openclef.services.notifications import NotificationKind, notify
from openclef.services.work_match import Candidate, Wanted

log = structlog.get_logger(__name__)

FINISHED = (Status.SUCCEEDED, Status.NO_MATCH, Status.FAILED)
STALE_AFTER = timedelta(days=1)


class TryLater(Exception):
    """MusicBrainz didn't answer; the worker runs the job again later."""


def candidate_json(candidate: Candidate) -> dict[str, Any]:
    """A candidate as the lookup API and the saved suggestion show it."""

    def names(credits) -> list[str]:
        return [c.sort_name if c.sort_name else c.name for c in credits]

    return {
        "id": candidate.id,
        "title": candidate.title,
        "disambiguation": candidate.disambiguation,
        "type": candidate.type,
        "composer": names(candidate.composers),
        "arranger": names(candidate.arrangers),
        "lyricist": names(candidate.lyricists),
        "catalogue": [r.text for r in candidate.catalogue],
        "passes": candidate.passes,
    }


def is_open() -> ColumnElement[bool]:
    """A suggestion still waiting for someone: found works, and nobody has
    filled the piece from MusicBrainz or put it away since."""
    return and_(
        EnrichmentJob.status == Status.SUCCEEDED,
        EnrichmentJob.selected_candidate_id.is_(None),
        EnrichmentJob.dismissed_at.is_(None),
    )


def has_open_suggestion() -> ColumnElement[bool]:
    """For the library filter: the piece has a suggestion waiting."""
    return (
        select(EnrichmentJob.id)
        .where(EnrichmentJob.arrangement_id == Arrangement.id, is_open())
        .exists()
    )


async def settle(db: AsyncSession, arrangement_id: uuid.UUID, *, chosen: str | None = None) -> None:
    """Close the piece's open suggestions: a work was chosen (`chosen`), or
    they were put away. Doesn't commit."""
    values: dict[str, Any] = (
        {"selected_candidate_id": chosen} if chosen else {"dismissed_at": datetime.now(UTC)}
    )
    await db.execute(
        update(EnrichmentJob)
        .where(EnrichmentJob.arrangement_id == arrangement_id, is_open())
        .values(**values)
        .execution_options(synchronize_session=False)
    )


async def latest(db: AsyncSession, arrangement_id: uuid.UUID) -> EnrichmentJob | None:
    """The piece's newest lookup, if it is still running or its suggestion
    is still open: what the piece page shows."""
    job = (
        await db.execute(
            select(EnrichmentJob)
            .where(EnrichmentJob.arrangement_id == arrangement_id)
            .order_by(EnrichmentJob.created_at.desc(), EnrichmentJob.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if job is None:
        return None
    # A lookup that died without finishing (a worker lost for good) stops
    # showing as under way after a day; Find details still works.
    fresh = job.created_at > datetime.now(UTC) - STALE_AFTER
    waiting = job.status in (Status.PENDING, Status.RUNNING) and fresh
    open_ = (
        job.status == Status.SUCCEEDED
        and job.selected_candidate_id is None
        and job.dismissed_at is None
    )
    return job if waiting or open_ else None


def wanted_for(arrangement: Arrangement) -> Wanted:
    return Wanted(
        title=(arrangement.title or "").strip(),
        composers=[c for c in arrangement.composer or [] if c.strip()],
        catalogue=(arrangement.opus_catalog_number or "").strip() or None,
        arrangers=[a for a in arrangement.arranger or [] if a.strip()],
    )


async def run_lookup(
    db: AsyncSession, musicbrainz: MusicBrainz, job_id: uuid.UUID, *, attempts_allowed: int
) -> Status | None:
    """Run one lookup job. Returns its final status, or None when there was
    nothing to do (already finished, or gone). Raises `TryLater` when
    MusicBrainz didn't answer and the job has tries left."""
    job, batch = await _lock(db, job_id)
    if job is None or job.status in FINISHED:
        await db.rollback()
        return None
    arrangement = await db.get(Arrangement, job.arrangement_id)
    if arrangement is None or arrangement.deleted_at is not None:
        return await _finish(db, job, batch, Status.NO_MATCH, error="piece deleted")
    if arrangement.musicbrainz_work_id is not None:
        # Filled from MusicBrainz while this waited: nothing to suggest.
        job.selected_candidate_id = str(arrangement.musicbrainz_work_id)
        return await _finish(db, job, batch, Status.SUCCEEDED)
    wanted = wanted_for(arrangement)
    if not wanted.title:
        return await _finish(db, job, batch, Status.NO_MATCH)

    # Count the try before asking, so a worker killed mid-lookup still
    # uses one up.
    job.attempts += 1
    job.status = Status.RUNNING
    await db.commit()

    try:
        ranked = await musicbrainz.search(wanted)
    except LookupUnavailable as exc:
        job, batch = await _lock(db, job_id)
        if job is None or job.status in FINISHED:
            await db.rollback()
            return None
        if job.attempts >= attempts_allowed:
            log.warning("openclef.lookup.gave_up", job_id=str(job_id), attempts=job.attempts)
            return await _finish(
                db, job, batch, Status.FAILED, error=str(exc) or "MusicBrainz unavailable"
            )
        job.status = Status.PENDING
        await db.commit()
        raise TryLater(str(job_id)) from None

    if ranked.best is not None:
        # Warm the cache for the work the piece page will open first.
        try:
            await musicbrainz.work(ranked.best.id)
        except Exception as exc:  # only a head start; the page asks again
            log.info("openclef.lookup.prefetch_failed", job_id=str(job_id), error=str(exc))

    job, batch = await _lock(db, job_id)
    if job is None or job.status in FINISHED:
        await db.rollback()
        return None
    job.candidates_jsonb = [candidate_json(c) for c in ranked.candidates]
    job.best_candidate_id = ranked.best.id if ranked.best else None
    # The works are kept either way; only a list worth offering waits on
    # the piece's page (and counts as suggested).
    return await _finish(
        db, job, batch, Status.SUCCEEDED if ranked.worth_suggesting else Status.NO_MATCH
    )


async def give_up(db: AsyncSession, job_id: uuid.UUID, *, error: str) -> Status | None:
    """Finish a job its worker could not run (an error MusicBrainz's
    busy signal doesn't cover, retried until Dramatiq gave up), so it
    doesn't wait forever and its batch is still reported (openclef#100).
    None when it had already finished, or is gone."""
    job, batch = await _lock(db, job_id)
    if job is None or job.status in FINISHED:
        await db.rollback()
        return None
    log.warning("openclef.lookup.gave_up", job_id=str(job_id), attempts=job.attempts, error=error)
    return await _finish(db, job, batch, Status.FAILED, error=error)


async def _lock(
    db: AsyncSession, job_id: uuid.UUID
) -> tuple[EnrichmentJob | None, list[EnrichmentJob]]:
    """Lock the job's whole batch, in id order as every caller does, and
    read it fresh. Locking the batch rather than the one row means of two
    lookups ending together exactly one sees the batch done, and taking
    the rows in one order means they wait for each other, never deadlock."""
    batch_id = (
        await db.execute(select(EnrichmentJob.batch_id).where(EnrichmentJob.id == job_id))
    ).one_or_none()
    if batch_id is None:
        return None, []
    same = (
        EnrichmentJob.batch_id == batch_id[0]
        if batch_id[0] is not None
        else EnrichmentJob.id == job_id
    )
    rows = list(
        (
            await db.execute(
                select(EnrichmentJob)
                .where(same)
                .order_by(EnrichmentJob.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    job = next((r for r in rows if r.id == job_id), None)
    return job, rows


async def _finish(
    db: AsyncSession,
    job: EnrichmentJob,
    batch: list[EnrichmentJob],
    status: Status,
    *,
    error: str | None = None,
) -> Status:
    """Mark the job finished and, if it was the batch's last, tell the
    person who uploaded. The batch must be locked (`_lock`). Commits."""
    job.status = status
    job.error_message = error
    job.completed_at = datetime.now(UTC)
    if all(j.status in FINISHED for j in batch) and job.requested_by is not None:
        await _notify_batch(db, job.requested_by, batch)
    await db.commit()
    log.info("openclef.lookup.done", job_id=str(job.id), status=status.value)
    return status


async def _notify_batch(db: AsyncSession, recipient: uuid.UUID, batch: list[EnrichmentJob]) -> None:
    suggested = [j for j in batch if j.status == Status.SUCCEEDED and j.candidates_jsonb]
    failed = sum(1 for j in batch if j.status == Status.FAILED)
    piece = None
    if len(batch) == 1:
        title = (
            await db.execute(
                select(Arrangement.title).where(Arrangement.id == batch[0].arrangement_id)
            )
        ).scalar_one_or_none()
        piece = (batch[0].arrangement_id, title) if title is not None else None
    notify(
        db,
        [recipient],
        NotificationKind.LOOKUPS_FINISHED,
        actor_name="MusicBrainz",
        arrangement=piece,
        data={"total": len(batch), "suggested": len(suggested), "failed": failed},
    )
