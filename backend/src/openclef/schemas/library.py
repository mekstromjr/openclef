"""Pieces, parts, tracks, uploads, lookups and the library listing."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import AliasChoices, BaseModel, BeforeValidator, Field, StringConstraints

from openclef.models.enums import EditionType, KeySignature, PartType, Period
from openclef.schemas._base import _LAX, _READ_CONFIG, _WRITE_CONFIG, _JsonUuid
from openclef.schemas.refs import SetlistRef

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


# A tag as typed: trimmed, 1-64 characters.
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
    # Where the files are stored stays the server's business (openclef#105).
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
    setlists: list[SetlistRef] = []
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


class CandidateList(BaseModel):
    candidates: list[CandidateRead]
    best: str | None


class WorkProposal(BaseModel):
    work_id: str
    url: str
    fields: dict[str, Any]
    links: list[dict[str, Any]]
