<script lang="ts">
  /**
   * Delete an account (openclef#65, #85). Its pieces stay in the shared
   * library. Setlists and groups someone else holds get a new-owner picker;
   * the rest go with the account. The rules live in $lib/users/deletion.
   */
  import { ApiError, api, type DeletionPlan, type Person, type User } from '$lib/api';
  import {
    deletionBody,
    deletionErrorMessage,
    groupOwner,
    keepPicks,
    noPicks,
    reloadsPlan,
    setlistOwner,
    type Picks
  } from '$lib/users/deletion';

  let {
    user = $bindable(null),
    accounts,
    onDeleted,
    onAccountsChanged
  }: {
    /** The account to delete; null keeps the dialog closed. */
    user?: User | null;
    /** Every account, to pick new owners from. */
    accounts: User[];
    onDeleted: () => void;
    /** Reload `accounts`, after a picked owner turned out to be gone. */
    onAccountsChanged: () => Promise<void>;
  } = $props();

  let dialog: HTMLDialogElement;
  let plan = $state<DeletionPlan | null>(null);
  let picks = $state<Picks>(noPicks());
  let busy = $state(false);
  let error = $state<string | null>(null);
  // A refusal (self, built-in admin) leaves nothing to confirm.
  let refused = $state(false);

  const candidates = $derived<Person[]>(
    accounts.filter((a) => a.id !== user?.id).map((a) => ({ id: a.id, username: a.username }))
  );
  const keepsNothing = $derived(plan !== null && !plan.setlists.length && !plan.groups.length);

  $effect(() => {
    if (user && !dialog.open) {
      dialog.showModal();
      void load();
    }
    if (!user && dialog.open) dialog.close();
  });

  /** Fetch the plan. On a reload after a failed delete, keep the admin's
   * picks that still apply rather than falling back to the defaults. */
  async function load(reload = false) {
    if (!user) return;
    if (!reload) {
      plan = null;
      picks = noPicks();
    }
    try {
      const fresh = await api.get<DeletionPlan>(`/api/v1/users/${user.id}/deletion-plan`);
      if (reload) picks = keepPicks(fresh, picks, candidates.map((p) => p.id));
      plan = fresh;
    } catch (e) {
      error = deletionErrorMessage(e);
      refused = true;
    }
  }

  async function confirmDelete(event: SubmitEvent) {
    event.preventDefault();
    if (!user || !plan) return;
    busy = true;
    error = null;
    try {
      await api.delete(`/api/v1/users/${user.id}`, deletionBody(plan, picks));
      onDeleted();
      user = null;
    } catch (e) {
      const message = deletionErrorMessage(e);
      if (reloadsPlan(e)) {
        if (e instanceof ApiError && e.detail === 'user_not_found') await onAccountsChanged();
        await load(true);
      }
      error = message;
    } finally {
      busy = false;
    }
  }

  function pick(kind: keyof Picks, id: string, owner: string) {
    picks[kind] = { ...picks[kind], [id]: owner };
  }

  function plural(count: number, one: string, many: string) {
    return `${count} ${count === 1 ? one : many}`;
  }

</script>

<dialog
  bind:this={dialog}
  onclose={() => {
    user = null;
    plan = null;
    error = null;
    refused = false;
  }}
  oncancel={(e) => busy && e.preventDefault()}
  aria-labelledby="delete-user-heading"
  class="m-auto w-[min(40rem,calc(100vw-2rem))] max-h-[calc(100vh-2rem)] rounded-lg border border-clef-graphite-500 bg-clef-charcoal text-clef-stone-100 p-0 backdrop:bg-black/70"
>
  <form onsubmit={confirmDelete} class="p-6 space-y-5 text-sm">
    <h2 id="delete-user-heading" class="text-xl font-serif font-semibold">
      Delete {user?.username ?? 'account'}
    </h2>

    {#if plan}
      <p class="text-clef-stone-300" data-testid="pieces-kept">
        {#if plan.pieces_kept}
          The {plural(plan.pieces_kept, 'piece', 'pieces')} they added stay in the library for everyone.
        {:else}
          They didn't add any pieces.
        {/if}
      </p>
      {#if !keepsNothing}
        <p class="text-clef-stone-300">These are shared with others, so they're kept and handed on. Pick who gets each one.</p>
      {/if}

      {#if plan.setlists.length}
        <fieldset class="space-y-2">
          <legend class="font-medium text-clef-ivory">Setlists</legend>
          {#each plan.setlists as setlist (setlist.id)}
            <label class="flex flex-wrap items-center gap-2" data-testid="kept-setlist">
              <span class="flex-1 min-w-40 truncate">
                {setlist.name}
              </span>
              <select
                value={setlistOwner(plan, picks, setlist.id)}
                onchange={(e) => pick('setlists', setlist.id, e.currentTarget.value)}
                aria-label={`New owner of ${setlist.name}`}
                class="oc-field w-40"
              >
                {#each candidates as person (person.id)}
                  <option value={person.id}>{person.username}</option>
                {/each}
              </select>
            </label>
          {/each}
        </fieldset>
      {/if}

      {#if plan.groups.length}
        <fieldset class="space-y-2">
          <legend class="font-medium text-clef-ivory">Groups</legend>
          {#each plan.groups as group (group.id)}
            <label class="flex flex-wrap items-center gap-2" data-testid="kept-group">
              <span class="flex-1 min-w-40 truncate">
                {group.name}
                <span class="text-xs text-clef-stone-300/70">{plural(group.members.length, 'other member', 'other members')}, shares kept</span>
              </span>
              <select
                value={groupOwner(plan, picks, group.id)}
                onchange={(e) => pick('groups', group.id, e.currentTarget.value)}
                aria-label={`New owner of ${group.name}`}
                class="oc-field w-40"
              >
                {#each group.members as person (person.id)}
                  <option value={person.id}>{person.username}</option>
                {/each}
              </select>
            </label>
          {/each}
        </fieldset>
      {/if}

      <p class="rounded border border-clef-claret/60 p-3 text-clef-stone-300" data-testid="deleted-counts">
        Deleted for good: {plural(plan.deleted.setlists, 'setlist', 'setlists')} and
        {plural(plan.deleted.groups, 'group', 'groups')} nobody else has.
      </p>
    {:else if !refused}
      <p class="text-clef-stone-300/70">Loading…</p>
    {/if}

    {#if error}<p class="text-clef-claret" role="alert">{error}</p>{/if}

    <div class="flex justify-end gap-2">
      <button type="button" onclick={() => (user = null)} disabled={busy} class="px-4 py-2 rounded text-clef-stone-300 hover:text-clef-ivory">
        {refused ? 'Close' : 'Cancel'}
      </button>
      {#if !refused}
        <button type="submit" disabled={busy || plan === null} class="px-4 py-2 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50">
          {busy ? 'Deleting…' : `Delete ${user?.username ?? ''}`}
        </button>
      {/if}
    </div>
  </form>
</dialog>
