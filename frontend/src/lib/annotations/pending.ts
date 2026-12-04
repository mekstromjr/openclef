/**
 * Notes waiting to be saved (openclef#69): changes made offline, or that
 * the server didn't take, kept on this device until they reach it.
 *
 * Each part has its own entry in localStorage, so a change writes only
 * that part's notes, and at once: a tab the browser kills a moment after
 * a stroke still has it. An entry holds, per page layer, the strokes as
 * they are now and the `base` they started from: the revision and strokes
 * last loaded from or saved to the server. The save names that revision,
 * and if the server moved on meanwhile, the change is merged against that
 * base (`rebased`). The base is only ever replaced by a confirmed save,
 * never by the copy of the notes saved with the setlist: that copy can be
 * older than what was drawn here.
 *
 * The entries belong to one account, like the rest of what's saved here
 * (openclef#57): signing out, or in as someone else, deletes them.
 */
import { rebased, type Stroke } from './strokes';

export interface Base {
  revision: string | null;
  strokes: Stroke[];
}

export interface PendingLayer {
  strokes: Stroke[];
  base: Base;
}

export interface PendingPart {
  /** For the list of pieces waiting, e.g. "Ave Maria · Alto". */
  title: string | null;
  /** By "page:visibility". */
  layers: Record<string, PendingLayer>;
  /** The server refused these for good (the part was deleted or is no
   * longer shared, or it rejected the strokes): not tried again. */
  refused?: boolean;
}

const PREFIX = 'openclef.pending-notes.';
const USER_KEY = 'openclef.pending-notes-user';

/** The subset of Storage used here, so tests can pass a plain one. */
export type KeyValue = Pick<Storage, 'getItem' | 'setItem' | 'removeItem' | 'key' | 'length'>;

function store(): KeyValue | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

function keys(storage: KeyValue): string[] {
  const found: string[] = [];
  for (let index = 0; index < storage.length; index++) {
    const name = storage.key(index);
    if (name?.startsWith(PREFIX)) found.push(name);
  }
  return found;
}

export function readPart(partId: string, storage = store()): PendingPart | null {
  try {
    const raw = storage?.getItem(PREFIX + partId);
    if (!raw) return null;
    const part = JSON.parse(raw) as PendingPart;
    return Object.keys(part.layers ?? {}).length ? part : null;
  } catch {
    return null;
  }
}

/** Every part with notes waiting, by part id. */
export function readAll(storage = store()): Record<string, PendingPart> {
  if (!storage) return {};
  const all: Record<string, PendingPart> = {};
  for (const name of keys(storage)) {
    const partId = name.slice(PREFIX.length);
    const part = readPart(partId, storage);
    if (part) all[partId] = part;
  }
  return all;
}

/** Throws when storage is full or blocked: the caller keeps the notes in
 * memory and says so. */
function writePart(partId: string, part: PendingPart, storage: KeyValue | null) {
  if (!storage) throw new Error('no storage');
  if (Object.keys(part.layers).length) storage.setItem(PREFIX + partId, JSON.stringify(part));
  else storage.removeItem(PREFIX + partId);
}

/** Keep a page layer's strokes as waiting. Its base is kept from before
 * if the layer was already waiting: only a save moves it. */
export function putLayer(
  partId: string,
  at: string,
  strokes: Stroke[],
  base: Base,
  title: string | null,
  user: string,
  storage = store()
): void {
  claim(user, storage);
  const part = readPart(partId, storage) ?? { title, layers: {} };
  const kept = part.layers[at]?.base ?? base;
  writePart(partId, { title: title ?? part.title, layers: { ...part.layers, [at]: { strokes, base: kept } } }, storage);
}

const sameStrokes = (a: Stroke[], b: Stroke[]) => JSON.stringify(a) === JSON.stringify(b);

/** A layer's strokes `sent` reached the server, which now has `saved`
 * (the same, or merged with another device's). It stops waiting, unless
 * it changed while the save was under way (in this tab or another): then
 * that change waits, rebased onto what was saved. */
export function savedLayer(partId: string, at: string, sent: Stroke[], saved: Base, storage = store()): void {
  const part = readPart(partId, storage);
  const layer = part?.layers[at];
  if (!part || !layer) return;
  const layers = { ...part.layers };
  if (sameStrokes(layer.strokes, sent)) delete layers[at];
  else layers[at] = { strokes: rebased(sent, layer.strokes, saved.strokes), base: saved };
  try {
    writePart(partId, { ...part, layers }, storage);
  } catch {
    // Full storage can still remove; failing that, it saves again later
    // and the merge finds nothing new.
  }
}

/** The server won't take this part's notes: stop trying, keep them. */
export function refusePart(partId: string, storage = store()): void {
  const part = readPart(partId, storage);
  if (!part) return;
  try {
    writePart(partId, { ...part, refused: true }, storage);
  } catch {
    // Tried again next time instead.
  }
}

export function forgetPart(partId: string, storage = store()): void {
  try {
    storage?.removeItem(PREFIX + partId);
  } catch {
    // Nothing more to do.
  }
}

/** Delete every waiting note (signing out). */
export function clearAll(storage = store()): void {
  if (!storage) return;
  try {
    for (const name of keys(storage)) storage.removeItem(name);
    storage.removeItem(USER_KEY);
  } catch {
    // Nothing more to do.
  }
}

/** The waiting notes are this account's: another account's are deleted. */
export function claim(user: string, storage = store()): void {
  if (!storage) return;
  try {
    const owner = storage.getItem(USER_KEY);
    if (owner === user) return;
    if (owner !== null) clearAll(storage);
    storage.setItem(USER_KEY, user);
  } catch {
    // Blocked storage holds nothing to protect.
  }
}
