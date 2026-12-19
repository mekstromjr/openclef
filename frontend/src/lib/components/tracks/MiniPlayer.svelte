<script lang="ts">
  // The bar at the bottom while a track plays (openclef#95). Layout level,
  // so a quick listen from the library keeps going while you browse. The
  // filled score viewer (z-50) covers it; the music keeps playing, and the
  // viewer's Tools panel has the same controls. "Practice" opens the loop
  // and, for MIDI, the voices.
  import Icon from '$lib/components/Icon.svelte';
  import TrackExtras from './TrackExtras.svelte';
  import TrackTransport from './TrackTransport.svelte';
  import { looping } from '$lib/tracks/loop';
  import { dock, player, stopListening } from '$lib/tracks/player.svelte';
  import { undoNotice } from '$lib/recovery/undo.svelte';

  const now = $derived(player.now);
  // Make room for the Undo notice, which uses the same strip of screen.
  const raised = $derived(!!undoNotice.offer);
  let practice = $state(false);
  const busy = $derived(looping(player.loop) || player.mix.muted.length > 0 || player.mix.solo.length > 0);
</script>

{#if now && !dock.count}
  <div
    class="fixed inset-x-0 z-40 flex justify-center px-3 pointer-events-none transition-[bottom] {raised
      ? 'bottom-20'
      : 'bottom-3'}"
    data-testid="mini-player"
  >
    <div
      class="pointer-events-auto w-full max-w-2xl rounded-lg border border-clef-graphite-500 bg-clef-graphite-700/95 px-2 py-1.5 text-sm text-clef-ivory shadow-lg backdrop-blur"
      role="region"
      aria-label="Track player"
    >
      {#if practice}
        <div class="border-b border-clef-graphite-500 px-1 pb-2 mb-1.5">
          <TrackExtras />
        </div>
      {/if}
      <div class="flex items-center gap-2">
        <TrackTransport>
          {#snippet title()}
            <a href="/arrangements/{now.arrangementId}" class="block truncate font-medium hover:underline">
              {now.piece}{#if now.label}<span class="text-clef-stone-300/80">{` · ${now.label}`}</span>{/if}
            </a>
          {/snippet}
        </TrackTransport>
        <button
          type="button"
          onclick={() => (practice = !practice)}
          aria-expanded={practice}
          class="h-9 shrink-0 rounded border px-2 text-xs {practice || busy
            ? 'border-clef-claret text-clef-ivory'
            : 'border-clef-graphite-500 text-clef-stone-300 hover:text-clef-ivory'}"
          title="Loop a passage{player.voices.length ? ', mute or solo voices' : ''}"
          data-testid="mini-player-practice"
        >
          Practice
        </button>
        <button
          type="button"
          onclick={stopListening}
          aria-label="Stop and close"
          class="flex h-11 w-9 shrink-0 items-center justify-center text-clef-stone-300 hover:text-clef-ivory"
        >
          <Icon name="close" />
        </button>
      </div>
    </div>
  </div>
{/if}
