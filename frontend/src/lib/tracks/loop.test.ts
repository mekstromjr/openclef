import { describe, expect, it } from 'vitest';
import { MIN_LOOP, NO_LOOP, looping, setA, setB, wrap } from './loop';

describe('the A-B loop', () => {
  it('needs both ends to loop', () => {
    expect(looping(NO_LOOP)).toBe(false);
    expect(looping(setA(NO_LOOP, 10))).toBe(false);
    expect(looping(setB(setA(NO_LOOP, 10), 20))).toBe(true);
    expect(looping({ a: null, b: 20 })).toBe(false);
  });

  it('jumps back to A once playback reaches B, not before', () => {
    const loop = setB(setA(NO_LOOP, 10), 20);
    expect(wrap(loop, 19.9)).toBeNull();
    expect(wrap(loop, 20)).toBe(10);
    expect(wrap(loop, 25)).toBe(10); // a seek past B lands back at A
    expect(wrap(NO_LOOP, 25)).toBeNull();
    expect(wrap(setA(NO_LOOP, 10), 25)).toBeNull();
  });

  it('starts at the beginning when B comes first', () => {
    expect(setB(NO_LOOP, 8)).toEqual({ a: 0, b: 8 });
  });

  it('refuses a B before or too close to A', () => {
    const a = setA(NO_LOOP, 10);
    expect(setB(a, 9)).toBe(a);
    expect(setB(a, 10 + MIN_LOOP - 0.01)).toBe(a);
    expect(setB(a, 10 + MIN_LOOP)).toEqual({ a: 10, b: 10 + MIN_LOOP });
  });

  it('keeps B when A moves earlier, drops it when A moves past it', () => {
    const loop = setB(setA(NO_LOOP, 10), 20);
    expect(setA(loop, 5)).toEqual({ a: 5, b: 20 });
    expect(setA(loop, 19.8)).toEqual({ a: 19.8, b: null });
    expect(setA(loop, 25)).toEqual({ a: 25, b: null });
  });

  it("doesn't put A before the start", () => {
    expect(setA(NO_LOOP, -1)).toEqual({ a: 0, b: null });
  });
});
