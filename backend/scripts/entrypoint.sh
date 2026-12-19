#!/bin/sh
set -eu

# Auto-migrate on startup. Fails-loudly-and-exits if alembic errors,
# which is desired — a container that boots with a stale schema would
# corrupt invariants downstream tickets depend on.
# Never migrate (or start) on a database a newer release wrote: an older
# build could damage it (openclef#45). Explains itself; exits non-zero.
python -m openclef.services.schema_guard

# The server runs as an unprivileged user (uid 10001) since v0.45.1. A data
# volume made by an older image belongs to root, and uploads would fail
# much later with a permission error. Stop now and say how to fix it.
data_dir="${OPENCLEF_DATA_DIR:-/app/data}"
if [ ! -w "$data_dir" ]; then
  echo "[entrypoint] $data_dir is not writable by uid $(id -u)." >&2
  echo "[entrypoint] A volume from a release before v0.45.1 belongs to root. Fix it once with:" >&2
  echo "[entrypoint]   docker compose run --rm --user root --entrypoint chown app -R 10001:10001 $data_dir" >&2
  echo "[entrypoint] then start everything again (the worker waits for this app):" >&2
  echo "[entrypoint]   docker compose up -d" >&2
  exit 1
fi

if [ "${OPENCLEF_AUTO_MIGRATE:-true}" = "true" ]; then
  echo "[entrypoint] alembic upgrade head"
  alembic upgrade head
fi

exec uvicorn openclef.main:app --host 0.0.0.0 --port 8000 "$@"
