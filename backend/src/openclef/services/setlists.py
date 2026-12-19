"""Changing a setlist: who may, and how its running order is saved.

Rights (openclef#64): manage (rename, delete, share) is the owner's alone;
contribute (add, reorder, remove what you added) is the owner or anyone
with a contribute share. Every change locks the setlist row first (SELECT
... FOR UPDATE), so saves and appends to one setlist take turns, and a
piece delete takes the same locks in the same order (setlist, then piece).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete as sql_delete
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from openclef.models.library import Arrangement, Part
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.sharing import SetlistShare
from openclef.models.user import User
from openclef.schemas import (
    SETLIST_MAX_ITEMS,
    SetlistItemKeep,
    SetlistItemsReplace,
    SetlistItemWrite,
)
from openclef.services.access import (
    contributable_setlists,
    visible_arrangements,
    visible_parts,
    visible_setlists,
)
from openclef.services.errors import Refused


def can_manage(setlist: Setlist, user: User) -> bool:
    return setlist.owner_id == user.id


async def can_contribute(db: AsyncSession, setlist: Setlist, user: User) -> bool:
    if can_manage(setlist, user):
        return True
    query = contributable_setlists(user).where(Setlist.id == setlist.id)
    return (await db.execute(query)).first() is not None


async def is_shared(db: AsyncSession, setlist_id: uuid.UUID) -> bool:
    query = select(SetlistShare.id).where(SetlistShare.setlist_id == setlist_id).limit(1)
    return (await db.execute(query)).first() is not None


async def load_setlist(
    db: AsyncSession, setlist_id: uuid.UUID, user: User, *, for_update: bool = False
) -> Setlist:
    """The setlist, if `user` can see it (hidden is a 404, not a 403)."""
    query = select(Setlist).where(Setlist.id == setlist_id, visible_setlists(user))
    if for_update:
        query = query.with_for_update()
    setlist = (await db.execute(query)).scalar_one_or_none()
    if setlist is None:
        raise Refused(404, "setlist_not_found")
    return setlist


async def load_for_change(
    db: AsyncSession,
    setlist_id: uuid.UUID,
    user: User,
    expected: datetime | None,
    *,
    manage: bool = False,
) -> Setlist:
    """The setlist, locked, if `user` may change it: `manage` for rename and
    delete, otherwise contribute (add, reorder)."""
    setlist = await load_setlist(db, setlist_id, user, for_update=True)
    if manage and not can_manage(setlist, user):
        raise Refused(403, "not_setlist_owner")
    if not manage and not await can_contribute(db, setlist, user):
        raise Refused(403, "cannot_contribute")
    if expected is not None and expected != setlist.updated_at:
        raise Refused(409, "setlist_changed")
    return setlist


async def touch(db: AsyncSession, setlist: Setlist) -> None:
    """Stamp updated_at with the wall clock at write time. Not now(): that is
    the transaction's START, so a save that waited on the row lock would
    record a time older than the edit it waited for, and the stale-version
    check would stop working. Also bumps it when only the items changed."""
    setlist.updated_at = func.clock_timestamp()
    await db.flush()


async def check_entries(db: AsyncSession, items: list[SetlistItemWrite], user: User) -> None:
    """Every arrangement must exist and be visible to the person adding it
    (a hidden one is reported as not found), and every chosen part must
    belong to its arrangement."""
    arrangement_ids = {item.arrangement_id for item in items}
    if not arrangement_ids:
        return
    found = set(
        (
            await db.execute(
                select(Arrangement.id).where(
                    Arrangement.id.in_(arrangement_ids), visible_arrangements(user)
                )
            )
        ).scalars()
    )
    if found != arrangement_ids:
        raise Refused(422, "arrangement_not_found")
    part_ids = {item.part_id for item in items if item.part_id is not None}
    if part_ids:
        owner_of = dict(
            (
                await db.execute(
                    select(Part.id, Part.arrangement_id).where(
                        Part.id.in_(part_ids), visible_parts(user)
                    )
                )
            ).all()
        )
        for item in items:
            if item.part_id is not None and owner_of.get(item.part_id) != item.arrangement_id:
                raise Refused(422, "part_not_in_arrangement")


async def commit_entries(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError:
        # An arrangement or part was deleted between the check and the write.
        await db.rollback()
        raise Refused(409, "arrangement_not_found") from None


async def save_order(
    db: AsyncSession, setlist: Setlist, payload: SetlistItemsReplace, user: User
) -> None:
    """Replace the running order with `payload.entries`, on a setlist the
    caller has locked with load_for_change. The caller touches and commits."""
    setlist_id = setlist.id
    current = {
        row["id"]: dict(row)
        for row in (
            await db.execute(
                select(SetlistItem.__table__).where(SetlistItem.setlist_id == setlist_id)
            )
        ).mappings()
    }
    kept = [entry for entry in payload.entries if isinstance(entry, SetlistItemKeep)]
    if any(entry.id not in current for entry in kept):
        raise Refused(422, "item_not_found")
    if len({entry.id for entry in kept}) != len(kept):
        raise Refused(422, "duplicate_item")
    # A contributor removes only what they added; the owner removes anything.
    if not can_manage(setlist, user):
        removed = current.keys() - {entry.id for entry in kept}
        if any(current[item_id]["added_by"] != user.id for item_id in removed):
            raise Refused(403, "not_your_entry")

    # A part change is only allowed where the editor can see the piece.
    # Sending back the part the entry already holds isn't a change, even
    # when that part is deleted and waiting: the choice is kept for a restore.
    repartitioned = [
        entry
        for entry in kept
        if "part_id" in entry.model_fields_set and entry.part_id != current[entry.id]["part_id"]
    ]
    if repartitioned:
        pieces = {current[entry.id]["arrangement_id"] for entry in repartitioned}
        visible = set(
            (
                await db.execute(
                    select(Arrangement.id).where(
                        Arrangement.id.in_({piece for piece in pieces if piece is not None}),
                        visible_arrangements(user),
                    )
                )
            ).scalars()
        )
        if any(piece not in visible for piece in pieces):
            raise Refused(422, "item_hidden")
    new = [entry for entry in payload.entries if isinstance(entry, SetlistItemWrite)]
    await check_entries(
        db,
        new
        + [
            SetlistItemWrite(
                arrangement_id=current[entry.id]["arrangement_id"], part_id=entry.part_id
            )
            for entry in repartitioned
        ],
        user,
    )

    rows = []
    for position, entry in enumerate(payload.entries):
        if isinstance(entry, SetlistItemKeep):
            row = {**current[entry.id], "position": position}
            if entry.id in {moved.id for moved in repartitioned}:
                row["part_id"] = entry.part_id
        else:
            row = {
                "id": uuid.uuid4(),
                "setlist_id": setlist_id,
                "position": position,
                "arrangement_id": entry.arrangement_id,
                "part_id": entry.part_id,
                "added_by": user.id,
                # One bulk insert needs the same keys on every row.
                "title_snapshot": None,
                "deleted_by": None,
                "deleted_at": None,
                "piece_owner_id": None,
                "removed_arrangement_id": None,
                "removed_part_id": None,
            }
        rows.append(row)
    await db.execute(sql_delete(SetlistItem).where(SetlistItem.setlist_id == setlist_id))
    if rows:
        await db.execute(insert(SetlistItem.__table__), rows)


async def append_entry(
    db: AsyncSession, setlist: Setlist, payload: SetlistItemWrite, user: User
) -> None:
    """Add one piece to the end of a setlist the caller has locked with
    load_for_change. The caller touches and commits."""
    setlist_id = setlist.id
    await check_entries(db, [payload], user)
    last = (
        await db.execute(
            select(func.max(SetlistItem.position), func.count()).where(
                SetlistItem.setlist_id == setlist_id
            )
        )
    ).one()
    if last[1] >= SETLIST_MAX_ITEMS:
        raise Refused(422, "setlist_full")
    db.add(
        SetlistItem(
            setlist_id=setlist_id,
            position=0 if last[0] is None else last[0] + 1,
            arrangement_id=payload.arrangement_id,
            part_id=payload.part_id,
            added_by=user.id,
        )
    )
