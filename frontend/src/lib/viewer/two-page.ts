/**
 * Two pages side by side (openclef#76). With the setting on and the window
 * wider than tall, pages show in pairs, 1-2, 3-4 and so on, and each turn
 * moves on a pair. An odd last page shows alone. Half-page turns don't
 * apply. These are the rules alone; the viewer draws them.
 */
import type { PageShape } from './half-turn';

/** The first page of the pair holding `page`. */
export function pairStart(page: number): number {
  return page % 2 === 1 ? page : page - 1;
}

/** The pair after the one holding `page`, or 'end' past the last page. */
export function nextPair(page: number, pageCount: number): number | 'end' {
  const next = pairStart(page) + 2;
  return next > pageCount ? 'end' : next;
}

/** The pair before the one holding `page`, or 'start' before the first. */
export function previousPair(page: number): number | 'start' {
  const previous = pairStart(page) - 2;
  return previous < 1 ? 'start' : previous;
}

/** The second page of the pair starting at `first`, if there is one. */
export function partner(first: number, pageCount: number): number | null {
  return first + 1 <= pageCount ? first + 1 : null;
}

/** Whether pages pair up: the setting is on and the space is wider than tall. */
export function pairing(on: boolean, width: number, height: number): boolean {
  return on && width > height;
}

/** Sizes for one or two pages in a box, both at the same height. */
export interface Spread {
  height: number;
  widths: number[];
}

/**
 * Fit pages side by side into a box at one height: as tall as the box
 * allows, unless their widths together would overflow it. Pages of
 * different shapes keep their own proportions.
 */
export function fitSpread(pages: readonly PageShape[], boxWidth: number, boxHeight: number): Spread {
  const ratio = pages.reduce((sum, page) => sum + page.width / page.height, 0);
  const height = Math.min(boxHeight, boxWidth / ratio);
  return { height, widths: pages.map((page) => (page.width / page.height) * height) };
}
