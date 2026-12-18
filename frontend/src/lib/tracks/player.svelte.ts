// The one track player (openclef#95): a quick listen from the library or
// a practice track from the piece page. It lives at layout level, so it
// keeps playing while you browse; the mini player bar shows it.
//
// State is changed only through `player` (the $state proxy), never through
// an object handed to it: only proxy writes reach the bar.
import { trackFileUrl } from './tracks';

export type Listening = {
  id: string;
  /** The track's label, when known (library cards only know the piece). */
  label: string | null;
  piece: string;
  arrangementId: string;
};

export const player = $state<{
  now: Listening | null;
  playing: boolean;
  /** Waiting for data: starting, or after a seek. */
  loading: boolean;
  position: number;
  duration: number;
  speed: number;
  error: string | null;
}>({ now: null, playing: false, loading: false, position: 0, duration: 0, speed: 1, error: null });

let audio: HTMLAudioElement | null = null;

function element(): HTMLAudioElement {
  if (audio) return audio;
  const created = new Audio();
  created.preload = 'metadata';
  keepPitch(created);
  created.addEventListener('play', () => (player.playing = true));
  created.addEventListener('pause', () => (player.playing = false));
  created.addEventListener('playing', () => (player.loading = false));
  created.addEventListener('waiting', () => (player.loading = true));
  created.addEventListener('timeupdate', () => (player.position = created.currentTime));
  created.addEventListener('durationchange', () => {
    player.duration = Number.isFinite(created.duration) ? created.duration : 0;
  });
  created.addEventListener('loadedmetadata', () => {
    // Some browsers reset the rate when the source changes.
    created.playbackRate = player.speed;
  });
  created.addEventListener('ended', () => {
    player.playing = false;
    player.position = 0;
  });
  created.addEventListener('error', () => {
    if (!player.now) return; // stop() cleared the source
    player.loading = false;
    player.playing = false;
    player.error = "This track can't be played here. Try downloading it.";
  });
  audio = created;
  return created;
}

/** Slower practice keeps the pitch (Safari spelled it with a prefix). */
function keepPitch(media: HTMLMediaElement): void {
  const element = media as HTMLMediaElement & { preservesPitch?: boolean; webkitPreservesPitch?: boolean };
  element.preservesPitch = true;
  element.webkitPreservesPitch = true;
}

async function start(media: HTMLAudioElement): Promise<void> {
  try {
    await media.play();
  } catch (e) {
    // Paused before it started (another track, Stop): not an error.
    if (e instanceof DOMException && e.name === 'AbortError') return;
    player.loading = false;
    player.error = "This track can't be played here. Try downloading it.";
  }
}

/** Play `track`, or pause/resume it if it's the one already loaded. */
export function listen(track: Listening): Promise<void> {
  const media = element();
  if (player.now?.id === track.id) return toggle();
  player.now = track;
  player.error = null;
  player.position = 0;
  player.duration = 0;
  player.loading = true;
  media.src = trackFileUrl(track.id);
  media.defaultPlaybackRate = player.speed;
  media.playbackRate = player.speed;
  return start(media);
}

export function toggle(): Promise<void> {
  if (!audio || !player.now) return Promise.resolve();
  if (player.error) {
    // After a failure the element may still say it's playing: Play tries
    // the file again (a dropped connection, say).
    player.error = null;
    player.loading = true;
    audio.load();
    return start(audio);
  }
  if (audio.paused) {
    player.error = null;
    return start(audio);
  }
  audio.pause();
  return Promise.resolve();
}

export function seek(seconds: number): void {
  if (!audio || !player.now) return;
  const end = player.duration || audio.duration;
  const to = Math.max(0, Number.isFinite(end) && end > 0 ? Math.min(seconds, end) : seconds);
  audio.currentTime = to;
  player.position = to;
}

export function setSpeed(rate: number): void {
  player.speed = rate;
  if (!audio) return;
  audio.defaultPlaybackRate = rate;
  audio.playbackRate = rate;
}

/** Stop and close the bar (also on sign-out: the next person on this
 * device shouldn't inherit it). */
export function stopListening(): void {
  player.now = null;
  player.playing = false;
  player.loading = false;
  player.position = 0;
  player.duration = 0;
  player.error = null;
  if (!audio) return;
  audio.pause();
  audio.removeAttribute('src');
  audio.load();
}

/** Whether `id` is the track loaded now (playing or paused). */
export function isLoaded(id: string | null | undefined): boolean {
  return !!id && player.now?.id === id;
}
