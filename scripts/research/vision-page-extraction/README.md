# Vision page extraction — the measurement harness

What this is for: deciding whether a vision model can read a **title and composer
off page 1 of a score that has no text layer**, and what it costs. It backs the
research ticket concluded in v0.48.x; the numbers below are the ones that decided
the provider design.

The app already extracts title, composer and key from a PDF's Info dictionary and
first page text layer, in the browser (`frontend/src/lib/pdf/inspect.ts`). Scans
have no text layer, so they get a preview and nothing else — that gap is the only
territory a vision model can win, and these scripts measure how far it actually
gets, against a baseline that costs nothing.

## What it needs

- `pypdfium2` and `Pillow` (both backend dependencies; `backend/.venv` has them)
- `tesseract` and `pdftotext` (poppler) for the baseline and for sample triage
- any Ollama endpoint for the model under test — a local one on its usual port,
  or a remote one forwarded to a free local port

No score PDFs are committed here. `fetch_samples.py` rebuilds the public half of
the test set from its sources, and `groundtruth.json` records exactly where each
page came from.

## The test set

21 pages, page 1 of each source, transcribed as *printed on the page* — not from
catalogue metadata, because the two disagree (the Bach page prints `SONATA IV.`,
not "Violin Sonata No. 4").

| class | n | where from |
|---|---|---|
| `typeset` — has a text layer | 11 | 8 Mutopia engravings, 3 pages of a local two-piano arrangement |
| `scan-titlepage` — a real scanned title page | 2 | archive.org, 19th-century editions |
| `scan-cover-portrait` — portrait/advertising cover | 1 | archive.org |
| `scan-catalogue`, `scan-series-cover`, `scan-blank-stamped`, `scan-lowcontrast`, `scan-musicpage`, `scan-colour-cover`, `scan-cover-unverified` | 7 | archive.org |

The last seven have no score title page at all. They are in the set on purpose:
they are what a real upload looks like when it is not a clean title page, and
what matters there is whether the engine stays quiet or answers confidently and
wrongly.

## Running it

```bash
PAGES=/tmp/pages
VENV=../../../backend/.venv/bin/python     # for pypdfium2 and Pillow

# 1. render page 1 of every source PDF at 200 dpi (gray) + a top-40% crop
$VENV render_pages.py $PAGES --dpi 200 sources/*.pdf

# 2. one manifest line per image
$VENV build_manifest.py manifest.jsonl --pages $PAGES

# 3. the baseline (seconds) and the model under test (~30 s/page on CPU)
$VENV run_tesseract.py manifest.jsonl tesseract.jsonl
$VENV run_ollama.py manifest.jsonl vision.jsonl --model glm-ocr:latest --mode json

# 4. score it
$VENV analyse.py vision.jsonl
$VENV presence.py vision.jsonl
```

Reaching a remote or in-cluster Ollama: forward the service to a free local port
and pass `--url http://127.0.0.1:<port>`; confirm `/api/tags` answers before
trusting any number. Do not assume the usual port is the engine you think it is.

## What it measured

The numbers below come from the run of 42 requests behind the ticket, and the
prompt in the measured run carried one extra line — the key list — which this
directory no longer ships (see the lessons). Everything else is the same shape,
so treat the key-signature row as the only affected one, and re-measure rather
than assume if that matters: two commands against the harness reproduce the whole
table.

Page level, best of full page and crop (a single request does worse; see below):

| class | title | composer |
|---|---|---|
| typeset | 11/11 | 9/10 |
| scan title page | 2/2 | 2/2 |
| portrait/ad cover | 0/1 | 0/1 |

Tesseract on the same images, scored as "is the string present in the OCR text":

| class | title | composer |
|---|---|---|
| typeset | 22/22 runs | 20/22 runs |
| scan title page | 0/4 runs | 2/4 runs |

The baseline recovers the *strings* of a typeset page as well as the vision model
does, in about a second, and fails in exactly the same place on decorative scan
titles. It cannot choose which string is the title, which is the whole job — but
for any page that already has a text layer the browser extractor beats both, for
free. **Presence is not selection; do not read that table as "tesseract is as
good".**

Latency, on a CPU-only node: a page the engine has not seen before takes ~30-35 s
(median 34.4 s for a 200 dpi full page), and the *same image again* takes 1-4 s.
That is image caching, and it is the whole cost model for a provider — every
upload is the slow case. **Run a same-image control before believing any latency
claim:** an OCR-shaped prompt looked 10x faster than a JSON-shaped one on the
first attempt, and the cause was simply the images having been sent minutes
earlier.

## Lessons the harness encodes

- **Never put an answer vocabulary in the instruction.** Asking for a
  `key_signature` while supplying the key list produced that entire list as the
  field value in 31 of 42 runs. Ask a short question, then validate in code.
- **Cap `num_predict`.** The engine's default is unlimited; that is what makes a
  vision model loop on a sparse page until its context fills. With a 512-token
  cap, 0 of 42 runs hit the cap and none hung.
- **Cap the image on the long edge (~2200 px).** Nothing above that reaches the
  model, so a 1200 dpi 1-bit render is just a slower 200 dpi one.
- **A page's declared size is not trustworthy.** One export declared
  9921x14031 pt, which at 200 dpi is 1.07 gigapixels; `render_pages.py` caps and
  reports the dpi it actually achieved rather than handing that to an image
  library.
- **Crop is a retry, not a default.** The crop wins on some pages and loses on
  others, and every retry costs another full inference.
- **Expect the specific mistakes:** the centred poet under a title is not the
  composer, an "Arr. <name>" credit line is not a composer when no composer is
  printed, and on a publisher's cover the list heading becomes the title and the
  publisher's name the composer. A suggestion UI must be able to be dismissed.
- **Watch for silent zeros.** A failed OCR pass and a page with no text look
  identical in a result file, so `run_tesseract.py` records the exit code and
  turns a non-zero one into an `error` line, and `analyse.py` reports failures
  separately. The same instinct applies to the model runs: a null answer is data,
  a broken request is not.
- **Count malformed replies rather than trusting one.** The same prompt produced
  valid JSON in 41 of 42 measured runs, and one reply in three on a later spot
  check came back with unquoted keys inside a ```json fence. A pipeline has to
  log `json_ok` false and carry on; a single successful run proves nothing about
  the shape.
- **Keep the rendered pages off macOS `/tmp`.** It is a symlink, and leptonica
  refuses to open a file under it ("failed to open locally with tail"), which
  costs an hour if you read the empty output as a finding. Any real directory
  works.

## Swapping the model

`run_ollama.py --model` takes any vision model the endpoint serves, and the
scoring scripts do not care which one answered. To evaluate a stronger model:
import or pull it, point `--model` at it, rerun steps 3 and 4, and compare the
same three views. The `groundtruth.json` file is what makes that a one-command
comparison rather than a new experiment.

## Layout

| file | what it does |
|---|---|
| `groundtruth.json` | the 21 pages: class, source, what the page prints, what a usable answer looks like |
| `render_pages.py` | page 1 → PNG, gray or 1-bit, full page and crop, capped and honest about the dpi |
| `build_manifest.py` | ground truth + rendered pages → the run manifest |
| `run_ollama.py` | one request per page image; JSON or plain-OCR prompt shape; JSONL log |
| `run_tesseract.py` | the same pages through Tesseract, scored for string presence |
| `analyse.py` | per run, per class, page level, confident-wrong, runtime |
| `presence.py` | read vs select — could it see the answer, even when it did not use it? |
| `fetch_samples.py` | search and fetch public-domain scan samples from archive.org, with triage |
| `contact_sheet.py` | stack page images for reading ground truth by eye |
| `scoring.py` | the shared matching rules, used by every script that scores |
| `test_scoring.py` | unit tests for those rules |
