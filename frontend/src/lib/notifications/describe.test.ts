import { describe as group, expect, it } from 'vitest';
import { ago, describe, itemsList, type Notification } from './describe';

const base: Notification = {
  id: 'n1', kind: 'library_shared', created_at: '2026-12-05T12:00:00Z', read: false,
  actor_id: 'u1', actor_name: 'alex', arrangement: null, setlist: null, group: null, data: null
};
const n = (over: Partial<Notification>): Notification => ({ ...base, ...over });

group('describe', () => {
  it('names the sharer and links to what they share', () => {
    expect(describe(base)).toEqual({ text: 'alex shared their library with you', href: '/?shared_by=u1' });
    expect(describe(n({ kind: 'library_unshared' })).href).toBeNull();
  });

  it('links a shared piece but not an unshared one', () => {
    const piece = { arrangement: { id: 'a1', name: 'Ave Verum' }, group: { id: 'g1', name: 'Choir' } };
    expect(describe(n({ kind: 'piece_shared', ...piece }))).toEqual({
      text: 'alex shared “Ave Verum” with Choir',
      href: '/arrangements/a1'
    });
    expect(describe(n({ kind: 'piece_unshared', ...piece }))).toEqual({
      text: 'alex stopped sharing “Ave Verum” with Choir',
      href: null
    });
  });

  it('drops the link once the item is gone', () => {
    expect(describe(n({ kind: 'piece_shared', arrangement: { id: null, name: 'Gone' } })).href).toBeNull();
    expect(describe(n({ kind: 'group_added', group: { id: null, name: 'Trio' } })).href).toBeNull();
  });

  it('describes setlist access', () => {
    const setlist = { setlist: { id: 's1', name: 'Recital' } };
    expect(describe(n({ kind: 'setlist_shared', ...setlist, data: { permission: 'contribute' } })).text).toBe(
      'alex shared the setlist “Recital” with you (you can edit it)'
    );
    expect(describe(n({ kind: 'setlist_shared', ...setlist, group: { id: 'g', name: 'Band' }, data: { permission: 'view' } })).text).toBe(
      'alex shared the setlist “Recital” with Band'
    );
    expect(describe(n({ kind: 'setlist_access_changed', ...setlist, data: { permission: 'view' } })).text).toBe(
      'alex changed “Recital”: view only now'
    );
    expect(describe(n({ kind: 'setlist_unshared', ...setlist })).href).toBeNull();
  });

  it('says "with you" for a piece shared with one person', () => {
    expect(describe(n({ kind: 'piece_shared', arrangement: { id: 'a1', name: 'Ave' } })).text).toBe('alex shared “Ave” with you');
  });

  it('describes share requests and their answers', () => {
    const piece = { arrangement: { id: 'a1', name: 'Ave' }, data: { target_name: 'sam' } };
    expect(describe(n({ kind: 'share_requested', ...piece }))).toEqual({
      text: 'alex asked you to share “Ave” with sam',
      href: '/arrangements/a1?share=1'
    });
    expect(describe(n({ kind: 'share_requested', setlist: { id: 's1', name: 'Gig' }, data: { target_name: 'sam' } })).href).toBe(
      '/setlists/s1?share=1'
    );
    expect(describe(n({ kind: 'share_requested', arrangement: { id: 'a1', name: 'Ave' }, data: { target_name: 'alex', for_self: true } })).text).toBe(
      'alex asked for access to “Ave”'
    );
    expect(describe(n({ kind: 'share_request_approved', ...piece })).text).toBe('alex shared “Ave” with sam, as you asked');
    expect(describe(n({ kind: 'share_request_declined', ...piece })).href).toBeNull();
  });

  it('copes with a missing actor and an unknown kind', () => {
    expect(describe(n({ kind: 'group_deleted', actor_name: null, group: { id: null, name: 'Trio' } })).text).toBe(
      'Someone deleted the group Trio'
    );
    expect(describe(n({ kind: 'something_new' })).text).toBe('Something changed in your library');
  });

  it('lists what passed on from a deleted account', () => {
    expect(describe(n({ kind: 'items_transferred', actor_id: null, data: { pieces: 3, setlists: 1, groups: 0 } })).text).toBe(
      "alex's account was deleted: 3 pieces and 1 setlist passed to you"
    );
    expect(itemsList({ pieces: 1, setlists: 2, groups: 1 })).toBe('1 piece, 2 setlists and 1 group');
    expect(itemsList({ pieces: 0, setlists: 0, groups: 1 })).toBe('1 group');
    expect(itemsList(null)).toBe('their music');
  });
});

group('ago', () => {
  const now = Date.parse('2026-12-05T12:00:00Z');
  it('reads like a person would say it', () => {
    expect(ago('2026-12-05T11:59:30Z', now)).toBe('just now');
    expect(ago('2026-12-05T11:55:00Z', now)).toBe('5 min ago');
    expect(ago('2026-12-05T09:00:00Z', now)).toBe('3 h ago');
    expect(ago('2026-12-04T10:00:00Z', now)).toBe('yesterday');
    expect(ago('2026-12-01T10:00:00Z', now)).toMatch(/Dec|12/);
  });
});
