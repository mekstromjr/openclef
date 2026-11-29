<script lang="ts">
  // Accounts, for admins (openclef#65). Deleting one hands what others can
  // see to a new owner; see DeleteUserDialog.
  import { onMount } from 'svelte';
  import { api, type User } from '$lib/api';
  import { authState } from '$lib/stores/auth.svelte';
  import DeleteUserDialog from './DeleteUserDialog.svelte';

  let accounts = $state<User[] | null>(null);
  let deleting = $state<User | null>(null);
  let error = $state<string | null>(null);
  let notice = $state<string | null>(null);

  const me = $derived(authState.user?.id ?? null);

  onMount(load);

  async function load() {
    try {
      accounts = await api.get<User[]>('/api/v1/users');
    } catch {
      error = "Couldn't load accounts.";
    }
  }

  function deleted() {
    notice = `Deleted ${deleting?.username ?? 'the account'}.`;
    void load();
  }
</script>

<section class="space-y-4 border-t border-clef-graphite-500 pt-6" aria-labelledby="users-heading">
  <div>
    <h2 id="users-heading" class="text-sm font-medium text-clef-ivory">Users</h2>
    <p class="text-xs text-clef-stone-300/70 mt-1">
      Deleting an account hands what others can see to a new owner and deletes the rest.
    </p>
  </div>

  {#if accounts}
    <ul class="divide-y divide-clef-graphite-500 rounded border border-clef-graphite-500">
      {#each accounts as account (account.id)}
        <li class="flex items-center justify-between gap-3 px-3 py-2 text-sm" data-testid="account">
          <span class="truncate">
            {account.username}
            {#if account.role === 'admin'}<span class="text-xs text-clef-gold">admin</span>{/if}
            {#if account.id === me}<span class="text-xs text-clef-stone-300/70">(you)</span>{/if}
          </span>
          {#if account.id !== me}
            <button
              type="button"
              onclick={() => {
                notice = null;
                deleting = account;
              }}
              class="px-2 py-1 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret"
            >
              Delete
            </button>
          {/if}
        </li>
      {/each}
    </ul>
    <DeleteUserDialog bind:user={deleting} accounts={accounts} onDeleted={deleted} onAccountsChanged={load} />
  {:else if !error}
    <p class="text-sm text-clef-stone-300/70">Loading…</p>
  {/if}
  {#if notice}<p class="text-sm text-clef-gold" role="status">{notice}</p>{/if}
  {#if error}<p class="text-sm text-clef-claret">{error}</p>{/if}
</section>
