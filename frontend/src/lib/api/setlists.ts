/** Setlists, their entries, shares and access. */
import { ApiError } from './client';
import type { GroupRef, Person } from './sharing';

// --- Setlists ---

export interface SetlistRef {
  id: string;
  name: string;
}

export interface SetlistEntry {
  /** Stable per entry: saving sends existing entries back by id. */
  id: string;
  position: number;
  /** Added by this viewer: a contributor may remove only these. */
  yours: boolean;
  /**
   * False when this viewer can't open the piece. `removed` then says why,
   * if the viewer saw the piece before: "deleted" (by `removed_by`) or
   * "unshared" (its owner `removed_by` no longer shares it with them), with
   * `title` as it was. Otherwise everything but the position is withheld.
   * The player skips these with `playable`.
   */
  available: boolean;
  removed: 'deleted' | 'unshared' | null;
  removed_by: string | null;
  arrangement_id: string | null;
  title: string | null;
  subtitle: string | null;
  composer: string[];
  /** The part chosen for this entry; null opens the piece's cover part. */
  part_id: string | null;
  /** The part that will actually open (null only if the piece has no parts). */
  effective_part_id: string | null;
  part_label: string | null;
  page_count: number | null;
  /** Size of the file the viewer gets (openclef#87); null with no part. */
  view_bytes?: number | null;
  /** False while the server is still making the viewing copy (openclef#90). */
  view_ready?: boolean;
  thumbnail_ready: boolean;
}

export interface SetlistSummary {
  id: string;
  name: string;
  owner_id: string;
  owner_username: string;
  item_count: number;
  created_at: string;
  updated_at: string;
  /** Add pieces and reorder: the owner, an admin, or a contribute share. */
  can_edit: boolean;
  /** Rename and delete: the owner or an admin. Sharing is the owner's alone. */
  can_manage: boolean;
  /** Shared with anyone: then everyone adds only pieces they own. */
  shared: boolean;
}

export interface SetlistDetail extends SetlistSummary {
  items: SetlistEntry[];
}

/** A piece to add to a setlist. */
export interface SetlistItemWrite {
  arrangement_id: string;
  part_id: string | null;
}

/** An entry already on the setlist; leave `part_id` out to keep its part. */
export interface SetlistItemKeep {
  id: string;
  part_id?: string | null;
}

export type SharePermission = 'view' | 'contribute';

/** How the viewer reaches an item (openclef#84): their own routes only. */
export interface AccessReason {
  kind: 'owner' | 'group' | 'direct';
  id: string | null;
  name: string | null;
  permission: SharePermission | null;
}

export interface AccessInfo {
  owner: Person;
  reasons: AccessReason[];
}

/** Someone asked the owner to share an item with another person. */
export interface ShareRequest {
  id: string;
  requester: Person;
  target: Person;
  created_at: string;
}

export interface SetlistShare {
  id: string;
  user: Person | null;
  group: GroupRef | null;
  permission: SharePermission;
}

/** The dry run before sharing: pieces this audience won't get. */
export interface SetlistShareCheck {
  held_back: { arrangement_id: string; title: string }[];
  /** Held-back pieces the owner can't see themselves (counted, not named). */
  hidden_count: number;
}

export const SETLIST_MAX_ITEMS = 200;

/** The setlist with only the entries this viewer can open, for the player. */
export function playable(setlist: SetlistDetail): SetlistDetail {
  return { ...setlist, items: setlist.items.filter((item) => item.available) };
}

export function setlistErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (['item_not_found', 'duplicate_item', 'item_hidden'].includes(error.detail as string))
      return 'This setlist changed somewhere else. Reload to see the latest version.';
    if (error.status === 409) return 'This setlist changed somewhere else. Reload to see the latest version.';
    if (error.detail === 'not_your_entry') return 'You can remove only the pieces you added.';
    if (error.detail === 'cannot_contribute') return 'This setlist is shared with you to view, not to change.';
    if (error.status === 403) return 'Only the owner of this setlist (or an admin) can change it.';
    if (error.detail === 'setlist_full') return `A setlist holds at most ${SETLIST_MAX_ITEMS} pieces.`;
    if (error.detail === 'arrangement_not_found')
      return "One of these pieces no longer exists or isn't shared with you. Reload and try again.";
    if (error.status === 404) return "This setlist doesn't exist or isn't shared with you.";
  }
  return 'Saving failed. Try again.';
}
