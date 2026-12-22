"""Find and fetch public-domain scan samples from the Internet Archive.

    fetch_samples.py --search 'mediatype:texts AND subject:"piano music"' [--rows 20]
    fetch_samples.py --cache-dir DIR [--max-mb 9] <identifier> [<identifier> ...]

The test set needs real scans, and archive.org is the practical source: page 1
of a 19th-century edition with an OCR text layer already attached, downloadable
over plain HTTPS with no account.

``--search`` prints identifiers matching a query (the advancedsearch API).
Otherwise each identifier is inspected: the smallest PDF under --max-mb is
downloaded into the cache directory and its page-1 text is printed, which is
enough to tell a score's title page from a publisher's catalogue page before
spending a single model call on it. Most 19th-century American editions put a
catalogue or a portrait cover on page 1, so triage first - a test set built by
guessing wastes both time and the queue.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

SEARCH = "https://archive.org/advancedsearch.php"
METADATA = "https://archive.org/metadata/{identifier}"
DOWNLOAD = "https://archive.org/download/{identifier}/{name}"
TIMEOUT = 60


def search(query: str, rows: int) -> list[str]:
    url = f"{SEARCH}?{urllib.parse.urlencode({
        'q': query,
        'fl[]': 'identifier',
        'rows': rows,
        'page': 1,
        'output': 'json',
    }, doseq=True)}"
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response:
        payload = json.load(response)["response"]
    print(f"{payload['numFound']} matches, showing {len(payload['docs'])}")
    return [doc["identifier"] for doc in payload["docs"]]


def smallest_pdf(identifier: str, max_mb: float) -> tuple[str, int] | None:
    with urllib.request.urlopen(
        METADATA.format(identifier=identifier), timeout=TIMEOUT
    ) as response:
        data = json.load(response)
    candidates = [
        (item["name"], int(item.get("size") or 0))
        for item in data.get("files", [])
        if item.get("name", "").lower().endswith(".pdf")
        and int(item.get("size") or 0) <= max_mb * 1e6
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: item[1])


def page_one_text(pdf: Path) -> str:
    text = subprocess.run(
        ["pdftotext", "-f", "1", "-l", "1", str(pdf), "-"],
        capture_output=True,
        text=True,
        errors="replace",
    ).stdout
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("identifiers", nargs="*")
    parser.add_argument("--search", help="advancedsearch query; prints identifiers and exits")
    parser.add_argument("--rows", type=int, default=20)
    parser.add_argument("--cache-dir", type=Path, default=Path("ia-cache"))
    parser.add_argument("--max-mb", type=float, default=9.0)
    args = parser.parse_args()

    if args.search:
        for identifier in search(args.search, args.rows):
            print(identifier)
        return

    args.cache_dir.mkdir(parents=True, exist_ok=True)
    for identifier in args.identifiers:
        found = smallest_pdf(identifier, args.max_mb)
        if not found:
            print(f"=== {identifier}: no PDF under {args.max_mb} MB")
            continue
        name, size = found
        target = args.cache_dir / name
        if not target.exists():
            with urllib.request.urlopen(
                DOWNLOAD.format(identifier=identifier, name=name), timeout=TIMEOUT
            ) as response:
                target.write_bytes(response.read())
        print(f"=== {identifier} | {name} | {size / 1e6:.1f} MB")
        print(f"    page 1: {page_one_text(target)[:300]}")


if __name__ == "__main__":
    main()
