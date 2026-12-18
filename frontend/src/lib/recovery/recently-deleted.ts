// Recently deleted (openclef#45): what the page and the Undo notice say.
// Pure, so the wording rules are tested without a browser.
import { daysLeft } from '$lib/operations/operations';

export type DeletedPiece = {
  id: string;
  title: string;
  composer: string[];
  /** Parts it comes back with. */
  parts: number;
  /** Setlist entries that point at it again once restored. */
  setlist_entries: number;
  deleted_at: string;
  deleted_by_username: string | null;
  purge_after: string;
};

export type DeletedPart = {
  id: string;
  label: string;
  part_type: string;
  arrangement_id: string;
  arrangement_title: string;
  page_count: number;
  deleted_at: string;
  deleted_by_username: string | null;
  purge_after: string;
};

export type DeletedTrack = {
  id: string;
  label: string;
  format: string;
  arrangement_id: string;
  arrangement_title: string;
  /** The part it's pinned to, if any (openclef#95). */
  part_label: string | null;
  deleted_at: string;
  deleted_by_username: string | null;
  purge_after: string;
};

export type DeletedSetlist = {
  id: string;
  name: string;
  item_count: number;
  deleted_at: string;
  purge_after: string;
};

export type RecentlyDeleted = {
  pieces: DeletedPiece[];
  parts: DeletedPart[];
  /** Older servers don't send it. */
  tracks?: DeletedTrack[];
  setlists: DeletedSetlist[];
  retention_days: number;
};

export type Kind = 'piece' | 'part' | 'track' | 'setlist';

const COLLECTION: Record<Kind, string> = { piece: 'pieces', part: 'parts', track: 'tracks', setlist: 'setlists' };

/** Where each kind is restored. */
export function restoreUrl(kind: Kind, id: string): string {
  return `/api/v1/recently-deleted/${COLLECTION[kind]}/${id}/restore`;
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** "erased in 3 days", "erased tomorrow", "erased soon" (the worker runs
 * every few minutes once the time has passed). */
export function erasedIn(purgeAfter: string, now: Date): string {
  const left = daysLeft(purgeAfter, now);
  if (left === 0) return 'erased soon';
  if (left === 1) return 'erased within a day';
  return `erased in ${left} days`;
}

/** "deleted by sam" or just "deleted". */
export function deletedBy(username: string | null): string {
  return username ? `deleted by ${username}` : 'deleted';
}

/** What a piece brings back with it, for its line on the page. */
export function pieceComesWith(piece: Pick<DeletedPiece, 'parts' | 'setlist_entries'>): string {
  const parts = plural(piece.parts, 'part');
  if (!piece.setlist_entries) return parts;
  return `${parts}, on ${plural(piece.setlist_entries, 'setlist')}`;
}

/** The notice after a restore from the page. */
export function restoredMessage(kind: Kind, name: string, setlistEntries = 0): string {
  if (kind === 'piece' && setlistEntries) {
    return `Restored ${name}, and its place on ${plural(setlistEntries, 'setlist')}.`;
  }
  return `Restored ${name}.`;
}

/** The Undo notice right after a delete. */
export function deletedMessage(kind: Kind, name: string): string {
  if (kind === 'part') return `Deleted the ${name} part.`;
  if (kind === 'track') return `Deleted the track ${name}.`;
  return `Deleted ${name}.`;
}

/** Nothing waiting anywhere: the page shows one empty message. */
export function isEmpty(list: RecentlyDeleted): boolean {
  return !list.pieces.length && !list.parts.length && !list.tracks?.length && !list.setlists.length;
}

/** A refusal from a restore, in words. */
export function restoreError(detail: string | undefined, name: string): string {
  if (detail === 'piece_deleted') return `${name} is on a deleted piece. Restore the piece first.`;
  if (detail === 'part_deleted') return `${name} is on a deleted part. Restore the part first.`;
  if (detail?.startsWith('deleted_') && detail.endsWith('_not_found')) {
    return `${name} can't be restored any more: it was restored already, or erased.`;
  }
  return `Couldn't restore ${name}. Try again.`;
}
