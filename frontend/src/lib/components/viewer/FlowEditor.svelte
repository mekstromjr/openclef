<script lang="ts">
  /**
   * Your page flow for a part (openclef#86): the order its pages play in,
   * typed as ranges ("1-4, 1-2, 5-8") or built with the helpers. A preview
   * shows the pages in order with each jump marked. Only you see or use it.
   * A saved flow can be switched off (pages in order) and on again without
   * losing it (openclef#88).
   */
  import { untrack } from 'svelte';
  import { api, ApiError } from '$lib/api';
  import Icon from '$lib/components/Icon.svelte';
  import { keepFlow } from '$lib/offline/store.svelte';
  import {
    backToOrder,
    formatFlow,
    isPlain,
    parseFlow,
    repeatOrder,
    sequence,
    skipOrder,
    type SavedFlow,
    type Segment
  } from '$lib/viewer/flow';

  let {
    partId,
    pageCount,
    segments,
    enabled,
    switching,
    online,
    onSwitch,
    onSaved,
    onClose
  }: {
    partId: string;
    pageCount: number;
    segments: Segment[];
    /** The saved flow is on (turns follow it). */
    enabled: boolean;
    switching: boolean;
    /** Saving needs the server; offline the flow is read-only. */
    online: boolean;
    onSwitch: (on: boolean) => void;
    onSaved: (flow: SavedFlow) => void;
    onClose: () => void;
  } = $props();
  const saved = $derived(segments.length > 0 && !isPlain(segments, pageCount));

  // Starts from the saved order each time the panel opens.
  let text = $state(untrack(() => formatFlow(segments)));
  let busy = $state(false);
  let error = $state<string | null>(null);
  // The helper being filled in, if any.
  let helper = $state<'repeat' | 'skip' | 'back' | null>(null);
  let a = $state('');
  let b = $state('');
  let n = $state('2');
  let c = $state('');
  let d = $state('');

  const parsed = $derived(parseFlow(text, pageCount));
  const preview = $derived('segments' in parsed && parsed.segments.length ? sequence(parsed.segments, pageCount) : []);
  // The preview shows the first stretch of a long order.
  const PREVIEW = 60;

  const num = (value: string) => Number.parseInt(value, 10);
  const inRange = (...pages: number[]) => pages.every((p) => Number.isInteger(p) && p >= 1 && p <= pageCount);

  function useHelper() {
    error = null;
    let built: Segment[] | null = null;
    if (helper === 'repeat' && inRange(num(a), num(b)) && num(a) <= num(b) && num(n) >= 1) {
      built = repeatOrder(pageCount, num(a), num(b), num(n));
    } else if (helper === 'skip' && inRange(num(a), num(b)) && num(a) <= num(b)) {
      built = skipOrder(pageCount, num(a), num(b));
    } else if (helper === 'back' && inRange(num(a), num(b))) {
      const coda = c && d && inRange(num(c), num(d)) ? [num(c), num(d)] : null;
      built = backToOrder(pageCount, num(b), num(a), coda?.[0], coda?.[1]);
    }
    if (!built) {
      error = `Use pages from 1 to ${pageCount}.`;
      return;
    }
    text = formatFlow(built);
    helper = null;
  }

  async function save(clear = false) {
    if (!clear && 'error' in parsed) return;
    const next = clear || !('segments' in parsed) || isPlain(parsed.segments, pageCount) ? [] : parsed.segments;
    busy = true;
    error = null;
    try {
      const answer = await api.put<SavedFlow>(`/api/v1/parts/${partId}/flow`, { segments: next });
      void keepFlow(partId, answer);
      onSaved(answer);
      onClose();
    } catch (e) {
      error =
        e instanceof ApiError && e.status === 422
          ? `Use pages from 1 to ${pageCount}.`
          : "Couldn't save. Check the connection and try again.";
    } finally {
      busy = false;
    }
  }
</script>

<div
  data-viewer-menu
  data-testid="flow-editor"
  role="dialog"
  aria-labelledby="flow-heading"
  class="absolute top-3 left-1/2 z-20 max-h-[calc(100%-1.5rem)] w-[min(26rem,calc(100%-1rem))] -translate-x-1/2 space-y-3 overflow-y-auto rounded-lg border border-clef-graphite-500 bg-clef-charcoal/95 px-4 py-3 text-sm text-clef-stone-100 shadow-xl"
>
  <div class="flex items-start justify-between gap-2">
    <h2 id="flow-heading" class="font-serif text-base font-semibold">Page flow</h2>
    <button
      type="button"
      onclick={onClose}
      class="rounded p-1 text-clef-stone-300 hover:text-clef-ivory"
      aria-label="Close page flow"
    >
      <Icon name="close" />
    </button>
  </div>
  {#if saved}
    <label class="flex items-center gap-2 rounded bg-clef-graphite-700/60 px-3 py-2">
      <input
        type="checkbox"
        checked={enabled}
        disabled={!online || switching}
        onchange={(e) => onSwitch(e.currentTarget.checked)}
        data-testid="flow-on-panel"
      />
      <span>
        Use this flow
        <span class="block text-xs text-clef-stone-300/70">
          {enabled ? 'Turns follow the order below.' : 'Off: pages play in order. The flow is kept.'}
        </span>
      </span>
    </label>
  {/if}
  <p class="text-xs text-clef-stone-300/80">
    The order the pages play in, for you only. Next page follows it. For a D.C. al Coda write
    <code>1-4, 1-2, 5-8</code>; leave it empty for page order.
  </p>

  <label class="block">
    <span class="text-clef-stone-300">Order (pages 1 to {pageCount})</span>
    <input
      bind:value={text}
      disabled={!online || busy}
      placeholder={`1-${pageCount}`}
      class="oc-field"
      data-testid="flow-text"
      autocomplete="off"
    />
  </label>
  {#if 'error' in parsed}
    <p class="text-xs text-clef-claret" role="status">{parsed.error}</p>
  {:else if preview.length}
    <ol class="flex flex-wrap items-center gap-1 text-xs" aria-label="Pages in order" data-testid="flow-preview">
      {#each preview.slice(0, PREVIEW) as page, i (i)}
        {#if i > 0 && page !== preview[i - 1] + 1}
          <li aria-label="jump" class="text-clef-gold">{'\u21AA\uFE0E'}</li>
        {/if}
        <li class="rounded bg-clef-graphite-700 px-1.5 py-0.5 tabular-nums">{page}</li>
      {/each}
      {#if preview.length > PREVIEW}<li class="text-clef-stone-300/70">… {preview.length} pages in all</li>{/if}
    </ol>
  {/if}

  {#if online}
    <div class="space-y-2 border-t border-clef-graphite-500 pt-2">
      <p class="text-xs uppercase tracking-wider text-clef-stone-300/60">Or build it</p>
      <div class="flex flex-wrap gap-1.5">
        <button
          type="button"
          onclick={() => (helper = 'repeat')}
          aria-pressed={helper === 'repeat'}
          class="rounded border border-clef-graphite-500 px-2 py-1 text-xs hover:border-clef-claret"
        >
          Repeat pages
        </button>
        <button
          type="button"
          onclick={() => (helper = 'skip')}
          aria-pressed={helper === 'skip'}
          class="rounded border border-clef-graphite-500 px-2 py-1 text-xs hover:border-clef-claret"
        >
          Skip pages
        </button>
        <button
          type="button"
          onclick={() => (helper = 'back')}
          aria-pressed={helper === 'back'}
          class="rounded border border-clef-graphite-500 px-2 py-1 text-xs hover:border-clef-claret"
        >
          Go back (D.C., D.S.)
        </button>
      </div>
      {#if helper}
        <div class="flex flex-wrap items-center gap-1.5 text-xs" data-testid="flow-helper">
          {#if helper === 'repeat'}
            Play pages <input
              bind:value={a}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="From page"
            />
            to
            <input
              bind:value={b}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="To page"
            />
            <input
              bind:value={n}
              inputmode="numeric"
              class="w-10 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="Times"
            /> times
          {:else if helper === 'skip'}
            Skip pages <input
              bind:value={a}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="From page"
            />
            to
            <input
              bind:value={b}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="To page"
            />
          {:else}
            After page <input
              bind:value={b}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="Jump after page"
            />
            go back to
            <input
              bind:value={a}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="Back to page"
            />. Coda (optional): from page
            <input
              bind:value={c}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="To Coda page"
            />
            jump to
            <input
              bind:value={d}
              inputmode="numeric"
              class="w-12 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1.5 py-1"
              aria-label="Coda page"
            />
          {/if}
          <button
            type="button"
            onclick={useHelper}
            class="rounded bg-clef-graphite-700 px-2 py-1 hover:bg-clef-graphite-500"
          >
            Use
          </button>
        </div>
      {/if}
    </div>
  {/if}

  {#if error}<p class="text-xs text-clef-claret" role="alert">{error}</p>{/if}
  <div class="flex flex-wrap items-center justify-end gap-2">
    {#if online}
      {#if segments.length}
        <button
          type="button"
          disabled={busy}
          onclick={() => save(true)}
          class="mr-auto rounded px-2 py-1 text-xs text-clef-stone-300 hover:text-clef-claret"
          data-testid="flow-clear"
        >
          Back to page order
        </button>
      {/if}
      <button type="button" onclick={onClose} class="rounded px-3 py-1.5 text-clef-stone-300 hover:text-clef-ivory">
        Cancel
      </button>
      <button
        type="button"
        disabled={busy || 'error' in parsed}
        onclick={() => save()}
        class="rounded bg-clef-claret px-3 py-1.5 font-medium text-clef-ivory disabled:opacity-50"
        data-testid="flow-save"
      >
        Save
      </button>
    {:else}
      <p class="mr-auto text-xs text-clef-stone-300/70">
        Offline: the flow plays but can't be changed until the server can be reached.
      </p>
      <button type="button" onclick={onClose} class="rounded px-3 py-1.5 text-clef-stone-300 hover:text-clef-ivory">
        Close
      </button>
    {/if}
  </div>
</div>
