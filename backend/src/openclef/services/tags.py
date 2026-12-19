"""Tags on pieces (openclef#77).

Tags are shared rows (`tags.name` is CITEXT, so "Hymns" and "hymns" are
one tag) linked to pieces through `arrangement_tags`. A piece's tags are
set as a whole list; only the difference is written, so a tag that stays
keeps who added it.

Accepted limit: the first spelling of a tag wins. Typing "hymns" when
someone already used "Hymns" (even on a piece you can't see) links the
existing "Hymns" row, so the casing shows the word was used before.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from openclef.models.library import Arrangement, ArrangementTag, Tag


def normalize_tags(names: Iterable[str]) -> list[str]:
    """Trim, collapse inner spaces, drop blanks and case-insensitive
    repeats (the first spelling stays), keeping the order given."""
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        clean = re.sub(r"\s+", " ", name).strip()
        if clean and clean.casefold() not in seen:
            seen.add(clean.casefold())
            result.append(clean)
    return result


async def set_tags(
    db: AsyncSession, arrangement_id: uuid.UUID, names: Iterable[str], added_by: uuid.UUID
) -> None:
    """Make the piece's tags exactly `names`. Doesn't commit."""
    wanted = normalize_tags(names)
    if wanted:
        # ON CONFLICT so two people adding the same new tag at once both
        # succeed instead of one hitting the unique name.
        await db.execute(
            insert(Tag)
            .values([{"id": uuid.uuid4(), "name": name} for name in wanted])
            .on_conflict_do_nothing(index_elements=["name"])
        )
    # CITEXT compares without case, so these find the rows whatever spelling
    # they were created with.
    wanted_ids = (
        set((await db.execute(select(Tag.id).where(Tag.name.in_(wanted)))).scalars())
        if wanted
        else set()
    )
    current_ids = set(
        (
            await db.execute(
                select(ArrangementTag.tag_id).where(ArrangementTag.arrangement_id == arrangement_id)
            )
        ).scalars()
    )
    removed = current_ids - wanted_ids
    if removed:
        await db.execute(
            delete(ArrangementTag).where(
                ArrangementTag.arrangement_id == arrangement_id, ArrangementTag.tag_id.in_(removed)
            )
        )
    added = wanted_ids - current_ids
    if added:
        await db.execute(
            insert(ArrangementTag)
            .values(
                [
                    {"arrangement_id": arrangement_id, "tag_id": tag_id, "added_by": added_by}
                    for tag_id in added
                ]
            )
            # Another save of the same piece got there first: same result.
            .on_conflict_do_nothing()
        )


def tag_suggestions(visible: ColumnElement[bool], q: str | None, limit: int):
    """Tag names on pieces passing `visible`, most used first, optionally
    only those containing `q`. Tags only on pieces the caller can't see,
    and tags on no piece at all, never appear."""
    query = (
        select(Tag.name.label("value"), func.count().label("count"))
        .join(ArrangementTag, ArrangementTag.tag_id == Tag.id)
        .join(Arrangement, Arrangement.id == ArrangementTag.arrangement_id)
        .where(visible)
        .group_by(Tag.name)
        .order_by(func.count().desc(), Tag.name)
        .limit(limit)
    )
    if q and q.strip():
        query = query.where(Tag.name.icontains(q.strip(), autoescape=True))
    return query
