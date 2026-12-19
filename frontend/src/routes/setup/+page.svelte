<script lang="ts">
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { ApiError, api, type SetupStatus } from '$lib/api';
  import RestoreBackup from '$lib/components/settings/RestoreBackup.svelte';
  import { setup } from '$lib/stores/auth.svelte';
  import OpenClefWordmark from '$lib/components/OpenClefWordmark.svelte';

  let username = $state('');
  let password = $state('');
  let confirm = $state('');
  let email = $state('');
  let error = $state<string | null>(null);
  let submitting = $state(false);
  // A brand-new install may be filled from a backup instead (openclef#45).
  let canRestore = $state(false);
  let restoring = $state(false);

  onMount(async () => {
    try {
      canRestore = Boolean((await api.get<SetupStatus>('/api/v1/setup/status')).can_restore);
    } catch {
      canRestore = false;
    }
  });

  function validate(): string | null {
    if (username.length < 1) return 'Username is required.';
    if (password.length < 8) return 'Password must be at least 8 characters.';
    if (password !== confirm) return "Passwords don't match.";
    return null;
  }

  async function handleSubmit(e: SubmitEvent) {
    e.preventDefault();
    error = validate();
    if (error) return;

    submitting = true;
    try {
      await setup(username, password, email || undefined);
      await goto('/');
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.status === 409) {
          error = 'Setup is already complete. Reload to sign in.';
        } else {
          error = `Setup failed (${e.status}).`;
        }
      } else {
        error = 'Network error. Try again.';
      }
    } finally {
      submitting = false;
    }
  }
</script>

<div class="min-h-[80vh] flex items-center justify-center px-6">
  <form
    onsubmit={handleSubmit}
    class="w-full max-w-md space-y-6 bg-clef-graphite-700/60 border border-clef-graphite-500 rounded-lg p-8"
  >
    <div class="text-center space-y-2">
      <p class="text-sm text-clef-stone-300/70">Welcome to</p>
      <OpenClefWordmark class="text-3xl" />
      <p class="text-sm text-clef-stone-300 pt-2">
        Create the administrator account to get started. You can add other users
        later from the Settings page.
      </p>
    </div>

    <div class="space-y-3">
      <label class="block text-sm">
        <span class="text-clef-stone-300">Username</span>
        <!-- svelte-ignore a11y_autofocus -->
        <input
          type="text"
          bind:value={username}
          required
          autocomplete="username"
          autofocus
          class="mt-1 w-full px-3 py-2 rounded bg-clef-charcoal border border-clef-graphite-500 focus:border-clef-claret focus:outline-none"
        />
      </label>

      <label class="block text-sm">
        <span class="text-clef-stone-300">Email (optional)</span>
        <input
          type="email"
          bind:value={email}
          autocomplete="email"
          class="mt-1 w-full px-3 py-2 rounded bg-clef-charcoal border border-clef-graphite-500 focus:border-clef-claret focus:outline-none"
        />
      </label>

      <label class="block text-sm">
        <span class="text-clef-stone-300">Password (≥ 8 characters)</span>
        <input
          type="password"
          bind:value={password}
          required
          autocomplete="new-password"
          minlength="8"
          class="mt-1 w-full px-3 py-2 rounded bg-clef-charcoal border border-clef-graphite-500 focus:border-clef-claret focus:outline-none"
        />
      </label>

      <label class="block text-sm">
        <span class="text-clef-stone-300">Confirm password</span>
        <input
          type="password"
          bind:value={confirm}
          required
          autocomplete="new-password"
          minlength="8"
          class="mt-1 w-full px-3 py-2 rounded bg-clef-charcoal border border-clef-graphite-500 focus:border-clef-claret focus:outline-none"
        />
      </label>
    </div>

    {#if error}
      <div class="text-sm text-clef-claret">{error}</div>
    {/if}

    <button
      type="submit"
      disabled={submitting}
      class="w-full py-2 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
    >
      {submitting ? 'Creating…' : 'Create administrator'}
    </button>

    {#if canRestore}
      <div class="border-t border-clef-graphite-500 pt-4 space-y-3">
        {#if restoring}
          <p class="text-sm text-clef-stone-300">
            Moving OpenClef? Fill this install from a backup instead of creating an account. Its accounts sign in as
            before.
          </p>
          <RestoreBackup endpoint="/api/v1/setup/restore" onRestored={() => (canRestore = true)} />
        {:else}
          <button
            type="button"
            onclick={() => (restoring = true)}
            class="text-sm underline text-clef-stone-300 hover:text-clef-ivory"
            data-testid="setup-restore"
          >
            Restore from a backup instead
          </button>
        {/if}
      </div>
    {/if}
  </form>
</div>
