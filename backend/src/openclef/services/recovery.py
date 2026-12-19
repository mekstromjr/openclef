"""Deleted pieces, parts and setlists wait in Recently deleted (openclef#45).

- Deleting a piece hides it (`Arrangement.deleted_at`). Its parts, files,
  tags and notes stay until `purge_deleted` runs after the retention, and
  any member can restore it until then: `restore_piece` puts back its
  setlist entries too.
- Deleting a part hides it the same way (`Part.deleted_at`), with its
  notes and page flow. Any member can restore it while its piece is in the
  library. A part deleted on its own keeps its own clock: restoring its
  piece doesn't bring it back.
- Deleting a setlist hides it with its entries and shares
  (`Setlist.deleted_at`); its owner can restore it.
- Deleting a track hides it the same way (`Track.deleted_at`); any member
  can restore it while its piece, and its part if it's pinned to one, are
  in the library. A track on a deleted part or piece is hidden without a
  mark of its own and comes back with them; the foreign keys erase it with
  them (openclef#95).
- Parts removed before release 0.41 deleted their row at once; their files
  still wait in `storage_purges`.

The worker's housekeeping loop calls `purge_deleted`. Rows go first and
files after the commit: a failed file delete only leaves an orphan. A
part's file keys are read when it's purged, not when it's deleted, since
the worker may finish its viewing copy in between.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.config import get_settings
from openclef.models.library import Arrangement, Part
from openclef.models.operations import StoragePurge
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.track import Track
from openclef.services.uploads import display_key, thumbnail_key
from openclef.storage import Storage

log = structlog.get_logger()


def retention() -> timedelta:
    return timedelta(days=get_settings().deleted_retention_days)


@dataclass
class PurgeResult:
    pieces: int = 0
    parts: int = 0
    tracks: int = 0
    setlists: int = 0
    files: int = 0
    # Files whose delete failed: orphans, or kept in storage_purges to retry.
    failed: int = 0
    # Items that raised and were rolled back, left for the next run.
    skipped: int = 0


def _part_keys(
    storage_key: str, part_id: uuid.UUID, thumb: str | None, display: str | None
) -> list[str]:
    return [storage_key, thumb or thumbnail_key(part_id), display or display_key(part_id)]


async def _piece_keys(db: AsyncSession, arrangement_id: uuid.UUID) -> list[str]:
    rows = (
        await db.execute(
            select(
                Part.storage_key, Part.id, Part.thumbnail_storage_key, Part.display_storage_key
            ).where(Part.arrangement_id == arrangement_id)
        )
    ).all()
    keys: list[str] = []
    for row in rows:
        keys += _part_keys(*row)
    # Tracks cascade with the piece; their files don't.
    keys += (
        (await db.execute(select(Track.storage_key).where(Track.arrangement_id == arrangement_id)))
        .scalars()
        .all()
    )
    return list(dict.fromkeys(keys))


async def purge_deleted(
    db: AsyncSession, storage: Storage, *, now: datetime | None = None
) -> PurgeResult:
    """Erase pieces, parts, tracks and setlists deleted longer ago than the
    retention, and files whose purge time has passed. One item per
    transaction, so a restore never waits long. An item that fails is
    rolled back, logged and left for the next run; the rest still go, and
    so does the backup after them (openclef#100)."""
    result = PurgeResult()
    clock = now or (await db.execute(select(func.now()))).scalar_one()
    cutoff = clock - retention()

    async def each(kind: str, ids, purge) -> None:
        for item_id in ids:
            try:
                await purge(db, storage, item_id, cutoff, result)
            except Exception:
                await db.rollback()
                result.skipped += 1
                log.exception("openclef.recovery.purge_failed", kind=kind, id=str(item_id))

    def due(model):
        return (
            select(model.id)
            .where(model.deleted_at.is_not(None), model.deleted_at < cutoff)
            .order_by(model.deleted_at)
        )

    await each("piece", (await db.execute(due(Arrangement))).scalars().all(), _purge_piece)
    await each("part", (await db.execute(due(Part))).scalars().all(), _purge_part)
    await each("track", (await db.execute(due(Track))).scalars().all(), _purge_track)
    await each("setlist", (await db.execute(due(Setlist))).scalars().all(), _purge_setlist)
    files = (
        (
            await db.execute(
                select(StoragePurge.key)
                .where(StoragePurge.purge_after <= clock)
                .order_by(StoragePurge.purge_after)
            )
        )
        .scalars()
        .all()
    )
    await each("file", files, _purge_file)
    return result


# Each purges one item in its own transaction. The row is re-checked under
# its lock (skip_locked: a restore holding it wins, and the next run tries
# again); rows go first and files after the commit.


async def _purge_piece(
    db: AsyncSession,
    storage: Storage,
    arrangement_id: uuid.UUID,
    cutoff: datetime,
    result: PurgeResult,
) -> None:
    locked = (
        await db.execute(
            select(Arrangement.id)
            .where(
                Arrangement.id == arrangement_id,
                Arrangement.deleted_at.is_not(None),
                Arrangement.deleted_at < cutoff,
            )
            .with_for_update(skip_locked=True)
        )
    ).first()
    if locked is None:
        await db.rollback()
        return
    keys = await _piece_keys(db, arrangement_id)
    # Entries can't come back now; they stay as deleted entries.
    await db.execute(
        update(SetlistItem)
        .where(SetlistItem.removed_arrangement_id == arrangement_id)
        .values(removed_arrangement_id=None, removed_part_id=None)
        .execution_options(synchronize_session=False)
    )
    # The foreign keys cascade parts, tags, flows and notes.
    await db.execute(delete(Arrangement).where(Arrangement.id == arrangement_id))
    await db.commit()
    result.pieces += 1
    for key in keys:
        result.failed += not await _erase(storage, key)
    log.info("openclef.recovery.piece_purged", arrangement_id=str(arrangement_id), files=len(keys))


async def _purge_part(
    db: AsyncSession, storage: Storage, part_id: uuid.UUID, cutoff: datetime, result: PurgeResult
) -> None:
    row = (
        await db.execute(
            select(Part.storage_key, Part.id, Part.thumbnail_storage_key, Part.display_storage_key)
            .where(Part.id == part_id, Part.deleted_at.is_not(None), Part.deleted_at < cutoff)
            .with_for_update(skip_locked=True)
        )
    ).first()
    if row is None:  # restored meanwhile, or purged with its piece
        await db.rollback()
        return
    # Tracks pinned to it cascade with it; their files don't.
    pinned = (
        (await db.execute(select(Track.storage_key).where(Track.part_id == part_id)))
        .scalars()
        .all()
    )
    keys = list(dict.fromkeys([*_part_keys(*row), *pinned]))
    # Notes, the page flow and pinned tracks cascade; entries that chose
    # it lose the choice (SET NULL) and keep playing the first part.
    await db.execute(delete(Part).where(Part.id == part_id))
    await db.commit()
    result.parts += 1
    for key in keys:
        result.failed += not await _erase(storage, key)
    log.info("openclef.recovery.part_purged", part_id=str(part_id), files=len(keys))


async def _purge_track(
    db: AsyncSession, storage: Storage, track_id: uuid.UUID, cutoff: datetime, result: PurgeResult
) -> None:
    key = (
        await db.execute(
            select(Track.storage_key)
            .where(Track.id == track_id, Track.deleted_at.is_not(None), Track.deleted_at < cutoff)
            .with_for_update(skip_locked=True)
        )
    ).scalar_one_or_none()
    if key is None:  # restored meanwhile, or purged with its part or piece
        await db.rollback()
        return
    await db.execute(delete(Track).where(Track.id == track_id))
    await db.commit()
    result.tracks += 1
    result.failed += not await _erase(storage, key)
    log.info("openclef.recovery.track_purged", track_id=str(track_id))


async def _purge_setlist(
    db: AsyncSession, storage: Storage, setlist_id: uuid.UUID, cutoff: datetime, result: PurgeResult
) -> None:
    locked = (
        await db.execute(
            select(Setlist.id)
            .where(
                Setlist.id == setlist_id,
                Setlist.deleted_at.is_not(None),
                Setlist.deleted_at < cutoff,
            )
            .with_for_update(skip_locked=True)
        )
    ).first()
    if locked is None:
        await db.rollback()
        return
    # Entries and shares cascade.
    await db.execute(delete(Setlist).where(Setlist.id == setlist_id))
    await db.commit()
    result.setlists += 1
    log.info("openclef.recovery.setlist_purged", setlist_id=str(setlist_id))


async def _purge_file(
    db: AsyncSession, storage: Storage, key: str, cutoff: datetime, result: PurgeResult
) -> None:
    if not await _erase(storage, key):
        result.failed += 1  # kept, so the next run tries again
        return
    await db.execute(delete(StoragePurge).where(StoragePurge.key == key))
    await db.commit()
    result.files += 1


async def _erase(storage: Storage, key: str) -> bool:
    try:
        await storage.delete(key)
        return True
    except Exception as exc:
        log.warning("openclef.storage.delete_failed", key=key, error=str(exc))
        return False


class RestoreError(Exception):
    """`code` is the API's error detail."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def restore_piece(db: AsyncSession, arrangement_id: uuid.UUID) -> list[uuid.UUID]:
    """Undo a delete: the piece is visible again and its setlist entries
    point at it again, with the part they had if it still exists. Returns
    the setlist of each entry that came back (one per entry). Parts deleted
    on their own stay deleted. The caller commits.

    Locks the same way a delete does, setlists first (by id), then the
    piece, so it can't interleave with a save that would write an entry
    back as deleted."""
    holding = select(SetlistItem.setlist_id).where(
        SetlistItem.removed_arrangement_id == arrangement_id
    )
    setlists = (
        (
            await db.execute(
                select(Setlist.id)
                .where(Setlist.id.in_(holding))
                .order_by(Setlist.id)
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    piece = (
        await db.execute(
            select(Arrangement.id)
            .where(Arrangement.id == arrangement_id, Arrangement.deleted_at.is_not(None))
            .with_for_update()
        )
    ).first()
    if piece is None:
        raise RestoreError("deleted_piece_not_found")
    await db.execute(
        update(Arrangement)
        .where(Arrangement.id == arrangement_id)
        .values(deleted_at=None, deleted_by=None)
        .execution_options(synchronize_session=False)
    )
    restored = await db.execute(
        update(SetlistItem)
        .where(SetlistItem.removed_arrangement_id == arrangement_id)
        .values(
            arrangement_id=arrangement_id,
            # Null (the piece's first part) if that part was removed since.
            part_id=select(Part.id)
            .where(Part.id == SetlistItem.removed_part_id, Part.arrangement_id == arrangement_id)
            .scalar_subquery(),
            title_snapshot=None,
            deleted_by=None,
            deleted_at=None,
            piece_owner_id=None,
            removed_arrangement_id=None,
            removed_part_id=None,
        )
        .returning(SetlistItem.setlist_id)
        .execution_options(synchronize_session=False)
    )
    back = [setlist_id for (setlist_id,) in restored.all()]
    if setlists:
        # A tab holding an older copy of these setlists gets 409 on save.
        await db.execute(
            update(Setlist)
            .where(Setlist.id.in_(setlists))
            .values(updated_at=func.clock_timestamp())
            .execution_options(synchronize_session=False)
        )
    return back


async def restore_part(db: AsyncSession, part_id: uuid.UUID) -> uuid.UUID:
    """Undo a part delete, with its notes and flow; setlist entries that
    chose it play it again. Only while its piece is in the library: a part
    of a deleted piece comes back with the piece, if it wasn't deleted on
    its own. Returns the piece's id. The caller commits."""
    part = (
        await db.execute(
            select(Part).where(Part.id == part_id, Part.deleted_at.is_not(None)).with_for_update()
        )
    ).scalar_one_or_none()
    if part is None:
        raise RestoreError("deleted_part_not_found")
    piece_live = (
        await db.execute(
            select(Arrangement.id).where(
                Arrangement.id == part.arrangement_id, Arrangement.deleted_at.is_(None)
            )
        )
    ).first()
    if piece_live is None:
        raise RestoreError("piece_deleted")
    part.deleted_at = None
    part.deleted_by = None
    return part.arrangement_id


async def restore_track(db: AsyncSession, track_id: uuid.UUID) -> uuid.UUID:
    """Undo a track delete. Only while its piece, and its part if it's
    pinned to one, are in the library: otherwise it comes back with them.
    Returns the piece's id. The caller commits."""
    track = (
        await db.execute(
            select(Track)
            .where(Track.id == track_id, Track.deleted_at.is_not(None))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if track is None:
        raise RestoreError("deleted_track_not_found")
    piece_live = (
        await db.execute(
            select(Arrangement.id).where(
                Arrangement.id == track.arrangement_id, Arrangement.deleted_at.is_(None)
            )
        )
    ).first()
    if piece_live is None:
        raise RestoreError("piece_deleted")
    if track.part_id is not None:
        part_live = (
            await db.execute(
                select(Part.id).where(Part.id == track.part_id, Part.deleted_at.is_(None))
            )
        ).first()
        if part_live is None:
            raise RestoreError("part_deleted")
    track.deleted_at = None
    track.deleted_by = None
    return track.arrangement_id


async def restore_setlist(db: AsyncSession, setlist_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    """Undo a setlist delete, for its owner: entries, shares and all. Bumps
    updated_at so a tab holding the old copy reloads before saving. The
    caller commits."""
    setlist = (
        await db.execute(
            select(Setlist)
            .where(
                Setlist.id == setlist_id,
                Setlist.owner_id == owner_id,
                Setlist.deleted_at.is_not(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if setlist is None:
        raise RestoreError("deleted_setlist_not_found")
    setlist.deleted_at = None
    setlist.deleted_by = None
    setlist.updated_at = func.clock_timestamp()


__all__ = [
    "PurgeResult",
    "RestoreError",
    "purge_deleted",
    "restore_part",
    "restore_piece",
    "restore_setlist",
    "restore_track",
    "retention",
]
