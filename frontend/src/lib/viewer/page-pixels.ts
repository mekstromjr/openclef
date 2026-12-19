/**
 * Reading and changing a rendered page's pixels: darkening it for dark
 * scores, and finding the gaps between lines of music for half turns.
 * Both work on a canvas the viewer has just drawn.
 */
import { darkenPixels } from './dark-page';
import { recordDarkening } from './score-theme.svelte';
import { MIN_GAP_POINTS, SCAN, gapsFromRows, inkByRow, type Gap } from './split-line';

/** Turn a rendered page dark, timing it against the budget. */
export function darken(rendered: HTMLCanvasElement) {
  const started = performance.now();
  const context = rendered.getContext('2d');
  if (!context) return;
  const image = context.getImageData(0, 0, rendered.width, rendered.height);
  darkenPixels(image.data);
  context.putImageData(image, 0, 0);
  recordDarkening(performance.now() - started);
}

/** Scan a rendered page for bands of empty rows. Only the rows a split
 * can use are read. A page that can't be read gets none (undefined): half. */
export function findGaps(rendered: HTMLCanvasElement, pagePoints: number): Gap[] | undefined {
  try {
    const firstRow = Math.floor(rendered.height * SCAN[0]);
    const rows = Math.ceil(rendered.height * SCAN[1]) - firstRow;
    const context = rendered.getContext('2d');
    if (!context || rows <= 0) return undefined;
    const { data } = context.getImageData(0, firstRow, rendered.width, rows);
    const minRows = Math.max(1, Math.round((MIN_GAP_POINTS / pagePoints) * rendered.height));
    return gapsFromRows(inkByRow(data, rendered.width, rows), firstRow, rendered.height, minRows);
  } catch {
    // Unreadable canvas: the split stays at half.
    return undefined;
  }
}
