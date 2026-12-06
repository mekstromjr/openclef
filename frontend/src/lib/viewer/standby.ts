/**
 * Pieces kept open beside the one on screen, in the setlist player
 * (openclef#90). The next piece is opened ahead, its flow loaded and the
 * page it opens on drawn, so turning past the end shows it at once. The
 * piece just left stays open with its last page drawn, so turning back
 * past the start is instant too. Only the pieces either side are kept.
 */

/** A piece either side of the one on screen, as the player names it. */
export interface Neighbour {
  /** The viewer `url` this piece will open with (fragment included). */
  url: string;
  partId: string | null;
  /** Its PDF, already being fetched, if the player has it: asked for
   * when the piece is opened ahead, not when the neighbours are named. */
  bytes?: () => Promise<ArrayBuffer> | null;
  /** False: open it ahead, but don't draw its page. A scan whose lighter
   * copy isn't made yet can take more memory to draw than a tablet has,
   * and would fail during the piece before it. */
  drawAhead?: boolean;
}

export interface Neighbours {
  next?: Neighbour | null;
  previous?: Neighbour | null;
}

/** The urls worth keeping open now. */
export function wanted(neighbours: Neighbours | null | undefined): Set<string> {
  return new Set([neighbours?.next?.url, neighbours?.previous?.url].filter((url): url is string => !!url));
}

/** Of the pieces held open, the ones to close: no longer either side. */
export function toClose(held: Iterable<string>, neighbours: Neighbours | null | undefined): string[] {
  const keep = wanted(neighbours);
  return [...held].filter((url) => !keep.has(url));
}

/** Whether to start opening the next piece: there is one, and it isn't
 * already open, being opened, or the piece on screen. */
export function shouldPrepare(
  next: Neighbour | null | undefined,
  held: Iterable<string>,
  preparing: string | null,
  current: string | null
): next is Neighbour {
  if (!next) return false;
  return next.url !== current && next.url !== preparing && ![...held].includes(next.url);
}

/** Pages of a piece being left worth keeping drawn: the ones on screen
 * (two for a half turn or a pair), where turning back lands. */
export function keptPages(page: number, alsoNext: boolean, pageCount: number): number[] {
  return alsoNext && page + 1 <= pageCount ? [page, page + 1] : [page];
}
