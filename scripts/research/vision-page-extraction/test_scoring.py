"""Tests for the scoring rules.

The scores in the write-up mean nothing unless the matching rules are pinned
down, so the cases below are the ones that actually came up in the run: subtitles
appended to a title, accents dropped, a composer written surname-first, a surname
alone, and the two near-misses the rules must NOT accept (a poet for a composer,
an arranger for a composer).

    ../../../backend/.venv/bin/python -m pytest test_scoring.py
"""

from __future__ import annotations

from scoring import composer_ok, normalise, present, title_ok


def test_normalise_folds_accents_and_punctuation() -> None:
    assert normalise("Erlkönig") == "erlkonig"
    assert normalise("Suite Bergamasque – Clair de Lune") == "suite bergamasque clair de lune"
    assert normalise("  ") == ""
    assert normalise(None) == ""


def test_title_matches_when_the_answer_appends_the_subtitle() -> None:
    assert title_ok("Carol of the Bells", "Carol of the Bells\n(Two Pianos, Four Hands)\nPiano I")
    assert title_ok("Première Arabesque", "Premiere Arabesque")
    assert title_ok("SONATA IV.", "Sonata IV")


def test_title_rejects_a_different_title() -> None:
    assert not title_ok("Klavierstücke", "Feuillets d'Album")
    assert not title_ok("FANFARE DES DRAGONS (ESQUISSE MILITAIRE)", "LATE COMPOSITIONS")
    assert not title_ok(None, "anything")


def test_composer_accepts_surname_and_either_name_order() -> None:
    assert composer_ok("Frédéric Chopin", "Chopin")
    assert composer_ok("Franz Schubert", "Franz Schubert (1797-1828)")
    assert composer_ok("Bach, Johann Sebastian", "Johann Sebastian Bach")


def test_composer_rejects_the_poet_and_the_arranger() -> None:
    # The two traps from the measured run: neither is the composer.
    assert not composer_ok("Franz Schubert", "Johann Wolfgang von Goethe")
    assert not composer_ok(None, "an arranger's name")


def test_present_finds_a_name_inside_a_transcription() -> None:
    text = "componirt von LOUIS V. SAAR OP. 23. N 1. INTERMEZZO."
    assert present("Louis V. Saar", text)
    assert not present("Florent Schmitt", text)


def test_present_tolerates_a_character_slip_inside_a_word() -> None:
    assert present("Klavierstücke", "Flavierstücke")


def test_present_is_false_without_a_needle() -> None:
    assert not present(None, "anything at all")
