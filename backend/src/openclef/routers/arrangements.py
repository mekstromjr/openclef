"""Arrangement uploads and Part management (TRD §5.1).

The HTTP request only validates the PDF, stores it, and writes the rows.
Thumbnail rendering (and, later, enrichment) happens in the worker, so
an upload returns as soon as the file is safely stored.
"""
from __future__ import annotations

import json
import uuid
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from openclef.auth.deps import get_current_user
from openclef.config import get_settings
from openclef.db import get_session
from openclef.models.enrichment import EnrichmentJob
from openclef.models.enums import EnrichmentJobStatus, KeySignature, PartType, Period
from openclef.models.library import Arrangement, ArrangementTag, Part, Tag
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.track import Track, TrackFormat
from openclef.models.user import User
from openclef.routers._deps import get_storage
from openclef.routers.lookup import Lookup, work_proposal
from openclef.routers.tracks import track_read
from openclef.schemas import (
    MusicBrainzApply,
    ArrangementDetail,
    CandidateRead,
    LookupState,
    ArrangementList,
    ArrangementRead,
    ArrangementSummary,
    ArrangementUpdate,
    ArrangementUploadMetadata,
    FacetCount,
    FacetMatch,
    PartRead,
    SetlistRef,
    UploadResponse,
)
from openclef.services.access import (
    can_delete_piece,
    live_tracks,
    visible_arrangements,
    visible_parts,
    visible_setlists,
    visible_tracks,
)
from openclef.services.library_search import FACETS, LibraryFilters, facet_queries, facet_query, order_by
from openclef.services.pdf_meta import InvalidPdfError
from openclef.services.setlist_entries import mark_entries_deleted
from openclef.services.notifications import NotificationKind, notify
from openclef.services import lookups, work_match
from openclef.services.tags import set_tags, tag_suggestions
from openclef.services.uploads import (
    CheckedUpload,
    NotPdfError,
    UploadTooLargeError,
    check_upload,
    score_key,
    store_upload,
)
from openclef.storage import Storage
from openclef.workers.tasks import look_up_piece, make_display_copy, render_thumbnail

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


async def _enqueue_jobs(part_id: uuid.UUID) -> None:
    """Queue the thumbnail and the viewing copy after the Part row is
    committed. A failed enqueue only means none yet: the thumbnail endpoint
    404s cleanly and the viewer gets the original (the backfill command
    queues it again)."""
    for actor, event in ((render_thumbnail, "thumbnail"), (make_display_copy, "display_copy")):
        try:
            await run_in_threadpool(actor.send, str(part_id))
        except Exception as exc:
            log.warning(f"openclef.{event}.enqueue_failed", part_id=str(part_id), error=str(exc))


async def _enqueue_lookup(job_id: uuid.UUID) -> None:
    """Queue a background lookup after its job row is committed. A failed
    enqueue leaves the job pending; the piece page stops showing it as
    under way after a day, and Find details still works."""
    try:
        await run_in_threadpool(look_up_piece.send, str(job_id))
    except Exception as exc:
        log.warning("openclef.lookup.enqueue_failed", job_id=str(job_id), error=str(exc))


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
    suggested: bool = False,
) -> LibraryFilters:
    """The library's search and filters, shared by the listing and the
    filter search. Repeated `instrument` and `tag` mean "has all of these",
    repeated `composer` "by any of these".

    The library is shared (openclef#85): everyone sees every piece.
    `scope=mine` lists only the pieces the viewer added ("Added by me").
    `suggested=true` lists pieces with a MusicBrainz suggestion waiting
    (openclef#42)."""
    visible = visible_arrangements(user)
    if scope == "mine":
        visible = and_(visible, Arrangement.added_by == user.id)
    return LibraryFilters(
        visible=visible,
        q=q, instrument=instrument, composer=composer, key=key,
        period=period, difficulty=difficulty, tag=tag, suggested=suggested,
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
            .outerjoin(User, User.id == Arrangement.added_by)
            .where(where)
            .order_by(*order_by(filters, sort))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).all()

    parts_by_arrangement: dict[uuid.UUID, list[tuple]] = {}
    listen: dict[uuid.UUID, tuple[uuid.UUID, bool]] = {}
    if rows:
        part_rows = await db.execute(
            select(Part.arrangement_id, Part.id, Part.thumbnail_storage_key)
            .where(Part.arrangement_id.in_([row.id for row, _ in rows]), Part.deleted_at.is_(None))
            .order_by(Part.created_at, Part.id)
        )
        for arrangement_id, part_id, thumb in part_rows:
            parts_by_arrangement.setdefault(arrangement_id, []).append((part_id, thumb))
        # The card's play button (openclef#95): the first recording, else the
        # first MIDI track. The listing has no user in scope; the pieces are
        # already the visible ones.
        for arrangement_id, track_id, track_format in await db.execute(
            select(Track.arrangement_id, Track.id, Track.format)
            .where(Track.arrangement_id.in_([row.id for row, _ in rows]), live_tracks())
            .order_by(Track.format == TrackFormat.MIDI.value, Track.created_at, Track.id)
        ):
            listen.setdefault(arrangement_id, (track_id, track_format == TrackFormat.MIDI.value))

    items = []
    for row, added_by_username in rows:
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
                listen_track_id=listen[row.id][0] if row.id in listen else None,
                listen_track_midi=listen[row.id][1] if row.id in listen else False,
                added_by=row.added_by, added_by_username=added_by_username,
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


_NOT_TYPED = {"musicbrainz_work_id", "external_links_jsonb"}


def _origin_hints(raw: str | None) -> list[str]:
    """Field names from the upload's `origins` hint; anything malformed is
    ignored (it only labels where a value came from)."""
    if not raw:
        return []
    try:
        names = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(names, list):
        return []
    return [n for n in names if isinstance(n, str) and n in work_match.FILLABLE]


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
    origins: Annotated[str | None, Form()] = None,
    batch: Annotated[uuid.UUID | None, Form()] = None,
) -> UploadResponse:
    """Create an Arrangement with its first Part from one PDF.

    `metadata` is a JSON object of Arrangement fields; anything the user
    sets wins over what the PDF declares.
    `origins` is a JSON list of metadata fields whose values came from a
    MusicBrainz lookup. With `enrich`, the worker looks the piece up on
    MusicBrainz afterwards and keeps what it finds as a suggestion; uploads
    sharing a `batch` id are reported in one notification (openclef#42).
    """
    origins_hint = origins
    try:
        meta = ArrangementUploadMetadata.model_validate_json(metadata or "{}")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from None
    checked = await _checked(file)

    fields = meta.model_dump(exclude_unset=True)
    # Tags are rows of their own, not an Arrangement column.
    tags = fields.pop("tags", [])
    # The work id and its links aren't values anyone fills in by hand.
    origins = {name: "user" for name in fields if name not in _NOT_TYPED}
    # The dialog says which values it took from a MusicBrainz lookup
    # (openclef#42), so a later lookup may still replace them.
    for name in _origin_hints(origins_hint):
        if name in fields:
            origins[name] = "musicbrainz"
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
        added_by=user.id,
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
    # Only when asked: the old per-user default has no switch any more, so
    # a stored "on" must not start lookups nobody asked for.
    if enrich:
        # EnrichmentJob has no ORM relationship to Arrangement, so the unit
        # of work can't order the inserts by itself: flush the parent first.
        await db.flush()
        enrichment_job = EnrichmentJob(
            arrangement_id=arrangement_id,
            status=EnrichmentJobStatus.PENDING,
            batch_id=batch,
            requested_by=user.id,
        )
        db.add(enrichment_job)
    try:
        await db.commit()
    except Exception:
        await _delete_quietly(storage, key)
        raise

    await _enqueue_jobs(part_id)
    if enrichment_job is not None:
        await _enqueue_lookup(enrichment_job.id)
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
    Any member may: the library is shared (openclef#85)."""
    await _load_arrangement(db, arrangement_id, user)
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
    await _enqueue_jobs(part_id)
    await db.refresh(part)
    return PartRead.model_validate(part)


@router.delete("/{arrangement_id}/parts/{part_id}", status_code=204)
async def delete_part(
    arrangement_id: uuid.UUID,
    part_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
) -> Response:
    """Remove a Part. Any member may, as with adding one (openclef#85).

    It's hidden, not erased: anyone may restore it from Recently deleted,
    with its notes and page flow, until the worker purges it
    `deleted_retention_days` later (services.recovery). Setlist entries that
    chose it play the piece's first part meanwhile."""
    await _load_arrangement(db, arrangement_id, user)
    part = (
        await db.execute(
            select(Part)
            .where(Part.id == part_id, Part.arrangement_id == arrangement_id, Part.deleted_at.is_(None))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if part is None:
        raise HTTPException(status_code=404, detail="part_not_found")
    part.deleted_at = func.now()
    part.deleted_by = user.id
    await db.commit()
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


def _lookup_state(job: EnrichmentJob | None) -> LookupState | None:
    if job is None:
        return None
    return LookupState(
        job_id=job.id,
        status=job.status.value,
        candidates=[CandidateRead(**c) for c in job.candidates_jsonb or []],
        best=job.best_candidate_id,
    )


async def _detail(db: AsyncSession, arrangement: Arrangement, user: User) -> ArrangementDetail:
    parts = (
        await db.execute(
            select(Part)
            .where(Part.arrangement_id == arrangement.id, visible_parts(user))
            .order_by(Part.created_at, Part.id)
        )
    ).scalars().all()
    tracks = (
        await db.execute(
            select(Track)
            .where(Track.arrangement_id == arrangement.id, visible_tracks(user))
            .order_by(Track.created_at, Track.id)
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
    # Only someone who can delete needs the hidden count (for the delete
    # confirmation). Anyone else would learn about others' private setlists.
    hidden_setlist_count = 0
    if can_delete_piece(user):
        holding_total = (
            await db.execute(
                select(func.count()).select_from(Setlist).where(holding, Setlist.deleted_at.is_(None))
            )
        ).scalar_one()
        hidden_setlist_count = holding_total - len(setlists)
    added_by_username = (
        (await db.execute(select(User.username).where(User.id == arrangement.added_by))).scalar_one_or_none()
        if arrangement.added_by
        else None
    )
    return ArrangementDetail(
        **ArrangementRead.model_validate(arrangement).model_dump(),
        parts=[PartRead.model_validate(part) for part in parts],
        tracks=[track_read(track) for track in tracks],
        tags=list(tags),
        setlists=[SetlistRef(id=setlist_id, name=name) for setlist_id, name in setlists],
        hidden_setlist_count=hidden_setlist_count,
        added_by_username=added_by_username,
        lookup=_lookup_state(await lookups.latest(db, arrangement.id)),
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
    """Edit metadata and tags. Any member may: the library is shared
    (openclef#85). Edited fields are marked as user-set so later enrichment
    never overwrites them."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    changes = payload.model_dump(exclude_unset=True)
    if "title" in changes and not changes["title"]:
        raise HTTPException(status_code=422, detail="title_required")
    # Null means "no value" only where the column allows it. A list such
    # as `composer` is cleared with [], never null (openclef#100).
    columns = Arrangement.__table__.columns
    not_nullable = sorted(
        name for name, value in changes.items()
        if value is None and name in columns and not columns[name].nullable
    )
    if not_nullable:
        raise HTTPException(status_code=422, detail=f"{not_nullable[0]}_cannot_be_null")
    # Tags are rows of their own: set them apart from the columns. None
    # (or leaving them out) keeps the piece's tags as they are.
    tags = changes.pop("tags", None)
    if tags is not None:
        await set_tags(db, arrangement.id, tags, user.id)
    # Only a value that actually changed becomes "user": the edit form
    # sends every field, and an untouched one must stay fillable by a
    # lookup (openclef#42).
    changed = [name for name, value in changes.items() if getattr(arrangement, name) != value]
    for name, value in changes.items():
        setattr(arrangement, name, value)
    if changed:
        origins = dict(arrangement.field_origins_jsonb or {})
        origins.update({name: "user" for name in changed})
        arrangement.field_origins_jsonb = origins
    await db.commit()
    await db.refresh(arrangement)
    return await _detail(db, arrangement, user)


async def _notify_setlist_owners(
    db: AsyncSession, arrangement: Arrangement, user: User, setlist_ids: set[uuid.UUID]
) -> None:
    """Tell the owners of setlists holding a piece being deleted."""
    if not setlist_ids:
        return
    rows = (
        await db.execute(
            select(Setlist.id, Setlist.name, Setlist.owner_id)
            # A deleted setlist's entry is still marked (it may come back),
            # but its owner isn't told about something they can't see.
            .where(Setlist.id.in_(setlist_ids), Setlist.owner_id != user.id, Setlist.deleted_at.is_(None))
            .order_by(Setlist.id)
        )
    ).all()
    for setlist_id, name, owner_id in rows:
        notify(
            db, [owner_id], NotificationKind.SETLIST_PIECE_DELETED,
            actor=user, arrangement=(arrangement.id, arrangement.title), setlist=(setlist_id, name),
        )


def _empty(value: object) -> bool:
    return value is None or value == "" or value == []


@router.post("/{arrangement_id}/musicbrainz", response_model=ArrangementDetail)
async def apply_musicbrainz(
    arrangement_id: uuid.UUID,
    payload: MusicBrainzApply,
    user: CurrentUser,
    db: DbSession,
    musicbrainz: Lookup,
) -> ArrangementDetail:
    """Fill a piece from a MusicBrainz work (openclef#42). Any member may,
    as with editing. Only the named fields change, and only where the
    piece has nothing or a value nobody typed: a field marked "user" with
    a value is never overwritten. The work's id and links are always kept."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    found = await work_proposal(musicbrainz, payload.work_id)
    origins = dict(arrangement.field_origins_jsonb or {})
    for name in payload.fields:
        # The proposal only ever holds fields a lookup may fill.
        if name not in found.fields:
            continue
        current = getattr(arrangement, name)
        if origins.get(name) == "user" and not _empty(current):
            continue
        value = found.fields[name]
        if name == "key_signature":
            value = KeySignature(value)
        setattr(arrangement, name, value)
        origins[name] = "musicbrainz"
    arrangement.field_origins_jsonb = origins
    arrangement.musicbrainz_work_id = uuid.UUID(found.work_id)
    arrangement.external_links_jsonb = work_match.merge_links(arrangement.external_links_jsonb, found.links)
    # Whichever work was chosen, a waiting suggestion is answered.
    await lookups.settle(db, arrangement.id, chosen=found.work_id)
    await db.commit()
    await db.refresh(arrangement)
    return await _detail(db, arrangement, user)


@router.post("/{arrangement_id}/lookup/dismiss", status_code=204)
async def dismiss_lookup(arrangement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """Put away the piece's MusicBrainz suggestion, keeping its details as
    they are (openclef#42). Any member may, as with editing. Nothing waiting
    is not an error."""
    await _load_arrangement(db, arrangement_id, user)
    await lookups.settle(db, arrangement_id)
    await db.commit()
    return Response(status_code=204)


@router.delete("/{arrangement_id}", status_code=204)
async def delete_arrangement(arrangement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """Delete a piece. Admins only: it's gone for everyone (openclef#85).

    The piece is hidden, not erased: it keeps its parts, files, tags and
    notes until the worker purges it `deleted_retention_days` later, and any
    member can restore it from Recently deleted until then (openclef#45). Setlist entries for it
    show as deleted with the title it had (openclef#64), and come back if
    it is restored."""
    arrangement = await _load_arrangement(db, arrangement_id, user)
    if not can_delete_piece(user):
        raise HTTPException(status_code=403, detail="admin_required")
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
    # hiding it: the add waits on this lock, then finds the piece hidden
    # (409 arrangement_not_found) instead of adding an entry to it.
    still_there = (
        await db.execute(
            select(Arrangement.id)
            .where(Arrangement.id == arrangement_id, Arrangement.deleted_at.is_(None))
            .with_for_update()
        )
    ).first()
    if still_there is None:  # another admin deleted it while we waited
        raise HTTPException(status_code=404, detail="arrangement_not_found")
    await _notify_setlist_owners(db, arrangement, user, locked)
    await mark_entries_deleted(db, [arrangement_id], deleted_by=user.id, locked_setlists=locked)
    await db.execute(
        update(Arrangement)
        .where(Arrangement.id == arrangement_id)
        .values(deleted_at=func.now(), deleted_by=user.id)
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return Response(status_code=204)
