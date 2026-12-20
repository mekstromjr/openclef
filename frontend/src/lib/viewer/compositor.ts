/**
 * Putting drawn pages on the viewer's canvas (openclef#107): two pages side
 * by side at one height, or one page, or a half turn (the next page's top
 * over this one's bottom, with blank paper between). Pure drawing: the
 * viewer decides what to show and keeps its own state.
 */
import type { PageSize } from '$lib/annotations/strokes';
import type { PageLook } from './dark-page';
import type { Split } from './split-line';
import { fitSpread } from './two-page';

/** Draw a pair side by side at one height, fitted to the box. Returns how
 * much of the width the left page takes. */
export function paintPair(
  canvas: HTMLCanvasElement,
  left: HTMLCanvasElement,
  right: HTMLCanvasElement | null,
  sizes: PageSize[],
  box: { width: number; height: number },
  ratio: number
): number {
  const spread = fitSpread(sizes, box.width, box.height);
  const widths = spread.widths.map((width) => Math.round(width * ratio));
  const height = Math.round(spread.height * ratio);
  canvas.width = widths.reduce((sum, width) => sum + width, 0);
  canvas.height = height;
  canvas.style.width = `${spread.widths.reduce((sum, width) => sum + width, 0)}px`;
  canvas.style.height = `${spread.height}px`;
  const context = canvas.getContext('2d');
  context?.drawImage(left, 0, 0, widths[0], height);
  if (right) context?.drawImage(right, widths[0], 0, widths[1], height);
  return widths[0] / canvas.width;
}

/** Draw one page at its css size; with `above` and a split, the next page's
 * top over it, down to a gap between lines of music, and this page from
 * its own next gap, with blank paper in between. Same shape, so fractions
 * of the height line up (to within a pixel; the top is scaled to fit). */
export function paintPage(
  canvas: HTMLCanvasElement,
  rendered: HTMLCanvasElement,
  css: { width: number; height: number },
  above: HTMLCanvasElement | null,
  split: Split,
  look: PageLook
) {
  canvas.width = rendered.width;
  canvas.height = rendered.height;
  canvas.style.width = `${css.width}px`;
  canvas.style.height = `${css.height}px`;
  const context = canvas.getContext('2d');
  context?.drawImage(rendered, 0, 0);
  if (!above) return;
  const topRows = Math.round(rendered.height * split.top);
  const fromRows = Math.round(rendered.height * split.from);
  if (context && fromRows > topRows) {
    context.fillStyle = look === 'dark' ? '#000' : '#fff';
    context.fillRect(0, topRows, rendered.width, fromRows - topRows);
  }
  context?.drawImage(above, 0, 0, above.width, Math.round(above.height * split.top), 0, 0, rendered.width, topRows);
}
