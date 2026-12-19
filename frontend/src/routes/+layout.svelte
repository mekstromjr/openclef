<script lang="ts">
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import '../app.css';
  import AccountDropdown from '$lib/components/AccountDropdown.svelte';
  import NotificationBell from '$lib/components/NotificationBell.svelte';
  import OpenClefWordmark from '$lib/components/OpenClefWordmark.svelte';
  import UndoNotice from '$lib/components/UndoNotice.svelte';
  import MiniPlayer from '$lib/components/tracks/MiniPlayer.svelte';
  import { loginPath, safeNext } from '$lib/navigation/next';
  import { authState, bootstrap } from '$lib/stores/auth.svelte';
  import { reconnected, refreshWaiting, saveAllWaiting } from '$lib/annotations/waiting.svelte';
  import { loadTheme } from '$lib/viewer/score-theme.svelte';

  let { children } = $props();

  // Routes that don't require authentication. Anything else 401-redirects.
  // Docs are public so a user can read help and the brand guide without
  // signing in.
  const PUBLIC_PREFIXES = ['/login', '/setup', '/docs'];

  const section = $derived(
    page.url.pathname.startsWith('/setlists')
      ? 'setlists'
      : page.url.pathname === '/' || page.url.pathname.startsWith('/arrangements')
        ? 'library'
        : null
  );

  function isPublic(path: string): boolean {
    return PUBLIC_PREFIXES.some((p) => path === p || path.startsWith(p + '/'));
  }

  onMount(async () => {
    await bootstrap();
    enforceGuard();
    // Notes drawn offline (openclef#69): saved once the server answers.
    refreshWaiting();
    if (authState.user && !authState.offline) void saveAllWaiting();
  });

  // Re-evaluate the guard whenever the route changes (after navigation
  // from a public to a protected route, or vice versa).
  $effect(() => {
    void page.url;
    if (!authState.loading) enforceGuard();
  });

  function enforceGuard() {
    const path = page.url.pathname;
    if (authState.setupComplete === false) {
      if (path !== '/setup') goto('/setup');
      return;
    }
    if (!authState.user && !isPublic(path)) {
      // Back here after signing in, a bookmarked setlist say (openclef#101).
      goto(loginPath(page.url));
      return;
    }
    // Signed in on /login or /setup: on to where sign-in was for. (Signing
    // in triggers this too, so it must agree with the login page.)
    if (authState.user && (path === '/login' || path === '/setup')) {
      goto(safeNext(page.url.searchParams.get('next'), page.url.origin));
    }
  }
</script>

<svelte:window
  ononline={() => {
    reconnected();
    // A theme chosen offline reaches the account (openclef#41).
    if (authState.user) void loadTheme();
  }}
/>
<svelte:document onvisibilitychange={() => document.visibilityState === 'visible' && reconnected()} />

<div class="min-h-screen flex flex-col">
  <header class="h-14 flex items-center justify-between gap-2 px-3 sm:px-6 border-b border-clef-graphite-500">
    <div class="flex min-w-0 items-center gap-3 sm:gap-5">
      <a href="/" class="flex min-h-11 items-center text-lg" aria-label="OpenClef home">
        <OpenClefWordmark />
      </a>
      {#if authState.user}
        <!-- Links fill the bar's height, so they're easy to tap on a phone (openclef#44). -->
        <nav aria-label="Main" class="flex items-center gap-1 sm:gap-2 text-sm">
          <a
            href="/"
            class="flex min-h-11 items-center px-1.5 {section === 'library'
              ? 'text-clef-ivory'
              : 'text-clef-stone-300 hover:text-clef-ivory'}"
            aria-current={section === 'library' ? 'page' : undefined}
          >
            Library
          </a>
          <a
            href="/setlists"
            class="flex min-h-11 items-center px-1.5 {section === 'setlists'
              ? 'text-clef-ivory'
              : 'text-clef-stone-300 hover:text-clef-ivory'}"
            aria-current={section === 'setlists' ? 'page' : undefined}
          >
            Setlists
          </a>
        </nav>
        {#if authState.offline}
          <span
            class="rounded-full border border-clef-gold/50 px-2 py-0.5 text-xs text-clef-gold"
            title="The server can't be reached. Setlists saved on this device still play."
          >
            Offline
          </span>
        {/if}
      {/if}
    </div>
    <div class="flex shrink-0 items-center gap-1">
      <NotificationBell />
      <AccountDropdown />
    </div>
  </header>

  <main class="flex-1">
    {#if authState.loading}
      <div class="min-h-[60vh] flex items-center justify-center text-clef-stone-300/70 text-sm">Loading…</div>
    {:else}
      {@render children()}
    {/if}
  </main>
  <MiniPlayer />
  <UndoNotice />
</div>
