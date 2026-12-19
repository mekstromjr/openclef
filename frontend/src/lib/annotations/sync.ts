/**
 * Saving notes to the server (openclef#59, #69): one page layer at a
 * time, naming the revision it started from. If another device saved
 * first (409), the two are combined and saved again. Used both by the
 * viewer for the part on screen and, for every other part with notes
 * waiting on this device, by `saveWaiting`.
 *
 * The server is passed in, so the rules can be tested without one.
 */
import { ApiError } from '$lib/api';
import { isUnreachable } from '$lib/offline/prepared';
import type { Base, KeyValue, PendingPart } from './pending';
import { readAll, refusePart, savedLayer } from './pending';
import { rebased, type Stroke, type Visibility } from './strokes';

/** What a save gets back: the layer as stored. */
export interface SavedLayer {
  page_number: number;
  visibility: Visibility;
  mine: boolean;
  revision_id: string | null;
  strokes: Stroke[];
}

export interface Server<L extends SavedLayer = SavedLayer> {
  put(partId: string, page: number, visibility: Visibility, parent: string | null, strokes: Stroke[]): Promise<L>;
  layers(partId: string): Promise<L[]>;
}

export const layerKey = (page: number, visibility: Visibility) => `${page}:${visibility}`;

function parseKey(at: string): [number, Visibility] {
  const [page, visibility] = at.split(':');
  return [Number(page), visibility as Visibility];
}

export interface Saved<L> {
  layer: L;
  /** What was stored: `strokes`, or merged with another device's. */
  strokes: Stroke[];
  merged: boolean;
}

/** Save one layer's strokes, merging if the server moved on since `base`. */
export async function saveLayer<L extends SavedLayer>(
  server: Server<L>,
  partId: string,
  at: string,
  strokes: Stroke[],
  base: Base
): Promise<Saved<L>> {
  const [page, visibility] = parseKey(at);
  try {
    return { layer: await server.put(partId, page, visibility, base.revision, strokes), strokes, merged: false };
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 409) throw error;
  }
  // Saved meanwhile on another device: keep both sets of changes.
  const there = (await server.layers(partId)).find(
    (layer) => layer.mine && layer.page_number === page && layer.visibility === visibility
  );
  const merged = rebased(base.strokes, strokes, there?.strokes ?? []);
  // A second conflict this soon is passed on: the next attempt merges again.
  return {
    layer: await server.put(partId, page, visibility, there?.revision_id ?? null, merged),
    strokes: merged,
    merged: true
  };
}

/** Why a save failed, and so what happens to the notes. */
export type Failure =
  /** The server can't be reached: they wait for it. */
  | 'unreachable'
  /** Signed out on the server (the session expired): they wait for a sign-in. */
  | 'signed-out'
  /** The server won't ever take them (part gone, no longer shared, strokes
   * rejected): kept, but not tried again. */
  | 'refused'
  /** Anything else (a server error): tried again later. */
  | 'error';

export function failure(error: unknown): Failure {
  if (isUnreachable(error)) return 'unreachable';
  if (error instanceof ApiError) {
    if (error.status === 401) return 'signed-out';
    if ([403, 404, 413, 422].includes(error.status)) return 'refused';
  }
  return 'error';
}

export interface SaveWaitingResult {
  /** Parts whose waiting notes were all saved. */
  saved: string[];
  /** Why it stopped early, if it did. */
  stopped: Failure | null;
}

/**
 * Save every part's waiting notes, except `skip` (the part on screen,
 * which the viewer saves itself). Stops at the first sign that the server
 * can't be reached or the session is gone; a part the server refuses is
 * marked and passed over. `onPart` runs after each part is saved, to keep
 * the copy on this device up to date.
 */
export async function saveWaiting<L extends SavedLayer>(
  server: Server<L>,
  skip: (partId: string) => boolean,
  onPart?: (partId: string) => Promise<void>,
  // Left out: localStorage (a default parameter fills in undefined).
  storage?: KeyValue | null
): Promise<SaveWaitingResult> {
  const result: SaveWaitingResult = { saved: [], stopped: null };
  const waiting: Record<string, PendingPart> = readAll(storage);
  for (const [partId, part] of Object.entries(waiting)) {
    if (part.refused || skip(partId)) continue;
    try {
      for (const [at, layer] of Object.entries(part.layers)) {
        const saved = await saveLayer(server, partId, at, layer.strokes, layer.base);
        const base = { revision: saved.layer.revision_id, strokes: saved.strokes };
        savedLayer(partId, at, layer.strokes, base, storage);
      }
      result.saved.push(partId);
      await onPart?.(partId).catch(() => undefined);
    } catch (error) {
      const why = failure(error);
      if (why === 'refused') {
        refusePart(partId, storage);
        continue;
      }
      result.stopped = why;
      return result;
    }
  }
  return result;
}
