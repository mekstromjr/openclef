<!--
  Shown while the page is zoomed in (openclef#109): a button at its normal
  size in the top right of what's visible, that brings the page back to
  normal size. Pinching out and double-tapping work too while zoomed.
-->
<script lang="ts">
  import { resetZoom, zoom } from '$lib/viewer/page-zoom.svelte';
  import { visibleCorner } from '$lib/viewer/page-zoom';

  const corner = $derived(visibleCorner(zoom.viewport));
</script>

{#if zoom.zoomed}
  <button
    type="button"
    onclick={resetZoom}
    class="fixed z-[60] whitespace-nowrap rounded-full bg-clef-claret px-4 py-2 text-sm font-medium text-clef-ivory shadow-lg"
    style="left: {corner.left}px; top: {corner.top}px; transform: translateX(-100%) scale({corner.scale}); transform-origin: top right;"
    data-testid="zoom-reset"
  >
    Back to normal size
  </button>
{/if}
