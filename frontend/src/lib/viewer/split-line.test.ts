import { describe, expect, it } from 'vitest';
import { HALF, chooseSplit, gapsFromRows, inkByRow, type Gap } from './split-line';

/** RGBA rows: each string is one row, '#' ink, '.' paper, ' ' transparent
 * (black, as an unpainted canvas reads), 'g' a light grey that still counts
 * as paper, 'm' magenta ink. */
function image(rows: string[]): { data: Uint8ClampedArray; width: number } {
  const width = rows[0].length;
  const data = new Uint8ClampedArray(width * rows.length * 4);
  rows.forEach((row, y) =>
    [...row].forEach((cell, x) => {
      const value = cell === '#' || cell === ' ' ? 0 : cell === 'g' ? 250 : 255;
      const pixel = cell === 'm' ? [255, 0, 255] : [value, value, value];
      data.set([...pixel, cell === ' ' ? 0 : 255], (y * width + x) * 4);
    })
  );
  return { data, width };
}

describe('inkByRow', () => {
  it('counts dark pixels in each row', () => {
    const { data, width } = image(['#..#', '....', '.#..']);
    expect([...inkByRow(data, width, 3)]).toEqual([2, 0, 1]);
  });

  it('treats light grey and transparent pixels as paper', () => {
    const { data, width } = image(['gg  ', 'g# .']);
    expect([...inkByRow(data, width, 2)]).toEqual([0, 1]);
  });

  it('weighs colour channels as the eye does', () => {
    const { data, width } = image(['m...']);
    expect([...inkByRow(data, width, 1)]).toEqual([1]);
  });

  it('counts a pixel just darker than paper as ink', () => {
    const data = new Uint8ClampedArray([244, 244, 244, 255, 245, 245, 245, 255]);
    expect([...inkByRow(data, 2, 1)]).toEqual([1]);
  });
});

describe('gapsFromRows', () => {
  it('finds bands of empty rows as fractions of the page', () => {
    // rows 10.. of a 100-row page: ink, 3 empty, ink, 2 empty (too short), ink, 4 empty to the end
    const ink = [5, 0, 0, 0, 7, 0, 0, 1, 0, 0, 0, 0];
    expect(gapsFromRows(ink, 10, 100, 3)).toEqual([
      { start: 0.11, end: 0.14 },
      { start: 0.18, end: 0.22 }
    ]);
  });

  it('keeps a band exactly as tall as the minimum', () => {
    expect(gapsFromRows([1, 0, 0, 1], 0, 4, 2)).toEqual([{ start: 0.25, end: 0.75 }]);
  });

  it('finds nothing on a page with ink in every row', () => {
    expect(gapsFromRows([1, 2, 3], 0, 3, 1)).toEqual([]);
  });
});

/** A gap `points` tall (on a 792-point page) centred at `at`. */
const gap = (at: number, points: number): Gap => ({ start: at - points / 792 / 2, end: at + points / 792 / 2 });
const PAGE = 792;

describe('chooseSplit', () => {
  it('splits at half when the gaps are unknown or there are none', () => {
    expect(chooseSplit(null, [gap(0.5, 20)], PAGE)).toEqual(HALF);
    expect(chooseSplit([], [gap(0.5, 20)], PAGE)).toEqual(HALF);
  });

  it('ignores gaps outside the middle of the page', () => {
    expect(chooseSplit([gap(0.25, 30), gap(0.75, 30)], [gap(0.5, 20)], PAGE)).toEqual(HALF);
  });

  it('takes gaps at the edges of the window', () => {
    expect(chooseSplit([gap(0.3, 20)], [gap(0.3, 20)], PAGE).top).toBeCloseTo(0.3);
    expect(chooseSplit([gap(0.7, 20)], [gap(0.7, 20)], PAGE).top).toBeCloseTo(0.7);
  });

  it('ignores slivers shorter than the minimum', () => {
    expect(chooseSplit([gap(0.45, 3)], [gap(0.45, 20)], PAGE)).toEqual(HALF);
  });

  it('takes the gap nearest the middle', () => {
    const split = chooseSplit([gap(0.35, 20), gap(0.55, 20)], [gap(0.55, 20)], PAGE);
    expect(split.top).toBeCloseTo(0.55);
  });

  it('prefers a tall gap to a small one nearer the middle', () => {
    const split = chooseSplit([gap(0.5, 6), gap(0.62, 12)], [gap(0.62, 20), gap(0.5, 20)], PAGE);
    expect(split.top).toBeCloseTo(0.62);
  });

  it('falls back to a small gap when no tall one is in the window', () => {
    const split = chooseSplit([gap(0.45, 6)], [gap(0.45, 20)], PAGE);
    expect(split.top).toBeCloseTo(0.45);
  });

  it('takes the small gap nearest the middle', () => {
    const split = chooseSplit([gap(0.35, 6), gap(0.53, 6)], [gap(0.53, 20)], PAGE);
    expect(split.top).toBeCloseTo(0.53);
  });

  it('shows this page from the same line when it has a gap there', () => {
    const split = chooseSplit([gap(0.5, 20)], [gap(0.5, 30)], PAGE);
    expect(split.from).toBeCloseTo(split.top);
  });

  it('blanks this page down to its next gap', () => {
    const below = gap(0.6, 20);
    const split = chooseSplit([gap(0.5, 20)], [gap(0.3, 20), below], PAGE);
    expect(split.top).toBeCloseTo(0.5);
    expect(split.from).toBeCloseTo(below.start);
  });

  it('ignores slivers on this page', () => {
    const below = gap(0.6, 20);
    const split = chooseSplit([gap(0.5, 20)], [gap(0.52, 3), below], PAGE);
    expect(split.from).toBeCloseTo(below.start);
  });

  it('blanks up to about one line of music, no more', () => {
    const near = chooseSplit([gap(0.5, 20)], [{ start: 0.7, end: 0.72 }], PAGE);
    expect(near.from).toBeCloseTo(0.7);
    const far = chooseSplit([gap(0.5, 20)], [{ start: 0.71, end: 0.73 }], PAGE);
    expect(far.from).toBeCloseTo(far.top);
  });

  it('tries the next candidate when the best one would blank too much', () => {
    // From 0.5 the next gap here is 0.24 down; from 0.65, 0.09.
    const below = gap(0.75, 20);
    const split = chooseSplit([gap(0.5, 20), gap(0.65, 20)], [below], PAGE);
    expect(split.top).toBeCloseTo(0.65);
    expect(split.from).toBeCloseTo(below.start);
  });

  it('cuts this page at the best line when no candidate fits it', () => {
    const split = chooseSplit([gap(0.45, 20), gap(0.4, 20)], [], PAGE);
    expect(split.top).toBeCloseTo(0.45);
    expect(split.from).toBeCloseTo(0.45);
  });

  it('cuts this page when its gaps are unknown', () => {
    const split = chooseSplit([gap(0.48, 20)], null, PAGE);
    expect(split).toEqual({ top: split.top, from: split.top });
    expect(split.top).toBeCloseTo(0.48);
  });
});
