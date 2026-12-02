/**
 * Half-page turns (openclef#66). With them on, a turn forward first shows
 * the top half of the next page above the bottom half of this one, so a
 * player reads ahead across the turn; the second turn shows the next page
 * whole. Turning back retraces the same steps.
 *
 * A split needs both pages the same size: otherwise, and at the ends of the
 * document, a turn is a whole page. These are the rules alone; the viewer
 * draws them.
 */

/** Where the viewer is. `split`: the top half of `page + 1` is shown above
 * the bottom half of `page`. */
export interface Position {
  page: number;
  split: boolean;
}

export interface PageShape {
  width: number;
  height: number;
}

/** Whether `page` and `page + 1` can share the screen. */
export type CanSplit = (page: number) => boolean;

/** The next position, or 'end' when there's no page after this one. */
export function forward(at: Position, pageCount: number, halfTurns: boolean, canSplit: CanSplit): Position | 'end' {
  if (at.split) return { page: at.page + 1, split: false };
  if (at.page >= pageCount) return 'end';
  if (halfTurns && canSplit(at.page)) return { page: at.page, split: true };
  return { page: at.page + 1, split: false };
}

/** The previous position, or 'start' when there's no page before this one. */
export function back(at: Position, halfTurns: boolean, canSplit: CanSplit): Position | 'start' {
  if (at.split) return { page: at.page, split: false };
  if (at.page <= 1) return 'start';
  if (halfTurns && canSplit(at.page - 1)) return { page: at.page - 1, split: true };
  return { page: at.page - 1, split: false };
}

/** Same size and orientation, to within a point (PDF units): scanned or
 * exported pages of one score often differ by a fraction. */
export function sameShape(a: PageShape | undefined, b: PageShape | undefined): boolean {
  if (!a || !b) return false;
  return Math.abs(a.width - b.width) <= 1 && Math.abs(a.height - b.height) <= 1;
}
