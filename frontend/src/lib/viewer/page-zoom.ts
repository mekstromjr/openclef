/**
 * The browser's own page zoom, as the viewer sees it (openclef#109). A
 * pinch or double-tap outside the score can zoom the whole page; the score
 * then fills the screen, refuses pinch (its swipes turn pages) and would
 * trap you zoomed in. While the page is zoomed, the viewer steps aside.
 */

/** Zoomed in, past what rounding leaves behind. */
export const ZOOM_SLACK = 1.01;

export function zoomedIn(scale: number | undefined): boolean {
  return (scale ?? 1) > ZOOM_SLACK;
}

/** What the viewer lets the browser do with a touch: nothing but vertical
 * scrolling on the score at normal size (sideways swipes turn pages, and
 * no zoom starts inside the viewer), everything while the page is zoomed,
 * so a pinch or double-tap can bring it back. */
export function viewerTouch(zoomed: boolean): string {
  return zoomed ? 'auto' : 'pan-x pan-y';
}

export function scoreTouch(zoomed: boolean, fingersOwnPage: boolean): string {
  if (fingersOwnPage) return 'none';
  return zoomed ? 'auto' : 'pan-y';
}

/** Where to draw a control at its normal size inside the visible part of
 * a zoomed page: top right of the visual viewport, scaled back down. */
export function visibleCorner(
  viewport: { offsetLeft: number; offsetTop: number; width: number; scale: number },
  margin = 12
) {
  return {
    left: viewport.offsetLeft + viewport.width - margin / viewport.scale,
    top: viewport.offsetTop + margin / viewport.scale,
    scale: 1 / viewport.scale
  };
}

/** The viewport meta with zooming capped at 1, which makes Safari return
 * to normal size; the original is put back right after. */
export function cappedViewport(content: string): string {
  const kept = content
    .split(',')
    .map((part) => part.trim())
    .filter((part) => part && !part.startsWith('maximum-scale'));
  return [...kept, 'maximum-scale=1'].join(', ');
}
