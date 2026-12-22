"""Tesseract over the same page images, as the cheap baseline.

    run_tesseract.py <manifest.jsonl> <out.jsonl> [--limit N] [--psm 6]

For each page: OCR it and ask whether the ground-truth title and composer appear
in the text at all. That is the honest bar for an OCR-first pipeline, because a
later step (rules or a text model) can only select from what OCR produced. It is
a weaker claim than "the composer was named correctly" and the write-up must not
present it as one.

Tesseract runs locally, in about a second per page, so this is the baseline
every hosted or self-hosted vision call has to beat to be worth its latency.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

from scoring import present

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--groundtruth", type=Path, default=HERE / "groundtruth.json")
    parser.add_argument("--psm", default="6", help="Tesseract page segmentation mode")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    truth = json.loads(args.groundtruth.read_text())
    entries = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()]
    if args.limit:
        entries = entries[: args.limit]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("a") as log:
        for index, entry in enumerate(entries, 1):
            began = time.monotonic()
            result = subprocess.run(
                ["tesseract", entry["image"], "-", "--psm", args.psm],
                capture_output=True,
                text=True,
                # Tesseract can emit a stray byte on stderr (seen on one scan);
                # a decoded log line is worth more than a crashed run.
                errors="replace",
            )
            meta = truth[entry["id"]]
            text = result.stdout
            record = {
                **entry,
                "engine": "tesseract",
                "ms": int((time.monotonic() - began) * 1000),
                "returncode": result.returncode,
                "chars": len(text),
                "title_seen": present(meta.get("printed_title"), text),
                "composer_seen": present(meta.get("printed_composer"), text),
                "text": text[:4000],
            }
            if result.returncode != 0:
                # Never let a failed OCR look like a page with no text: an
                # unreadable path or a broken install would otherwise produce a
                # tidy table of zeros and a wrong conclusion.
                record["error"] = (result.stderr or "").strip()[:400]
            log.write(json.dumps(record) + "\n")
            log.flush()
            outcome = record.get("error") or (
                f"chars={record['chars']} title_seen={record['title_seen']} "
                f"composer_seen={record['composer_seen']}"
            )
            print(
                f"[{index}/{len(entries)}] {entry['id']} {entry['variant']} -> {record['ms']}ms {outcome}"
            )
            if record.get("error"):
                print(f"    tesseract failed: {record['error'].splitlines()[0]}")


if __name__ == "__main__":
    main()
