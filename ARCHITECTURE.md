# OpenClef architecture

This document explains how OpenClef is put together and why. For what it does and how to run it,
see the [README](README.md).

## The pieces

```mermaid
flowchart LR
    browser["Browser<br/>SvelteKit SPA + pdf.js"]
    subgraph app["App container"]
        api["FastAPI<br/>API + static SPA"]
    end
    subgraph worker["Worker container"]
        dramatiq["Dramatiq worker<br/>thumbnails, viewing copies,<br/>lookups, backups"]
    end
    pg[("PostgreSQL<br/>metadata, accounts,<br/>full-text index")]
    redis[("Redis<br/>job queue, session<br/>revocations, rate limits")]
    store[("Storage<br/>local volume or S3")]
    idp["OIDC provider<br/>(optional)"]

    browser -- "HTTPS, session cookie" --> api
    api --> pg
    api --> redis
    api --> store
    redis -- "jobs" --> dramatiq
    dramatiq --> pg
    dramatiq --> store
    browser -. "sign-in redirect" .-> idp
    api -. "code exchange, JWKS" .-> idp
    mb["MusicBrainz<br/>(lookups)"]
    api -. "work search" .-> mb
    dramatiq -. "background lookups" .-> mb
```

One image runs both the API and the worker; only the command differs. The API serves the compiled
SvelteKit app as static files from the same origin, so there is no CORS configuration and a single
port to expose.

## Data model

- An **arrangement** is one piece of music as the library knows it: title, composers, arrangers,
  instruments, key, period, difficulty, tags, and catalogue details from MusicBrainz. There is
  deliberately no separate "work" layer: two arrangements of the same title are told apart by their
  instrumentation and arranger, the way musicians already do.
- A **part** is one PDF belonging to an arrangement: the full score, the cello part, a piano
  reduction. The first part uploaded is the arrangement's cover. A part can carry a **page flow**
  (the order to play its pages in, for repeats) and a lighter **viewing copy** when its scan is too
  heavy for a tablet.
- A **track** is a recording or MIDI file on an arrangement, optionally pinned to one of its parts.
- **Annotations** are per user, per part and page, and either private or general (shown to everyone
  who opens the part). Every save keeps a revision, and a save names the revision it was based on,
  so two devices editing the same page merge instead of overwriting each other.
- A **setlist** is an ordered list of entries, each a piece and the part it opens.

Every arrangement field records where its value came from (`field_origins`: user, PDF, file name,
MusicBrainz), so a lookup can never overwrite something a person typed.

## Who sees what

**The library is shared.** Every member of a server sees, plays and edits every piece, its parts,
tracks and details; `added_by` records who added a piece, for reference only. Deleting a piece is
for admins, since it disappears for everyone. **Setlists are personal**: a setlist is seen by its
owner and by the people and groups it is shared with, to view or to contribute (add and reorder).
Only its owner renames, shares or deletes it, and being an admin grants nothing here: admins
manage accounts, not other people's music.

All of that lives in one module, `services/access.py`, whose functions return SQL conditions. The
library list, search, facet counts, the detail page, file and thumbnail downloads, tracks and
setlists all filter on them, so no endpoint decides visibility for itself. A hidden setlist answers
404 rather than 403, so its existence doesn't leak.

A setlist entry has a stable id and outlives its piece. Deleting a piece marks its entries as
removed (with the title it had and who removed it) instead of refusing, and restoring the piece
relinks them. Saving a running order sends existing entries back by id along with when the list
was loaded, so a save from a stale screen is refused (409) instead of dropping entries added since.

Deleting an account keeps the library intact: pieces just lose their "added by". Setlists shared
with someone, and groups with other members, are handed to a new owner the admin picks from a plan
(suggested as someone who already holds them); the delete works the plan out again under its locks,
so something shared since the plan was shown is kept rather than lost.

## Deleting and restoring

Nothing is erased at once. Pieces, parts, setlists and tracks get a `deleted_at`, and every read
path filters on it through the same access functions. A part or track hidden with its piece has no
`deleted_at` of its own, so it comes back when the piece is restored. After 30 days a housekeeping
loop in the worker purges the rows and queues their files in `storage_purges` for erasure. Row
deletes cascade in the database, but files don't, so every purge path collects the storage keys
before deleting.

The same loop writes **backups**: `pg_dump` plus a manifest of every stored file with its size and
SHA-256, every few hours and only when the tables changed. A backup restores into an empty install
from the setup screen. The restore checks the archive's schema revision against the code, takes an
exclusive lock on every table, refuses if any holds a row, and runs `pg_restore` in one
transaction. On start, the app and worker refuse to run against a database migrated past the code
they carry, so rolling back an image without its migration fails loudly instead of corrupting
data.

## Upload pipeline

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant S as Storage
    participant D as PostgreSQL
    participant Q as Redis
    participant W as Worker

    B->>A: POST /arrangements/upload (multipart)
    Note over A: reject early on Content-Length
    A->>A: check %PDF- magic, size, SHA-256, page count (pypdf)
    A->>S: stream file to scores/{arrangement}/{part}.pdf
    A->>D: insert arrangement + part, commit
    A->>Q: enqueue render_thumbnail(part)
    A-->>B: 201 with the new arrangement
    Q->>W: job
    W->>S: read PDF, write thumbnails/{part}.png
    W->>D: set part.thumbnail_storage_key
```

Decisions worth calling out:

- **Validate before storing, store before committing.** Starlette spools the upload to a temporary
  file, so the handler reads it once to check the signature, size and hash, lets pypdf inspect the
  same file, then streams it to storage. Nothing holds the whole PDF in memory, and nothing reads
  it back from storage. If the database commit fails, the stored file is deleted.
- **Oversized uploads are refused before the body is read.** A small ASGI middleware rejects on
  `Content-Length`; the handler re-checks the real byte count for chunked uploads.
- **The job is queued after the commit,** so the worker can never pick up a part that doesn't exist
  yet. If the part is deleted while its thumbnail renders, the worker removes the orphaned PNG.
- **The worker owns its event loop.** Each job runs under its own `asyncio.run()` with a fresh
  database engine and storage client, because asyncpg connections belong to the loop that opened
  them. The worker runs one process and one thread, since PDFium is not thread-safe.

## Search

Postgres does the searching. A generated `tsvector` column over title, subtitle, alternative
titles, composers, arrangers and instrumentation has a GIN index. Each word of the query becomes a
prefix term (`moon:*`), so results narrow while the user is still typing. Only word characters
reach `to_tsquery`, so user input can't inject query operators.

Facet counts (instrument, composer, key, period, difficulty, tag) apply every active filter
**except their own**. After choosing "Romantic", the period facet still lists the other periods,
which is what lets someone change their mind with one click instead of clearing filters.

## Reading scores in the browser

The viewer uses pdf.js directly, without a wrapper component. Each page renders once, at the
screen's pixel density, into an off-screen canvas; turning a page copies that canvas to the
visible one. After every turn the neighbouring pages render ahead. Renders run one at a time to
keep memory flat on tablets, and the cache is rebuilt when the window size or fullscreen state
changes. pdf.js and its worker load only when a viewer or upload preview first needs them. In a
setlist the viewer stays mounted and keeps the neighbouring pieces open, so turning past the last
page lands on the next piece without a reload.

The features on top are kept as pure rules with their own tests, separate from the drawing:
half-page turns (`lib/viewer/half-turn.ts`, split in a gap between lines found by scanning the
rendered page for ink-free rows), page flows, two-page spreads, learned pedal keys, Pencil-only
drawing, and dark pages (darkened pixel by pixel, falling back to a CSS filter on slow devices).

Large scans are the one problem the browser can't solve: pdf.js decodes an image at its full size,
and a 1200-dpi page is over a gigabyte of pixels, enough for iOS to kill the tab. The worker makes
a viewing copy instead, resampling images in strips (fax-encoded scans stay one bit per pixel, and
thin lines survive), and the viewer opens that copy while downloads still serve the original.

## Offline

A service worker keeps only the app shell (the built assets and the page), never the API, so
sign-in and SSO always reach the server. A setlist saved for offline use is a separate cache the
page manages itself: every part's PDF, its notes and the setlist, plus a manifest in local storage.
Notes written offline go to a per-part queue on the device and are saved, merged against the
server's latest revision, when it answers again. Signing out clears all of it, even offline.

## Practice tracks

Track files are served with HTTP Range support (206 answers), which Safari needs to play and seek
audio. The format is decided from the file's first bytes, never from its name or the browser's
claim. Recordings play through one `<audio>` element kept at the layout level, so playback survives
navigation; speed changes keep the pitch. MIDI plays through spessasynth's synthesizer in an
AudioWorklet with the GeneralUser GS soundfont. The worklet and the 8 MB soundfont are fetched at
build time (pinned and checked by SHA-256), kept out of the offline shell, and loaded only when
someone first plays a MIDI file. The player's rules (voice names from MIDI channels and track
names, mute and solo, the A-B loop) are pure functions with their own tests.

The upload preview uses the same pdf.js copy to suggest a title, composer and key. Engraving tools
such as LilyPond set music symbols in a music font, and those glyphs reach pdf.js as control
characters or as letters ("pp" for pianissimo), often larger than the real title. The suggestion
code drops those pieces before grouping text into lines, requires real words for a title, prefers
centred lines, and recognises German key names. It is tested against reproductions of real
engraved title pages.

## Accounts and sign-in

- **Sessions** are signed cookies (`itsdangerous`) carrying the user id and a random session id.
  Redis holds only revocations, so a normal request needs no session lookup, and losing Redis
  forgets revocations and rate-limit counters but signs nobody in or out.
- **Passwords** are hashed with Argon2id plus a per-install pepper, and rehashed transparently when
  the cost parameters change. Sign-in is rate-limited per username with a token bucket in Redis.
- **OIDC single sign-on** is optional and provider-agnostic:
  - authorization-code flow with PKCE, `state` and `nonce`, all held in a 10-minute signed cookie,
    so the server keeps no login state between redirect and callback;
  - the ID token's signature is checked against the provider's JWKS (refetched once if keys
    rotate), then its issuer, audience, expiry and nonce;
  - accounts are matched on the provider's `sub` claim only, never on email or username. A name
    clash gets a suffix instead of attaching to an existing account, and linking an existing
    password account is an explicit action by its signed-in owner;
  - membership of a configured group grants admin, and leaving it never demotes, so a change at
    the provider can't lock out the break-glass admin.

## Storage

Storage is a small async protocol (`put`, `get`, `get_range`, `delete`, `head`, `exists`, `ping`)
with two backends: a local directory and any S3-compatible service. With S3, thumbnails go through a local
LRU cache, because a library grid requests dozens of them at once. Object keys are deterministic
(`scores/{arrangement}/{part}.pdf`, `thumbnails/{part}.png`, `tracks/{arrangement}/{track}.{ext}`),
so the database never stores paths that depend on the backend.

## Testing

- The backend suite (pytest) runs against a **real** PostgreSQL, Redis and S3 server. Locally,
  testcontainers starts them; in CI, GitLab job services provide them through `OPENCLEF_TEST_*`
  variables. Constraints, the generated search column and S3 behaviour are not things a mock can
  prove.
- The thumbnail worker is tested through Dramatiq's stub broker with a real worker thread.
- OIDC is tested against an in-process fake provider with its own signing key, discovery document,
  key set and token endpoint, including forged signatures, wrong audience, expired tokens, replayed
  nonces and state mismatches.
- MusicBrainz is tested against trimmed real answers stored as fixtures, never the live service.
- The frontend runs svelte-check and Vitest. The rules behind the viewer, notes, offline sync and
  the player are pure modules, so most of the behaviour is tested without a browser; new rules are
  checked by mutation testing (break the code, confirm a test fails).
- Features that only a browser can show (playback, page turns, pedals, offline) are drilled in a
  real browser against a locally built image before release.
- Test PDFs and audio are generated in the tests. No real scores or recordings are stored in the
  repository.

## Deployment shape

The reference deployment runs on a small Kubernetes cluster managed with Flux: one API Deployment,
one worker Deployment, a private Redis, a shared PostgreSQL, and an S3-compatible object store.
Releases are semantic-version tags; an image tag in the app repository is the whole release
process. Liveness checks a dependency-free endpoint, while readiness checks the database, Redis and
storage, so a brief database outage takes the pod out of rotation without restarting it.
