/**
 * Saved setlists on this device (openclef#57): the PDFs and setlists live
 * in Cache Storage, the manifest in localStorage. The page fetches and
 * stores them itself; the service worker only keeps the app shell. The
 * rules are in ./prepared.
 */
import { api, playable, type SetlistDetail, type User } from '$lib/api';
import {
  OFFLINE_TIMEOUT_MS,
  emptyManifest,
  partsOf,
  reconciled,
  withPrepared,
  withoutSetlist,
  type Manifest
} from './prepared';

const CACHE = 'openclef-offline-v1';
const MANIFEST_KEY = 'openclef.offline';

export const partUrl = (partId: string) => `/api/v1/parts/${partId}/file`;
const setlistUrl = (setlistId: string) => `/api/v1/setlists/${setlistId}`;

/** Cache Storage exists only in a secure context (https, or localhost). */
export const offlineSupported = typeof window !== 'undefined' && 'caches' in window;

function readManifest(): Manifest {
  try {
    const raw = localStorage.getItem(MANIFEST_KEY);
    return raw ? { ...emptyManifest(), ...JSON.parse(raw) } : emptyManifest();
  } catch {
    return emptyManifest();
  }
}

export const offline = $state<{
  manifest: Manifest;
  /** The app itself is saved and its service worker runs, so it opens
   * offline. Known after `checkDevice`. */
  shell: boolean;
}>({ manifest: readManifest(), shell: false });

/** Bring the manifest in line with what the browser really holds, and
 * find out whether the app itself would open offline. */
export async function checkDevice(): Promise<void> {
  if (!offlineSupported) return;
  try {
    const cache = await caches.open(CACHE);
    const parts = (await cache.keys()).flatMap((request) => {
      const match = new URL(request.url).pathname.match(/^\/api\/v1\/parts\/([^/]+)\/file$/);
      return match ? [match[1]] : [];
    });
    const fresh = reconciled(offline.manifest, parts);
    if (fresh !== offline.manifest) save(fresh);
    const keys = await caches.keys();
    offline.shell = Boolean(navigator.serviceWorker?.controller) && keys.some((key) => key.startsWith('openclef-shell-'));
  } catch {
    offline.shell = false;
  }
}

function save(manifest: Manifest) {
  offline.manifest = manifest;
  try {
    localStorage.setItem(MANIFEST_KEY, JSON.stringify(manifest));
  } catch {
    // Storage full or blocked: the copy still works until the page closes.
  }
}

/** A timeout for a server call, but only when something saved on this
 * device can stand in for the answer. Without a fallback, waiting is better
 * than failing. */
export function fallbackTimeout(): { timeoutMs?: number } {
  return Object.keys(offline.manifest.setlists).length ? { timeoutMs: OFFLINE_TIMEOUT_MS } : {};
}

/** The account that prepared what is saved here, for starting up offline. */
export function offlineUser(): User | null {
  return Object.keys(offline.manifest.setlists).length ? offline.manifest.user : null;
}

/** Delete everything saved on this device. */
export async function clearOffline(): Promise<void> {
  save(emptyManifest());
  try {
    localStorage.removeItem(MANIFEST_KEY);
    if (offlineSupported) await caches.delete(CACHE);
  } catch {
    // Nothing more can be done; the manifest is already empty.
  }
}

/** Saved copies belong to one account: signing in as another drops them. */
export async function claimOffline(user: User): Promise<void> {
  const owner = offline.manifest.user;
  if (owner && owner.id !== user.id) await clearOffline();
  else if (owner) save({ ...offline.manifest, user });
}

export interface PrepareResult {
  /** Titles of the pieces that couldn't be saved. */
  failed: string[];
}

/** Save a setlist and every part it needs. Fetches the setlist fresh, so
 * what's saved is what the server has now. Parts already saved are kept. */
export async function prepareSetlist(
  setlistId: string,
  user: User,
  onProgress?: (done: number, total: number) => void
): Promise<PrepareResult> {
  await claimOffline(user);
  // Ask the browser not to clear this storage when space runs low or the
  // site goes unused for a while (Safari clears it after about a week).
  void navigator.storage?.persist?.().catch(() => false);
  const setlist = playable(await api.get<SetlistDetail>(setlistUrl(setlistId)));
  const cache = await caches.open(CACHE);
  const parts = partsOf(setlist);
  const saved: Record<string, number> = {};
  const failed: string[] = [];
  let done = 0;
  onProgress?.(done, parts.length);
  for (const part of parts) {
    try {
      const size = offline.manifest.sizes[part];
      if (size !== undefined && (await cache.match(partUrl(part)))) {
        saved[part] = size;
      } else {
        saved[part] = await savePart(cache, part);
      }
    } catch {
      const titles = setlist.items.filter((item) => item.effective_part_id === part).map((item) => item.title ?? 'Untitled');
      failed.push(...new Set(titles));
    }
    onProgress?.(++done, parts.length);
  }
  // new Response rather than Response.json, which older iPads lack.
  await cache.put(setlistUrl(setlist.id), new Response(JSON.stringify(setlist), { headers: { 'Content-Type': 'application/json' } }));
  const { manifest, unused } = withPrepared(offline.manifest, setlist, user, saved, new Date());
  save(manifest);
  await Promise.all(unused.map((part) => cache.delete(partUrl(part))));
  return { failed };
}

/** Fetch one part's PDF and save it. Only a real PDF is kept: an expired
 * session answers with a 401 or a redirect to sign-in, never a score. */
async function savePart(cache: Cache, partId: string): Promise<number> {
  const response = await fetch(partUrl(partId), { credentials: 'include' });
  const type = response.headers.get('Content-Type') ?? '';
  if (!response.ok || response.redirected || !type.startsWith('application/pdf')) {
    throw new Error(`HTTP ${response.status}`);
  }
  const bytes = await response.arrayBuffer();
  await cache.put(partUrl(partId), new Response(bytes, { headers: { 'Content-Type': 'application/pdf' } }));
  return bytes.byteLength;
}

/** Remove one setlist, and the parts no other saved setlist needs. */
export async function removeSetlist(setlistId: string): Promise<void> {
  const { manifest, unused } = withoutSetlist(offline.manifest, setlistId);
  save(manifest);
  if (!offlineSupported) return;
  const cache = await caches.open(CACHE);
  await Promise.all([cache.delete(setlistUrl(setlistId)), ...unused.map((part) => cache.delete(partUrl(part)))]);
}

/** A saved part's PDF. Rejects when it isn't saved, so the viewer falls
 * back to the network. */
export async function savedPdf(partId: string): Promise<ArrayBuffer> {
  if (!offlineSupported || !(partId in offline.manifest.sizes)) throw new Error('not saved');
  const response = await caches.match(partUrl(partId), { cacheName: CACHE });
  if (!response) throw new Error('not saved');
  return response.arrayBuffer();
}

export function hasSavedPdf(partId: string): boolean {
  return offlineSupported && partId in offline.manifest.sizes;
}

/** The setlist as it was saved, for when the server can't be reached. */
export async function savedSetlist(setlistId: string): Promise<SetlistDetail | null> {
  if (!offlineSupported || !(setlistId in offline.manifest.setlists)) return null;
  const response = await caches.match(setlistUrl(setlistId), { cacheName: CACHE });
  return response ? ((await response.json()) as SetlistDetail) : null;
}
