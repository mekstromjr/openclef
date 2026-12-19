<script lang="ts">
  // A piece's practice tracks (openclef#95): play, rename, pin to a part,
  // download, remove (to Recently deleted), and add. Any member may.
  import { ApiError, api, uploadTrack, type ArrangementDetail, type Track } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import { offerUndo } from '$lib/recovery/undo.svelte';
  import { measureDuration } from '$lib/tracks/measure';
  import { isLoaded, listen, player, stopListening } from '$lib/tracks/player.svelte';
  import { TRACK_ACCEPT, listening, pinnedTo, trackFileUrl, trackLength, trackUploadError } from '$lib/tracks/tracks';

  let {
    arrangement,
    onChanged,
    onClose
  }: { arrangement: ArrangementDetail; onChanged: () => Promise<void>; onClose: () => void } = $props();

  const tracks = $derived(arrangement.tracks ?? []);

  // Adding
  let file = $state<File | null>(null);
  let label = $state('');
  let partId = $state('');
  let progress = $state(0);
  let busy = $state(false);
  let error = $state<string | null>(null);
  let input = $state<HTMLInputElement | null>(null);

  // Renaming one track at a time
  let renaming = $state<string | null>(null);
  let newLabel = $state('');

  function play(track: Track) {
    void listen(listening(track, arrangement));
  }

  async function add(event: SubmitEvent) {
    event.preventDefault();
    if (!file) return;
    busy = true;
    error = null;
    try {
      const midi = /\.midi?$/i.test(file.name);
      const durationMs = midi ? null : await measureDuration(file);
      await uploadTrack(arrangement.id, file, {
        label,
        partId: partId || null,
        durationMs,
        onProgress: (fraction) => (progress = fraction)
      });
      file = null;
      label = partId = '';
      progress = 0;
      if (input) input.value = '';
      await onChanged();
    } catch (e) {
      error = trackUploadError(e);
    } finally {
      busy = false;
    }
  }

  async function patch(track: Track, body: { label?: string; part_id?: string | null }) {
    error = null;
    try {
      await api.patch(`/api/v1/tracks/${track.id}`, body);
      await onChanged();
    } catch (e) {
      error =
        e instanceof ApiError && e.detail === 'part_not_found'
          ? 'That part was removed. Pick another, or the whole piece.'
          : 'Saving the track failed. Try again.';
      await onChanged();
    }
  }

  async function saveLabel(track: Track) {
    const value = newLabel.trim();
    renaming = null;
    if (value && value !== track.label) await patch(track, { label: value });
  }

  async function remove(track: Track) {
    if (!confirm(`Remove the track "${track.label}"? Anyone can restore it from Recently deleted.`)) return;
    error = null;
    try {
      await api.delete(`/api/v1/tracks/${track.id}`);
      if (isLoaded(track.id)) stopListening();
      const pieceId = arrangement.id;
      offerUndo('track', track.id, track.label, async () => {
        if (arrangement.id === pieceId) await onChanged();
      });
      await onChanged();
    } catch {
      error = 'Removing the track failed. Try again.';
    }
  }
</script>

<div
  class="max-w-3xl space-y-3 rounded border border-clef-graphite-500 bg-clef-graphite-700/40 p-3 text-sm"
  data-testid="tracks-panel"
>
  <div class="flex items-center justify-between gap-2">
    <h2 class="font-serif text-lg">Practice tracks</h2>
    <button type="button" onclick={onClose} class="min-h-11 px-2 text-clef-stone-300 hover:text-clef-ivory">
      Close
    </button>
  </div>

  {#if tracks.length}
    <ul class="divide-y divide-clef-graphite-500/60">
      {#each tracks as track (track.id)}
        {const sounding = $derived(isLoaded(track.id) && player.playing)}
        <li class="flex flex-wrap items-center gap-x-3 gap-y-1 py-2" data-testid="track-row">
          <button
            type="button"
            onclick={() => play(track)}
            aria-label={sounding ? `Pause ${track.label}` : `Play ${track.label}`}
            class="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-clef-graphite-500 hover:border-clef-claret"
          >
            <Icon name={sounding ? 'pause' : 'play'} />
          </button>
          <div class="min-w-0 flex-1">
            {#if renaming === track.id}
              <form
                onsubmit={(e) => {
                  e.preventDefault();
                  void saveLabel(track);
                }}
                class="flex gap-2"
              >
                <!-- svelte-ignore a11y_autofocus -->
                <input bind:value={newLabel} maxlength="200" aria-label="Track name" class="oc-field" autofocus />
                <button type="submit" class="px-2 text-clef-claret">Save</button>
                <button type="button" onclick={() => (renaming = null)} class="px-2 text-clef-stone-300">Cancel</button>
              </form>
            {:else}
              <p class="truncate">{track.label}</p>
              <p class="text-xs text-clef-stone-300/70">
                {[
                  track.format.toUpperCase(),
                  trackLength(track),
                  pinnedTo(track, arrangement.parts) ? `for ${pinnedTo(track, arrangement.parts)}` : ''
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
            {/if}
          </div>
          <label class="shrink-0">
            <span class="sr-only">Part for {track.label}</span>
            <select
              value={track.part_id ?? ''}
              onchange={(e) => patch(track, { part_id: (e.currentTarget as HTMLSelectElement).value || null })}
              class="h-9 rounded border border-clef-graphite-500 bg-clef-charcoal px-1 text-xs"
            >
              <option value="">Whole piece</option>
              {#each arrangement.parts as part (part.id)}<option value={part.id}>{part.label}</option>{/each}
            </select>
          </label>
          <span class="flex shrink-0 items-center">
            <button
              type="button"
              onclick={() => {
                renaming = track.id;
                newLabel = track.label;
              }}
              class="min-h-11 px-2 text-clef-stone-300 hover:text-clef-ivory"
            >
              Rename
            </button>
            <a
              href={trackFileUrl(track.id, true)}
              aria-label="Download {track.label}"
              title="Download"
              class="flex min-h-11 items-center px-2 text-clef-stone-300 hover:text-clef-ivory"
            >
              <Icon name="download" />
            </a>
            <button
              type="button"
              onclick={() => remove(track)}
              aria-label="Remove {track.label}"
              class="min-h-11 px-2 text-clef-stone-300/70 hover:text-clef-claret"
            >
              ✕
            </button>
          </span>
        </li>
      {/each}
    </ul>
  {:else}
    <p class="text-clef-stone-300/70">No tracks yet. Add a recording or a MIDI file to practise with.</p>
  {/if}

  <form onsubmit={add} class="grid gap-3 border-t border-clef-graphite-500/60 pt-3 sm:grid-cols-6">
    <label class="sm:col-span-6">
      <span class="text-clef-stone-300">Audio or MIDI file</span>
      <input
        bind:this={input}
        type="file"
        accept={TRACK_ACCEPT}
        required
        disabled={busy}
        onchange={(e) => (file = (e.currentTarget as HTMLInputElement).files?.[0] ?? null)}
        class="oc-field"
        data-testid="track-file"
      />
      <span class="text-xs text-clef-stone-300/70">MP3, M4A, Ogg, WAV, FLAC or MIDI.</span>
    </label>
    <label class="sm:col-span-3">
      <span class="text-clef-stone-300">Name</span>
      <input
        bind:value={label}
        maxlength="200"
        placeholder="Defaults to the file name"
        disabled={busy}
        class="oc-field"
      />
    </label>
    <label class="sm:col-span-3">
      <span class="text-clef-stone-300">For</span>
      <select bind:value={partId} disabled={busy} class="oc-field">
        <option value="">The whole piece</option>
        {#each arrangement.parts as part (part.id)}<option value={part.id}>{part.label}</option>{/each}
      </select>
    </label>
    {#if busy}
      <div class="sm:col-span-6 h-1 rounded bg-clef-graphite-700 overflow-hidden">
        <div class="h-full bg-clef-claret transition-[width]" style="width: {progress * 100}%"></div>
      </div>
    {/if}
    {#if error}<p class="sm:col-span-6 text-clef-claret" role="alert">{error}</p>{/if}
    <div class="sm:col-span-6 flex justify-end">
      <button
        type="submit"
        disabled={busy || !file}
        class="px-4 py-2 rounded bg-clef-claret text-clef-ivory font-medium hover:bg-clef-claret/90 disabled:opacity-50"
      >
        {busy ? 'Uploading…' : 'Add track'}
      </button>
    </div>
  </form>
</div>
