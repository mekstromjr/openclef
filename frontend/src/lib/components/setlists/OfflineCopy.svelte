<script lang="ts">
  /**
   * Save a setlist on this device so it plays without a network
   * (openclef#57): what is saved, whether it is up to date, and how much
   * space it takes. The rules are in $lib/offline/prepared.
   */
  import type { SetlistDetail } from '$lib/api';
  import { formatBytes, offlineStatus, totalBytes } from '$lib/offline/prepared';
  import { onMount } from 'svelte';
  import { checkDevice, offline, offlineSupported, prepareSetlist, removeSetlist } from '$lib/offline/store.svelte';
  import { authState } from '$lib/stores/auth.svelte';

  let { setlist, dirty }: { setlist: SetlistDetail; /** Unsaved order changes. */ dirty: boolean } = $props();

  let progress = $state<{ done: number; total: number } | null>(null);
  let failed = $state<string[]>([]);
  let error = $state<string | null>(null);

  const status = $derived(offlineStatus(offline.manifest, setlist, offline.shell));
  // Saved and up to date, but the app itself can't open offline here.
  const noShell = $derived(status.prepared && !status.changed && status.saved === status.needed && !status.shell);

  onMount(() => {
    void checkDevice();
    // On a first visit the service worker takes over a moment after load.
    const worker = navigator.serviceWorker;
    const recheck = () => void checkDevice();
    worker?.addEventListener('controllerchange', recheck);
    return () => worker?.removeEventListener('controllerchange', recheck);
  });
  const deviceBytes = $derived(totalBytes(offline.manifest));
  const deviceSetlists = $derived(Object.keys(offline.manifest.setlists).length);
  const pieces = (count: number) => `${count} ${count === 1 ? 'piece' : 'pieces'}`;

  async function prepare() {
    if (!authState.user) return;
    error = null;
    failed = [];
    progress = { done: 0, total: status.needed };
    try {
      const result = await prepareSetlist(setlist.id, authState.user, (done, total) => (progress = { done, total }));
      failed = result.failed;
      await checkDevice();
    } catch {
      error = "Couldn't save the setlist. Check the connection and try again.";
    } finally {
      progress = null;
    }
  }

  async function remove() {
    error = null;
    failed = [];
    await removeSetlist(setlist.id);
  }
</script>

{#if offlineSupported && status.needed > 0}
  <section
    class="rounded-lg border border-clef-graphite-500 px-4 py-3 text-sm space-y-2"
    data-testid="offline-copy"
    aria-label="Offline copy"
  >
    <div class="flex flex-wrap items-center gap-3">
      <p class="flex-1 min-w-48" role="status">
        {#if progress}
          Saving {progress.done} of {progress.total}…
        {:else if status.ready}
          <span class="text-clef-ivory">Ready offline</span>
          <span class="text-clef-stone-300/70">
            · {pieces(status.needed)} · {formatBytes(status.bytes)} on this device
          </span>
        {:else if noShell}
          <span class="text-clef-gold">
            The pieces are saved, but this browser can't open OpenClef without a network. Use a normal browser window
            rather than a private one, then reload this page.
          </span>
        {:else if status.changed}
          <span class="text-clef-gold">Changed since it was saved on this device.</span>
        {:else if status.prepared}
          <span class="text-clef-gold">{status.saved} of {pieces(status.needed)} saved on this device.</span>
        {:else}
          <span class="text-clef-stone-300">
            Save every piece on this device, so the setlist plays without a network.
          </span>
        {/if}
      </p>
      {#if !progress}
        {#if !status.ready && !noShell}
          <button
            type="button"
            onclick={prepare}
            disabled={dirty}
            title={dirty ? 'Save or discard the order first.' : undefined}
            class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret disabled:opacity-50"
          >
            {status.changed ? 'Update' : status.prepared ? 'Try again' : 'Prepare for performance'}
          </button>
        {/if}
        {#if status.prepared}
          <button type="button" onclick={remove} class="px-3 py-1.5 rounded text-clef-stone-300 hover:text-clef-ivory">
            Remove from this device
          </button>
        {/if}
      {/if}
    </div>
    {#if failed.length}
      <p class="text-clef-claret">Couldn't save {failed.join(', ')}. Try again before going offline.</p>
    {/if}
    {#if error}<p class="text-clef-claret">{error}</p>{/if}
    {#if deviceSetlists}
      <p class="text-xs text-clef-stone-300/70">
        This device holds {formatBytes(deviceBytes)} for {deviceSetlists}
        {deviceSetlists === 1 ? 'setlist' : 'setlists'}. Signing out removes it.
      </p>
    {/if}
  </section>
{/if}
