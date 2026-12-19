"""Page flows (openclef#86): your own play order for a part.

GET answers `segments: []` when you have none (pages play in order). PUT
replaces it, keeping whether it is on; DELETE (or PUT with no segments)
goes back to page order. PATCH switches a saved flow off (page order, the
flow kept) or on again (openclef#88).
Anyone who can open the part keeps their own flow on it.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.flow import PartFlow
from openclef.models.user import User
from openclef.routers._deps import load_part
from openclef.schemas import PartFlowRead, PartFlowSwitch, PartFlowWrite

router = APIRouter(prefix="/api/v1/parts", tags=["flows"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


@router.get("/{part_id}/flow", response_model=PartFlowRead)
async def get_flow(part_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PartFlowRead:
    await load_part(db, part_id, user)
    flow = await db.get(PartFlow, (user.id, part_id))
    if flow is None:
        return PartFlowRead(segments=[], updated_at=None)
    return PartFlowRead(segments=flow.segments, enabled=flow.enabled, updated_at=flow.updated_at)


@router.put("/{part_id}/flow", response_model=PartFlowRead)
async def put_flow(
    part_id: uuid.UUID, body: PartFlowWrite, user: CurrentUser, db: DbSession
) -> PartFlowRead:
    part = await load_part(db, part_id, user)
    segments = [[first, last] for first, last in body.segments]
    for first, last in segments:
        if not (1 <= first <= last <= part.page_count):
            raise HTTPException(status_code=422, detail="page_out_of_range")
    if not segments:
        await db.execute(
            delete(PartFlow).where(PartFlow.user_id == user.id, PartFlow.part_id == part_id)
        )
        await db.commit()
        return PartFlowRead(segments=[], updated_at=None)
    await db.execute(
        insert(PartFlow)
        .values(user_id=user.id, part_id=part_id, segments=segments)
        .on_conflict_do_update(
            index_elements=[PartFlow.user_id, PartFlow.part_id],
            set_={"segments": segments, "updated_at": func.now()},
        )
    )
    await db.commit()
    flow = (
        await db.execute(
            select(PartFlow).where(PartFlow.user_id == user.id, PartFlow.part_id == part_id)
        )
    ).scalar_one()
    await db.refresh(flow)
    return PartFlowRead(segments=flow.segments, enabled=flow.enabled, updated_at=flow.updated_at)


@router.patch("/{part_id}/flow", response_model=PartFlowRead)
async def switch_flow(
    part_id: uuid.UUID, body: PartFlowSwitch, user: CurrentUser, db: DbSession
) -> PartFlowRead:
    await load_part(db, part_id, user)
    flow = await db.get(PartFlow, (user.id, part_id))
    if flow is None:
        raise HTTPException(status_code=404, detail="flow_not_found")
    flow.enabled = body.enabled
    await db.commit()
    await db.refresh(flow)
    return PartFlowRead(segments=flow.segments, enabled=flow.enabled, updated_at=flow.updated_at)


@router.delete("/{part_id}/flow", status_code=204)
async def delete_flow(part_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    await load_part(db, part_id, user)
    await db.execute(
        delete(PartFlow).where(PartFlow.user_id == user.id, PartFlow.part_id == part_id)
    )
    await db.commit()
    return Response(status_code=204)
