<script lang="ts">
  // The bar at the bottom while a track plays (openclef#95). Layout level,
  // so a quick listen from the library keeps going while you browse. The
  // filled score viewer (z-50) covers it; the music keeps playing.
  import Icon from '$lib/components/Icon.svelte';
  import { player, seek, setSpeed, stopListening, toggle } from '$lib/tracks/player.svelte';
  import { SPEEDS, clock, speedLabel } from '$lib/tracks/tracks';
  import { undoNotice } from '$lib/recovery/undo.svelte';

  const now = $derived(player.now);
  // Make room for the Undo notice, which uses the same strip of screen.
  const raised = $derived(!!undoNotice.offer);
</script>

{#if now}
  <div
    class="fixed inset-x-0 z-40 flex justify-center px-3 pointer-events-none transition-[bottom] {raised ? 'bottom-20' : 'bottom-3'}"
    data-testid="mini-player"
  >
    <div
      class="pointer-events-auto flex w-full max-w-2xl items-center gap-2 rounded-lg border border-clef-graphite-500 bg-clef-graphite-700/95 px-2 py-1.5 text-sm text-clef-ivory shadow-lg backdrop-blur"
      role="region"
      aria-label="Track player"
    >
      <button
        type="button"
        onclick={() => toggle()}
        aria-label={player.playing ? 'Pause' : 'Play'}
        class="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-clef-claret text-clef-ivory hover:bg-clef-claret/90"
        data-testid="mini-player-toggle"
      >
        <Icon name={player.playing ? 'pause' : 'play'} class="h-5 w-5" />
      </button>
      <div class="min-w-0 flex-1">
        <a href="/arrangements/{now.arrangementId}" class="block truncate font-medium hover:underline">
          {now.piece}{#if now.label}<span class="text-clef-stone-300/80">{` · ${now.label}`}</span>{/if}
        </a>
        {#if player.error}
          <p class="truncate text-xs text-clef-claret" role="alert">{player.error}</p>
        {:else}
          <div class="flex items-center gap-2 text-xs text-clef-stone-300/80">
            <span class="w-10 shrink-0 tabular-nums">{clock(player.position)}</span>
            <input
              type="range"
              min="0"
              max={player.duration || 0}
              step="0.1"
              value={player.position}
              disabled={!player.duration}
              oninput={(e) => seek(Number((e.currentTarget as HTMLInputElement).value))}
              aria-label="Position"
              class="h-1 min-w-0 flex-1 accent-clef-claret"
            />
            <span class="w-10 shrink-0 text-right tabular-nums">
              {player.loading && !player.duration ? '…' : clock(player.duration)}
            </span>
          </div>
        {/if}
      </div>
      <label class="shrink-0">
        <span class="sr-only">Speed</span>
        <select
          value={player.speed}
          onchange={(e) => setSpeed(Number((e.currentTarget as HTMLSelectElement).value))}
          class="h-9 rounded border border-clef-graphite-500 bg-clef-charcoal px-1 text-xs"
          title="Speed (the pitch stays the same)"
          data-testid="mini-player-speed"
        >
          {#each SPEEDS as rate (rate)}<option value={rate}>{speedLabel(rate)}</option>{/each}
        </select>
      </label>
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
{/if}
