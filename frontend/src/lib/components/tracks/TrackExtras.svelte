<script lang="ts">
  // Practice controls for the track playing now (openclef#95): the A-B loop,
  // and for MIDI each voice's mute and solo. Shown under the mini player and
  // in the viewer's Tools panel; both work on the one player.
  import { looping } from '$lib/tracks/loop';
  import { clearLoop, markLoop, muteVoice, player, resetVoices, soloVoice } from '$lib/tracks/player.svelte';
  import { clock } from '$lib/tracks/tracks';
  import { audible } from '$lib/tracks/voices';

  const loop = $derived(player.loop);
  const changed = $derived(player.mix.muted.length > 0 || player.mix.solo.length > 0);
  const toggleClass = (on: boolean) =>
    `min-h-9 rounded border px-2 text-xs ${on ? 'border-clef-claret bg-clef-claret/20 text-clef-ivory' : 'border-clef-graphite-500 text-clef-stone-300 hover:text-clef-ivory'}`;
</script>

<div class="space-y-2 text-sm" data-testid="track-extras">
  <div class="flex flex-wrap items-center gap-1.5" role="group" aria-label="Loop">
    <span class="mr-1 text-xs text-clef-stone-300">Loop</span>
    <button
      type="button"
      onclick={() => markLoop('a')}
      class={toggleClass(loop.a !== null)}
      disabled={!player.duration}
      data-testid="loop-a"
    >
      {loop.a === null ? 'Set A' : `A ${clock(loop.a)}`}
    </button>
    <button
      type="button"
      onclick={() => markLoop('b')}
      class={toggleClass(loop.b !== null)}
      disabled={!player.duration}
      data-testid="loop-b"
    >
      {loop.b === null ? 'Set B' : `B ${clock(loop.b)}`}
    </button>
    {#if loop.a !== null || loop.b !== null}
      <button
        type="button"
        onclick={clearLoop}
        class="min-h-9 px-2 text-xs text-clef-stone-300 hover:text-clef-ivory"
        data-testid="loop-clear"
      >
        Clear
      </button>
    {/if}
    <span class="sr-only" aria-live="polite">
      {looping(loop) ? `Looping ${clock(loop.a)} to ${clock(loop.b)}` : ''}
    </span>
  </div>

  {#if player.voices.length}
    <div role="group" aria-label="Voices">
      <div class="flex items-center justify-between">
        <span class="text-xs text-clef-stone-300">Voices</span>
        {#if changed}
          <button
            type="button"
            onclick={resetVoices}
            class="min-h-9 px-2 text-xs text-clef-stone-300 hover:text-clef-ivory"
            data-testid="voices-reset"
          >
            All on
          </button>
        {/if}
      </div>
      <ul class="max-h-48 space-y-1 overflow-y-auto pr-1" data-testid="voices">
        {#each player.voices as voice (voice.channel)}
          {const muted = $derived(player.mix.muted.includes(voice.channel))}
          {const solo = $derived(player.mix.solo.includes(voice.channel))}
          <li class="flex items-center gap-1.5" data-testid="voice">
            <span
              class="min-w-0 flex-1 truncate {audible(voice.channel, player.mix)
                ? ''
                : 'text-clef-stone-300/50 line-through'}"
            >
              {voice.name}
            </span>
            <button
              type="button"
              onclick={() => soloVoice(voice.channel)}
              aria-pressed={solo}
              aria-label={`Solo ${voice.name}`}
              class={toggleClass(solo)}
            >
              Solo
            </button>
            <button
              type="button"
              onclick={() => muteVoice(voice.channel)}
              aria-pressed={muted}
              aria-label={`Mute ${voice.name}`}
              class={toggleClass(muted)}
            >
              Mute
            </button>
          </li>
        {/each}
      </ul>
    </div>
  {/if}
</div>
