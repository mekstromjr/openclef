<!--
  The viewer's top menu: page jump, the caller's own controls, notes, fill
  screen, page flow, one or two pages, fullscreen, tools and downloads.
  `data-viewer-menu` marks it so the viewer's key handler and click-outside
  know it; `data-close-menu` is where the keyboard puts focus on opening.
-->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from '$lib/components/Icon.svelte';
  import type { Annotator } from '$lib/annotations/annotator.svelte';
  import { pencil } from '$lib/viewer/pencil.svelte';
  import { setTwoPages, twoPages } from '$lib/viewer/two-pages.svelte';
  import type { WakeState } from '$lib/viewer/wake-lock';

  let {
    element = $bindable(),
    jumpTo = $bindable(),
    page,
    pageCount,
    onJump,
    menu,
    onDismiss,
    partId,
    annotator,
    onStartDrawing,
    alwaysFill,
    filled,
    fillInstead,
    onToggleFill,
    flowSaved,
    flowOn,
    flowSwitching,
    onSwitchFlow,
    onOpenFlow,
    wide,
    hasFlow,
    fullscreen,
    onToggleFullscreen,
    onOpenTools,
    downloadUrl,
    onOpenExport,
    onClose,
    performing,
    wake
  }: {
    element?: HTMLElement;
    jumpTo: string;
    page: number;
    pageCount: number;
    onJump: (event: SubmitEvent) => void;
    menu?: Snippet<[{ close: () => void }]>;
    /** Closes the menu without moving focus, for the caller's controls. */
    onDismiss: () => void;
    partId: string | null;
    annotator: Annotator;
    onStartDrawing: () => void;
    alwaysFill: boolean;
    filled: boolean;
    fillInstead: boolean;
    onToggleFill: () => void;
    flowSaved: boolean;
    flowOn: boolean;
    flowSwitching: boolean;
    onSwitchFlow: (on: boolean) => Promise<void>;
    onOpenFlow: () => void;
    wide: boolean;
    hasFlow: boolean;
    fullscreen: boolean;
    onToggleFullscreen: () => void;
    onOpenTools: () => void;
    downloadUrl: string;
    onOpenExport: () => void;
    onClose: () => void;
    performing: boolean;
    wake: WakeState;
  } = $props();
</script>

<div
  bind:this={element}
  data-viewer-menu
  role="group"
  aria-label="Viewer menu"
  class="absolute top-3 left-1/2 -translate-x-1/2 flex flex-wrap items-center gap-2 rounded-lg border border-clef-graphite-500 bg-clef-charcoal/95 px-3 py-2 text-sm shadow-xl"
>
  <form onsubmit={onJump} class="flex items-center gap-1">
    <label for="page-jump" class="text-clef-stone-300">Page</label>
    <input
      id="page-jump"
      bind:value={jumpTo}
      inputmode="numeric"
      placeholder={String(page)}
      class="w-14 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-2 py-1 text-center"
    />
    <span class="text-clef-stone-300/70">of {pageCount}</span>
  </form>
  {#if menu}{@render menu({ close: onDismiss })}{/if}
  {#if partId && annotator.editable}
    <button type="button" onclick={onStartDrawing} class="rounded px-2 py-1 hover:bg-clef-graphite-700">
      {pencil.on ? 'Drawing tools' : 'Annotate'}
    </button>
  {/if}
  {#if partId && annotator.status === 'ready'}
    <button
      type="button"
      onclick={() => annotator.setPreference('visible', !annotator.prefs.visible)}
      class="rounded px-2 py-1 hover:bg-clef-graphite-700"
    >
      {annotator.prefs.visible ? 'Hide notes' : 'Show notes'}
    </button>
  {/if}
  {#if !alwaysFill}
    <button
      type="button"
      onclick={onToggleFill}
      class="rounded px-2 py-1 hover:bg-clef-graphite-700"
      data-testid="fill-toggle"
    >
      {filled && !fillInstead ? 'Leave fill screen' : 'Fill screen'}
    </button>
  {/if}
  {#if partId}
    <span class="flex items-center gap-1 rounded bg-clef-graphite-700/40 pr-2">
      <button
        type="button"
        onclick={onOpenFlow}
        class="rounded px-2 py-1 hover:bg-clef-graphite-700"
        data-testid="flow-open"
      >
        Page flow
      </button>
      {#if flowSaved}
        <label
          class="flex items-center gap-1 text-xs text-clef-stone-300"
          title={annotator.online ? '' : "Can't be changed offline"}
        >
          <input
            type="checkbox"
            checked={flowOn}
            disabled={!annotator.online || flowSwitching}
            onchange={(e) => void onSwitchFlow(e.currentTarget.checked)}
            data-testid="flow-on"
          />
          On
        </label>
      {/if}
    </span>
  {/if}
  <span class="flex items-center gap-1" role="group" aria-label="Pages shown" data-testid="pages-switch">
    <span class="pl-1 text-xs text-clef-stone-300">Pages</span>
    <button
      type="button"
      onclick={() => setTwoPages(false)}
      aria-pressed={!twoPages.on}
      class="rounded px-2 py-1 {twoPages.on ? 'hover:bg-clef-graphite-700' : 'bg-clef-graphite-500 text-clef-ivory'}"
    >
      One
    </button>
    <button
      type="button"
      onclick={() => setTwoPages(true)}
      aria-pressed={twoPages.on}
      class="rounded px-2 py-1 {twoPages.on ? 'bg-clef-graphite-500 text-clef-ivory' : 'hover:bg-clef-graphite-700'}"
    >
      Two
    </button>
    {#if twoPages.on && !wide}
      <span class="text-xs text-clef-stone-300/70">(when wider than tall)</span>
    {:else if twoPages.on && hasFlow}
      <span class="text-xs text-clef-stone-300/70">(one at a time while a flow is on)</span>
    {/if}
  </span>
  <button type="button" onclick={onToggleFullscreen} class="rounded px-2 py-1 hover:bg-clef-graphite-700">
    {fullscreen || fillInstead ? 'Exit fullscreen' : 'Fullscreen'}
  </button>
  <button
    type="button"
    onclick={onOpenTools}
    class="rounded px-2 py-1 hover:bg-clef-graphite-700"
    data-testid="tools-open"
  >
    Tools
  </button>
  <a href={downloadUrl} class="rounded px-2 py-1 hover:bg-clef-graphite-700">Download</a>
  {#if partId && annotator.online}
    <button
      type="button"
      onclick={onOpenExport}
      class="rounded px-2 py-1 hover:bg-clef-graphite-700"
      data-testid="download-with-notes"
    >
      Download with notes
    </button>
  {/if}
  <button
    type="button"
    onclick={onClose}
    data-close-menu
    class="rounded px-2 py-1 text-clef-stone-300 hover:bg-clef-graphite-700"
    aria-label="Close menu"
  >
    <Icon name="close" />
  </button>
  {#if partId && annotator.editable && !annotator.reachable}
    <p class="w-full text-xs text-clef-stone-300/70" data-testid="notes-offline">
      Offline: new notes are kept on this device and saved once the server can be reached.
    </p>
  {/if}
  {#if performing}
    <p class="w-full text-xs text-clef-stone-300/70" data-testid="wake-state">
      {wake === 'on'
        ? 'The screen stays on.'
        : wake === 'unsupported'
          ? "This browser can't keep the screen on; it may sleep."
          : 'The screen may sleep.'}
    </p>
  {/if}
</div>
