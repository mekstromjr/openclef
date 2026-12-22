"""Matching helpers shared by the bake-off scripts.

Text is normalised the same way in every script so a score means the same thing
wherever it is computed: NFKD-folded, accents dropped, case-folded, punctuation
and whitespace collapsed to single spaces.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

# A near-match, for the small slips OCR and vision models make ("Flavierstücke"
# for "Klavierstücke" is further than this; a missing accent or a dropped
# hyphen is well inside it).
FUZZY = 0.86


def normalise(text: str | None) -> str:
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", folded.casefold()).strip()


def similar(want: str, got: str) -> float:
    """Similarity of two strings after normalisation, 0 to 1."""
    return difflib.SequenceMatcher(None, normalise(want), normalise(got)).ratio()


def title_ok(truth: str | None, got: str | None) -> bool:
    """True when the answer is the title, or contains it (models like to append
    the subtitle and the part label to the title, which is not an error)."""
    if not truth or not got:
        return False
    want, have = normalise(truth), normalise(got)
    if want in have or have in want:
        return True
    return similar(want, have) >= FUZZY


def composer_ok(truth: str | None, got: str | None) -> bool:
    """A full-name match, or a match on the surname alone.

    "Chopin" for "Frédéric Chopin" is the useful outcome and is scored as one;
    a page whose composer is printed as "Bach, Johann Sebastian" should not be
    marked wrong because the model wrote it the other way round.
    """
    if not truth or not got:
        return False
    if title_ok(truth, got):
        return True
    surname = normalise(truth).split(", ")[0].split()[-1]
    return len(surname) > 3 and surname in normalise(got)


def present(needle: str | None, haystack: str, threshold: float = FUZZY) -> bool:
    """True when a name or title appears anywhere in a block of text.

    Exact substring first, then a near-enough run of words of the same length,
    because OCR substitutes characters inside words without changing the word
    count. Used to separate "could not read it" from "could not select it".
    """
    if not needle:
        return False
    want = normalise(needle)
    if want and want in haystack:
        return True
    words = want.split()
    mentioned = [word for word in words if len(word) > 2]
    if not mentioned:
        return False
    have = haystack.split()
    if len(words) == 1:
        return any(similar(words[0], word) >= threshold for word in have)
    for start in range(len(have) - len(words) + 1):
        window = " ".join(have[start : start + len(words)])
        if similar(want, window) >= threshold:
            return True
    return all(any(word in word_have for word_have in have) for word in mentioned)
