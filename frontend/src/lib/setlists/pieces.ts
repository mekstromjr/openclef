/**
 * The player's piece list (openclef#79): every entry of the set, in order,
 * with the one being played marked. Entries this viewer can't open stay in
 * the list, shown as unavailable, so the numbering matches the setlist's
 * own page.
 *
 * The player moves through the openable entries only (`playable`), and
 * `?at=` counts those, so a row carries both its place in the set and its
 * place among the openable entries.
 */
import type { SetlistEntry } from '$lib/api';

type Listed = Pick<SetlistEntry, 'id' | 'available' | 'removed' | 'removed_by' | 'title' | 'part_label'>;

export interface PieceRow {
  id: string;
  /** 1-based place in the whole set, as the setlist's page numbers it. */
  position: number;
  title: string;
  part: string | null;
  /** Index among the openable entries (the player's index); null if it can't be opened. */
  playIndex: number | null;
  current: boolean;
  /** Why it can't be opened; null when it can. */
  unavailable: string | null;
}

/** Why an entry can't be opened, in the setlist page's words. */
export function unavailableText(entry: Pick<SetlistEntry, 'removed' | 'removed_by'>): string {
  if (entry.removed === 'deleted') return entry.removed_by ? `Deleted by ${entry.removed_by}` : 'Deleted';
  if (entry.removed === 'unshared')
    return `No longer shared with you${entry.removed_by ? ` by ${entry.removed_by}` : ''}`;
  return 'Not shared with you';
}

/** One row per entry; `current` is the player's index among openable entries. */
export function pieceRows(entries: readonly Listed[], current: number): PieceRow[] {
  let open = 0;
  return entries.map((entry, index) => {
    const playIndex = entry.available ? open++ : null;
    return {
      id: entry.id,
      position: index + 1,
      // A hidden entry withholds its title; a removed one keeps it.
      title: entry.available || entry.removed ? (entry.title ?? 'Untitled') : 'A piece that isn’t shared with you',
      part: entry.available ? entry.part_label : null,
      playIndex,
      current: playIndex === current,
      unavailable: entry.available ? null : unavailableText(entry)
    };
  });
}

/** The 1-based place in the whole set of the `current` openable entry (0 if none). */
export function setPosition(entries: readonly Pick<SetlistEntry, 'available'>[], current: number): number {
  let open = 0;
  for (let index = 0; index < entries.length; index++) {
    if (!entries[index].available) continue;
    if (open === current) return index + 1;
    open++;
  }
  return 0;
}

/** The key that opens and closes the list. */
export const PIECES_KEY = 'p';

type Pressed = Pick<KeyboardEvent, 'key' | 'metaKey' | 'ctrlKey' | 'altKey'>;

/**
 * What a key does to the list: P toggles it, Escape closes it (when open),
 * anything else nothing. Keys with Cmd/Ctrl/Alt belong to the browser, and
 * a key the page-turn pedal sends (`turnsPage`) is never taken.
 */
export function piecesKey(event: Pressed, open: boolean, turnsPage: boolean): 'toggle' | 'close' | null {
  if (event.metaKey || event.ctrlKey || event.altKey || turnsPage) return null;
  if (event.key.toLowerCase() === PIECES_KEY) return 'toggle';
  if (event.key === 'Escape' && open) return 'close';
  return null;
}
