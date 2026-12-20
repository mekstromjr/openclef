<script lang="ts">
  /**
   * Markings over one page (openclef#59). An SVG sized to the drawn page,
   * in page units, so strokes follow the page through resizes and
   * fullscreen. While drawing it takes the pointer: a stroke follows a
   * finger or a stylus, the eraser removes the strokes it passes over.
   *
   * Palm rejection: once a stylus has drawn, finger touches stop drawing
   * (a hand resting on the screen), until drawing is turned off.
   *
   * In Pencil mode (openclef#68) only a stylus draws, tools open or not;
   * other pointers pass through to the viewer, which turns pages
   * ($lib/viewer/pencil).
   */
  import type { Annotator } from '$lib/annotations/annotator.svelte';
  import {
    COLORS,
    WIDTHS,
    erase,
    finished,
    pathData,
    toPage,
    type PageSize,
    type Stroke
  } from '$lib/annotations/strokes';
  import { draws, fingersDraw, overlayListens } from '$lib/viewer/pencil';
  import { darkColor } from '$lib/viewer/dark-page';
  import { pencil, stylusDrew } from '$lib/viewer/pencil.svelte';
  import { zoom } from '$lib/viewer/page-zoom.svelte';

  let {
    annotator,
    page,
    size,
    dark = false
  }: {
    annotator: Annotator;
    page: number;
    size: PageSize;
    /** The page is shown dark (openclef#41): notes turn over with it. */
    dark?: boolean;
  } = $props();

  let svg: SVGSVGElement;
  let active = $state<{ pointer: number; stroke: Stroke | null } | null>(null);
  const ink = $derived({ pencil: pencil.on, tools: annotator.drawing, editable: annotator.editable });
  const listens = $derived(overlayListens(ink));
  let stylusSeen = false;
  $effect(() => {
    if (!annotator.drawing) stylusSeen = false;
  });

  const visibilities = ['general', 'private'] as const;
  // Eraser reach, in page units: about a fingertip on a page drawn at
  // ordinary size.
  const ERASER_RADIUS = 6;

  function point(event: PointerEvent): [number, number] {
    return toPage(event.clientX, event.clientY, svg.getBoundingClientRect(), size);
  }

  function onPointerDown(event: PointerEvent) {
    // Not ours: it reaches the viewer, which turns pages.
    if (active || !draws(event.pointerType, ink)) return;
    event.stopPropagation();
    if (fingersDraw(ink)) {
      if (event.pointerType === 'pen') {
        stylusSeen = true;
        if (stylusDrew()) {
          annotator.notice =
            'From now on the Pencil draws without Annotate, and fingers turn pages. You can change this in Settings.';
        }
      } else if (event.pointerType === 'touch' && stylusSeen) return;
    }
    // Drawing on notes that are hidden shows them.
    if (!annotator.prefs.visible) annotator.setPreference('visible', true);
    try {
      // Keep the stroke when it runs past the page's edge.
      svg.setPointerCapture(event.pointerId);
    } catch {
      // The pointer already ended; the stroke ends with it.
    }
    const [x, y] = point(event);
    if (annotator.prefs.tool === 'eraser') {
      active = { pointer: event.pointerId, stroke: null };
      annotator.change(page, erase(annotator.own(page, annotator.prefs.layer), x, y, ERASER_RADIUS));
      return;
    }
    const tool = annotator.prefs.tool;
    active = {
      pointer: event.pointerId,
      stroke: { tool, color: annotator.color, width: WIDTHS[tool], points: [x, y] }
    };
  }

  function onPointerMove(event: PointerEvent) {
    if (!active || event.pointerId !== active.pointer) return;
    event.stopPropagation();
    // A stylus reports more positions than frames; use them all.
    const events = typeof event.getCoalescedEvents === 'function' ? event.getCoalescedEvents() : [];
    const positions = (events.length ? events : [event]).map(point);
    if (!active.stroke) {
      let strokes = annotator.own(page, annotator.prefs.layer);
      for (const [x, y] of positions) strokes = erase(strokes, x, y, ERASER_RADIUS);
      annotator.change(page, strokes);
      return;
    }
    active.stroke = { ...active.stroke, points: [...active.stroke.points, ...positions.flat()] };
  }

  function onPointerUp(event: PointerEvent) {
    if (!active || event.pointerId !== active.pointer) return;
    event.stopPropagation();
    const stroke = active.stroke ? finished(active.stroke) : null;
    active = null;
    if (stroke) annotator.change(page, [...annotator.own(page, annotator.prefs.layer), stroke]);
  }
</script>

{#snippet line(stroke: Stroke)}
  <path
    d={pathData(stroke.points)}
    fill="none"
    stroke={dark ? darkColor(COLORS[stroke.color]) : COLORS[stroke.color]}
    stroke-width={stroke.width}
    stroke-linecap="round"
    stroke-linejoin="round"
    opacity={stroke.tool === 'highlighter' ? 0.35 : 1}
  />
{/snippet}

<svg
  bind:this={svg}
  viewBox="0 0 {size.width} {size.height}"
  preserveAspectRatio="none"
  class="absolute inset-0 h-full w-full {listens ? 'pointer-events-auto' : 'pointer-events-none'} {fingersDraw(ink)
    ? 'cursor-crosshair'
    : ''}"
  style="touch-action: {listens ? 'none' : zoom.zoomed ? 'auto' : 'pan-y'};{listens
    ? ' -webkit-touch-callout: none;'
    : ''}"
  onpointerdown={onPointerDown}
  onpointermove={onPointerMove}
  onpointerup={onPointerUp}
  onpointercancel={onPointerUp}
  data-testid="annotation-overlay"
  aria-hidden="true"
>
  {#if annotator.status === 'ready' && annotator.prefs.visible}
    {#each annotator.others(page) as layer (layer.id)}
      {#each layer.strokes as stroke, index (index)}{@render line(stroke)}{/each}
    {/each}
    {#each visibilities as visibility (visibility)}
      {#each annotator.own(page, visibility) as stroke, index (index)}{@render line(stroke)}{/each}
    {/each}
    {#if active?.stroke}{@render line(active.stroke)}{/if}
  {/if}
</svg>
