/**
 * Rules for the Share dialog (openclef#84): who can be added, how a
 * viewer's access reads, and the warning before sharing a setlist.
 */
import type { AccessReason, GroupRef, Person, SetlistShareCheck } from '$lib/api';

export interface Candidate {
  kind: 'user' | 'group';
  id: string;
  name: string;
}

/**
 * People and groups that could be added, matching `query` (case
 * ignored), groups first, skipping those already shared with and anyone
 * in `exclude` (the owner, the viewer).
 */
export function candidates(
  people: readonly Person[],
  groups: readonly GroupRef[],
  shared: { users: ReadonlySet<string>; groups: ReadonlySet<string> },
  exclude: ReadonlySet<string>,
  query: string,
  limit = 8
): Candidate[] {
  const q = query.trim().toLocaleLowerCase();
  const matches = (name: string) => !q || name.toLocaleLowerCase().includes(q);
  return [
    ...groups
      .filter((g) => !shared.groups.has(g.id) && matches(g.name))
      .map((g) => ({ kind: 'group' as const, id: g.id, name: g.name })),
    ...people
      .filter((p) => !shared.users.has(p.id) && !exclude.has(p.id) && matches(p.username))
      .map((p) => ({ kind: 'user' as const, id: p.id, name: p.username }))
  ].slice(0, limit);
}

/** One sentence per way the viewer has access, naming the owner. */
export function reasonText(reason: AccessReason, owner: string, what: 'piece' | 'setlist'): string {
  const canAdd = reason.permission === 'contribute' ? ' You can edit it.' : '';
  switch (reason.kind) {
    case 'owner':
      return `You own this ${what}.`;
    case 'library':
      return `${owner} shares their whole library with you.`;
    case 'group':
      return `${owner} shared it with your group ${reason.name ?? ''}.${canAdd}`;
    case 'direct':
      return `${owner} shared it with you.${canAdd}`;
    case 'setlist':
      return `It's on the setlist ${reason.name ? `“${reason.name}”` : ''} you can open.`;
  }
}

/** The warning before sharing a setlist whose pieces won't all reach the
 * new audience, or null when nothing is held back. */
export function heldBackText(check: SetlistShareCheck): string | null {
  const named = check.held_back.map((piece) => piece.title);
  if (!named.length && !check.hidden_count) return null;
  const hidden = check.hidden_count
    ? [`${check.hidden_count} ${check.hidden_count === 1 ? "piece that isn't" : "pieces that aren't"} shared with you`]
    : [];
  return (
    `These aren't yours: ${[...named, ...hidden].join(', ')}. Whoever you share with won't have access to them ` +
    `until their owner shares them with them. They can ask for access from the setlist.`
  );
}
