"""Ask a vision model about each page image, one request per manifest line.

    run_ollama.py <manifest.jsonl> <out.jsonl> [--url URL] [--model M]
                  [--mode json|ocr] [--timeout S] [--max-tokens N] [--limit N]

Manifest lines are objects; the fields this script reads are ``id`` and
``image`` (absolute path), and every other field is copied into the log line
unchanged. One JSON line is appended per run, so a long run can be inspected
while it continues and a crashed run keeps what it had.

Two prompt shapes are supported:

``json``  ask for a small JSON object (title, composer, arranger, key_signature)
          and parse it. Note the lessons: never include an answer vocabulary
          (an enum list handed to the model came straight back as the field
          value in 31 of 42 measured runs), and validate every field in code
          afterwards instead.
``ocr``   transcribe the page and let a later step select the fields.

``options.num_thread`` is sent per request because the engine sizes its thread
pool from the host core count and ignores the container limit, and
``num_predict`` is capped because the default is unlimited: an uncapped
vision model can loop on a sparse page until the context fills.

``--url`` defaults to a local Ollama. To reach one elsewhere, forward it to a
free local port and pass that (a cluster service, for example), and confirm the
endpoint with ``/api/tags`` before trusting any measurement.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = None

# Nothing above this reaches the model usefully, so a bigger render only costs
# bandwidth: a 1-bit 1200 dpi scan collapses into a 200 dpi one after the cap.
MAX_LONG_EDGE = 2200

JSON_PROMPT = """You are reading page 1 of a piece of sheet music.
Return ONLY a JSON object, no prose, with exactly these keys:
{"title": string|null, "composer": string|null, "arranger": string|null, "key_signature": string|null,
 "confidence": {"title": 0-1, "composer": 0-1}}
Use the title and composer actually printed on this page. If a field is not printed, use null.
Validate key_signature against the project's key enum in code, not here."""

OCR_PROMPT = "OCR this page. Transcribe all printed text, top to bottom, exactly as written."


def encode(image_path: Path) -> tuple[str, int, int]:
    """PNG-encode the image, capped on the long edge. -> (base64, width, height)."""
    image = Image.open(image_path)
    scale = min(1.0, MAX_LONG_EDGE / max(image.size))
    if scale < 1.0:
        image = image.resize((int(image.width * scale), int(image.height * scale)))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode(), image.width, image.height


def ask(url: str, model: str, prompt: str, image_b64: str, max_tokens: int, timeout: int) -> dict:
    body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "images": [image_b64],
            "stream": False,
            "keep_alive": "30m",
            "options": {
                "temperature": 0,
                "num_predict": max_tokens,
                "num_thread": 8,
                "num_ctx": 8192,
            },
        }
    ).encode()
    request = urllib.request.Request(
        f"{url.rstrip('/')}/api/generate", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def parse_json_object(text: str) -> dict | None:
    """The first {...} block in the reply, or None if there is not a valid one."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--url",
        default="http://127.0.0.1:11434",
        help="Ollama base URL (default: a local Ollama on its usual port)",
    )
    parser.add_argument("--model", default="glm-ocr:latest")
    parser.add_argument("--mode", choices=["json", "ocr"], default="json")
    parser.add_argument("--timeout", type=int, default=300, help="seconds, client side")
    parser.add_argument("--max-tokens", type=int, default=512)
    parser.add_argument("--limit", type=int, default=0, help="stop after N runs (0 = all)")
    args = parser.parse_args()

    prompt = JSON_PROMPT if args.mode == "json" else OCR_PROMPT
    entries = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()]
    if args.limit:
        entries = entries[: args.limit]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("a") as log:
        for index, entry in enumerate(entries, 1):
            image_b64, width, height = encode(Path(entry["image"]))
            record = {
                **entry,
                "model": args.model,
                "prompt_mode": args.mode,
                "px": f"{width}x{height}",
                "png_bytes": len(image_b64) * 3 // 4,
                "started": time.strftime("%H:%M:%S"),
            }
            began = time.monotonic()
            try:
                answer = ask(args.url, args.model, prompt, image_b64, args.max_tokens, args.timeout)
                record.update(
                    {
                        "ms": int((time.monotonic() - began) * 1000),
                        "http": 200,
                        "done_reason": answer.get("done_reason"),
                        "eval_count": answer.get("eval_count"),
                        "prompt_eval_count": answer.get("prompt_eval_count"),
                        "raw": answer.get("response", ""),
                    }
                )
                # "length" means the cap was reached: on a sparse page that is
                # the runaway the cap exists to stop.
                record["hit_cap"] = record["done_reason"] == "length"
                if args.mode == "json":
                    parsed = parse_json_object(record["raw"])
                    record["json_ok"] = parsed is not None
                    record["parsed"] = parsed
            except urllib.error.URLError as exc:
                record.update(
                    {"ms": int((time.monotonic() - began) * 1000), "error": f"URLError: {exc}"}
                )
            except Exception as exc:
                record.update(
                    {
                        "ms": int((time.monotonic() - began) * 1000),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
            log.write(json.dumps(record) + "\n")
            log.flush()
            outcome = record.get("error") or (
                f"{record['ms'] / 1000:.1f}s {record.get('eval_count')} tok "
                f"{record.get('done_reason')} json={record.get('json_ok')}"
            )
            print(f"[{index}/{len(entries)}] {entry['id']} {entry.get('variant', '')} -> {outcome}")


if __name__ == "__main__":
    main()
