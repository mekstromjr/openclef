# Development and configuration

Operational detail moved out of the top-level README. For the in-app user
docs, see `frontend/src/routes/docs/`.

## Docker Compose stack

```bash
git clone https://github.com/mekstromjr/openclef.git
cd openclef
cp .env.example .env
docker compose up -d
```

`.env.example` bootstraps a dev admin (`admin` / `password`) on first run.
Those values are deliberately weak and are for local development only. Without
them, the first visit to `/setup` creates the admin account.

| Service | Image | Port |
|---|---|---|
| `app` | built locally from `Dockerfile` | 8000 |
| `worker` | same image, runs `dramatiq openclef.workers.tasks` | (none) |
| `postgres` | `postgres:16.6-alpine` | (internal) |
| `redis` | `redis:7.4-alpine` | (internal) |
| `docs` | Starlight snapshot, `--profile preview` only | 8080 |

The app container runs `alembic upgrade head` on startup (disable with
`OPENCLEF_AUTO_MIGRATE=false`) and then starts uvicorn. The worker starts once
the app is healthy, so it never runs against an unmigrated database, and
shares the app's data volume, because with the local storage backend the API
writes PDFs there and the worker reads them back to render thumbnails. Every
service restarts unless you stop it.

The image runs as an unprivileged user (uid 10001). A data volume created by a
release before v0.45.1 belongs to root: the app then stops at start-up and
prints the one-time fix, which is

```bash
docker compose down
docker compose run --rm --user root --entrypoint chown app -R 10001:10001 /app/data
docker compose up -d
```

`down` keeps the volumes, and stopping first matters: the worker waits for a
healthy app, and an app that has just failed its health checks would make that
wait give up at once.

```bash
curl http://localhost:8000/health
curl http://localhost:8000/api/v1/version
```

Tear down with `docker compose down` (add `-v` to wipe the database and data
volumes).

## Backend (Python 3.12, uv)

Dependencies are locked in `backend/uv.lock` (uv 0.11 or newer reads it). CI
and the image install exactly those versions.

```bash
cd backend
uv sync --locked --extra dev -p 3.12
uv run --no-sync ruff check src tests
uv run --no-sync ruff format src tests   # CI runs it with --check
uv run --no-sync pytest -q
uv run --no-sync uvicorn openclef.main:app --reload --port 8000
```

Point `OPENCLEF_DATABASE_URL` and `OPENCLEF_REDIS_URL` at a local Postgres and
Redis, or start them with `docker compose up -d postgres redis` (they are not
published to the host by default, so add a port mapping if you run the backend
outside Compose).

### Tests

Most of the suite runs against real services: Postgres 16 (migrations,
constraints, full-text search), Redis (session revocation, login rate limit)
and an S3-compatible server (RustFS) for the S3 storage backend. Locally these
come from testcontainers, so Docker must be running. Without Docker, those
tests skip and only the pure unit tests run. The backup and restore tests also
need `pg_dump`, `pg_restore` and `psql` 16 on `PATH`, and skip without them.

When `CI` is set (GitLab sets it), a test missing any of these fails instead of
skipping (`tests/unavailable.py`), so a pipeline can't pass without them.

To use existing services instead of testcontainers, set:

```
OPENCLEF_TEST_DATABASE_URL   postgresql+asyncpg://user:pass@host:5432/db
OPENCLEF_TEST_REDIS_URL      redis://host:6379/0
OPENCLEF_TEST_S3_ENDPOINT    http://host:9000
OPENCLEF_TEST_S3_ACCESS_KEY / OPENCLEF_TEST_S3_SECRET_KEY
```

CI does exactly this, running the three as job services (see `.gitlab-ci.yml`).

## Frontend (SvelteKit 2, Svelte 5, Node 22)

```bash
cd frontend
npm ci
npm run dev      # http://localhost:5173, proxies /api and /health to :8000
npm run check    # svelte-kit sync + svelte-check
npm run lint     # Prettier check + ESLint (npm run format writes)
npm test         # Vitest
npm run build    # static SPA in build/
```

`npm run dev` and `npm run build` first run `scripts/pdfjs-assets.mjs` and
`scripts/midi-assets.mjs`, which put pdf.js's decoders and fonts in
`static/pdfjs/<pdf.js version>/` and the MIDI synthesizer and soundfont in
`static/midi/<spessasynth version>-<soundfont hash>/` (both gitignored). The
pdf.js folder is named after its version so that a service worker still
running the previous release never answers the new pdf.js with the old one's
files. The MIDI folder changes name for the same reason: the browser keeps
those files for a year, and the synthesizer only works with its own worklet.
The soundfont (about 8 MB) is downloaded on the first run from a pinned commit
and checked against its SHA-256, then cached in `node_modules/.cache/`, so
that first run needs network access.

In production the FastAPI process serves the static build (copied to
`/app/static` in the image) and the API from a single origin, with an SPA
fallback route.

## Configuration

All runtime config is read from `OPENCLEF_*` environment variables via
Pydantic Settings. Defaults live in `backend/src/openclef/config.py`;
`.env.example` documents the common ones.

| Variable | Default | Purpose |
|---|---|---|
| `OPENCLEF_DATABASE_URL` | `postgresql+asyncpg://openclef:openclef@localhost:5432/openclef` | async SQLAlchemy URL |
| `OPENCLEF_REDIS_URL` | `redis://localhost:6379/0` | session revocation, login rate limit, Dramatiq broker |
| `OPENCLEF_ENV` | `dev` | `dev` / `staging` / `prod` |
| `OPENCLEF_VERSION` | `dev` | exposed by `/api/v1/version`; CI sets it |
| `OPENCLEF_APP_NAME` | `openclef` | the name `/api/v1/version` reports |
| `OPENCLEF_AUTO_MIGRATE` | `true` | run `alembic upgrade head` from the entrypoint |
| `OPENCLEF_PEPPER` | (none) | password-hash pepper; outside `dev` the app refuses to start without it |
| `OPENCLEF_BIND` | `127.0.0.1` | Compose only: the address the app's port 8000 is published on. Set `0.0.0.0` to reach it from other machines, after setting a real `OPENCLEF_SECRET_KEY` |
| `OPENCLEF_SECRET_KEY` | (none) | session-cookie signing key; outside `dev` the app refuses to start without it. Unset in `dev`, each process makes a random one, so sessions end on restart |
| `OPENCLEF_SESSION_MAX_AGE_DAYS` | `30` | how long a sign-in lasts, from the moment of sign-in |
| `OPENCLEF_LOGIN_RATE_LIMIT_MAX` / `_REFILL_SECONDS` | `5` / `180` | login attempts allowed per username, and the seconds until one more is allowed |
| `OPENCLEF_ARGON2_TIME_COST`, `_MEMORY_COST`, `_PARALLELISM` | `3`, `65536` (KiB), `4` | password-hash cost; lower them on weak hardware. Existing hashes are redone at the next sign-in |
| `OPENCLEF_ADMIN_USER` / `OPENCLEF_ADMIN_PASSWORD` | (none) | optional first-run admin bootstrap; set both or neither |
| `OPENCLEF_STORAGE_BACKEND` | `local` | `local` or `s3` |
| `OPENCLEF_DATA_DIR` | `/var/lib/openclef/data` | local storage root (`/app/data` in the image) |
| `OPENCLEF_S3_BUCKET`, `_ENDPOINT`, `_REGION`, `_ACCESS_KEY`, `_SECRET_KEY`, `_PATH_STYLE` | | S3-compatible storage (Garage, MinIO, AWS, ...) |
| `OPENCLEF_THUMBNAIL_CACHE_MB` | `500` | on-disk thumbnail cache, S3 backend only |
| `OPENCLEF_MAX_UPLOAD_MB` | `100` | largest file accepted per upload (PDF, track or backup archive) |
| `OPENCLEF_UPLOAD_CHUNK_BYTES` | `1048576` | read size while an upload is checked and stored |
| `OPENCLEF_THUMBNAIL_WIDTH_PX` | `600` | width of the first-page thumbnail |
| `OPENCLEF_OIDC_ISSUER`, `_CLIENT_ID`, `_CLIENT_SECRET`, `_REDIRECT_URI` | | enable "Sign in with ..." when all are set |
| `OPENCLEF_OIDC_PROVIDER_NAME` | `SSO` | label on the sign-in button |
| `OPENCLEF_OIDC_ADMIN_GROUP` | (none) | members of this `groups` claim value become admins |
| `OPENCLEF_OIDC_SCOPES` | `openid profile email` | scopes asked for at sign-in; add `groups` if your provider needs it for the admin group |
| `OPENCLEF_STATIC_DIR` | `/app/static` | where FastAPI finds the frontend build (read at import, outside Pydantic Settings) |
| `OPENCLEF_DELETED_RETENTION_DAYS` | `30` | how long Recently deleted keeps things |
| `OPENCLEF_HOUSEKEEPING_INTERVAL_SECONDS` | `600` | how often the worker purges and checks for a backup; `0` turns the loop off |
| `OPENCLEF_BACKUP_ENABLED` | `true` | built-in backups (database dump plus file manifest) |
| `OPENCLEF_BACKUP_INTERVAL_HOURS` | `6` | minimum time between backups; none is written while nothing changed |
| `OPENCLEF_BACKUP_RETENTION_DAYS` | `30` | how long backups are kept (the newest good one always stays) |
| `OPENCLEF_BACKUP_DUMP_TIMEOUT_SECONDS` | `1800` | longest a backup's database dump may run |
| `OPENCLEF_PG_DUMP_PATH`, `OPENCLEF_PG_RESTORE_PATH`, `OPENCLEF_PSQL_PATH` | `pg_dump`, `pg_restore`, `psql` | the Postgres client tools for backup and restore; their major version must match the server's (the image ships 16) |
| `OPENCLEF_MUSICBRAINZ_URL` | `https://musicbrainz.org/ws/2` | where Find details looks pieces up |
| `OPENCLEF_LOOKUP_TIMEOUT_SECONDS` | `12` | deadline for one Find details lookup, waiting for MusicBrainz's one-request-a-second slot included |
| `OPENCLEF_BACKGROUND_LOOKUP_TIMEOUT_SECONDS` / `_ATTEMPTS` | `90` / `6` | the worker's lookups after a multi-file upload: deadline per try, and tries before it gives up |
| `OPENCLEF_DISPLAY_MAX_DPI` | `300` | scans above this get a lighter viewing copy |
| `OPENCLEF_DISPLAY_MAX_IMAGE_PIXELS` | `400000000` | fax-encoded scan images larger than this are left as they are, since decoding them takes about 1.4 bytes a pixel of worker memory |
| `OPENCLEF_WORKER_BROKER` | `redis` | `stub` keeps jobs in memory, for tests only |

For OIDC, register `https://<your host>/api/v1/auth/oidc/callback` as the
redirect URI and make sure the provider has the authorization-code grant
enabled. A first SSO sign-in creates a regular account; an existing password
account can link SSO from Settings.

## CI

`.gitlab-ci.yml` runs on every merge request and on `main`:

- `secret_detection`: GitLab's secret-detection template.
- `test:backend`: `ruff check`, `ruff format --check` and the full `pytest`
  suite against Postgres, Redis and RustFS service containers.
- `test:frontend`: `npm run lint`, `npm run check` and Vitest.
- `docs:build`: builds the Starlight snapshot when `docs/` changes.
- `build:image` (on `main` and tags only): Kaniko builds the container image,
  tagged by short SHA and, on a `vX.Y.Z` tag, by version. Merge request
  pipelines don't build the image, so a Dockerfile change is first exercised
  on `main`.

Two commits only reformatted code (ruff format, Prettier). They are listed
in `.git-blame-ignore-revs`; to have `git blame` skip them locally, run once:

```bash
git config blame.ignoreRevsFile .git-blame-ignore-revs
```
