"""The strict check and field rules for MusicBrainz lookups (openclef#42).

Fixtures are real MusicBrainz answers (CC0 data), trimmed, so these
cases are the ones the lookup meets in use.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from openclef.services.work_match import (
    Wanted,
    candidate_from,
    catalogue_refs,
    is_generic,
    is_movement,
    key_signature,
    latin_name,
    lucene_escape,
    merge_links,
    needs_latin_name,
    proposal,
    rank,
    title_words,
)

FIXTURES = Path(__file__).parent / "fixtures" / "musicbrainz"
BEETHOVEN = "1f9df192-a621-4f54-8850-2c5373b7eac9"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def ranked(fixture: str, title: str, composers: list[str], **kw):
    works = [candidate_from(w) for w in load(fixture)["works"]]
    return rank(Wanted(title, composers, **kw), works)


# --- The acceptance cases ------------------------------------------------


def test_beethoven_op_27_no_2_is_one_match():
    result = ranked(
        "search-sonata-27-2-beethoven",
        "Piano Sonata No. 14, Op. 27 No. 2",
        ["Beethoven, Ludwig van"],
    )
    assert result.best is not None
    assert result.best.title.startswith("Sonata for Piano no. 14 in C-sharp minor, op. 27 no. 2")
    assert not is_movement(result.best.title)


def test_a_known_name_matches_through_the_aliases():
    result = ranked("search-sonata-27-2-beethoven", "Moonlight Sonata", ["Beethoven"])
    assert result.best is not None and result.best.id.startswith("d754d820")


def test_a_bare_sonata_is_a_list_to_pick_from():
    result = ranked("search-sonata-27-2-beethoven", "Sonata", ["Beethoven"])
    assert result.best is None
    assert result.candidates, "the person still gets candidates to pick from"


def test_a_bare_sonata_with_its_catalogue_number_matches():
    result = ranked(
        "search-sonata-27-2-beethoven", "Sonata", ["Beethoven"], catalogue="op. 27 no. 2"
    )
    assert result.best is not None and result.best.id.startswith("d754d820")


def test_a_different_number_in_the_same_opus_does_not_match():
    # Op. 27 no. 1 is in the same answer; it must not stand in for no. 2.
    result = ranked(
        "search-sonata-27-2-beethoven", "Sonata", ["Beethoven"], catalogue="op. 27 no. 1"
    )
    assert result.best is None or "27 no. 1" in result.best.title


def test_numbers_keep_their_prefix():
    # "Piano Sonata 14" scores 100 against op. 14 no. 1 on MusicBrainz:
    # the 14 there is an opus, not the sonata's number.
    result = ranked(
        "search-piano-sonata-14-beethoven", "Piano Sonata No. 14", ["Beethoven, Ludwig van"]
    )
    assert result.best is None


def test_your_own_arrangement_is_never_proposed():
    result = ranked("search-carol-of-the-bells", "Carol of the Bells", ["Ekstrom, Michael"])
    assert result.best is None
    assert not any(c.passes for c in result.candidates)


def test_an_arrangement_on_musicbrainz_needs_its_arranger():
    # "Moonlight Sonata | orch. Stokowski" scores 100 with Beethoven as
    # composer, but it is the orchestration, not the piano piece.
    result = ranked("search-moonlight-sonata", "Moonlight Sonata", ["Beethoven"])
    assert result.best is None or not result.best.arrangers
    named = ranked(
        "search-moonlight-sonata",
        "Moonlight Sonata",
        ["Beethoven"],
        arrangers=["Stokowski, Leopold"],
    )
    assert named.best is not None and "Stokowski" in named.best.disambiguation


def test_two_passing_candidates_mean_the_person_picks(monkeypatch):
    works = [candidate_from(w) for w in load("search-sonata-27-2-beethoven")["works"]]
    twin = candidate_from({**load("search-sonata-27-2-beethoven")["works"][0], "id": "twin"})
    result = rank(Wanted("Moonlight Sonata", ["Beethoven"]), [*works, twin])
    assert result.best is None
    assert sum(c.passes for c in result.candidates) == 2


def test_catch_all_entries_never_pass():
    result = ranked("search-air-bach", "Orchestersuite Nr. 3, BWV 1068: II. Air", ["Bach"])
    assert result.best is not None and "catch-all" not in result.best.disambiguation
    assert all(not c.passes for c in result.candidates if c.catch_all)


def test_a_movement_matches_when_its_own_name_is_asked_for():
    # "Air" with BWV 1068 is the suite's "II. Air" movement.
    result = ranked("search-air-bach", "Air", ["Bach"], catalogue="BWV 1068")
    assert result.best is not None
    assert result.best.title.endswith("BWV 1068: II. Air")
    assert not result.best.catch_all


def test_a_movement_named_on_its_own_passes():
    work = candidate_from(
        {
            "id": "clair",
            "title": "Suite bergamasque, L. 75: III. Clair de lune",
            "score": 100,
            "relations": [
                {
                    "type": "composer",
                    "artist": {"id": "d", "name": "Claude Debussy", "sort-name": "Debussy, Claude"},
                }
            ],
        }
    )
    assert rank(Wanted("Clair de lune", ["Debussy"]), [work]).best is work
    # A different movement of the same suite is not Clair de lune.
    prelude = candidate_from(
        {
            **work.__dict__,
            "id": "prelude",
            "title": "Suite bergamasque, L. 75: I. Prélude",
            "relations": [],
        }
    )
    assert not is_movement("Clair de lune")
    assert rank(Wanted("Clair de lune", ["Debussy"]), [prelude]).best is None


def test_a_movement_of_something_else_never_passes():
    # op. 14 no. 1's "II. Allegretto" scores 100 for "Piano Sonata 14".
    result = ranked(
        "search-piano-sonata-14-beethoven", "Piano Sonata No. 14", ["Beethoven"], catalogue="op. 14"
    )
    assert all(not c.passes for c in result.candidates if is_movement(c.title))


def test_noted_arrangements_lose_the_tie():
    base = {
        "title": "Nocturne no. 2 in E-flat major, op. 9 no. 2: Andante",
        "score": 100,
        "relations": [
            {
                "type": "composer",
                "artist": {"id": "c", "name": "Fryderyk Chopin", "sort-name": "Chopin, Fryderyk"},
            }
        ],
    }
    original = candidate_from({**base, "id": "original"})
    sarasate = candidate_from(
        {**base, "id": "sarasate", "disambiguation": "for violin and piano, arr. Sarasate"}
    )
    popper = candidate_from(
        {**base, "id": "popper", "disambiguation": "for cello and piano, David Popper"}
    )
    wanted = Wanted("Nocturne", ["Chopin"], catalogue="op. 9 no. 2")
    assert rank(wanted, [sarasate, original]).best is original
    assert rank(wanted, [popper, sarasate, original]).best is original
    # Two plain entries: the person picks.
    assert rank(wanted, [original, candidate_from({**base, "id": "twin"})]).best is None
    # Asking for Sarasate's arrangement keeps it in the running.
    assert (
        rank(
            Wanted("Nocturne", ["Chopin"], catalogue="op. 9 no. 2", arrangers=["Sarasate"]),
            [sarasate, popper],
        ).best
        is None
    )


def test_a_tempo_after_the_colon_is_not_a_movement():
    result = ranked("search-nocturne-chopin", "Nocturne in E-flat, Op. 9 No. 2", ["Chopin"])
    assert result.best is not None
    assert "op. 9 no. 2" in result.best.title
    assert not is_movement(result.best.title)


def test_a_short_title_must_match_every_word():
    # One extra word ("Reprise") is a different piece when the title is short.
    assert (
        ranked("search-sonata-27-2-beethoven", "Moonlight Sonata Reprise", ["Beethoven"]).best
        is None
    )


def test_a_long_title_may_miss_one_word():
    title = "Moonlight Sonata for Piano No. 14 Famous"
    assert (
        ranked("search-sonata-27-2-beethoven", title, ["Beethoven"], catalogue="op. 27 no. 2").best
        is not None
    )


def test_a_bare_nocturne_is_a_list():
    assert ranked("search-nocturne-chopin", "Nocturne", ["Chopin"]).best is None


def test_no_composer_means_no_single_match():
    assert ranked("search-sonata-27-2-beethoven", "Moonlight Sonata", []).best is None


def test_composer_ids_match_names_in_any_script():
    # Leontovych is "Микола Леонтович" on MusicBrainz: only the artist id
    # the name resolved to can tie him to the work.
    artist = load("artist-leontovych")["artists"][0]
    work = candidate_from(
        {
            "id": "shchedryk",
            "title": "Shchedryk",
            "aliases": [{"name": "Carol of the Bells"}],
            "score": 100,
            "relations": [
                {"type": "composer", "artist": {k: artist[k] for k in ("id", "name", "sort-name")}}
            ],
        }
    )
    by_id = rank(
        Wanted(
            "Carol of the Bells", ["Leontovych, Mykola"], composer_ids=frozenset({artist["id"]})
        ),
        [work],
    )
    by_name = rank(Wanted("Carol of the Bells", ["Leontovych, Mykola"]), [work])
    assert by_id.best is work
    assert by_name.best is None


def test_candidates_are_capped_and_passing_ones_first():
    result = ranked("search-sonata-27-2-beethoven", "Moonlight Sonata", ["Beethoven"])
    assert len(result.candidates) <= 10
    assert result.candidates[0].passes


@pytest.mark.parametrize(
    ("typed", "fixture", "matches"),
    [
        ("Beethoven", "artist-beethoven", True),
        ("Beethoven, Ludwig van", "artist-beethoven", True),
        ("Ludwig van Beethoven", "artist-beethoven", True),
        ("Beethoven, Karl", "artist-beethoven", False),
        ("Leontovych, Mykola", "artist-leontovych", True),
        ("Leontovich", "artist-leontovych", False),
        ("Chopin, Frederic", "artist-chopin", True),
        ("Mozart", "artist-chopin", False),
    ],
)
def test_artist_matches_the_typed_composer(typed, fixture, matches):
    from openclef.services.work_match import artist_matches

    assert artist_matches(typed, load(fixture)["artists"][0]) is matches


def test_arrangements_rank_below_the_original():
    result = ranked("search-moonlight-sonata", "Sonata", ["Beethoven"])
    arranged = [i for i, c in enumerate(result.candidates) if c.arrangers]
    plain = [
        i
        for i, c in enumerate(result.candidates)
        if not c.arrangers and any("Beethoven" in x.name for x in c.composers)
    ]
    assert plain and arranged and max(plain) < min(arranged)


def test_sole_composer_plain_entries_rank_first():
    """With no single match, the likeliest original leads the list."""

    def work(id_, composers, note=""):
        return candidate_from(
            {
                "id": id_,
                "title": "Moonlight Sonata",
                "score": 90,
                "disambiguation": note,
                "relations": [
                    {"type": "composer", "artist": {"id": n, "name": n, "sort-name": n}}
                    for n in composers
                ],
            }
        )

    order = rank(
        Wanted("Moonlight Sonata", ["Beethoven"]),
        [
            work("co", ["Beethoven", "Rasquin"]),
            work("noted", ["Beethoven"], "piano roll"),
            work("plain", ["Beethoven"]),
        ],
    )
    assert [c.id for c in order.candidates] == ["plain", "noted", "co"]


def _mozart(id_: str, note: str = "", score: int = 100, arranger: str | None = None):
    relations = [
        {
            "type": "composer",
            "artist": {
                "id": "m",
                "name": "Wolfgang Amadeus Mozart",
                "sort-name": "Mozart, Wolfgang Amadeus",
            },
        }
    ]
    if arranger:
        relations.append(
            {
                "type": "arranger",
                "artist": {"id": arranger, "name": arranger, "sort-name": arranger},
            }
        )
    return candidate_from(
        {
            "id": id_,
            "title": "Ave verum corpus, K. 618",
            "score": score,
            "disambiguation": note,
            "relations": relations,
        }
    )


def test_an_original_with_a_note_beats_a_noted_arrangement():
    original = _mozart("original", "for chorus, string and organ")
    liszt = _mozart("liszt", "for piano solo, arr. Liszt")
    assert (
        rank(Wanted("Ave verum corpus", ["Mozart"], catalogue="K. 618"), [liszt, original]).best
        is original
    )


def test_noted_arrangements_rank_below_other_notes():
    original = _mozart("original", "for chorus", score=80)
    liszt = _mozart("liszt", "transcription for piano", score=82)
    order = rank(Wanted("Ave verum corpus", ["Mozart"]), [liszt, original])
    assert [c.id for c in order.candidates] == ["original", "liszt"]


def test_credited_arrangements_rank_below_the_original():
    original = _mozart("original", score=80)
    band = _mozart("band", score=82, arranger="Buehlman")
    order = rank(Wanted("Ave verum corpus", ["Mozart"]), [band, original])
    assert [c.id for c in order.candidates] == ["original", "band"]


# --- Words and numbers --------------------------------------------------


@pytest.mark.parametrize(
    ("text", "keys"),
    [
        ("op. 27 no. 2", ["op 27/2"]),
        ("Op.27, No.2", ["op 27/2"]),
        ("Op. 27/2", ["op 27/2"]),
        ("opus 9", ["op 9"]),
        ("BWV 1068", ["bwv 1068"]),
        ("KV 331", ["k 331"]),
        ("K. 331", ["k 331"]),
        ("D. 899", ["d 899"]),
        ("Hob. XVI:52", ["hob xvi/52"]),
        ("in D major", []),
        ("No. 14", []),
    ],
)
def test_catalogue_numbers(text, keys):
    assert [r.key for r in catalogue_refs(text)] == keys


def test_the_written_catalogue_number_is_kept_for_showing():
    assert catalogue_refs("Nocturne, op. 9 no. 2")[0].text == "op. 9 no. 2"


def test_title_words_drop_catalogue_and_filler():
    words = title_words("Sonata for Piano no. 14 in C‐sharp minor, op. 27 no. 2 “Moonlight”")
    assert words == {"sonata", "piano", "#14", "c", "sharp", "minor", "moonlight"}


@pytest.mark.parametrize(
    ("title", "generic"),
    [
        ("Sonata", True),
        ("Piano Sonata No. 14", True),
        ("Prelude in C major", True),
        ("Moonlight Sonata", False),
        ("Amazing Grace", False),
    ],
)
def test_genre_only_titles(title, generic):
    assert is_generic(title_words(title)) is generic


def test_accents_and_dashes_fold():
    assert title_words("Étude in E‐flat") == title_words("Etude in E-flat")


def test_search_text_has_no_operators_or_special_characters():
    assert lucene_escape('Air: "on the G string" AND Op. 27/2') == "air on the g string op 27 2"


# --- Proposed fields ----------------------------------------------------


@pytest.mark.parametrize(
    ("value", "key"),
    [
        ("C-sharp minor", "C# minor"),
        ("C‐sharp minor", "C# minor"),
        ("E-flat major", "Eb major"),
        ("D major", "D major"),
        ("Dorian", None),
        ("B-sharp major", None),  # not one of the library's keys
    ],
)
def test_keys(value, key):
    assert key_signature(value) == key


def test_proposal_from_a_work():
    found = proposal(load("work-moonlight"))
    assert found["fields"] == {
        "title": "Sonata for Piano no. 14 in C-sharp minor, op. 27 no. 2 “Moonlight”",
        "composer": ["Beethoven, Ludwig van"],
        "key_signature": "C# minor",
        "opus_catalog_number": "op. 27 no. 2",
        "composition_year": 1801,
    }
    assert {link["type"] for link in found["links"]} == {"musicbrainz", "imslp", "wikidata"}
    assert found["links"][0]["url"].endswith(found["work_id"])


def test_a_proposal_only_holds_fillable_fields():
    from openclef.services.work_match import FILLABLE

    work = {**load("work-moonlight"), "languages": ["eng"]}
    assert set(proposal(work)["fields"]) <= set(FILLABLE)


def test_no_lyrics_is_no_language():
    work = load("work-moonlight")
    assert "language" not in proposal(work)["fields"]
    assert proposal({**work, "languages": ["eng", "zxx"]})["fields"]["language"] == ["English"]


def test_names_in_another_script_come_from_aliases():
    work = {
        "id": "w",
        "title": "Shchedryk",
        "relations": [
            {
                "type": "composer",
                "artist": {
                    "id": "a1",
                    "name": "Микола Леонтович",
                    "sort-name": "Леонтович, Микола",
                },
            }
        ],
    }
    assert needs_latin_name(work) == ["a1"]
    artist = load("artist-leontovych")["artists"][0]
    assert latin_name(artist) == "Leontovych, Mykola"
    assert proposal(work, {"a1": "Leontovych, Mykola"})["fields"]["composer"] == [
        "Leontovych, Mykola"
    ]
    # With no readable name the credit is left out, not shown unreadable.
    assert "composer" not in proposal(work)["fields"]


def test_links_merge_by_url():
    existing = [{"type": "imslp", "url": "https://imslp.org/x", "note": "mine"}]
    merged = merge_links(
        existing,
        [
            {"type": "imslp", "url": "https://imslp.org/x"},
            {"type": "wikidata", "url": "https://w/q"},
        ],
    )
    assert merged == [existing[0], {"type": "wikidata", "url": "https://w/q"}]


# --- Worth suggesting unasked (openclef#42) ---------------------------------


def test_one_match_is_worth_suggesting():
    assert ranked(
        "search-nocturne-chopin", "Nocturne in E-flat, Op. 9 No. 2", ["Chopin"]
    ).worth_suggesting


def test_the_right_composer_and_title_without_one_match_is_worth_a_list():
    result = ranked("search-nocturne-chopin", "Nocturne", ["Chopin"])
    assert result.best is None and not any(c.passes for c in result.candidates)
    assert result.worth_suggesting


def test_your_own_arrangement_is_not_worth_suggesting():
    assert not ranked(
        "search-carol-of-the-bells", "Carol of the Bells", ["Ekstrom, Michael"]
    ).worth_suggesting


def test_no_composer_is_not_worth_suggesting():
    assert not ranked("search-carol-of-the-bells", "Carol of the Bells", []).worth_suggesting
    assert not ranked("search-amazing-grace", "Amazing Grace", []).worth_suggesting


def test_the_right_composer_with_other_titles_is_not_worth_suggesting():
    # Bach's works, but none called that: a list of them is noise.
    assert not ranked("search-air-bach", "Toccata and Fugue", ["Bach"]).worth_suggesting


def test_a_title_known_by_another_name_is_worth_suggesting():
    # "Air on the G String" is an alias of the BWV 1068 Air.
    assert ranked("search-air-bach", "Air on the G String", ["Bach"]).worth_suggesting


def test_a_catch_all_entry_alone_is_not_worth_suggesting():
    works = [
        w
        for w in load("search-air-bach")["works"]
        if "catch-all" in (w.get("disambiguation") or "")
    ]
    assert works, "the fixture has a catch-all entry"
    result = rank(Wanted(works[0]["title"], ["Bach"]), [candidate_from(w) for w in works])
    assert not result.worth_suggesting


def test_only_the_works_shown_make_a_list_worth_suggesting():
    works = [candidate_from(w) for w in load("search-nocturne-chopin")["works"]]
    wanted = Wanted("Nocturne", ["Chopin"])
    assert rank(wanted, works).worth_suggesting
    # Cut from the list, the agreeing works can't be picked.
    assert not rank(wanted, works, limit=0).worth_suggesting
