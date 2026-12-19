import { describe, expect, it } from 'vitest';
import {
  deletedBy,
  deletedMessage,
  erasedIn,
  isEmpty,
  pieceComesWith,
  restoreError,
  restoreUrl,
  restoredMessage
} from './recently-deleted';

const now = new Date('2026-12-17T12:00:00Z');

describe('restoreUrl', () => {
  it('names each kind', () => {
    expect(restoreUrl('piece', 'a')).toBe('/api/v1/recently-deleted/pieces/a/restore');
    expect(restoreUrl('part', 'b')).toBe('/api/v1/recently-deleted/parts/b/restore');
    expect(restoreUrl('setlist', 'c')).toBe('/api/v1/recently-deleted/setlists/c/restore');
    expect(restoreUrl('track', 'd')).toBe('/api/v1/recently-deleted/tracks/d/restore');
  });
});

describe('erasedIn', () => {
  it('counts whole days left, rounding up', () => {
    expect(erasedIn('2026-12-20T11:00:00Z', now)).toBe('erased in 3 days');
    expect(erasedIn('2026-12-19T13:00:00Z', now)).toBe('erased in 3 days');
  });
  it('says within a day, then soon', () => {
    expect(erasedIn('2026-12-18T11:00:00Z', now)).toBe('erased within a day');
    expect(erasedIn('2026-12-17T11:00:00Z', now)).toBe('erased soon');
  });
});

describe('wording', () => {
  it('names who deleted it when known', () => {
    expect(deletedBy('sam')).toBe('deleted by sam');
    expect(deletedBy(null)).toBe('deleted');
  });
  it('says what a piece comes back with', () => {
    expect(pieceComesWith({ parts: 1, setlist_entries: 0 })).toBe('1 part');
    expect(pieceComesWith({ parts: 3, setlist_entries: 1 })).toBe('3 parts, on 1 setlist');
    expect(pieceComesWith({ parts: 2, setlist_entries: 4 })).toBe('2 parts, on 4 setlists');
  });
  it('mentions setlist places only for a piece that had some', () => {
    expect(restoredMessage('piece', 'Elegy', 2)).toBe('Restored Elegy, and its place on 2 setlists.');
    expect(restoredMessage('piece', 'Elegy', 1)).toBe('Restored Elegy, and its place on 1 setlist.');
    expect(restoredMessage('piece', 'Elegy')).toBe('Restored Elegy.');
    expect(restoredMessage('setlist', 'Sunday', 3)).toBe('Restored Sunday.');
  });
  it('calls a part a part', () => {
    expect(deletedMessage('part', 'Cello')).toBe('Deleted the Cello part.');
    expect(deletedMessage('piece', 'Elegy')).toBe('Deleted Elegy.');
    expect(deletedMessage('track', 'Slow take')).toBe('Deleted the track Slow take.');
  });
});

describe('isEmpty', () => {
  const none = { pieces: [], parts: [], setlists: [], retention_days: 30 };
  it('is empty only with nothing in any section', () => {
    expect(isEmpty(none)).toBe(true);
    // A server from before tracks sends no tracks list.
    expect(isEmpty({ ...none, tracks: [] })).toBe(true);
    for (const key of ['pieces', 'parts', 'tracks', 'setlists'] as const) {
      expect(isEmpty({ ...none, [key]: [{}] } as never)).toBe(false);
    }
  });
});

describe('restoreError', () => {
  it('explains a part on a deleted piece', () => {
    expect(restoreError('piece_deleted', 'Cello')).toBe('Cello is on a deleted piece. Restore the piece first.');
  });
  it('explains a track on a deleted part', () => {
    expect(restoreError('part_deleted', 'Slow')).toBe('Slow is on a deleted part. Restore the part first.');
  });
  it('explains something already gone', () => {
    for (const code of [
      'deleted_piece_not_found',
      'deleted_part_not_found',
      'deleted_track_not_found',
      'deleted_setlist_not_found'
    ]) {
      expect(restoreError(code, 'X')).toBe("X can't be restored any more: it was restored already, or erased.");
    }
  });
  it('falls back to try again', () => {
    expect(restoreError(undefined, 'X')).toBe("Couldn't restore X. Try again.");
    expect(restoreError('deleted_x', 'X')).toBe("Couldn't restore X. Try again.");
  });
});
