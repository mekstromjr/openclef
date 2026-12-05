"""Asking an owner to share something (openclef#84).

Anyone who can see a piece or setlist may ask its owner to share it with
one other person. The owner sees pending requests in the Share dialog and
approves (through the same path as sharing it themselves) or declines;
the asker hears back. The asker never learns whether that person already
had access: the request is accepted either way.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.library import Arrangement
from openclef.models.setlist import Setlist
from openclef.models.sharing import ShareRequest
from openclef.models.user import User
from openclef.schemas import Person, ShareRequestApprove, ShareRequestCreate, ShareRequestRead
from openclef.services.access import visible_arrangements, visible_setlists
from openclef.services.notifications import NotificationKind, notify
from openclef.services.share_ops import TOMBSTONE_USERNAME, share_piece_with, share_setlist_with

router = APIRouter(prefix="/api/v1/share-requests", tags=["sharing"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


async def _item(db: AsyncSession, user: User, arrangement_id, setlist_id, *, lock: bool = False):
    """The piece or setlist, if `user` can see it (404 otherwise)."""
    if arrangement_id is not None:
        query = select(Arrangement).where(Arrangement.id == arrangement_id, visible_arrangements(user))
        missing = "arrangement_not_found"
    else:
        query = select(Setlist).where(Setlist.id == setlist_id, visible_setlists(user))
        missing = "setlist_not_found"
    item = (await db.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail=missing)
    return item


def _named(item) -> dict:
    if isinstance(item, Arrangement):
        return {"arrangement": (item.id, item.title)}
    return {"setlist": (item.id, item.name)}


@router.post("", status_code=202)
async def ask(body: ShareRequestCreate, user: CurrentUser, db: DbSession) -> Response:
    """Ask the owner to share with `user_id`. Accepted (202) whether or not
    that person already has access, so it tells the asker nothing."""
    item = await _item(db, user, body.arrangement_id, body.setlist_id)
    if item.owner_id == user.id:
        raise HTTPException(status_code=422, detail="you_are_the_owner")
    target = await db.get(User, body.user_id)
    if target is None or target.username == TOMBSTONE_USERNAME:
        raise HTTPException(status_code=422, detail="user_not_found")
    if target.id in (user.id, item.owner_id):
        raise HTTPException(status_code=422, detail="cannot_ask_for_this_person")
    added = await db.execute(
        insert(ShareRequest)
        .values(
            id=uuid.uuid4(), arrangement_id=body.arrangement_id, setlist_id=body.setlist_id,
            requester_id=user.id, target_id=target.id,
        )
        # Someone already asked for this person: one request is enough.
        .on_conflict_do_nothing()
        .returning(ShareRequest.id)
    )
    if added.first() is not None:
        notify(
            db, [item.owner_id], NotificationKind.SHARE_REQUESTED, actor=user,
            data={"target_id": str(target.id), "target_name": target.username}, **_named(item),
        )
    await db.commit()
    return Response(status_code=202)


@router.get("", response_model=list[ShareRequestRead])
async def pending(
    user: CurrentUser,
    db: DbSession,
    arrangement_id: Annotated[uuid.UUID | None, Query()] = None,
    setlist_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[ShareRequestRead]:
    """Pending requests for one item, for its owner (others get 403)."""
    if (arrangement_id is None) == (setlist_id is None):
        raise HTTPException(status_code=422, detail="give_arrangement_id_or_setlist_id")
    item = await _item(db, user, arrangement_id, setlist_id)
    if item.owner_id != user.id:
        raise HTTPException(status_code=403, detail="not_owner")
    requester, target = aliased(User), aliased(User)
    column = ShareRequest.arrangement_id if arrangement_id else ShareRequest.setlist_id
    rows = await db.execute(
        select(ShareRequest, requester, target)
        .join(requester, requester.id == ShareRequest.requester_id)
        .join(target, target.id == ShareRequest.target_id)
        .where(column == item.id)
        .order_by(ShareRequest.created_at, ShareRequest.id)
    )
    return [
        ShareRequestRead(
            id=request.id,
            requester=Person(id=asker.id, username=asker.username),
            target=Person(id=person.id, username=person.username),
            created_at=request.created_at,
        )
        for request, asker, person in rows.all()
    ]


async def _owned_request(db: AsyncSession, request_id: uuid.UUID, user: User):
    """The request and its item, locked, if `user` owns the item now."""
    request = (
        await db.execute(select(ShareRequest).where(ShareRequest.id == request_id).with_for_update())
    ).scalar_one_or_none()
    if request is None:
        raise HTTPException(status_code=404, detail="request_not_found")
    item = await _item(db, user, request.arrangement_id, request.setlist_id, lock=True)
    # Checked now, not when asked: an account deletion may have moved it.
    if item.owner_id != user.id:
        raise HTTPException(status_code=403, detail="not_owner")
    return request, item


@router.post("/{request_id}/approve", status_code=204)
async def approve(request_id: uuid.UUID, body: ShareRequestApprove, user: CurrentUser, db: DbSession) -> Response:
    request, item = await _owned_request(db, request_id, user)
    if isinstance(item, Arrangement):
        await share_piece_with(db, item, request.target_id, user)
    else:
        await share_setlist_with(db, item, request.target_id, body.permission, user)
    target = await db.get(User, request.target_id)
    # Someone who asked for access for themselves hears it from the share's
    # own notification; one is enough.
    if request.requester_id != request.target_id:
        notify(
            db, [request.requester_id], NotificationKind.SHARE_REQUEST_APPROVED, actor=user,
            data={"target_name": target.username if target else None}, **_named(item),
        )
    await db.delete(request)
    await db.commit()
    return Response(status_code=204)


@router.post("/{request_id}/decline", status_code=204)
async def decline(request_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    request, item = await _owned_request(db, request_id, user)
    target = await db.get(User, request.target_id)
    notify(
        db, [request.requester_id], NotificationKind.SHARE_REQUEST_DECLINED, actor=user,
        data={"target_name": target.username if target else None}, **_named(item),
    )
    await db.delete(request)
    await db.commit()
    return Response(status_code=204)
