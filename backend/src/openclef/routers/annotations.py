"""Pencil markings over a part (openclef#59, TRD section 8.3c).

A layer is one user's strokes on one page, private or general:

- **Private** layers are seen only by their author. Admins included: the
  admin override in the access rule opens pieces, never someone's notes.
- **General** layers are seen by everyone who can open the part, for as
  long as their author can open it too. An author who loses the piece
  (unshared, or off the setlist that gave it to them) stops passing their
  notes on, like contributors to a shared setlist (openclef#64). Deleting
  an account deletes its layers (FK cascade).

Every save is a new revision; the layer points at the latest. A save
names the revision it was based on, so a second device editing the same
layer gets 409 instead of overwriting.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.annotation import Annotation, AnnotationRevision
from openclef.models.enums import AnnotationVisibility
from openclef.models.library import Arrangement, Part
from openclef.models.user import User
from openclef.routers.parts import _load_part
from openclef.schemas import (
    ANNOTATION_REVISIONS_KEPT,
    AnnotationLayerRead,
    AnnotationLayerWrite,
)
from openclef.services.access import visible_arrangements

router = APIRouter(prefix="/api/v1/parts", tags=["annotations"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


def _read(layer: Annotation, author: User, strokes: list, user: User) -> AnnotationLayerRead:
    return AnnotationLayerRead(
        id=layer.id,
        page_number=layer.page_number,
        visibility=layer.visibility,
        author_id=author.id,
        author_username=author.username,
        mine=author.id == user.id,
        revision_id=layer.current_revision_id,
        strokes=strokes,
        updated_at=layer.updated_at,
    )


async def _can_open(db: AsyncSession, part_id: uuid.UUID, user: User) -> bool:
    return bool(
        await db.scalar(
            select(
                exists()
                .where(Part.id == part_id, Part.arrangement_id == Arrangement.id)
                .where(visible_arrangements(user))
            )
        )
    )


@router.get("/{part_id}/annotations", response_model=list[AnnotationLayerRead])
async def list_annotations(part_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[AnnotationLayerRead]:
    """The current user's layers on this part, and everyone else's general
    ones whose author can still open it."""
    await _load_part(db, part_id, user)
    rows = (
        await db.execute(
            select(Annotation, User, AnnotationRevision.payload_jsonb)
            .join(User, User.id == Annotation.user_id)
            .outerjoin(AnnotationRevision, AnnotationRevision.id == Annotation.current_revision_id)
            .where(
                Annotation.part_id == part_id,
                or_(
                    Annotation.user_id == user.id,
                    Annotation.visibility == AnnotationVisibility.GENERAL,
                ),
            )
            .order_by(Annotation.page_number, Annotation.created_at)
        )
    ).all()
    # Whether each other author can still open the part. Few authors write
    # on one part, so one check each is cheap.
    allowed: dict[uuid.UUID, bool] = {user.id: True}
    layers = []
    for layer, author, payload in rows:
        if author.id not in allowed:
            allowed[author.id] = await _can_open(db, part_id, author)
        if allowed[author.id]:
            layers.append(_read(layer, author, (payload or {}).get("strokes", []), user))
    return layers


@router.put(
    "/{part_id}/annotations/{page_number}/{visibility}",
    response_model=AnnotationLayerRead,
)
async def save_annotations(
    part_id: uuid.UUID,
    page_number: int,
    visibility: AnnotationVisibility,
    payload: AnnotationLayerWrite,
    user: CurrentUser,
    db: DbSession,
) -> AnnotationLayerRead:
    """Replace the current user's strokes on one page layer."""
    part = await _load_part(db, part_id, user)
    if not 1 <= page_number <= part.page_count:
        raise HTTPException(status_code=422, detail="page_out_of_range")
    layer = (
        await db.execute(
            select(Annotation)
            .where(
                Annotation.user_id == user.id,
                Annotation.part_id == part_id,
                Annotation.page_number == page_number,
                Annotation.visibility == visibility,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    head = layer.current_revision_id if layer else None
    if payload.parent_revision_id != head:
        raise HTTPException(status_code=409, detail="annotation_changed")
    try:
        if layer is None:
            layer = Annotation(user_id=user.id, part_id=part_id, page_number=page_number, visibility=visibility)
            db.add(layer)
            await db.flush()
        strokes = [stroke.model_dump() for stroke in payload.strokes]
        revision = AnnotationRevision(annotation_id=layer.id, parent_revision_id=head, payload_jsonb={"strokes": strokes})
        db.add(revision)
        await db.flush()
        layer.current_revision_id = revision.id
        await db.flush()
    except IntegrityError:
        # Two first saves of the same layer at once: the other one won.
        await db.rollback()
        raise HTTPException(status_code=409, detail="annotation_changed") from None
    kept = (
        select(AnnotationRevision.id)
        .where(AnnotationRevision.annotation_id == layer.id)
        .order_by(AnnotationRevision.created_at.desc(), AnnotationRevision.id.desc())
        .limit(ANNOTATION_REVISIONS_KEPT)
    )
    await db.execute(
        delete(AnnotationRevision).where(
            AnnotationRevision.annotation_id == layer.id,
            AnnotationRevision.id.not_in(kept.scalar_subquery()),
            AnnotationRevision.id != revision.id,
        )
    )
    await db.commit()
    await db.refresh(layer)
    return _read(layer, user, strokes, user)


__all__ = ["router"]
