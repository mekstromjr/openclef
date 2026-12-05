import { describe, expect, it } from 'vitest';
import { candidates, heldBackText, reasonText } from './dialog';

const people = [
  { id: 'u1', username: 'alex' },
  { id: 'u2', username: 'sam' },
  { id: 'u3', username: 'owner' }
];
const groups = [{ id: 'g1', name: 'Choir' }, { id: 'g2', name: 'Sam’s trio' }];
const none = { users: new Set<string>(), groups: new Set<string>() };

describe('candidates', () => {
  it('offers groups first, then people', () => {
    expect(candidates(people, groups, none, new Set(['u3']), '').map((c) => c.name)).toEqual([
      'Choir', 'Sam’s trio', 'alex', 'sam'
    ]);
  });

  it('matches typed text without case and skips those already shared', () => {
    expect(candidates(people, groups, none, new Set(), 'SAM').map((c) => c.id)).toEqual(['g2', 'u2']);
    const shared = { users: new Set(['u2']), groups: new Set(['g2']) };
    expect(candidates(people, groups, shared, new Set(), 'sam')).toEqual([]);
  });

  it('keeps to the limit', () => {
    expect(candidates(people, groups, none, new Set(), '', 3)).toHaveLength(3);
  });
});

describe('reasonText', () => {
  const r = (kind: string, extra = {}) => ({ kind, id: null, name: null, permission: null, ...extra }) as never;
  it('names the owner and the route', () => {
    expect(reasonText(r('library'), 'alex', 'piece')).toBe('alex shares their whole library with you.');
    expect(reasonText(r('group', { name: 'Choir' }), 'alex', 'piece')).toBe('alex shared it with your group Choir.');
    expect(reasonText(r('direct', { permission: 'contribute' }), 'alex', 'setlist')).toBe(
      'alex shared it with you. You can edit it.'
    );
    expect(reasonText(r('setlist', { name: 'Gig' }), 'alex', 'piece')).toBe('It\'s on the setlist “Gig” you can open.');
    expect(reasonText(r('owner'), 'me', 'setlist')).toBe('You own this setlist.');
  });
});

describe('heldBackText', () => {
  it('lists what won\'t be shared, or nothing', () => {
    expect(heldBackText({ held_back: [], hidden_count: 0 })).toBeNull();
    expect(heldBackText({ held_back: [{ arrangement_id: 'a', title: 'Ave' }], hidden_count: 2 })).toBe(
      "These aren't yours: Ave, 2 pieces that aren't shared with you. Whoever you share with won't have access " +
        'to them until their owner shares them with them. They can ask for access from the setlist.'
    );
  });
});
