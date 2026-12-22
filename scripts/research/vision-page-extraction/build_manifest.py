"""Expand groundtruth.json into the run manifest the model runner consumes.

    build_manifest.py <out.jsonl> --pages <rendered_pages_dir> [--pages ...]
                      [--groundtruth groundtruth.json] [--variant full|crop|both]

Every image whose name starts with a ground-truth key becomes one manifest line,
so the directory of rendered pages can hold more images than the test set (a
second rendering, a variant) without polluting a run. A ground-truth key with no
matching image is reported, because a silently skipped page is how a test set
quietly shrinks.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--pages", action="append", required=True, type=Path)
    parser.add_argument("--groundtruth", type=Path, default=HERE / "groundtruth.json")
    parser.add_argument("--variant", choices=["full", "crop", "both"], default="both")
    parser.add_argument("--dpi", type=int, default=200, help="as passed to render_pages.py")
    parser.add_argument(
        "--crop-percent", type=int, default=40, help="as rendered, e.g. 40 for top40"
    )
    args = parser.parse_args()

    truth = json.loads(args.groundtruth.read_text())
    full = f"@{args.dpi}.png"
    crop = f"@{args.dpi}-top{args.crop_percent}.png"
    suffixes = {
        "full": [(full, "full")],
        "crop": [(crop, "crop")],
        "both": [(full, "full"), (crop, "crop")],
    }[args.variant]

    rows, missing = [], []
    for page_id, meta in truth.items():
        if page_id.startswith("_"):
            continue
        found = False
        for directory in args.pages:
            for suffix, variant in suffixes:
                image = directory / f"{page_id}{suffix}"
                if not image.exists():
                    continue
                found = True
                rows.append(
                    {
                        "id": page_id,
                        "class": meta["class"] if variant == "full" else f"{meta['class']}+crop",
                        "variant": variant,
                        "image": str(image),
                        "scored": meta["scored"],
                        "expects": meta["expects"],
                    }
                )
        if not found:
            missing.append(page_id)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    print(f"{len(rows)} runs -> {args.out}")
    if missing:
        # Common when running a subset: one missing page is how a test set
        # quietly shrinks, so say which pages were not exercised at all.
        print(
            f"  {len(missing)} ground-truth page(s) have no rendered image in "
            f"these --pages dirs (untested, not passed): {', '.join(missing)}"
        )


if __name__ == "__main__":
    main()
