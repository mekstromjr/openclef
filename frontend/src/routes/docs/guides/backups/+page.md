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

## Downloading a backup

Under **Recent backups**, **Download** saves a backup's `.tar` to your
computer. It holds the library, setlists, notes and accounts, including
every account's password hash, so keep it somewhere private. It doesn't
hold the music files: those stay in OpenClef's storage.

## Restoring a whole server

Moving OpenClef to a new server, or starting over after losing the
database:

1. Put a copy of OpenClef's storage in place first, taken **after** the
   backup you'll use. Files the backup doesn't list are harmless leftovers.
2. Start the new OpenClef with the same `OPENCLEF_PEPPER` and
   `OPENCLEF_SECRET_KEY` as before, and the same version that wrote the
   backup.
3. Restore the backup:
   - On a brand-new install, the setup page offers **Restore from a backup
     instead** before any account exists.
   - If an admin account was already made (for example from
     `OPENCLEF_ADMIN_USER`), sign in and use **Settings > Operations >
     Restore a backup**. That admin is replaced by the backup's accounts.
4. Choose the `.tar`. OpenClef checks it first, without changing anything,
   and says how many of the music files it lists are in storage. Then
   **Restore this backup**, and sign in with an account from the backup.

**A restore never runs over a library.** It is only offered while the
install has no music, no setlists and no other accounts, and the restore
checks again, with the database locked, in the same step that loads the
backup. If anything is there, or anything goes wrong, nothing is changed.

A backup only restores into the OpenClef version that wrote it. To bring an
older backup forward, restore it with that version, then upgrade.

### By hand

The backup's `RESTORE.txt` has the same steps with `pg_restore`, for an
empty database you load before starting OpenClef. Loaded this way, an older
dump is brought up to date as OpenClef starts.

## Running an older version on a newer database

OpenClef refuses to start, app and worker alike, when its database was
written by a newer release, for example after rolling back a deploy. An
older version could misread or damage the library. Run the newer release
again instead. The log names the database's version.

**Settings > Operations** shows whether the database is up to date. If some
thumbnails are missing after a restore, **Queue them again** makes them.
