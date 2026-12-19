"""People and groups (openclef#60, #63, revised by #85).

The library is shared, so there is nothing to share pieces with. What
remains is the directory of people on the server, and groups: sets of
members a setlist can be shared with in one step.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.setlist import Setlist
from openclef.models.sharing import Group, GroupMember, SetlistShare
from openclef.models.user import TOMBSTONE_USERNAME, User
from openclef.schemas import (
    GroupCreate,
    GroupMemberCreate,
    GroupRead,
    GroupUpdate,
    Person,
)
from openclef.services.notifications import NotificationKind, group_members, notify

router = APIRouter(prefix="/api/v1", tags=["sharing"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


@router.get("/people", response_model=list[Person])
async def list_people(user: CurrentUser, db: DbSession) -> list[Person]:
    """Everyone else on this server, by username, to share a setlist with or
    add to a group. A family server, so the directory is open to everyone."""
    rows = (
        await db.execute(
            select(User.id, User.username)
            .where(User.id != user.id, User.username != TOMBSTONE_USERNAME)
            .order_by(User.username)
        )
    ).all()
    return [Person(id=user_id, username=username) for user_id, username in rows]


# --- Groups (openclef#63) ----------------------------------------------
#
# Anyone can create a group and so owns it; the creator is also its first
# member (the access rule reads membership only). The owner renames,
# deletes, and adds or removes members; any other member may leave. Members
# see the group, its owner and its members; to anyone else it doesn't
# exist, so every lookup is a 404 for non-members. Groups exist to share
# setlists with (the library is shared already, openclef#85).


async def _member_group(db: AsyncSession, group_id: uuid.UUID, user: User) -> Group:
    """The group, if `user` is in it."""
    group = (
        await db.execute(
            select(Group)
            .join(GroupMember, GroupMember.group_id == Group.id)
            .where(Group.id == group_id, GroupMember.user_id == user.id)
        )
    ).scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=404, detail="group_not_found")
    return group


async def _owned_group(db: AsyncSession, group_id: uuid.UUID, user: User) -> Group:
    group = await _member_group(db, group_id, user)
    if group.owner_id != user.id:
        raise HTTPException(status_code=403, detail="not_group_owner")
    return group


async def _read_groups(db: AsyncSession, groups: list[Group]) -> list[GroupRead]:
    if not groups:
        return []
    group_ids = [group.id for group in groups]
    members: dict[uuid.UUID, list[Person]] = {group_id: [] for group_id in group_ids}
    names: dict[uuid.UUID, str] = {}
    for group_id, member_id, username in (
        await db.execute(
            select(GroupMember.group_id, User.id, User.username)
            .join(User, User.id == GroupMember.user_id)
            .where(GroupMember.group_id.in_(group_ids))
            .order_by(User.username)
        )
    ).all():
        members[group_id].append(Person(id=member_id, username=username))
        names[member_id] = username
    owner_ids = {group.owner_id for group in groups} - names.keys()
    if owner_ids:
        names.update(
            (await db.execute(select(User.id, User.username).where(User.id.in_(owner_ids)))).all()
        )
    return [
        GroupRead(
            id=group.id,
            name=group.name,
            owner=Person(id=group.owner_id, username=names[group.owner_id]),
            members=members[group.id],
        )
        for group in groups
    ]


@router.get("/groups", response_model=list[GroupRead])
async def list_groups(user: CurrentUser, db: DbSession) -> list[GroupRead]:
    """The groups I'm in (owning one makes me a member)."""
    groups = (
        (
            await db.execute(
                select(Group)
                .join(GroupMember, GroupMember.group_id == Group.id)
                .where(GroupMember.user_id == user.id)
                .order_by(Group.name, Group.id)
            )
        )
        .scalars()
        .all()
    )
    return await _read_groups(db, list(groups))


@router.post("/groups", response_model=GroupRead, status_code=201)
async def create_group(body: GroupCreate, user: CurrentUser, db: DbSession) -> GroupRead:
    group = Group(name=body.name, owner_id=user.id)
    db.add(group)
    await db.flush()
    db.add(GroupMember(group_id=group.id, user_id=user.id))
    await db.commit()
    return (await _read_groups(db, [group]))[0]


@router.patch("/groups/{group_id}", response_model=GroupRead)
async def rename_group(
    group_id: uuid.UUID, body: GroupUpdate, user: CurrentUser, db: DbSession
) -> GroupRead:
    group = await _owned_group(db, group_id, user)
    group.name = body.name
    await db.commit()
    return (await _read_groups(db, [group]))[0]


@router.delete("/groups/{group_id}", status_code=204)
async def delete_group(group_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """Delete the group. Its members and shares go with it (foreign-key
    cascades); setlists shared with it stay with their owners."""
    group = await _owned_group(db, group_id, user)
    notify(
        db,
        await group_members(db, group.id),
        NotificationKind.GROUP_DELETED,
        actor=user,
        group=(group.id, group.name),
    )
    await db.execute(delete(Group).where(Group.id == group.id))
    await db.commit()
    return Response(status_code=204)


@router.post("/groups/{group_id}/members", response_model=GroupRead, status_code=201)
async def add_member(
    group_id: uuid.UUID, body: GroupMemberCreate, user: CurrentUser, db: DbSession
) -> GroupRead:
    group = await _owned_group(db, group_id, user)
    member = await db.get(User, body.user_id)
    if member is None or member.username == TOMBSTONE_USERNAME:
        raise HTTPException(status_code=422, detail="user_not_found")
    db.add(GroupMember(group_id=group.id, user_id=member.id))
    notify(db, [member.id], NotificationKind.GROUP_ADDED, actor=user, group=(group.id, group.name))
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(status_code=409, detail="already_member") from None
    return (await _read_groups(db, [group]))[0]


@router.delete("/groups/{group_id}/members/{user_id}", status_code=204)
async def remove_member(
    group_id: uuid.UUID, user_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> Response:
    """The owner removes a member, or a member leaves (their own id).

    The departing member's setlists stop being shared with the group: a
    share is a member handing their setlist to the others, so it ends when
    they go.
    The owner can't leave; they delete the group instead."""
    group = await _member_group(db, group_id, user)
    if user_id == user.id:
        if group.owner_id == user.id:
            raise HTTPException(status_code=422, detail="owner_cannot_leave")
    elif group.owner_id != user.id:
        raise HTTPException(status_code=403, detail="not_group_owner")
    result = await db.execute(
        delete(GroupMember).where(GroupMember.group_id == group.id, GroupMember.user_id == user_id)
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="member_not_found")
    if user_id == user.id:
        notify(
            db,
            [group.owner_id],
            NotificationKind.GROUP_LEFT,
            actor=user,
            group=(group.id, group.name),
        )
    else:
        notify(
            db, [user_id], NotificationKind.GROUP_REMOVED, actor=user, group=(group.id, group.name)
        )
    # Their setlists stop being shared with the group (openclef#64).
    await db.execute(
        delete(SetlistShare).where(
            SetlistShare.group_id == group.id,
            SetlistShare.setlist_id.in_(select(Setlist.id).where(Setlist.owner_id == user_id)),
        )
    )
    await db.commit()
    return Response(status_code=204)
