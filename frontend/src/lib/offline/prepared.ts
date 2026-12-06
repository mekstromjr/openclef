/**
 * Setlists saved on this device for playing without a network (openclef#57).
 * The rules live here, apart from Cache Storage, so they can be tested.
 *
 * The manifest records which setlists were prepared, which parts each one
 * needs, and the size of every saved part. A part's file changes at most
 * once: when a lighter copy of an oversized scan is made (openclef#87),
 * which saving the setlist again picks up by its size. Two
 * setlists can share a part: it is saved once, and removed only when no
 * prepared setlist needs it any more.
 */
import { ApiError, playable, type SetlistDetail, type User } from '$lib/api';

export interface PreparedSetlist {
  id: string;
  name: string;
  preparedAt: string;
  /** The parts the setlist needed when it was prepared, in play order. */
  parts: string[];
  /** What the player would show, so a later change can be noticed. */
  signature: string;
}

export interface Manifest {
  /** The account that prepared these; another account must not see them. */
  user: User | null;
  setlists: Record<string, PreparedSetlist>;
  /** Bytes of each saved part. A part is saved if and only if it is here. */
  sizes: Record<string, number>;
}

export function emptyManifest(): Manifest {
  return { user: null, setlists: {}, sizes: {} };
}

/** The parts the player opens for a setlist, each once. */
export function partsOf(setlist: SetlistDetail): string[] {
  const parts = playable(setlist).items.flatMap((item) => (item.effective_part_id ? [item.effective_part_id] : []));
  return [...new Set(parts)];
}

/** Whether a part saved at `savedBytes` is still the file the viewer gets
 * (`viewBytes`, from the setlist). Unknown sizes keep what is saved. */
export function stillCurrent(savedBytes: number | undefined, viewBytes: number | null | undefined): boolean {
  if (savedBytes === undefined) return false;
  return viewBytes == null || viewBytes === savedBytes;
}

/** The size the server gives for each part of a setlist. */
export function viewSizes(setlist: SetlistDetail): Record<string, number> {
  const sizes: Record<string, number> = {};
  for (const item of playable(setlist).items) {
    if (item.effective_part_id && item.view_bytes != null) sizes[item.effective_part_id] = item.view_bytes;
  }
  return sizes;
}

/** Everything about a setlist that changes what the player shows. */
export function signature(setlist: SetlistDetail): string {
  const items = playable(setlist).items.map((item) => [item.id, item.effective_part_id, item.title, item.part_label]);
  return JSON.stringify([setlist.name, items]);
}

export interface OfflineStatus {
  prepared: boolean;
  /** Parts the setlist needs now. */
  needed: number;
  /** Of those, how many are saved on this device. */
  saved: number;
  /** Ready to play offline: prepared, every part saved, nothing changed,
   * and the app itself saved, so it opens without a network. */
  ready: boolean;
  /** The app itself is saved (its service worker runs). Some browsers
   * refuse one (private windows, embedded browsers): the pieces can be
   * saved, but the app won't open offline. */
  shell: boolean;
  /** Changed since it was prepared (pieces, order, parts or names). */
  changed: boolean;
  /** Bytes of this setlist's saved parts. */
  bytes: number;
}

/** How the live setlist compares with what this device saved of it.
 * `shell`: whether the app itself is saved on this device. */
export function offlineStatus(manifest: Manifest, live: SetlistDetail, shell: boolean): OfflineStatus {
  const prepared = manifest.setlists[live.id];
  const needed = partsOf(live);
  const saved = needed.filter((part) => part in manifest.sizes);
  const changed = Boolean(prepared && prepared.signature !== signature(live));
  return {
    prepared: Boolean(prepared),
    needed: needed.length,
    saved: saved.length,
    ready: Boolean(prepared) && !changed && saved.length === needed.length && shell,
    shell,
    changed,
    bytes: saved.reduce((total, part) => total + manifest.sizes[part], 0)
  };
}

/** Keep only the sizes some prepared setlist still needs; the rest are the
 * parts that can be deleted. */
function pruned(manifest: Manifest, sizes: Record<string, number>): { manifest: Manifest; unused: string[] } {
  const needed = new Set(Object.values(manifest.setlists).flatMap((setlist) => setlist.parts));
  const unused = Object.keys(sizes).filter((part) => !needed.has(part));
  const kept = Object.fromEntries(Object.entries(sizes).filter(([part]) => needed.has(part)));
  return { manifest: { ...manifest, sizes: kept }, unused };
}

/** The manifest once `setlist` is prepared, given the sizes of the parts
 * saved this time. A part that failed stays unsaved, so the setlist doesn't
 * show as ready. Parts it no longer needs, and no other setlist needs, are
 * returned as `unused`. */
export function withPrepared(
  manifest: Manifest,
  setlist: SetlistDetail,
  user: User,
  savedSizes: Record<string, number>,
  now: Date
): { manifest: Manifest; unused: string[] } {
  const setlists = {
    ...manifest.setlists,
    [setlist.id]: {
      id: setlist.id,
      name: setlist.name,
      preparedAt: now.toISOString(),
      parts: partsOf(setlist),
      signature: signature(setlist)
    }
  };
  return pruned({ user, setlists, sizes: {} }, { ...manifest.sizes, ...savedSizes });
}

/** The manifest without one setlist, and the parts no other prepared
 * setlist needs, which can be deleted. */
export function withoutSetlist(manifest: Manifest, setlistId: string): { manifest: Manifest; unused: string[] } {
  if (!(setlistId in manifest.setlists)) return { manifest, unused: [] };
  const { [setlistId]: _removed, ...setlists } = manifest.setlists;
  return pruned({ ...manifest, setlists }, manifest.sizes);
}

/** The manifest without the parts the browser no longer holds (it can
 * clear Cache Storage and keep localStorage), so nothing shows as saved
 * that isn't. */
export function reconciled(manifest: Manifest, cachedParts: Iterable<string>): Manifest {
  const cached = new Set(cachedParts);
  const sizes = Object.fromEntries(Object.entries(manifest.sizes).filter(([part]) => cached.has(part)));
  return Object.keys(sizes).length === Object.keys(manifest.sizes).length ? manifest : { ...manifest, sizes };
}

/** Bytes saved on this device, every setlist together. */
export function totalBytes(manifest: Manifest): number {
  return Object.values(manifest.sizes).reduce((total, size) => total + size, 0);
}

/** The server can't be reached at all, as opposed to answering "no".
 * A fetch that never got a response throws a TypeError; one that gave up
 * waiting (a network that accepts but never answers) a TimeoutError or
 * AbortError; a proxy in front of a stopped server answers 502, 503 or 504. */
export function isUnreachable(error: unknown): boolean {
  if (error instanceof ApiError) return [502, 503, 504].includes(error.status);
  if (error instanceof DOMException) return error.name === 'TimeoutError' || error.name === 'AbortError';
  return error instanceof TypeError;
}

/** How long to wait for the server before using the copy saved on this
 * device. Long enough for a slow but working connection. */
export const OFFLINE_TIMEOUT_MS = 4000;

/** "48 MB", "650 KB". */
export function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const megabytes = bytes / (1024 * 1024);
  return `${megabytes < 10 ? megabytes.toFixed(1) : Math.round(megabytes)} MB`;
}
