// The one track player (openclef#95): a quick listen from the library, a
// practice track from the piece page or the viewer's Tools panel. It lives
// at layout level, so it keeps playing while you browse; the mini player
// bar and the Tools panel both show it.
//
// Recordings play through one <audio> element; MIDI through the synthesizer
// in midi.ts. Speed, seeking and the A-B loop work the same for both; MIDI
// adds its voices, each of which can be muted or soloed.
//
// State is changed only through `player` (the $state proxy), never through
// an object handed to it: only proxy writes reach the bar.
import { NO_LOOP, looping, setA, setB, wrap, type Loop } from './loop';
import * as midi from './midi';
import { trackFileUrl } from './tracks';
import { FULL_MIX, gmInstrument, toggleMute, toggleSolo, voices, type Mix, type Voice } from './voices';

export type Listening = {
  id: string;
  /** The track's label, when known (library cards only know the piece). */
  label: string | null;
  piece: string;
  arrangementId: string;
  /** A MIDI file, played by the synthesizer rather than <audio>. */
  midi?: boolean;
};

export const player = $state<{
  now: Listening | null;
  playing: boolean;
  /** Waiting for data: starting, or after a seek. */
  loading: boolean;
  /** What the wait is for, when it's long enough to say ("Loading sounds"). */
  note: string | null;
  position: number;
  duration: number;
  speed: number;
  error: string | null;
  loop: Loop;
  /** A MIDI track's voices; empty for a recording. */
  voices: Voice[];
  mix: Mix;
}>({
  now: null,
  playing: false,
  loading: false,
  note: null,
  position: 0,
  duration: 0,
  speed: 1,
  error: null,
  loop: NO_LOOP,
  voices: [],
  mix: FULL_MIX
});

/** How many places show the player's controls besides the mini player (the
 * viewer's Tools panel, Tracks tab). While any does, the mini player hides:
 * the same controls twice, one over the other. */
export const dock = $state({ count: 0 });

const CANT_PLAY = "This track can't be played here. Try downloading it.";
/** How often the bar and the loop look at the time while playing. */
const TICK_MS = 50;

let audio: HTMLAudioElement | null = null;
let ticker: ReturnType<typeof setInterval> | null = null;
/** Bumped by every listen() and Stop, so a slow MIDI load can't start a
 * track the listener has already left. */
let request = 0;

const isMidi = () => Boolean(player.now?.midi);

function element(): HTMLAudioElement {
  if (audio) return audio;
  const created = new Audio();
  created.preload = 'metadata';
  keepPitch(created);
  created.addEventListener('play', () => {
    player.playing = true;
    tick();
  });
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
    if (looping(player.loop)) {
      // B at the very end: the loop goes round instead of stopping.
      created.currentTime = player.loop.a;
      player.position = player.loop.a;
      void start(created);
      return;
    }
    player.playing = false;
    player.position = 0;
  });
  created.addEventListener('error', () => {
    if (!player.now || isMidi()) return; // the source was cleared
    player.loading = false;
    player.playing = false;
    player.error = CANT_PLAY;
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
    player.error = CANT_PLAY;
  }
}

/** While something plays: move a MIDI track's bar, and go round the loop.
 * <audio>'s own timeupdate comes only every quarter second or so, too late
 * for a tight loop. */
function tick(): void {
  if (ticker) return;
  ticker = setInterval(() => {
    if (!player.playing) {
      if (ticker) clearInterval(ticker);
      ticker = null;
      return;
    }
    if (isMidi()) player.position = Math.min(midi.position(), player.duration || Infinity);
    else if (audio) player.position = audio.currentTime;
    const back = wrap(player.loop, player.position);
    if (back !== null) seek(back);
  }, TICK_MS);
}

/** Quiet whatever plays now, before another track starts. */
function silence(): void {
  audio?.pause();
  if (isMidi()) midi.pause();
  player.playing = false;
  if (ticker) clearInterval(ticker);
  ticker = null;
}

/** Play `track`, or pause/resume it if it's the one already loaded. */
export function listen(track: Listening): Promise<void> {
  if (player.now?.id === track.id) return toggle();
  // Before any await: iOS starts Web Audio only inside the tap.
  if (track.midi) midi.wakeAudio();
  silence();
  const id = ++request;
  player.now = track;
  player.error = null;
  player.position = 0;
  player.duration = 0;
  player.loading = true;
  player.note = null;
  player.loop = NO_LOOP;
  player.voices = [];
  player.mix = FULL_MIX;
  return track.midi ? startMidi(track, id) : startAudio(track);
}

function startAudio(track: Listening): Promise<void> {
  const media = element();
  media.src = trackFileUrl(track.id);
  media.defaultPlaybackRate = player.speed;
  media.playbackRate = player.speed;
  return start(media);
}

async function startMidi(track: Listening, id: number): Promise<void> {
  if (audio?.getAttribute('src')) {
    audio.removeAttribute('src');
    audio.load();
  }
  if (!midi.soundsLoaded()) player.note = 'Loading sounds…';
  try {
    const response = await fetch(trackFileUrl(track.id), { credentials: 'same-origin' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const bytes = await response.arrayBuffer();
    if (id !== request) return;
    const song = await midi.openSong(bytes, track.label ?? track.piece, player.speed, ended);
    if (id !== request) return; // another track, or Stop, since
    player.duration = song.duration;
    player.voices = voices(song.uses, gmInstrument);
    player.loading = false;
    player.note = null;
    midi.play();
    player.playing = true;
    tick();
  } catch {
    if (id !== request) return;
    player.loading = false;
    player.note = null;
    player.error = CANT_PLAY;
  }
}

/** The MIDI song reached its end. */
function ended(): void {
  if (!isMidi()) return;
  if (looping(player.loop)) {
    seek(player.loop.a);
    midi.play();
    return;
  }
  player.playing = false;
  player.position = 0;
  midi.seek(0);
  // Let the audio thread sleep (an iPhone otherwise keeps its audio
  // session awake after the song).
  midi.pause();
}

export function toggle(): Promise<void> {
  const now = player.now;
  if (!now) return Promise.resolve();
  if (now.midi) {
    if (player.error) {
      // Try the whole load again (a dropped connection, say).
      player.now = null;
      return listen(now);
    }
    if (player.loading) return Promise.resolve();
    if (player.playing) {
      midi.pause();
      player.playing = false;
    } else {
      midi.wakeAudio();
      midi.play();
      player.playing = true;
      tick();
    }
    return Promise.resolve();
  }
  if (!audio) return Promise.resolve();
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
  if (!player.now) return;
  const end = player.duration || (isMidi() ? 0 : (audio?.duration ?? 0));
  const to = Math.max(0, Number.isFinite(end) && end > 0 ? Math.min(seconds, end) : seconds);
  if (isMidi()) midi.seek(to);
  else if (audio) audio.currentTime = to;
  else return;
  player.position = to;
}

export function setSpeed(rate: number): void {
  player.speed = rate;
  midi.setRate(rate);
  if (!audio) return;
  audio.defaultPlaybackRate = rate;
  audio.playbackRate = rate;
}

/** Mark the loop's start (A) or end (B) where the track is now. */
export function markLoop(end: 'a' | 'b'): void {
  if (!player.now) return;
  player.loop = end === 'a' ? setA(player.loop, player.position) : setB(player.loop, player.position);
}

export function clearLoop(): void {
  player.loop = NO_LOOP;
}

export function muteVoice(channel: number): void {
  applyMix(toggleMute(player.mix, channel));
}

export function soloVoice(channel: number): void {
  applyMix(toggleSolo(player.mix, channel));
}

/** Every voice back on. */
export function resetVoices(): void {
  applyMix(FULL_MIX);
}

function applyMix(mix: Mix): void {
  player.mix = mix;
  midi.setMix(mix);
}

/** Stop and close the bar (also on sign-out: the next person on this
 * device shouldn't inherit it). */
export function stopListening(): void {
  request++;
  silence();
  player.now = null;
  player.playing = false;
  player.loading = false;
  player.note = null;
  player.position = 0;
  player.duration = 0;
  player.error = null;
  player.loop = NO_LOOP;
  player.voices = [];
  player.mix = FULL_MIX;
  if (!audio) return;
  audio.removeAttribute('src');
  audio.load();
}

/** Whether `id` is the track loaded now (playing or paused). */
export function isLoaded(id: string | null | undefined): boolean {
  return !!id && player.now?.id === id;
}
