<script lang="ts">
  import type { ArrangementSummary } from '$lib/api';
  import Difficulty from './Difficulty.svelte';
  import Icon from '$lib/components/Icon.svelte';
  import { isLoaded, listen, player } from '$lib/tracks/player.svelte';

  let { item, layout = 'grid' }: { item: ArrangementSummary; layout?: 'grid' | 'list' } = $props();

  const href = $derived(`/arrangements/${item.id}`);
  const thumbnail = $derived(
    item.cover_part_id && item.cover_thumbnail_ready ? `/api/v1/parts/${item.cover_part_id}/thumbnail` : null
  );
  const composers = $derived(item.composer.join(' · '));
  // A quick listen (openclef#95): "which arrangement is this?"
  const listenId = $derived(item.listen_track_id ?? null);
  const sounding = $derived(isLoaded(listenId) && player.playing);

  function quickListen() {
    if (!listenId) return;
    void listen({
      id: listenId,
      label: null,
      piece: item.title,
      arrangementId: item.id,
      midi: item.listen_track_midi ?? false
    });
  }
</script>

{#snippet listenButton(place: string)}
  <!-- Beside the link, not in it: a button inside a link is two controls in one. -->
  <button
    type="button"
    onclick={quickListen}
    aria-label={sounding ? `Pause ${item.title}` : `Listen to ${item.title}`}
    title={sounding ? 'Pause' : 'Listen'}
    class="absolute {place} flex h-11 w-11 items-center justify-center rounded-full bg-clef-charcoal/85 text-clef-ivory shadow ring-1 ring-clef-graphite-500 hover:bg-clef-claret"
    data-testid="quick-listen"
  >
    <Icon name={sounding ? 'pause' : 'play'} class="h-5 w-5" />
  </button>
{/snippet}

{#snippet cover(sizeClass: string)}
  <div class="{sizeClass} shrink-0 rounded bg-clef-ivory/95 overflow-hidden flex items-center justify-center">
    {#if thumbnail}
      <img src={thumbnail} alt="" loading="lazy" class="w-full h-full object-cover object-top" />
    {:else}
      <span class="text-clef-stone-600 text-3xl" aria-hidden="true">𝄞</span>
    {/if}
  </div>
{/snippet}

{#if layout === 'grid'}
  <div class="relative">
    <a
      {href}
      class="group block rounded-lg border border-clef-graphite-500 bg-clef-graphite-700/40 p-3 hover:border-clef-claret transition-colors"
    >
      {@render cover('aspect-[3/4] w-full')}
      <div class="mt-3 space-y-1">
        <div class="flex items-start gap-2">
          <h3 class="flex-1 font-serif text-lg leading-snug line-clamp-2 group-hover:text-clef-ivory">{item.title}</h3>
        </div>
        {#if composers}
          <p class="text-sm text-clef-stone-300/80 line-clamp-1">{composers}</p>
        {/if}
        <div class="flex flex-wrap items-center gap-1 pt-1">
          {#each item.instrumentation as instrument (instrument)}
            <span class="text-xs px-2 py-0.5 rounded-full bg-clef-midnight text-clef-stone-100">{instrument}</span>
          {/each}
          <span class="ml-auto text-xs"><Difficulty value={item.difficulty} /></span>
        </div>
      </div>
    </a>
    {#if listenId}{@render listenButton('right-5 top-5')}{/if}
  </div>
{:else}
  <div class="relative">
    <a
      {href}
      class="group flex items-center gap-4 rounded-lg border border-clef-graphite-500 bg-clef-graphite-700/40 p-2 hover:border-clef-claret transition-colors {listenId
        ? 'pr-16'
        : ''}"
    >
      {@render cover('w-12 h-16')}
      <div class="min-w-0 flex-1">
        <div class="flex items-center gap-2">
          <h3 class="font-serif text-base truncate">{item.title}</h3>
        </div>
        <p class="text-sm text-clef-stone-300/80 truncate max-sm:hidden">
          {composers}{#if composers && item.instrumentation.length}{' — '}{/if}{item.instrumentation.join(', ')}
        </p>
        <!-- Phones (openclef#44): composer on its own line, then the
           instruments (wrapping, not cut off) and the difficulty. -->
        {#if composers}
          <p class="text-sm text-clef-stone-300/80 truncate sm:hidden">{composers}</p>
        {/if}
        <p class="flex flex-wrap items-center gap-x-2 text-sm text-clef-stone-300/80 sm:hidden">
          {#if item.instrumentation.length}<span>{item.instrumentation.join(', ')}</span>{/if}
          <span class="text-xs"><Difficulty value={item.difficulty} /></span>
        </p>
      </div>
      <span class="text-xs hidden sm:block"><Difficulty value={item.difficulty} /></span>
      {#if item.part_count > 1}
        <span class="text-xs text-clef-stone-300/70 whitespace-nowrap">{item.part_count} parts</span>
      {/if}
    </a>
    {#if listenId}{@render listenButton('right-2 top-1/2 -translate-y-1/2')}{/if}
  </div>
{/if}
