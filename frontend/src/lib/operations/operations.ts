/**
 * Settings > Operations, for admins (openclef#45): backups, the schema,
 * library totals and recently deleted pieces. Shapes match
 * routers/operations.py; the rules here are pure so they're tested.
 */
export type BackupRun = {
  id: string;
  started_at: string;
  finished_at: string | null;
  status: 'running' | 'ok' | 'failed';
  reason: 'changes' | 'requested';
  storage_key: string | null;
  size_bytes: number | null;
  files: number | null;
  error: string | null;
};

export type Operations = {
  version: string;
  schema_status: { current: string | null; expected: string; up_to_date: boolean };
  totals: {
    pieces: number;
    parts: number;
    deleted_pieces: number;
    stored_bytes: number;
    missing_thumbnails: number;
    missing_viewing_copies: number;
  };
  backups: {
    enabled: boolean;
    interval_hours: number;
    retention_days: number;
    changed_since_last: boolean;
    last_ok: BackupRun | null;
    recent: BackupRun[];
  };
  /** Restoring is offered only while this admin is the install's only
   * account and nothing else exists. */
  restore_available: boolean;
};

export type DeletedPiece = {
  id: string;
  title: string;
  composer: string[];
  parts: number;
  setlist_entries: number;
  deleted_at: string;
  deleted_by_username: string | null;
  purge_after: string;
};

export type DeletedPieceList = { items: DeletedPiece[]; retention_days: number };

const DAY_MS = 24 * 60 * 60 * 1000;

/** "1.2 GB", "48 MB", "650 KB". */
export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const mb = bytes / (1024 * 1024);
  if (mb < 1024) return `${mb < 10 ? mb.toFixed(1) : Math.round(mb)} MB`;
  const gb = mb / 1024;
  return `${gb < 10 ? gb.toFixed(1) : Math.round(gb)} GB`;
}

/** Whole days until the purge, rounded up: "erased in 3 days" stays true
 * until it happens. Never below zero (the worker may be a few minutes late). */
export function daysLeft(purgeAfter: string, now: Date): number {
  return Math.max(0, Math.ceil((new Date(purgeAfter).getTime() - now.getTime()) / DAY_MS));
}

/** The newest attempt, if it failed after the last good backup: that's
 * what the admin must see first. */
export function failedSinceLastGood(recent: BackupRun[], lastOk: BackupRun | null): BackupRun | null {
  const newest = recent[0];
  if (!newest || newest.status !== 'failed') return null;
  if (lastOk && lastOk.started_at > newest.started_at) return null;
  return newest;
}

/** One line on what happens next. */
export function nextBackup(backups: Operations['backups']): string {
  if (!backups.enabled) return 'Automatic backups are turned off. Back up now still works.';
  if (!backups.last_ok) return 'The first backup is written within a few minutes.';
  if (!backups.changed_since_last) return 'Nothing has changed since. The next backup follows the next change.';
  const hours = backups.interval_hours;
  return `The library has changed since. The next backup is written within ${hours} hour${hours === 1 ? '' : 's'}.`;
}
