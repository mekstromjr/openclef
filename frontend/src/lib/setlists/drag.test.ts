import { describe, expect, it } from 'vitest';
import { edgeScroll, landingIndex, slide, type Row } from './drag';

// Four rows 60 px tall with 8 px gaps: middles at 30, 98, 166, 234.
const rows: Row[] = [0, 68, 136, 204].map((top) => ({ top, height: 60 }));

describe('landingIndex', () => {
  it('stays put until the middle passes a neighbour', () => {
    expect(landingIndex(rows, 1, 98)).toBe(1);
    expect(landingIndex(rows, 1, 166)).toBe(1);
    expect(landingIndex(rows, 1, 167)).toBe(2);
    expect(landingIndex(rows, 1, 31)).toBe(1);
    expect(landingIndex(rows, 1, 29)).toBe(0);
  });

  it('reaches either end', () => {
    expect(landingIndex(rows, 0, 500)).toBe(3);
    expect(landingIndex(rows, 3, -50)).toBe(0);
  });

  it('ignores the dragged row itself', () => {
    // Row 0 dragged just below its own middle: no other row passed.
    expect(landingIndex(rows, 0, 31)).toBe(0);
    expect(landingIndex(rows, 3, 250)).toBe(3);
  });

  it('works with rows of different heights', () => {
    const mixed: Row[] = [
      { top: 0, height: 40 },
      { top: 48, height: 100 },
      { top: 156, height: 40 }
    ];
    // Row 1's middle is at 98.
    expect(landingIndex(mixed, 0, 97)).toBe(0);
    expect(landingIndex(mixed, 0, 99)).toBe(1);
    expect(landingIndex(mixed, 2, 99)).toBe(2);
    expect(landingIndex(mixed, 2, 97)).toBe(1);
  });
});

describe('slide', () => {
  it('moves the rows passed going down up by one step', () => {
    expect([0, 1, 2, 3].map((index) => slide(index, 0, 2, 68))).toEqual([0, -68, -68, 0]);
  });

  it('moves the rows passed going up down by one step', () => {
    expect([0, 1, 2, 3].map((index) => slide(index, 3, 1, 68))).toEqual([0, 68, 68, 0]);
  });

  it('moves nothing while the row is over its own place', () => {
    expect([0, 1, 2, 3].map((index) => slide(index, 2, 2, 68))).toEqual([0, 0, 0, 0]);
  });
});

describe('edgeScroll', () => {
  it('scrolls only inside the edge zones', () => {
    expect(edgeScroll(400, 800, 60, 20)).toBe(0);
    expect(edgeScroll(60, 800, 60, 20)).toBe(0);
    expect(edgeScroll(740, 800, 60, 20)).toBe(0);
  });

  it('scrolls up near the top and down near the bottom, faster deeper in', () => {
    expect(edgeScroll(30, 800, 60, 20)).toBe(-10);
    expect(edgeScroll(0, 800, 60, 20)).toBe(-20);
    expect(edgeScroll(770, 800, 60, 20)).toBe(10);
    expect(edgeScroll(800, 800, 60, 20)).toBe(20);
  });

  it('never goes past full speed', () => {
    expect(edgeScroll(-200, 800, 60, 20)).toBe(-20);
    expect(edgeScroll(1200, 800, 60, 20)).toBe(20);
  });
});
