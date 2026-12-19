<script lang="ts">
  // Restoring a backup into an empty install (openclef#45), from the setup
  // wizard or Settings. Choosing a file checks it first (nothing changes);
  // only then does Restore appear.
  import { uploadRestore } from '$lib/api';
  import { filesLine, missingUploads, restoreError, type RestoreCheck } from '$lib/operations/restore';

  let {
    endpoint,
    onRestored
  }: {
    endpoint: '/api/v1/setup/restore' | '/api/v1/admin/restore';
    onRestored: () => void;
  } = $props();

  let file = $state<File | null>(null);
  let check = $state<RestoreCheck | null>(null);
  let stage = $state<'idle' | 'checking' | 'checked' | 'restoring' | 'done'>('idle');
  let progress = $state(0);
  let error = $state<string | null>(null);

  const lost = $derived(check ? missingUploads(check) : []);
  const made = $derived(
    check?.created_at
      ? new Date(check.created_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
      : ''
  );

  async function choose(chosen: File | undefined) {
    file = chosen ?? null;
    check = null;
    error = null;
    if (!file) return;
    stage = 'checking';
    try {
      check = await uploadRestore<RestoreCheck>(endpoint, file, {
        dryRun: true,
        onProgress: (fraction) => (progress = fraction)
      });
      stage = 'checked';
    } catch (e) {
      error = restoreError(e);
      stage = 'idle';
    }
  }

  async function restore() {
    if (!file) return;
    stage = 'restoring';
    error = null;
    try {
      await uploadRestore<RestoreCheck>(endpoint, file, { dryRun: false });
      stage = 'done';
      onRestored();
    } catch (e) {
      error = restoreError(e);
      stage = 'checked';
    }
  }
</script>

<div class="space-y-3 text-sm" data-testid="restore-backup">
  {#if stage === 'done'}
    <p class="text-clef-gold" role="status" data-testid="restore-done">
      Restored. Sign in with an account from the backup.
      <a href="/login" data-sveltekit-reload class="ml-1 underline hover:text-clef-ivory">Sign in</a>
    </p>
  {:else}
    <label class="block">
      <span class="text-clef-stone-300">Backup archive (<code>.tar</code>)</span>
      <input
        type="file"
        accept=".tar,application/x-tar"
        disabled={stage === 'checking' || stage === 'restoring'}
        onchange={(e) => choose(e.currentTarget.files?.[0])}
        class="mt-1 block w-full text-sm file:mr-3 file:rounded file:border file:border-clef-graphite-500 file:bg-transparent file:px-3 file:py-1.5 file:text-clef-stone-100"
        data-testid="restore-file"
      />
    </label>

    {#if stage === 'checking'}
      <p class="text-clef-stone-300" role="status">Checking the backup… {Math.round(progress * 100)}%</p>
    {/if}

    {#if check && (stage === 'checked' || stage === 'restoring')}
      <div class="space-y-2 rounded border border-clef-graphite-500 p-3" data-testid="restore-check">
        <p>Backup from {made}{check.version ? `, OpenClef ${check.version}` : ''}.</p>
        <p class={check.files_found < check.files_total ? 'text-clef-claret' : 'text-clef-stone-300'}>
          {filesLine(check)}
        </p>
        {#if lost.length}
          <p class="text-xs text-clef-stone-300/70">
            {lost.length} piece file{lost.length === 1 ? '' : 's'} would open to nothing. Put a copy of OpenClef's storage
            from after this backup in place first, or restore anyway and upload those again.
          </p>
        {/if}
        <p class="text-xs text-clef-stone-300/70">
          The backup brings back the library, setlists, notes and accounts. The music files themselves come from
          OpenClef's storage. Passwords work only with the same <code>OPENCLEF_PEPPER</code> as before.
        </p>
        <button
          type="button"
          onclick={restore}
          disabled={stage === 'restoring'}
          class="px-3 py-1.5 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
          data-testid="restore-confirm"
        >
          {stage === 'restoring' ? 'Restoring…' : 'Restore this backup'}
        </button>
      </div>
    {/if}
  {/if}

  {#if error}<p class="text-clef-claret" role="alert" data-testid="restore-error">{error}</p>{/if}
</div>
