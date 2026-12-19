"""Deleting an account without losing what other people use (openclef#65,
simplified by openclef#85).

Pieces belong to the shared library, not to anyone, so they all stay: the
pieces, parts and tags the account added just lose their "added by". What
the account owns splits in two:

- **Kept**: setlists shared with someone (directly or through a group),
  and groups that have other members. Each gets a new owner, suggested as
  someone who already holds it.
- **Deleted**: setlists nobody else holds, and groups with no one else in.

The plan and the delete call the same `build_plan`, and the delete calls
it again after taking its locks, so a setlist shared after the dialog
opened is kept with its suggested owner.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.library import Arrangement
from openclef.models.setlist import Setlist
from openclef.models.sharing import Group, GroupMember, SetlistShare
from openclef.models.user import User
from openclef.services.notifications import NotificationKind, notify


@dataclass
class KeptSetlist:
    id: uuid.UUID
    name: str
    default_owner: uuid.UUID


@dataclass
class KeptGroup:
    id: uuid.UUID
    name: str
    members: list[uuid.UUID]  # other members, by username
    default_owner: uuid.UUID


@dataclass
class Plan:
    setlists: list[KeptSetlist] = field(default_factory=list)
    groups: list[KeptGroup] = field(default_factory=list)
    private_setlists: list[uuid.UUID] = field(default_factory=list)
    private_groups: int = 0
    pieces_kept: int = 0
    # Everyone named anywhere above, for the response.
    names: dict[uuid.UUID, str] = field(default_factory=dict)


class DeletionError(ValueError):
    """A chosen owner the delete can't honour; the value is the API detail."""


async def _usernames(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = await db.execute(select(User.id, User.username).where(User.id.in_(ids)))
    return dict(rows.all())


async def build_plan(db: AsyncSession, account: User, admin: User) -> Plan:
    uid = account.id
    plan = Plan()

    # Groups: kept when someone else is in them.
    members: dict[uuid.UUID, list[uuid.UUID]] = {}
    group_names: dict[uuid.UUID, str] = {}
    for gid, name, member in (
        await db.execute(
            select(Group.id, Group.name, GroupMember.user_id)
            .outerjoin(
                GroupMember, and_(GroupMember.group_id == Group.id, GroupMember.user_id != uid)
            )
            .outerjoin(User, User.id == GroupMember.user_id)
            .where(Group.owner_id == uid)
            .order_by(Group.name, Group.id, User.username)
        )
    ).all():
        group_names[gid] = name
        if member is not None:
            members.setdefault(gid, []).append(member)
    for gid, name in group_names.items():
        if gid not in members:
            plan.private_groups += 1
        else:
            plan.groups.append(KeptGroup(gid, name, members[gid], members[gid][0]))

    # Setlists the account owns: kept when someone else holds them through
    # a share, directly or in a group. The first holder (by name) is the
    # suggested owner, so it stays with someone who already has it.
    own = (
        await db.execute(
            select(Setlist.id, Setlist.name)
            # A deleted setlist isn't handed on; it goes with the account.
            .where(Setlist.owner_id == uid, Setlist.deleted_at.is_(None))
            .order_by(Setlist.name, Setlist.id)
        )
    ).all()
    holders: dict[uuid.UUID, list[uuid.UUID]] = {}
    if own:
        ids = [sid for sid, _ in own]
        direct = select(SetlistShare.setlist_id, SetlistShare.user_id.label("holder")).where(
            SetlistShare.setlist_id.in_(ids), SetlistShare.user_id.is_not(None)
        )
        via_group = (
            select(SetlistShare.setlist_id, GroupMember.user_id.label("holder"))
            .join(GroupMember, GroupMember.group_id == SetlistShare.group_id)
            .where(SetlistShare.setlist_id.in_(ids))
        )
        both = direct.union(via_group).subquery()
        for sid, holder in (
            await db.execute(
                select(both.c.setlist_id, both.c.holder)
                .join(User, User.id == both.c.holder)
                .where(both.c.holder != uid)
                .order_by(User.username)
            )
        ).all():
            holders.setdefault(sid, []).append(holder)
    for sid, name in own:
        if sid in holders:
            plan.setlists.append(KeptSetlist(sid, name, holders[sid][0]))
        else:
            plan.private_setlists.append(sid)

    plan.pieces_kept = (
        await db.execute(
            select(func.count()).select_from(Arrangement).where(Arrangement.added_by == uid)
        )
    ).scalar_one()

    named = (
        {admin.id}
        | {s.default_owner for s in plan.setlists}
        | {m for g in plan.groups for m in g.members}
    )
    plan.names = await _usernames(db, named)
    return plan


async def _resolve(
    db: AsyncSession,
    account: User,
    tombstone_name: str,
    chosen: dict[uuid.UUID, uuid.UUID],
    defaults: dict[uuid.UUID, uuid.UUID],
    owned: set[uuid.UUID],
) -> dict[uuid.UUID, uuid.UUID]:
    """New owner per kept item: the pick, else the default. A pick for a
    private item keeps it too (the admin chose to keep it)."""
    if set(chosen) - owned:
        raise DeletionError("item_not_found")
    result = {**defaults, **chosen}
    people = set(chosen.values())
    if people:
        found = await db.execute(select(User.id, User.username).where(User.id.in_(people)))
        valid = {pid for pid, name in found.all() if name != tombstone_name and pid != account.id}
        if people - valid:
            raise DeletionError("user_not_found")
    return result


async def _notify_new_owners(
    db: AsyncSession,
    account: User,
    admin: User,
    tombstone_name: str,
    setlists: dict[uuid.UUID, uuid.UUID],
    groups: dict[uuid.UUID, uuid.UUID],
) -> None:
    """Tell everyone (but the admin doing it) what passed to them."""
    counts: dict[uuid.UUID, dict[str, int]] = {}
    for label, mapping in (("setlists", setlists), ("groups", groups)):
        for new_owner in mapping.values():
            counts.setdefault(new_owner, {"pieces": 0, "setlists": 0, "groups": 0})[label] += 1
    if not counts:
        return
    real = set(
        (
            await db.execute(
                select(User.id).where(
                    User.id.in_(counts), User.id != admin.id, User.username != tombstone_name
                )
            )
        ).scalars()
    )
    for user_id in sorted(real):
        notify(
            db,
            [user_id],
            NotificationKind.ITEMS_TRANSFERRED,
            actor_name=account.username,
            data=counts[user_id],
        )


async def delete_account(
    db: AsyncSession,
    account: User,
    admin: User,
    *,
    tombstone_name: str,
    setlists: dict[uuid.UUID, uuid.UUID],
    groups: dict[uuid.UUID, uuid.UUID],
) -> None:
    """Hand on what others use, delete the rest, then the account. Pieces
    stay in the library, so no files go with it."""
    uid = account.id
    # The account's setlists first (by id), then its row: an append to one
    # of them inserts added_by = this account, and that key check locks the
    # row while the append holds the setlist, so the row comes last.
    await db.execute(
        select(Setlist.id).where(Setlist.owner_id == uid).order_by(Setlist.id).with_for_update()
    )
    await db.execute(select(User.id).where(User.id == uid).with_for_update())

    plan = await build_plan(db, account, admin)

    own_setlists = {s.id for s in plan.setlists} | set(plan.private_setlists)
    kept_groups = {g.id: g for g in plan.groups}
    setlist_owner = await _resolve(
        db,
        account,
        tombstone_name,
        setlists,
        {s.id: s.default_owner for s in plan.setlists},
        own_setlists,
    )
    if set(groups) - set(kept_groups):
        raise DeletionError("group_not_found")
    for gid, new_owner in groups.items():
        if new_owner not in kept_groups[gid].members:
            raise DeletionError("not_a_member")
    group_owner = {gid: g.default_owner for gid, g in kept_groups.items()} | groups

    for gid, new_owner in group_owner.items():
        await db.execute(update(Group).where(Group.id == gid).values(owner_id=new_owner))

    private_setlists = own_setlists - set(setlist_owner)
    if private_setlists:
        await db.execute(delete(Setlist).where(Setlist.id.in_(private_setlists)))
    for sid, new_owner in setlist_owner.items():
        await db.execute(update(Setlist).where(Setlist.id == sid).values(owner_id=new_owner))
        # An owner isn't also shared with.
        await db.execute(
            delete(SetlistShare).where(
                SetlistShare.setlist_id == sid, SetlistShare.user_id == new_owner
            )
        )

    await _notify_new_owners(db, account, admin, tombstone_name, setlist_owner, group_owner)

    # Memberships, shares, annotations and empty groups cascade; pieces,
    # parts and tags it added keep going with "added by" cleared, and setlist
    # entries it added lose their adder.
    await db.execute(delete(User).where(User.id == uid))
