<!--
  The app's modal dialog: a native <dialog> opened with showModal(), so the
  browser gives it focus trapping, Escape and the backdrop. `open` drives
  it; the dialog's own close event (Escape, a form with method="dialog",
  close()) is the one place a caller learns it closed, so the caller resets
  its own state in `onclose`. While `busy`, Escape does nothing.
-->
<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import type { HTMLDialogAttributes } from 'svelte/elements';

  let {
    open,
    busy = false,
    width,
    class: extra = '',
    onopen,
    onclose,
    dialog = $bindable(),
    children,
    ...rest
  }: Omit<HTMLDialogAttributes, 'open' | 'onclose' | 'oncancel' | 'class'> & {
    open: boolean;
    busy?: boolean;
    /** A width class, e.g. `w-[min(28rem,calc(100vw-2rem))]`. */
    width: string;
    class?: string;
    /** Runs each time the dialog opens, e.g. to load what it shows. */
    onopen?: () => void;
    onclose: () => void;
    dialog?: HTMLDialogElement;
    children: Snippet;
  } = $props();

  $effect(() => {
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      // Not tracked: what onopen reads must not reopen the dialog.
      untrack(() => onopen?.());
    }
    if (!open && dialog.open) dialog.close();
  });
</script>

<dialog
  bind:this={dialog}
  {onclose}
  oncancel={(e) => {
    if (busy) e.preventDefault();
  }}
  class="m-auto {width} rounded-lg border border-clef-graphite-500 bg-clef-charcoal p-0 text-clef-stone-100 backdrop:bg-black/70 {extra}"
  {...rest}
>
  {@render children()}
</dialog>
