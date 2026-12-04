import { describe, expect, it } from 'vitest';
import { claim, clearAll, forgetPart, putLayer, readAll, readPart, refusePart, savedLayer } from './pending';
import { memoryStorage, stroke } from './testing';

const [a, b, c, d] = [stroke(1), stroke(2), stroke(3), stroke(4)];
const base = { revision: 'r1', strokes: [a] };

describe('pending notes', () => {
  it('keeps a layer per part and lists the parts', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a, b], base, 'Ave Maria', 'u1', storage);
    putLayer('p2', '3:general', [c], { revision: null, strokes: [] }, null, 'u1', storage);
    expect(readPart('p1', storage)).toEqual({ title: 'Ave Maria', layers: { '1:private': { strokes: [a, b], base } } });
    expect(Object.keys(readAll(storage)).sort()).toEqual(['p1', 'p2']);
    expect(readPart('missing', storage)).toBeNull();
  });

  it('keeps the base a layer started from while it waits', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a, b], base, 'Ave Maria', 'u1', storage);
    // A later session offline loads the device copy, which may say anything.
    putLayer('p1', '1:private', [a, b, c], { revision: 'r0', strokes: [a, b] }, null, 'u1', storage);
    expect(readPart('p1', storage)?.layers['1:private']).toEqual({ strokes: [a, b, c], base });
    expect(readPart('p1', storage)?.title).toBe('Ave Maria');
  });

  it('stops waiting once saved, if nothing changed meanwhile', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a, b], base, null, 'u1', storage);
    putLayer('p1', '2:private', [c], { revision: null, strokes: [] }, null, 'u1', storage);
    savedLayer('p1', '1:private', [a, b], { revision: 'r2', strokes: [a, b] }, storage);
    expect(Object.keys(readPart('p1', storage)!.layers)).toEqual(['2:private']);
    savedLayer('p1', '2:private', [c], { revision: 'r3', strokes: [c] }, storage);
    expect(readPart('p1', storage)).toBeNull();
    expect(storage.map.size).toBe(1); // only the owner
  });

  it('keeps a change made during the save, rebased onto what was saved', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a, b], base, null, 'u1', storage);
    // Drawn while the save was under way.
    putLayer('p1', '1:private', [a, b, c], base, null, 'u1', storage);
    // The server merged another device's stroke d in.
    savedLayer('p1', '1:private', [a, b], { revision: 'r2', strokes: [a, d, b] }, storage);
    expect(readPart('p1', storage)?.layers['1:private']).toEqual({
      strokes: [a, d, b, c],
      base: { revision: 'r2', strokes: [a, d, b] }
    });
  });

  it('names the piece once it is known, and ignores an empty entry', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a], base, null, 'u1', storage);
    putLayer('p1', '1:private', [a, b], base, 'Ave Maria', 'u1', storage);
    expect(readPart('p1', storage)?.title).toBe('Ave Maria');
    storage.setItem('openclef.pending-notes.p2', JSON.stringify({ title: null, layers: {} }));
    expect(readPart('p2', storage)).toBeNull();
    expect(Object.keys(readAll(storage))).toEqual(['p1']);
  });

  it('marks a part the server refuses, keeping its notes', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a], base, null, 'u1', storage);
    refusePart('p1', storage);
    expect(readPart('p1', storage)).toMatchObject({ refused: true, layers: { '1:private': { strokes: [a] } } });
    forgetPart('p1', storage);
    expect(readPart('p1', storage)).toBeNull();
  });

  it("belongs to one account: another's are deleted", () => {
    const storage = memoryStorage();
    storage.setItem('openclef.unrelated', 'x');
    putLayer('p1', '1:private', [a], base, null, 'u1', storage);
    claim('u1', storage);
    expect(readPart('p1', storage)).not.toBeNull();
    claim('u2', storage);
    expect(readAll(storage)).toEqual({});
    putLayer('p2', '1:private', [b], base, null, 'u2', storage);
    // Writing as a third account drops the second's.
    putLayer('p3', '1:private', [c], base, null, 'u3', storage);
    expect(Object.keys(readAll(storage))).toEqual(['p3']);
    expect(storage.getItem('openclef.unrelated')).toBe('x');
  });

  it('clears everything on sign-out', () => {
    const storage = memoryStorage();
    putLayer('p1', '1:private', [a], base, null, 'u1', storage);
    clearAll(storage);
    expect(readAll(storage)).toEqual({});
    expect(storage.map.size).toBe(0);
    // The next account to write claims it afresh.
    putLayer('p1', '1:private', [a], base, null, 'u2', storage);
    expect(readPart('p1', storage)).not.toBeNull();
  });

  it('reports full storage to the caller', () => {
    const storage = memoryStorage();
    claim('u1', storage);
    storage.setItem = () => {
      throw new DOMException('full', 'QuotaExceededError');
    };
    expect(() => putLayer('p1', '1:private', [a], base, null, 'u1', storage)).toThrow();
  });
});
