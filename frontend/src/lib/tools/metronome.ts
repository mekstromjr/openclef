/**
 * Metronome rules (openclef#80): tempo limits, tap tempo, and which
 * beats fall due. Beats are scheduled ahead on the audio clock (seconds),
 * the way a Web Audio metronome stays steady while the page is busy.
 */

export const TEMPO_MIN = 30;
export const TEMPO_MAX = 250;
export const TEMPO_DEFAULT = 100;
export const BEATS_MIN = 1;
export const BEATS_MAX = 12;

export type Mode = 'sound' | 'light' | 'both';

export function clampTempo(bpm: number): number {
  if (!Number.isFinite(bpm)) return TEMPO_DEFAULT;
  return Math.min(TEMPO_MAX, Math.max(TEMPO_MIN, Math.round(bpm)));
}

export function clampBeats(beats: number): number {
  if (!Number.isFinite(beats)) return 4;
  return Math.min(BEATS_MAX, Math.max(BEATS_MIN, Math.round(beats)));
}

/** Seconds between beats. */
export function beatLength(bpm: number): number {
  return 60 / clampTempo(bpm);
}

/** Taps further apart than the slowest tempo's beat start a new count. */
const TAP_GAP_MS = (60 / TEMPO_MIN) * 1000;
/** Tap tempo averages the most recent taps. */
const TAPS_KEPT = 5;

/**
 * Taps (ms timestamps) after a new one at `now`: a long pause starts
 * over, and only the last few are kept.
 */
export function addTap(taps: readonly number[], now: number): number[] {
  const last = taps.at(-1);
  const kept = last !== undefined && now - last <= TAP_GAP_MS ? [...taps, now] : [now];
  return kept.slice(-TAPS_KEPT);
}

/** The tempo the taps keep, or null until there are two. */
export function tapTempo(taps: readonly number[]): number | null {
  if (taps.length < 2) return null;
  const span = taps[taps.length - 1] - taps[0];
  if (span <= 0) return null;
  return clampTempo((60000 * (taps.length - 1)) / span);
}

export interface Beat {
  /** When it sounds, in audio-clock seconds. */
  time: number;
  /** 0 is the first beat of the bar. */
  index: number;
}

/**
 * The beats from `next` up to `until`, continuing the bar from `index`.
 * Returns them and where to carry on from.
 */
export function beatsDue(
  next: Beat,
  until: number,
  bpm: number,
  beatsPerBar: number
): { due: Beat[]; next: Beat } {
  const step = beatLength(bpm);
  const bar = clampBeats(beatsPerBar);
  const due: Beat[] = [];
  let beat = next;
  while (beat.time < until) {
    due.push(beat);
    beat = { time: beat.time + step, index: (beat.index + 1) % bar };
  }
  return { due, next: beat };
}
