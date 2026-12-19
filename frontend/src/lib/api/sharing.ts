/** People and groups, for sharing setlists. */

// --- Sharing (openclef#62) ---

/** Another account: a name to share a setlist with or add to a group. */
export interface Person {
  id: string;
  username: string;
}

// --- Groups (openclef#63) ---

export interface GroupRef {
  id: string;
  name: string;
}

/** A group I'm in. Owning one makes me a member too. */
export interface Group extends GroupRef {
  owner: Person;
  members: Person[];
}
