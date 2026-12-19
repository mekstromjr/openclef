"""Setlists: an ordered running order of pieces for a rehearsal or service.

Who sees a setlist, and which of its pieces, is decided in
openclef.services.access. Rights (openclef#64):

- manage (rename, delete, share): the owner alone. Admins get no override:
  admin is for managing accounts;
- contribute (add, reorder, remove what you added): the owner, or anyone
  with a contribute ("Can edit") share, directly or through a group.

The library is shared (openclef#85), so any piece can go on any setlist
and every entry opens for everyone who sees the setlist. The one exception
is a piece that was deleted: its entry stays, `available: false`, with the
title it had and who deleted it.

Every change takes a row lock on the setlist (SELECT ... FOR UPDATE), so
concurrent saves and appends are serialized. Clients may send the
`updated_at` they loaded as `expected_updated_at`; a stale value gets 409
instead of silently overwriting an edit made in another tab or device.

Items are keyed by (setlist_id, position) and carry a stable `id`. Saving a
new order sends existing entries back by id, so entries the editor can't
see survive it unchanged, and replaces the rows in one transaction rather
than renumbering them in place, which would collide on the primary key.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.auth.deps import get_current_user
from openclef.db import get_session
from openclef.models.enums import SharePermission
from openclef.models.library import Arrangement, Part
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.sharing import Group, GroupMember, SetlistShare
from openclef.models.user import TOMBSTONE_USERNAME, User
from openclef.schemas import (
    AccessInfo,
    GroupRef,
    Person,
    SetlistCreate,
    SetlistDetail,
    SetlistEntry,
    SetlistItemsReplace,
    SetlistItemWrite,
    SetlistShareCheck,
    SetlistShareCreate,
    SetlistShareRead,
    SetlistShareUpdate,
    SetlistSummary,
    SetlistUpdate,
)
from openclef.services.access import (
    contributable_setlists,
    visible_arrangements,
    visible_parts,
    visible_setlists,
)
from openclef.services.access_reasons import setlist_access
from openclef.services.notifications import NotificationKind, group_members, notify
from openclef.services.setlists import (
    append_entry,
    can_contribute,
    can_manage,
    commit_entries,
    is_shared,
    load_for_change,
    load_setlist,
    save_order,
    touch,
)

router = APIRouter(prefix="/api/v1/setlists", tags=["setlists"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


async def _owner_names(db: AsyncSession, owner_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not owner_ids:
        return {}
    rows = await db.execute(select(User.id, User.username).where(User.id.in_(owner_ids)))
    return dict(rows.all())


async def _detail(db: AsyncSession, setlist: Setlist, user: User) -> SetlistDetail:
    items = (
        (
            await db.execute(
                select(SetlistItem)
                .where(SetlistItem.setlist_id == setlist.id)
                .order_by(SetlistItem.position)
            )
        )
        .scalars()
        .all()
    )
    arrangement_ids = {item.arrangement_id for item in items if item.arrangement_id is not None}

    arrangements: dict[uuid.UUID, Arrangement] = {}
    parts_by_arrangement: dict[uuid.UUID, list[Part]] = {}
    if arrangement_ids:
        for arrangement in (
            await db.execute(
                select(Arrangement).where(
                    Arrangement.id.in_(arrangement_ids), visible_arrangements(user)
                )
            )
        ).scalars():
            arrangements[arrangement.id] = arrangement
        for part in (
            await db.execute(
                select(Part)
                .where(Part.arrangement_id.in_(arrangements.keys()), visible_parts(user))
                .order_by(Part.created_at, Part.id)
            )
        ).scalars():
            parts_by_arrangement.setdefault(part.arrangement_id, []).append(part)

    names = await _owner_names(
        db, {setlist.owner_id} | {item.deleted_by for item in items if item.deleted_by is not None}
    )

    entries = []
    for item in items:
        arrangement = arrangements.get(item.arrangement_id) if item.arrangement_id else None
        if arrangement is None:
            entry = SetlistEntry(
                id=item.id, position=item.position, yours=item.added_by == user.id, available=False
            )
            if item.deleted_at is not None:
                entry.removed = "deleted"
                entry.title = item.title_snapshot
                entry.removed_by = names.get(item.deleted_by) if item.deleted_by else None
            entries.append(entry)
            continue
        parts = parts_by_arrangement.get(arrangement.id, [])
        chosen = next((part for part in parts if part.id == item.part_id), None)
        # A chosen part that was deleted waits hidden (so `chosen` is None
        # and the entry plays the first part); restoring it brings the
        # choice back. Once purged, the FK sets part_id null.
        effective = chosen or (parts[0] if parts else None)
        entries.append(
            SetlistEntry(
                id=item.id,
                position=item.position,
                yours=item.added_by == user.id,
                arrangement_id=arrangement.id,
                title=arrangement.title,
                subtitle=arrangement.subtitle,
                composer=arrangement.composer,
                part_id=item.part_id,
                effective_part_id=effective.id if effective else None,
                part_label=effective.label if effective else None,
                page_count=effective.page_count if effective else None,
                view_bytes=effective.viewing[1] if effective else None,
                view_ready=bool(
                    effective
                    and effective.display_storage_key is not None
                    and not effective.display_left_oversized
                ),
                thumbnail_ready=bool(effective and effective.thumbnail_storage_key),
            )
        )

    return SetlistDetail(
        id=setlist.id,
        name=setlist.name,
        owner_id=setlist.owner_id,
        owner_username=names.get(setlist.owner_id, ""),
        item_count=len(entries),
        created_at=setlist.created_at,
        updated_at=setlist.updated_at,
        can_edit=await can_contribute(db, setlist, user),
        can_manage=can_manage(setlist, user),
        shared=await is_shared(db, setlist.id),
        items=entries,
    )


async def _reload(db: AsyncSession, setlist_id: uuid.UUID, user: User) -> SetlistDetail:
    setlist = await load_setlist(db, setlist_id, user)
    await db.refresh(setlist)
    return await _detail(db, setlist, user)


@router.get("", response_model=list[SetlistSummary])
async def list_setlists(user: CurrentUser, db: DbSession) -> list[SetlistSummary]:
    """The setlists `user` can see, most recently changed first."""
    counts = (
        select(SetlistItem.setlist_id, func.count().label("item_count"))
        .group_by(SetlistItem.setlist_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(Setlist, func.coalesce(counts.c.item_count, 0))
            .outerjoin(counts, counts.c.setlist_id == Setlist.id)
            .where(visible_setlists(user))
            .order_by(Setlist.updated_at.desc(), Setlist.id)
        )
    ).all()
    owners = await _owner_names(db, {setlist.owner_id for setlist, _ in rows})
    ids = [setlist.id for setlist, _ in rows]
    contributable = set(
        (await db.execute(contributable_setlists(user).where(Setlist.id.in_(ids)))).scalars()
    )
    shared = set(
        (
            await db.execute(
                select(SetlistShare.setlist_id).where(SetlistShare.setlist_id.in_(ids))
            )
        ).scalars()
    )
    return [
        SetlistSummary(
            id=setlist.id,
            name=setlist.name,
            owner_id=setlist.owner_id,
            owner_username=owners.get(setlist.owner_id, ""),
            item_count=item_count,
            created_at=setlist.created_at,
            updated_at=setlist.updated_at,
            can_edit=setlist.id in contributable,
            can_manage=can_manage(setlist, user),
            shared=setlist.id in shared,
        )
        for setlist, item_count in rows
    ]


@router.post("", response_model=SetlistDetail, status_code=201)
async def create_setlist(payload: SetlistCreate, user: CurrentUser, db: DbSession) -> SetlistDetail:
    setlist = Setlist(name=payload.name.strip() or payload.name, owner_id=user.id)
    db.add(setlist)
    await db.commit()
    return await _reload(db, setlist.id, user)


@router.get("/{setlist_id}", response_model=SetlistDetail)
async def get_setlist(setlist_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SetlistDetail:
    return await _detail(db, await load_setlist(db, setlist_id, user), user)


@router.patch("/{setlist_id}", response_model=SetlistDetail)
async def rename_setlist(
    setlist_id: uuid.UUID, payload: SetlistUpdate, user: CurrentUser, db: DbSession
) -> SetlistDetail:
    setlist = await load_for_change(db, setlist_id, user, payload.expected_updated_at, manage=True)
    setlist.name = payload.name.strip() or payload.name
    await touch(db, setlist)
    await db.commit()
    return await _reload(db, setlist_id, user)


@router.delete("/{setlist_id}", status_code=204)
async def delete_setlist(setlist_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """Delete a setlist: owner only. It's hidden, with its entries and
    shares, and its owner may restore it from Recently deleted until the
    worker purges it (services.recovery)."""
    setlist = await load_for_change(db, setlist_id, user, None, manage=True)
    setlist.deleted_at = func.now()
    setlist.deleted_by = user.id
    await touch(db, setlist)
    await db.commit()
    return Response(status_code=204)


@router.put("/{setlist_id}/items", response_model=SetlistDetail)
async def replace_items(
    setlist_id: uuid.UUID, payload: SetlistItemsReplace, user: CurrentUser, db: DbSession
) -> SetlistDetail:
    """Save the whole running order. The same piece may appear more than once.

    Existing entries come back by id and keep everything but their position
    (and, on an entry that still opens, the part); an entry for a deleted
    piece survives untouched. New pieces are credited to the editor.
    Entries left out are removed."""
    setlist = await load_for_change(db, setlist_id, user, payload.expected_updated_at)
    await save_order(db, setlist, payload, user)
    await touch(db, setlist)
    await commit_entries(db)
    return await _reload(db, setlist_id, user)


@router.post("/{setlist_id}/items", response_model=SetlistDetail, status_code=201)
async def append_item(
    setlist_id: uuid.UUID, payload: SetlistItemWrite, user: CurrentUser, db: DbSession
) -> SetlistDetail:
    """Add one piece to the end (the "Add to setlist" action)."""
    setlist = await load_for_change(db, setlist_id, user, None)
    await append_entry(db, setlist, payload, user)
    await touch(db, setlist)
    await commit_entries(db)
    return await _reload(db, setlist_id, user)


# --- Shares ----------------------------------------------------------------
# The owner shares a setlist with people or with groups they're in, to view
# it or also contribute. No admin override: handing out someone's setlist is
# the owner's call, the same as groups.


async def _owned(db: AsyncSession, setlist_id: uuid.UUID, user: User) -> Setlist:
    """The setlist, locked, if `user` owns it. Anyone who can't see it gets
    404; anyone else 403."""
    setlist = await load_setlist(db, setlist_id, user, for_update=True)
    if setlist.owner_id != user.id:
        raise HTTPException(status_code=403, detail="not_setlist_owner")
    return setlist


async def _read_shares(db: AsyncSession, setlist_id: uuid.UUID) -> list[SetlistShareRead]:
    rows = (
        await db.execute(
            select(SetlistShare, User.username, Group.name)
            .outerjoin(User, User.id == SetlistShare.user_id)
            .outerjoin(Group, Group.id == SetlistShare.group_id)
            .where(SetlistShare.setlist_id == setlist_id)
        )
    ).all()
    shares = [
        SetlistShareRead(
            id=share.id,
            user=Person(id=share.user_id, username=username) if share.user_id else None,
            group=GroupRef(id=share.group_id, name=group_name) if share.group_id else None,
            permission=share.permission,
        )
        for share, username, group_name in rows
    ]
    # People first, then groups, each by name.
    return sorted(shares, key=lambda share: (share.group is not None, _share_name(share)))


def _share_name(share: SetlistShareRead) -> str:
    return (
        share.user.username if share.user else share.group.name if share.group else ""
    ).casefold()


async def _check_target(db: AsyncSession, payload: SetlistShareCreate, user: User) -> None:
    if (payload.user_id is None) == (payload.group_id is None):
        raise HTTPException(status_code=422, detail="one_target")
    if payload.user_id is not None:
        target = await db.get(User, payload.user_id)
        if target is None or target.id == user.id or target.username == TOMBSTONE_USERNAME:
            raise HTTPException(status_code=422, detail="user_not_found")
        return
    # Lock the owner's membership, so a racing "leave" can't slip a share
    # into a group they're no longer in.
    membership = await db.execute(
        select(GroupMember.group_id)
        .where(GroupMember.group_id == payload.group_id, GroupMember.user_id == user.id)
        .with_for_update()
    )
    if membership.first() is None:
        raise HTTPException(status_code=422, detail="group_not_found")


@router.get("/{setlist_id}/shares", response_model=list[SetlistShareRead])
async def list_shares(
    setlist_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> list[SetlistShareRead]:
    await _owned(db, setlist_id, user)
    return await _read_shares(db, setlist_id)


@router.post(
    "/{setlist_id}/shares",
    response_model=list[SetlistShareRead] | SetlistShareCheck,
    status_code=201,
)
async def add_share(
    setlist_id: uuid.UUID,
    payload: SetlistShareCreate,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    dry_run: bool = False,
) -> list[SetlistShareRead] | SetlistShareCheck:
    """Share with one person or group. `?dry_run=true` changes nothing and,
    now that every piece reaches a setlist's audience (openclef#85), always
    answers that nothing is held back; kept for clients that still ask."""
    setlist = await _owned(db, setlist_id, user)
    await _check_target(db, payload, user)
    if dry_run:
        response.status_code = 200
        return SetlistShareCheck(held_back=[], hidden_count=0)
    target = (
        SetlistShare.user_id == payload.user_id
        if payload.user_id
        else SetlistShare.group_id == payload.group_id
    )
    exists = await db.execute(
        select(SetlistShare.id).where(SetlistShare.setlist_id == setlist_id, target)
    )
    if exists.first() is not None:
        raise HTTPException(status_code=409, detail="already_shared")
    db.add(
        SetlistShare(
            setlist_id=setlist_id,
            user_id=payload.user_id,
            group_id=payload.group_id,
            permission=payload.permission,
        )
    )
    await _notify_audience(
        db,
        setlist,
        payload.user_id,
        payload.group_id,
        NotificationKind.SETLIST_SHARED,
        user,
        payload.permission,
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="already_shared") from None
    return await _read_shares(db, setlist_id)


async def _notify_audience(
    db: AsyncSession,
    setlist: Setlist,
    user_id: uuid.UUID | None,
    group_id: uuid.UUID | None,
    kind: NotificationKind,
    actor: User,
    permission: SharePermission | None,
) -> None:
    """Notify whoever a setlist share reaches: one person, or a group's members."""
    group = None
    if group_id is not None:
        name = (
            await db.execute(select(Group.name).where(Group.id == group_id))
        ).scalar_one_or_none()
        group = (group_id, name or "")
        recipients = await group_members(db, group_id)
    else:
        recipients = [user_id] if user_id else []
    notify(
        db,
        recipients,
        kind,
        actor=actor,
        setlist=(setlist.id, setlist.name),
        group=group,
        data={"permission": permission.value} if permission else None,
    )


@router.get("/{setlist_id}/access", response_model=AccessInfo)
async def get_access(setlist_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AccessInfo:
    """How the viewer has access (openclef#84): the owner and the viewer's
    own routes to it. Never who else has it."""
    return await setlist_access(db, await load_setlist(db, setlist_id, user), user)


async def _share(db: AsyncSession, setlist_id: uuid.UUID, share_id: uuid.UUID) -> SetlistShare:
    share = await db.get(SetlistShare, share_id)
    if share is None or share.setlist_id != setlist_id:
        raise HTTPException(status_code=404, detail="share_not_found")
    return share


@router.patch("/{setlist_id}/shares/{share_id}", response_model=list[SetlistShareRead])
async def update_share(
    setlist_id: uuid.UUID,
    share_id: uuid.UUID,
    payload: SetlistShareUpdate,
    user: CurrentUser,
    db: DbSession,
) -> list[SetlistShareRead]:
    setlist = await _owned(db, setlist_id, user)
    share = await _share(db, setlist_id, share_id)
    if share.permission != payload.permission:
        await _notify_audience(
            db,
            setlist,
            share.user_id,
            share.group_id,
            NotificationKind.SETLIST_ACCESS_CHANGED,
            user,
            payload.permission,
        )
    share.permission = payload.permission
    await db.commit()
    return await _read_shares(db, setlist_id)


@router.delete("/{setlist_id}/shares/{share_id}", status_code=204)
async def remove_share(
    setlist_id: uuid.UUID, share_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> Response:
    """Stop sharing. The people it reached lose the setlist; entries they
    added stay on it."""
    setlist = await _owned(db, setlist_id, user)
    share = await _share(db, setlist_id, share_id)
    await _notify_audience(
        db, setlist, share.user_id, share.group_id, NotificationKind.SETLIST_UNSHARED, user, None
    )
    await db.delete(share)
    await db.commit()
    return Response(status_code=204)
