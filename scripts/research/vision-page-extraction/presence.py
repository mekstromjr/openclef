"""Read versus select: could the engine see the answer, even when it did not use it?

    presence.py <runs.jsonl> [--groundtruth groundtruth.json]

For each scored page, check whether the truth appears anywhere in the reply. The
gap between "present in the text" and "put in the right field" separates two very
different problems:

  not present   the model could not read it - a rendering, resolution or model
                quality problem, and no prompt change will fix it
  present       the model read it and then selected wrongly - a prompt-shape or
                post-processing problem, and a cheap one to fix

Measured on the vision run, every composer the model missed on a typeset page was
present in its own output, which is why the write-up calls the JSON prompt shape
the weak joint rather than the model.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scoring import composer_ok, normalise, present, title_ok

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path)
    parser.add_argument("--groundtruth", type=Path, default=HERE / "groundtruth.json")
    args = parser.parse_args()

    truth = json.loads(args.groundtruth.read_text())
    rows = [json.loads(line) for line in args.run.read_text().splitlines() if line.strip()]

    print(f"# {args.run.name}: read (anywhere in the reply) vs selected (right field)\n")
    print(f"{'page':44} {'variant':7} {'class':24} {'title':>14} {'composer':>14}")
    totals: dict[str, list[int]] = {}
    for row in rows:
        meta = truth[row["id"]]
        if not meta["scored"]:
            continue
        reply = normalise(row.get("raw") or row.get("text") or "")
        parsed = row.get("parsed") or {}
        title_read = present(meta.get("printed_title"), reply)
        composer_read = present(meta.get("printed_composer"), reply)
        title_selected = title_ok(meta.get("printed_title"), parsed.get("title"))
        composer_selected = composer_ok(meta.get("printed_composer"), parsed.get("composer"))
        bucket = totals.setdefault(meta["class"], [0] * 5)
        bucket[0] += title_read
        bucket[1] += title_selected
        bucket[2] += composer_read
        bucket[3] += composer_selected
        bucket[4] += 1
        print(
            f"{row['id']:44} {row['variant']:7} {meta['class']:24} "
            f"{title_read!s:>7}/{title_selected!s:<6} "
            f"{composer_read!s:>7}/{composer_selected!s:<6}"
        )

    print("\n## By class: title read/selected, composer read/selected (of n)")
    for class_name, (t_read, t_sel, c_read, c_sel, count) in sorted(totals.items()):
        print(
            f"  {class_name:24} title {t_read}/{t_sel} of {count}   "
            f"composer {c_read}/{c_sel} of {count}"
        )


if __name__ == "__main__":
    main()
