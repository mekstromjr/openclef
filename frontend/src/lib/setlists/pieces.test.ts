import { describe, expect, it } from 'vitest';
import { pieceRows, piecesKey, setPosition, unavailableText } from './pieces';

const open = (id: string, title: string, part: string | null = 'Full Score') => ({
  id,
  available: true,
  removed: null,
  removed_by: null,
  title,
  part_label: part
});
const deleted = (id: string, title: string, by: string | null = 'owner') => ({
  id,
  available: false,
  removed: 'deleted' as const,
  removed_by: by,
  title,
  // The server may still send the label it had; the list doesn't show it.
  part_label: 'Old part' as string | null
});
const unshared = (id: string, title: string, by: string | null = 'owner') => ({
  ...deleted(id, title, by),
  removed: 'unshared' as const
});
const hidden = (id: string) => ({
  id,
  available: false,
  removed: null,
  removed_by: null,
  title: null,
  part_label: null
});

describe('pieceRows', () => {
  const set = [open('a', 'Hymn'), hidden('b'), open('c', 'Trio', 'Cello'), deleted('d', 'Gone'), open('e', 'Finale')];

  it('lists every entry by its place in the set', () => {
    expect(pieceRows(set, 0).map((row) => [row.id, row.position])).toEqual([
      ['a', 1],
      ['b', 2],
      ['c', 3],
      ['d', 4],
      ['e', 5]
    ]);
  });

  it('counts only openable entries for the player index', () => {
    expect(pieceRows(set, 0).map((row) => row.playIndex)).toEqual([0, null, 1, null, 2]);
  });

  it('marks exactly the current openable entry', () => {
    expect(
      pieceRows(set, 1)
        .filter((row) => row.current)
        .map((row) => row.id)
    ).toEqual(['c']);
    expect(
      pieceRows(set, 2)
        .filter((row) => row.current)
        .map((row) => row.id)
    ).toEqual(['e']);
    expect(pieceRows(set, 9).some((row) => row.current)).toBe(false);
  });

  it('shows the part of openable entries only', () => {
    const rows = pieceRows(set, 0);
    expect(rows[2].part).toBe('Cello');
    expect(rows[3].part).toBeNull();
  });

  it('keeps a removed title but withholds a hidden one', () => {
    const rows = pieceRows(set, 0);
    expect(rows[3]).toMatchObject({ title: 'Gone', unavailable: 'Deleted by owner' });
    expect(rows[1].title).not.toContain('null');
    expect(rows[1]).toMatchObject({ unavailable: 'Not shared with you', playIndex: null, current: false });
    expect(rows[0].unavailable).toBeNull();
  });

  it('names an untitled openable piece', () => {
    expect(pieceRows([{ ...open('x', ''), title: null }], 0)[0].title).toBe('Untitled');
  });
});

describe('unavailableText', () => {
  it('says why, and by whom when known', () => {
    expect(unavailableText(deleted('d', 'x'))).toBe('Deleted by owner');
    expect(unavailableText(deleted('d', 'x', null))).toBe('Deleted');
    expect(unavailableText(unshared('u', 'x'))).toBe('No longer shared with you by owner');
    expect(unavailableText(unshared('u', 'x', null))).toBe('No longer shared with you');
    expect(unavailableText(hidden('h'))).toBe('Not shared with you');
  });
});

describe('setPosition', () => {
  const set = [hidden('a'), open('b', 'B'), deleted('c', 'C'), open('d', 'D')];
  it('turns the player index into the place in the set', () => {
    expect(setPosition(set, 0)).toBe(2);
    expect(setPosition(set, 1)).toBe(4);
  });
  it('is 0 past the end', () => {
    expect(setPosition(set, 2)).toBe(0);
    expect(setPosition([], 0)).toBe(0);
  });
});

describe('piecesKey', () => {
  const press = (key: string, extra: Partial<KeyboardEvent> = {}) => ({
    key,
    metaKey: false,
    ctrlKey: false,
    altKey: false,
    ...extra
  });

  it('toggles on P, either case', () => {
    expect(piecesKey(press('p'), false, false)).toBe('toggle');
    expect(piecesKey(press('P'), true, false)).toBe('toggle');
  });
  it('closes on Escape only when open', () => {
    expect(piecesKey(press('Escape'), true, false)).toBe('close');
    expect(piecesKey(press('Escape'), false, false)).toBeNull();
  });
  it('leaves modified keys to the browser', () => {
    expect(piecesKey(press('p', { metaKey: true }), false, false)).toBeNull();
    expect(piecesKey(press('p', { ctrlKey: true }), false, false)).toBeNull();
    expect(piecesKey(press('p', { altKey: true }), false, false)).toBeNull();
  });
  it('never takes a page-turn key', () => {
    expect(piecesKey(press('p'), false, true)).toBeNull();
    expect(piecesKey(press('Escape'), true, true)).toBeNull();
  });
  it('ignores other keys', () => {
    expect(piecesKey(press('f'), true, false)).toBeNull();
  });
});
