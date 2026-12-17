<script lang="ts">
  // Operations, for admins (openclef#45): backups, the database schema,
  // library totals, missing thumbnails, and recently deleted pieces.
  import { onDestroy, onMount } from 'svelte';
  import { ApiError, api } from '$lib/api';
  import RestoreBackup from './RestoreBackup.svelte';
  import {
    daysLeft,
    failedSinceLastGood,
    formatSize,
    nextBackup,
    type DeletedPieceList,
    type Operations
  } from '$lib/operations/operations';

  let ops = $state<Operations | null>(null);
  let deleted = $state<DeletedPieceList | null>(null);
  let error = $state<string | null>(null);
  let notice = $state<string | null>(null);
  let busy = $state(false);
  let poll: ReturnType<typeof setTimeout> | undefined;

  const failed = $derived(ops ? failedSinceLastGood(ops.backups.recent, ops.backups.last_ok) : null);
  const missing = $derived(ops ? ops.totals.missing_thumbnails + ops.totals.missing_viewing_copies : 0);

  const when = (iso: string) =>
    new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });

  onMount(load);
  onDestroy(() => clearTimeout(poll));

  async function load() {
    try {
      [ops, deleted] = await Promise.all([
        api.get<Operations>('/api/v1/admin/operations'),
        api.get<DeletedPieceList>('/api/v1/admin/deleted-pieces')
      ]);
    } catch {
      error = "Couldn't load operations.";
    }
  }

  async function backUpNow() {
    busy = true;
    notice = error = null;
    const before = ops?.backups.recent[0]?.id;
    try {
      await api.post('/api/v1/admin/operations/backup');
      notice = 'Asked the worker for a backup. It shows here once written.';
      // Look again a few times until a new run appears.
      let tries = 0;
      const check = async () => {
        await load();
        if (ops?.backups.recent[0]?.id !== before || ++tries >= 12) {
          if (ops?.backups.recent[0]?.id !== before) notice = null;
          return;
        }
        poll = setTimeout(check, 5000);
      };
      poll = setTimeout(check, 3000);
    } catch (e) {
      error = e instanceof ApiError && e.status === 503 ? "The worker can't be reached." : "Couldn't ask for a backup.";
    } finally {
      busy = false;
    }
  }

  async function fixMissing() {
    busy = true;
    notice = error = null;
    try {
      const queued = await api.post<{ thumbnails: number; viewing_copies: number }>(
        '/api/v1/admin/operations/fix-missing'
      );
      notice = `Queued ${queued.thumbnails} thumbnail${queued.thumbnails === 1 ? '' : 's'} and ${queued.viewing_copies} viewing cop${queued.viewing_copies === 1 ? 'y' : 'ies'}.`;
    } catch {
      error = "Couldn't queue them.";
    } finally {
      busy = false;
    }
  }

  async function restore(id: string, title: string) {
    busy = true;
    notice = error = null;
    try {
      const result = await api.post<{ setlist_entries: number }>(`/api/v1/admin/deleted-pieces/${id}/restore`);
      const entries = result.setlist_entries;
      notice = `Restored ${title}${entries ? `, and its place on ${entries} setlist${entries === 1 ? '' : 's'}` : ''}.`;
      await load();
    } catch {
      error = `Couldn't restore ${title}.`;
    } finally {
      busy = false;
    }
  }
</script>

<section class="space-y-5 border-t border-clef-graphite-500 pt-6" aria-labelledby="ops-heading">
  <h2 id="ops-heading" class="text-sm font-medium text-clef-ivory">Operations</h2>

  {#if ops}
    <div class="space-y-2" data-testid="backups">
      <h3 class="text-xs uppercase tracking-wide text-clef-stone-300/70">Backups</h3>
      {#if failed}
        <p class="text-sm text-clef-claret" role="alert" data-testid="backup-failed">
          The last backup failed ({when(failed.started_at)}): {failed.error ?? 'unknown error'}
        </p>
      {/if}
      {#if ops.backups.last_ok}
        <p class="text-sm" data-testid="last-backup">
          Last backup {when(ops.backups.last_ok.started_at)}
          <span class="text-clef-stone-300/70">
            · {formatSize(ops.backups.last_ok.size_bytes ?? 0)} · {ops.backups.last_ok.files ?? 0} files listed
          </span>
        </p>
      {:else}
        <p class="text-sm">No backup yet.</p>
      {/if}
      <p class="text-xs text-clef-stone-300/70">{nextBackup(ops.backups)}</p>
      <button
        type="button"
        onclick={backUpNow}
        disabled={busy}
        class="px-3 py-1.5 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret disabled:opacity-50"
      >
        Back up now
      </button>
      <p class="text-xs text-clef-stone-300/70">
        Each backup holds the database and a list of the stored files, kept {ops.backups.retention_days} days
        under <code>backups/</code> in OpenClef's storage. Back up that storage too: a download holds the
        library, setlists, notes and accounts, not the music files.
        <a href="/docs/guides/backups" class="underline hover:text-clef-ivory">How to restore</a>
      </p>
      {#if ops.backups.recent.length}
        <details class="text-xs">
          <summary class="cursor-pointer text-clef-stone-300/70 hover:text-clef-ivory">Recent backups</summary>
          <ul class="mt-2 space-y-1">
            {#each ops.backups.recent as run (run.id)}
              <li class="flex flex-wrap gap-x-2">
                <span>{when(run.started_at)}</span>
                <span class={run.status === 'failed' ? 'text-clef-claret' : 'text-clef-stone-300/70'}>
                  {run.status === 'ok' ? formatSize(run.size_bytes ?? 0) : run.status}
                </span>
                {#if run.reason === 'requested'}<span class="text-clef-stone-300/70">asked for</span>{/if}
                {#if run.status === 'ok' && run.storage_key}
                  <a
                    href="/api/v1/admin/operations/backups/{run.id}/download"
                    download
                    class="underline text-clef-stone-300 hover:text-clef-ivory"
                    data-testid="backup-download">Download</a
                  >
                {/if}
              </li>
            {/each}
          </ul>
        </details>
      {/if}
    </div>

    {#if ops.restore_available}
      <div class="space-y-2" data-testid="restore-section">
        <h3 class="text-xs uppercase tracking-wide text-clef-stone-300/70">Restore a backup</h3>
        <p class="text-xs text-clef-stone-300/70">
          This install has no music and no other accounts yet, so it can be filled from a backup. Your account here
          is replaced by the backup's accounts. Once anything is added, this goes away.
        </p>
        <RestoreBackup endpoint="/api/v1/admin/restore" onRestored={() => {}} />
      </div>
    {/if}

    <div class="space-y-1" data-testid="library-totals">
      <h3 class="text-xs uppercase tracking-wide text-clef-stone-300/70">Library</h3>
      <p class="text-sm">
        {ops.totals.pieces} piece{ops.totals.pieces === 1 ? '' : 's'}, {ops.totals.parts} part{ops.totals.parts === 1 ? '' : 's'},
        {formatSize(ops.totals.stored_bytes)} stored
      </p>
      <p class="text-xs text-clef-stone-300/70">
        Version {ops.version} ·
        {#if ops.schema_status.up_to_date}
          database up to date
        {:else}
          <span class="text-clef-claret">database at {ops.schema_status.current ?? 'nothing'}, expected {ops.schema_status.expected}</span>
        {/if}
      </p>
      {#if missing}
        <p class="text-sm" data-testid="missing">
          {ops.totals.missing_thumbnails} without a thumbnail, {ops.totals.missing_viewing_copies} waiting for a viewing copy.
          <button
            type="button"
            onclick={fixMissing}
            disabled={busy}
            class="ml-1 underline hover:text-clef-ivory disabled:opacity-50"
          >
            Queue them again
          </button>
        </p>
      {/if}
    </div>
  {/if}

  {#if deleted}
    <div class="space-y-2" data-testid="deleted-pieces">
      <h3 class="text-xs uppercase tracking-wide text-clef-stone-300/70">Recently deleted</h3>
      {#if deleted.items.length}
        <ul class="divide-y divide-clef-graphite-500 rounded border border-clef-graphite-500">
          {#each deleted.items as piece (piece.id)}
            {@const left = daysLeft(piece.purge_after, new Date())}
            <li class="flex items-center justify-between gap-3 px-3 py-2 text-sm" data-testid="deleted-piece">
              <span class="min-w-0">
                <span class="block truncate">{piece.title}</span>
                <span class="block text-xs text-clef-stone-300/70">
                  {[
                    ...piece.composer.slice(0, 1),
                    `deleted${piece.deleted_by_username ? ` by ${piece.deleted_by_username}` : ''} ${day(piece.deleted_at)}`,
                    `erased ${left === 0 ? 'soon' : `in ${left} day${left === 1 ? '' : 's'}`}`
                  ].join(' · ')}
                </span>
              </span>
              <button
                type="button"
                onclick={() => restore(piece.id, piece.title)}
                disabled={busy}
                class="px-2 py-1 rounded border border-clef-graphite-500 text-sm hover:border-clef-claret disabled:opacity-50"
              >
                Restore
              </button>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="text-sm text-clef-stone-300/70">Nothing deleted in the last {deleted.retention_days} days.</p>
      {/if}
      <p class="text-xs text-clef-stone-300/70">
        A deleted piece stays here {deleted.retention_days} days with its parts, notes and setlist places,
        then it is erased.
      </p>
    </div>
  {/if}

  {#if notice}<p class="text-sm text-clef-gold" role="status">{notice}</p>{/if}
  {#if error}<p class="text-sm text-clef-claret">{error}</p>{/if}
</section>
