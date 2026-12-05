import { describe, expect, it } from 'vitest';
import {
  activeFilters,
  parseFolded,
  PREVIEW,
  serializeFolded,
  shownValues,
  toggled,
  withoutFilters
} from './filters';

const q = (s: string) => new URLSearchParams(s);

describe('toggled', () => {
  it('adds and removes repeating values', () => {
    expect(toggled(q('tag=Hymns'), 'tag', 'Choral').toString()).toBe('tag=Hymns&tag=Choral');
    expect(toggled(q('tag=Hymns&tag=Choral'), 'tag', 'Hymns').toString()).toBe('tag=Choral');
    expect(toggled(q('composer=A'), 'composer', 'B').getAll('composer')).toEqual(['A', 'B']);
  });

  it('replaces or clears a one-value filter', () => {
    expect(toggled(q('key=C+major'), 'key', 'D major').getAll('key')).toEqual(['D major']);
    expect(toggled(q('key=C+major'), 'key', 'C major').has('key')).toBe(false);
  });

  it('goes back to the first page and keeps the rest', () => {
    const next = toggled(q('q=bach&page=3&scope=mine'), 'period', 'Baroque');
    expect(next.has('page')).toBe(false);
    expect(next.get('q')).toBe('bach');
    expect(next.get('scope')).toBe('mine');
  });
});

describe('activeFilters and withoutFilters', () => {
  it('lists chosen values in panel order', () => {
    expect(activeFilters(q('key=C+major&tag=Hymns&q=x&tag=Choral'))).toEqual([
      { name: 'tag', value: 'Hymns' },
      { name: 'tag', value: 'Choral' },
      { name: 'key', value: 'C major' }
    ]);
  });

  it('clears filters but keeps search and the page you are on', () => {
    expect(withoutFilters(q('q=x&tag=a&group=g&scope=mine&difficulty=2&page=2')).toString()).toBe(
      'q=x&group=g&scope=mine'
    );
  });
});

describe('shownValues', () => {
  const entries = Array.from({ length: PREVIEW + 3 }, (_, i) => ({ value: `v${i}`, count: 10 - i }));

  it('shows the first few, plus chosen values further down', () => {
    const shown = shownValues(entries, [`v${PREVIEW + 1}`, 'v0'], false).map((e) => e.value);
    expect(shown).toHaveLength(PREVIEW + 1);
    expect(shown.at(-1)).toBe(`v${PREVIEW + 1}`);
  });

  it('shows everything when expanded', () => {
    expect(shownValues(entries, [], true)).toHaveLength(entries.length);
  });
});

describe('folded sections', () => {
  it('round-trips and ignores junk', () => {
    expect([...parseFolded(serializeFolded(new Set(['composer', 'key'])))]).toEqual(['composer', 'key']);
    expect(parseFolded('["composer","nope",3]')).toEqual(new Set(['composer']));
    expect(parseFolded('{')).toEqual(new Set());
    expect(parseFolded(null)).toEqual(new Set());
    expect(parseFolded('{"a":1}')).toEqual(new Set());
  });
});
