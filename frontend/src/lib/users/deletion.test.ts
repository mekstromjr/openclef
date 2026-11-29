import { describe, expect, it } from 'vitest';
import { ApiError, type DeletionPiece, type DeletionPlan } from '$lib/api';
import {
  deletionBody,
  deletionErrorMessage,
  groupOwner,
  keepPicks,
  lostSetlists,
  noPicks,
  partnerOutcomes,
  pieceOwner,
  reloadsPlan
} from './deletion';

const alice = { id: 'alice', username: 'alice' };
const admin = { id: 'admin', username: 'admin' };
const bob = { id: 'bob', username: 'bob' };
const carol = { id: 'carol', username: 'carol' };

/** Alice's account: her own setlist Recital shared with Bob, carrying
 * Anthem; Carol's setlist Concert, held by Bob, carrying Hymn; Bob is her
 * partner and inherits Lullaby; and a group Choir. */
function plan(): DeletionPlan {
  const recital = { id: 'recital', name: 'Recital', owner: null, holders: ['bob'] };
  const concert = { id: 'concert', name: 'Concert', owner: carol, holders: ['bob'] };
  const piece = (id: string, owner: typeof bob, extra: Partial<DeletionPiece> = {}): DeletionPiece => ({
    id,
    title: id,
    seen_by: ['setlist'],
    suggested_owner: owner,
    setlists: [],
    follows_setlist: null,
    ...extra
  });
  return {
    user: alice,
    partners: [bob],
    arrangements: [
      piece('anthem', admin, { setlists: [recital], follows_setlist: 'recital' }),
      piece('hymn', carol, { setlists: [concert] }),
      piece('lullaby', bob, { seen_by: ['partner'] })
    ],
    setlists: [{ id: 'recital', name: 'Recital', seen_by: ['share'], suggested_owner: admin }],
    groups: [{ id: 'choir', name: 'Choir', members: [bob, carol], suggested_owner: bob }],
    deleted: { arrangements: 2, setlists: 0, groups: 0 }
  };
}

const find = (p: DeletionPlan, id: string) => p.arrangements.find((piece) => piece.id === id)!;

describe('pieceOwner', () => {
  it('is the suggestion with no picks', () => {
    const p = plan();
    expect(p.arrangements.map((piece) => pieceOwner(p, noPicks(), piece))).toEqual(['admin', 'carol', 'bob']);
  });
  it("follows the pick for the account's own setlist", () => {
    const p = plan();
    const picks = { ...noPicks(), setlists: { recital: 'carol' } };
    expect(pieceOwner(p, picks, find(p, 'anthem'))).toBe('carol');
    // Hymn is on Carol's setlist, not Alice's: no pick of Alice's moves it.
    expect(pieceOwner(p, { ...picks, setlists: { concert: 'bob' } }, find(p, 'hymn'))).toBe('carol');
  });
  it("prefers the piece's own pick", () => {
    const p = plan();
    const picks = { ...noPicks(), setlists: { recital: 'carol' }, arrangements: { anthem: 'bob' } };
    expect(pieceOwner(p, picks, find(p, 'anthem'))).toBe('bob');
  });
});

describe('groupOwner', () => {
  it('is the pick, else the suggestion', () => {
    const p = plan();
    expect(groupOwner(p, noPicks(), 'choir')).toBe('bob');
    expect(groupOwner(p, { ...noPicks(), groups: { choir: 'carol' } }, 'choir')).toBe('carol');
  });
});

describe('lostSetlists', () => {
  it("keeps a piece on a setlist its owner owns or holds", () => {
    const p = plan();
    expect(p.arrangements.flatMap((piece) => lostSetlists(p, noPicks(), piece))).toEqual([]);
    // Bob holds Carol's Concert.
    const picks = { ...noPicks(), arrangements: { hymn: 'bob' } };
    expect(lostSetlists(p, picks, find(p, 'hymn'))).toEqual([]);
  });
  it('warns when the new owner neither owns nor holds the setlist', () => {
    const p = plan();
    const picks = { ...noPicks(), arrangements: { hymn: 'admin' } };
    expect(lostSetlists(p, picks, find(p, 'hymn')).map((s) => s.id)).toEqual(['concert']);
  });
  it("compares with the pick for the account's own setlist", () => {
    const p = plan();
    // Anthem pinned to the admin while Recital goes to Carol: the admin
    // neither owns Recital now nor holds it.
    const picks = { ...noPicks(), setlists: { recital: 'carol' }, arrangements: { anthem: 'admin' } };
    expect(lostSetlists(p, picks, find(p, 'anthem')).map((s) => s.id)).toEqual(['recital']);
    // Bob still holds it through his share.
    expect(lostSetlists(p, { ...picks, arrangements: { anthem: 'bob' } }, find(p, 'anthem'))).toEqual([]);
  });
});

describe('deletionBody', () => {
  it('is empty with no picks, or picks equal to the defaults', () => {
    const p = plan();
    const empty = { arrangements: {}, setlists: {}, groups: {} };
    expect(deletionBody(p, noPicks())).toEqual(empty);
    const same = { setlists: { recital: 'admin' }, arrangements: { hymn: 'carol' }, groups: { choir: 'bob' } };
    expect(deletionBody(p, same)).toEqual(empty);
  });
  it('leaves a following piece out so it keeps following', () => {
    const p = plan();
    // The dialog showed Anthem as Carol's once Recital went to Carol.
    const picks = { ...noPicks(), setlists: { recital: 'carol' }, arrangements: { anthem: 'carol' } };
    expect(deletionBody(p, picks)).toEqual({ arrangements: {}, setlists: { recital: 'carol' }, groups: {} });
  });
  it('sends a pick that differs, even one equal to the suggestion', () => {
    const p = plan();
    // Anthem's suggestion is the admin, but with Recital going to Carol the
    // server would give it to Carol: keeping it with the admin needs the pick.
    const picks = { ...noPicks(), setlists: { recital: 'carol' }, arrangements: { anthem: 'admin' } };
    expect(deletionBody(p, picks).arrangements).toEqual({ anthem: 'admin' });
    const moved = { ...noPicks(), arrangements: { lullaby: 'carol' }, groups: { choir: 'carol' } };
    expect(deletionBody(p, moved)).toEqual({
      arrangements: { lullaby: 'carol' },
      setlists: {},
      groups: { choir: 'carol' }
    });
  });
});

describe('partnerOutcomes', () => {
  it('counts the pieces each partner is given, and those that go elsewhere', () => {
    const p = plan();
    expect(partnerOutcomes(p, noPicks())).toEqual([{ partner: bob, given: 1, elsewhere: 0 }]);
    // Hymn wasn't seen as a partner: giving it to Bob adds one, and Lullaby
    // going to Carol is one Bob saw as a partner.
    const picks = { ...noPicks(), arrangements: { lullaby: 'carol', hymn: 'bob' } };
    expect(partnerOutcomes(p, picks)).toEqual([{ partner: bob, given: 1, elsewhere: 1 }]);
    expect(partnerOutcomes(p, { ...noPicks(), arrangements: { lullaby: 'carol' } })).toEqual([
      { partner: bob, given: 0, elsewhere: 1 }
    ]);
  });
});

describe('keepPicks', () => {
  const picks = {
    arrangements: { anthem: 'carol', gone: 'carol', lullaby: 'dave' },
    setlists: { recital: 'carol' },
    groups: { choir: 'carol' }
  };
  it('keeps picks for items still in the plan, to accounts that still exist', () => {
    expect(keepPicks(plan(), picks, ['admin', 'bob', 'carol'])).toEqual({
      arrangements: { anthem: 'carol' },
      setlists: { recital: 'carol' },
      groups: { choir: 'carol' }
    });
  });
  it('drops a pick whose owner was deleted', () => {
    expect(keepPicks(plan(), picks, ['admin', 'bob'])).toEqual({ arrangements: {}, setlists: {}, groups: {} });
  });
  it('drops a group pick who left the group', () => {
    const p = plan();
    p.groups[0].members = [bob];
    expect(keepPicks(p, picks, ['admin', 'bob', 'carol']).groups).toEqual({});
  });
});

describe('errors', () => {
  it('maps codes to messages and says which reload the plan', () => {
    const conflict = new ApiError(409, 'deletion_conflict');
    expect(deletionErrorMessage(conflict)).toMatch(/Nothing was deleted/);
    expect(reloadsPlan(conflict)).toBe(true);
    const glass = new ApiError(409, 'cannot_delete_break_glass');
    expect(deletionErrorMessage(glass)).toMatch(/built-in admin/);
    expect(reloadsPlan(glass)).toBe(false);
    expect(deletionErrorMessage(new ApiError(500, 'boom'))).toMatch(/boom/);
    expect(deletionErrorMessage(new Error('x'))).toBe("Couldn't delete the account.");
  });
});
