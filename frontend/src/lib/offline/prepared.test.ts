import { describe, expect, it } from 'vitest';
import { ApiError, type SetlistDetail, type SetlistEntry, type User } from '$lib/api';
import {
  emptyManifest,
  formatBytes,
  reconciled,
  isUnreachable,
  offlineStatus,
  partsOf,
  stillCurrent,
  viewSizes,
  totalBytes,
  withPrepared,
  withoutSetlist
} from './prepared';

const alice = { id: 'alice', username: 'alice' } as User;
const now = new Date('2026-11-29T12:00:00Z');

function entry(id: string, part: string | null, extra: Partial<SetlistEntry> = {}): SetlistEntry {
  return {
    id,
    position: 0,
    yours: true,
    available: true,
    removed: null,
    removed_by: null,
    arrangement_id: `piece-${id}`,
    title: id,
    subtitle: null,
    composer: [],
    part_id: null,
    effective_part_id: part,
    part_label: 'Full score',
    page_count: 2,
    thumbnail_ready: true,
    ...extra
  };
}

/** Recital: Anthem, Hymn twice (one part), a piece with no parts, and one
 * that is no longer shared. Concert shares Hymn's part. */
function recital(): SetlistDetail {
  return {
    id: 'recital',
    name: 'Recital',
    owner_id: 'alice',
    owner_username: 'alice',
    item_count: 5,
    created_at: '',
    updated_at: '',
    can_edit: true,
    can_manage: true,
    shared: false,
    items: [
      entry('anthem', 'p-anthem'),
      entry('hymn', 'p-hymn'),
      entry('empty', null),
      entry('gone', 'p-gone', { available: false, removed: 'unshared' }),
      entry('hymn-again', 'p-hymn')
    ]
  };
}

function concert(): SetlistDetail {
  return {
    ...recital(),
    id: 'concert',
    name: 'Concert',
    items: [entry('hymn', 'p-hymn'), entry('lullaby', 'p-lullaby')]
  };
}

describe('partsOf', () => {
  it('lists each part the player opens once, skipping what it skips', () => {
    expect(partsOf(recital())).toEqual(['p-anthem', 'p-hymn']);
  });
});

describe('offlineStatus', () => {
  it('is not prepared on a fresh device', () => {
    expect(offlineStatus(emptyManifest(), recital(), true)).toEqual({
      prepared: false,
      needed: 2,
      saved: 0,
      ready: false,
      shell: true,
      changed: false,
      bytes: 0
    });
  });
  it('is ready once every part is saved', () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100, 'p-hymn': 50 }, now);
    expect(offlineStatus(manifest, recital(), true)).toMatchObject({
      prepared: true,
      saved: 2,
      ready: true,
      bytes: 150
    });
  });
  it("is not ready when the app itself can't open offline", () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100, 'p-hymn': 50 }, now);
    expect(offlineStatus(manifest, recital(), false)).toMatchObject({ saved: 2, shell: false, ready: false });
  });
  it('is not ready when a part failed to save', () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100 }, now);
    expect(offlineStatus(manifest, recital(), true)).toMatchObject({
      prepared: true,
      saved: 1,
      ready: false,
      changed: false
    });
  });
  it('notices a change to the pieces, their order, parts or names', () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100, 'p-hymn': 50 }, now);
    const reordered = recital();
    reordered.items.reverse();
    const renamed = { ...recital(), name: 'Spring recital' };
    const otherPart = recital();
    otherPart.items[0] = entry('anthem', 'p-hymn');
    const retitled = recital();
    retitled.items[1] = entry('hymn', 'p-hymn', { title: 'Hymn (new edition)' });
    for (const live of [reordered, renamed, otherPart, retitled]) {
      expect(offlineStatus(manifest, live, true)).toMatchObject({ changed: true, ready: false });
    }
    // A piece the player skips anyway changes nothing.
    const skipped = recital();
    skipped.items[3] = entry('gone', 'p-other', { available: false, removed: 'deleted' });
    expect(offlineStatus(manifest, skipped, true)).toMatchObject({ changed: false, ready: true });
  });
  it('counts a part saved for another setlist', () => {
    const { manifest } = withPrepared(emptyManifest(), concert(), alice, { 'p-hymn': 50, 'p-lullaby': 30 }, now);
    // Recital isn't prepared, but its Hymn is already on the device.
    expect(offlineStatus(manifest, recital(), true)).toMatchObject({ prepared: false, saved: 1, bytes: 50 });
  });
});

describe('withPrepared', () => {
  it('records the account, so another one is never shown it', () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, {}, now);
    expect(manifest.user?.id).toBe('alice');
    expect(manifest.setlists.recital).toMatchObject({
      name: 'Recital',
      parts: ['p-anthem', 'p-hymn'],
      preparedAt: now.toISOString()
    });
  });
  it('frees a part the setlist dropped that no other setlist needs', () => {
    let { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100, 'p-hymn': 50 }, now);
    ({ manifest } = withPrepared(manifest, concert(), alice, { 'p-lullaby': 30 }, now));
    // Recital drops Anthem and Hymn. Hymn is still on Concert.
    const shorter = { ...recital(), items: [entry('lullaby', 'p-lullaby')] };
    const result = withPrepared(manifest, shorter, alice, {}, now);
    expect(result.unused).toEqual(['p-anthem']);
    expect(Object.keys(result.manifest.sizes).sort()).toEqual(['p-hymn', 'p-lullaby']);
  });
});

describe('withoutSetlist', () => {
  it('keeps the parts another prepared setlist still needs', () => {
    let { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100, 'p-hymn': 50 }, now);
    ({ manifest } = withPrepared(manifest, concert(), alice, { 'p-lullaby': 30 }, now));
    const result = withoutSetlist(manifest, 'recital');
    expect(result.unused).toEqual(['p-anthem']);
    expect(Object.keys(result.manifest.setlists)).toEqual(['concert']);
    expect(totalBytes(result.manifest)).toBe(80);
    const both = withoutSetlist(result.manifest, 'concert');
    expect(both.unused.sort()).toEqual(['p-hymn', 'p-lullaby']);
    expect(totalBytes(both.manifest)).toBe(0);
  });
  it('changes nothing for a setlist that was never prepared', () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100 }, now);
    expect(withoutSetlist(manifest, 'concert')).toEqual({ manifest, unused: [] });
  });
});

describe('reconciled', () => {
  it('forgets parts the browser cleared, and changes nothing otherwise', () => {
    const { manifest } = withPrepared(emptyManifest(), recital(), alice, { 'p-anthem': 100, 'p-hymn': 50 }, now);
    expect(reconciled(manifest, ['p-anthem', 'p-hymn'])).toBe(manifest);
    const cleared = reconciled(manifest, ['p-hymn']);
    expect(cleared.sizes).toEqual({ 'p-hymn': 50 });
    expect(offlineStatus(cleared, recital(), true)).toMatchObject({ prepared: true, saved: 1, ready: false });
  });
});

describe('isUnreachable', () => {
  it('is a network failure or a gateway error, never a refusal', () => {
    expect(isUnreachable(new TypeError('Failed to fetch'))).toBe(true);
    expect(isUnreachable(new ApiError(502, 'Bad Gateway'))).toBe(true);
    expect(isUnreachable(new ApiError(504, 'Gateway Timeout'))).toBe(true);
    expect(isUnreachable(new ApiError(401, 'not_authenticated'))).toBe(false);
    expect(isUnreachable(new ApiError(500, 'boom'))).toBe(false);
    expect(isUnreachable(new Error('x'))).toBe(false);
    // A network that accepts the connection but never answers.
    expect(isUnreachable(new DOMException('signal timed out', 'TimeoutError'))).toBe(true);
    expect(isUnreachable(new DOMException('aborted', 'AbortError'))).toBe(true);
    expect(isUnreachable(new DOMException('no', 'NotAllowedError'))).toBe(false);
  });
});

describe('formatBytes', () => {
  it('reads like a file size', () => {
    expect(formatBytes(0)).toBe('1 KB');
    expect(formatBytes(650 * 1024)).toBe('650 KB');
    expect(formatBytes(2.5 * 1024 * 1024)).toBe('2.5 MB');
    expect(formatBytes(48.4 * 1024 * 1024)).toBe('48 MB');
  });
});

describe('a lighter copy (openclef#87)', () => {
  it('keeps a saved part only while it is the file the viewer gets', () => {
    expect(stillCurrent(undefined, 100)).toBe(false);
    expect(stillCurrent(100, 100)).toBe(true);
    expect(stillCurrent(5000, 100)).toBe(false);
    // A server from before sizes were sent: keep what is saved.
    expect(stillCurrent(5000, undefined)).toBe(true);
    expect(stillCurrent(5000, null)).toBe(true);
  });

  it('reads each playable part size from the setlist', () => {
    const setlist = recital();
    setlist.items = [
      entry('anthem', 'p-anthem', { view_bytes: 10 }),
      entry('old', 'p-old'),
      entry('empty', null, { view_bytes: null }),
      entry('gone', 'p-gone', { available: false, removed: 'deleted', view_bytes: 30 })
    ];
    expect(viewSizes(setlist)).toEqual({ 'p-anthem': 10 });
  });
});
