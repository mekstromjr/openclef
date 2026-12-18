// The A-B loop (openclef#95): repeat one passage of a track while you
// practise it. Pure, so it's tested without audio.

export type Loop = { a: number | null; b: number | null };

export const NO_LOOP: Loop = { a: null, b: null };

/** Shortest passage worth looping, in seconds: a tap on B right after A
 * would otherwise stutter on one note. */
export const MIN_LOOP = 0.5;

export function looping(loop: Loop): loop is { a: number; b: number } {
  return loop.a !== null && loop.b !== null;
}

/** A at `position`. An end that would now come first is dropped. */
export function setA(loop: Loop, position: number): Loop {
  const a = Math.max(0, position);
  return { a, b: loop.b !== null && loop.b - a >= MIN_LOOP ? loop.b : null };
}

/** B at `position`: after A by at least MIN_LOOP, else nothing changes.
 * Without an A, the loop starts at the beginning. */
export function setB(loop: Loop, position: number): Loop {
  const a = loop.a ?? 0;
  if (position - a < MIN_LOOP) return loop;
  return { a, b: position };
}

/** Where to jump to: back to A once playback reaches B, else null. Seeking
 * past B lands back at A too, so clear the loop to leave it. */
export function wrap(loop: Loop, position: number): number | null {
  if (!looping(loop)) return null;
  return position >= loop.b ? loop.a : null;
}
