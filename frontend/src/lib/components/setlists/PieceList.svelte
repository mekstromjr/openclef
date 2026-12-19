<script lang="ts">
  /**
   * The setlist player's piece list (openclef#79): a panel that slides in
   * from the left over the score, with every entry of the set. Tapping an
   * openable entry opens it; tapping outside the panel closes it, as do
   * Escape (the player's key handler) and the close button.
   *
   * Rendered inside the viewer, so it shows in browser fullscreen too.
   * Rules live in $lib/setlists/pieces.
   */
  import { onMount } from 'svelte';
  import { fade, fly } from 'svelte/transition';
  import Icon from '$lib/components/Icon.svelte';
  import type { PieceRow } from '$lib/setlists/pieces';

  let {
    rows,
    name,
    onChoose,
    onClose
  }: {
    rows: PieceRow[];
    /** The setlist's name, for the panel's heading. */
    name: string;
    /** An openable row was chosen: its index among openable entries. */
    onChoose: (playIndex: number) => void;
    onClose: () => void;
  } = $props();

  let list: HTMLOListElement;
  const still = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const motion = (ms: number) => (still ? 0 : ms);

  // Start keyboard users on the piece being played, and bring it into view.
  onMount(() => {
    const current = list.querySelector<HTMLElement>('[aria-current="true"]');
    current?.scrollIntoView({ block: 'center' });
    current?.focus({ preventScroll: true });
  });
</script>

<!-- Outside the panel: a tap closes it, and never reaches the score. -->
<div
  class="fixed inset-0 z-[60] bg-black/40"
  onclick={onClose}
  aria-hidden="true"
  transition:fade={{ duration: motion(150) }}
  data-testid="piece-list-backdrop"
></div>
<div
  role="dialog"
  aria-modal="true"
  aria-label="Pieces in {name}"
  class="fixed inset-y-0 left-0 z-[61] flex w-80 max-w-[85vw] flex-col border-r border-clef-graphite-500 bg-clef-charcoal text-clef-stone-100 shadow-2xl"
  transition:fly={{ x: -320, duration: motion(200), opacity: 1 }}
  data-testid="piece-list"
>
  <div class="flex items-center gap-2 border-b border-clef-graphite-500 px-4 py-3">
    <h2 class="min-w-0 flex-1 truncate text-sm font-medium">{name}</h2>
    <button
      type="button"
      onclick={onClose}
      class="rounded p-1.5 text-clef-stone-300 hover:bg-clef-graphite-700 hover:text-clef-ivory"
      aria-label="Close piece list"
    >
      <Icon name="close" />
    </button>
  </div>
  <ol bind:this={list} class="flex-1 overflow-y-auto py-1">
    {#each rows as row (row.id)}
      <li>
        {#if row.playIndex !== null}
          {const playIndex = $derived(row.playIndex)}
          <button
            type="button"
            onclick={() => onChoose(playIndex)}
            aria-current={row.current ? 'true' : undefined}
            class="flex w-full items-baseline gap-3 px-4 py-2.5 text-left hover:bg-clef-graphite-700 focus-visible:bg-clef-graphite-700 focus-visible:outline-none {row.current
              ? 'border-l-2 border-clef-claret bg-clef-graphite-700/60 pl-3.5'
              : ''}"
            data-testid="piece-row"
          >
            <span class="w-6 shrink-0 text-right text-sm tabular-nums text-clef-stone-300/70">{row.position}</span>
            <span class="min-w-0 flex-1">
              <span
                class="block line-clamp-2 break-words leading-snug {row.current ? 'font-medium text-clef-ivory' : ''}"
              >
                {row.title}
              </span>
              {#if row.part}<span class="block truncate text-xs text-clef-stone-300/70">{row.part}</span>{/if}
            </span>
            {#if row.current}<span class="shrink-0 text-xs text-clef-claret">Playing</span>{/if}
          </button>
        {:else}
          <div class="flex items-baseline gap-3 px-4 py-2.5 text-clef-stone-300/60" data-testid="piece-row-unavailable">
            <span class="w-6 shrink-0 text-right text-sm tabular-nums">{row.position}</span>
            <span class="min-w-0 flex-1">
              <span class="block line-clamp-2 break-words leading-snug italic">{row.title}</span>
              <span class="block truncate text-xs">{row.unavailable}</span>
            </span>
          </div>
        {/if}
      </li>
    {/each}
  </ol>
</div>
