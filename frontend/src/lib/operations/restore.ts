/**
 * Restoring a backup into an empty install (openclef#45): what the check
 * found and what each refusal means. Shapes match the backend's
 * schemas/operations.py; the refusals are in routers/_restore.py.
 */
import { ApiError } from '$lib/api';

export type RestoreCheck = {
  created_at: string;
  version: string;
  schema_revision: string;
  files_total: number;
  files_found: number;
  /** Some of the stored files the backup refers to that storage lacks. */
  missing: string[];
  restored: boolean;
};

const REFUSALS: Record<string, string> = {
  not_a_backup: "That isn't an OpenClef backup archive.",
  unknown_format: 'That backup was written by a different OpenClef and can’t be read here.',
  schema_mismatch:
    'That backup is from a different OpenClef version. Restore it with the version that wrote it, then upgrade.',
  not_empty: 'This install already has music or other accounts, so a backup can’t be restored over it.',
  setup_already_complete:
    'This install already has an account. Sign in, then restore from Settings if it has no music yet.',
  busy: 'The database is busy. Try again in a moment.',
  tools_missing: 'This server is missing the PostgreSQL tools a restore needs.',
  timed_out: 'The restore took too long and was stopped. Nothing was changed.',
  restore_failed: 'The restore failed and nothing was changed.',
  upload_too_large: 'That file is larger than an upload may be.'
};

/** What to tell the person when a check or restore is refused. */
export function restoreError(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail;
    const code = typeof detail === 'string' ? detail : (detail as { code?: string } | null)?.code;
    if (code && REFUSALS[code]) return REFUSALS[code];
    if (error.status === 0) return 'The server can’t be reached.';
    if (error.status === 403) return 'Only an admin can restore a backup.';
  }
  return 'The backup couldn’t be checked.';
}

/** How the backup's files stand in storage, in one line. */
export function filesLine(check: RestoreCheck): string {
  const { files_total: total, files_found: found } = check;
  if (total === 0) return 'The backup lists no stored files.';
  if (found === total) return `All ${total} stored file${total === 1 ? '' : 's'} the backup lists are here.`;
  return `${found} of ${total} stored files the backup lists are here. ${total - found} ${total - found === 1 ? 'is' : 'are'} missing.`;
}

/** Missing files can be restored around, but pieces would open to nothing. */
export function missingUploads(check: RestoreCheck): string[] {
  return check.missing.filter((key) => key.startsWith('scores/'));
}
