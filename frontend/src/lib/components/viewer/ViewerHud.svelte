<!--
  What sits over the page while it is shown: the piece's heading, the
  fill-screen corner button, the page counter, the quick-dark badge and
  the next piece's name on the last page. All of it fades with `hud` (the
  heading with `headingShown`), so nothing covers the music while playing.
-->
<script lang="ts">
  import Icon from '$lib/components/Icon.svelte';
  import { jumpsAfter, ordinal, timeThrough } from '$lib/viewer/flow';

  let {
    heading,
    headingShown,
    hud,
    alwaysFill,
    filled,
    onToggleFill,
    page,
    pageCount,
    split,
    pairRight,
    hasFlow,
    order,
    step,
    look,
    endLabel
  }: {
    heading?: string | null;
    headingShown: boolean;
    hud: boolean;
    alwaysFill: boolean;
    filled: boolean;
    onToggleFill: () => void;
    page: number;
    pageCount: number;
    split: boolean;
    pairRight: number | null;
    hasFlow: boolean;
    order: number[];
    step: number;
    look: string;
    endLabel?: string;
  } = $props();
</script>

{#if heading}
  <div
    class="pointer-events-none absolute top-3 left-1/2 max-w-[80%] -translate-x-1/2 truncate rounded-full bg-black/70 px-4 py-1.5 text-sm text-clef-stone-100 transition-opacity duration-500 {headingShown
      ? 'opacity-100'
      : 'opacity-0'}"
    data-testid="viewer-heading"
  >
    {heading}
  </div>
{/if}
{#if !alwaysFill}
  <!-- Outside the page's gesture area, so a tap here doesn't turn. -->
  <button
    type="button"
    onclick={onToggleFill}
    class="absolute top-3 right-3 rounded-full bg-black/60 p-2 text-clef-stone-100 transition-opacity duration-500 hover:bg-black/80 {hud
      ? 'opacity-100'
      : 'pointer-events-none opacity-0'}"
    aria-label={filled ? 'Leave fill screen' : 'Fill screen'}
    title={filled ? 'Leave fill screen (Esc)' : 'Fill screen (F)'}
    data-testid="fill-button"
  >
    <Icon name={filled ? 'shrink' : 'expand'} />
  </button>
{/if}
<div
  class="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-black/60 px-3 py-1 text-xs tabular-nums text-clef-stone-100 transition-opacity duration-500 {hud
    ? 'opacity-100'
    : 'opacity-0'}"
  data-testid="page-counter"
>
  {split || pairRight ? `${page}–${page + 1}` : page} / {pageCount}{#if hasFlow && timeThrough(order, step) > 1}{` · ${ordinal(timeThrough(order, step))} time`}{/if}{#if hasFlow && jumpsAfter(order, step) && !split}{` · next: page ${order[step + 1]}`}{/if}
</div>
{#if look === 'filter'}
  <div
    class="pointer-events-none absolute bottom-3 left-3 rounded-full bg-black/60 px-3 py-1 text-xs text-clef-stone-300 transition-opacity duration-500 {hud
      ? 'opacity-100'
      : 'opacity-0'}"
    title="This device was slow to darken pages, so a simpler filter is used: colours may shift a little."
    data-testid="dark-filter-badge"
  >
    Quick dark
  </div>
{/if}
{#if endLabel && (hasFlow ? step === order.length - 1 : page === pageCount || pairRight === pageCount) && !split}
  <div
    class="pointer-events-none absolute bottom-3 right-3 max-w-[45%] truncate rounded-full bg-clef-claret/90 px-3 py-1 text-xs text-clef-ivory transition-opacity duration-500 {hud
      ? 'opacity-100'
      : 'opacity-0'}"
  >
    {endLabel} →
  </div>
{/if}
