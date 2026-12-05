import { describe, expect, it } from 'vitest';
import { fitSpread, nextPair, pairStart, pairing, partner, previousPair } from './two-page';

describe('pairs', () => {
  it('pairs 1-2, 3-4 and so on', () => {
    expect([1, 2, 3, 4, 5, 6].map(pairStart)).toEqual([1, 1, 3, 3, 5, 5]);
  });

  it('moves a pair at a time, from either page of a pair', () => {
    expect(nextPair(1, 7)).toBe(3);
    expect(nextPair(2, 7)).toBe(3);
    expect(nextPair(5, 7)).toBe(7);
    expect(previousPair(4)).toBe(1);
    expect(previousPair(3)).toBe(1);
    expect(previousPair(7)).toBe(5);
  });

  it('stops at the ends', () => {
    expect(nextPair(7, 7)).toBe('end');
    expect(nextPair(5, 6)).toBe('end');
    expect(nextPair(6, 6)).toBe('end');
    expect(previousPair(1)).toBe('start');
    expect(previousPair(2)).toBe('start');
  });

  it('shows an odd last page alone', () => {
    expect(partner(5, 6)).toBe(6);
    expect(partner(7, 7)).toBeNull();
    expect(partner(1, 1)).toBeNull();
  });
});

describe('pairing', () => {
  it('pairs only with the setting on and the space wider than tall', () => {
    expect(pairing(true, 1200, 800)).toBe(true);
    expect(pairing(true, 800, 1200)).toBe(false);
    expect(pairing(true, 800, 800)).toBe(false);
    expect(pairing(false, 1200, 800)).toBe(false);
  });
});

describe('fitSpread', () => {
  const letter = { width: 612, height: 792 };

  it('fills the height when the pages fit across', () => {
    // Two letter pages at 800 tall are 1236 wide together.
    const spread = fitSpread([letter, letter], 1400, 800);
    expect(spread.height).toBe(800);
    expect(spread.widths.map(Math.round)).toEqual([618, 618]);
  });

  it('fits the width when the pages would overflow it', () => {
    const spread = fitSpread([letter, letter], 1000, 800);
    expect(spread.widths[0] + spread.widths[1]).toBeCloseTo(1000);
    expect(spread.height).toBeCloseTo(1000 / ((612 / 792) * 2));
  });

  it('keeps pages of different shapes in proportion at one height', () => {
    const wide = { width: 792, height: 612 };
    const spread = fitSpread([letter, wide], 2000, 600);
    expect(spread.height).toBe(600);
    expect(spread.widths[0]).toBeCloseTo((612 / 792) * 600);
    expect(spread.widths[1]).toBeCloseTo((792 / 612) * 600);
  });

  it('fits a lone page like a single page', () => {
    const spread = fitSpread([letter], 1400, 800);
    expect(spread.height).toBe(800);
    expect(spread.widths[0]).toBeCloseTo((612 / 792) * 800);
  });
});
