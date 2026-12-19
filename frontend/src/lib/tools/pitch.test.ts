import { describe, expect, it } from 'vitest';
import { clampA4, detectPitch, frequencyOf, level, median, midiOf, nearestNote } from './pitch';

const RATE = 44100;

/** A tone made of harmonics (a plain sine is too easy for a tuner). */
function tone(hz: number, { samples = 2048, harmonics = [1, 0.6, 0.4, 0.25], amplitude = 0.4 } = {}): Float32Array {
  const out = new Float32Array(samples);
  for (let i = 0; i < samples; i++) {
    let v = 0;
    harmonics.forEach((weight, h) => (v += weight * Math.sin((2 * Math.PI * hz * (h + 1) * i) / RATE)));
    out[i] = amplitude * v;
  }
  return out;
}

describe('notes', () => {
  it('knows A4 and middle C', () => {
    expect(frequencyOf(69)).toBe(440);
    expect(frequencyOf(60)).toBeCloseTo(261.626, 2);
    expect(frequencyOf(69, 415)).toBe(415);
  });

  it('names the nearest note and how far off it is', () => {
    expect(nearestNote(440)).toEqual({ midi: 69, name: 'A', octave: 4, cents: 0 });
    expect(nearestNote(65.41)).toMatchObject({ name: 'C', octave: 2, cents: 0 });
    // 10 cents sharp of A4.
    expect(nearestNote(440 * 2 ** (10 / 1200)).cents).toBe(10);
    expect(nearestNote(440 * 2 ** (-30 / 1200)).cents).toBe(-30);
    // Past the half-way point it's the next note, flat.
    expect(nearestNote(440 * 2 ** (60 / 1200))).toMatchObject({ name: 'B♭', cents: -40 });
  });

  it('reads against the reference pitch', () => {
    expect(nearestNote(415, 415)).toMatchObject({ name: 'A', cents: 0 });
    expect(nearestNote(415, 440)).toMatchObject({ name: 'A♭', cents: -1 });
  });

  it('builds MIDI numbers from a name and octave', () => {
    expect(midiOf(0, 4)).toBe(60);
    expect(midiOf(9, 4)).toBe(69);
  });

  it('keeps the reference in range', () => {
    expect(clampA4(300)).toBe(415);
    expect(clampA4(500)).toBe(466);
    expect(clampA4(442.4)).toBe(442);
    expect(clampA4(Number.NaN)).toBe(440);
  });
});

describe('detectPitch', () => {
  it.each([65.41, 98, 146.83, 220, 261.63, 440, 659.25, 1046.5])('finds %f Hz within 2 cents', (hz) => {
    const found = detectPitch(tone(hz), RATE, 0.01);
    expect(found).not.toBeNull();
    expect(Math.abs(1200 * Math.log2(found! / hz))).toBeLessThan(2);
  });

  it('finds the fundamental even when a harmonic is stronger', () => {
    const found = detectPitch(tone(110, { harmonics: [0.3, 1, 0.5] }), RATE, 0.01);
    expect(Math.abs(1200 * Math.log2(found! / 110))).toBeLessThan(2);
  });

  it('says nothing for silence or noise', () => {
    expect(detectPitch(new Float32Array(2048), RATE, 0.01)).toBeNull();
    expect(detectPitch(tone(440, { amplitude: 0.001 }), RATE, 0.01)).toBeNull();
    let seed = 1;
    const noise = Float32Array.from(
      { length: 2048 },
      () => ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 0.8
    );
    expect(detectPitch(noise, RATE, 0.01)).toBeNull();
  });

  it('works at 48 kHz too', () => {
    const samples = Float32Array.from({ length: 2048 }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 196 * i) / 48000));
    expect(Math.abs(1200 * Math.log2(detectPitch(samples, 48000, 0.01)! / 196))).toBeLessThan(2);
  });
});

describe('helpers', () => {
  it('measures level', () => {
    expect(level([1, -1, 1, -1])).toBe(1);
    expect(level([])).toBe(0);
  });

  it('takes the median', () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 3, 2])).toBe(2.5);
    expect(median([])).toBeNull();
  });
});
