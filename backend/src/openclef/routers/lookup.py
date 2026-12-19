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
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from openclef.auth.deps import get_current_user
from openclef.models.user import User
from openclef.routers._deps import Lookup, work_proposal
from openclef.schemas import CandidateList, CandidateRead, WorkProposal
from openclef.services.lookups import candidate_json
from openclef.services.musicbrainz import LookupUnavailable
from openclef.services.work_match import Wanted

router = APIRouter(prefix="/api/v1/lookup", tags=["lookup"])

CurrentUser = Annotated[User, Depends(get_current_user)]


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
        candidates=[CandidateRead(**candidate_json(c)) for c in ranked.candidates],
        best=ranked.best.id if ranked.best else None,
    )


@router.get("/works/{work_id}", response_model=WorkProposal)
async def get_work(work_id: uuid.UUID, _: CurrentUser, musicbrainz: Lookup) -> WorkProposal:
    return await work_proposal(musicbrainz, work_id)
