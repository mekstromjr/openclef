/**
 * Where a half-page turn splits the screen (openclef#70). Instead of
 * exactly half, the split falls in a gap between lines of music (systems),
 * so no staff is cut in two.
 *
 * A gap is a band of rows with no ink across the whole width of the page.
 * Such a row can never cross a staff (its lines are ink), and inside one
 * line of music the barline or brace that joins the staves crosses every
 * row, so these bands are, almost always, the space between lines of music.
 * A scan with grey paper or specks has no completely empty rows, and a
 * very dense page none near the middle: those split at half, as before.
 * Clean black-and-white scans have white paper and split like any page.
 *
 * The thresholds come from the eight Mutopia demo scores, rendered at 40,
 * 72 and 144 dpi (the gaps agreed at all three):
 * - lines of music sit about a fifth of the page apart, so a window over
 *   the middle 40% always held at least one gap between them;
 * - the smallest gap between lines of music was 11 points, gaps inside a
 *   title block or a dense page 4 to 8 points.
 *
 * All positions are fractions of the page's height, so two pages rendered
 * a pixel apart in size still line up.
 */

/** A band of empty rows, as fractions of the page height. */
export interface Gap {
  start: number;
  end: number;
}

/** Where the screen splits: the next page shows above `top`, this page
 * from `from` down. Rows between the two are left blank (paper). */
export interface Split {
  top: number;
  from: number;
}

export const HALF: Split = { top: 0.5, from: 0.5 };

/** A pixel lighter than this (0-255 luminance) is paper. Vector pages
 * render on pure white; antialiasing lightens thin lines but, at the
 * scales measured, never above this. */
export const PAPER_LEVEL = 245;
/** The split's line must fall in the middle 40% of the page. */
export const WINDOW: readonly [number, number] = [0.3, 0.7];
/** Bands at least this tall (points) are taken first: the smallest gap
 * between lines of music measured was 11 points. */
export const PREFERRED_GAP_POINTS = 10;
/** Bands shorter than this (points) are ignored. */
export const MIN_GAP_POINTS = 4;
/** At most this much of this page is blanked to reach its next gap: about
 * one line of music. Beyond it, this page is cut at the line instead. */
export const MAX_BLANK = 0.2;
/** The rows that are scanned: the window, plus room below it for this
 * page's gap and the blank band. */
export const SCAN: readonly [number, number] = [0.2, 0.95];

/** Inked pixels in each row of RGBA image data. Transparent pixels count
 * as paper. */
export function inkByRow(data: ArrayLike<number>, width: number, rows: number): Uint32Array {
  const counts = new Uint32Array(rows);
  for (let row = 0; row < rows; row++) {
    let ink = 0;
    for (let offset = row * width * 4, end = offset + width * 4; offset < end; offset += 4) {
      if (data[offset + 3] === 0) continue;
      const luminance = (data[offset] * 299 + data[offset + 1] * 587 + data[offset + 2] * 114) / 1000;
      if (luminance < PAPER_LEVEL) ink++;
    }
    counts[row] = ink;
  }
  return counts;
}

/** Bands of rows with no ink, at least `minRows` tall. `firstRow` is where
 * the counted rows start on a page `height` rows tall. */
export function gapsFromRows(ink: ArrayLike<number>, firstRow: number, height: number, minRows: number): Gap[] {
  const gaps: Gap[] = [];
  let start: number | null = null;
  // One step past the end closes a band that runs to the last row.
  for (let index = 0; index <= ink.length; index++) {
    const empty = ink[index] === 0;
    if (empty && start === null) start = index;
    if (!empty && start !== null) {
      if (index - start >= minRows) gaps.push({ start: (firstRow + start) / height, end: (firstRow + index) / height });
      start = null;
    }
  }
  return gaps;
}

const middle = (gap: Gap) => (gap.start + gap.end) / 2;

/**
 * Choose the split for the next page's gaps over this page's. `pagePoints`
 * is the page height in PDF points. Unknown gaps (null) or none in the
 * window: exactly half.
 *
 * The next page's top part ends in its gap nearest the middle, taller ones
 * first. This page shows from its first gap at or below that line, so
 * none of its music is cut; the rows in between are blank. The first
 * candidate that needs no more than MAX_BLANK of blank wins; failing that,
 * the best candidate, cutting this page at the line.
 */
export function chooseSplit(next: Gap[] | null, current: Gap[] | null, pagePoints: number): Split {
  if (!next) return HALF;
  const points = (gap: Gap) => (gap.end - gap.start) * pagePoints;
  const nearest = (a: Gap, b: Gap) => Math.abs(middle(a) - 0.5) - Math.abs(middle(b) - 0.5);
  const inWindow = next.filter(
    (gap) => middle(gap) >= WINDOW[0] && middle(gap) <= WINDOW[1] && points(gap) >= MIN_GAP_POINTS
  );
  const candidates = [
    ...inWindow.filter((gap) => points(gap) >= PREFERRED_GAP_POINTS).sort(nearest),
    ...inWindow.filter((gap) => points(gap) < PREFERRED_GAP_POINTS).sort(nearest)
  ];
  if (!candidates.length) return HALF;
  for (const candidate of candidates) {
    const top = middle(candidate);
    const below = (current ?? []).find((gap) => gap.end > top && points(gap) >= MIN_GAP_POINTS);
    if (below && below.start - top <= MAX_BLANK) return { top, from: Math.max(top, below.start) };
  }
  const top = middle(candidates[0]);
  return { top, from: top };
}
