<script lang="ts">
  /**
   * Metronome, tuner and pitch pipe over the score (openclef#80-#82). A
   * panel docked in the score's bottom-right corner, drawn inside the
   * viewer so it stays in fullscreen. Closing it leaves the metronome
   * running; a small tempo badge then reopens it. The metronome's light
   * is a glow around the score's edge on each beat.
   *
   * Not a menu: page-turn keys and pedals still turn pages while a button
   * in here has focus, so a pedal doesn't press Stop.
   */
  import Icon from '$lib/components/Icon.svelte';
  import { BEATS_MAX, BEATS_MIN, TEMPO_MAX, TEMPO_MIN, type Mode } from '$lib/tools/metronome';
  import { A4_MAX, A4_MIN, midiOf, nearestNote, NOTE_NAMES } from '$lib/tools/pitch';
  import { tools, type Tab } from '$lib/tools/tools.svelte';
  import ToolsTracks from './ToolsTracks.svelte';

  let {
    open,
    onOpen,
    onClose,
    piece = null,
    partId = null
  }: {
    open: boolean;
    onOpen: () => void;
    onClose: () => void;
    /** The piece on screen, for its practice tracks (openclef#95). */
    piece?: { id: string; title: string } | null;
    partId?: string | null;
  } = $props();

  const TABS: { id: Tab; label: string }[] = [
    { id: 'metronome', label: 'Metronome' },
    { id: 'tuner', label: 'Tuner' },
    { id: 'pipe', label: 'Pitch pipe' },
    { id: 'tracks', label: 'Tracks' }
  ];
  const MODES: { id: Mode; label: string }[] = [
    { id: 'sound', label: 'Sound' },
    { id: 'light', label: 'Light' },
    { id: 'both', label: 'Both' }
  ];

  const reading = $derived(tools.heard === null ? null : nearestNote(tools.heard, tools.a4));
  // The beat's glow fades within the beat, so fast tempos don't blur.
  const glowMs = $derived(Math.min(180, (60_000 / tools.bpm) * 0.6));

  function close() {
    // The tuner's microphone and a held pipe note stop with the panel.
    tools.stopListening();
    tools.silence();
    onClose();
  }
</script>

{#if tools.running && tools.mode !== 'sound' && tools.pulse}
  {#key tools.pulse.id}
    <div
      class="glow pointer-events-none absolute inset-0 z-20 {tools.pulse.accent ? 'accent' : ''}"
      style="animation-duration: {glowMs}ms"
      data-testid="metronome-glow"
      data-accent={tools.pulse.accent}
    ></div>
  {/key}
{/if}

{#if open}
  <div
    data-music-tools
    class="absolute bottom-3 right-3 z-30 w-[min(22rem,calc(100%-1.5rem))] rounded-lg border border-clef-graphite-500 bg-clef-charcoal/95 text-sm text-clef-stone-100 shadow-xl"
    role="dialog"
    aria-label="Music tools"
    data-testid="music-tools"
  >
    <div class="flex items-center gap-1 border-b border-clef-graphite-500 px-2 py-1.5" role="tablist">
      {#each TABS as tab (tab.id)}
        <button
          type="button"
          role="tab"
          aria-selected={tools.tab === tab.id}
          onclick={() => tools.setTab(tab.id)}
          class="whitespace-nowrap rounded px-2 py-1 {tools.tab === tab.id
            ? 'bg-clef-graphite-700 text-clef-ivory'
            : 'text-clef-stone-300 hover:text-clef-ivory'}"
          data-testid="tools-tab-{tab.id}"
        >
          {tab.label}
        </button>
      {/each}
      <button
        type="button"
        onclick={close}
        class="ml-auto rounded p-1 text-clef-stone-300 hover:bg-clef-graphite-700"
        aria-label="Close tools"
      >
        <Icon name="close" />
      </button>
    </div>

    <div class="p-3 space-y-3" role="tabpanel">
      {#if tools.tab === 'metronome'}
        <div class="flex items-center justify-between gap-2">
          <button
            type="button"
            onclick={() => tools.setTempo(tools.bpm - 1)}
            class="h-9 w-9 rounded border border-clef-graphite-500 text-lg hover:border-clef-claret"
            aria-label="Slower"
          >
            −
          </button>
          <p class="text-center leading-none">
            <span class="block font-serif text-3xl tabular-nums" data-testid="tempo">{tools.bpm}</span>
            <span class="text-xs text-clef-stone-300/70">beats a minute</span>
          </p>
          <button
            type="button"
            onclick={() => tools.setTempo(tools.bpm + 1)}
            class="h-9 w-9 rounded border border-clef-graphite-500 text-lg hover:border-clef-claret"
            aria-label="Faster"
          >
            +
          </button>
        </div>
        <input
          type="range"
          min={TEMPO_MIN}
          max={TEMPO_MAX}
          value={tools.bpm}
          oninput={(event) => tools.setTempo(Number(event.currentTarget.value))}
          aria-label="Tempo"
          class="w-full accent-clef-claret"
        />
        <div class="flex items-center gap-2">
          <button
            type="button"
            onclick={() => tools.tap()}
            class="flex-1 rounded border border-clef-graphite-500 py-1.5 hover:border-clef-claret"
            data-testid="tap-tempo"
          >
            Tap tempo
          </button>
          <label class="flex items-center gap-1.5 text-clef-stone-300">
            Beats
            <select
              value={tools.beatsPerBar}
              onchange={(event) => tools.setBeats(Number(event.currentTarget.value))}
              class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1 text-clef-stone-100"
              data-testid="beats-per-bar"
            >
              {#each Array.from({ length: BEATS_MAX - BEATS_MIN + 1 }, (_, i) => i + BEATS_MIN) as beats (beats)}
                <option value={beats}>{beats}</option>
              {/each}
            </select>
          </label>
        </div>
        <div
          class="flex rounded border border-clef-graphite-500 overflow-hidden"
          role="group"
          aria-label="Metronome shows"
        >
          {#each MODES as mode (mode.id)}
            <button
              type="button"
              onclick={() => tools.setMode(mode.id)}
              aria-pressed={tools.mode === mode.id}
              class="flex-1 py-1.5 {tools.mode === mode.id
                ? 'bg-clef-graphite-700 text-clef-ivory'
                : 'text-clef-stone-300'}"
              data-testid="mode-{mode.id}"
            >
              {mode.label}
            </button>
          {/each}
        </div>
        <button
          type="button"
          onclick={() => tools.toggle()}
          class="w-full rounded py-2 font-medium {tools.running
            ? 'border border-clef-claret text-clef-ivory'
            : 'bg-clef-claret text-clef-ivory hover:bg-clef-claret/90'}"
          data-testid="metronome-toggle"
        >
          {tools.running ? 'Stop' : 'Start'}
        </button>
      {:else if tools.tab === 'tuner'}
        <div class="text-center space-y-2" aria-live="polite">
          {#if tools.listening}
            {#if reading}
              <p class="font-serif text-4xl leading-none" data-testid="tuner-note">
                {reading.name}<sub class="text-base text-clef-stone-300">{reading.octave}</sub>
              </p>
              <div class="relative mx-auto h-6 w-full max-w-[15rem]" aria-hidden="true">
                <div class="absolute inset-x-0 top-1/2 h-px bg-clef-graphite-500"></div>
                <div class="absolute left-1/2 top-0 h-full w-px bg-clef-stone-300/70"></div>
                <div
                  class="absolute top-0 h-full w-1 -translate-x-1/2 rounded bg-clef-gold transition-[left] duration-100"
                  style="left: {50 + reading.cents}%"
                ></div>
              </div>
              <p class="text-xs tabular-nums text-clef-stone-300" data-testid="tuner-cents">
                {reading.cents === 0
                  ? 'In tune'
                  : reading.cents > 0
                    ? `${reading.cents} cents sharp`
                    : `${-reading.cents} cents flat`}
                · {tools.heard?.toFixed(1)} Hz
              </p>
            {:else}
              <p class="py-4 text-clef-stone-300/70">Play or sing a note.</p>
            {/if}
            <button
              type="button"
              onclick={() => tools.stopListening()}
              class="w-full rounded border border-clef-claret py-2"
            >
              Stop listening
            </button>
          {:else}
            <p class="text-xs text-clef-stone-300/80">The tuner listens through the microphone only while it's on.</p>
            <button
              type="button"
              onclick={() => tools.listen()}
              class="w-full rounded bg-clef-claret py-2 font-medium text-clef-ivory hover:bg-clef-claret/90"
              data-testid="tuner-start"
            >
              Start listening
            </button>
          {/if}
          {#if tools.micError}<p class="text-xs text-clef-claret" data-testid="tuner-error">{tools.micError}</p>{/if}
        </div>
      {:else if tools.tab === 'pipe'}
        <div class="grid grid-cols-4 gap-1.5" data-testid="pipe-notes">
          {#each NOTE_NAMES as name, index (name)}
            {const midi = $derived(midiOf(index, tools.octave))}
            <button
              type="button"
              onclick={() => tools.play(midi)}
              aria-pressed={tools.sounding === midi}
              class="rounded border py-2 {tools.sounding === midi
                ? 'border-clef-claret bg-clef-claret/20 text-clef-ivory'
                : 'border-clef-graphite-500 hover:border-clef-claret'}"
            >
              {name}
            </button>
          {/each}
        </div>
        <label class="flex items-center justify-between gap-2 text-clef-stone-300">
          Octave
          <select
            value={tools.octave}
            onchange={(event) => tools.setOctave(Number(event.currentTarget.value))}
            class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1 text-clef-stone-100"
          >
            {#each [2, 3, 4, 5] as octave (octave)}
              <option value={octave}>{octave === 4 ? '4 (middle C)' : octave}</option>
            {/each}
          </select>
        </label>
        <p class="text-xs text-clef-stone-300/70">Tap a note to play it; tap it again to stop.</p>
      {:else if piece}
        <ToolsTracks {piece} {partId} />
      {:else}
        <p class="text-xs text-clef-stone-300">No piece is open.</p>
      {/if}

      {#if tools.tab === 'tuner' || tools.tab === 'pipe'}
        <label
          class="flex items-center justify-between gap-2 border-t border-clef-graphite-500 pt-2 text-xs text-clef-stone-300"
        >
          Reference pitch: A =
          <span class="flex items-center gap-1">
            <input
              type="number"
              min={A4_MIN}
              max={A4_MAX}
              value={tools.a4}
              onchange={(event) => tools.setA4(Number(event.currentTarget.value))}
              class="w-16 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-0.5 text-right text-clef-stone-100"
              data-testid="reference-pitch"
            />
            Hz
          </span>
        </label>
      {/if}
    </div>
  </div>
{:else if tools.running}
  <button
    type="button"
    onclick={onOpen}
    class="absolute bottom-3 right-3 z-30 flex items-center gap-1.5 rounded-full bg-black/60 px-3 py-1 text-xs tabular-nums text-clef-stone-100"
    aria-label="Metronome at {tools.bpm}: open tools"
    data-testid="metronome-badge"
  >
    <span class="h-2 w-2 rounded-full bg-clef-gold"></span>{tools.bpm}
  </button>
{/if}

<style>
  .glow {
    box-shadow: inset 0 0 0 6px color-mix(in srgb, var(--color-clef-gold) 80%, transparent);
    animation-name: beat;
    animation-timing-function: ease-out;
    animation-fill-mode: forwards;
  }
  .glow.accent {
    box-shadow: inset 0 0 0 12px var(--color-clef-gold);
  }
  @keyframes beat {
    from {
      opacity: 1;
    }
    to {
      opacity: 0;
    }
  }
</style>
