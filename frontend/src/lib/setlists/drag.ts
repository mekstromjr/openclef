/**
 * Dragging a setlist entry to a new place (openclef#74): where it lands,
 * and how far the rows it passes slide to make room. Pure, so the rules
 * can be tested without a pointer; the page measures the rows when the
 * drag starts and feeds the pointer's position in.
 *
 * Positions are page coordinates (client + scroll), so the list can
 * scroll during a drag without the measurements going stale.
 */

/** A row as measured when the drag started. */
export interface Row {
  top: number;
  height: number;
}

/**
 * The index the dragged row lands at: after every other row whose middle
 * the dragged row's middle has passed. `centre` is where the middle of the
 * dragged row is now.
 */
export function landingIndex(rows: readonly Row[], from: number, centre: number): number {
  let index = 0;
  rows.forEach((row, position) => {
    if (position !== from && row.top + row.height / 2 < centre) index++;
  });
  return index;
}

/**
 * How far row `index` slides while the row at `from` is held over `to`:
 * the rows between them move up or down by the dragged row's height plus
 * the gap between rows. The dragged row itself (never in either range)
 * follows the pointer.
 */
export function slide(index: number, from: number, to: number, step: number): number {
  if (from < to && index > from && index <= to) return -step;
  if (from > to && index >= to && index < from) return step;
  return 0;
}

/**
 * Scroll speed near the top or bottom edge of the window, in pixels per
 * frame: none outside the edge zone, faster the deeper into it.
 */
export function edgeScroll(clientY: number, viewportHeight: number, zone: number, maxSpeed: number): number {
  if (clientY < zone) return -Math.ceil(maxSpeed * Math.min(1, (zone - clientY) / zone));
  if (clientY > viewportHeight - zone) {
    return Math.ceil(maxSpeed * Math.min(1, (clientY - (viewportHeight - zone)) / zone));
  }
  return 0;
}
