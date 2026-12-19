/**
 * The delete-account dialog's rules (openclef#65, #85), kept out of the
 * component so they can be tested. Pieces belong to the shared library and
 * always stay; only setlists and groups someone else holds need new owners.
 *
 * `picks` holds only what the admin chose. The server works out every other
 * owner itself, under its locks, so the request carries only the picks that
 * change something.
 */
import { ApiError } from '$lib/api';
import type { DeletionPlan, UserDeletion } from '$lib/api';

export interface Picks {
  setlists: Record<string, string>;
  groups: Record<string, string>;
}

export function noPicks(): Picks {
  return { setlists: {}, groups: {} };
}

/** The picks that still make sense after the plan is reloaded: the item is
 * still in the plan and its new owner can still have it (an account that
 * exists; for a group, one of its members). A failed delete must not quietly
 * fall back to the defaults. */
export function keepPicks(plan: DeletionPlan, picks: Picks, accountIds: Iterable<string>): Picks {
  const accounts = new Set(accountIds);
  const keep = (
    items: { id: string }[],
    chosen: Record<string, string>,
    allowed: (id: string, owner: string) => boolean
  ) =>
    Object.fromEntries(
      Object.entries(chosen).filter(([id, owner]) => items.some((item) => item.id === id) && allowed(id, owner))
    );
  return {
    setlists: keep(plan.setlists, picks.setlists, (_, owner) => accounts.has(owner)),
    groups: keep(
      plan.groups,
      picks.groups,
      (id, owner) => accounts.has(owner) && !!plan.groups.find((g) => g.id === id)?.members.some((m) => m.id === owner)
    )
  };
}

/** Who gets one of the account's setlists. */
export function setlistOwner(plan: DeletionPlan, picks: Picks, setlistId: string): string | null {
  if (picks.setlists[setlistId]) return picks.setlists[setlistId];
  return plan.setlists.find((s) => s.id === setlistId)?.suggested_owner.id ?? null;
}

export function groupOwner(plan: DeletionPlan, picks: Picks, groupId: string): string | null {
  if (picks.groups[groupId]) return picks.groups[groupId];
  return plan.groups.find((g) => g.id === groupId)?.suggested_owner.id ?? null;
}

/** The request body: only the picks the server wouldn't make by itself. */
export function deletionBody(plan: DeletionPlan, picks: Picks): UserDeletion {
  const body: UserDeletion = { setlists: {}, groups: {} };
  for (const setlist of plan.setlists) {
    const pick = picks.setlists[setlist.id];
    if (pick && pick !== setlist.suggested_owner.id) body.setlists[setlist.id] = pick;
  }
  for (const group of plan.groups) {
    const pick = picks.groups[group.id];
    if (pick && pick !== group.suggested_owner.id) body.groups[group.id] = pick;
  }
  return body;
}

const MESSAGES: Record<string, string> = {
  cannot_delete_self: "You can't delete your own account.",
  cannot_delete_break_glass:
    "This is the built-in admin account, used to get back in if sign-in breaks. It can't be deleted.",
  user_not_found: 'That account no longer exists, or a new owner you picked was deleted.',
  item_not_found: 'Something in the list was deleted or moved. The plan has been reloaded; check the picks.',
  group_not_found: 'A group in the list was deleted. The plan has been reloaded; check the picks.',
  not_a_member: 'A group can only go to one of its members. The plan has been reloaded; check the picks.',
  deletion_conflict: 'Something of theirs changed while deleting. Nothing was deleted; try again.'
};

export function deletionErrorMessage(error: unknown): string {
  if (error instanceof ApiError && typeof error.detail === 'string') {
    return MESSAGES[error.detail] ?? `Couldn't delete the account (${error.detail}).`;
  }
  return "Couldn't delete the account.";
}

/** Errors after which the plan on screen is stale. */
export function reloadsPlan(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    ['item_not_found', 'group_not_found', 'not_a_member', 'deletion_conflict', 'user_not_found'].includes(
      String(error.detail)
    )
  );
}
