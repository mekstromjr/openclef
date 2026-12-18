<script lang="ts">
  // Play/pause, position and speed for the track playing now (openclef#95),
  // shared by the mini player and the viewer's Tools panel.
  import Icon from '$lib/components/Icon.svelte';
  import { player, seek, setSpeed, toggle } from '$lib/tracks/player.svelte';
  import { SPEEDS, clock, speedLabel } from '$lib/tracks/tracks';
  import type { Snippet } from 'svelte';

  /**
   * `title`: what's playing, above the position bar.
   * `pedalSafe` (over a score): the position bar and speed give up focus
   * once used. The viewer leaves keys to a focused input, so a page-turn
   * pedal (arrows, PageDown) would otherwise seek or change the speed
   * instead of turning the page.
   */
  let { title, pedalSafe = false }: { title?: Snippet; pedalSafe?: boolean } = $props();

  function letGo(event: Event) {
    if (pedalSafe) (event.currentTarget as HTMLElement).blur();
  }
</script>

<div class="flex w-full items-center gap-2">
  <button
    type="button"
    onclick={() => toggle()}
    aria-label={player.playing ? 'Pause' : 'Play'}
    class="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-clef-claret text-clef-ivory hover:bg-clef-claret/90"
    data-testid="player-toggle"
  >
    <Icon name={player.playing ? 'pause' : 'play'} class="h-5 w-5" />
  </button>
  <div class="min-w-0 flex-1">
    {#if title}{@render title()}{/if}
    {#if player.error}
      <p class="truncate text-xs text-clef-claret" role="alert">{player.error}</p>
    {:else if player.note}
      <p class="truncate text-xs text-clef-stone-300/80" role="status">{player.note}</p>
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
          onchange={letGo}
          onpointerup={letGo}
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
      onchange={(e) => {
        setSpeed(Number((e.currentTarget as HTMLSelectElement).value));
        letGo(e);
      }}
      class="h-9 rounded border border-clef-graphite-500 bg-clef-charcoal px-1 text-xs"
      title="Speed (the pitch stays the same)"
      data-testid="player-speed"
    >
      {#each SPEEDS as rate (rate)}<option value={rate}>{speedLabel(rate)}</option>{/each}
    </select>
  </label>
</div>
