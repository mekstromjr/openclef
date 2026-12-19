"""Matching a piece against MusicBrainz works (openclef#42).

Pure rules, no network: reading search results and work details as
MusicBrainz returns them, deciding which candidate (if any) is safe to
offer as *the* match, and turning a chosen work into proposed fields.

The strict check offers one candidate only when it is clearly the piece:

- a composer of the work is the composer the user gave;
- every meaningful word of the user's title is in the work's title or
  one of its aliases (numbers keep their prefix: "no. 14" is not "14");
- and either the catalogue number matches, or the search scored it 95+
  and the title says more than a genre ("Sonata", "Prelude in C").

Movements and catch-all entries never pass unless the user asked for a
movement, and two passing candidates mean the user picks.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from openclef.models.enums import KeySignature

# --- Text ---------------------------------------------------------------

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")
_QUOTES = dict.fromkeys(map(ord, "“”„‘’«»\"'`"), " ")


def clean(text: str) -> str:
    """Compatibility forms folded and typographic dashes made plain."""
    return unicodedata.normalize("NFKC", text).translate(_DASHES)


def fold(text: str) -> str:
    """Lower case, no accents, no quotes: for comparing, never for showing."""
    decomposed = unicodedata.normalize("NFKD", clean(text).translate(_QUOTES))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def is_latin(text: str) -> bool:
    """True when every letter is Latin script ("Beethoven", "Dvořák")."""
    return all(unicodedata.name(ch, "").startswith("LATIN") for ch in text if ch.isalpha())


# --- Catalogue numbers --------------------------------------------------

# Opus with an optional number within it: "op. 27 no. 2", "Op.27/2", "opus 9".
_OPUS = re.compile(
    r"\bop(?:us)?\.?\s*(\d+[a-z]?)(?:\s*(?:,\s*)?(?:no|nr|n°|#)\.?\s*(\d+)|\s*/\s*(\d+))?",
    re.IGNORECASE,
)
# Composer catalogues. Single letters (K., D., S., L.) need a number right
# after them, so "D major" or "S. Bach" never read as one.
_CATALOGUE = re.compile(
    r"\b(bwv|hwv|rv|wwv|woo|kv|k|d|s|l|sz|bb|tw|twv)\.?\s*(\d+[a-z]?)\b",
    re.IGNORECASE,
)
_HOBOKEN = re.compile(r"\bhob\.?\s*([ivxl]+[a-z]?)\s*[:/]\s*(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class CatalogueRef:
    key: str  # normalised, for comparing: "op 27/2", "bwv 1068", "k 331"
    text: str  # as written, for showing: "op. 27 no. 2"


def catalogue_refs(text: str) -> list[CatalogueRef]:
    text = clean(text)
    refs: list[CatalogueRef] = []
    for match in _OPUS.finditer(text):
        number, within = match.group(1), match.group(2) or match.group(3)
        key = f"op {number.lower()}" + (f"/{within}" if within else "")
        refs.append(CatalogueRef(key, match.group(0).strip()))
    for match in _CATALOGUE.finditer(text):
        prefix = match.group(1).lower()
        prefix = "k" if prefix == "kv" else prefix
        refs.append(CatalogueRef(f"{prefix} {match.group(2).lower()}", match.group(0).strip()))
    for match in _HOBOKEN.finditer(text):
        refs.append(
            CatalogueRef(f"hob {match.group(1).lower()}/{match.group(2)}", match.group(0).strip())
        )
    return refs


def _without_catalogue(text: str) -> str:
    text = clean(text)
    for pattern in (_OPUS, _CATALOGUE, _HOBOKEN):
        text = pattern.sub(" ", text)
    return text


# --- Title words --------------------------------------------------------

_NUMBERED = re.compile(r"\b(?:no|nr|n°|#)\.?\s*(\d+)", re.IGNORECASE)
# Movement markers: "...: II. Allegretto". A colon alone is not one: the
# whole of Chopin's op. 9 no. 2 is titled "...: Andante".
_MOVEMENT = re.compile(r":\s+[ivxlc]+\.(?:\s|$)", re.IGNORECASE)

# Words that never decide a match on their own.
_FILLER = {
    "a",
    "an",
    "and",
    "the",
    "of",
    "for",
    "in",
    "on",
    "from",
    "to",
    "de",
    "la",
    "le",
    "der",
    "die",
    "das",
    "und",
    "en",
    "pour",
    "fur",
}
# Genres, forms, instruments, tempi and keys: a title made only of these
# names a kind of piece, not a piece, so it needs a catalogue number.
GENERIC_WORDS = {
    "sonata",
    "sonatina",
    "sonate",
    "prelude",
    "preludes",
    "praeludium",
    "waltz",
    "valse",
    "walzer",
    "nocturne",
    "etude",
    "etudes",
    "study",
    "studies",
    "aria",
    "air",
    "hymn",
    "theme",
    "variations",
    "variation",
    "minuet",
    "menuet",
    "march",
    "marche",
    "fugue",
    "fuga",
    "suite",
    "concerto",
    "symphony",
    "sinfonia",
    "quartet",
    "trio",
    "quintet",
    "mass",
    "song",
    "songs",
    "lied",
    "dance",
    "impromptu",
    "mazurka",
    "polonaise",
    "ballade",
    "scherzo",
    "rondo",
    "fantasia",
    "fantasy",
    "fantaisie",
    "toccata",
    "invention",
    "partita",
    "overture",
    "serenade",
    "romance",
    "gavotte",
    "sarabande",
    "gigue",
    "allemande",
    "courante",
    "bourree",
    "canon",
    "chorale",
    "carol",
    "allegro",
    "andante",
    "adagio",
    "largo",
    "presto",
    "lento",
    "moderato",
    "vivace",
    "piano",
    "violin",
    "cello",
    "viola",
    "flute",
    "oboe",
    "clarinet",
    "organ",
    "guitar",
    "harp",
    "horn",
    "trumpet",
    "voice",
    "choir",
    "orchestra",
    "solo",
    "duet",
    "major",
    "minor",
    "sharp",
    "flat",
    "dur",
    "moll",
    "a",
    "b",
    "c",
    "d",
    "e",
    "f",
    "g",
    "piece",
    "pieces",
    "movement",
}


def title_words(text: str) -> set[str]:
    """Meaningful words of a title. Numbers keep their prefix ("#14"),
    catalogue numbers are left to `catalogue_refs`."""
    text = _NUMBERED.sub(lambda m: f" #{m.group(1)} ", fold(_without_catalogue(text)))
    return {w for w in re.findall(r"#?[a-z0-9]+", text) if w not in _FILLER}


def is_generic(words: set[str]) -> bool:
    """A title made only of genre words and numbers ("Piano Sonata No. 14")."""
    return all(w in GENERIC_WORDS or w.startswith("#") or w.isdigit() for w in words)


def titles_agree(wanted: set[str], names: list[str]) -> bool:
    """Every wanted word is in one of the names (title or an alias); long
    titles may miss one word."""
    if not wanted:
        return False
    allowed_misses = 1 if len(wanted) >= 5 else 0
    return any(len(wanted - title_words(name)) <= allowed_misses for name in names)


def is_movement(title: str) -> bool:
    return bool(_MOVEMENT.search(clean(title)))


def movement_name(title: str) -> str:
    """The movement's own name: "Clair de lune" in "Suite bergamasque,
    L. 75: III. Clair de lune"; "" for a whole work."""
    match = _MOVEMENT.search(clean(title))
    return clean(title)[match.end() :].strip() if match else ""


def asked_for_movement(wanted_title: str, title: str) -> bool:
    """A movement is the piece when the person asked for a movement, or
    typed that movement's own name (pieces like Clair de lune are
    published on their own)."""
    if is_movement(wanted_title):
        return True
    name = movement_name(title)
    return bool(name) and titles_agree(title_words(wanted_title), [name])


# Words a MusicBrainz note uses for someone else's version of a work.
_ARRANGED = re.compile(
    r"\b(arr|arranged|arrangement|transcri\w*|orch|orchestrat\w*|version|adapt\w*|cover|medley|paraphrase)\b",
    re.IGNORECASE,
)


# --- Candidates ---------------------------------------------------------

COMPOSER_TYPES = {"composer", "writer"}
LYRICIST_TYPES = {"lyricist", "librettist"}
ARRANGER_TYPES = {"arranger", "orchestrator"}


@dataclass
class Credit:
    artist_id: str
    name: str
    sort_name: str


@dataclass
class Candidate:
    id: str
    title: str
    disambiguation: str
    type: str | None
    score: int
    aliases: list[str]
    composers: list[Credit]
    lyricists: list[Credit]
    arrangers: list[Credit]
    catalogue: list[CatalogueRef] = field(default_factory=list)
    passes: bool = False

    @property
    def catch_all(self) -> bool:
        return "catch-all" in fold(self.disambiguation)

    @property
    def noted_as_arrangement(self) -> bool:
        """The note says it is someone's version ("arr. Sarasate")."""
        return bool(_ARRANGED.search(fold(self.disambiguation)))


def _credits(relations: list[dict[str, Any]], types: set[str]) -> list[Credit]:
    credits: list[Credit] = []
    for relation in relations or []:
        artist = relation.get("artist")
        if relation.get("type") in types and artist and artist.get("id"):
            if any(c.artist_id == artist["id"] for c in credits):
                continue
            name = artist.get("name") or ""
            credits.append(Credit(artist["id"], name, artist.get("sort-name") or name))
    return credits


def candidate_from(work: dict[str, Any]) -> Candidate:
    """One work from a search result, or a work looked up by id."""
    title = clean(work.get("title") or "")
    aliases = [clean(a["name"]) for a in work.get("aliases") or [] if a.get("name")]
    relations = work.get("relations") or []
    refs = catalogue_refs(title)
    for alias in aliases:
        refs += [r for r in catalogue_refs(alias) if r.key not in {x.key for x in refs}]
    return Candidate(
        id=work["id"],
        title=title,
        disambiguation=work.get("disambiguation") or "",
        type=work.get("type"),
        score=int(work.get("score") or 0),
        aliases=aliases,
        composers=_credits(relations, COMPOSER_TYPES),
        lyricists=_credits(relations, LYRICIST_TYPES),
        arrangers=_credits(relations, ARRANGER_TYPES),
        catalogue=refs,
    )


# --- The strict check ---------------------------------------------------


@dataclass(frozen=True)
class Wanted:
    """What the user gave: the title, composers and catalogue number."""

    title: str
    composers: list[str]
    catalogue: str | None = None
    arrangers: list[str] = field(default_factory=list)
    # MusicBrainz artist ids the composer names resolved to, if any.
    composer_ids: frozenset[str] = frozenset()

    @property
    def words(self) -> set[str]:
        return title_words(self.title)

    @property
    def refs(self) -> set[str]:
        text = f"{self.title} {self.catalogue or ''}"
        refs = {r.key for r in catalogue_refs(text)}
        # A bare catalogue field ("27/2", "BWV1068" without a space) still counts.
        if self.catalogue and not refs:
            bare = re.fullmatch(r"\s*(\d+[a-z]?)\s*(?:/\s*(\d+))?\s*", fold(self.catalogue))
            if bare:
                refs.add(f"op {bare.group(1)}" + (f"/{bare.group(2)}" if bare.group(2) else ""))
        return refs


def surname(name: str) -> str:
    """ "Beethoven, Ludwig van" and "Ludwig van Beethoven" both give "beethoven"."""
    name = fold(name).strip()
    if "," in name:
        return name.split(",", 1)[0].strip()
    parts = name.split()
    return parts[-1] if parts else ""


def _given_initial(name: str) -> str:
    """First letter of the given names: "Bach, J. S." and "Johann
    Sebastian Bach" both give "j"; a surname alone gives ""."""
    name = fold(name).strip()
    given = name.split(",", 1)[1] if "," in name else " ".join(name.split()[:-1])
    letters = re.findall(r"[a-z]", given)
    return letters[0] if letters else ""


def artist_matches(name: str, artist: dict[str, Any]) -> bool:
    """Is this MusicBrainz artist the composer the person typed? The surname
    must match one of the artist's names (aliases count, so "Leontovych"
    finds "Леонтович"), and so must the first given initial when one was
    typed: "Ekstrom, Michael" is not "Ekstrom, Brendan"."""
    wanted_surname, wanted_initial = surname(name), _given_initial(name)
    if not wanted_surname:
        return False
    names = [artist.get("sort-name") or "", artist.get("name") or ""]
    for alias in artist.get("aliases") or []:
        names += [alias.get("sort-name") or "", alias.get("name") or ""]
    for known in filter(None, names):
        if surname(known) != wanted_surname:
            continue
        initial = _given_initial(known)
        if not wanted_initial or initial == wanted_initial:
            return True
    return False


def unasked_arrangement(wanted: Wanted, candidate: Candidate) -> bool:
    """An arrangement by someone the person didn't name."""
    if not candidate.arrangers:
        return False
    theirs = {surname(c.sort_name) for c in candidate.arrangers} | {
        surname(c.name) for c in candidate.arrangers
    }
    return not theirs & {surname(n) for n in wanted.arrangers}


def composer_matches(wanted: Wanted, candidate: Candidate) -> bool:
    if not wanted.composers or not candidate.composers:
        return False
    if wanted.composer_ids and any(c.artist_id in wanted.composer_ids for c in candidate.composers):
        return True
    names = {surname(n) for n in wanted.composers} - {""}
    return any(
        surname(c.sort_name) in names or surname(c.name) in names for c in candidate.composers
    )


def passes(wanted: Wanted, candidate: Candidate) -> bool:
    if candidate.catch_all:
        return False
    if is_movement(candidate.title) and not asked_for_movement(wanted.title, candidate.title):
        return False
    if not composer_matches(wanted, candidate):
        return False
    if unasked_arrangement(wanted, candidate):
        # An arrangement ("orch. Stokowski") is only the piece when the
        # user named that arranger.
        return False
    words = wanted.words
    if not titles_agree(words, [candidate.title, *candidate.aliases]):
        return False
    wanted_refs = wanted.refs
    their_refs = {r.key for r in candidate.catalogue}
    if wanted_refs and their_refs:
        # Both name a catalogue number: they must share one.
        return bool(wanted_refs & their_refs)
    if is_generic(words):
        return False
    return candidate.score >= 95


@dataclass
class Ranked:
    candidates: list[Candidate]
    best: Candidate | None
    # Worth offering without being asked (openclef#42's background lookups):
    # one passes, or the composer is right and the title agrees and only
    # which one is unsure ("Nocturne" by Chopin). A list the strict check
    # threw out entirely (no composer, your own arrangement) is not.
    worth_suggesting: bool = False


def rank(wanted: Wanted, candidates: list[Candidate], limit: int = 10) -> Ranked:
    """Mark the ones that pass and order them for the picker. `best` is set
    only when exactly one passes."""
    unique: dict[str, Candidate] = {}
    for candidate in candidates:
        unique.setdefault(candidate.id, candidate)
    found = list(unique.values())
    for candidate in found:
        candidate.passes = passes(wanted, candidate)
    found.sort(
        key=lambda c: (
            not c.passes,
            c.catch_all,
            unasked_arrangement(wanted, c),
            c.noted_as_arrangement and not wanted.arrangers,
            is_movement(c.title) and not asked_for_movement(wanted.title, c.title),
            not composer_matches(wanted, c),
            not titles_agree(wanted.words, [c.title, *c.aliases]),
            # Co-credited composers usually mean someone's reworking.
            _extra_composers(wanted, c),
            bool(c.disambiguation.strip()),
            -c.score,
        )
    )
    shown = found[:limit]
    # Only what the list shows counts: a work cut from it can't be picked.
    # (Passing implies all three, so it needs no case of its own.)
    worth = any(
        not c.catch_all
        and composer_matches(wanted, c)
        and titles_agree(wanted.words, [c.title, *c.aliases])
        for c in shown
    )
    return Ranked(shown, _one_match([c for c in found if c.passes], wanted), worth)


def _extra_composers(wanted: Wanted, candidate: Candidate) -> bool:
    names = {surname(n) for n in wanted.composers}
    return any(
        c.artist_id not in wanted.composer_ids
        and surname(c.sort_name) not in names
        and surname(c.name) not in names
        for c in candidate.composers
    )


def _one_match(passing: list[Candidate], wanted: Wanted) -> Candidate | None:
    """The single passing candidate. When several pass, MusicBrainz often
    lists someone's version of the same work beside it: drop those whose
    note says so, then prefer the one plain entry with no note at all."""
    if len(passing) == 1:
        return passing[0]
    if not wanted.arrangers:
        passing = [c for c in passing if not c.noted_as_arrangement]
        if len(passing) == 1:
            return passing[0]
    plain = [c for c in passing if not c.disambiguation.strip()]
    return plain[0] if len(plain) == 1 else None


# --- Proposed fields from a work ----------------------------------------

_KEY = re.compile(r"^([A-G])(?:-(sharp|flat))?\s+(major|minor)$", re.IGNORECASE)

# ISO 639-3 codes MusicBrainz uses, as the language names the library shows.
LANGUAGES = {
    "eng": "English",
    "deu": "German",
    "fra": "French",
    "ita": "Italian",
    "lat": "Latin",
    "spa": "Spanish",
    "por": "Portuguese",
    "rus": "Russian",
    "ukr": "Ukrainian",
    "pol": "Polish",
    "ces": "Czech",
    "nld": "Dutch",
    "swe": "Swedish",
    "nor": "Norwegian",
    "dan": "Danish",
    "fin": "Finnish",
    "hun": "Hungarian",
    "heb": "Hebrew",
    "jpn": "Japanese",
    "zho": "Chinese",
    "kor": "Korean",
    "gle": "Irish",
    "cym": "Welsh",
    "gla": "Scottish Gaelic",
    "ell": "Greek",
}

# Fields a lookup may fill, in the order the picker lists them.
FILLABLE = (
    "title",
    "composer",
    "lyricist",
    "arranger",
    "key_signature",
    "opus_catalog_number",
    "composition_year",
    "language",
)


def key_signature(value: str) -> str | None:
    """MusicBrainz's "C-sharp minor" as the library's "C# minor"."""
    match = _KEY.match(clean(value).strip())
    if not match:
        return None
    accidental = {"sharp": "#", "flat": "b"}.get((match.group(2) or "").lower(), "")
    key = f"{match.group(1).upper()}{accidental} {match.group(3).lower()}"
    return key if key in {k.value for k in KeySignature} else None


def needs_latin_name(work: dict[str, Any]) -> list[str]:
    """Artist ids credited on the work whose names aren't in Latin script,
    so a name the library can show has to come from their aliases."""
    candidate = candidate_from(work)
    return [
        c.artist_id
        for c in [*candidate.composers, *candidate.lyricists, *candidate.arrangers]
        if not is_latin(c.sort_name)
    ]


def latin_name(artist: dict[str, Any]) -> str | None:
    """The best Latin-script name in an artist's aliases, "Last, First"
    where MusicBrainz gives a sort name."""
    aliases = [a for a in artist.get("aliases") or [] if a.get("name") and is_latin(a["name"])]
    aliases.sort(
        key=lambda a: (
            a.get("locale") != "en",
            not a.get("primary"),
            a.get("type") != "Artist name",
        )
    )
    for alias in aliases:
        sort_name = alias.get("sort-name") or ""
        if sort_name and is_latin(sort_name) and sort_name != alias["name"]:
            return clean(sort_name)
        return clean(alias["name"])
    return None


def proposal(work: dict[str, Any], latin: dict[str, str] | None = None) -> dict[str, Any]:
    """Fields a chosen work can fill, plus its links. `latin` holds
    names for artists written in another script (see `needs_latin_name`);
    an artist with no Latin name is left out rather than shown unreadable."""
    latin = latin or {}
    candidate = candidate_from(work)

    def names(credits: list[Credit]) -> list[str]:
        shown = []
        for credit in credits:
            name = credit.sort_name if is_latin(credit.sort_name) else latin.get(credit.artist_id)
            if name and name not in shown:
                shown.append(clean(name))
        return shown

    fields: dict[str, Any] = {"title": candidate.title}
    for name, credits in (
        ("composer", candidate.composers),
        ("lyricist", candidate.lyricists),
        ("arranger", candidate.arrangers),
    ):
        if shown := names(credits):
            fields[name] = shown
    for attribute in work.get("attributes") or []:
        if attribute.get("type") == "Key" and (key := key_signature(attribute.get("value") or "")):
            fields["key_signature"] = key
            break
    if refs := catalogue_refs(candidate.title):
        fields["opus_catalog_number"] = refs[0].text
    for relation in work.get("relations") or []:
        begin = relation.get("begin") or ""
        if relation.get("type") in COMPOSER_TYPES and re.match(r"^\d{4}", begin):
            fields["composition_year"] = int(begin[:4])
            break
    languages = [LANGUAGES[code] for code in work.get("languages") or [] if code in LANGUAGES]
    if languages:
        fields["language"] = languages

    links = [{"type": "musicbrainz", "url": f"https://musicbrainz.org/work/{candidate.id}"}]
    for relation in work.get("relations") or []:
        url = (relation.get("url") or {}).get("resource") or ""
        if relation.get("type") == "wikidata" and url:
            links.append({"type": "wikidata", "url": url})
        elif "imslp.org/" in url:
            links.append({"type": "imslp", "url": url})
    return {"work_id": candidate.id, "fields": fields, "links": links}


def merge_links(
    existing: list[dict[str, Any]] | None, new: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Existing links kept as they are; new ones added once, by URL."""
    merged = list(existing or [])
    seen = {link.get("url") for link in merged}
    for link in new:
        if link["url"] not in seen:
            merged.append(link)
            seen.add(link["url"])
    return merged


def lucene_escape(text: str) -> str:
    """User text as plain words in a MusicBrainz search: no operators,
    no special characters ("Op. 27/2", "Air: on the G string")."""
    words = re.findall(r"\w+", fold(text))
    return " ".join(w for w in words if w not in {"and", "or", "not", "to"})
