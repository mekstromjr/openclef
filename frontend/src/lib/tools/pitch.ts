/**
 * Notes and pitch for the tuner and pitch pipe (openclef#81, #82).
 * Equal temperament around a reference A4 (440 Hz unless the player
 * changes it). These are the rules alone; tools.svelte.ts drives audio.
 */

export const NOTE_NAMES = ['C', 'C♯', 'D', 'E♭', 'E', 'F', 'F♯', 'G', 'A♭', 'A', 'B♭', 'B'] as const;

export const A4_DEFAULT = 440;
/** Reference pitches offered: baroque A415 up to A466. */
export const A4_MIN = 415;
export const A4_MAX = 466;

const A4_MIDI = 69;

export function clampA4(value: number): number {
  if (!Number.isFinite(value)) return A4_DEFAULT;
  return Math.min(A4_MAX, Math.max(A4_MIN, Math.round(value)));
}

/** The frequency of MIDI note `midi` (60 = middle C). */
export function frequencyOf(midi: number, a4 = A4_DEFAULT): number {
  return a4 * 2 ** ((midi - A4_MIDI) / 12);
}

export interface Reading {
  midi: number;
  name: (typeof NOTE_NAMES)[number];
  octave: number;
  /** How far from that note, -50 to +50 cents (sharp is positive). */
  cents: number;
}

/** The nearest note to `frequency`, and how far off it is. */
export function nearestNote(frequency: number, a4 = A4_DEFAULT): Reading {
  const exact = A4_MIDI + 12 * Math.log2(frequency / a4);
  const midi = Math.round(exact);
  return {
    midi,
    name: NOTE_NAMES[((midi % 12) + 12) % 12],
    octave: Math.floor(midi / 12) - 1,
    cents: Math.round((exact - midi) * 100)
  };
}

/** The note `name` in `octave` as a MIDI number. */
export function midiOf(nameIndex: number, octave: number): number {
  return (octave + 1) * 12 + nameIndex;
}

/** The lowest and highest pitches the tuner listens for: a cello's or
 * bass voice's low C (about 65 Hz) with room below, and well above a
 * violin's E string. */
export const LOWEST_HZ = 50;
export const HIGHEST_HZ = 1500;

/**
 * YIN's absolute threshold (de Cheveigné and Kawahara, 2002, section
 * IV.D: 0.1 in their evaluation). A dip in the normalized difference
 * below it is taken as the period.
 */
const YIN_THRESHOLD = 0.1;

/** Root-mean-square level of `samples`. */
export function level(samples: ArrayLike<number>): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return Math.sqrt(sum / Math.max(1, samples.length));
}

/**
 * The fundamental frequency of `samples` (YIN), or null for silence or no
 * clear pitch. `quiet` is the level below which the input counts as
 * silence.
 */
export function detectPitch(samples: Float32Array, sampleRate: number, quiet: number): number | null {
  if (level(samples) < quiet) return null;
  const maxTau = Math.min(Math.floor(sampleRate / LOWEST_HZ), Math.floor(samples.length / 2));
  const minTau = Math.max(2, Math.floor(sampleRate / HIGHEST_HZ));
  if (maxTau <= minTau) return null;
  const window = samples.length - maxTau;

  // Difference function d(tau), then its cumulative mean normalization.
  const d = new Float32Array(maxTau + 1);
  for (let tau = 1; tau <= maxTau; tau++) {
    let sum = 0;
    for (let i = 0; i < window; i++) {
      const delta = samples[i] - samples[i + tau];
      sum += delta * delta;
    }
    d[tau] = sum;
  }
  const normalized = new Float32Array(maxTau + 1);
  normalized[0] = 1;
  let running = 0;
  for (let tau = 1; tau <= maxTau; tau++) {
    running += d[tau];
    normalized[tau] = running === 0 ? 1 : (d[tau] * tau) / running;
  }

  // The first dip under the threshold, followed to its bottom.
  let tau = minTau;
  while (tau <= maxTau && normalized[tau] >= YIN_THRESHOLD) tau++;
  if (tau > maxTau) return null;
  while (tau + 1 <= maxTau && normalized[tau + 1] < normalized[tau]) tau++;

  // Parabolic interpolation between neighbours for a fraction of a sample.
  let better = tau;
  if (tau > 1 && tau < maxTau) {
    const [a, b, c] = [normalized[tau - 1], normalized[tau], normalized[tau + 1]];
    const bend = a - 2 * b + c;
    if (bend !== 0) better = tau + (a - c) / (2 * bend);
  }
  return sampleRate / better;
}

/** The middle value of `values` (the tuner steadies its needle with the
 * last few readings). */
export function median(values: readonly number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}
