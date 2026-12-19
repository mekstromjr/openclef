<script lang="ts">
  // "Deleted X. Undo", at the bottom of every page (openclef#45).
  import { dismissUndo, undoNotice } from '$lib/recovery/undo.svelte';

  const offer = $derived(undoNotice.offer);
</script>

{#if offer}
  <div
    class="fixed inset-x-0 bottom-4 z-50 flex justify-center px-3 pointer-events-none"
    role="status"
    data-testid="undo-notice"
  >
    <div
      class="pointer-events-auto flex max-w-lg items-center gap-3 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-4 py-2 text-sm text-clef-ivory shadow-lg"
    >
      <span class="min-w-0">
        {offer.error ?? offer.text}
        {#if !offer.error}
          <a href="/recently-deleted" class="ml-1 text-clef-stone-300 underline hover:text-clef-ivory">
            Recently deleted
          </a>
        {/if}
      </span>
      {#if !offer.error}
        <button
          type="button"
          onclick={() => offer.undo()}
          disabled={offer.busy}
          class="min-h-11 shrink-0 px-2 font-medium text-clef-claret hover:underline disabled:opacity-50"
          data-testid="undo"
        >
          Undo
        </button>
      {/if}
      <button
        type="button"
        onclick={dismissUndo}
        aria-label="Dismiss"
        class="min-h-11 shrink-0 px-1 text-clef-stone-300 hover:text-clef-ivory"
      >
        &times;
      </button>
    </div>
  </div>
{/if}
