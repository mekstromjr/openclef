<!--
  Shown while the page is zoomed in (openclef#109): a hint at its normal
  size in the top right of what's visible. A page can't undo the browser's
  zoom, so it says how: pinch out, which the viewer lets through while
  zoomed. It takes no touches itself, so a pinch can start on it too.
-->
<script lang="ts">
  import { zoom } from '$lib/viewer/page-zoom.svelte';
  import { visibleCorner } from '$lib/viewer/page-zoom';

  const corner = $derived(visibleCorner(zoom.viewport));
</script>

{#if zoom.zoomed}
  <p
    class="pointer-events-none fixed z-[60] whitespace-nowrap rounded-full bg-clef-claret px-4 py-2 text-sm font-medium text-clef-ivory shadow-lg"
    style="left: {corner.left}px; top: {corner.top}px; transform: translateX(-100%) scale({corner.scale}); transform-origin: top right;"
    role="status"
    data-testid="zoom-hint"
  >
    Zoomed in: pinch out to return
  </p>
{/if}
