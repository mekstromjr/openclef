"""Score a run against the ground truth.

    analyse.py <runs.jsonl> [--groundtruth groundtruth.json] [--kind auto|vision|tesseract]

Prints three views, because they answer different questions:

per run          what a single request achieves (a provider usually gets one)
page level       best of the variants, i.e. what an implementation that retries
                 with the crop can reach for each page
confident wrong  answers that are non-null and wrong. These are the ones that
                 matter for a suggestion UI: an empty field costs nothing, a
                 wrong composer costs trust.

Nothing is written; the numbers go to stdout so they can be pasted into a
ticket or a README.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from scoring import composer_ok, title_ok

HERE = Path(__file__).resolve().parent


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def kind_of(path: Path, explicit: str) -> str:
    if explicit != "auto":
        return explicit
    return "tesseract" if "tesseract" in path.name else "vision"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path)
    parser.add_argument("--groundtruth", type=Path, default=HERE / "groundtruth.json")
    parser.add_argument("--kind", choices=["auto", "vision", "tesseract"], default="auto")
    args = parser.parse_args()

    truth = json.loads(args.groundtruth.read_text())
    kind = kind_of(args.run, args.kind)
    rows = load(args.run)

    print(f"# {args.run.name} ({kind}), {len(rows)} runs\n")
    print(f"{'page':44} {'variant':7} {'class':24} {'title':>6} {'composer':>9} {'ms':>8}")
    per_page: dict[str, dict[str, dict]] = {}
    for row in rows:
        meta = truth[row["id"]]
        if kind == "tesseract":
            hit_title, hit_composer = row.get("title_seen"), row.get("composer_seen")
            note = ""
        else:
            parsed = row.get("parsed") or {}
            hit_title = title_ok(meta.get("printed_title"), parsed.get("title"))
            hit_composer = composer_ok(meta.get("printed_composer"), parsed.get("composer"))
            note = "CAP" if row.get("hit_cap") else ""
        per_page.setdefault(row["id"], {})[row["variant"]] = parsed if kind != "tesseract" else {}
        print(
            f"{row['id']:44} {row['variant']:7} {row['class']:24} {hit_title!s:>6} "
            f"{hit_composer!s:>9} {row.get('ms', 0):>8} {note}"
        )

    print("\n## Scored pages, per class (title hit / composer hit / n)")
    for_class: dict[str, list[tuple[bool, bool]]] = {}
    for row in rows:
        meta = truth[row["id"]]
        if not meta["scored"]:
            continue
        if kind == "tesseract":
            hits = (bool(row.get("title_seen")), bool(row.get("composer_seen")))
        else:
            parsed = row.get("parsed") or {}
            hits = (
                title_ok(meta.get("printed_title"), parsed.get("title")),
                composer_ok(meta.get("printed_composer"), parsed.get("composer")),
            )
        for_class.setdefault(meta["class"], []).append(hits)
    for class_name, hits in sorted(for_class.items()):
        titles = sum(hit[0] for hit in hits)
        composers = sum(1 for hit in hits if hit[1])
        print(f"  {class_name:24} title {titles}/{len(hits)}  composer {composers}/{len(hits)}")

    print("\n## Page level, best of the variants present")
    paginated: dict[str, list[bool]] = {}
    for page_id, variants in per_page.items():
        meta = truth[page_id]
        if not meta["scored"]:
            continue
        if kind == "tesseract":
            title_hit = any(row.get("title_seen") for row in rows if row["id"] == page_id)
            composer_hit = any(row.get("composer_seen") for row in rows if row["id"] == page_id)
        else:
            title_hit = any(
                title_ok(meta.get("printed_title"), (parsed or {}).get("title"))
                for parsed in variants.values()
            )
            composer_hit = any(
                composer_ok(meta.get("printed_composer"), (parsed or {}).get("composer"))
                for parsed in variants.values()
            )
        paginated[page_id] = [title_hit, composer_hit]
    classes = {truth[page]["class"] for page in paginated}
    for class_name in sorted(classes):
        pages = [page for page in paginated if truth[page]["class"] == class_name]
        titles = sum(paginated[page][0] for page in pages)
        composers = sum(1 for page in pages if paginated[page][1])
        print(f"  {class_name:24} title {titles}/{len(pages)}  composer {composers}/{len(pages)}")

    if kind != "tesseract":
        print("\n## Confident wrong (non-null answer that is not the truth)")
        for row in rows:
            meta = truth[row["id"]]
            parsed = row.get("parsed") or {}
            for field, truth_value, ok in (
                (
                    "title",
                    meta.get("printed_title"),
                    title_ok(meta.get("printed_title"), parsed.get("title")),
                ),
                (
                    "composer",
                    meta.get("printed_composer"),
                    composer_ok(meta.get("printed_composer"), parsed.get("composer")),
                ),
            ):
                answer = parsed.get(field)
                if answer and not ok:
                    print(
                        f"  {row['id']} [{row['variant']}] {field}: truth={truth_value!r} got={answer[:70]!r}"
                    )

        print("\n## Runtime and shape")
        for variant in sorted({row["variant"] for row in rows}):
            times = [row["ms"] for row in rows if row["variant"] == variant and "ms" in row]
            if times:
                print(
                    f"  {variant:6} n={len(times):3} median {statistics.median(times) / 1000:6.1f}s "
                    f"max {max(times) / 1000:6.1f}s"
                )
        capped = sum(1 for row in rows if row.get("hit_cap"))
        errors = [row for row in rows if row.get("error")]
        print(f"  hit the token cap: {capped}/{len(rows)}   errors: {len(errors)}")
        for error in errors[:5]:
            print(f"    {error['id']} {error['variant']}: {error['error'][:90]}")
        if rows and "json_ok" in rows[0]:
            valid = sum(1 for row in rows if row.get("json_ok"))
            blank = sum(
                1
                for row in rows
                if (row.get("parsed") or {}).get("title") is None
                and (row.get("parsed") or {}).get("composer") is None
            )
            print(f"  valid JSON: {valid}/{len(rows)}   answered nothing: {blank}/{len(rows)}")
    else:
        # A failed OCR pass must not read as "this page has no text".
        failures = [row for row in rows if row.get("error") or row.get("returncode")]
        print(f"\n## Tesseract failures: {len(failures)}/{len(rows)}")
        for row in failures[:5]:
            print(
                f"  {row['id']} {row['variant']}: {(row.get('error') or 'nonzero exit').splitlines()[0][:90]}"
            )


if __name__ == "__main__":
    main()
