"""Looking a piece up on MusicBrainz (openclef#42).

`GET /api/v1/lookup/works` lists candidate works for a title and
composer; `GET /api/v1/lookup/works/{id}` gives the fields a chosen work
can fill. Nothing is saved here: the upload dialog fills its form, and
`POST /api/v1/arrangements/{id}/musicbrainz` fills a piece.

An unreachable or busy MusicBrainz is a 503 `lookup_unavailable`, never
a failed upload: the person types the details in themselves.
"""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from openclef.auth.deps import get_current_user
from openclef.config import get_settings
from openclef.models.user import User
from openclef.services.musicbrainz import LookupUnavailable, MusicBrainz, WorkNotFound
from openclef.services.work_match import Candidate, Wanted

router = APIRouter(prefix="/api/v1/lookup", tags=["lookup"])

CurrentUser = Annotated[User, Depends(get_current_user)]


def get_musicbrainz(request: Request) -> MusicBrainz:
    """Tests swap this for one with a canned transport."""
    return MusicBrainz(request.app.state.redis, get_settings())


Lookup = Annotated[MusicBrainz, Depends(get_musicbrainz)]


class CandidateRead(BaseModel):
    id: str
    title: str
    disambiguation: str
    type: str | None
    composer: list[str]
    arranger: list[str]
    lyricist: list[str]
    catalogue: list[str]
    passes: bool


class CandidateList(BaseModel):
    candidates: list[CandidateRead]
    best: str | None


class WorkProposal(BaseModel):
    work_id: str
    url: str
    fields: dict[str, Any]
    links: list[dict[str, Any]]


def _read(candidate: Candidate) -> CandidateRead:
    names = lambda credits: [c.sort_name if c.sort_name else c.name for c in credits]  # noqa: E731
    return CandidateRead(
        id=candidate.id,
        title=candidate.title,
        disambiguation=candidate.disambiguation,
        type=candidate.type,
        composer=names(candidate.composers),
        arranger=names(candidate.arrangers),
        lyricist=names(candidate.lyricists),
        catalogue=[r.text for r in candidate.catalogue],
        passes=candidate.passes,
    )


@router.get("/works", response_model=CandidateList)
async def find_works(
    _: CurrentUser,
    musicbrainz: Lookup,
    title: Annotated[str, Query(min_length=1, max_length=300)],
    composer: Annotated[list[str], Query(max_length=5)] = [],  # noqa: B006
    arranger: Annotated[list[str], Query(max_length=5)] = [],  # noqa: B006
    catalogue: Annotated[str | None, Query(max_length=100)] = None,
) -> CandidateList:
    wanted = Wanted(
        title=title,
        composers=[c for c in composer if c.strip()],
        catalogue=catalogue or None,
        arrangers=[a for a in arranger if a.strip()],
    )
    try:
        ranked = await musicbrainz.search(wanted)
    except LookupUnavailable:
        raise HTTPException(status_code=503, detail="lookup_unavailable") from None
    return CandidateList(
        candidates=[_read(c) for c in ranked.candidates],
        best=ranked.best.id if ranked.best else None,
    )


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


@router.get("/works/{work_id}", response_model=WorkProposal)
async def get_work(work_id: uuid.UUID, _: CurrentUser, musicbrainz: Lookup) -> WorkProposal:
    return await work_proposal(musicbrainz, work_id)
