<script lang="ts">
  /**
   * Pencil mode (openclef#68): a stylus draws at any time, fingers turn
   * pages. Per device, like the pedal.
   */
  import { pencil, setPencil } from '$lib/viewer/pencil.svelte';
</script>

<section class="space-y-3" aria-label="Apple Pencil">
  <h2 class="text-sm font-medium text-clef-ivory">Apple Pencil</h2>
  <label class="flex items-start gap-2 text-sm">
    <input
      type="checkbox"
      checked={pencil.on}
      onchange={(event) => setPencil((event.currentTarget as HTMLInputElement).checked)}
      class="mt-0.5"
      data-testid="pencil-mode"
    />
    <span>
      <span class="text-clef-ivory">The Pencil draws, fingers turn pages</span>
      <span class="block text-clef-stone-300">
        Draw on a score with the Pencil (or another stylus) at any time, without Annotate; tapping and swiping with a
        finger still turn pages and open the menu. Annotate then only opens the drawing tools. Turn this off to draw
        with a finger.
      </span>
    </span>
  </label>
  <p class="text-xs text-clef-stone-300/70">
    {pencil.chosen
      ? 'Kept on this device only, and stays after signing out.'
      : 'Turns itself on the first time you draw with a stylus in Annotate. Kept on this device only.'}
  </p>
</section>
