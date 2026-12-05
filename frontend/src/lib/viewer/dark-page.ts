/**
 * Dark scores (openclef#41): white notes on black paper, coloured marks
 * kept in their colours.
 *
 * Each pixel's lightness is turned over and its hue and saturation kept:
 * every channel moves by 255 - max - min, the same for all three. A grey
 * becomes its opposite (paper black, ink white, the soft edges of each
 * in between); pure red stays red; a pale yellow highlight turns a deeper
 * yellow. It is HSL's L -> 1 - L, without leaving RGB.
 *
 * Pages are turned over once, when they render. A device too slow for that
 * falls back to a CSS filter on the page (`invert(1) hue-rotate(180deg)`),
 * which the browser draws: colours shift a little, but turns stay quick.
 */

/** Turn over the lightness of RGBA pixels, in place. Alpha is kept. */
export function darkenPixels(data: Uint8ClampedArray): void {
  for (let index = 0; index < data.length; index += 4) {
    const red = data[index];
    const green = data[index + 1];
    const blue = data[index + 2];
    const shift = 255 - Math.max(red, green, blue) - Math.min(red, green, blue);
    data[index] = red + shift;
    data[index + 1] = green + shift;
    data[index + 2] = blue + shift;
  }
}

/** The same for a `#rrggbb` colour: notes drawn over a dark page. */
export function darkColor(hex: string): string {
  const value = Number.parseInt(hex.slice(1), 16);
  const channels = [(value >> 16) & 255, (value >> 8) & 255, value & 255];
  const shift = 255 - Math.max(...channels) - Math.min(...channels);
  return '#' + channels.map((channel) => (channel + shift).toString(16).padStart(2, '0')).join('');
}

/** Slower than this on average, and pages are darkened by the filter. */
export const BUDGET_MS = 250;
/** How many of the latest pages the average covers. */
export const RECENT = 3;

/**
 * Times taken to darken pages, to decide when the device is too slow for
 * it. Only the darkening is timed: it is what the filter saves. Once slow,
 * it stays slow for the session.
 */
export class DarkBudget {
  #times: number[] = [];
  #slow = false;

  get slow(): boolean {
    return this.#slow;
  }

  record(ms: number): void {
    this.#times = [...this.#times, ms].slice(-RECENT);
    if (this.#times.length < RECENT) return;
    const average = this.#times.reduce((sum, time) => sum + time, 0) / this.#times.length;
    if (average > BUDGET_MS) this.#slow = true;
  }
}

/** How a page is drawn: as printed, darkened pixel by pixel, or darkened
 * by the filter. */
export type PageLook = 'light' | 'dark' | 'filter';

export function pageLook(dark: boolean, slow: boolean): PageLook {
  if (!dark) return 'light';
  return slow ? 'filter' : 'dark';
}
