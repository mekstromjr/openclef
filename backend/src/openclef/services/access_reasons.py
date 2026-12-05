"""How a viewer has access to a piece or setlist (openclef#84), for the
Share dialog of someone who isn't the owner.

Which reasons apply comes from the same named paths the access rule ORs
together (`arrangement_paths`, `setlist_paths`), evaluated for one item,
so the answer can't disagree with what the viewer can open. Names are
added afterwards, and only the viewer's own: their groups, setlists they
can see. Never who else has access.
"""
from __future__ import annotations

import uuid

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.enums import UserRole
from openclef.models.library import Arrangement
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.sharing import ArrangementShare, Group, GroupMember, SetlistShare
from openclef.models.user import User
from openclef.schemas import AccessInfo, AccessReason, Person
from openclef.services.access import adder_has_setlist, arrangement_paths, setlist_paths, visible_setlists


async def _which(db: AsyncSession, table, item_id: uuid.UUID, paths: dict) -> list[str]:
    row = (
        await db.execute(select(*[path.label(name) for name, path in paths.items()]).where(table.id == item_id))
    ).one_or_none()
    return [name for name in paths if row is not None and getattr(row, name)]


def _admin_only(reasons: list[AccessReason], user: User) -> list[AccessReason]:
    """An admin reaching an item no other way sees it as an admin."""
    if not reasons and user.role == UserRole.ADMIN:
        return [AccessReason(kind="admin")]
    return reasons


async def _my_groups(db: AsyncSession, user: User):
    return select(GroupMember.group_id).where(GroupMember.user_id == user.id)


async def piece_access(db: AsyncSession, piece: Arrangement, user: User) -> AccessInfo:
    owner = await db.get(User, piece.owner_id)
    found = await _which(db, Arrangement, piece.id, arrangement_paths(user))
    if "owner" in found:
        # Owning it is the whole answer (the owner is also in their groups).
        found = ["owner"]
    reasons: list[AccessReason] = []
    for name in found:
        if name == "owner":
            reasons.append(AccessReason(kind="owner"))
        elif name in ("library", "direct"):
            reasons.append(AccessReason(kind=name))
        elif name == "group":
            rows = await db.execute(
                select(Group.id, Group.name)
                .join(ArrangementShare, ArrangementShare.group_id == Group.id)
                .where(ArrangementShare.arrangement_id == piece.id, Group.id.in_(await _my_groups(db, user)))
                .order_by(Group.name, Group.id)
            )
            reasons += [AccessReason(kind="group", id=gid, name=gname) for gid, gname in rows.all()]
        elif name == "setlist":
            rows = await db.execute(
                select(Setlist.id, Setlist.name)
                .join(SetlistItem, SetlistItem.setlist_id == Setlist.id)
                .where(
                    SetlistItem.arrangement_id == piece.id,
                    SetlistItem.added_by == piece.owner_id,
                    adder_has_setlist(),
                    visible_setlists(user),
                )
                .distinct()
                .order_by(Setlist.name, Setlist.id)
            )
            reasons += [AccessReason(kind="setlist", id=sid, name=sname) for sid, sname in rows.all()]
    return AccessInfo(owner=Person(id=owner.id, username=owner.username), reasons=_admin_only(reasons, user))


async def setlist_access(db: AsyncSession, setlist: Setlist, user: User) -> AccessInfo:
    owner = await db.get(User, setlist.owner_id)
    found = await _which(db, Setlist, setlist.id, setlist_paths(user))
    if "owner" in found:
        found = ["owner"]
    reasons: list[AccessReason] = []
    for name in found:
        if name in ("owner", "library"):
            reasons.append(AccessReason(kind=name))
        elif name == "direct":
            permission = (
                await db.execute(
                    select(SetlistShare.permission).where(
                        SetlistShare.setlist_id == setlist.id, SetlistShare.user_id == user.id
                    )
                )
            ).scalar_one()
            reasons.append(AccessReason(kind="direct", permission=permission))
        elif name == "group":
            rows = await db.execute(
                select(Group.id, Group.name, SetlistShare.permission)
                .join(SetlistShare, SetlistShare.group_id == Group.id)
                .where(
                    and_(SetlistShare.setlist_id == setlist.id, Group.id.in_(await _my_groups(db, user)))
                )
                .order_by(Group.name, Group.id)
            )
            reasons += [
                AccessReason(kind="group", id=gid, name=gname, permission=perm) for gid, gname, perm in rows.all()
            ]
    return AccessInfo(owner=Person(id=owner.id, username=owner.username), reasons=_admin_only(reasons, user))
