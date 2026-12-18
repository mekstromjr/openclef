"""Practice tracks on pieces and parts (openclef#95).

Any member adds, renames, re-pins and removes tracks, as with parts: the
library is shared. A removed track waits in Recently deleted. Every read
goes through `access.visible_tracks`, so a track on a deleted part or
piece is a 404 until they're restored.

The upload lives under /api/v1/arrangements so the request size cap
(main.LIMITED_UPLOADS) covers it. The file is served with HTTP Range
answers: Safari won't seek in, and sometimes won't play, audio from a
server that can't send part of a file.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.config import get_settings
from openclef.db import get_session
from openclef.models.library import Arrangement, Part
from openclef.models.track import Track, TrackFormat
from openclef.models.user import User
from openclef.routers._deps import get_storage
from openclef.routers.parts import content_disposition
from openclef.schemas import TrackRead, TrackUpdate
from openclef.services.access import visible_arrangements, visible_tracks
from openclef.services.tracks import (
    EXTENSIONS,
    MEDIA_TYPES,
    NotATrackError,
    RangeNotSatisfiable,
    TrackTooLargeError,
    byte_range,
    check_track,
    track_key,
)
from openclef.services.uploads import store_upload
from openclef.storage import Storage
from openclef.storage._protocol import KeyNotFoundError

log = structlog.get_logger()
router = APIRouter(prefix="/api/v1", tags=["tracks"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]
StorageDep = Annotated[Storage, Depends(get_storage)]

LABEL_MAX = 200
# Twelve hours: longer than any piece, and it keeps a bad value out of the
# integer column.
DURATION_MAX_MS = 12 * 60 * 60 * 1000


def track_read(track: Track) -> TrackRead:
    return TrackRead(
        id=track.id,
        arrangement_id=track.arrangement_id,
        part_id=track.part_id,
        label=track.label,
        format=track.format,
        media_type=MEDIA_TYPES[TrackFormat(track.format)],
        file_size_bytes=track.file_size_bytes,
        duration_ms=track.duration_ms,
        uploaded_by=track.uploaded_by,
        created_at=track.created_at,
    )


def _label(label: str | None, filename: str | None) -> str:
    """The label given, else the file's name without its extension."""
    chosen = (label or "").strip() or Path(filename or "").stem.strip() or "Track"
    return chosen[:LABEL_MAX]


async def _live_part(db: AsyncSession, arrangement_id: uuid.UUID, part_id: uuid.UUID) -> None:
    """422 unless `part_id` is a part of this piece that isn't deleted."""
    found = (
        await db.execute(
            select(Part.id).where(
                Part.id == part_id, Part.arrangement_id == arrangement_id, Part.deleted_at.is_(None)
            )
        )
    ).first()
    if found is None:
        raise HTTPException(status_code=422, detail="part_not_found")


async def _load_track(db: AsyncSession, track_id: uuid.UUID, user: User, *, lock: bool = False) -> Track:
    query = select(Track).where(Track.id == track_id, visible_tracks(user))
    if lock:
        query = query.with_for_update(of=Track)
    track = (await db.execute(query)).scalar_one_or_none()
    if track is None:
        raise HTTPException(status_code=404, detail="track_not_found")
    return track


@router.post("/arrangements/{arrangement_id}/tracks", response_model=TrackRead, status_code=201)
async def add_track(
    arrangement_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    label: Annotated[str | None, Form()] = None,
    part_id: Annotated[uuid.UUID | None, Form()] = None,
    duration_ms: Annotated[int | None, Form(ge=0, le=DURATION_MAX_MS)] = None,
) -> TrackRead:
    """Add an audio or MIDI track to a piece, optionally pinned to one of
    its parts. `duration_ms` is what the browser measured, for lists."""
    piece = (
        await db.execute(
            select(Arrangement.id).where(Arrangement.id == arrangement_id, visible_arrangements(user))
        )
    ).first()
    if piece is None:
        raise HTTPException(status_code=404, detail="arrangement_not_found")
    if part_id is not None:
        await _live_part(db, arrangement_id, part_id)
    settings = get_settings()
    try:
        checked = await check_track(
            file, max_bytes=settings.max_upload_mb * 1024 * 1024, chunk_bytes=settings.upload_chunk_bytes
        )
    except TrackTooLargeError:
        raise HTTPException(status_code=413, detail="upload_too_large") from None
    except NotATrackError:
        raise HTTPException(status_code=415, detail="not_a_track") from None

    track_id = uuid.uuid4()
    key = track_key(arrangement_id, track_id, checked.format)
    await store_upload(file, storage, key, chunk_bytes=settings.upload_chunk_bytes)
    track = Track(
        id=track_id,
        arrangement_id=arrangement_id,
        part_id=part_id,
        label=_label(label, file.filename),
        format=checked.format.value,
        file_size_bytes=checked.size_bytes,
        file_hash_sha256=checked.sha256,
        storage_key=key,
        duration_ms=duration_ms,
        uploaded_by=user.id,
    )
    db.add(track)
    try:
        await db.commit()
    except Exception:
        try:
            await storage.delete(key)
        except Exception as exc:  # an orphaned file is harmless
            log.warning("openclef.storage.delete_failed", key=key, error=str(exc))
        raise
    await db.refresh(track)
    return track_read(track)


async def _primed(body: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Read the first chunk now, so a missing file is a 404 rather than a
    response cut off after its headers (S3 only fails once read)."""
    try:
        first = await anext(body)
    except StopAsyncIteration:
        first = b""

    async def rest() -> AsyncIterator[bytes]:
        if first:
            yield first
        async for chunk in body:
            yield chunk

    return rest()


@router.get("/tracks/{track_id}/file")
async def get_track_file(
    track_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
    download: bool = False,
) -> Response:
    """The track's file, whole or the one byte range asked for."""
    track = await _load_track(db, track_id, user)
    size = track.file_size_bytes
    fmt = TrackFormat(track.format)
    headers = {
        "Accept-Ranges": "bytes",
        # A track's file never changes: a new upload is a new track.
        "Cache-Control": "private, max-age=86400",
        "Content-Disposition": content_disposition(
            "attachment" if download else "inline", f"{track.label}.{EXTENSIONS[fmt]}"
        ),
    }
    try:
        wanted = byte_range(range_header, size)
    except RangeNotSatisfiable:
        return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
    try:
        if wanted is None:
            body = await _primed(await storage.get(track.storage_key))
        else:
            body = await _primed(await storage.get_range(track.storage_key, *wanted))
    except KeyNotFoundError:
        raise HTTPException(status_code=404, detail="file_missing") from None
    if wanted is None:
        return StreamingResponse(
            body, media_type=MEDIA_TYPES[fmt], headers={**headers, "Content-Length": str(size)}
        )
    start, end = wanted
    return StreamingResponse(
        body,
        status_code=206,
        media_type=MEDIA_TYPES[fmt],
        headers={
            **headers,
            "Content-Length": str(end - start + 1),
            "Content-Range": f"bytes {start}-{end}/{size}",
        },
    )


@router.patch("/tracks/{track_id}", response_model=TrackRead)
async def update_track(track_id: uuid.UUID, payload: TrackUpdate, user: CurrentUser, db: DbSession) -> TrackRead:
    """Rename a track or pin it to another part of its piece (part_id null
    = the whole piece)."""
    track = await _load_track(db, track_id, user, lock=True)
    if "label" in payload.model_fields_set:
        label = (payload.label or "").strip()
        if not label:
            raise HTTPException(status_code=422, detail="label_required")
        track.label = label[:LABEL_MAX]
    if "part_id" in payload.model_fields_set:
        if payload.part_id is not None:
            await _live_part(db, track.arrangement_id, payload.part_id)
        track.part_id = payload.part_id
    await db.commit()
    await db.refresh(track)
    return track_read(track)


@router.delete("/tracks/{track_id}", status_code=204)
async def delete_track(track_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """Remove a track. It waits in Recently deleted, where anyone may
    restore it, until the worker erases it (services.recovery)."""
    track = await _load_track(db, track_id, user, lock=True)
    track.deleted_at = func.now()
    track.deleted_by = user.id
    await db.commit()
    return Response(status_code=204)
