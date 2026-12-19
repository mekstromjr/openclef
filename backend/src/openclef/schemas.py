"""Pydantic v2 request/response schemas for the openclef Phase 1 API.

Per-entity Read / Create / Update where applicable. Read schemas use
`from_attributes=True` so they convert directly from ORM rows. Create
and Update schemas use `extra="forbid"` + `strict=True` so unknown or
loosely-typed fields fail loudly at the boundary.

Schema split convention: all schemas live in this single module for
Phase 1 since the surface is small (~20 classes). When the file grows
past ~400 lines, split per-entity to mirror the models/ layout.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    StringConstraints,
    Tag,
    field_validator,
)

from openclef.models.enums import (
    EditionType,
    AnnotationVisibility,
    EnrichmentJobStatus,
    KeySignature,
    PartType,
    Period,
    SharePermission,
    Theme,
    UserRole,
)


_READ_CONFIG = ConfigDict(from_attributes=True)
_WRITE_CONFIG = ConfigDict(extra="forbid", strict=True)

# Request bodies arrive as JSON, where ids, timestamps and enum values are
# strings, and FastAPI validates the parsed body as Python data, where strict
# mode refuses those strings. These fields opt out of it; everything else
# stays strict (no "1" for 1, no 1 for "1"). tests/test_schemas.py checks
# that every such field in a strict model is marked.
_LAX = Field(strict=False)
_JsonUuid = Annotated[uuid.UUID, _LAX]
_JsonDatetime = Annotated[datetime, _LAX]


# --- User -------------------------------------------------------------


class UserRead(BaseModel):
    model_config = _READ_CONFIG

    id: uuid.UUID
    username: str
    email: str | None
    role: UserRole
    created_at: datetime
    updated_at: datetime
    # The SSO subject itself stays server-side; the UI only needs to know.
    sso_linked: bool = False
    has_password: bool = True


class UserCreate(BaseModel):
    model_config = _WRITE_CONFIG

    username: str = Field(min_length=1, max_length=64)
    email: str | None = None
    password_hash: str | None = None  # populated by auth code, not API clients
    oidc_sub: str | None = None
    role: Annotated[UserRole, _LAX] = UserRole.USER


class UserUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    email: str | None = None
    role: Annotated[UserRole, _LAX] | None = None


# --- UserSettings -----------------------------------------------------


class UserSettingsRead(BaseModel):
    model_config = _READ_CONFIG

    user_id: uuid.UUID
    theme: Theme
    enrichment_default_enabled: bool
    enrichment_providers_jsonb: list[dict[str, Any]]
    preferences_jsonb: dict[str, Any]


class UserSettingsUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    theme: Annotated[Theme, _LAX] | None = None
    enrichment_default_enabled: bool | None = None
    enrichment_providers_jsonb: list[dict[str, Any]] | None = None
    preferences_jsonb: dict[str, Any] | None = None


# --- Arrangement ------------------------------------------------------


class ArrangementRead(BaseModel):
    model_config = _READ_CONFIG

    id: uuid.UUID
    title: str
    subtitle: str | None
    alternative_titles: list[str]
    composer: list[str]
    arranger: list[str]
    lyricist: list[str]
    instrumentation: list[str]
    key_signature: KeySignature | None
    opus_catalog_number: str | None
    period: Period | None
    difficulty: int | None
    edition_type: EditionType | None
    publisher: str | None
    publication_year: int | None
    composition_year: int | None
    language: list[str]
    duration_minutes: int | None
    notes: str | None
    description: str | None
    external_links_jsonb: list[dict[str, Any]] | None
    musicbrainz_work_id: uuid.UUID | None
    movements: list[dict[str, Any]] | None
    # Where each field's value came from: "user", "pdf", "filename" or
    # "musicbrainz" (openclef#42). A lookup never overwrites "user".
    field_origins: Annotated[dict[str, str], BeforeValidator(lambda v: v or {})] = Field(
        default_factory=dict, validation_alias=AliasChoices("field_origins_jsonb", "field_origins")
    )
    # Who added it, for reference only (openclef#85); null once that account
    # is deleted.
    added_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


# A tag as typed: trimmed, 1-64 characters (the limit of TagCreate).
TagName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class ArrangementCreate(BaseModel):
    model_config = _WRITE_CONFIG

    title: str = Field(min_length=1)
    subtitle: str | None = None
    alternative_titles: list[str] = Field(default_factory=list)
    composer: list[str] = Field(default_factory=list)
    arranger: list[str] = Field(default_factory=list)
    lyricist: list[str] = Field(default_factory=list)
    instrumentation: list[str] = Field(default_factory=list)
    key_signature: Annotated[KeySignature, _LAX] | None = None
    opus_catalog_number: str | None = None
    period: Annotated[Period, _LAX] | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    edition_type: Annotated[EditionType, _LAX] | None = None
    publisher: str | None = None
    publication_year: int | None = None
    composition_year: int | None = None
    language: list[str] = Field(default_factory=list)
    duration_minutes: int | None = None
    notes: str | None = None
    description: str | None = None
    external_links_jsonb: list[dict[str, Any]] | None = None
    musicbrainz_work_id: _JsonUuid | None = None
    movements: list[dict[str, Any]] | None = None


class ArrangementUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    title: str | None = Field(default=None, min_length=1)
    subtitle: str | None = None
    # The piece's whole tag list (openclef#77); [] removes them all.
    tags: list[TagName] | None = None
    alternative_titles: list[str] | None = None
    composer: list[str] | None = None
    arranger: list[str] | None = None
    lyricist: list[str] | None = None
    instrumentation: list[str] | None = None
    key_signature: Annotated[KeySignature, _LAX] | None = None
    opus_catalog_number: str | None = None
    period: Annotated[Period, _LAX] | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    edition_type: Annotated[EditionType, _LAX] | None = None
    publisher: str | None = None
    publication_year: int | None = None
    composition_year: int | None = None
    language: list[str] | None = None
    duration_minutes: int | None = None
    notes: str | None = None
    description: str | None = None
    external_links_jsonb: list[dict[str, Any]] | None = None
    musicbrainz_work_id: _JsonUuid | None = None
    movements: list[dict[str, Any]] | None = None


# --- Part -------------------------------------------------------------


class PartRead(BaseModel):
    model_config = _READ_CONFIG

    id: uuid.UUID
    arrangement_id: uuid.UUID
    part_type: PartType
    label: str
    instrument: str | None
    page_count: int
    file_size_bytes: int
    storage_key: str
    thumbnail_storage_key: str | None
    file_hash_sha256: str | None
    # Null once the account that uploaded it is deleted (openclef#85).
    uploaded_by: uuid.UUID | None
    created_at: datetime


class TrackRead(BaseModel):
    """A practice track (openclef#95). `media_type` is what the file is,
    as the server read it from the bytes."""

    model_config = _READ_CONFIG

    id: uuid.UUID
    arrangement_id: uuid.UUID
    part_id: uuid.UUID | None
    label: str
    format: str
    media_type: str
    file_size_bytes: int
    duration_ms: int | None
    uploaded_by: uuid.UUID | None
    created_at: datetime


class TrackUpdate(BaseModel):
    """Rename a track, or pin it to another part of its piece (null = the
    whole piece). Only the fields sent change."""

    model_config = _WRITE_CONFIG

    label: str | None = Field(default=None, min_length=1, max_length=200)
    # JSON carries the id as a string.
    part_id: _JsonUuid | None = None


class PartCreate(BaseModel):
    model_config = _WRITE_CONFIG

    arrangement_id: _JsonUuid
    part_type: Annotated[PartType, _LAX]
    label: str = Field(min_length=1)
    instrument: str | None = None
    page_count: int = Field(ge=1)
    file_size_bytes: int = Field(ge=0)
    storage_key: str
    thumbnail_storage_key: str | None = None
    file_hash_sha256: str | None = None


class ArrangementUploadMetadata(ArrangementCreate):
    """The `metadata` form field of an upload. Same fields as
    ArrangementCreate, but `title` may be omitted: it then falls back to
    the PDF's embedded Title, then to the file name."""

    title: str | None = Field(default=None, min_length=1)
    tags: list[TagName] = Field(default_factory=list)


class MusicBrainzApply(BaseModel):
    """Fill a piece from a MusicBrainz work (openclef#42). The server reads
    the values itself; the client only names the fields it wants."""

    model_config = _WRITE_CONFIG

    work_id: _JsonUuid
    fields: list[str] = Field(default_factory=list, max_length=20)


class UploadResponse(BaseModel):
    arrangement: ArrangementRead
    part: PartRead
    enrichment_job_id: uuid.UUID | None = None


class CandidateRead(BaseModel):
    """A MusicBrainz work offered for a piece (openclef#42)."""

    id: str
    title: str
    disambiguation: str
    type: str | None
    composer: list[str]
    arranger: list[str]
    lyricist: list[str]
    catalogue: list[str]
    passes: bool


class LookupState(BaseModel):
    """A background MusicBrainz lookup the piece page shows: under way
    (`pending`/`running`), or done with works to suggest (`succeeded`)."""

    job_id: uuid.UUID
    status: str
    candidates: list[CandidateRead] = []
    # The one work that passed the strict check, if any.
    best: str | None = None


class ArrangementDetail(ArrangementRead):
    """One arrangement with its parts (upload order) and tag names."""

    parts: list[PartRead]
    # Practice tracks, oldest first (openclef#95).
    tracks: list[TrackRead] = []
    tags: list[str]
    # Setlists this piece is on. Deleting it leaves a "deleted" entry there.
    setlists: list["SetlistRef"] = []
    # Setlists the viewer can't see that still hold the piece, so the delete
    # confirmation can count them. A count only: names would leak (openclef#62).
    hidden_setlist_count: int = 0
    added_by_username: str | None = None
    lookup: LookupState | None = None


class ArrangementSummary(BaseModel):
    """One library card: the searchable fields plus what the card shows."""

    id: uuid.UUID
    title: str
    subtitle: str | None
    composer: list[str]
    arranger: list[str]
    instrumentation: list[str]
    key_signature: KeySignature | None
    period: Period | None
    difficulty: int | None
    created_at: datetime
    part_count: int
    # First-uploaded part: its PDF opens from the card, its thumbnail is the cover.
    cover_part_id: uuid.UUID | None
    cover_thumbnail_ready: bool
    # The card's play button (openclef#95): the first recording, else the
    # first MIDI track; null when the piece has none. `listen_track_midi`
    # says which player the browser needs.
    listen_track_id: uuid.UUID | None = None
    listen_track_midi: bool = False
    added_by: uuid.UUID | None = None
    added_by_username: str | None = None


class FacetCount(BaseModel):
    value: str
    count: int


class FacetMatch(FacetCount):
    """A filter value found by the filter panel's search box (openclef#78)."""

    facet: str


class ArrangementList(BaseModel):
    items: list[ArrangementSummary]
    total: int
    page: int
    page_size: int
    # Each facet is counted with every OTHER active filter applied, so the
    # sidebar still shows the alternatives to a value already selected.
    facets: dict[str, list[FacetCount]]


# --- Tag --------------------------------------------------------------


class TagRead(BaseModel):
    model_config = _READ_CONFIG

    id: uuid.UUID
    name: str


class TagCreate(BaseModel):
    model_config = _WRITE_CONFIG

    name: str = Field(min_length=1, max_length=64)


# --- Annotation -------------------------------------------------------
#
# A layer is one user's markings on one page of a part, private or
# general (openclef#59). Strokes are stored in page units: PDF points at
# scale 1, the page's own coordinates, so they land in the same place at
# any screen size. Points are a flat [x0, y0, x1, y1, ...] list.

# The largest page PDF allows is 14 400 units on a side (200 inches,
# ISO 32000-1 annex C), so no point on a page lies outside it.
ANNOTATION_MAX_COORDINATE = 14_400.0
# An Apple Pencil reports up to 240 points a second. 4 800 points is 20
# seconds of unbroken drawing, far longer than any one stroke of a
# fingering or a slur; the client also thins points out before saving.
ANNOTATION_MAX_POINTS_PER_STROKE = 4_800
# A bound so one page can't hold an unbounded amount of data. Measured
# against a generated, densely marked page (scripted strokes, not drawn by
# hand): a fingering over all 192 notes of a twelve-system page, 48 slurs
# and 6 highlights came to 246 strokes, at most 16 points each after the
# client thins them, 37 KB. This is about 8x that.
ANNOTATION_MAX_STROKES_PER_LAYER = 2_000
ANNOTATION_MAX_WIDTH = 100.0
# Revisions are history, kept so earlier versions of a page can be
# recovered (undo in the app is in memory, per session). Older ones are
# deleted on save so history can't grow without bound.
ANNOTATION_REVISIONS_KEPT = 50

AnnotationTool = Literal["pen", "highlighter"]
AnnotationColor = Literal["black", "red", "blue", "green", "yellow", "pink"]


class Stroke(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: AnnotationTool
    color: AnnotationColor
    width: float = Field(gt=0, le=ANNOTATION_MAX_WIDTH)
    points: list[float] = Field(min_length=2, max_length=ANNOTATION_MAX_POINTS_PER_STROKE * 2)

    @field_validator("points")
    @classmethod
    def _on_the_page(cls, points: list[float]) -> list[float]:
        if len(points) % 2:
            raise ValueError("points must be x, y pairs")
        if any(not (0.0 <= value <= ANNOTATION_MAX_COORDINATE) for value in points):
            raise ValueError("point outside the page")
        return points


class AnnotationLayerWrite(BaseModel):
    """Replace one layer's strokes. `parent_revision_id` is the revision
    the client loaded (null for a page it has never saved): if the layer
    has moved on since, the save is refused with 409."""

    model_config = ConfigDict(extra="forbid")

    parent_revision_id: uuid.UUID | None
    strokes: list[Stroke] = Field(max_length=ANNOTATION_MAX_STROKES_PER_LAYER)


class AnnotationLayerRead(BaseModel):
    id: uuid.UUID
    page_number: int
    visibility: AnnotationVisibility
    author_id: uuid.UUID
    author_username: str
    # The current user's own layer, which they can change.
    mine: bool
    revision_id: uuid.UUID | None
    strokes: list[Stroke]
    updated_at: datetime


# --- Setlist ----------------------------------------------------------


SETLIST_MAX_ITEMS = 200


class SetlistCreate(BaseModel):
    model_config = _WRITE_CONFIG

    name: str = Field(min_length=1, max_length=200)


class SetlistUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    name: str = Field(min_length=1, max_length=200)
    # Optimistic concurrency: the `updated_at` the client loaded. A stale
    # value gets 409 instead of overwriting someone else's edit.
    expected_updated_at: _JsonDatetime | None = None


class SetlistItemWrite(BaseModel):
    """A piece to add (append, or a new entry in a saved order)."""

    model_config = _WRITE_CONFIG

    arrangement_id: _JsonUuid
    # None opens the arrangement's cover (first-uploaded) part.
    part_id: _JsonUuid | None = None


class SetlistItemKeep(BaseModel):
    """An entry already on the setlist, by id. It keeps its piece and who
    added it; only the part can change, and only on an entry the editor can
    see. Leave `part_id` out to keep the part as it is."""

    model_config = _WRITE_CONFIG

    id: _JsonUuid
    part_id: _JsonUuid | None = None


def _entry_kind(value: Any) -> str:
    # By shape, not by trying each model: a plain union would validate both
    # in strict mode first, which refuses the JSON-string ids.
    return "keep" if isinstance(value, dict) and "id" in value else "new"


SetlistEntryWrite = Annotated[
    Annotated[SetlistItemKeep, Tag("keep")] | Annotated[SetlistItemWrite, Tag("new")],
    Discriminator(_entry_kind),
]


class SetlistItemsReplace(BaseModel):
    """The whole running order, first to last. Saving replaces it: entries
    left out are removed. Named `entries` (it was `items` before
    openclef#64) so a page still sending the old shape gets a 422 instead
    of re-adding every piece as new."""

    model_config = _WRITE_CONFIG

    entries: list[SetlistEntryWrite] = Field(max_length=SETLIST_MAX_ITEMS)
    expected_updated_at: _JsonDatetime | None = None


class SetlistEntry(BaseModel):
    """One position in a setlist, with what the editor and player show.

    `available` is false only for a piece that was deleted: `removed` is
    "deleted", `removed_by` who deleted it, with the title it had. (The
    library is shared, so every other entry opens, openclef#85.)"""

    id: uuid.UUID
    position: int
    # Added by the viewer: a contributor may remove only these.
    yours: bool = False
    available: bool = True
    removed: Literal["deleted"] | None = None
    removed_by: str | None = None
    arrangement_id: uuid.UUID | None = None
    title: str | None = None
    subtitle: str | None = None
    composer: list[str] = Field(default_factory=list)
    # What was chosen (None = cover), and the part that will actually open.
    part_id: uuid.UUID | None = None
    effective_part_id: uuid.UUID | None = None
    part_label: str | None = None
    page_count: int | None = None
    # Size of the file the viewer gets, so a device holding an older copy
    # (the original, before a lighter one was made) knows to fetch again.
    view_bytes: int | None = None
    # False while the worker hasn't decided the viewing copy yet, or when it
    # left oversized images at full size: the file may be too heavy to draw
    # ahead (openclef#90, #91).
    view_ready: bool = True
    thumbnail_ready: bool = False


class SetlistSummary(BaseModel):
    id: uuid.UUID
    name: str
    owner_id: uuid.UUID
    owner_username: str
    item_count: int
    created_at: datetime
    updated_at: datetime
    # Add pieces and reorder: the owner, an admin, or a contribute share.
    can_edit: bool
    # Rename and delete: the owner or an admin. Sharing is the owner's alone.
    can_manage: bool = False
    # Shared with anyone (a setlist share; partners don't count). On a
    # shared setlist everyone adds only pieces they own (openclef#64).
    shared: bool = False


class SetlistDetail(SetlistSummary):
    items: list[SetlistEntry]


class SetlistShareCreate(BaseModel):
    """Share a setlist with one person or one group you're in."""

    model_config = _WRITE_CONFIG

    user_id: _JsonUuid | None = None
    group_id: _JsonUuid | None = None
    permission: Annotated[SharePermission, _LAX]


class SetlistShareUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    permission: Annotated[SharePermission, _LAX]


class SetlistShareRead(BaseModel):
    id: uuid.UUID
    user: "Person | None" = None
    group: "GroupRef | None" = None
    permission: SharePermission


class HeldBackPiece(BaseModel):
    arrangement_id: uuid.UUID
    title: str


class SetlistShareCheck(BaseModel):
    """The dry run before sharing: pieces on the setlist that its audience
    won't get, because whoever added them doesn't own them. Pieces the
    owner can't see themselves are only counted."""

    held_back: list[HeldBackPiece]
    hidden_count: int = 0


class SetlistRef(BaseModel):
    id: uuid.UUID
    name: str


# --- EnrichmentJob ----------------------------------------------------


class EnrichmentJobRead(BaseModel):
    model_config = _READ_CONFIG

    id: uuid.UUID
    arrangement_id: uuid.UUID
    status: EnrichmentJobStatus
    candidates_jsonb: list[dict[str, Any]] | None
    selected_candidate_id: str | None
    error_message: str | None
    attempts: int
    created_at: datetime
    completed_at: datetime | None


# --- Sharing: people and partners (openclef#62) -------------------------


class Person(BaseModel):
    """Another account, as anyone signed in may see it: no email or role."""

    id: uuid.UUID
    username: str


# --- Sharing: groups (openclef#63) -------------------------------------

GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class GroupRef(BaseModel):
    id: uuid.UUID
    name: str


class GroupRead(GroupRef):
    """A group as its members see it. Non-members never get one."""

    owner: Person
    # Everyone in the group, the owner included, by username.
    members: list[Person]


class GroupCreate(BaseModel):
    model_config = _WRITE_CONFIG

    name: GroupName


class GroupUpdate(BaseModel):
    model_config = _WRITE_CONFIG

    name: GroupName


class GroupMemberCreate(BaseModel):
    model_config = _WRITE_CONFIG

    user_id: _JsonUuid


# ArrangementDetail refers to SetlistRef, defined later in this module.
ArrangementDetail.model_rebuild()


# --- Deleting an account (openclef#65) ----------------------------------


class DeletionSetlist(BaseModel):
    """A setlist shared with someone: it moves to a new owner. Setlists
    nobody else holds go with the account."""

    id: uuid.UUID
    name: str
    suggested_owner: Person


class DeletionGroup(BaseModel):
    """A group with other members. It moves to one of them."""

    id: uuid.UUID
    name: str
    members: list[Person]
    suggested_owner: Person


class DeletionCounts(BaseModel):
    """What nobody else holds, so goes with the account. `arrangements` is
    always 0: pieces stay in the shared library (openclef#85)."""

    arrangements: int = 0
    setlists: int
    groups: int


class DeletionPlan(BaseModel):
    user: Person
    setlists: list[DeletionSetlist]
    groups: list[DeletionGroup]
    deleted: DeletionCounts
    # How many pieces the account added: they stay, with no "added by".
    pieces_kept: int = 0


class UserDeletion(BaseModel):
    """New owners chosen in the delete dialog, item id to user id. Anything
    left out that someone else holds goes to its suggested owner.
    `arrangements` is accepted and ignored (dialogs from before
    openclef#85 still send it)."""

    model_config = _WRITE_CONFIG

    arrangements: dict[_JsonUuid, _JsonUuid] = Field(default_factory=dict)
    setlists: dict[_JsonUuid, _JsonUuid] = Field(default_factory=dict)
    groups: dict[_JsonUuid, _JsonUuid] = Field(default_factory=dict)


# --- Notifications (openclef#83) --------------------------------------


class NamedRef(BaseModel):
    """An item a notification is about, with its name when it was written.
    `id` is null once the item is gone."""

    id: uuid.UUID | None
    name: str


class NotificationRead(BaseModel):
    id: uuid.UUID
    kind: str
    created_at: datetime
    read: bool
    actor_id: uuid.UUID | None
    actor_name: str | None
    arrangement: NamedRef | None
    setlist: NamedRef | None
    group: NamedRef | None
    data: dict[str, Any] | None

    @classmethod
    def from_row(cls, row: Any) -> "NotificationRead":
        def ref(item_id: uuid.UUID | None, name: str | None) -> NamedRef | None:
            return NamedRef(id=item_id, name=name) if name is not None else None

        return cls(
            id=row.id,
            kind=row.kind,
            created_at=row.created_at,
            read=row.read_at is not None,
            actor_id=row.actor_id,
            actor_name=row.actor_name,
            arrangement=ref(row.arrangement_id, row.arrangement_name),
            setlist=ref(row.setlist_id, row.setlist_name),
            group=ref(row.group_id, row.group_name),
            data=row.data,
        )


class NotificationList(BaseModel):
    items: list[NotificationRead]
    unread: int
    total: int


class UnreadCount(BaseModel):
    unread: int


class NotificationsRead(BaseModel):
    model_config = _WRITE_CONFIG

    ids: list[_JsonUuid] = Field(max_length=100)


# --- How you have access, and share requests (openclef#84) -------------


class AccessReason(BaseModel):
    """One way the viewer reaches a setlist: `owner`, `direct`, or `group`
    (named). `permission` for shares."""

    kind: Literal["owner", "group", "direct"]
    id: uuid.UUID | None = None
    name: str | None = None
    permission: SharePermission | None = None


class AccessInfo(BaseModel):
    owner: "Person"
    reasons: list[AccessReason]


class ShareRequestCreate(BaseModel):
    """Ask a setlist's owner to share it with one person."""

    model_config = _WRITE_CONFIG

    setlist_id: _JsonUuid
    user_id: _JsonUuid


class ShareRequestRead(BaseModel):
    id: uuid.UUID
    requester: "Person"
    target: "Person"
    created_at: datetime


class ShareRequestApprove(BaseModel):
    model_config = _WRITE_CONFIG

    # Setlists only: what the person gets.
    permission: Annotated[SharePermission, _LAX] = SharePermission.VIEW


# --- Page flows (openclef#86) ---------------------------------------------

# A page range, 1-based and inclusive: [first, last].
PageRange = Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=2, max_length=2)]


class PartFlowWrite(BaseModel):
    """Your play order for a part, as page ranges. [] goes back to page
    order. Up to 200 ranges: room for a long piece with many repeats."""

    model_config = _WRITE_CONFIG

    segments: list[PageRange] = Field(max_length=200)


class PartFlowSwitch(BaseModel):
    """Turn your flow off (page order) or on again (openclef#88)."""

    model_config = _WRITE_CONFIG

    enabled: bool


class PartFlowRead(BaseModel):
    segments: list[list[int]]
    # True with no flow: nothing is switched off.
    enabled: bool = True
    updated_at: datetime | None

