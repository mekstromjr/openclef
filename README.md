# OpenClef

A self-hosted sheet music library for families and small ensembles. Upload your PDFs once, find
them by title, composer, instrument or key, and play from them in the browser: page turns by tap
or Bluetooth pedal, pencil notes on the score, setlists that work offline, and practice tracks
that slow down without changing pitch.

![The OpenClef library: a grid of score covers with filters for instrument, composer, key and period](assets/readme/library.png)

Everyone on a server shares one library, so nobody emails PDFs around before a rehearsal. Setlists
stay personal and can be shared with people or groups. OpenClef reads PDFs; it is not a notation
editor.

**Status:** in active development and in regular use by its maintainer. Releases are tagged
often, and the database migrates itself on start.

Developed on a self-hosted GitLab; this GitHub repository is a read-only mirror. Issues and pull
requests are not accepted here.

## Features

**Library**
- Search as you type over titles, composers, arrangers and instruments: "moon" already finds
  "Moonlight Sonata".
- Filters for instrument, composer, key, period, difficulty and tag, with live counts. A filter
  keeps showing its alternatives, so switching from Piano to Cello is one click.
- Grid or list view; every filtered view lives in the URL, so it can be bookmarked or shared.
- A piece holds several parts: the full score, the cello part, a piano reduction. All 30 key
  signatures, spelled the way they're printed (G-flat major is not F-sharp major).
- Deleted pieces, parts, setlists and tracks wait 30 days in **Recently deleted**, where anyone
  can bring them back with one click.

**Adding music**
- Drag in one PDF or a whole stack. Page 1 previews beside the form, which fills in title,
  composer and key from the PDF's metadata and its first page (English and German key names:
  "in G-flat major", "Ges-Dur").
- **Find details** looks the piece up on [MusicBrainz](https://musicbrainz.org) and offers its
  catalogue number, year, lyricist and links. It never overwrites what someone typed. A stack of
  uploads can be looked up in the background, with a notification when the suggestions are ready.
- Huge scans (a 1200-dpi, 260-page oratorio) get a lighter viewing copy made in the background,
  so phones and tablets can open them; downloads still give the original.

**Reading and performing**
- One page or two side by side, fitted to the screen and sharp on high-density displays.
  Neighbouring pages render ahead, so turns are instant.
- Turn with a tap, a swipe, the keyboard or a **Bluetooth page-turn pedal**, including pedals that
  send unusual keys (learned once per device).
- **Half-page turns**: the first press shows the top of the next page above the bottom of this
  one, split in a gap between lines of music, so you can read ahead across the turn.
- **Page flows** for repeats and codas: set the order once ("1, 2, 3, 2, 4") and the turns follow it.
- **Dark scores**: white notes on black, with coloured marks kept in their colours.
- **Pencil notes** over the score, private or for everyone who plays the piece, with a pen,
  highlighter and eraser. An Apple Pencil mode lets the Pencil write while fingers turn pages.
  Notes made offline are kept on the device and saved when the server answers again, and a part
  can be downloaded with its notes drawn in.
- A **metronome**, **tuner** and **pitch pipe** in the viewer's Tools panel, which also stays in
  fullscreen.

| Pencil notes on the score | Setlist player with the running order |
|---|---|
| ![Clair de Lune in the viewer with red pencil marks and the drawing toolbar](assets/readme/notes.png) | ![The setlist player with the list of pieces open beside Heidenröslein](assets/readme/setlist-player.png) |

**Setlists**
- Put pieces in running order for a rehearsal, service or recital, choosing which part each one
  opens. Share a setlist with people or groups to view it, or to add and reorder pieces.
- Play straight through: past the last page of one piece comes the first page of the next,
  already open.
- **Offline performance mode**: save a setlist on the device, then play it fullscreen with no
  network and the screen kept on.

**Practice tracks**
- Put a recording or a MIDI file on a piece or on one of its parts. A play button on the library
  card answers "which arrangement is this?" without opening it.
- A player that keeps going while you browse, with speeds from 50% to 125% that keep the pitch,
  and an **A-B loop** for one passage.
- **MIDI plays in the browser** with a General MIDI soundfont: mute your own line to play along,
  or solo it to learn it. The tracks for the part on screen are in the viewer's Tools panel, so
  they work in fullscreen and the pedal still turns pages.

| Practice track in the viewer's Tools panel | Dark scores |
|---|---|
| ![The Tools panel's Tracks tab playing a MIDI file at 75% with an A-B loop and the soprano muted](assets/readme/practice-tracks.png) | ![Heidenröslein shown as white notes on black](assets/readme/dark-score.png) |

**Accounts and running it**
- Native accounts (Argon2id, rate-limited sign-in) and optional single sign-on with any OpenID
  Connect provider (Authentik, Keycloak, Google...), with an admin group mapping. Password
  accounts remain as break-glass.
- Notifications when a setlist or group is shared with you, a piece on your setlist is deleted
  or restored, or background lookups finish.
- **Built-in backups**: a database dump and file manifest every 6 hours (only when something
  changed), kept 30 days, downloadable from Settings. A fresh install can be restored from one
  in the setup screen. The app refuses to start against a database newer than itself.
- Works on phones and tablets; tested most on iPad.

| Upload with a live preview | Search as you type |
|---|---|
| ![Upload dialog showing page 1 of a Chopin étude and the title, composer and G-flat major key filled in from the PDF](assets/readme/upload.png) | ![Searching "chop" narrows the library to two Chopin études](assets/readme/search.png) |

![Turning pages of Debussy's Clair de Lune in the score viewer](assets/readme/page-turn.gif)

## Quick start (Docker Compose)

```bash
git clone https://github.com/mekstromjr/openclef.git
cd openclef
cp .env.example .env
docker compose up -d
```

Open <http://localhost:8000> and sign in with the development admin from `.env.example`
(`admin` / `password`). Those values are deliberately weak and for local use only: the
stack listens on this computer only, and in dev mode sessions are signed with a random
key that changes on every restart.

The stack runs four containers: the app (API plus the web interface, which runs migrations on
start), a background worker, PostgreSQL and Redis. Uploaded files are stored in the
`openclef-data` volume by default.

### Try it with a demo library

[`scripts/seed_demo.py`](scripts/seed_demo.py) fills an empty instance with eight public-domain
engravings from the [Mutopia Project](https://www.mutopiaproject.org) (Bach, Chopin, Debussy,
Schubert), with full metadata. It uses only the Python standard library:

```bash
OPENCLEF_PASSWORD=password python3 scripts/seed_demo.py --url http://localhost:8000 --username admin
```

The screenshots in this README come from that demo library.

## Configuration

Everything is configured with `OPENCLEF_*` environment variables. The ones you will touch first:

| Variable | Purpose |
|---|---|
| `OPENCLEF_SECRET_KEY`, `OPENCLEF_PEPPER` | Session signing key and password pepper. **Required in production.** |
| `OPENCLEF_STORAGE_BACKEND` | `local` (a volume) or `s3` (any S3-compatible store: AWS, Garage, MinIO, R2) |
| `OPENCLEF_OIDC_ISSUER`, `_CLIENT_ID`, `_CLIENT_SECRET`, `_REDIRECT_URI` | Set all four to show a "Sign in with ..." button for any OpenID Connect provider |
| `OPENCLEF_OIDC_ADMIN_GROUP` | Members of this group (from the `groups` claim) become admins |
| `OPENCLEF_MAX_UPLOAD_MB` | Largest file accepted (default 100) |
| `OPENCLEF_BACKUP_INTERVAL_HOURS`, `OPENCLEF_BACKUP_RETENTION_DAYS` | Built-in backups (defaults 6 and 30) |

The full list with defaults, plus the backend and frontend dev loops and the CI layout, is in
[docs/development.md](docs/development.md).

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic 2, structlog |
| Background jobs | Dramatiq on Redis: thumbnails (pypdfium2), viewing copies of large scans (pypdf, Pillow), MusicBrainz lookups, backups and housekeeping |
| PDF handling | pypdf on the server; pdf.js in the browser, drawn on canvas by OpenClef's own viewer |
| Audio | `<audio>` for recordings; [spessasynth](https://github.com/spessasus/spessasynth_lib) in an AudioWorklet with the GeneralUser GS soundfont for MIDI |
| Database | PostgreSQL 16, with a generated `tsvector` column and GIN index for search |
| Storage | Pluggable: local filesystem or S3-compatible, with a local thumbnail cache |
| Frontend | SvelteKit with Svelte 5 runes, TypeScript, Tailwind CSS 4, served as a static SPA by FastAPI; a service worker keeps the app shell for offline use |
| Auth | Argon2id + signed session cookies; optional OIDC (PKCE, verified ID tokens) |
| CI | GitLab CI: ruff + pytest against real Postgres, Redis and S3 services; svelte-check + Vitest; image build |

[ARCHITECTURE.md](ARCHITECTURE.md) explains how the pieces fit together and why.

## Development and tests

```bash
(cd backend && uv sync --locked --extra dev -p 3.12 && uv run --no-sync pytest -q)
(cd frontend && npm ci && npm run check && npm test)
```

The backend tests run against real Postgres, Redis and an S3-compatible server, started by
testcontainers locally (Docker required) and as job services in CI. See
[docs/development.md](docs/development.md) for running each piece on its own.

## Repository layout

```
backend/    FastAPI app, Alembic migrations, Dramatiq worker, tests
frontend/   SvelteKit SPA, including the in-app guides under src/routes/docs/
docs/       development notes and a frozen Astro Starlight snapshot (see docs/README.md)
scripts/    demo-library seeding
```

## Roadmap

Done: the library (upload, parts, search, viewer, accounts and SSO), sharing (one library per
server, shared setlists and groups, account deletion that hands on what others use), the
performance features above, MusicBrainz lookups, practice tracks with MIDI, and built-in backups
and restore.

Next:
- Phone polish, confirmed on real phones.
- More sources of piece details beyond MusicBrainz, and better matching of movements known by
  another name ("Clair de lune", "Air on the G String").
- A light theme for the app's own screens.
- Being explored: reading titles and key signatures from scanned pages with a vision model.

## Releases and security

Every release is listed in [CHANGELOG.md](CHANGELOG.md). To report a security problem, see
[SECURITY.md](SECURITY.md).

## License

Apache 2.0, see [LICENSE](LICENSE). The image also ships pdf.js, spessasynth and the GeneralUser
GS soundfont under their own licenses: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Demo scores and the screenshots made from them: engravings from the
[Mutopia Project](https://www.mutopiaproject.org), each released into the public domain.
