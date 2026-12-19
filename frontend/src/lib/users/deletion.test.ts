import { describe, expect, it } from 'vitest';
import { ApiError, type DeletionPlan } from '$lib/api';
import {
  deletionBody,
  deletionErrorMessage,
  groupOwner,
  keepPicks,
  noPicks,
  reloadsPlan,
  setlistOwner
} from './deletion';

const person = (id: string) => ({ id, username: id });

function plan(): DeletionPlan {
  return {
    user: person('leaver'),
    setlists: [{ id: 's1', name: 'Concert', suggested_owner: person('alex') }],
    groups: [{ id: 'g1', name: 'Choir', members: [person('alex'), person('sam')], suggested_owner: person('alex') }],
    deleted: { arrangements: 0, setlists: 1, groups: 0 },
    pieces_kept: 3
  };
}

describe('owners', () => {
  it('are the suggestions with no picks', () => {
    expect(setlistOwner(plan(), noPicks(), 's1')).toBe('alex');
    expect(groupOwner(plan(), noPicks(), 'g1')).toBe('alex');
  });

  it('follow a pick', () => {
    const picks = { setlists: { s1: 'sam' }, groups: { g1: 'sam' } };
    expect(setlistOwner(plan(), picks, 's1')).toBe('sam');
    expect(groupOwner(plan(), picks, 'g1')).toBe('sam');
  });

  it('are null for something not in the plan', () => {
    expect(setlistOwner(plan(), noPicks(), 'nope')).toBeNull();
    expect(groupOwner(plan(), noPicks(), 'nope')).toBeNull();
  });
});

describe('deletionBody', () => {
  it('is empty with no picks, or picks equal to the suggestions', () => {
    expect(deletionBody(plan(), noPicks())).toEqual({ setlists: {}, groups: {} });
    expect(deletionBody(plan(), { setlists: { s1: 'alex' }, groups: { g1: 'alex' } })).toEqual({
      setlists: {},
      groups: {}
    });
  });

  it('sends only picks that differ', () => {
    expect(deletionBody(plan(), { setlists: { s1: 'sam' }, groups: { g1: 'sam' } })).toEqual({
      setlists: { s1: 'sam' },
      groups: { g1: 'sam' }
    });
  });

  it('never sends pieces: they stay in the library', () => {
    expect(Object.keys(deletionBody(plan(), noPicks()))).toEqual(['setlists', 'groups']);
  });
});

describe('keepPicks', () => {
  const picks = { setlists: { s1: 'sam', gone: 'sam' }, groups: { g1: 'sam' } };

  it('keeps picks for items still in the plan, to accounts that still exist', () => {
    expect(keepPicks(plan(), picks, ['alex', 'sam'])).toEqual({ setlists: { s1: 'sam' }, groups: { g1: 'sam' } });
  });

  it('drops a pick whose owner was deleted', () => {
    expect(keepPicks(plan(), picks, ['alex'])).toEqual({ setlists: {}, groups: {} });
  });

  it('drops a group pick who left the group', () => {
    const left = plan();
    left.groups[0].members = [person('alex')];
    expect(keepPicks(left, picks, ['alex', 'sam']).groups).toEqual({});
  });
});

describe('errors', () => {
  it('explains them and says when to reload the plan', () => {
    const conflict = new ApiError(409, 'deletion_conflict');
    expect(deletionErrorMessage(conflict)).toMatch(/Nothing was deleted/);
    expect(reloadsPlan(conflict)).toBe(true);
    expect(reloadsPlan(new ApiError(409, 'cannot_delete_self'))).toBe(false);
    expect(deletionErrorMessage(new Error('x'))).toBe("Couldn't delete the account.");
  });
});
