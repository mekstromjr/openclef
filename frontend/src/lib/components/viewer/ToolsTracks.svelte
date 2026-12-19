<script lang="ts">
  // The Tools panel's Tracks tab (openclef#95): the piece's practice tracks
  // beside the score, tracks for the part on screen first, with the player's
  // controls. Drawn inside the viewer, so it works in fullscreen, where the
  // mini player can't be seen. Turning pages doesn't stop the music.
  import { untrack } from 'svelte';
  import { api, type ArrangementDetail, type Track } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import TrackExtras from '$lib/components/tracks/TrackExtras.svelte';
  import TrackTransport from '$lib/components/tracks/TrackTransport.svelte';
  import { dock, isLoaded, listen, player } from '$lib/tracks/player.svelte';
  import { forPart, listening, pinnedTo, trackLength } from '$lib/tracks/tracks';

  let { piece, partId }: { piece: { id: string; title: string }; partId: string | null } = $props();

  let tracks = $state<Track[] | null>(null);
  let parts = $state<ArrangementDetail['parts']>([]);
  let failed = $state(false);

  $effect(() => {
    const id = piece.id;
    let current = true;
    tracks = null;
    failed = false;
    api
      .get<ArrangementDetail>(`/api/v1/arrangements/${id}`)
      .then((detail) => {
        if (!current) return;
        tracks = detail.tracks ?? [];
        parts = detail.parts;
      })
      .catch(() => {
        if (current) failed = true;
      });
    return () => {
      current = false;
    };
  });

  // This tab has the player's controls: the mini player steps aside.
  // (untrack: the effect would otherwise depend on the count it changes.)
  $effect(() => {
    untrack(() => dock.count++);
    return () => untrack(() => dock.count--);
  });

  const ordered = $derived(tracks ? forPart(tracks, partId) : []);
  const fromHere = $derived(player.now?.arrangementId === piece.id);
</script>

<div class="space-y-3" data-testid="tools-tracks">
  {#if failed}
    <p class="text-xs text-clef-stone-300">Tracks need a connection to the server.</p>
  {:else if tracks === null}
    <p class="text-xs text-clef-stone-300">Loading tracks…</p>
  {:else if !ordered.length}
    <p class="text-xs text-clef-stone-300">
      This piece has no practice tracks. Add them from the piece's page, under Tracks.
    </p>
  {:else}
    <ul class="max-h-40 space-y-1 overflow-y-auto pr-1">
      {#each ordered as track (track.id)}
        {const sounding = $derived(isLoaded(track.id) && player.playing)}
        {const part = $derived(pinnedTo(track, parts))}
        <li>
          <button
            type="button"
            onclick={() => listen(listening(track, piece))}
            aria-label={sounding ? `Pause ${track.label}` : `Play ${track.label}`}
            class="flex min-h-11 w-full items-center gap-2 rounded px-2 text-left hover:bg-clef-graphite-700 {isLoaded(
              track.id
            )
              ? 'bg-clef-graphite-700'
              : ''}"
            data-testid="tools-track"
          >
            <Icon name={sounding ? 'pause' : 'play'} class="h-4 w-4 shrink-0" />
            <span class="min-w-0 flex-1 truncate">
              {track.label}{#if part}<span class="text-clef-stone-300/70">{` · ${part}`}</span>{/if}
            </span>
            <span class="shrink-0 text-xs text-clef-stone-300/70">
              {track.format === 'midi' ? 'MIDI' : trackLength(track)}
            </span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}

  {#if player.now}
    <div class="space-y-2 border-t border-clef-graphite-500 pt-2">
      {#if !fromHere}
        <p class="truncate text-xs text-clef-stone-300">
          Playing: {player.now.piece}{player.now.label ? ` · ${player.now.label}` : ''}
        </p>
      {/if}
      <TrackTransport pedalSafe />
      <TrackExtras />
    </div>
  {/if}
</div>
