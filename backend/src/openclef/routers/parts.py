"""Serve a Part's PDF and thumbnail to anyone who can see its piece.

The PDF for viewing is the smaller copy of an oversized scan when there
is one (openclef#87); `?download=1` is always the original."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.user import User
from openclef.routers._deps import content_disposition, get_storage, load_part
from openclef.storage import KeyNotFoundError, Storage

router = APIRouter(prefix="/api/v1/parts", tags=["parts"])


@router.get("/{part_id}/file")
async def get_part_file(
    part_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[Storage, Depends(get_storage)],
    download: bool = False,
) -> StreamingResponse:
    part = await load_part(db, part_id, user)
    # Viewing gets the smaller copy of an oversized scan (openclef#87);
    # a download is always the original.
    key, size = (part.storage_key, part.file_size_bytes) if download else part.viewing
    try:
        body = await storage.get(key)
    except KeyNotFoundError:
        raise HTTPException(status_code=404, detail="file_missing") from None
    filename = f"{part.label}.pdf"
    return StreamingResponse(
        body,
        media_type="application/pdf",
        headers={
            "Content-Length": str(size),
            "Content-Disposition": content_disposition(
                "attachment" if download else "inline", filename
            ),
        },
    )


@router.get("/{part_id}/thumbnail")
async def get_part_thumbnail(
    part_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[Storage, Depends(get_storage)],
) -> StreamingResponse:
    part = await load_part(db, part_id, user)
    if not part.thumbnail_storage_key:
        raise HTTPException(status_code=404, detail="thumbnail_pending")
    try:
        body = await storage.get(part.thumbnail_storage_key)
    except KeyNotFoundError:
        raise HTTPException(status_code=404, detail="thumbnail_missing") from None
    # A part's thumbnail never changes (new upload = new part id).
    return StreamingResponse(
        body, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"}
    )
