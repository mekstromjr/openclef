/**
 * The music tools' audio (openclef#80-#82): one metronome, one tuner and
 * one pitch pipe for the tab, shared by every score viewer so the
 * metronome keeps time from piece to piece in a setlist.
 *
 * Browsers only let sound start in answer to a tap, so nothing here makes
 * an AudioContext until a Start or a note button calls in.
 */
import { addTap, beatsDue, clampBeats, clampTempo, tapTempo, TEMPO_DEFAULT, type Beat, type Mode } from './metronome';
import { A4_DEFAULT, clampA4, detectPitch, frequencyOf, median } from './pitch';

const SETTINGS_KEY = 'openclef.tools';

export type Tab = 'metronome' | 'tuner' | 'pipe' | 'tracks';

interface Saved {
  bpm: number;
  beatsPerBar: number;
  mode: Mode;
  a4: number;
  octave: number;
  tab: Tab;
}

function load(): Saved {
  const fallback: Saved = {
    bpm: TEMPO_DEFAULT,
    beatsPerBar: 4,
    mode: 'both',
    a4: A4_DEFAULT,
    octave: 4,
    tab: 'metronome'
  };
  try {
    const raw = JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? '{}');
    return {
      bpm: clampTempo(raw.bpm ?? fallback.bpm),
      beatsPerBar: clampBeats(raw.beatsPerBar ?? fallback.beatsPerBar),
      mode: ['sound', 'light', 'both'].includes(raw.mode) ? raw.mode : fallback.mode,
      a4: clampA4(raw.a4 ?? fallback.a4),
      octave: [2, 3, 4, 5].includes(raw.octave) ? raw.octave : fallback.octave,
      tab: ['metronome', 'tuner', 'pipe', 'tracks'].includes(raw.tab) ? raw.tab : fallback.tab
    };
  } catch {
    return fallback;
  }
}

let context: AudioContext | null = null;

/** The tab's AudioContext, made (or woken) in answer to a tap. */
function audio(): AudioContext {
  context ??= new AudioContext();
  if (context.state === 'suspended') void context.resume();
  return context;
}

// How often the scheduler wakes, and how far ahead it books beats. A
// late timer (a busy page render) is covered by the beats already booked.
const TICK_MS = 25;
const AHEAD_S = 0.1;

class Tools {
  #saved = load();
  bpm = $state(this.#saved.bpm);
  beatsPerBar = $state(this.#saved.beatsPerBar);
  mode = $state<Mode>(this.#saved.mode);
  a4 = $state(this.#saved.a4);
  octave = $state(this.#saved.octave);
  tab = $state<Tab>(this.#saved.tab);

  // --- Metronome ---------------------------------------------------------
  running = $state(false);
  /** The latest beat for the light: a new `id` starts a new pulse. */
  pulse = $state<{ id: number; accent: boolean } | null>(null);
  #taps: number[] = [];
  #timer: ReturnType<typeof setInterval> | undefined;
  #next: Beat = { time: 0, index: 0 };
  #flashes: ReturnType<typeof setTimeout>[] = [];
  #pulses = 0;

  save() {
    try {
      const saved: Saved = {
        bpm: this.bpm,
        beatsPerBar: this.beatsPerBar,
        mode: this.mode,
        a4: this.a4,
        octave: this.octave,
        tab: this.tab
      };
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(saved));
    } catch {
      // Private browsing: the settings last for this visit.
    }
  }

  setTempo(bpm: number) {
    this.bpm = clampTempo(bpm);
    this.save();
  }

  setBeats(beats: number) {
    this.beatsPerBar = clampBeats(beats);
    if (this.#next.index >= this.beatsPerBar) this.#next = { ...this.#next, index: 0 };
    this.save();
  }

  setMode(mode: Mode) {
    this.mode = mode;
    this.save();
  }

  tap(now = performance.now()) {
    this.#taps = addTap(this.#taps, now);
    const tempo = tapTempo(this.#taps);
    if (tempo !== null) this.setTempo(tempo);
  }

  start() {
    if (this.running) return;
    const ctx = audio();
    this.running = true;
    const begin = () => {
      // Stopped while the audio was waking up.
      if (!this.running) return;
      // Stop and Start again before the audio woke: one timer only.
      clearInterval(this.#timer);
      this.#next = { time: ctx.currentTime + 0.05, index: 0 };
      this.#schedule();
      this.#timer = setInterval(() => this.#schedule(), TICK_MS);
    };
    // A new or sleeping AudioContext's clock stands still until it runs:
    // timing the first beats from it would put them out of step.
    if (ctx.state === 'running') begin();
    else ctx.resume().then(begin, begin);
  }

  stop() {
    clearInterval(this.#timer);
    this.#flashes.forEach(clearTimeout);
    this.#flashes = [];
    this.running = false;
    this.pulse = null;
  }

  toggle() {
    if (this.running) this.stop();
    else this.start();
  }

  #schedule() {
    const ctx = audio();
    // Woken after a long stall (a sleeping tab): skip the missed beats
    // rather than play them all at once.
    if (this.#next.time < ctx.currentTime - AHEAD_S) this.#next = { ...this.#next, time: ctx.currentTime + 0.05 };
    const { due, next } = beatsDue(this.#next, ctx.currentTime + AHEAD_S, this.bpm, this.beatsPerBar);
    this.#next = next;
    for (const beat of due) {
      const accent = beat.index === 0 && this.beatsPerBar > 1;
      if (this.mode !== 'light') this.#click(ctx, beat.time, accent);
      if (this.mode !== 'sound') {
        const wait = Math.max(0, (beat.time - ctx.currentTime) * 1000);
        const flash = setTimeout(() => {
          this.#flashes = this.#flashes.filter((f) => f !== flash);
          if (this.running) this.pulse = { id: ++this.#pulses, accent };
        }, wait);
        this.#flashes.push(flash);
      }
    }
  }

  /** A short wood-block-like click; higher and louder on the bar's first beat. */
  #click(ctx: AudioContext, time: number, accent: boolean) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'square';
    osc.frequency.value = accent ? 1600 : 1000;
    gain.gain.setValueAtTime(0.0001, time);
    gain.gain.exponentialRampToValueAtTime(accent ? 0.5 : 0.3, time + 0.002);
    gain.gain.exponentialRampToValueAtTime(0.0001, time + 0.04);
    osc.connect(gain).connect(ctx.destination);
    osc.start(time);
    osc.stop(time + 0.05);
  }

  // --- Pitch pipe --------------------------------------------------------
  /** The MIDI note sounding, if any. */
  sounding = $state<number | null>(null);
  #pipe: { osc: OscillatorNode; gain: GainNode } | null = null;

  setOctave(octave: number) {
    this.octave = octave;
    this.save();
  }

  setA4(a4: number) {
    this.a4 = clampA4(a4);
    this.save();
    if (this.sounding !== null && this.#pipe) this.#pipe.osc.frequency.value = frequencyOf(this.sounding, this.a4);
  }

  /** Play `midi` until it is tapped again (or another note is). */
  play(midi: number) {
    const again = this.sounding === midi;
    this.silence();
    if (again) return;
    const ctx = audio();
    const osc = ctx.createOscillator();
    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();
    // A soft reed-like tone: a triangle wave with its upper harmonics cut.
    osc.type = 'triangle';
    osc.frequency.value = frequencyOf(midi, this.a4);
    filter.type = 'lowpass';
    filter.frequency.value = 2000;
    const now = ctx.currentTime;
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.35, now + 0.05);
    osc.connect(filter).connect(gain).connect(ctx.destination);
    osc.start(now);
    this.#pipe = { osc, gain };
    this.sounding = midi;
  }

  silence() {
    if (this.#pipe && context) {
      const { osc, gain } = this.#pipe;
      const now = context.currentTime;
      gain.gain.cancelScheduledValues(now);
      gain.gain.setValueAtTime(Math.max(gain.gain.value, 0.0001), now);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.08);
      osc.stop(now + 0.1);
    }
    this.#pipe = null;
    this.sounding = null;
  }

  // --- Tuner -------------------------------------------------------------
  listening = $state(false);
  /** The steadied frequency heard, or null for nothing clear. */
  heard = $state<number | null>(null);
  micError = $state<string | null>(null);
  #stream: MediaStream | null = null;
  #frame = 0;
  #recent: number[] = [];
  #requests = 0;
  #asking = false;

  async listen() {
    if (this.listening || this.#asking) return;
    this.micError = null;
    const ctx = audio();
    if (!navigator.mediaDevices?.getUserMedia) {
      this.micError = "This browser can't use the microphone here.";
      return;
    }
    // Stopping (or leaving the score) while the browser asks for the
    // microphone makes this request stale: its stream is closed on arrival.
    const request = ++this.#requests;
    this.#asking = true;
    let stream: MediaStream;
    try {
      // Voice processing would bend the pitch: ask for the plain signal.
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false }
      });
    } catch (error) {
      if (request === this.#requests)
        this.micError =
          error instanceof DOMException && error.name === 'NotAllowedError'
            ? 'Microphone access was refused. Allow it in the browser settings for this site.'
            : 'No microphone could be opened.';
      return;
    } finally {
      if (request === this.#requests) this.#asking = false;
    }
    if (request !== this.#requests) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    this.#stream = stream;
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    this.listening = true;
    this.#recent = [];
    const read = () => {
      if (!this.listening) return;
      analyser.getFloatTimeDomainData(samples);
      const found = detectPitch(samples, ctx.sampleRate, QUIET);
      if (found === null) {
        this.#recent = [];
        this.heard = null;
      } else {
        this.#recent = [...this.#recent, found].slice(-READINGS);
        this.heard = median(this.#recent);
      }
      this.#frame = requestAnimationFrame(read);
    };
    this.#frame = requestAnimationFrame(read);
  }

  stopListening() {
    this.#requests++;
    this.#asking = false;
    cancelAnimationFrame(this.#frame);
    this.#stream?.getTracks().forEach((track) => track.stop());
    this.#stream = null;
    this.listening = false;
    this.heard = null;
  }

  setTab(tab: Tab) {
    this.tab = tab;
    this.save();
    if (tab !== 'tuner') this.stopListening();
    if (tab !== 'pipe') this.silence();
  }

  /** Everything off: the score was left. */
  stopAll() {
    this.stop();
    this.silence();
    this.stopListening();
  }
}

/** Below this level (RMS of full scale) the tuner hears silence. */
const QUIET = 0.01;
/** The needle shows the median of this many readings (about 0.1 s at 60 frames a second). */
const READINGS = 5;

export const tools = new Tools();

// The tools follow the score viewers: when the last one goes, everything
// stops; a viewer replaced at once (another part, the next piece) keeps
// the metronome going.
let viewers = 0;
let stopTimer: ReturnType<typeof setTimeout> | undefined;

export function viewerMounted() {
  viewers++;
  clearTimeout(stopTimer);
}

export function viewerUnmounted() {
  viewers = Math.max(0, viewers - 1);
  // The new viewer opens with the panel closed, where a listening tuner
  // or a held note would carry on unseen: only the metronome (which shows
  // a badge) outlives the viewer.
  tools.stopListening();
  tools.silence();
  if (viewers === 0) stopTimer = setTimeout(() => viewers === 0 && tools.stopAll(), 1000);
}
