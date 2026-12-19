"""Dependencies and helpers shared by more than one router, so routers
never import from each other."""
from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.sessions import SESSION_COOKIE_NAME
from openclef.config import get_settings
from openclef.models.library import Part
from openclef.models.track import Track, TrackFormat
from openclef.models.user import User
from openclef.schemas import TrackRead, WorkProposal
from openclef.services.access import visible_parts
from openclef.services.musicbrainz import LookupUnavailable, MusicBrainz, WorkNotFound
from openclef.services.tracks import MEDIA_TYPES
from openclef.storage import Storage


def get_storage(request: Request) -> Storage:
    storage: Storage | None = getattr(request.app.state, "storage", None)
    if storage is None:
        raise HTTPException(status_code=503, detail="storage_unavailable")
    return storage


# --- Sign-in -----------------------------------------------------------


def set_session_cookie(response: Response, cookie_value: str) -> None:
    s = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=cookie_value,
        max_age=s.session_max_age_days * 24 * 60 * 60,
        httponly=True,
        secure=(s.env != "dev"),
        samesite="lax",
        path="/",
    )


# --- Parts and tracks ---------------------------------------------------


async def load_part(db: AsyncSession, part_id: uuid.UUID, user: User) -> Part:
    """The part, if `user` can see its piece. Hidden parts 404 like missing ones."""
    part = (
        await db.execute(
            select(Part).where(Part.id == part_id, visible_parts(user))
        )
    ).scalar_one_or_none()
    if part is None:
        raise HTTPException(status_code=404, detail="part_not_found")
    return part


def content_disposition(kind: str, filename: str) -> str:
    """RFC 6266 header with an ASCII fallback plus the RFC 5987 UTF-8 name,
    so labels like "Für Elise" or ones containing quotes survive."""
    fallback = "".join(
        ch for ch in filename.encode("ascii", "ignore").decode() if ch not in '"\\'
    ).strip() or "score.pdf"
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"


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


# --- MusicBrainz ---------------------------------------------------------


def get_musicbrainz(request: Request) -> MusicBrainz:
    """Tests swap this for one with a canned transport."""
    return MusicBrainz(request.app.state.redis, get_settings())


Lookup = Annotated[MusicBrainz, Depends(get_musicbrainz)]


async def work_proposal(musicbrainz: MusicBrainz, work_id: uuid.UUID) -> WorkProposal:
    try:
        found = await musicbrainz.work(str(work_id))
    except WorkNotFound:
        raise HTTPException(status_code=404, detail="work_not_found") from None
    except LookupUnavailable:
        raise HTTPException(status_code=503, detail="lookup_unavailable") from None
    return WorkProposal(
        work_id=found["work_id"],
        url=f"https://musicbrainz.org/work/{found['work_id']}",
        fields=found["fields"],
        links=found["links"],
    )
