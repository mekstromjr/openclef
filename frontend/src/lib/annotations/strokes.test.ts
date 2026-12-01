import { describe, expect, it } from 'vitest';
import {
  MAX_POINTS_PER_STROKE,
  UNDO_LIMIT,
  changed,
  erase,
  finished,
  history,
  pathData,
  rebased,
  redo,
  simplify,
  toPage,
  touches,
  undo,
  type Stroke
} from './strokes';

const letter = { width: 612, height: 792 };
const pen = (points: number[], width = 1.6): Stroke => ({ tool: 'pen', color: 'black', width, points });

describe('toPage', () => {
  // The page drawn at half size, 100 px from the left and 50 from the top.
  const box = { left: 100, top: 50, width: 306, height: 396 } as DOMRect;
  it('maps the screen to page units, whatever size the page is drawn at', () => {
    expect(toPage(100, 50, box, letter)).toEqual([0, 0]);
    expect(toPage(406, 446, box, letter)).toEqual([612, 792]);
    expect(toPage(253, 248, box, letter)).toEqual([306, 396]);
    // The same spot on a page drawn twice as large.
    const large = { left: 0, top: 0, width: 1224, height: 1584 } as DOMRect;
    expect(toPage(612, 792, large, letter)).toEqual([306, 396]);
  });
  it('keeps a stroke that runs off the page on its edge', () => {
    expect(toPage(0, 1000, box, letter)).toEqual([0, 792]);
  });
  it('rounds to a tenth of a unit', () => {
    expect(toPage(100.123, 50, box, letter)[0]).toBe(0.2);
  });
});

describe('simplify', () => {
  it('drops points on a straight line and keeps the corners', () => {
    expect(simplify([0, 0, 1, 0, 2, 0, 3, 0, 3, 1, 3, 2])).toEqual([0, 0, 3, 0, 3, 2]);
  });
  it('keeps a wobble larger than the tolerance', () => {
    expect(simplify([0, 0, 5, 2, 10, 0], 1)).toEqual([0, 0, 5, 2, 10, 0]);
    expect(simplify([0, 0, 5, 0.2, 10, 0], 1)).toEqual([0, 0, 10, 0]);
  });
});

describe('finished', () => {
  it('turns a tap into a dot', () => {
    expect(finished(pen([4, 5]))?.points).toEqual([4, 5, 4, 5]);
    expect(finished(pen([4, 5, 4, 5, 4, 5]))?.points).toEqual([4, 5, 4, 5]);
  });
  it('keeps nothing from an empty stroke', () => {
    expect(finished(pen([]))).toBeNull();
  });
  it('stays within what the server accepts', () => {
    const zigzag = Array.from({ length: MAX_POINTS_PER_STROKE + 50 }, (_, i) => [i % 600, (i % 2) * 50]).flat();
    expect(finished(pen(zigzag))!.points.length).toBe(MAX_POINTS_PER_STROKE * 2);
  });
});

describe('pathData', () => {
  it('draws a line, and curves through midpoints', () => {
    expect(pathData([0, 0, 10, 10])).toBe('M0 0 L10 10');
    expect(pathData([0, 0, 10, 0, 10, 10])).toBe('M0 0 Q10 0 10 5 L10 10');
  });
});

describe('erase', () => {
  const across = pen([0, 100, 200, 100]);
  const dot = pen([50, 50, 50, 50], 2);
  it('removes the whole stroke it touches, and only that one', () => {
    expect(erase([across, dot], 120, 104, 4)).toEqual([dot]);
    expect(erase([across, dot], 52, 52, 2)).toEqual([across]);
  });
  it('counts the stroke width', () => {
    const thick = pen([0, 0, 100, 0], 12);
    expect(touches(thick, 50, 9, 3)).toBe(true);
    expect(touches(thick, 50, 9.5, 3)).toBe(false);
  });
  it('changes nothing when it misses', () => {
    const strokes = [across, dot];
    expect(erase(strokes, 300, 300, 4)).toBe(strokes);
  });
  it('stops at the ends of a line, not along its extension', () => {
    expect(touches(pen([0, 0, 10, 0]), 13, 0, 1)).toBe(false);
    expect(touches(pen([0, 0, 10, 0]), -3, 0, 1)).toBe(false);
  });
  it('reaches the last segment of a stroke', () => {
    expect(touches(pen([0, 0, 10, 0, 10, 100]), 10, 95, 1)).toBe(true);
  });
});

describe('history', () => {
  const a = [pen([0, 0, 1, 1])];
  const b = [...a, pen([5, 5, 6, 6])];
  it('undoes and redoes', () => {
    let state = changed(history([]), a);
    state = changed(state, b);
    state = undo(state);
    expect(state.present).toBe(a);
    state = redo(state);
    expect(state.present).toBe(b);
    expect(undo(undo(undo(state))).present).toEqual([]);
  });
  it('forgets what was undone once something new is drawn', () => {
    const state = changed(undo(changed(changed(history([]), a), b)), []);
    expect(state.future).toEqual([]);
  });
  it('keeps a bounded number of steps', () => {
    let state = history([]);
    for (let i = 0; i < UNDO_LIMIT + 10; i++) state = changed(state, [pen([i, i, i, i])]);
    expect(state.past.length).toBe(UNDO_LIMIT);
  });
});

describe('rebased', () => {
  const one = pen([1, 1, 2, 2]);
  const two = pen([3, 3, 4, 4]);
  const three = pen([5, 5, 6, 6]);
  const four = pen([7, 7, 8, 8]);
  it("keeps the other device's work and this one's", () => {
    // Both started from [one, two]. Here: erased one, drew three.
    // There: drew four.
    expect(rebased([one, two], [two, three], [one, two, four])).toEqual([two, four, three]);
  });
  it("doesn't add twice what an earlier save already stored", () => {
    // This device saved [two, three], the answer was lost, so it still
    // thinks the server has [one, two].
    expect(rebased([one, two], [two, three], [two, three])).toEqual([two, three]);
  });
  it('drops what the other device erased, unless drawn again here', () => {
    expect(rebased([one, two], [one, two], [one])).toEqual([one]);
  });
});
