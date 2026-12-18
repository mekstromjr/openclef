// How long an audio file lasts, read by the browser before upload
// (openclef#95). The server stores what this says, for lists only; it has
// no audio library of its own.
import { durationMs } from './tracks';

/** How long to wait for the browser to read a file's header. */
const MEASURE_MS = 5000;

/** The file's length in ms, or null when the browser can't tell (MIDI,
 * a format it can't decode, or no answer in time). */
export function measureDuration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const probe = new Audio();
    let settled = false;
    const done = (value: number | null) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      probe.removeAttribute('src');
      probe.load();
      URL.revokeObjectURL(url);
      resolve(value);
    };
    const timer = setTimeout(() => done(null), MEASURE_MS);
    probe.preload = 'metadata';
    probe.addEventListener('loadedmetadata', () => done(durationMs(probe.duration)));
    probe.addEventListener('error', () => done(null));
    probe.src = url;
  });
}
