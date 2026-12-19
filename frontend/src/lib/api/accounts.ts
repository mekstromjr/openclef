/** Deleting an account: the plan and the choices. */
import type { Person } from './sharing';

// --- Deleting an account (openclef#65) ---

/** A setlist shared with someone: it moves to a new owner. */
export interface DeletionSetlist {
  id: string;
  name: string;
  suggested_owner: Person;
}

export interface DeletionGroup {
  id: string;
  name: string;
  members: Person[];
  suggested_owner: Person;
}

export interface DeletionPlan {
  user: Person;
  setlists: DeletionSetlist[];
  groups: DeletionGroup[];
  /** What nobody else holds, so goes with the account. */
  deleted: { arrangements: number; setlists: number; groups: number };
  /** Pieces the account added: they stay in the shared library. */
  pieces_kept: number;
}

/** New owners by item id; anything left out goes to its default. */
export interface UserDeletion {
  setlists: Record<string, string>;
  groups: Record<string, string>;
}
