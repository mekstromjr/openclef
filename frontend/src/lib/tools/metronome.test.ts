import { describe, expect, it } from 'vitest';
import { addTap, beatLength, beatsDue, clampBeats, clampTempo, tapTempo } from './metronome';

describe('limits', () => {
  it('keeps tempo and beats in range', () => {
    expect(clampTempo(10)).toBe(30);
    expect(clampTempo(400)).toBe(250);
    expect(clampTempo(96.4)).toBe(96);
    expect(clampTempo(Number.NaN)).toBe(100);
    expect(clampBeats(0)).toBe(1);
    expect(clampBeats(20)).toBe(12);
    expect(clampBeats(Number.NaN)).toBe(4);
    expect(beatLength(120)).toBe(0.5);
  });
});

describe('tap tempo', () => {
  it('reads the tempo from steady taps', () => {
    let taps: number[] = [];
    for (const t of [0, 500, 1000, 1500]) taps = addTap(taps, t);
    expect(tapTempo(taps)).toBe(120);
  });

  it('needs two taps', () => {
    expect(tapTempo(addTap([], 0))).toBeNull();
  });

  it('starts over after a long pause and keeps only recent taps', () => {
    let taps = addTap(addTap([], 0), 400);
    taps = addTap(taps, 10_000);
    expect(taps).toEqual([10_000]);
    for (let i = 1; i <= 10; i++) taps = addTap(taps, 10_000 + i * 600);
    expect(taps).toHaveLength(5);
    expect(tapTempo(taps)).toBe(100);
  });

  it('accepts the slowest tempo but not slower', () => {
    expect(addTap([0], 2000)).toEqual([0, 2000]);
    expect(addTap([0], 2001)).toEqual([2001]);
  });
});

describe('beatsDue', () => {
  it('lists the beats in the window and carries the bar on', () => {
    const { due, next } = beatsDue({ time: 1, index: 2 }, 2.1, 120, 3);
    expect(due).toEqual([
      { time: 1, index: 2 },
      { time: 1.5, index: 0 },
      { time: 2, index: 1 }
    ]);
    expect(next).toEqual({ time: 2.5, index: 2 });
  });

  it('leaves a beat exactly at the window end for the next pass', () => {
    // Booked twice otherwise: once now, and again as the next window's first.
    expect(beatsDue({ time: 2, index: 0 }, 2, 60, 4).due).toEqual([]);
  });

  it('lists nothing before the next beat is due', () => {
    expect(beatsDue({ time: 5, index: 0 }, 4.9, 60, 4).due).toEqual([]);
  });
});
