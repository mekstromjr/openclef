"""Library listing: full-text search, facet filters, facet counts.

Search uses the generated `arrangements.search_vector` (title, subtitle,
alternative titles, composer, arranger, instrumentation). Every word of
the query becomes a prefix match, so results narrow while the user is
still typing ("moon" finds "Moonlight Sonata").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import Select, String, and_, cast, func, literal_column, select
from sqlalchemy.sql.elements import ColumnElement

from openclef.models.enums import KeySignature, Period
from openclef.models.library import Arrangement, ArrangementTag, Tag
from openclef.services.lookups import has_open_suggestion

SEARCH_VECTOR = literal_column("arrangements.search_vector")
MAX_QUERY_WORDS = 8
FACET_LIMIT = 30


def prefix_tsquery(q: str) -> str | None:
    """'Moonlight son' -> 'moonlight:* & son:*' for to_tsquery. Only word
    characters survive, so user input can't inject tsquery operators."""
    words = re.findall(r"\w+", q.lower())[:MAX_QUERY_WORDS]
    return " & ".join(f"{word}:*" for word in words) or None


@dataclass
class LibraryFilters:
    # Which pieces the viewer may see (services.access.visible_arrangements).
    # Required and never skipped, so counts and facets can't leak.
    visible: ColumnElement[bool]
    q: str | None = None
    instrument: list[str] = field(default_factory=list)
    # Any of these composers (a piece rarely has two, so "all" would
    # almost always find nothing).
    composer: list[str] = field(default_factory=list)
    key: KeySignature | None = None
    period: Period | None = None
    difficulty: int | None = None
    # Every tag listed must be on the piece ("has all of these").
    tag: list[str] = field(default_factory=list)
    # Only pieces with a MusicBrainz suggestion waiting (openclef#42).
    suggested: bool = False

    def tsquery(self) -> str | None:
        return prefix_tsquery(self.q) if self.q else None

    def conditions(self, *, skip: str | None = None) -> list[ColumnElement[bool]]:
        """WHERE clauses for every active filter, except the facet `skip`."""
        clauses: list[ColumnElement[bool]] = [self.visible]
        if self.suggested:
            clauses.append(has_open_suggestion())
        if (tsq := self.tsquery()) is not None:
            clauses.append(SEARCH_VECTOR.op("@@")(func.to_tsquery("english", tsq)))
        if self.instrument and skip != "instrument":
            clauses.append(Arrangement.instrumentation.contains(self.instrument))
        if self.composer and skip != "composer":
            clauses.append(Arrangement.composer.overlap(self.composer))
        if self.key and skip != "key":
            clauses.append(Arrangement.key_signature == self.key)
        if self.period and skip != "period":
            clauses.append(Arrangement.period == self.period)
        if self.difficulty and skip != "difficulty":
            clauses.append(Arrangement.difficulty == self.difficulty)
        if skip != "tag":
            for name in self.tag:
                clauses.append(
                    select(ArrangementTag.arrangement_id)
                    .join(Tag, Tag.id == ArrangementTag.tag_id)
                    .where(ArrangementTag.arrangement_id == Arrangement.id, Tag.name == name)
                    .exists()
                )
        return clauses


# Facets whose values combine as "has all of these". Their counts keep
# their own filter, so every value offered narrows to the count shown;
# the others ("any of", or one value at a time) count without it, so the
# alternatives to a chosen value still show.
ALL_OF = frozenset({"instrument", "tag"})


def _own(filters: LibraryFilters, name: str) -> list[ColumnElement[bool]]:
    return filters.conditions(skip=None if name in ALL_OF else name)


def _matching(value, match: str | None):
    """Only values containing `match`, case ignored, wildcards literal."""
    if not match or not match.strip():
        return True
    return cast(value, String).icontains(match.strip(), autoescape=True)


def _array_facet(
    column, filters: LibraryFilters, name: str, match=None, limit=FACET_LIMIT
) -> Select:
    value = func.unnest(column).label("value")
    inner = select(value).where(and_(True, *_own(filters, name))).subquery()
    return (
        select(inner.c.value, func.count().label("count"))
        .where(_matching(inner.c.value, match))
        .group_by(inner.c.value)
        .order_by(func.count().desc(), inner.c.value)
        .limit(limit)
    )


def _scalar_facet(
    column, filters: LibraryFilters, name: str, match=None, limit=FACET_LIMIT
) -> Select:
    return (
        select(column.label("value"), func.count().label("count"))
        .where(column.is_not(None), _matching(column, match), *_own(filters, name))
        .group_by(column)
        .order_by(func.count().desc(), column)
        .limit(limit)
    )


def _tag_facet(filters: LibraryFilters, match=None, limit=FACET_LIMIT) -> Select:
    return (
        select(Tag.name.label("value"), func.count().label("count"))
        .join(ArrangementTag, ArrangementTag.tag_id == Tag.id)
        .join(Arrangement, Arrangement.id == ArrangementTag.arrangement_id)
        .where(_matching(Tag.name, match), *_own(filters, "tag"))
        .group_by(Tag.name)
        .order_by(func.count().desc(), Tag.name)
        .limit(limit)
    )


def facet_query(
    filters: LibraryFilters, name: str, match: str | None = None, limit: int = FACET_LIMIT
) -> Select:
    """One facet's values and counts, optionally only those containing `match`."""
    if name == "instrument":
        return _array_facet(Arrangement.instrumentation, filters, name, match, limit)
    if name == "composer":
        return _array_facet(Arrangement.composer, filters, name, match, limit)
    if name == "key":
        return _scalar_facet(Arrangement.key_signature, filters, name, match, limit)
    if name == "period":
        return _scalar_facet(Arrangement.period, filters, name, match, limit)
    if name == "difficulty":
        return _scalar_facet(Arrangement.difficulty, filters, name, match, limit)
    if name == "tag":
        return _tag_facet(filters, match, limit)
    raise ValueError(name)


FACETS = ("instrument", "composer", "key", "period", "difficulty", "tag")


def facet_queries(filters: LibraryFilters) -> dict[str, Select]:
    return {name: facet_query(filters, name) for name in FACETS}


def order_by(filters: LibraryFilters, sort: str):
    if sort == "title":
        return [func.lower(Arrangement.title), Arrangement.id]
    if sort == "recent" or (tsq := filters.tsquery()) is None:
        return [Arrangement.created_at.desc(), Arrangement.id]
    rank = func.ts_rank(SEARCH_VECTOR, func.to_tsquery("english", tsq))
    return [rank.desc(), func.lower(Arrangement.title), Arrangement.id]
