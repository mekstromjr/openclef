"""Arrangement uploads and Part management (TRD §5.1).

The HTTP request only validates the PDF, stores it, and writes the rows.
Thumbnail rendering (and, later, enrichment) happens in the worker, so
an upload returns as soon as the file is safely stored.
"""
from __future__ import annotations

import uuid
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import and_, func, select
from sqlalchemy import delete as sql_delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from openclef.auth.deps import get_current_user
from openclef.config import get_settings
from openclef.db import get_session
from openclef.models.enrichment import EnrichmentJob
from openclef.models.enums import EnrichmentJobStatus, KeySignature, PartType, Period
from openclef.models.library import Arrangement, ArrangementTag, Part, Tag
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.sharing import ArrangementShare, ArrangementUserShare, Group, GroupMember
from openclef.models.user import User, UserSettings
from openclef.routers._deps import get_storage
from openclef.schemas import (
    ArrangementDetail,
    ArrangementList,
    ArrangementRead,
    ArrangementSharesUpdate,
    ArrangementSummary,
    AccessInfo,
    ArrangementUpdate,
    ArrangementUploadMetadata,
    FacetCount,
    FacetMatch,
    GroupRef,
    PartRead,
    Person,
    SetlistRef,
    UploadResponse,
)
from openclef.services.access import can_manage, in_library, visible_arrangements, visible_setlists
from openclef.services.library_search import FACETS, LibraryFilters, facet_queries, facet_query, order_by
from openclef.services.pdf_meta import InvalidPdfError
from openclef.services.setlist_entries import mark_entries_deleted
from openclef.services.notifications import NotificationKind, group_members, notify
from openclef.services.access_reasons import piece_access
from openclef.services.share_ops import real_people, share_piece_with
from openclef.services.tags import set_tags, tag_suggestions
from openclef.services.uploads import (
    CheckedUpload,
    NotPdfError,
    UploadTooLargeError,
    check_upload,
    score_key,
    store_upload,
    thumbnail_key,
)
from openclef.storage import Storage
from openclef.workers.tasks import render_thumbnail

log = structlog.get_logger()
router = APIRouter(prefix="/api/v1/arrangements", tags=["arrangements"])

CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]
StorageDep = Annotated[Storage, Depends(get_storage)]


async def _checked(file: UploadFile) -> CheckedUpload:
    settings = get_settings()
    try:
        return await check_upload(
            file,
            max_bytes=settings.max_upload_mb * 1024 * 1024,
            chunk_bytes=settings.upload_chunk_bytes,
        )
    except UploadTooLargeError:
        raise HTTPException(status_code=413, detail="upload_too_large") from None
    except NotPdfError:
        raise HTTPException(status_code=415, detail="not_a_pdf") from None
    except InvalidPdfError:
        raise HTTPException(status_code=415, detail="unreadable_pdf") from None


async def _store(file: UploadFile, storage: Storage, key: str) -> None:
    await store_upload(file, storage, key, chunk_bytes=get_settings().upload_chunk_bytes)


async def _delete_quietly(storage: Storage, *keys: str | None) -> None:
    for key in keys:
        if not key:
            continue
        try:
            await storage.delete(key)
        except Exception as exc:  # orphaned blob is harmless; a failed request isn't
            log.warning("openclef.storage.delete_failed", key=key, error=str(exc))


async def _enqueue_thumbnail(part_id: uuid.UUID) -> None:
    """Queue the render after the Part row is committed. A failed enqueue
    only means no thumbnail yet; the thumbnail endpoint 404s cleanly."""
    try:
        await run_in_threadpool(render_thumbnail.send, str(part_id))
    except Exception as exc:
        log.warning("openclef.thumbnail.enqueue_failed", part_id=str(part_id), error=str(exc))


async def _enrichment_default(db: AsyncSession, user: User) -> bool:
    enabled = (
        await db.execute(
            select(UserSettings.enrichment_default_enabled).where(UserSettings.user_id == user.id)
        )
    ).scalar_one_or_none()
    return bool(enabled)


def _part_label(label: str | None, instrument: str | None, part_type: PartType) -> str:
    label = (label or "").strip()
    if label:
        return label
    if instrument and instrument.strip():
        return instrument.strip()
    return part_type.value


def _facet_value(value: object) -> str:
    return value.value if isinstance(value, Enum) else str(value)


def library_filters(
    user: CurrentUser,
    q: Annotated[str | None, Query(max_length=200)] = None,
    instrument: Annotated[list[str], Query()] = [],  # noqa: B006 (FastAPI copies it)
    composer: Annotated[list[str], Query()] = [],  # noqa: B006
    key: KeySignature | None = None,
    period: Period | None = None,
    difficulty: Annotated[int | None, Query(ge=1, le=5)] = None,
    tag: Annotated[list[str], Query()] = [],  # noqa: B006
    scope: Literal["all", "mine"] = "all",
    shared_by: uuid.UUID | None = None,
    group: uuid.UUID | None = None,
) -> LibraryFilters:
    """The library's search and filters, shared by the listing and the
    filter search. Repeated `instrument` and `tag` mean "has all of these",
    repeated `composer` "by any of these".

    `scope=mine` lists only the viewer's own pieces; `shared_by` lists what
    one partner shares with them, even with "Show in my library" off;
    `group` lists what is shared with one group the viewer is in.
    Facets follow the same listing rule (services.access.in_library)."""
    return LibraryFilters(
        visible=in_library(user, scope=scope, shared_by=shared_by, group=group),
        q=q, instrument=instrument, composer=composer, key=key,
        period=period, difficulty=difficulty, tag=tag,
    )


Filters = Annotated[LibraryFilters, Depends(library_filters)]


@router.get("", response_model=ArrangementList)
async def list_arrangements(
    db: DbSession,
    filters: Filters,
    sort: Literal["relevance", "title", "recent"] = "relevance",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 24,
) -> ArrangementList:
    """The library: search, filter, and facet counts for the sidebar.
    Default order is search relevance when searching, newest otherwise."""
    where = and_(True, *filters.conditions())
    total = (await db.execute(select(func.count()).select_from(Arrangement).where(where))).scalar_one()
    rows = (
        await db.execute(
            select(Arrangement, User.username)
            .join(User, User.id == Arrangement.owner_id)
            .where(where)
            .order_by(*order_by(filters, sort))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).all()

    parts_by_arrangement: dict[uuid.UUID, list[tuple]] = {}
    if rows:
        part_rows = await db.execute(
            select(Part.arrangement_id, Part.id, Part.thumbnail_storage_key)
            .where(Part.arrangement_id.in_([row.id for row, _ in rows]))
            .order_by(Part.created_at, Part.id)
        )
        for arrangement_id, part_id, thumb in part_rows:
            parts_by_arrangement.setdefault(arrangement_id, []).append((part_id, thumb))

    items = []
    for row, owner_username in rows:
        parts = parts_by_arrangement.get(row.id, [])
        cover = parts[0] if parts else None
        items.append(
            ArrangementSummary(
                id=row.id, title=row.title, subtitle=row.subtitle,
                composer=row.composer, arranger=row.arranger,
                instrumentation=row.instrumentation, key_signature=row.key_signature,
                period=row.period, difficulty=row.difficulty, created_at=row.created_at,
                part_count=len(parts),
                cover_part_id=cover[0] if cover else None,
                cover_thumbnail_ready=bool(cover and cover[1]),
                owner_id=row.owner_id, owner_username=owner_username,
            )
        )

    facets = {}
    for name, query in facet_queries(filters).items():
        facets[name] = [
            FacetCount(value=_facet_value(value), count=count)
            for value, count in (await db.execute(query)).all()
        ]
    return ArrangementList(items=items, total=total, page=page, page_size=page_size, facets=facets)


@router.get("/facets", response_model=list[FacetMatch])
async def search_facets(
    db: DbSession,
    filters: Filters,
    match: Annotated[str | None, Query(max_length=100)] = None,
    facet: Literal["instrument", "composer", "key", "period", "difficulty", "tag"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> list[FacetMatch]:
    """Filter values for the filter panel (openclef#78): those containing
    `match`, across every facet or just `facet`, counted like the
    listing's facets under the same filters. Most used first. Without
    `match` and with a `facet`, it is that facet's full list ("Show all"),
    which the listing cuts at its first few values."""
    names = [facet] if facet else [name for name in FACETS if name != "difficulty"]
    found = [
        FacetMatch(facet=name, value=_facet_value(value), count=count)
        for name in names
        for value, count in (await db.execute(facet_query(filters, name, match, limit))).all()
    ]
    found.sort(key=lambda m: (-m.count, m.facet, m.value.casefold()))
    return found[:limit]


@router.get("/tags", response_model=list[FacetCount])
async def list_tags(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[FacetCount]:
    """Tag names for typing suggestions, with how many pieces use each.
    Counted over every piece the caller can open, so a tag used only on
    pieces they can't see never appears."""
    rows = (await db.execute(tag_suggestions(visible_arrangements(user), q, limit))).all()
    return [FacetCount(value=value, count=count) for value, count in rows]


@router.post("/upload", response_model=UploadResponse, status_code=201)
async def upload_arrangement(
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    metadata: Annotated[str | None, Form()] = None,
    part_type: Annotated[PartType, Form()] = PartType.FULL_SCORE,
    label: Annotated[str | None, Form()] = None,
    instrument: Annotated[str | None, Form()] = None,
    enrich: Annotated[bool | None, Form()] = None,
) -> UploadResponse:
    """Create an Arrangement with its first Part from one PDF.

    `metadata` is a JSON object of Arrangement fields; anything the user
    sets wins over what the PDF declares. Omitted `enrich` falls back to
    the user's enrichment default (off unless they turned it on).
    """
    try:
        meta = ArrangementUploadMetadata.model_validate_json(metadata or "{}")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from None
    checked = await _checked(file)

    fields = meta.model_dump(exclude_unset=True)
    # Tags are rows of their own, not an Arrangement column.
    tags = fields.pop("tags", [])
    origins = {name: "user" for name in fields}
    if not fields.get("title"):
        if checked.pdf.title:
            fields["title"], origins["title"] = checked.pdf.title, "pdf"
        else:
            fields["title"] = Path(file.filename or "").stem or "Untitled"
            origins["title"] = "filename"
    if not fields.get("composer") and checked.pdf.author:
        fields["composer"], origins["composer"] = [checked.pdf.author], "pdf"

    arrangement_id, part_id = uuid.uuid4(), uuid.uuid4()
    key = score_key(arrangement_id, part_id)
    await _store(file, storage, key)

    arrangement = Arrangement(
        id=arrangement_id,
        owner_id=user.id,
        source_metadata_jsonb={"pdf_info": checked.pdf.raw} if checked.pdf.raw else None,
        field_origins_jsonb=origins,
        **fields,
    )
    part = Part(
        id=part_id,
        arrangement_id=arrangement_id,
        part_type=part_type,
        label=_part_label(label, instrument, part_type),
        instrument=(instrument or "").strip() or None,
        page_count=checked.pdf.page_count,
        file_size_bytes=checked.size_bytes,
        storage_key=key,
        file_hash_sha256=checked.sha256,
        uploaded_by=user.id,
    )
    db.add(arrangement)
    db.add(part)
    if tags:
        await db.flush()  # the piece's row must exist before links to it
        await set_tags(db, arrangement_id, tags, user.id)
    enrichment_job = None
    if enrich if enrich is not None else await _enrichment_default(db, user):
        # EnrichmentJob has no ORM relationship to Arrangement, so the unit
        # of work can't order the inserts by itself: flush the parent first.
        await db.flush()
        # Picked up by the enrichment worker (MusicBrainz) once it exists.
        enrichment_job = EnrichmentJob(
            arrangement_id=arrangement_id, status=EnrichmentJobStatus.PENDING
        )
        db.add(enrichment_job)
    try:
        await db.commit()
    except Exception:
        await _delete_quietly(storage, key)
        raise

    await _enqueue_thumbnail(part_id)
    await db.refresh(arrangement)
    await db.refresh(part)
    return UploadResponse(
        arrangement=ArrangementRead.model_validate(arrangement),
        part=PartRead.model_validate(part),
        enrichment_job_id=enrichment_job.id if enrichment_job else None,
    )


@router.post("/{arrangement_id}/parts", response_model=PartRead, status_code=201)
async def add_part(
    arrangement_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    part_type: Annotated[PartType, Form()] = PartType.PART,
    label: Annotated[str | None, Form()] = None,
    instrument: Annotated[str | None, Form()] = None,
) -> PartRead:
    """Add another Part (e.g. the cello part) to an existing Arrangement.
    The piece's owner (or an admin) only: sharing gives view access."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    if not can_manage(arrangement.owner_id, user):
        raise HTTPException(status_code=403, detail="not_arrangement_owner")
    checked = await _checked(file)

    part_id = uuid.uuid4()
    key = score_key(arrangement_id, part_id)
    await _store(file, storage, key)
    part = Part(
        id=part_id,
        arrangement_id=arrangement_id,
        part_type=part_type,
        label=_part_label(label, instrument, part_type),
        instrument=(instrument or "").strip() or None,
        page_count=checked.pdf.page_count,
        file_size_bytes=checked.size_bytes,
        storage_key=key,
        file_hash_sha256=checked.sha256,
        uploaded_by=user.id,
    )
    db.add(part)
    try:
        await db.commit()
    except Exception:
        await _delete_quietly(storage, key)
        raise
    await _enqueue_thumbnail(part_id)
    await db.refresh(part)
    return PartRead.model_validate(part)


@router.delete("/{arrangement_id}/parts/{part_id}", status_code=204)
async def delete_part(
    arrangement_id: uuid.UUID,
    part_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    storage: StorageDep,
) -> Response:
    """Remove a Part and its files. Deleting is for the piece's owner or an
    admin, whoever uploaded the part (openclef#60: others edit, never delete).
    The row goes first; a failed blob delete only leaves an orphan."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    part = (
        await db.execute(
            select(Part).where(Part.id == part_id, Part.arrangement_id == arrangement_id)
        )
    ).scalar_one_or_none()
    if part is None:
        raise HTTPException(status_code=404, detail="part_not_found")
    if not can_manage(arrangement.owner_id, user):
        raise HTTPException(status_code=403, detail="not_arrangement_owner")
    keys = (part.storage_key, part.thumbnail_storage_key or thumbnail_key(part_id))
    await db.delete(part)
    await db.commit()
    await _delete_quietly(storage, *keys)
    return Response(status_code=204)


async def _load_arrangement(db: AsyncSession, arrangement_id: uuid.UUID, user: User) -> Arrangement:
    """The piece, if `user` can see it. A hidden piece is a 404, not a 403,
    so its existence doesn't leak."""
    arrangement = (
        await db.execute(
            select(Arrangement).where(Arrangement.id == arrangement_id, visible_arrangements(user))
        )
    ).scalar_one_or_none()
    if arrangement is None:
        raise HTTPException(status_code=404, detail="arrangement_not_found")
    return arrangement


async def _detail(db: AsyncSession, arrangement: Arrangement, user: User) -> ArrangementDetail:
    parts = (
        await db.execute(
            select(Part)
            .where(Part.arrangement_id == arrangement.id)
            .order_by(Part.created_at, Part.id)
        )
    ).scalars().all()
    tags = (
        await db.execute(
            select(Tag.name)
            .join(ArrangementTag, ArrangementTag.tag_id == Tag.id)
            .where(ArrangementTag.arrangement_id == arrangement.id)
            .order_by(Tag.name)
        )
    ).scalars().all()
    holding = Setlist.id.in_(
        select(SetlistItem.setlist_id).where(SetlistItem.arrangement_id == arrangement.id)
    )
    setlists = (
        await db.execute(
            select(Setlist.id, Setlist.name)
            .where(holding, visible_setlists(user))
            .order_by(Setlist.name, Setlist.id)
        )
    ).all()
    # Only someone who can delete needs the hidden count (to explain a
    # refused delete). Anyone else would learn about others' private setlists.
    hidden_setlist_count = 0
    if can_manage(arrangement.owner_id, user):
        holding_total = (
            await db.execute(select(func.count()).select_from(Setlist).where(holding))
        ).scalar_one()
        hidden_setlist_count = holding_total - len(setlists)
    owner_username = (
        await db.execute(select(User.username).where(User.id == arrangement.owner_id))
    ).scalar_one_or_none()
    # Owner only, not can_manage: an admin outside a group mustn't learn it exists.
    groups: list[GroupRef] = []
    if arrangement.owner_id == user.id:
        groups = [
            GroupRef(id=group_id, name=name)
            for group_id, name in (
                await db.execute(
                    select(Group.id, Group.name)
                    .join(ArrangementShare, ArrangementShare.group_id == Group.id)
                    .where(ArrangementShare.arrangement_id == arrangement.id)
                    .order_by(Group.name, Group.id)
                )
            ).all()
        ]
    people: list[Person] = []
    if arrangement.owner_id == user.id:
        people = [
            Person(id=person_id, username=username)
            for person_id, username in (
                await db.execute(
                    select(User.id, User.username)
                    .join(ArrangementUserShare, ArrangementUserShare.user_id == User.id)
                    .where(ArrangementUserShare.arrangement_id == arrangement.id)
                    .order_by(User.username, User.id)
                )
            ).all()
        ]
    return ArrangementDetail(
        **ArrangementRead.model_validate(arrangement).model_dump(),
        parts=[PartRead.model_validate(part) for part in parts],
        tags=list(tags),
        setlists=[SetlistRef(id=setlist_id, name=name) for setlist_id, name in setlists],
        hidden_setlist_count=hidden_setlist_count,
        owner_username=owner_username,
        groups=groups,
        people=people,
    )


@router.get("/{arrangement_id}", response_model=ArrangementDetail)
async def get_arrangement(
    arrangement_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> ArrangementDetail:
    return await _detail(db, await _load_arrangement(db, arrangement_id, user), user)


@router.patch("/{arrangement_id}", response_model=ArrangementDetail)
async def update_arrangement(
    arrangement_id: uuid.UUID, payload: ArrangementUpdate, user: CurrentUser, db: DbSession
) -> ArrangementDetail:
    """Edit metadata and tags. The piece's owner (or an admin) only: whoever
    it's shared with can view it, not change it. Edited fields are marked as
    user-set so later enrichment never overwrites them."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    if not can_manage(arrangement.owner_id, user):
        raise HTTPException(status_code=403, detail="not_arrangement_owner")
    changes = payload.model_dump(exclude_unset=True)
    if "title" in changes and not changes["title"]:
        raise HTTPException(status_code=422, detail="title_required")
    # Tags are rows of their own: set them apart from the columns. None
    # (or leaving them out) keeps the piece's tags as they are.
    tags = changes.pop("tags", None)
    if tags is not None:
        await set_tags(db, arrangement.id, tags, user.id)
    for name, value in changes.items():
        setattr(arrangement, name, value)
    if changes:
        origins = dict(arrangement.field_origins_jsonb or {})
        origins.update({name: "user" for name in changes})
        arrangement.field_origins_jsonb = origins
    await db.commit()
    await db.refresh(arrangement)
    return await _detail(db, arrangement, user)


@router.put("/{arrangement_id}/shares", response_model=ArrangementDetail)
async def set_shares(
    arrangement_id: uuid.UUID, body: ArrangementSharesUpdate, user: CurrentUser, db: DbSession
) -> ArrangementDetail:
    """Set which groups the piece is shared with (the whole set; [] unshares).

    Only its owner may, and only into groups they belong to. No admin
    override: that covers opening pieces, not handing them out (openclef#63).
    A group the owner isn't in is reported as not found."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    if arrangement.owner_id != user.id:
        raise HTTPException(status_code=403, detail="not_arrangement_owner")
    wanted = set(body.group_ids)
    mine = set(
        (
            await db.execute(
                select(GroupMember.group_id)
                .where(GroupMember.user_id == user.id, GroupMember.group_id.in_(wanted))
                # Holds off a concurrent removal from the group until this
                # save lands, so that removal's share cleanup sees it.
                .with_for_update()
            )
        ).scalars()
    )
    if wanted - mine:
        raise HTTPException(status_code=422, detail="group_not_found")
    current = set(
        (
            await db.execute(
                select(ArrangementShare.group_id).where(ArrangementShare.arrangement_id == arrangement.id)
            )
        ).scalars()
    )
    changed = wanted ^ current
    names = (
        dict((await db.execute(select(Group.id, Group.name).where(Group.id.in_(changed)))).all()) if changed else {}
    )
    for group_id in sorted(changed):
        notify(
            db, await group_members(db, group_id),
            NotificationKind.PIECE_SHARED if group_id in wanted else NotificationKind.PIECE_UNSHARED,
            actor=user, arrangement=(arrangement.id, arrangement.title), group=(group_id, names.get(group_id, "")),
        )
    await db.execute(sql_delete(ArrangementShare).where(ArrangementShare.arrangement_id == arrangement.id))
    db.add_all([ArrangementShare(arrangement_id=arrangement.id, group_id=group_id) for group_id in wanted])
    if body.user_ids is not None:
        await _set_people(db, arrangement, set(body.user_ids), user)
    try:
        await db.commit()
    except IntegrityError:
        # Another save of this piece's shares, or a group deleted meanwhile.
        raise HTTPException(status_code=409, detail="shares_changed") from None
    return await _detail(db, arrangement, user)


async def _notify_setlist_owners(
    db: AsyncSession, arrangement: Arrangement, user: User, setlist_ids: set[uuid.UUID]
) -> None:
    """Tell the owners of setlists holding a piece being deleted, if they
    can see the piece (anyone else only ever saw an unavailable entry)."""
    if not setlist_ids:
        return
    rows = (
        await db.execute(
            select(Setlist.id, Setlist.name, User)
            .join(User, User.id == Setlist.owner_id)
            .where(Setlist.id.in_(setlist_ids), Setlist.owner_id != user.id)
            .order_by(Setlist.id)
        )
    ).all()
    for setlist_id, name, owner in rows:
        sees = (
            await db.execute(
                select(Arrangement.id).where(Arrangement.id == arrangement.id, visible_arrangements(owner))
            )
        ).first()
        if sees:
            notify(
                db, [owner.id], NotificationKind.SETLIST_PIECE_DELETED,
                actor=user, arrangement=(arrangement.id, arrangement.title), setlist=(setlist_id, name),
            )


async def _set_people(db: AsyncSession, arrangement: Arrangement, wanted: set[uuid.UUID], user: User) -> None:
    """Make the people a piece is shared with exactly `wanted`."""
    await real_people(db, wanted, arrangement.owner_id)
    current = set(
        (
            await db.execute(
                select(ArrangementUserShare.user_id).where(ArrangementUserShare.arrangement_id == arrangement.id)
            )
        ).scalars()
    )
    gone = current - wanted
    if gone:
        await db.execute(
            sql_delete(ArrangementUserShare).where(
                ArrangementUserShare.arrangement_id == arrangement.id, ArrangementUserShare.user_id.in_(gone)
            )
        )
        notify(db, sorted(gone), NotificationKind.PIECE_UNSHARED, actor=user, arrangement=(arrangement.id, arrangement.title))
    for person in sorted(wanted - current):
        await share_piece_with(db, arrangement, person, user)


@router.get("/{arrangement_id}/access", response_model=AccessInfo)
async def get_access(arrangement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AccessInfo:
    """How the viewer has access: who owns it and the viewer's own routes
    to it (openclef#84). Never who else has access."""
    return await piece_access(db, await _load_arrangement(db, arrangement_id, user), user)


@router.delete("/{arrangement_id}", status_code=204)
async def delete_arrangement(
    arrangement_id: uuid.UUID, user: CurrentUser, db: DbSession, storage: StorageDep
) -> Response:
    """Delete a piece, all its parts and their files. Allowed for its owner
    or an admin. Rows go first; a failed blob delete only orphans.

    Setlist entries for the piece stay, marked deleted with the title it had
    (openclef#64)."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    if not can_manage(arrangement.owner_id, user):
        raise HTTPException(status_code=403, detail="not_arrangement_owner")
    # Locks in the order saves and appends take them, setlist then piece, so
    # a delete racing a save waits instead of deadlocking. First the setlists
    # holding the piece (by id, so two deletes agree on the order).
    holding = select(SetlistItem.setlist_id).where(SetlistItem.arrangement_id == arrangement_id)
    locked = set(
        (
            await db.execute(
                select(Setlist.id).where(Setlist.id.in_(holding)).order_by(Setlist.id).with_for_update()
            )
        ).scalars()
    )
    # Then the piece, so an add can't land between marking its entries and
    # deleting it: the add's foreign-key check waits on this lock, then fails
    # once the row is gone (409 arrangement_not_found), instead of leaving an
    # entry the RESTRICT key would refuse.
    await db.execute(select(Arrangement.id).where(Arrangement.id == arrangement_id).with_for_update())
    await _notify_setlist_owners(db, arrangement, user, locked)
    await mark_entries_deleted(db, [arrangement_id], deleted_by=user.id, locked_setlists=locked)
    keys = [
        key
        for storage_key, part_id, thumb in (
            await db.execute(
                select(Part.storage_key, Part.id, Part.thumbnail_storage_key).where(
                    Part.arrangement_id == arrangement_id
                )
            )
        ).all()
        for key in (storage_key, thumb or thumbnail_key(part_id))
    ]
    # A SQL DELETE, not session.delete(): Arrangement.parts is lazy="raise",
    # and the FKs already cascade parts, tags and enrichment jobs in Postgres.
    await db.execute(sql_delete(Arrangement).where(Arrangement.id == arrangement_id))
    await db.commit()
    await _delete_quietly(storage, *keys)
    return Response(status_code=204)
