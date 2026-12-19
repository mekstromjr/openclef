<script lang="ts">
  import { goto } from '$app/navigation';
  import { api, setlistErrorMessage, type SetlistDetail, type SetlistSummary } from '$lib/api';
  import { isUnreachable } from '$lib/offline/prepared';
  import { fallbackTimeout, offline } from '$lib/offline/store.svelte';
  import { forgetPart } from '$lib/annotations/pending';
  import { refreshWaiting, saveAllWaiting, waiting } from '$lib/annotations/waiting.svelte';

  let setlists = $state<SetlistSummary[] | null>(null);
  let loadError = $state<string | null>(null);
  let unreachable = $state(false);
  // Setlists saved on this device, the only ones that open offline.
  const saved = $derived(Object.values(offline.manifest.setlists).sort((a, b) => a.name.localeCompare(b.name)));
  let name = $state('');
  let creating = $state(false);
  let createError = $state<string | null>(null);

  const updated = (iso: string) =>
    new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });

  async function load() {
    try {
      setlists = await api.get<SetlistSummary[]>('/api/v1/setlists', fallbackTimeout());
      loadError = null;
      unreachable = false;
    } catch (e) {
      unreachable = isUnreachable(e);
      loadError = unreachable ? "The server can't be reached." : 'Could not load setlists.';
    }
  }

  $effect(() => {
    void load();
    refreshWaiting();
  });

  // Notes drawn offline that the server doesn't have yet (openclef#69).
  const notesWaiting = $derived(
    Object.entries(waiting.parts)
      .map(([partId, part]) => ({ partId, title: part.title ?? 'A piece', refused: Boolean(part.refused) }))
      .sort((a, b) => a.title.localeCompare(b.title))
  );
  let sending = $state(false);

  async function sendNow() {
    sending = true;
    try {
      await saveAllWaiting();
    } finally {
      sending = false;
    }
  }

  function discard(partId: string, title: string) {
    if (!confirm(`Delete your unsaved notes on "${title}"? They can't be brought back.`)) return;
    forgetPart(partId);
    refreshWaiting();
  }

  async function create(event: SubmitEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    creating = true;
    createError = null;
    try {
      const created = await api.post<SetlistDetail>('/api/v1/setlists', { name: name.trim() });
      await goto(`/setlists/${created.id}`);
    } catch (e) {
      createError = setlistErrorMessage(e);
    } finally {
      creating = false;
    }
  }
</script>

<svelte:head><title>Setlists · OpenClef</title></svelte:head>

<div class="max-w-3xl mx-auto px-4 sm:px-6 py-8 space-y-6">
  <div class="space-y-1">
    <h1 class="font-serif text-3xl">Setlists</h1>
    <p class="text-sm text-clef-stone-300/80">
      A running order for a rehearsal, service or recital. Yours are private until you share them; only a setlist's
      owner can change it.
    </p>
  </div>

  <!-- Stacked on a phone, so the name has the whole width (openclef#44). -->
  <form onsubmit={create} class="flex flex-wrap gap-2 max-sm:flex-col">
    <label for="new-setlist" class="sr-only">New setlist name</label>
    <input
      id="new-setlist"
      bind:value={name}
      maxlength="200"
      placeholder="New setlist, e.g. Sunday service"
      class="oc-field flex-1 min-w-[12rem] max-sm:min-h-11"
    />
    <button
      type="submit"
      disabled={creating || !name.trim()}
      class="px-4 py-2 max-sm:min-h-11 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
    >
      {creating ? 'Creating…' : 'Create'}
    </button>
  </form>
  {#if createError}<p class="text-sm text-clef-claret">{createError}</p>{/if}

  {#if notesWaiting.length}
    <div class="space-y-2 rounded border border-clef-gold/40 px-4 py-3" data-testid="notes-waiting">
      <div class="flex items-center gap-3">
        <p class="flex-1 text-sm text-clef-ivory">
          Notes on {notesWaiting.length === 1 ? 'one piece are' : `${notesWaiting.length} pieces are`} kept on this device,
          waiting to be saved
        </p>
        <button
          type="button"
          onclick={sendNow}
          disabled={sending}
          class="shrink-0 px-3 py-1.5 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret disabled:opacity-50"
        >
          {sending ? 'Saving…' : 'Save now'}
        </button>
      </div>
      <ul class="space-y-1 text-sm text-clef-stone-300">
        {#each notesWaiting as note (note.partId)}
          <li class="flex items-center gap-2">
            <span class="min-w-0 flex-1 truncate">{note.title}</span>
            {#if note.refused}
              <span class="text-xs text-clef-claret">
                The server won't take these: the piece may be gone or no longer shared.
              </span>
              <button
                type="button"
                onclick={() => discard(note.partId, note.title)}
                class="text-xs text-clef-stone-300 hover:text-clef-claret"
              >
                Delete
              </button>
            {/if}
          </li>
        {/each}
      </ul>
      <p class="text-xs text-clef-stone-300/70">
        {waiting.signIn
          ? "You've been signed out on the server: reload OpenClef and sign in to save them."
          : "They're saved by themselves once the server can be reached."}
      </p>
    </div>
  {/if}

  {#if loadError}
    <p class="text-sm text-clef-claret">{loadError}</p>
    {#if unreachable && saved.length}
      <div class="space-y-2">
        <p class="text-sm text-clef-stone-300">Saved on this device:</p>
        <ul class="divide-y divide-clef-graphite-500 border-y border-clef-graphite-500" data-testid="saved-setlists">
          {#each saved as setlist (setlist.id)}
            <li class="flex items-center gap-3 py-3">
              <span class="min-w-0 flex-1 truncate font-medium">{setlist.name}</span>
              <a
                href="/setlists/{setlist.id}/play"
                class="shrink-0 px-3 py-1.5 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret"
              >
                Play
              </a>
            </li>
          {/each}
        </ul>
      </div>
    {/if}
  {:else if setlists === null}
    <p class="text-sm text-clef-stone-300/70">Loading…</p>
  {:else if setlists.length === 0}
    <p class="text-sm text-clef-stone-300/70">No setlists yet. Name one above to start.</p>
  {:else}
    <ul class="divide-y divide-clef-graphite-500 border-y border-clef-graphite-500">
      {#each setlists as setlist (setlist.id)}
        <li class="flex items-center gap-3 py-3">
          <a href="/setlists/{setlist.id}" class="min-w-0 flex-1 group">
            <span class="block truncate font-medium group-hover:text-clef-claret">{setlist.name}</span>
            <span class="block text-xs text-clef-stone-300/70">
              {setlist.item_count}
              {setlist.item_count === 1 ? 'piece' : 'pieces'} · {setlist.owner_username}{setlist.shared
                ? ' · shared'
                : ''}{setlist.id in offline.manifest.setlists ? ' · saved on this device' : ''} · {updated(
                setlist.updated_at
              )}
            </span>
          </a>
          {#if setlist.item_count > 0}
            <a
              href="/setlists/{setlist.id}/play"
              class="shrink-0 px-3 py-1.5 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret"
            >
              Play
            </a>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
</div>
