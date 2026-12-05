/**
 * Rules for a setlist's Share dialog (openclef#84, #85): who can be added,
 * and how a viewer's access reads.
 */
import type { AccessReason, GroupRef, Person } from '$lib/api';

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

/** One sentence per way the viewer has a setlist, naming its owner. */
export function reasonText(reason: AccessReason, owner: string): string {
  const canEdit = reason.permission === 'contribute' ? ' You can edit it.' : '';
  switch (reason.kind) {
    case 'owner':
      return 'You own this setlist.';
    case 'group':
      return `${owner} shared it with your group ${reason.name ?? ''}.${canEdit}`;
    case 'direct':
      return `${owner} shared it with you.${canEdit}`;
  }
}
