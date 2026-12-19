<script lang="ts">
  import { goto } from '$app/navigation';
  import { authState, logout } from '$lib/stores/auth.svelte';
  import { refreshWaiting, waiting } from '$lib/annotations/waiting.svelte';
  import { scoreTheme, setTheme, type Theme } from '$lib/viewer/score-theme.svelte';

  // Dark scores (openclef#41), switched here as the room's light changes.
  const THEMES: { value: Theme; label: string }[] = [
    { value: 'light', label: 'Light' },
    { value: 'dark', label: 'Dark' },
    { value: 'system', label: 'System' }
  ];

  // A disclosure, not an ARIA menu: a button that shows and hides a
  // panel of ordinary links and buttons, which Tab moves through
  // (openclef#101).
  let open = $state(false);
  let root = $state<HTMLElement>();
  let trigger = $state<HTMLButtonElement>();

  async function doLogout() {
    open = false;
    // Notes not yet on the server are deleted with everything else saved
    // here (openclef#69): ask first.
    refreshWaiting();
    const count = Object.keys(waiting.parts).length;
    if (
      count &&
      !confirm(
        `Notes on ${count === 1 ? 'one piece' : `${count} pieces`} haven't been saved to the server yet. Logging out deletes them from this device. Log out anyway?`
      )
    )
      return;
    await logout();
    await goto('/login');
  }

  function close() {
    open = false;
  }

  function onWindowClick(event: MouseEvent) {
    if (open && !(event.target instanceof Node && root?.contains(event.target))) close();
  }

  function onWindowKeydown(event: KeyboardEvent) {
    if (!open || event.key !== 'Escape') return;
    const inside = root?.contains(document.activeElement) ?? false;
    close();
    if (inside) trigger?.focus();
  }
</script>

<svelte:window onclick={onWindowClick} onkeydown={onWindowKeydown} />

{#if authState.user}
  <div class="relative" bind:this={root}>
    <button
      type="button"
      bind:this={trigger}
      aria-expanded={open}
      aria-controls="account-menu"
      class="max-w-[9rem] sm:max-w-none truncate px-3 py-1.5 max-sm:min-h-11 rounded text-sm font-medium text-clef-ivory hover:bg-clef-graphite-700 transition"
      onclick={() => (open = !open)}
    >
      {authState.user.username}
      {#if authState.user.role === 'admin'}
        <!-- On a phone the role moves into the menu, so the name fits on one line (openclef#44). -->
        <span class="ml-1 text-xs text-clef-stone-300/70 max-sm:hidden">· admin</span>
      {/if}
    </button>

    {#if open}
      <div
        id="account-menu"
        class="absolute right-0 mt-1 w-52 rounded-md bg-clef-graphite-700 border border-clef-graphite-500 shadow-lg z-50"
      >
        {#if authState.user.role === 'admin'}
          <p class="sm:hidden px-3 pt-2 text-xs text-clef-stone-300/70">Signed in as an admin</p>
        {/if}
        <div class="px-3 pt-2 pb-2 border-b border-clef-graphite-500" role="group" aria-label="Scores">
          <p class="text-xs text-clef-stone-300/70">Scores</p>
          <div class="mt-1 flex rounded border border-clef-graphite-500 overflow-hidden">
            {#each THEMES as theme (theme.value)}
              <button
                type="button"
                aria-pressed={scoreTheme.choice === theme.value}
                onclick={() => void setTheme(theme.value).catch(() => {})}
                class="flex-1 px-1.5 py-1 max-sm:py-2.5 text-xs {scoreTheme.choice === theme.value
                  ? 'bg-clef-claret text-clef-ivory'
                  : 'text-clef-stone-300 hover:bg-clef-graphite-500'}"
                data-testid="theme-{theme.value}"
              >
                {theme.label}
              </button>
            {/each}
          </div>
        </div>
        <a
          href="/docs"
          onclick={close}
          class="block px-3 py-2 max-sm:py-3 text-sm text-clef-ivory hover:bg-clef-graphite-500"
        >
          Documentation
        </a>
        <a
          href="/recently-deleted"
          onclick={close}
          class="block px-3 py-2 max-sm:py-3 text-sm text-clef-ivory hover:bg-clef-graphite-500"
        >
          Recently deleted
        </a>
        <a
          href="/settings"
          onclick={close}
          class="block px-3 py-2 max-sm:py-3 text-sm text-clef-ivory hover:bg-clef-graphite-500"
        >
          Settings
        </a>
        <button
          type="button"
          onclick={doLogout}
          class="w-full text-left px-3 py-2 max-sm:py-3 text-sm text-clef-ivory hover:bg-clef-graphite-500"
        >
          Log out
        </button>
      </div>
    {/if}
  </div>
{/if}
