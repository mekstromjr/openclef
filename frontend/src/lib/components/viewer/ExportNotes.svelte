<script lang="ts">
  /**
   * Download the part with notes drawn in (openclef#67). A panel over the
   * viewer rather than a modal, so it works in fullscreen too. Unsaved
   * changes are saved first: the server draws only what it has.
   */
  import { untrack } from 'svelte';
  import type { Annotator } from '$lib/annotations/annotator.svelte';
  import { CHOICES, choicesWithNotes, downloadName, exportUrl, type NotesChoice } from '$lib/annotations/export';

  let { annotator, partId, onClose }: { annotator: Annotator; partId: string; onClose: () => void } = $props();

  const available = $derived(choicesWithNotes(annotator.layers, annotator.edits));
  // Ticked as the notes are shown on screen when the panel opens: all of
  // them, or none.
  let chosen = $state(
    untrack(() =>
      annotator.prefs.visible ? choicesWithNotes(annotator.layers, annotator.edits) : new Set<NotesChoice>()
    )
  );
  let busy = $state(false);
  let error = $state<string | null>(null);

  function toggle(key: NotesChoice, on: boolean) {
    const next = new Set(chosen);
    if (on) next.add(key);
    else next.delete(key);
    chosen = next;
  }

  async function download() {
    busy = true;
    error = null;
    try {
      await annotator.flush();
      if (annotator.saveState === 'failed' || annotator.saveState === 'device') {
        error = "Your latest notes couldn't be saved, so the download would leave them out. Try again in a moment.";
        return;
      }
      const response = await fetch(exportUrl(partId, chosen), { credentials: 'same-origin' });
      if (!response.ok) {
        error =
          response.status === 422
            ? "This PDF can't have notes drawn into it: it's damaged or locked with a password."
            : response.status === 404
              ? 'This part is no longer available to you.'
              : "Couldn't make the download. Check the connection and try again.";
        return;
      }
      const blob = await response.blob();
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = downloadName(response.headers.get('content-disposition'), 'score (notes).pdf');
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
      onClose();
    } catch {
      error = "Couldn't make the download. Check the connection and try again.";
    } finally {
      busy = false;
    }
  }
</script>

<div
  data-viewer-menu
  data-testid="export-notes"
  role="dialog"
  aria-labelledby="export-notes-heading"
  class="absolute top-3 left-1/2 z-20 w-[min(22rem,calc(100%-1rem))] -translate-x-1/2 space-y-3 rounded-lg border border-clef-graphite-500 bg-clef-charcoal/95 px-4 py-3 text-sm text-clef-stone-100 shadow-xl"
>
  <h2 id="export-notes-heading" class="font-serif text-base font-semibold">Download with notes</h2>
  <fieldset class="space-y-1.5" disabled={busy}>
    <legend class="sr-only">Notes to draw in</legend>
    {#each CHOICES as choice (choice.key)}
      <label class="flex items-center gap-2 {available.has(choice.key) ? '' : 'text-clef-stone-300/60'}">
        <input
          type="checkbox"
          data-testid="export-{choice.key}"
          checked={chosen.has(choice.key)}
          disabled={!available.has(choice.key)}
          onchange={(event) => toggle(choice.key, event.currentTarget.checked)}
        />
        {choice.label}{available.has(choice.key) ? '' : ' (none)'}
      </label>
    {/each}
  </fieldset>
  <p class="text-xs text-clef-stone-300/80">
    The notes are drawn into the pages, so they print and look the same in any PDF reader.
  </p>
  {#if error}<p class="text-xs text-clef-gold" role="alert">{error}</p>{/if}
  <div class="flex justify-end gap-2">
    <button type="button" onclick={onClose} class="rounded px-3 py-1 hover:bg-clef-graphite-700">Cancel</button>
    <button
      type="button"
      onclick={download}
      disabled={busy || !chosen.size}
      data-testid="export-download"
      class="rounded bg-clef-claret px-3 py-1 text-clef-ivory hover:bg-clef-claret/90 disabled:opacity-50"
    >
      {busy ? 'Preparing…' : 'Download'}
    </button>
  </div>
</div>
