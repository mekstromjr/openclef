"""How a viewer has access to a setlist (openclef#84, #85), for the Share
dialog of someone who isn't its owner.

Which reasons apply comes from the same named paths the access rule ORs
together (`setlist_paths`), evaluated for one setlist, so the answer can't
disagree with what the viewer can open. Names are added afterwards, and
only the viewer's own groups: never who else has access. (Pieces need no
answer: the library is shared.)
"""

from __future__ import annotations

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.setlist import Setlist
from openclef.models.sharing import Group, GroupMember, SetlistShare
from openclef.models.user import User
from openclef.schemas import AccessInfo, AccessReason, Person
from openclef.services.access import setlist_paths


async def setlist_access(db: AsyncSession, setlist: Setlist, user: User) -> AccessInfo:
    owner = await db.get(User, setlist.owner_id)
    paths = setlist_paths(user)
    row = (
        await db.execute(
            select(*[path.label(name) for name, path in paths.items()]).where(
                Setlist.id == setlist.id
            )
        )
    ).one()
    found = [name for name in paths if getattr(row, name)]
    if "owner" in found:
        # Owning it is the whole answer.
        found = ["owner"]
    reasons: list[AccessReason] = []
    for name in found:
        if name == "owner":
            reasons.append(AccessReason(kind="owner"))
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
            mine = select(GroupMember.group_id).where(GroupMember.user_id == user.id)
            rows = await db.execute(
                select(Group.id, Group.name, SetlistShare.permission)
                .join(SetlistShare, SetlistShare.group_id == Group.id)
                .where(and_(SetlistShare.setlist_id == setlist.id, Group.id.in_(mine)))
                .order_by(Group.name, Group.id)
            )
            reasons += [
                AccessReason(kind="group", id=gid, name=gname, permission=perm)
                for gid, gname, perm in rows.all()
            ]
    owner_ref = (
        Person(id=owner.id, username=owner.username)
        if owner
        else Person(id=setlist.owner_id, username="")
    )
    return AccessInfo(owner=owner_ref, reasons=reasons)
