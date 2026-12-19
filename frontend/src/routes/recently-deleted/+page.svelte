<script lang="ts">
  // Recently deleted (openclef#45): pieces, parts and tracks for everyone,
  // since the library is shared, and your own setlists. Each waits here until the
  // worker erases it.
  import { onMount } from 'svelte';
  import { ApiError, api } from '$lib/api';
  import { authState } from '$lib/stores/auth.svelte';
  import {
    deletedBy,
    erasedIn,
    isEmpty,
    pieceComesWith,
    restoreError,
    restoreUrl,
    restoredMessage,
    type Kind,
    type RecentlyDeleted
  } from '$lib/recovery/recently-deleted';

  let list = $state<RecentlyDeleted | null>(null);
  let error = $state<string | null>(null);
  let notice = $state<{ text: string; href: string | null } | null>(null);
  let busy = $state<string | null>(null);
  const now = $derived(new Date());

  const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });

  onMount(load);

  async function load() {
    try {
      list = await api.get<RecentlyDeleted>('/api/v1/recently-deleted');
      error = null;
    } catch {
      error = authState.offline
        ? 'Recently deleted needs the server, which can’t be reached.'
        : 'Couldn’t load Recently deleted.';
    }
  }

  async function restore(kind: Kind, id: string, name: string, href: string) {
    busy = id;
    notice = null;
    try {
      const result = await api.post<{ setlist_entries: number }>(restoreUrl(kind, id));
      notice = { text: restoredMessage(kind, name, result.setlist_entries), href };
      await load();
    } catch (e) {
      notice = {
        text: restoreError(e instanceof ApiError && typeof e.detail === 'string' ? e.detail : undefined, name),
        href: null
      };
      await load();
    } finally {
      busy = null;
    }
  }

  const button =
    'shrink-0 min-h-11 sm:min-h-0 px-3 py-1 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret disabled:opacity-50';
</script>

<svelte:head><title>Recently deleted · OpenClef</title></svelte:head>

<div class="max-w-3xl mx-auto px-4 sm:px-6 py-8 space-y-6">
  <div class="space-y-1">
    <h1 class="font-serif text-3xl">Recently deleted</h1>
    {#if list}
      <p class="text-sm text-clef-stone-300">
        Anything deleted waits here {list.retention_days} days, then it’s erased for good. Pieces, parts and tracks can be
        restored by anyone; setlists only by their owner.
      </p>
    {/if}
  </div>

  {#if notice}
    <p class="text-sm text-clef-ivory" role="status" data-testid="restore-notice">
      {notice.text}
      {#if notice.href}<a href={notice.href} class="ml-1 text-clef-claret hover:underline">Open it</a>{/if}
    </p>
  {/if}

  {#if error}
    <p class="text-sm text-clef-claret" role="alert">{error}</p>
  {:else if list && isEmpty(list)}
    <p class="text-sm text-clef-stone-300/70" data-testid="nothing-deleted">
      Nothing deleted in the last {list.retention_days} days.
    </p>
  {:else if list}
    {#if list.pieces.length}
      <section class="space-y-2" aria-labelledby="deleted-pieces">
        <h2 id="deleted-pieces" class="text-xs uppercase tracking-wide text-clef-stone-300/70">Pieces</h2>
        <ul class="divide-y divide-clef-graphite-500 border-y border-clef-graphite-500" data-testid="deleted-pieces">
          {#each list.pieces as piece (piece.id)}
            <li class="flex items-center justify-between gap-3 py-2 text-sm" data-testid="deleted-piece">
              <span class="min-w-0">
                <span class="block truncate">{piece.title}</span>
                <span class="block text-xs text-clef-stone-300/70">
                  {[
                    ...piece.composer.slice(0, 1),
                    pieceComesWith(piece),
                    `${deletedBy(piece.deleted_by_username)} ${day(piece.deleted_at)}`,
                    erasedIn(piece.purge_after, now)
                  ].join(' · ')}
                </span>
              </span>
              <button
                type="button"
                class={button}
                disabled={busy !== null}
                onclick={() => restore('piece', piece.id, piece.title, `/arrangements/${piece.id}`)}
              >
                Restore
              </button>
            </li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if list.parts.length}
      <section class="space-y-2" aria-labelledby="deleted-parts">
        <h2 id="deleted-parts" class="text-xs uppercase tracking-wide text-clef-stone-300/70">Parts</h2>
        <ul class="divide-y divide-clef-graphite-500 border-y border-clef-graphite-500" data-testid="deleted-parts">
          {#each list.parts as part (part.id)}
            <li class="flex items-center justify-between gap-3 py-2 text-sm" data-testid="deleted-part">
              <span class="min-w-0">
                <span class="block truncate">
                  {part.label} <span class="text-clef-stone-300">of</span>
                  <a href="/arrangements/{part.arrangement_id}" class="hover:underline">{part.arrangement_title}</a>
                </span>
                <span class="block text-xs text-clef-stone-300/70">
                  {[
                    `${part.page_count} page${part.page_count === 1 ? '' : 's'}`,
                    `${deletedBy(part.deleted_by_username)} ${day(part.deleted_at)}`,
                    erasedIn(part.purge_after, now)
                  ].join(' · ')}
                </span>
              </span>
              <button
                type="button"
                class={button}
                disabled={busy !== null}
                onclick={() => restore('part', part.id, part.label, `/arrangements/${part.arrangement_id}`)}
              >
                Restore
              </button>
            </li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if list.tracks?.length}
      <section class="space-y-2" aria-labelledby="deleted-tracks">
        <h2 id="deleted-tracks" class="text-xs uppercase tracking-wide text-clef-stone-300/70">Tracks</h2>
        <ul class="divide-y divide-clef-graphite-500 border-y border-clef-graphite-500" data-testid="deleted-tracks">
          {#each list.tracks as track (track.id)}
            <li class="flex items-center justify-between gap-3 py-2 text-sm" data-testid="deleted-track">
              <span class="min-w-0">
                <span class="block truncate">
                  {track.label} <span class="text-clef-stone-300">on</span>
                  <a href="/arrangements/{track.arrangement_id}" class="hover:underline">{track.arrangement_title}</a>
                </span>
                <span class="block text-xs text-clef-stone-300/70">
                  {[
                    track.format.toUpperCase(),
                    ...(track.part_label ? [`for ${track.part_label}`] : []),
                    `${deletedBy(track.deleted_by_username)} ${day(track.deleted_at)}`,
                    erasedIn(track.purge_after, now)
                  ].join(' · ')}
                </span>
              </span>
              <button
                type="button"
                class={button}
                disabled={busy !== null}
                onclick={() => restore('track', track.id, track.label, `/arrangements/${track.arrangement_id}`)}
              >
                Restore
              </button>
            </li>
          {/each}
        </ul>
      </section>
    {/if}

    {#if list.setlists.length}
      <section class="space-y-2" aria-labelledby="deleted-setlists">
        <h2 id="deleted-setlists" class="text-xs uppercase tracking-wide text-clef-stone-300/70">Your setlists</h2>
        <ul class="divide-y divide-clef-graphite-500 border-y border-clef-graphite-500" data-testid="deleted-setlists">
          {#each list.setlists as setlist (setlist.id)}
            <li class="flex items-center justify-between gap-3 py-2 text-sm" data-testid="deleted-setlist">
              <span class="min-w-0">
                <span class="block truncate">{setlist.name}</span>
                <span class="block text-xs text-clef-stone-300/70">
                  {[
                    `${setlist.item_count} ${setlist.item_count === 1 ? 'entry' : 'entries'}`,
                    `deleted ${day(setlist.deleted_at)}`,
                    erasedIn(setlist.purge_after, now)
                  ].join(' · ')}
                </span>
              </span>
              <button
                type="button"
                class={button}
                disabled={busy !== null}
                onclick={() => restore('setlist', setlist.id, setlist.name, `/setlists/${setlist.id}`)}
              >
                Restore
              </button>
            </li>
          {/each}
        </ul>
      </section>
    {/if}
  {/if}
</div>
