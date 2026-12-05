<script lang="ts">
  /**
   * Play a setlist: one viewer that flows from piece to piece. Turning past
   * the last page opens the next piece; turning back from page 1 opens the
   * previous piece at its last page. The next piece's PDF is fetched while
   * the current one is being read, so the change is immediate.
   *
   * The viewer stays mounted for the whole setlist (fullscreen survives);
   * only its `url` changes. `?at=N` (1-based) records the position, so a
   * reload or a shared link resumes at the same piece.
   *
   * Performance mode (openclef#57): a setlist saved on this device opens
   * from the saved copy when the server can't be reached, and its PDFs
   * always come from the device. Perform goes fullscreen with no chrome,
   * and the screen stays on; the menu (tap the top strip) has the rest.
   */
  import { replaceState } from '$app/navigation';
  import { page } from '$app/state';
  import { ApiError, api, playable, type SetlistDetail, type SetlistEntry } from '$lib/api';
  import PdfViewer from '$lib/components/viewer/PdfViewer.svelte';
  import Icon from '$lib/components/Icon.svelte';
  import { authState } from '$lib/stores/auth.svelte';
  import { OFFLINE_TIMEOUT_MS, isUnreachable } from '$lib/offline/prepared';
  import { hasSavedPdf, offline, savedPdf, savedSetlist } from '$lib/offline/store.svelte';
  import { startIndex } from '$lib/setlists/order';

  let setlist = $state<SetlistDetail | null>(null);
  let error = $state<string | null>(null);
  let index = $state(0);
  let startAt = $state<'first' | 'last'>('first');
  let preloaded = $state<Promise<ArrayBuffer> | null>(null);
  // Opened from the copy saved on this device: the server can't be reached.
  let fromDevice = $state(false);
  let viewer = $state<ReturnType<typeof PdfViewer> | null>(null);

  // Prefetched PDFs by part id. Only the upcoming piece is kept.
  const prefetched = new Map<string, Promise<ArrayBuffer>>();

  const entry = $derived<SetlistEntry | null>(setlist?.items[index] ?? null);
  const upcoming = $derived<SetlistEntry | null>(setlist?.items[index + 1] ?? null);
  const fileUrl = (partId: string) => `/api/v1/parts/${partId}/file`;

  /** A saved PDF, or null to fetch it. */
  function savedBytes(partId: string | null | undefined): Promise<ArrayBuffer> | null {
    return partId && hasSavedPdf(partId) ? savedPdf(partId) : null;
  }

  async function fetchSetlist(setlistId: string): Promise<SetlistDetail> {
    // Start-up already found the server unreachable: don't wait for it again.
    if (authState.offline) {
      const saved = await savedSetlist(setlistId);
      if (saved) {
        fromDevice = true;
        return saved;
      }
    }
    try {
      const saved = setlistId in offline.manifest.setlists;
      return await api.get<SetlistDetail>(`/api/v1/setlists/${setlistId}`, saved ? { timeoutMs: OFFLINE_TIMEOUT_MS } : {});
    } catch (e) {
      const saved = isUnreachable(e) ? await savedSetlist(setlistId) : null;
      if (!saved) throw e;
      fromDevice = true;
      return saved;
    }
  }

  async function load(setlistId: string) {
    try {
      // Entries this viewer can't open (deleted, not shared) are skipped.
      const loaded = playable(await fetchSetlist(setlistId));
      index = startIndex(page.url.searchParams.get('at'), loaded.items.length);
      // Set before the viewer mounts: it reads the bytes when it opens.
      preloaded = savedBytes(loaded.items[index]?.effective_part_id);
      setlist = loaded;
      prefetchUpcoming();
    } catch (e) {
      error =
        e instanceof ApiError && e.status === 404
          ? "This setlist doesn't exist or isn't shared with you."
          : isUnreachable(e)
            ? "The server can't be reached, and this setlist isn't saved on this device."
            : 'Could not load this setlist.';
    }
  }

  // A derived string, so replaceState (which swaps page.url) doesn't re-run
  // the load: the effect only fires when the setlist id itself changes.
  const id = $derived(page.params.id as string);
  $effect(() => {
    void load(id);
  });

  function prefetchUpcoming() {
    const partId = setlist?.items[index + 1]?.effective_part_id;
    for (const key of prefetched.keys()) if (key !== partId) prefetched.delete(key);
    if (partId && !prefetched.has(partId)) {
      const saved = savedBytes(partId);
      if (saved) {
        saved.catch(() => prefetched.delete(partId));
        prefetched.set(partId, saved);
        return;
      }
      const request = fetch(fileUrl(partId), { credentials: 'include' }).then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.arrayBuffer();
      });
      request.catch(() => prefetched.delete(partId));
      prefetched.set(partId, request);
    }
  }

  function goTo(target: number, at: 'first' | 'last' = 'first') {
    if (!setlist || target < 0 || target >= setlist.items.length) return;
    const partId = setlist.items[target].effective_part_id;
    // A preloaded buffer is consumed by pdf.js, so it opens exactly once.
    preloaded = partId ? (prefetched.get(partId) ?? savedBytes(partId)) : null;
    if (partId) prefetched.delete(partId);
    startAt = at;
    index = target;
    const url = new URL(page.url);
    url.searchParams.set('at', String(target + 1));
    replaceState(url, {});
    prefetchUpcoming();
  }

  const endLabel = $derived(upcoming ? `Next: ${upcoming.title}` : 'End of setlist');
</script>

<svelte:head><title>{entry ? `${entry.title} · ${setlist?.name}` : 'Setlist'} · OpenClef</title></svelte:head>

{#if error}
  <div class="max-w-3xl mx-auto px-6 py-16 text-center space-y-4">
    <p class="text-clef-stone-300">{error}</p>
    <a href="/setlists" class="text-clef-claret hover:underline">All setlists</a>
  </div>
{:else if setlist && setlist.items.length === 0}
  <div class="max-w-3xl mx-auto px-6 py-16 text-center space-y-4">
    <p class="text-clef-stone-300">This setlist is empty.</p>
    <a href="/setlists/{setlist.id}" class="text-clef-claret hover:underline">Add pieces</a>
  </div>
{:else if setlist && entry}
  <div class="flex flex-col h-[calc(100dvh-3.5rem)]">
    <header class="flex items-center gap-2 px-3 sm:px-5 py-2 border-b border-clef-graphite-500 text-sm">
      <a href="/setlists/{setlist.id}" class="shrink-0 text-clef-stone-300/70 hover:text-clef-ivory" aria-label="Back to {setlist.name}">←</a>
      <button type="button" onclick={() => goTo(index - 1, 'first')} disabled={index === 0} class="shrink-0 rounded px-2 py-1 text-clef-stone-300 hover:text-clef-ivory disabled:opacity-30" aria-label="Previous piece"><Icon name="previous" /></button>
      <div class="min-w-0 flex-1 text-center">
        <p class="truncate font-medium">{entry.title}</p>
        <p class="truncate text-xs text-clef-stone-300/70">
          {index + 1} of {setlist.items.length} · {setlist.name}{entry.part_label ? ` · ${entry.part_label}` : ''}{fromDevice ? ' · saved copy' : ''}
        </p>
      </div>
      <button type="button" onclick={() => goTo(index + 1, 'first')} disabled={!upcoming} class="shrink-0 rounded px-2 py-1 text-clef-stone-300 hover:text-clef-ivory disabled:opacity-30" aria-label="Next piece"><Icon name="next" /></button>
      {#if entry.effective_part_id}
        <button type="button" onclick={() => viewer?.toggleFullscreen()} class="shrink-0 rounded px-3 py-1 bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90">Perform</button>
      {/if}
    </header>

    <section class="flex-1 min-h-[60vh]">
      {#if entry.effective_part_id}
        <!-- The fragment makes consecutive repeats of one part distinct URLs,
             so the viewer reopens it at page 1 instead of staying put. -->
        <PdfViewer
          bind:this={viewer}
          url={`${fileUrl(entry.effective_part_id)}#${index}`}
          downloadUrl={`${fileUrl(entry.effective_part_id)}?download=1`}
          {startAt}
          {preloaded}
          partId={entry.effective_part_id}
          title={[entry.title ?? 'Untitled', entry.part_label].filter(Boolean).join(' · ')}
          {endLabel}
          onEnd={() => goTo(index + 1, 'first')}
          onStart={() => goTo(index - 1, 'last')}
        >
          {#snippet menu({ close })}
            <button type="button" onclick={() => { goTo(index - 1, 'first'); close(); }} disabled={index === 0} class="rounded px-2 py-1 hover:bg-clef-graphite-700 disabled:opacity-30" aria-label="Previous piece"><Icon name="previous" /></button>
            <label class="flex items-center gap-1">
              <span class="text-clef-stone-300">Piece</span>
              <select
                value={String(index)}
                onchange={(event) => {
                  goTo(Number(event.currentTarget.value));
                  close();
                }}
                class="max-w-[14rem] rounded border border-clef-graphite-500 bg-clef-graphite-700 px-2 py-1"
              >
                {#each setlist?.items ?? [] as item, position (position)}
                  <option value={String(position)}>{position + 1}. {item.title}</option>
                {/each}
              </select>
            </label>
            <button type="button" onclick={() => { goTo(index + 1, 'first'); close(); }} disabled={!upcoming} class="rounded px-2 py-1 hover:bg-clef-graphite-700 disabled:opacity-30" aria-label="Next piece"><Icon name="next" /></button>
            <a href="/setlists/{setlist?.id}" class="rounded px-2 py-1 hover:bg-clef-graphite-700">Leave</a>
          {/snippet}
        </PdfViewer>
      {:else}
        <div class="h-full flex flex-col items-center justify-center gap-3 text-clef-stone-300">
          <p>“{entry.title}” has no parts to show.</p>
          {#if upcoming}<button type="button" onclick={() => goTo(index + 1)} class="text-clef-claret hover:underline">Skip to {upcoming.title}</button>{/if}
        </div>
      {/if}
    </section>
  </div>
{:else}
  <p class="px-6 py-10 text-sm text-clef-stone-300/70">Loading…</p>
{/if}
