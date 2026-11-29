/**
 * The delete-account dialog's rules (openclef#65), kept out of the component
 * so they can be tested.
 *
 * `picks` holds only what the admin chose. The server works out every other
 * owner itself, under its locks, so the request carries only the picks that
 * change something: sending a suggestion would pin it, and a piece that
 * should follow its setlist's new owner would stop following.
 */
import { ApiError } from '$lib/api';
import type { DeletionPiece, DeletionPlan, DeletionSetlistRef, Person, UserDeletion } from '$lib/api';

export interface Picks {
  arrangements: Record<string, string>;
  setlists: Record<string, string>;
  groups: Record<string, string>;
}

export function noPicks(): Picks {
  return { arrangements: {}, setlists: {}, groups: {} };
}

/** The picks that still make sense after the plan is reloaded: the item is
 * still in the plan and its new owner can still have it (an account that
 * exists; for a group, one of its members). A failed delete must not quietly
 * fall back to the defaults. */
export function keepPicks(plan: DeletionPlan, picks: Picks, accountIds: Iterable<string>): Picks {
  const accounts = new Set(accountIds);
  const keep = (items: { id: string }[], chosen: Record<string, string>, allowed: (id: string, owner: string) => boolean) =>
    Object.fromEntries(
      Object.entries(chosen).filter(([id, owner]) => items.some((item) => item.id === id) && allowed(id, owner))
    );
  return {
    arrangements: keep(plan.arrangements, picks.arrangements, (_, owner) => accounts.has(owner)),
    setlists: keep(plan.setlists, picks.setlists, (_, owner) => accounts.has(owner)),
    groups: keep(plan.groups, picks.groups, (id, owner) =>
      accounts.has(owner) && !!plan.groups.find((g) => g.id === id)?.members.some((m) => m.id === owner)
    )
  };
}

/** Who gets one of the account's setlists. */
export function setlistOwner(plan: DeletionPlan, picks: Picks, setlistId: string): string | null {
  if (picks.setlists[setlistId]) return picks.setlists[setlistId];
  return plan.setlists.find((s) => s.id === setlistId)?.suggested_owner.id ?? null;
}

/** Who a piece goes to when the admin picks nobody for it. */
function pieceDefault(plan: DeletionPlan, picks: Picks, piece: DeletionPiece): string {
  if (piece.follows_setlist) {
    return setlistOwner(plan, picks, piece.follows_setlist) ?? piece.suggested_owner.id;
  }
  return piece.suggested_owner.id;
}

/** Who a piece goes to. */
export function pieceOwner(plan: DeletionPlan, picks: Picks, piece: DeletionPiece): string {
  return picks.arrangements[piece.id] ?? pieceDefault(plan, picks, piece);
}

export function groupOwner(plan: DeletionPlan, picks: Picks, groupId: string): string | null {
  if (picks.groups[groupId]) return picks.groups[groupId];
  return plan.groups.find((g) => g.id === groupId)?.suggested_owner.id ?? null;
}

/** The setlists a piece stops reaching under its new owner: a setlist
 * passes a piece on only when the piece's owner is the setlist's owner or
 * holds it through a share. */
export function lostSetlists(plan: DeletionPlan, picks: Picks, piece: DeletionPiece): DeletionSetlistRef[] {
  const owner = pieceOwner(plan, picks, piece);
  return piece.setlists.filter((setlist) => {
    const setlistOwnerId = setlist.owner ? setlist.owner.id : setlistOwner(plan, picks, setlist.id);
    return owner !== setlistOwnerId && !setlist.holders.includes(owner);
  });
}

/** The request body: only the picks the server wouldn't make by itself. */
export function deletionBody(plan: DeletionPlan, picks: Picks): UserDeletion {
  const body: UserDeletion = { arrangements: {}, setlists: {}, groups: {} };
  for (const setlist of plan.setlists) {
    const pick = picks.setlists[setlist.id];
    if (pick && pick !== setlist.suggested_owner.id) body.setlists[setlist.id] = pick;
  }
  for (const piece of plan.arrangements) {
    const pick = picks.arrangements[piece.id];
    if (pick && pick !== pieceDefault(plan, picks, piece)) body.arrangements[piece.id] = pick;
  }
  for (const group of plan.groups) {
    const pick = picks.groups[group.id];
    if (pick && pick !== group.suggested_owner.id) body.groups[group.id] = pick;
  }
  return body;
}

/** For each partner: how many of the account's pieces they're given, and
 * how many they saw as a partner that go to someone else. Those reach the
 * partner afterwards only through a group or a setlist. */
export function partnerOutcomes(
  plan: DeletionPlan,
  picks: Picks
): { partner: Person; given: number; elsewhere: number }[] {
  return plan.partners.map((partner) => {
    const owners = plan.arrangements.map((piece) => [piece, pieceOwner(plan, picks, piece)] as const);
    return {
      partner,
      given: owners.filter(([, owner]) => owner === partner.id).length,
      elsewhere: owners.filter(([piece, owner]) => owner !== partner.id && piece.seen_by.includes('partner')).length
    };
  });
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
