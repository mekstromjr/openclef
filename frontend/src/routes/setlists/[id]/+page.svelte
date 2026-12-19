<script lang="ts">
  import { tick } from 'svelte';
  import { beforeNavigate, goto } from '$app/navigation';
  import { page } from '$app/state';
  import {
    ApiError,
    SETLIST_MAX_ITEMS,
    api,
    setlistErrorMessage,
    type ArrangementDetail,
    type ArrangementSummary,
    type Part,
    type SetlistDetail
  } from '$lib/api';
  import AddPiecesDialog from '$lib/components/setlists/AddPiecesDialog.svelte';
  import Icon from '$lib/components/Icon.svelte';
  import { edgeScroll, landingIndex, slide, type Row } from '$lib/setlists/drag';
  import OfflineCopy from '$lib/components/setlists/OfflineCopy.svelte';
  import ShareDialog from '$lib/components/ShareDialog.svelte';
  import { OFFLINE_TIMEOUT_MS, isUnreachable } from '$lib/offline/prepared';
  import { offline } from '$lib/offline/store.svelte';
  import { authState } from '$lib/stores/auth.svelte';
  import { offerUndo } from '$lib/recovery/undo.svelte';
  import { moveItem, orderChanged, playPosition, removeItem, toWrite, type EditableEntry } from '$lib/setlists/order';

  const id = $derived(page.params.id as string);

  let setlist = $state<SetlistDetail | null>(null);
  let entries = $state<EditableEntry[]>([]);
  let loadError = $state<string | null>(null);
  let unreachable = $state(false);
  let saveError = $state<string | null>(null);
  let saving = $state(false);
  let renaming = $state(false);
  let newName = $state('');
  let addOpen = $state(false);
  // Dragging a row by its grip (openclef#74). Pointer events, so a
  // finger or a Pencil drags on iPad as a mouse does on a desktop.
  let list = $state<HTMLOListElement | null>(null);
  let drag = $state<{
    from: number;
    to: number;
    pointer: number;
    /** Rows as measured at the start, in page coordinates. */
    rows: Row[];
    /** How far a passed row slides: the dragged row's height plus the gap. */
    step: number;
    startY: number;
    clientY: number;
  } | null>(null);
  let scrollFrame = 0;
  // Parts of each piece, for the "which part opens" picker (editors only).
  let partsByArrangement = $state<Record<string, Part[]>>({});

  const isOwner = $derived(Boolean(setlist && authState.user?.id === setlist.owner_id));
  // The Share dialog (openclef#84); `?share` opens it, as a request's
  // notification does.
  let shareOpen = $state(page.url.searchParams.has('share'));

  /** Sharing changed: take the new `shared` flag without touching unsaved edits. */
  async function refreshShared() {
    if (!setlist) return;
    try {
      const fresh = await api.get<SetlistDetail>(`/api/v1/setlists/${setlist.id}`);
      setlist = { ...setlist, shared: fresh.shared };
    } catch {
      // The next load picks it up.
    }
  }

  const dirty = $derived(setlist ? orderChanged(setlist.items, entries) : false);

  async function load(setlistId: string) {
    try {
      const saved = setlistId in offline.manifest.setlists;
      const loaded = await api.get<SetlistDetail>(
        `/api/v1/setlists/${setlistId}`,
        saved ? { timeoutMs: OFFLINE_TIMEOUT_MS } : {}
      );
      setlist = loaded;
      entries = loaded.items.map((item) => ({ ...item }));
      loadError = null;
      if (loaded.can_edit) void loadParts(openable(loaded.items));
    } catch (e) {
      unreachable = isUnreachable(e);
      loadError =
        e instanceof ApiError && e.status === 404
          ? "This setlist doesn't exist or isn't shared with you."
          : unreachable
            ? "The server can't be reached."
            : 'Could not load this setlist.';
    }
  }

  /** The pieces behind the entries this viewer can open. */
  function openable(items: readonly EditableEntry[]): string[] {
    return items.flatMap((item) => (item.available && item.arrangement_id ? [item.arrangement_id] : []));
  }

  /** What a deleted piece's entry says (the only entries that don't open). */
  function removedText(entry: EditableEntry): string {
    return entry.removed_by ? `was deleted by ${entry.removed_by}` : 'was deleted';
  }

  async function loadParts(arrangementIds: string[]) {
    const missing = [...new Set(arrangementIds)].filter((aid) => !(aid in partsByArrangement));
    const details = await Promise.all(
      missing.map((aid) => api.get<ArrangementDetail>(`/api/v1/arrangements/${aid}`).catch(() => null))
    );
    const next = { ...partsByArrangement };
    for (const detail of details) if (detail) next[detail.id] = detail.parts;
    partsByArrangement = next;
  }

  $effect(() => {
    void load(id);
  });

  beforeNavigate((navigation) => {
    if (dirty && !saving && !confirm('Leave without saving the new order?')) navigation.cancel();
  });

  function move(from: number, to: number) {
    entries = moveItem(entries, from, to);
  }

  function remove(index: number) {
    entries = removeItem(entries, index);
  }

  function choosePart(index: number, partId: string) {
    const parts = partsByArrangement[entries[index].arrangement_id ?? ''] ?? [];
    const part = parts.find((p) => p.id === partId) ?? null;
    entries[index] = {
      ...entries[index],
      // The first part is the cover; storing null keeps following the cover.
      part_id: part && part.id !== parts[0]?.id ? part.id : null,
      effective_part_id: part?.id ?? parts[0]?.id ?? null,
      part_label: part?.label ?? parts[0]?.label ?? null,
      page_count: part?.page_count ?? parts[0]?.page_count ?? null
    };
  }

  function addPieces(pieces: ArrangementSummary[]) {
    const room = SETLIST_MAX_ITEMS - entries.length;
    const added = pieces.slice(0, room).map((piece, offset): EditableEntry => ({
      id: null,
      position: entries.length + offset,
      yours: true,
      available: true,
      removed: null,
      removed_by: null,
      arrangement_id: piece.id,
      title: piece.title,
      subtitle: piece.subtitle,
      composer: piece.composer,
      part_id: null,
      effective_part_id: piece.cover_part_id,
      part_label: null,
      page_count: null,
      thumbnail_ready: piece.cover_thumbnail_ready
    }));
    entries = [...entries, ...added];
    void loadParts(openable(added));
    if (pieces.length > room) saveError = `A setlist holds at most ${SETLIST_MAX_ITEMS} pieces.`;
  }

  async function save() {
    if (!setlist) return;
    saving = true;
    saveError = null;
    try {
      const saved = await api.put<SetlistDetail>(`/api/v1/setlists/${setlist.id}/items`, {
        entries: toWrite(entries),
        expected_updated_at: setlist.updated_at
      });
      setlist = saved;
      entries = saved.items.map((item) => ({ ...item }));
    } catch (e) {
      saveError = setlistErrorMessage(e);
    } finally {
      saving = false;
    }
  }

  async function rename(event: SubmitEvent) {
    event.preventDefault();
    if (!setlist || !newName.trim()) return;
    try {
      const renamed = await api.patch<SetlistDetail>(`/api/v1/setlists/${setlist.id}`, {
        name: newName.trim(),
        expected_updated_at: setlist.updated_at
      });
      // Keep any unsaved reorder; take the new name and version.
      setlist = { ...setlist, name: renamed.name, updated_at: renamed.updated_at };
      renaming = false;
    } catch (e) {
      saveError = setlistErrorMessage(e);
    }
  }

  async function deleteSetlist() {
    if (
      !setlist ||
      !confirm(
        `Delete the setlist "${setlist.name}"? The pieces stay in the library, and you can restore it from Recently deleted.`
      )
    )
      return;
    try {
      const { id, name } = setlist;
      await api.delete(`/api/v1/setlists/${id}`);
      offerUndo('setlist', id, name, () => goto(`/setlists/${id}`));
      entries = setlist.items; // nothing unsaved to warn about
      await goto('/setlists');
    } catch (e) {
      saveError = setlistErrorMessage(e);
    }
  }

  /** The window's scroll during a drag (the list may scroll under it). */
  let scrollY = $state(0);
  /** Where the dragged row is now, relative to where it started. */
  const dragOffset = $derived(drag ? drag.clientY + scrollY - drag.startY : 0);

  function startDrag(event: PointerEvent, index: number) {
    if (!list || drag || (event.pointerType === 'mouse' && event.button !== 0)) return;
    event.preventDefault();
    const rows = [...list.children].map((element) => {
      const box = element.getBoundingClientRect();
      return { top: box.top + window.scrollY, height: box.height };
    });
    const gap = rows.length > 1 ? rows[1].top - (rows[0].top + rows[0].height) : 0;
    try {
      (event.currentTarget as Element).setPointerCapture(event.pointerId);
    } catch {
      // Already released: the drag ends with it.
    }
    scrollY = window.scrollY;
    drag = {
      from: index,
      to: index,
      pointer: event.pointerId,
      rows,
      step: rows[index].height + gap,
      startY: event.clientY + window.scrollY,
      clientY: event.clientY
    };
    scrollFrame = requestAnimationFrame(scrollNearEdges);
  }

  /** Recompute where the row lands from the pointer and the scroll. */
  function follow(clientY: number) {
    if (!drag) return;
    scrollY = window.scrollY;
    drag.clientY = clientY;
    const row = drag.rows[drag.from];
    drag.to = landingIndex(drag.rows, drag.from, row.top + row.height / 2 + dragOffset);
  }

  function dragMove(event: PointerEvent) {
    if (drag?.pointer === event.pointerId) follow(event.clientY);
  }

  // Dragging near the top or bottom of the window scrolls the list.
  function scrollNearEdges() {
    if (!drag) return;
    const speed = edgeScroll(drag.clientY, window.innerHeight, 56, 16);
    if (speed) {
      window.scrollBy(0, speed);
      follow(drag.clientY);
    }
    scrollFrame = requestAnimationFrame(scrollNearEdges);
  }

  function endDrag(event: PointerEvent, keep: boolean) {
    if (drag?.pointer !== event.pointerId) return;
    if (keep && drag.to !== drag.from) move(drag.from, drag.to);
    cancelDrag();
  }

  function cancelDrag() {
    cancelAnimationFrame(scrollFrame);
    drag = null;
  }

  /** The keyboard's way to move a row: arrow keys on its grip. */
  async function gripKey(event: KeyboardEvent, index: number) {
    const to = event.key === 'ArrowUp' ? index - 1 : event.key === 'ArrowDown' ? index + 1 : null;
    if (to === null || to < 0 || to >= entries.length) return;
    event.preventDefault();
    move(index, to);
    await tick();
    list?.querySelectorAll<HTMLElement>('[data-grip]')[to]?.focus();
  }

  function rowStyle(index: number): string {
    if (!drag) return '';
    if (index === drag.from) return `transform: translateY(${dragOffset}px); position: relative; z-index: 10;`;
    return `transform: translateY(${slide(index, drag.from, drag.to, drag.step)}px); transition: transform 150ms ease;`;
  }
</script>

<!-- Escape puts a dragged row back (the grip isn't focused mid-drag). -->
<svelte:window
  onkeydown={(event) => {
    if (event.key === 'Escape' && drag) {
      event.preventDefault();
      cancelDrag();
    }
  }}
/>

<svelte:head><title>{setlist ? `${setlist.name} · OpenClef` : 'OpenClef'}</title></svelte:head>

{#if loadError}
  <div class="max-w-3xl mx-auto px-6 py-16 text-center space-y-4">
    <p class="text-clef-stone-300">{loadError}</p>
    {#if unreachable && id in offline.manifest.setlists}
      <a href="/setlists/{id}/play" class="block text-clef-claret hover:underline">
        Play the copy saved on this device
      </a>
    {/if}
    <a href="/setlists" class="text-clef-claret hover:underline">All setlists</a>
  </div>
{:else if setlist}
  <div class="max-w-3xl mx-auto px-4 sm:px-6 py-6 space-y-5">
    <a href="/setlists" class="text-sm text-clef-stone-300/70 hover:text-clef-ivory">← Setlists</a>

    <div class="flex flex-wrap items-start justify-between gap-3">
      {#if renaming}
        <form onsubmit={rename} class="flex flex-1 flex-wrap gap-2">
          <label for="setlist-name" class="sr-only">Setlist name</label>
          <input
            id="setlist-name"
            bind:value={newName}
            maxlength="200"
            required
            class="oc-field flex-1 min-w-[12rem]"
          />
          <button type="submit" class="px-3 py-1.5 rounded bg-clef-claret text-clef-ivory">Rename</button>
          <button
            type="button"
            onclick={() => (renaming = false)}
            class="px-3 py-1.5 rounded text-clef-stone-300 hover:text-clef-ivory"
          >
            Cancel
          </button>
        </form>
      {:else}
        <div class="min-w-0 space-y-1">
          <h1 class="font-serif text-3xl leading-tight">{setlist.name}</h1>
          <p class="text-xs text-clef-stone-300/70">
            {entries.length}
            {entries.length === 1 ? 'piece' : 'pieces'} · by {setlist.owner_username}
          </p>
        </div>
      {/if}
      <div class="flex flex-wrap gap-2 text-sm">
        {#if entries.some((entry) => entry.available) && !dirty}
          <a
            href="/setlists/{setlist.id}/play"
            class="px-4 py-1.5 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90"
          >
            Play
          </a>
        {/if}
        <button
          type="button"
          onclick={() => (shareOpen = true)}
          disabled={authState.offline}
          title={authState.offline ? 'Sharing needs the server' : undefined}
          class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret disabled:opacity-50"
          data-testid="share-button"
        >
          {isOwner && setlist.shared ? 'Shared' : 'Share'}
        </button>
        {#if setlist.can_edit && !renaming}
          <button
            type="button"
            onclick={() => (addOpen = true)}
            class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
          >
            Add pieces
          </button>
          {#if setlist.can_manage}
            <button
              type="button"
              onclick={() => {
                newName = setlist?.name ?? '';
                renaming = true;
              }}
              class="px-3 py-1.5 rounded border border-clef-graphite-500 hover:border-clef-claret"
            >
              Rename
            </button>
          {/if}
        {/if}
      </div>
    </div>

    {#if dirty}
      <div
        class="sticky top-0 z-10 flex flex-wrap items-center gap-2 rounded-lg border border-clef-claret/50 bg-clef-charcoal/95 px-3 py-2 text-sm"
      >
        <span class="flex-1 text-clef-stone-300">Unsaved changes to the order.</span>
        <button
          type="button"
          onclick={() => setlist && (entries = setlist.items.map((item) => ({ ...item })))}
          class="px-3 py-1.5 rounded text-clef-stone-300 hover:text-clef-ivory"
        >
          Discard
        </button>
        <button
          type="button"
          onclick={save}
          disabled={saving}
          class="px-4 py-1.5 rounded bg-clef-claret text-clef-ivory font-medium disabled:opacity-50"
        >
          {saving ? 'Saving…' : 'Save order'}
        </button>
      </div>
    {/if}
    {#if saveError}<p class="text-sm text-clef-claret">{saveError}</p>{/if}

    <OfflineCopy {setlist} {dirty} />

    {#if entries.length === 0}
      <div
        class="rounded-lg border border-dashed border-clef-graphite-500 px-6 py-10 text-center text-sm text-clef-stone-300/80 space-y-2"
      >
        <p>This setlist is empty.</p>
        {#if setlist.can_edit}
          <button type="button" onclick={() => (addOpen = true)} class="text-clef-claret hover:underline">
            Add pieces from the library
          </button>
        {/if}
      </div>
    {:else}
      <ol bind:this={list} class="space-y-2 {drag ? 'select-none' : ''}">
        {#each entries as entry, index (`${index}:${entry.id ?? entry.arrangement_id}`)}
          {const parts = $derived(partsByArrangement[entry.arrangement_id ?? ''] ?? [])}
          {const label = $derived(entry.title ?? 'a piece not shared with you')}
          <li
            style={rowStyle(index)}
            class="flex items-center gap-3 rounded-lg border bg-clef-charcoal px-3 py-2 {drag?.from === index
              ? 'border-clef-claret shadow-xl'
              : 'border-clef-graphite-500'}"
          >
            {#if setlist.can_edit}
              <!-- touch-action none: a finger on the grip drags the row
                   instead of scrolling the page. -->
              <button
                type="button"
                data-grip
                onpointerdown={(event) => startDrag(event, index)}
                onpointermove={dragMove}
                onpointerup={(event) => endDrag(event, true)}
                onpointercancel={(event) => endDrag(event, false)}
                onkeydown={(event) => gripKey(event, index)}
                class="-my-2 -ml-2 shrink-0 self-stretch px-2 text-clef-stone-300/60 hover:text-clef-ivory focus-visible:text-clef-ivory {drag?.from ===
                index
                  ? 'cursor-grabbing'
                  : 'cursor-grab'}"
                style="touch-action: none"
                aria-label="Move {label}: drag, or use the arrow keys"
                title="Drag to reorder"
              >
                <Icon name="grip" class="h-5 w-5" />
              </button>
            {/if}
            <span class="w-6 shrink-0 text-right text-sm tabular-nums text-clef-stone-300/70">{index + 1}</span>
            <div class="h-14 w-10 shrink-0 overflow-hidden rounded bg-clef-graphite-700">
              {#if entry.effective_part_id && entry.thumbnail_ready}
                <img
                  src="/api/v1/parts/{entry.effective_part_id}/thumbnail"
                  alt=""
                  class="h-full w-full object-cover object-top"
                  loading="lazy"
                />
              {/if}
            </div>
            <div class="min-w-0 flex-1">
              {#if !entry.available}
                <p
                  class="line-clamp-2 break-words text-sm leading-snug text-clef-stone-300/80"
                  data-testid="unavailable-entry"
                >
                  <em class="text-clef-ivory/80">{entry.title ?? 'A piece'}</em>
                  {removedText(entry)}
                </p>
              {:else}
                <a
                  href="/arrangements/{entry.arrangement_id}"
                  class="block line-clamp-2 break-words font-medium leading-snug hover:text-clef-claret"
                >
                  {entry.title}
                </a>
                <p class="truncate text-xs text-clef-stone-300/70">{entry.composer.join(' · ')}</p>
                {#if setlist.can_edit && parts.length > 1}
                  <label class="mt-1 flex items-center gap-1 text-xs text-clef-stone-300">
                    <span>Opens</span>
                    <select
                      value={entry.effective_part_id ?? ''}
                      onchange={(event) => choosePart(index, event.currentTarget.value)}
                      class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1 py-0.5"
                    >
                      {#each parts as part (part.id)}<option value={part.id}>{part.label}</option>{/each}
                    </select>
                  </label>
                {:else if entry.part_label}
                  <p class="text-xs text-clef-stone-300/70">{entry.part_label}</p>
                {/if}
              {/if}
            </div>
            {#if !dirty && entry.available}
              <a
                href="/setlists/{setlist.id}/play?at={playPosition(entries, index)}"
                class="shrink-0 rounded px-2 py-1 text-xs text-clef-stone-300 hover:text-clef-ivory"
                aria-label="Play from {entry.title}"
              >
                <Icon name="play" />
              </a>
            {/if}
            {#if setlist.can_edit}
              <div class="flex shrink-0 items-center">
                {#if setlist.can_manage || entry.yours}
                  <button
                    type="button"
                    onclick={() => remove(index)}
                    class="rounded px-2 py-1 text-clef-stone-300/70 hover:text-clef-claret"
                    aria-label="Remove {label} from the setlist"
                  >
                    <Icon name="close" />
                  </button>
                {/if}
              </div>
            {/if}
          </li>
        {/each}
      </ol>
    {/if}

    <ShareDialog
      bind:open={shareOpen}
      setlistId={setlist.id}
      name={setlist.name}
      ownerId={setlist.owner_id}
      onChanged={refreshShared}
    />

    {#if setlist.can_manage}
      <div class="pt-4">
        <button type="button" onclick={deleteSetlist} class="text-sm text-clef-claret/80 hover:text-clef-claret">
          Delete setlist
        </button>
      </div>
    {/if}
  </div>

  <AddPiecesDialog bind:open={addOpen} onAdd={addPieces} />
{:else}
  <p class="px-6 py-10 text-sm text-clef-stone-300/70">Loading…</p>
{/if}
