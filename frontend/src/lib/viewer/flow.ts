/**
 * Page flows (openclef#86): your own play order for a part, written as page
 * ranges such as "1-4, 1-2, 5-8" (a D.C. al Coda). Next page follows the
 * order instead of counting up. With no flow the order is simply every page.
 *
 * The viewer keeps a `step`, a place in the order, not a page number: the
 * same page can come twice. These are the rules alone; the viewer draws them.
 */
import type { CanSplit } from './half-turn';

/** A page range, 1-based and inclusive. */
export type Segment = [number, number];

/** Where the viewer is in the order. `split`: half-way to the next step. */
/** A flow as the server (or this device's saved copy) gives it. `enabled`
 * false: switched off, pages play in order (openclef#88). Copies saved
 * before switching existed have no `enabled`: they were on. */
export interface SavedFlow {
  segments: Segment[];
  enabled?: boolean;
}

/** The ranges that play: the flow while it's on, else none (page order). */
export function playing(flow: SavedFlow): Segment[] {
  return flow.enabled === false ? [] : flow.segments;
}

export interface Step {
  step: number;
  split: boolean;
}

/** The pages in the order they play. No flow: every page, once. */
export function sequence(segments: readonly Segment[], pageCount: number): number[] {
  if (!segments.length) return Array.from({ length: pageCount }, (_, i) => i + 1);
  return segments.flatMap(([first, last]) => Array.from({ length: last - first + 1 }, (_, i) => first + i));
}

/** "1-4, 1-2, 5-8": ranges, single pages as one number. */
export function formatFlow(segments: readonly Segment[]): string {
  return segments.map(([first, last]) => (first === last ? `${first}` : `${first}-${last}`)).join(', ');
}

export type Parsed = { segments: Segment[] } | { error: string };

/** Read what was typed: ranges and pages separated by commas or spaces.
 * Every page must be in the part; a range must count up. */
export function parseFlow(text: string, pageCount: number): Parsed {
  const tokens = text.split(/[,;\s]+/).filter(Boolean);
  const segments: Segment[] = [];
  for (const token of tokens) {
    const match = /^(\d+)(?:[-–](\d+))?$/.exec(token);
    if (!match) return { error: `“${token}” isn't a page or a range like 3-5.` };
    const first = Number(match[1]);
    const last = match[2] ? Number(match[2]) : first;
    if (first < 1 || last > pageCount) return { error: `Pages run from 1 to ${pageCount}.` };
    if (first > last) return { error: `${token} counts down; write ranges low to high.` };
    segments.push([first, last]);
  }
  return { segments };
}

/** Whether the order is just every page once (no flow needed). */
export function isPlain(segments: readonly Segment[], pageCount: number): boolean {
  const pages = sequence(segments, pageCount);
  return pages.length === pageCount && pages.every((page, i) => page === i + 1);
}

/** The next place in the order, or 'end' past its last page. Half turns
 * happen only between consecutive pages: a jump is a whole turn. */
export function forwardStep(at: Step, pages: readonly number[], halfTurns: boolean, canSplit: CanSplit): Step | 'end' {
  if (at.split) return { step: at.step + 1, split: false };
  if (at.step >= pages.length - 1) return 'end';
  const here = pages[at.step];
  if (halfTurns && pages[at.step + 1] === here + 1 && canSplit(here)) return { step: at.step, split: true };
  return { step: at.step + 1, split: false };
}

/** The previous place in the order, or 'start' before its first page. */
export function backStep(at: Step, pages: readonly number[], halfTurns: boolean, canSplit: CanSplit): Step | 'start' {
  if (at.split) return { step: at.step, split: false };
  if (at.step <= 0) return 'start';
  const before = pages[at.step - 1];
  if (halfTurns && pages[at.step] === before + 1 && canSplit(before)) return { step: at.step - 1, split: true };
  return { step: at.step - 1, split: false };
}

/** Which time through this page `step` is: 1 the first time. */
export function timeThrough(pages: readonly number[], step: number): number {
  let times = 0;
  for (let i = 0; i <= step && i < pages.length; i++) if (pages[i] === pages[step]) times++;
  return times;
}

/** Whether turning on from `step` jumps (the next page isn't the next one). */
export function jumpsAfter(pages: readonly number[], step: number): boolean {
  return step < pages.length - 1 && pages[step + 1] !== pages[step] + 1;
}

/** The place to show `page`: its first time at or after `from`, else its
 * first time at all, else the nearest step. For "go to page". */
export function stepOf(pages: readonly number[], page: number, from = 0): number {
  const ahead = pages.indexOf(page, Math.max(0, from));
  if (ahead >= 0) return ahead;
  const anywhere = pages.indexOf(page);
  if (anywhere >= 0) return anywhere;
  let best = 0;
  pages.forEach((p, i) => {
    if (Math.abs(p - page) < Math.abs(pages[best] - page)) best = i;
  });
  return best;
}

/** "1st", "2nd", "3rd", "4th"... */
export function ordinal(n: number): string {
  const tens = n % 100;
  if (tens >= 11 && tens <= 13) return `${n}th`;
  return `${n}${['th', 'st', 'nd', 'rd'][n % 10] ?? 'th'}`;
}

// --- Helpers for the editor: whole orders for common shapes ---------------

/** Pages `first`-`last` played `times` times in all, the rest once. */
export function repeatOrder(pageCount: number, first: number, last: number, times: number): Segment[] {
  const out: Segment[] = [];
  if (first > 1) out.push([1, first - 1]);
  for (let i = 0; i < times; i++) out.push([first, last]);
  if (last < pageCount) out.push([last + 1, pageCount]);
  return out;
}

/** Every page but `first`-`last`. */
export function skipOrder(pageCount: number, first: number, last: number): Segment[] {
  const out: Segment[] = [];
  if (first > 1) out.push([1, first - 1]);
  if (last < pageCount) out.push([last + 1, pageCount]);
  return out;
}

/** Play to `after`, go back to `backTo`, then play on to the end: a D.C. or
 * D.S. without a coda. With `toCoda` and `coda`, the second time through
 * stops at `toCoda` and jumps to `coda` (D.C./D.S. al Coda). */
export function backToOrder(
  pageCount: number,
  after: number,
  backTo: number,
  toCoda?: number,
  coda?: number
): Segment[] {
  const out: Segment[] = [[1, after]];
  if (toCoda && coda) {
    out.push([backTo, toCoda], [coda, pageCount]);
  } else {
    out.push([backTo, pageCount]);
  }
  return out;
}
