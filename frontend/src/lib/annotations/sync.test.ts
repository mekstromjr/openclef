import { describe, expect, it } from 'vitest';
import { ApiError } from '$lib/api';
import { memoryStorage, stroke } from './testing';
import { putLayer, readAll, readPart } from './pending';
import { failure, saveLayer, saveWaiting, type SavedLayer, type Server } from './sync';
import type { Stroke, Visibility } from './strokes';

const [a, b, c, d] = [stroke(1), stroke(2), stroke(3), stroke(4)];

/** A server holding one revision per layer, refusing saves that don't
 * name the latest (409), as the real one does. */
function fakeServer(start: Record<string, { revision: string; strokes: Stroke[] }> = {}) {
  const layers = new Map(Object.entries(start));
  let next = 100;
  const puts: { partId: string; at: string; parent: string | null; strokes: Stroke[] }[] = [];
  const fail = new Map<string, unknown>();
  const toLayer = (at: string, value: { revision: string; strokes: Stroke[] }): SavedLayer => {
    const [, page, visibility] = at.split(':');
    return {
      page_number: Number(page),
      visibility: visibility as Visibility,
      mine: true,
      revision_id: value.revision,
      strokes: value.strokes
    };
  };
  const server: Server = {
    async put(partId, page, visibility, parent, strokes) {
      const at = `${partId}:${page}:${visibility}`;
      if (fail.has(partId)) throw fail.get(partId);
      puts.push({ partId, at, parent, strokes });
      const current = layers.get(at);
      if ((current?.revision ?? null) !== parent) throw new ApiError(409, 'conflict');
      const saved = { revision: `r${next++}`, strokes };
      layers.set(at, saved);
      return toLayer(at, saved);
    },
    async layers(partId) {
      if (fail.has(partId)) throw fail.get(partId);
      return [...layers.entries()]
        .filter(([at]) => at.startsWith(`${partId}:`))
        .map(([at, value]) => toLayer(at, value));
    }
  };
  return { server, layers, puts, fail };
}

describe('saveLayer', () => {
  it('saves against the revision it started from', async () => {
    const { server, layers } = fakeServer({ 'p1:1:private': { revision: 'r1', strokes: [a] } });
    const saved = await saveLayer(server, 'p1', '1:private', [a, b], { revision: 'r1', strokes: [a] });
    expect(saved.merged).toBe(false);
    expect(layers.get('p1:1:private')?.strokes).toEqual([a, b]);
  });

  it('merges with what another device saved meanwhile', async () => {
    // Offline here, a was erased and c drawn; elsewhere d was added.
    const { server, layers } = fakeServer({ 'p1:1:private': { revision: 'r2', strokes: [a, b, d] } });
    const saved = await saveLayer(server, 'p1', '1:private', [b, c], { revision: 'r1', strokes: [a, b] });
    expect(saved.merged).toBe(true);
    expect(saved.strokes).toEqual([b, d, c]);
    expect(layers.get('p1:1:private')?.strokes).toEqual([b, d, c]);
  });

  it('merges with the same layer only', async () => {
    const { server, layers } = fakeServer({
      'p1:1:general': { revision: 'g1', strokes: [c] },
      'p1:1:private': { revision: 'r2', strokes: [a, d] }
    });
    await saveLayer(server, 'p1', '1:private', [a, b], { revision: 'r1', strokes: [a] });
    expect(layers.get('p1:1:private')?.strokes).toEqual([a, d, b]);
    expect(layers.get('p1:1:general')?.strokes).toEqual([c]);
  });

  it('passes on any other refusal without merging', async () => {
    const { server, fail } = fakeServer();
    let fetched = false;
    const watched: Server = { put: server.put, layers: async (id) => ((fetched = true), server.layers(id)) };
    fail.set('p1', new ApiError(500, 'oops'));
    await expect(saveLayer(watched, 'p1', '1:private', [a], { revision: null, strokes: [] })).rejects.toThrow();
    expect(fetched).toBe(false);
  });

  it("doesn't add twice what a lost answer had already saved", async () => {
    const { server, layers } = fakeServer({ 'p1:1:private': { revision: 'r2', strokes: [a, b] } });
    await saveLayer(server, 'p1', '1:private', [a, b], { revision: 'r1', strokes: [a] });
    expect(layers.get('p1:1:private')?.strokes).toEqual([a, b]);
  });
});

describe('failure', () => {
  it('sorts errors by what happens to the notes', () => {
    expect(failure(new TypeError('Failed to fetch'))).toBe('unreachable');
    expect(failure(new DOMException('slow', 'TimeoutError'))).toBe('unreachable');
    expect(failure(new ApiError(503, 'down'))).toBe('unreachable');
    expect(failure(new ApiError(401, 'who'))).toBe('signed-out');
    for (const status of [403, 404, 413, 422]) expect(failure(new ApiError(status, 'no'))).toBe('refused');
    expect(failure(new ApiError(409, 'again'))).toBe('error');
    expect(failure(new ApiError(500, 'oops'))).toBe('error');
  });
});

describe('saveWaiting', () => {
  it('saves every waiting part but the one on screen', async () => {
    const storage = memoryStorage();
    const { server, layers } = fakeServer();
    putLayer('p1', '1:private', [a], { revision: null, strokes: [] }, null, 'u1', storage);
    putLayer('p1', '2:general', [b], { revision: null, strokes: [] }, null, 'u1', storage);
    putLayer('p2', '1:private', [c], { revision: null, strokes: [] }, null, 'u1', storage);
    const copied: string[] = [];
    const result = await saveWaiting(
      server,
      (id) => id === 'p2',
      async (id) => void copied.push(id),
      storage
    );
    expect(result).toEqual({ saved: ['p1'], stopped: null });
    expect(copied).toEqual(['p1']);
    expect(layers.get('p1:2:general')?.strokes).toEqual([b]);
    expect(Object.keys(readAll(storage))).toEqual(['p2']);
  });

  it('stops while the server is unreachable, keeping everything', async () => {
    const storage = memoryStorage();
    const { server, fail, puts } = fakeServer();
    putLayer('p1', '1:private', [a], { revision: null, strokes: [] }, null, 'u1', storage);
    putLayer('p2', '1:private', [b], { revision: null, strokes: [] }, null, 'u1', storage);
    fail.set('p1', new TypeError('Failed to fetch'));
    fail.set('p2', new TypeError('Failed to fetch'));
    expect(await saveWaiting(server, () => false, undefined, storage)).toEqual({ saved: [], stopped: 'unreachable' });
    expect(puts).toHaveLength(0);
    expect(Object.keys(readAll(storage)).sort()).toEqual(['p1', 'p2']);
  });

  it('stops for a sign-in when the session is gone', async () => {
    const storage = memoryStorage();
    const { server, fail } = fakeServer();
    putLayer('p1', '1:private', [a], { revision: null, strokes: [] }, null, 'u1', storage);
    fail.set('p1', new ApiError(401, 'who'));
    expect((await saveWaiting(server, () => false, undefined, storage)).stopped).toBe('signed-out');
    expect(readPart('p1', storage)?.refused).toBeUndefined();
  });

  it('passes over a part the server refuses, and leaves it be after', async () => {
    const storage = memoryStorage();
    const { server, fail, puts } = fakeServer();
    putLayer('p1', '1:private', [a], { revision: null, strokes: [] }, null, 'u1', storage);
    putLayer('p2', '1:private', [b], { revision: null, strokes: [] }, null, 'u1', storage);
    fail.set('p1', new ApiError(404, 'gone'));
    expect(await saveWaiting(server, () => false, undefined, storage)).toEqual({ saved: ['p2'], stopped: null });
    expect(readPart('p1', storage)).toMatchObject({ refused: true, layers: { '1:private': { strokes: [a] } } });
    fail.delete('p1');
    await saveWaiting(server, () => false, undefined, storage);
    expect(puts.filter((put) => put.partId === 'p1')).toHaveLength(0);
  });

  it('keeps both sides after two offline sessions and a server that moved on', async () => {
    const storage = memoryStorage();
    // Loaded online at r1 with [a]. Offline: drew b, closed the tab.
    putLayer('p1', '1:private', [a, b], { revision: 'r1', strokes: [a] }, null, 'u1', storage);
    // Opened again offline from a device copy that says r1 [a]; drew c.
    putLayer('p1', '1:private', [a, b, c], { revision: 'r1', strokes: [a] }, null, 'u1', storage);
    // Meanwhile another device added d.
    const { server, layers } = fakeServer({ 'p1:1:private': { revision: 'r2', strokes: [a, d] } });
    await saveWaiting(server, () => false, undefined, storage);
    expect(layers.get('p1:1:private')?.strokes).toEqual([a, d, b, c]);
    expect(readAll(storage)).toEqual({});
  });
});
