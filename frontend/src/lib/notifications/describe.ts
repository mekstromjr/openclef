/**
 * What each notification says and where it leads (openclef#83). Names are
 * the ones copied in when it was written; an item that's gone (unshared,
 * deleted) has no link.
 */

export interface NamedRef {
  id: string | null;
  name: string;
}

export interface Notification {
  id: string;
  kind: string;
  created_at: string;
  read: boolean;
  actor_id: string | null;
  actor_name: string | null;
  arrangement: NamedRef | null;
  setlist: NamedRef | null;
  group: NamedRef | null;
  data: Record<string, unknown> | null;
}

export interface Described {
  text: string;
  href: string | null;
}

const target = (n: Notification) => (typeof n.data?.target_name === 'string' ? n.data.target_name : 'someone');
const quoted = (ref: NamedRef | null) => `“${ref?.name ?? 'an item'}”`;
const linked = (path: string, ref: NamedRef | null) => (ref?.id ? `${path}${ref.id}` : null);

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** "3 pieces and 1 setlist" from transferred counts; zeros left out. */
export function itemsList(data: Record<string, unknown> | null): string {
  const n = (key: string) => (typeof data?.[key] === 'number' ? (data[key] as number) : 0);
  const parts = [
    n('pieces') ? plural(n('pieces'), 'piece', 'pieces') : '',
    n('setlists') ? plural(n('setlists'), 'setlist', 'setlists') : '',
    n('groups') ? plural(n('groups'), 'group', 'groups') : ''
  ].filter(Boolean);
  if (parts.length <= 1) return parts[0] ?? 'their music';
  return `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`;
}

/** Background MusicBrainz lookups after an upload ended (openclef#42). */
function lookupsFinished(n: Notification): Described {
  const count = (key: string) => (typeof n.data?.[key] === 'number' ? (n.data[key] as number) : 0);
  const total = count('total');
  const suggested = count('suggested');
  const failed = count('failed');
  if (n.arrangement) {
    const href = linked('/arrangements/', n.arrangement);
    if (suggested) return { text: `MusicBrainz found details for ${quoted(n.arrangement)}`, href };
    if (failed) return { text: `MusicBrainz couldn't be reached to look up ${quoted(n.arrangement)}`, href };
    return { text: `MusicBrainz found nothing for ${quoted(n.arrangement)}`, href };
  }
  const missed = failed ? ` (${failed} couldn't be looked up)` : '';
  if (!suggested)
    return { text: `MusicBrainz found nothing for your ${plural(total, 'piece', 'pieces')}${missed}`, href: null };
  return {
    text: `MusicBrainz suggested details for ${suggested} of ${plural(total, 'piece', 'pieces')}${missed}`,
    href: '/?suggested=true'
  };
}

export function describe(n: Notification): Described {
  const who = n.actor_name ?? 'Someone';
  const group = n.group?.name ?? 'a group';
  const canAdd = n.data?.permission === 'contribute';
  switch (n.kind) {
    case 'library_shared':
      // From before the shared library (openclef#85): read as history.
      return { text: `${who} shared their library with you`, href: null };
    case 'library_unshared':
      return { text: `${who} stopped sharing their library with you`, href: null };
    case 'piece_shared':
      return {
        text: `${who} shared ${quoted(n.arrangement)} with ${n.group ? group : 'you'}`,
        href: linked('/arrangements/', n.arrangement)
      };
    case 'piece_unshared':
      return { text: `${who} stopped sharing ${quoted(n.arrangement)} with ${n.group ? group : 'you'}`, href: null };
    case 'group_added':
      return { text: `${who} added you to ${group}`, href: linked('/?group=', n.group) };
    case 'group_removed':
      return { text: `${who} removed you from ${group}`, href: null };
    case 'group_deleted':
      return { text: `${who} deleted the group ${group}`, href: null };
    case 'group_left':
      return { text: `${who} left ${group}`, href: n.group?.id ? '/settings' : null };
    case 'setlist_shared':
      return {
        text: `${who} shared the setlist ${quoted(n.setlist)} with ${n.group ? group : 'you'}${canAdd ? ' (you can edit it)' : ''}`,
        href: linked('/setlists/', n.setlist)
      };
    case 'setlist_access_changed':
      return {
        text: `${who} changed ${quoted(n.setlist)}${n.group ? ` for ${group}` : ''}: ${canAdd ? 'you can now edit it' : 'view only now'}`,
        href: linked('/setlists/', n.setlist)
      };
    case 'setlist_unshared':
      return {
        text: `${who} stopped sharing the setlist ${quoted(n.setlist)}${n.group ? ` with ${group}` : ''}`,
        href: null
      };
    case 'setlist_piece_deleted':
      return {
        text: `${who} deleted ${quoted(n.arrangement)}, which was on your setlist ${quoted(n.setlist)}`,
        href: linked('/setlists/', n.setlist)
      };
    case 'setlist_piece_restored':
      return {
        text: `${who} restored ${quoted(n.arrangement)}, which is back on your setlist ${quoted(n.setlist)}`,
        href: linked('/setlists/', n.setlist)
      };
    case 'items_transferred':
      return { text: `${who}'s account was deleted: ${itemsList(n.data)} passed to you`, href: '/?scope=mine' };
    case 'share_requested':
      return {
        text: n.data?.for_self
          ? `${who} asked for access to ${quoted(n.arrangement ?? n.setlist)}`
          : `${who} asked you to share ${quoted(n.arrangement ?? n.setlist)} with ${target(n)}`,
        href: n.arrangement
          ? linked('/arrangements/', n.arrangement)
          : (linked('/setlists/', n.setlist)?.concat('?share=1') ?? null)
      };
    case 'share_request_approved':
      return {
        text: `${who} shared ${quoted(n.arrangement ?? n.setlist)} with ${target(n)}, as you asked`,
        href: n.arrangement ? linked('/arrangements/', n.arrangement) : linked('/setlists/', n.setlist)
      };
    case 'share_request_declined':
      return {
        text: `${who} decided not to share ${quoted(n.arrangement ?? n.setlist)} with ${target(n)}`,
        href: null
      };
    case 'lookups_finished':
      return lookupsFinished(n);
    default:
      return { text: 'Something changed in your library', href: null };
  }
}

/** "just now", "5 min ago", "3 h ago", "yesterday", then a date. */
export function ago(iso: string, now: number): string {
  const seconds = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)} h ago`;
  if (seconds < 2 * 86_400) return 'yesterday';
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}
