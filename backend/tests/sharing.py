"""Test helpers for setlist sharing: seed groups and setlist shares
directly, without going through the API."""

from __future__ import annotations

import uuid

from openclef.models.enums import SharePermission
from openclef.models.sharing import Group, GroupMember, SetlistShare


async def make_group(kit, owner_id, *member_ids) -> uuid.UUID:
    async with kit.sessionmaker() as s:
        group = Group(name="Group", owner_id=_id(owner_id))
        s.add(group)
        await s.flush()
        # The owner is always a member, as the API makes them (openclef#63).
        members = dict.fromkeys([_id(owner_id), *(_id(member) for member in member_ids)])
        s.add_all(GroupMember(group_id=group.id, user_id=member) for member in members)
        await s.commit()
        return group.id


async def share_setlist(
    kit, setlist_id, *, user_id=None, group_id=None, permission=SharePermission.VIEW
) -> None:
    async with kit.sessionmaker() as s:
        s.add(
            SetlistShare(
                setlist_id=_id(setlist_id),
                user_id=_id(user_id) if user_id else None,
                group_id=_id(group_id) if group_id else None,
                permission=permission,
            )
        )
        await s.commit()


def _id(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
