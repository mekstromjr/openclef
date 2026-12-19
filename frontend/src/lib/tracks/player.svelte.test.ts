import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** Just enough of an <audio> element: play/pause fire their events. */
class FakeAudio extends EventTarget {
  static made: FakeAudio[] = [];
  src = '';
  preload = '';
  paused = true;
  currentTime = 0;
  duration = Number.NaN;
  playbackRate = 1;
  defaultPlaybackRate = 1;
  preservesPitch = false;
  webkitPreservesPitch = false;
  refuse: DOMException | null = null;
  constructor() {
    super();
    FakeAudio.made.push(this);
  }
  async play() {
    if (this.refuse) throw this.refuse;
    this.paused = false;
    this.dispatchEvent(new Event('play'));
    this.dispatchEvent(new Event('playing'));
  }
  pause() {
    if (this.paused) return;
    this.paused = true;
    this.dispatchEvent(new Event('pause'));
  }
  removeAttribute(name: string) {
    if (name === 'src') this.src = '';
  }
  getAttribute(name: string) {
    return name === 'src' && this.src ? this.src : null;
  }
  load() {}
}
vi.stubGlobal('Audio', FakeAudio);

/** The synthesizer (midi.ts), as the player drives it. */
const synth = vi.hoisted(() => ({
  loaded: false,
  time: 0,
  ended: null as null | (() => void),
  playing: false,
  rate: 1,
  mix: null as unknown,
  /** Held open to test a track changing while the sounds load. */
  gate: null as null | Promise<void>,
  fail: false
}));
vi.mock('./midi', () => ({
  wakeAudio: vi.fn(),
  soundsLoaded: () => synth.loaded,
  openSong: vi.fn(async (_bytes: ArrayBuffer, _name: string, rate: number, onEnded: () => void) => {
    if (synth.gate) await synth.gate;
    if (synth.fail) throw new Error('no sounds');
    synth.loaded = true;
    synth.rate = rate;
    synth.ended = onEnded;
    synth.time = 0;
    return {
      duration: 60,
      uses: [
        { channel: 0, trackNames: ['Soprano'], program: 52 },
        { channel: 1, trackNames: [], program: 42 }
      ]
    };
  }),
  play: () => (synth.playing = true),
  pause: () => (synth.playing = false),
  seek: (t: number) => (synth.time = t),
  setRate: (r: number) => (synth.rate = r),
  position: () => synth.time,
  setMix: (mix: unknown) => (synth.mix = mix)
}));
const midiFetch = vi.fn(async () => new Response(new Uint8Array([0x4d, 0x54, 0x68, 0x64])));
vi.stubGlobal('fetch', midiFetch);

const {
  clearLoop,
  isLoaded,
  listen,
  markLoop,
  muteVoice,
  player,
  resetVoices,
  seek,
  setSpeed,
  soloVoice,
  stopListening,
  toggle
} = await import('./player.svelte');
const midiModule = await import('./midi');

const hymn = { id: 't1', label: 'Full', piece: 'Hymn', arrangementId: 'a1' };
const elegy = { id: 't2', label: null, piece: 'Elegy', arrangementId: 'a2' };
const media = () => FakeAudio.made[0];

describe('the track player', () => {
  beforeEach(() => stopListening());
  afterEach(() => setSpeed(1));

  it('uses one audio element, keeping the pitch', async () => {
    await listen(hymn);
    await listen(elegy);
    expect(FakeAudio.made).toHaveLength(1);
    expect(media().preservesPitch && media().webkitPreservesPitch).toBe(true);
  });

  it('plays a track from its file and shows it', async () => {
    await listen(hymn);
    expect(media().src).toBe('/api/v1/tracks/t1/file');
    expect(player.now).toEqual(hymn);
    expect(player.playing).toBe(true);
    expect(player.loading).toBe(false);
    expect(isLoaded('t1')).toBe(true);
    expect(isLoaded('t2')).toBe(false);
  });

  it('pauses and resumes the same track instead of restarting it', async () => {
    await listen(hymn);
    media().currentTime = 30;
    await listen(hymn);
    expect(player.playing).toBe(false);
    await toggle();
    expect(player.playing).toBe(true);
    expect(media().currentTime).toBe(30);
  });

  it('switches to another track from the start', async () => {
    await listen(hymn);
    player.position = 12;
    await listen(elegy);
    expect(media().src).toBe('/api/v1/tracks/t2/file');
    expect(player.now?.id).toBe('t2');
    expect(player.position).toBe(0);
  });

  it('keeps the practice speed across tracks, and sets it on the element', async () => {
    setSpeed(0.75);
    await listen(hymn);
    expect(media().playbackRate).toBe(0.75);
    await listen(elegy);
    expect(media().playbackRate).toBe(0.75);
    expect(media().defaultPlaybackRate).toBe(0.75);
    media().playbackRate = 1; // a browser resetting it on a new source
    media().dispatchEvent(new Event('loadedmetadata'));
    expect(media().playbackRate).toBe(0.75);
  });

  it('seeks within the track', async () => {
    await listen(hymn);
    media().duration = 100;
    media().dispatchEvent(new Event('durationchange'));
    expect(player.duration).toBe(100);
    seek(40);
    expect(media().currentTime).toBe(40);
    seek(500);
    expect(media().currentTime).toBe(100);
    seek(-3);
    expect(media().currentTime).toBe(0);
  });

  it('reports a file it cannot play, and Play tries it again', async () => {
    await listen(hymn);
    media().dispatchEvent(new Event('error'));
    expect(player.error).toContain("can't be played");
    expect(player.playing).toBe(false);
    const load = vi.spyOn(media(), 'load');
    await toggle();
    expect(load).toHaveBeenCalled();
    expect(player.error).toBeNull();
    expect(player.playing).toBe(true);
  });

  it('treats a refused start as an error, but not an interrupted one', async () => {
    media().refuse = new DOMException('interrupted', 'AbortError');
    await listen(hymn);
    expect(player.error).toBeNull();
    media().refuse = new DOMException('not allowed', 'NotAllowedError');
    await listen(elegy);
    expect(player.error).toContain("can't be played");
    media().refuse = null;
  });

  it('stops, closes the bar, and ignores the error the emptied element raises', async () => {
    await listen(hymn);
    stopListening();
    media().dispatchEvent(new Event('error'));
    expect(player.now).toBeNull();
    expect(player.error).toBeNull();
    expect(player.playing).toBe(false);
    expect(media().src).toBe('');
  });

  it('does nothing to toggle or seek with nothing loaded', async () => {
    await toggle();
    seek(10);
    expect(player.now).toBeNull();
    expect(player.position).toBe(0);
  });
});

const anthem = { id: 'm1', label: 'Voices', piece: 'Anthem', arrangementId: 'a3', midi: true };
const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe('MIDI tracks', () => {
  beforeEach(() => {
    stopListening();
    synth.loaded = false;
    synth.gate = null;
    synth.fail = false;
    synth.playing = false;
    vi.mocked(midiModule.wakeAudio).mockClear();
  });
  afterEach(() => setSpeed(1));

  it('wakes audio inside the tap, before anything is awaited (iOS)', () => {
    void listen(anthem);
    expect(midiModule.wakeAudio).toHaveBeenCalledTimes(1);
  });

  it('says it is loading the sounds the first time only', async () => {
    synth.gate = new Promise(() => {});
    void listen(anthem);
    expect(player.note).toBe('Loading sounds…');
    expect(player.loading).toBe(true);
    stopListening();
    synth.gate = null;
    synth.loaded = true;
    void listen(anthem);
    expect(player.note).toBeNull();
  });

  it('plays through the synthesizer with its voices, not the audio element', async () => {
    setSpeed(0.75);
    await listen(anthem);
    expect(midiFetch).toHaveBeenCalledWith('/api/v1/tracks/m1/file', { credentials: 'same-origin' });
    expect(synth.playing).toBe(true);
    expect(synth.rate).toBe(0.75);
    expect(player).toMatchObject({ playing: true, loading: false, note: null, duration: 60 });
    expect(player.voices).toEqual([
      { channel: 0, name: 'Soprano' },
      { channel: 1, name: 'Cello' }
    ]);
    expect(isLoaded('m1')).toBe(true);
  });

  it('pauses, resumes, seeks and changes speed on the synthesizer', async () => {
    await listen(anthem);
    await toggle();
    expect([player.playing, synth.playing]).toEqual([false, false]);
    await toggle();
    expect([player.playing, synth.playing]).toEqual([true, true]);
    seek(30);
    expect([synth.time, player.position]).toEqual([30, 30]);
    seek(500);
    expect(synth.time).toBe(60);
    setSpeed(1.25);
    expect(synth.rate).toBe(1.25);
  });

  it('mutes and solos voices, and starts each track with all of them on', async () => {
    await listen(anthem);
    muteVoice(1);
    expect(synth.mix).toEqual({ muted: [1], solo: [] });
    soloVoice(0);
    expect(player.mix).toEqual({ muted: [1], solo: [0] });
    resetVoices();
    expect(synth.mix).toEqual({ muted: [], solo: [] });
    muteVoice(0);
    await listen(hymn);
    expect(player.mix).toEqual({ muted: [], solo: [] });
    expect(player.voices).toEqual([]);
  });

  it('stops the synthesizer when a recording starts', async () => {
    await listen(anthem);
    await listen(hymn);
    expect(synth.playing).toBe(false);
    expect(media().src).toBe('/api/v1/tracks/t1/file');
  });

  it("doesn't start a MIDI track the listener has left while it loaded", async () => {
    let open!: () => void;
    synth.gate = new Promise((resolve) => (open = resolve));
    const loading = listen(anthem);
    await flush();
    await listen(hymn);
    open();
    await loading;
    expect(synth.playing).toBe(false);
    expect(player.now?.id).toBe('t1');
    expect(player.voices).toEqual([]);
  });

  it('goes back to the start at the end, or round the loop', async () => {
    await listen(anthem);
    seek(59);
    synth.ended?.();
    expect([player.playing, player.position, synth.time]).toEqual([false, 0, 0]);
    expect(synth.playing).toBe(false); // the synthesizer may sleep
    await toggle();
    seek(10);
    markLoop('a');
    seek(59);
    markLoop('b');
    synth.ended?.();
    expect([synth.time, synth.playing]).toEqual([10, true]);
  });

  it('reports a track it could not load, and Play loads it again', async () => {
    synth.fail = true;
    await listen(anthem);
    expect(player.error).toContain("can't be played");
    expect(player.note).toBeNull();
    synth.fail = false;
    await toggle();
    expect(player.error).toBeNull();
    expect(synth.playing).toBe(true);
  });

  it("doesn't let a recording's audio element error over a MIDI track", async () => {
    await listen(hymn);
    await listen(anthem);
    media().dispatchEvent(new Event('error'));
    expect(player.error).toBeNull();
  });
});

describe('the A-B loop in the player', () => {
  beforeEach(() => {
    stopListening();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    clearLoop();
  });

  it('jumps a recording back to A soon after it passes B', async () => {
    await listen(hymn);
    media().duration = 100;
    media().dispatchEvent(new Event('durationchange'));
    seek(10);
    markLoop('a');
    seek(20);
    markLoop('b');
    expect(player.loop).toEqual({ a: 10, b: 20 });
    media().currentTime = 20.02;
    vi.advanceTimersByTime(60);
    expect(media().currentTime).toBe(10);
  });

  it('goes round when B is at the very end', async () => {
    await listen(hymn);
    media().duration = 30;
    media().dispatchEvent(new Event('durationchange'));
    seek(5);
    markLoop('a');
    seek(30);
    markLoop('b');
    media().pause();
    media().dispatchEvent(new Event('ended'));
    expect(media().currentTime).toBe(5);
    expect(player.position).toBe(5);
  });

  it('is forgotten with the track', async () => {
    await listen(hymn);
    seek(3);
    markLoop('a');
    await listen(elegy);
    expect(player.loop).toEqual({ a: null, b: null });
  });

  it('marks nothing with no track', () => {
    markLoop('a');
    expect(player.loop).toEqual({ a: null, b: null });
  });
});
