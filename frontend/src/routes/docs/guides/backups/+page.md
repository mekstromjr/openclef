---
title: Backups and recovery
description: Restore a deleted piece, what OpenClef backs up by itself, and how to restore a whole server.
---

# Backups and recovery

Admins see all of this under **Settings > Operations**.

## Restoring a deleted piece

When an admin deletes a piece, it disappears for everyone at once, but it
isn't erased yet. For 30 days it waits under **Recently deleted**, with its
parts, notes and tags. **Restore** puts it back in the library, and back in
every setlist that held it, on the part each setlist had picked.

After 30 days the worker erases it for good, and setlists that held it keep
a "*Title* was deleted" entry.

Removing a single part from a piece takes it out of the piece at once. Its
files are kept for 30 days too, so the part can still be recovered from a
backup (below), though not with a button.

## What OpenClef backs up by itself

After the library changes, the worker writes a backup within 6 hours. Nothing
changed, no new backup. **Back up now** writes one straight away.

Each backup is one file, `backups/openclef-<time>.tar`, in OpenClef's own
storage (its bucket, or its data directory). It holds:

- **`openclef.dump`**: the whole database: pieces, parts, tags, setlists,
  notes, accounts and settings.
- **`manifest.json`**: every stored file the database refers to (uploaded
  scores, thumbnails, viewing copies), with sizes and each upload's SHA-256.
- **`RESTORE.txt`**: the steps below.

Backups are kept 30 days. The newest one is always kept, however old.

**A backup doesn't contain the scores themselves.** It sits in the same
storage as them, so it can't protect against losing that storage. Back up
the storage itself as well (bucket replication or snapshots, or a copy of
the data directory), and keep those copies at least as long.

Never in a backup: the secret key, the pepper and the single sign-on client
secret. Keep them wherever you keep your server's configuration. Without the
same **pepper**, no password works after a restore. Single sign-on still
works.

The settings that change this behaviour: `OPENCLEF_BACKUP_ENABLED`,
`OPENCLEF_BACKUP_INTERVAL_HOURS`, `OPENCLEF_BACKUP_RETENTION_DAYS` and
`OPENCLEF_DELETED_RETENTION_DAYS`.

## Restoring a whole server

1. Get a copy of OpenClef's storage taken **after** the backup you'll use,
   and the backup's `.tar` from it. Extract the `.tar`.
2. Create an empty database for OpenClef, and don't start OpenClef yet.
3. Load the dump:
   `pg_restore --no-owner --role=<database user> -d <database> openclef.dump`
4. Put the storage copy in place. Every key in `manifest.json` should exist
   in it. Files the database doesn't list are harmless leftovers.
5. Set the same `OPENCLEF_PEPPER` and `OPENCLEF_SECRET_KEY` as before, turn
   auto-migrate back on, and start OpenClef. An older dump is brought up to
   the current version as it starts.

**Settings > Operations** then shows the database as up to date. If some
thumbnails are missing, **Queue them again** makes them.
