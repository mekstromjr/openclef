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
  load() {}
}
vi.stubGlobal('Audio', FakeAudio);

const { isLoaded, listen, player, seek, setSpeed, stopListening, toggle } = await import('./player.svelte');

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

  it("reports a file it cannot play, and Play tries it again", async () => {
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
