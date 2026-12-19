<script lang="ts">
  /** Tools while drawing on a score (openclef#59). */
  import { darkColor } from '$lib/viewer/dark-page';
  import { currentLook } from '$lib/viewer/score-theme.svelte';
  import type { Annotator, DrawTool } from '$lib/annotations/annotator.svelte';
  import { COLORS, HIGHLIGHTER_COLORS, PEN_COLORS, type Color } from '$lib/annotations/strokes';

  let { annotator, page, onDone }: { annotator: Annotator; page: number; onDone: () => void } = $props();

  const tools: { tool: DrawTool; label: string }[] = [
    { tool: 'pen', label: 'Pen' },
    { tool: 'highlighter', label: 'Highlighter' },
    { tool: 'eraser', label: 'Eraser' }
  ];
  const colors = $derived(annotator.prefs.tool === 'highlighter' ? HIGHLIGHTER_COLORS : PEN_COLORS);

  function pick(color: Color) {
    annotator.setPreference(annotator.prefs.tool === 'highlighter' ? 'highlighterColor' : 'penColor', color);
  }

  const saveText = $derived(
    {
      saved: 'Saved',
      saving: 'Saving…',
      unsaved: 'Not saved yet',
      device: 'Saved on this device',
      failed: 'Not saved'
    }[annotator.saveState]
  );
</script>

<div
  data-viewer-menu
  data-testid="annotation-toolbar"
  role="toolbar"
  aria-label="Drawing tools"
  class="absolute top-2 left-1/2 z-10 flex max-w-[calc(100%-1rem)] -translate-x-1/2 flex-wrap items-center justify-center gap-1 rounded-lg border border-clef-graphite-500 bg-clef-charcoal/95 px-1.5 py-1 text-xs shadow-xl"
>
  {#each tools as { tool, label } (tool)}
    <button
      type="button"
      aria-pressed={annotator.prefs.tool === tool}
      onclick={() => annotator.setPreference('tool', tool)}
      class="rounded px-1.5 py-1 {annotator.prefs.tool === tool
        ? 'bg-clef-claret text-clef-ivory'
        : 'hover:bg-clef-graphite-700'}"
    >
      {label}
    </button>
  {/each}
  {#if annotator.prefs.tool !== 'eraser'}
    <span class="mx-0.5 flex items-center gap-1" role="group" aria-label="Colour">
      {#each colors as color (color)}
        <button
          type="button"
          aria-label={color[0].toUpperCase() + color.slice(1)}
          aria-pressed={annotator.color === color}
          onclick={() => pick(color)}
          class="h-6 w-6 rounded-full border-2 {annotator.color === color ? 'border-clef-ivory' : 'border-transparent'}"
          style="background: {currentLook() === 'dark' ? darkColor(COLORS[color]) : COLORS[color]}"
        ></button>
      {/each}
    </span>
  {/if}
  <label class="flex items-center gap-1">
    <span class="sr-only">Who sees these notes</span>
    <select
      value={annotator.prefs.layer}
      onchange={(event) =>
        annotator.setPreference('layer', (event.currentTarget as HTMLSelectElement).value as 'private' | 'general')}
      class="rounded border border-clef-graphite-500 bg-clef-graphite-700 px-1 py-0.5"
    >
      <option value="private">Only me</option>
      <option value="general">Everyone</option>
    </select>
  </label>
  <button
    type="button"
    onclick={() => annotator.undo(page)}
    disabled={!annotator.canUndo(page)}
    class="rounded px-1.5 py-1 hover:bg-clef-graphite-700 disabled:opacity-30"
  >
    Undo
  </button>
  <button
    type="button"
    onclick={() => annotator.redo(page)}
    disabled={!annotator.canRedo(page)}
    class="rounded px-1.5 py-1 hover:bg-clef-graphite-700 disabled:opacity-30"
  >
    Redo
  </button>
  <span class="w-16 px-1 text-center text-clef-stone-300/70" role="status" data-testid="annotation-save-state">
    {saveText}
  </span>
  <button
    type="button"
    onclick={onDone}
    class="rounded border border-clef-graphite-500 px-1.5 py-0.5 hover:border-clef-claret"
  >
    Done
  </button>
</div>
