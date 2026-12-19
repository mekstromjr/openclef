import { describe, expect, it } from 'vitest';
import { keptPages, shouldPrepare, toClose, wanted } from './standby';

const next = { url: '/api/v1/parts/b/file#2', partId: 'b' };
const previous = { url: '/api/v1/parts/a/file#0', partId: 'a' };

describe('pieces held open (openclef#90)', () => {
  it('keeps only the pieces either side', () => {
    expect(wanted({ next, previous })).toEqual(new Set([next.url, previous.url]));
    expect(wanted({ next: null })).toEqual(new Set());
    expect(wanted(undefined)).toEqual(new Set());
    expect(toClose([next.url, previous.url, '/far#7'], { next, previous })).toEqual(['/far#7']);
    // Jumped elsewhere in the set: both old neighbours go.
    expect(toClose([next.url, previous.url], { next: { url: '/x#9', partId: 'x' } })).toEqual([next.url, previous.url]);
  });

  it('opens the next piece once, never the one on screen', () => {
    expect(shouldPrepare(next, [], null, previous.url)).toBe(true);
    expect(shouldPrepare(next, [next.url], null, previous.url)).toBe(false);
    expect(shouldPrepare(next, [], next.url, previous.url)).toBe(false);
    expect(shouldPrepare(next, [], null, next.url)).toBe(false);
    expect(shouldPrepare(null, [], null, null)).toBe(false);
  });

  it('keeps the pages on screen of a piece being left', () => {
    expect(keptPages(12, false, 12)).toEqual([12]);
    expect(keptPages(11, true, 12)).toEqual([11, 12]);
    expect(keptPages(12, true, 12)).toEqual([12]);
  });

  it('tells repeats of one part apart by their fragment', () => {
    // The same part twice in a row: the next is a different url.
    expect(shouldPrepare({ url: '/api/v1/parts/a/file#1', partId: 'a' }, [], null, '/api/v1/parts/a/file#0')).toBe(
      true
    );
  });
});
