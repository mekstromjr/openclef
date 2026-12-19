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
   * always come from the device.
   *
   * The score fills the window from the start (openclef#75), with no bar
   * above it, and the screen stays on. The piece's name shows for a moment
   * as it opens; the menu (tap the top strip) has Pieces, fullscreen and
   * Leave.
   *
   * Pieces (or P) slides in a list of the whole set from the left
   * (openclef#79): tap an entry to open it. Entries this viewer can't open
   * stay in the list, marked unavailable, so its numbers match the
   * setlist's page; the player itself moves through the openable ones.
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
  import { pieceRows, piecesKey, setPosition } from '$lib/setlists/pieces';
  import PieceList from '$lib/components/setlists/PieceList.svelte';
  import { pageTurn } from '$lib/viewer/page-keys';
  import { pedal } from '$lib/viewer/pedal.svelte';
  import type { Neighbour, Neighbours } from '$lib/viewer/standby';

  let setlist = $state<SetlistDetail | null>(null);
  // Every entry, openable or not, for the piece list.
  let entries = $state<SetlistEntry[]>([]);
  let piecesOpen = $state(false);
  let error = $state<string | null>(null);
  let index = $state(0);
  let startAt = $state<'first' | 'last'>('first');
  let preloaded = $state<Promise<ArrayBuffer> | null>(null);
  // Opened from the copy saved on this device: the server can't be reached.
  let fromDevice = $state(false);

  // Fetched PDFs by part id, for the pieces either side. Fetched when the
  // viewer opens one ahead (openclef#90), not before: a piece it already
  // holds open isn't downloaded again.
  const prefetched = new Map<string, Promise<ArrayBuffer>>();

  const entry = $derived<SetlistEntry | null>(setlist?.items[index] ?? null);
  const upcoming = $derived<SetlistEntry | null>(setlist?.items[index + 1] ?? null);
  const fileUrl = (partId: string) => `/api/v1/parts/${partId}/file`;

  /** The piece at `at`, as the viewer will open it, so it can be kept
   * open ahead (openclef#90). The url matches the viewer's own below. */
  function neighbourAt(at: number): Neighbour | null {
    const item = setlist?.items[at];
    const partId = item?.effective_part_id;
    if (!partId) return null;
    return {
      url: `${fileUrl(partId)}#${at}`,
      partId,
      bytes: () => bytesFor(partId),
      drawAhead: item?.view_ready !== false
    };
  }
  const neighbours = $derived<Neighbours>({ next: neighbourAt(index + 1), previous: neighbourAt(index - 1) });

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
      return await api.get<SetlistDetail>(
        `/api/v1/setlists/${setlistId}`,
        saved ? { timeoutMs: OFFLINE_TIMEOUT_MS } : {}
      );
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
      const whole = await fetchSetlist(setlistId);
      const loaded = playable(whole);
      index = startIndex(page.url.searchParams.get('at'), loaded.items.length);
      // Set before the viewer mounts: it reads the bytes when it opens.
      preloaded = savedBytes(loaded.items[index]?.effective_part_id);
      entries = whole.items;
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

  /** A part's PDF: the saved copy, or fetched once and kept while the
   * piece is either side. */
  function bytesFor(partId: string): Promise<ArrayBuffer> {
    const held = prefetched.get(partId);
    if (held) return held;
    const request =
      savedBytes(partId) ??
      fetch(fileUrl(partId), { credentials: 'include' }).then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.arrayBuffer();
      });
    request.catch(() => prefetched.delete(partId));
    prefetched.set(partId, request);
    return request;
  }

  /** Drop fetched PDFs no longer either side. */
  function prefetchUpcoming() {
    const around = new Set([
      setlist?.items[index + 1]?.effective_part_id,
      setlist?.items[index - 1]?.effective_part_id
    ]);
    for (const key of prefetched.keys()) if (!around.has(key)) prefetched.delete(key);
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
  const rows = $derived(pieceRows(entries, index));

  function choose(target: number) {
    piecesOpen = false;
    if (target !== index) goTo(target);
  }

  /** P opens and closes the piece list, Escape closes it. */
  function onPiecesKey(event: KeyboardEvent): boolean {
    const action = piecesKey(event, piecesOpen, pageTurn(event, pedal.keys) !== null);
    if (action === 'toggle') piecesOpen = !piecesOpen;
    else if (action === 'close') piecesOpen = false;
    return action !== null;
  }
  const viewerShown = $derived(Boolean(entry?.effective_part_id));
</script>

<!-- The viewer passes keys to onPiecesKey itself; this covers a piece with
     no parts, where there is no viewer. -->
<svelte:window
  onkeydown={(event) => {
    if (!entry || viewerShown || (event.target instanceof Element && event.target.closest('input, textarea, select')))
      return;
    if (onPiecesKey(event)) event.preventDefault();
  }}
/>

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
    <section class="flex-1 min-h-[60vh]">
      {#if entry.effective_part_id}
        <!-- The fragment makes consecutive repeats of one part distinct URLs,
             so the viewer reopens it at page 1 instead of staying put. -->
        <PdfViewer
          url={`${fileUrl(entry.effective_part_id)}#${index}`}
          downloadUrl={`${fileUrl(entry.effective_part_id)}?download=1`}
          {startAt}
          {preloaded}
          partId={entry.effective_part_id}
          title={[entry.title ?? 'Untitled', entry.part_label].filter(Boolean).join(' · ')}
          piece={entry.arrangement_id ? { id: entry.arrangement_id, title: entry.title ?? 'Untitled' } : null}
          {endLabel}
          alwaysFill
          heading={[
            entry.title,
            `${setPosition(entries, index)} of ${entries.length}`,
            entry.part_label,
            fromDevice ? 'saved copy' : null
          ]
            .filter(Boolean)
            .join(' · ')}
          onEnd={() => goTo(index + 1, 'first')}
          onStart={() => goTo(index - 1, 'last')}
          paused={piecesOpen}
          onKey={onPiecesKey}
          {neighbours}
        >
          {#snippet menu({ close })}
            <button
              type="button"
              onclick={() => {
                close();
                piecesOpen = true;
              }}
              class="flex items-center gap-1.5 rounded px-2 py-1 hover:bg-clef-graphite-700"
              title="Pieces (P)"
              data-testid="pieces-button"
            >
              <Icon name="list" /> Pieces
            </button>
            <a href="/setlists/{setlist?.id}" class="rounded px-2 py-1 hover:bg-clef-graphite-700">Leave</a>
          {/snippet}
          {#snippet overlay()}
            {#if piecesOpen}{@render pieceList()}{/if}
          {/snippet}
        </PdfViewer>
      {:else}
        <div class="h-full flex flex-col items-center justify-center gap-3 text-clef-stone-300">
          <p>“{entry.title}” has no parts to show.</p>
          {#if upcoming}<button type="button" onclick={() => goTo(index + 1)} class="text-clef-claret hover:underline">
              Skip to {upcoming.title}
            </button>{/if}
          <button
            type="button"
            onclick={() => (piecesOpen = true)}
            class="flex items-center gap-1.5 text-sm text-clef-stone-300 hover:text-clef-ivory"
            data-testid="pieces-button"
          >
            <Icon name="list" /> Pieces
          </button>
          <a href="/setlists/{setlist.id}" class="text-sm text-clef-stone-300/70 hover:text-clef-ivory">
            Back to {setlist.name}
          </a>
        </div>
        {#if piecesOpen}{@render pieceList()}{/if}
      {/if}
    </section>
  </div>
{:else}
  <p class="px-6 py-10 text-sm text-clef-stone-300/70">Loading…</p>
{/if}

{#snippet pieceList()}
  <PieceList {rows} name={setlist?.name ?? 'Setlist'} onChoose={choose} onClose={() => (piecesOpen = false)} />
{/snippet}
