import { describe, expect, it } from 'vitest';
import { back, forward, sameShape, type Position } from './half-turn';

const whole = (page: number): Position => ({ page, split: false });
const split = (page: number): Position => ({ page, split: true });
const always = () => true;
const never = () => false;

describe('forward', () => {
  it('splits first, then shows the next page whole', () => {
    expect(forward(whole(3), 10, true, always)).toEqual(split(3));
    expect(forward(split(3), 10, true, always)).toEqual(whole(4));
  });

  it('turns whole pages when half turns are off', () => {
    expect(forward(whole(3), 10, false, always)).toEqual(whole(4));
  });

  it('turns a whole page when the two pages differ in shape', () => {
    expect(forward(whole(3), 10, true, never)).toEqual(whole(4));
  });

  it('asks about this page and the next', () => {
    const asked: number[] = [];
    forward(whole(3), 10, true, (page) => (asked.push(page), true));
    expect(asked).toEqual([3]);
  });

  it('ends on the last page, never splitting past it', () => {
    expect(forward(whole(10), 10, true, always)).toBe('end');
    expect(forward(split(9), 10, true, always)).toEqual(whole(10));
  });

  it('turns to the last page from the one before', () => {
    expect(forward(whole(9), 10, false, always)).toEqual(whole(10));
  });
});

describe('back', () => {
  it('retraces a split', () => {
    expect(back(whole(4), true, always)).toEqual(split(3));
    expect(back(split(3), true, always)).toEqual(whole(3));
  });

  it('turns whole pages when half turns are off', () => {
    expect(back(whole(4), false, always)).toEqual(whole(3));
  });

  it('turns a whole page back when the two pages differ in shape', () => {
    expect(back(whole(4), true, never)).toEqual(whole(3));
  });

  it('asks about the previous page and this one', () => {
    const asked: number[] = [];
    back(whole(4), true, (page) => (asked.push(page), true));
    expect(asked).toEqual([3]);
  });

  it('starts at the first page', () => {
    expect(back(whole(1), true, always)).toBe('start');
    expect(back(split(1), true, always)).toEqual(whole(1));
  });

  it('turns back to the first page from the second', () => {
    expect(back(whole(2), false, always)).toEqual(whole(1));
  });

  it('undoes what forward did', () => {
    let at: Position = whole(1);
    const path: Position[] = [at];
    for (let i = 0; i < 4; i++) {
      const next = forward(at, 3, true, always);
      if (next === 'end') break;
      path.push((at = next));
    }
    expect(path).toEqual([whole(1), split(1), whole(2), split(2), whole(3)]);
    const backwards: Position[] = [at];
    for (let i = 0; i < 4; i++) {
      const previous = back(at, true, always);
      if (previous === 'start') break;
      backwards.push((at = previous));
    }
    expect(backwards).toEqual([...path].reverse());
  });
});

describe('sameShape', () => {
  it('accepts pages within a point of each other', () => {
    expect(sameShape({ width: 612, height: 792 }, { width: 612.6, height: 791.2 })).toBe(true);
    expect(sameShape({ width: 612, height: 792 }, { width: 613, height: 793 })).toBe(true);
  });

  it('refuses a different size or a turned page', () => {
    expect(sameShape({ width: 612, height: 792 }, { width: 595, height: 842 })).toBe(false);
    expect(sameShape({ width: 612, height: 792 }, { width: 612, height: 794 })).toBe(false);
    expect(sameShape({ width: 612, height: 792 }, { width: 614, height: 792 })).toBe(false);
    expect(sameShape({ width: 612, height: 792 }, { width: 792, height: 612 })).toBe(false);
  });

  it('refuses a page whose size is not known yet', () => {
    expect(sameShape({ width: 612, height: 792 }, undefined)).toBe(false);
    expect(sameShape(undefined, { width: 612, height: 792 })).toBe(false);
  });
});
