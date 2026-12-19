import { describe, expect, it } from 'vitest';
import {
  playing,
  backStep,
  backToOrder,
  formatFlow,
  forwardStep,
  isPlain,
  jumpsAfter,
  ordinal,
  parseFlow,
  repeatOrder,
  sequence,
  skipOrder,
  stepOf,
  timeThrough,
  type Segment,
  type Step
} from './flow';

const always = () => true;
const never = () => false;
const dcAlCoda: Segment[] = [
  [1, 4],
  [1, 2],
  [5, 8]
];

describe('sequence', () => {
  it('is every page with no flow', () => {
    expect(sequence([], 4)).toEqual([1, 2, 3, 4]);
  });

  it('plays the ranges in order', () => {
    expect(sequence(dcAlCoda, 8)).toEqual([1, 2, 3, 4, 1, 2, 5, 6, 7, 8]);
    expect(
      sequence(
        [
          [1, 3],
          [2, 3],
          [2, 3],
          [4, 4]
        ],
        4
      )
    ).toEqual([1, 2, 3, 2, 3, 2, 3, 4]);
  });
});

describe('parseFlow and formatFlow', () => {
  it('reads ranges and single pages, with commas or spaces', () => {
    expect(parseFlow('1-4, 1-2, 5-8', 8)).toEqual({ segments: dcAlCoda });
    expect(parseFlow(' 1-3 2–3 ;4 ', 4)).toEqual({
      segments: [
        [1, 3],
        [2, 3],
        [4, 4]
      ]
    });
    expect(parseFlow('', 4)).toEqual({ segments: [] });
  });

  it('refuses pages outside the part, backwards ranges and junk', () => {
    expect(parseFlow('1-9', 8)).toEqual({ error: 'Pages run from 1 to 8.' });
    expect(parseFlow('0', 8)).toEqual({ error: 'Pages run from 1 to 8.' });
    expect(parseFlow('5-3', 8)).toHaveProperty('error');
    expect(parseFlow('1-4, coda', 8)).toHaveProperty('error');
  });

  it('writes it back the way it reads', () => {
    expect(formatFlow(dcAlCoda)).toBe('1-4, 1-2, 5-8');
    expect(
      formatFlow([
        [3, 3],
        [5, 6]
      ])
    ).toBe('3, 5-6');
  });

  it('knows an order that is just every page', () => {
    expect(isPlain([[1, 8]], 8)).toBe(true);
    expect(
      isPlain(
        [
          [1, 4],
          [5, 8]
        ],
        8
      )
    ).toBe(true);
    expect(isPlain(dcAlCoda, 8)).toBe(false);
    expect(isPlain([[1, 7]], 8)).toBe(false);
  });
});

describe('turning through a D.C. al Coda', () => {
  const pages = sequence(dcAlCoda, 8);

  it('goes 1 2 3 4 1 2 5 6 7 8 and ends', () => {
    let at: Step | 'end' = { step: 0, split: false };
    const seen = [pages[0]];
    for (;;) {
      at = forwardStep(at, pages, false, always);
      if (at === 'end') break;
      seen.push(pages[at.step]);
    }
    expect(seen).toEqual([1, 2, 3, 4, 1, 2, 5, 6, 7, 8]);
  });

  it('goes back the same way and stops at the start', () => {
    let at: Step | 'start' = { step: pages.length - 1, split: false };
    const seen = [pages[at.step]];
    for (;;) {
      at = backStep(at, pages, false, always);
      if (at === 'start') break;
      seen.push(pages[at.step]);
    }
    expect(seen).toEqual([8, 7, 6, 5, 2, 1, 4, 3, 2, 1]);
  });

  it('half-turns only between consecutive pages: a jump is whole', () => {
    // On page 4 (step 3) the next is page 1: a whole turn even with half turns.
    expect(forwardStep({ step: 3, split: false }, pages, true, always)).toEqual({ step: 4, split: false });
    // On page 1 (step 0) the next is page 2: half first.
    expect(forwardStep({ step: 0, split: false }, pages, true, always)).toEqual({ step: 0, split: true });
    expect(forwardStep({ step: 0, split: true }, pages, true, always)).toEqual({ step: 1, split: false });
    // Pages of different sizes never split.
    expect(forwardStep({ step: 0, split: false }, pages, true, never)).toEqual({ step: 1, split: false });
    // Back across the jump (page 1 after page 4) is whole; back to a consecutive page halves.
    expect(backStep({ step: 4, split: false }, pages, true, always)).toEqual({ step: 3, split: false });
    expect(backStep({ step: 1, split: false }, pages, true, always)).toEqual({ step: 0, split: true });
    expect(backStep({ step: 0, split: true }, pages, true, always)).toEqual({ step: 0, split: false });
  });

  it('counts the times through a page and marks jumps', () => {
    expect(timeThrough(pages, 0)).toBe(1);
    expect(timeThrough(pages, 4)).toBe(2);
    expect(timeThrough(pages, 6)).toBe(1);
    expect(jumpsAfter(pages, 3)).toBe(true);
    expect(jumpsAfter(pages, 5)).toBe(true);
    expect(jumpsAfter(pages, 0)).toBe(false);
    expect(jumpsAfter(pages, pages.length - 1)).toBe(false);
  });
});

describe('stepOf', () => {
  const pages = sequence(dcAlCoda, 8);
  it('finds a page ahead of where you are, else anywhere, else the nearest', () => {
    expect(stepOf(pages, 2)).toBe(1);
    expect(stepOf(pages, 2, 3)).toBe(5);
    expect(stepOf(pages, 3, 6)).toBe(2);
    expect(
      stepOf(
        sequence(
          [
            [1, 2],
            [5, 8]
          ],
          8
        ),
        3
      )
    ).toBe(1);
  });
});

describe('helpers', () => {
  it('repeat a range, skip a range, go back with or without a coda', () => {
    expect(repeatOrder(4, 2, 3, 3)).toEqual([
      [1, 1],
      [2, 3],
      [2, 3],
      [2, 3],
      [4, 4]
    ]);
    expect(repeatOrder(3, 1, 3, 2)).toEqual([
      [1, 3],
      [1, 3]
    ]);
    expect(skipOrder(262, 21, 22)).toEqual([
      [1, 20],
      [23, 262]
    ]);
    expect(skipOrder(8, 1, 2)).toEqual([[3, 8]]);
    expect(backToOrder(8, 4, 1)).toEqual([
      [1, 4],
      [1, 8]
    ]);
    expect(backToOrder(8, 4, 1, 2, 5)).toEqual(dcAlCoda);
  });

  it('writes ordinals', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22].map(ordinal)).toEqual([
      '1st',
      '2nd',
      '3rd',
      '4th',
      '11th',
      '12th',
      '13th',
      '21st',
      '22nd'
    ]);
  });
});

describe('switching a flow off (openclef#88)', () => {
  const flow: [number, number][] = [
    [1, 4],
    [1, 2],
    [5, 8]
  ];
  it('plays the flow while on, page order while off, and keeps it', () => {
    expect(playing({ segments: flow, enabled: true })).toEqual(flow);
    expect(playing({ segments: flow, enabled: false })).toEqual([]);
    // Saved before switching existed: on.
    expect(playing({ segments: flow })).toEqual(flow);
  });
});
