// MIDI playback in the browser (openclef#95): spessasynth's synthesizer
// runs in an AudioWorklet with the General MIDI sounds of GeneralUser GS.
// Nothing here loads until the first MIDI track plays: the library, the
// worklet and the 8 MB of sounds come with that first tap, then stay for
// the tab. The player (player.svelte.ts) owns the state; this only plays.
import type { Sequencer, WorkletSynthesizer } from 'spessasynth_lib';
import { audible, channelUses, type ChannelUse, type Mix } from './voices';

// A folder per synthesizer version and soundfont (scripts/midi-files.mjs),
// so a cached worklet always matches the library that loads it.
declare const __MIDI_FOLDER__: string;
export const PROCESSOR_URL = `/midi/${__MIDI_FOLDER__}/spessasynth_processor.min.js`;
export const SOUNDS_URL = `/midi/${__MIDI_FOLDER__}/GeneralUserGS.sf3`;
const EVENT_ID = 'openclef-player';

type Kit = { synth: WorkletSynthesizer; sequencer: Sequencer };

let context: AudioContext | null = null;
let kit: Promise<Kit> | null = null;
/** The loaded synthesizer, once `kit` has resolved. */
let loaded: Kit | null = null;
let ended: () => void = () => {};
let mix: Mix = { muted: [], solo: [] };
let idle: ReturnType<typeof setTimeout> | null = null;

/**
 * Get audio going. Call it inside the tap, before anything is awaited: iOS
 * starts an AudioContext only from a user gesture. It also asks Safari to
 * play through the silent switch, which mutes Web Audio (not <audio>) on
 * iPhones otherwise.
 */
export function wakeAudio(): void {
  const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession;
  if (session && session.type !== 'playback') {
    try {
      session.type = 'playback';
    } catch {
      // Older Safari: the switch still applies.
    }
  }
  if (idle) clearTimeout(idle);
  idle = null;
  context ??= new AudioContext();
  if (context.state !== 'running') void context.resume();
}

async function load(audio: AudioContext): Promise<Kit> {
  const [{ WorkletSynthesizer, Sequencer }, sounds] = await Promise.all([
    import('spessasynth_lib'),
    fetch(SOUNDS_URL).then((response) => {
      if (!response.ok) throw new Error(`sounds: HTTP ${response.status}`);
      return response.arrayBuffer();
    }),
    audio.audioWorklet.addModule(PROCESSOR_URL)
  ]);
  const synth = new WorkletSynthesizer(audio);
  synth.connect(audio.destination);
  await synth.isReady;
  await synth.soundBankManager.addSoundBank(sounds, 'gm');
  // A count-in at the start is part of the practice track: don't skip it.
  const sequencer = new Sequencer(synth, { skipToFirstNoteOn: false });
  // Play once, even if the file marks loop points: the end of the song is
  // what returns the bar to the start (and the A-B loop is ours).
  sequencer.loopCount = 0;
  sequencer.eventHandler.addEvent('songEnded', EVENT_ID, () => ended());
  // A file with more than 16 channels adds them as it loads.
  sequencer.eventHandler.addEvent('songChange', EVENT_ID, () => applyMix(synth));
  loaded = { synth, sequencer };
  return loaded;
}

function ready(): Promise<Kit> {
  if (!context) return Promise.reject(new Error('wakeAudio() first'));
  kit ??= load(context).catch((error) => {
    kit = null; // try again on the next tap
    throw error;
  });
  return kit;
}

/** Whether the synthesizer and its sounds are in (the first MIDI track
 * waits for them). */
export function soundsLoaded(): boolean {
  return loaded !== null;
}

export type Song = { duration: number; uses: ChannelUse[] };

/** Load a MIDI file to play, paused at the start. */
export async function openSong(bytes: ArrayBuffer, name: string, rate: number, onEnded: () => void): Promise<Song> {
  const [{ sequencer, synth }, { BasicMIDI }] = await Promise.all([ready(), import('spessasynth_core')]);
  const midi = BasicMIDI.fromArrayBuffer(bytes, name);
  ended = onEnded;
  mix = { muted: [], solo: [] };
  sequencer.pause();
  synth.stopAll(true);
  sequencer.loadNewSongList([midi]);
  sequencer.playbackRate = rate;
  applyMix(synth);
  return { duration: midi.duration, uses: channelUses(midi) };
}

function withKit(use: (kit: Kit) => void): void {
  if (loaded) use(loaded);
}

export function play(): void {
  // Any start cancels a pending sleep: a pause just before (switching from
  // one MIDI track to the next) would otherwise suspend the new one.
  if (idle) clearTimeout(idle);
  idle = null;
  if (context && context.state !== 'running') void context.resume();
  withKit(({ sequencer }) => sequencer.play());
}

export function pause(): void {
  withKit(({ sequencer, synth }) => {
    sequencer.pause();
    synth.stopAll();
    // Let the notes ring out, then stop the audio thread (battery).
    if (idle) clearTimeout(idle);
    idle = setTimeout(() => void context?.suspend(), 1500);
  });
}

export function seek(seconds: number): void {
  withKit(({ sequencer }) => {
    sequencer.currentTime = seconds;
  });
}

export function setRate(rate: number): void {
  withKit(({ sequencer }) => {
    sequencer.playbackRate = rate;
  });
}

/** Seconds into the song, smoothed for a moving position bar. */
export function position(): number {
  return loaded?.sequencer.currentHighResolutionTime ?? 0;
}

export function setMix(next: Mix): void {
  mix = next;
  withKit(({ synth }) => applyMix(synth));
}

function applyMix(synth: WorkletSynthesizer): void {
  synth.midiChannels.forEach((channel, number) => {
    const muted = !audible(number, mix);
    if (channel.systemParameters.isMuted !== muted) channel.setSystemParameter('isMuted', muted);
  });
}
