import { describe, expect, it } from 'vitest';
import {
  FULL_MIX,
  audible,
  channelUses,
  gmInstrument,
  isDrums,
  toggleMute,
  toggleSolo,
  voices,
  type ChannelUse,
  type MidiShape
} from './voices';

const program = (channel: number, number: number) => ({ statusByte: 0xc0 | channel, data: [number] });
const note = (channel: number) => ({ statusByte: 0x90 | channel, data: [60, 100] });
const track = (name: string, channels: number[], events: { statusByte: number; data: number[] }[] = [], port = 0) => ({
  name,
  port,
  channels: new Set(channels),
  events
});
const shape = (...tracks: MidiShape['tracks']): MidiShape => ({ tracks, portChannelOffsetMap: [0, 16] });

describe('channelUses', () => {
  it('names a channel after the one track that plays only on it', () => {
    const uses = channelUses(
      shape(
        track('Conductor', []),
        track('Soprano', [0], [program(0, 52), note(0)]),
        track('  Alto ', [1], [program(1, 53), note(1)])
      )
    );
    expect(uses).toEqual([
      { channel: 0, trackNames: ['Soprano'], program: 52 },
      { channel: 1, trackNames: ['Alto'], program: 53 }
    ]);
  });

  it("doesn't name voices after a track spanning channels (a type-0 file's song name)", () => {
    const uses = channelUses(shape(track('Hymn', [0, 1], [program(0, 0), program(1, 42), note(0), note(1)])));
    expect(uses.map((use) => use.trackNames)).toEqual([[], []]);
    expect(uses.map((use) => use.program)).toEqual([0, 42]);
  });

  it('ignores placeholder names and keeps the first program change', () => {
    const uses = channelUses(shape(track('Track 3', [2], [program(2, 40), program(2, 41)]), track('untitled', [2])));
    expect(uses).toEqual([{ channel: 2, trackNames: [], program: 40 }]);
  });

  it('numbers channels on a second port after the first sixteen', () => {
    const uses = channelUses(shape(track('Tenor', [0], [program(0, 54)], 1)));
    expect(uses).toEqual([{ channel: 16, trackNames: ['Tenor'], program: 54 }]);
  });

  it('lists channels in order, each name once', () => {
    const uses = channelUses(
      shape(track('Bass', [1], [program(1, 32)]), track('Soprano', [0]), track('Soprano', [0], [program(0, 52)]))
    );
    expect(uses).toEqual([
      { channel: 0, trackNames: ['Soprano'], program: 52 },
      { channel: 1, trackNames: ['Bass'], program: 32 }
    ]);
  });

  it('leaves the program unknown when the file never chooses one', () => {
    expect(channelUses(shape(track('Piano', [3], [note(3)])))[0].program).toBeNull();
  });
});

describe('voices', () => {
  const use = (channel: number, trackNames: string[], program: number | null): ChannelUse => ({
    channel,
    trackNames,
    program
  });

  it("uses the track's name, else the instrument's, else the channel", () => {
    const list = voices(
      [use(0, ['Soprano'], 52), use(1, [], 42), use(2, [], null), use(9, [], 0), use(3, [], 7)],
      (p) => (p === 7 ? null : gmInstrument(p))
    );
    expect(list).toEqual([
      { channel: 0, name: 'Soprano' },
      { channel: 1, name: 'Cello' },
      { channel: 2, name: 'Acoustic Grand Piano' },
      { channel: 9, name: 'Drums' },
      { channel: 3, name: 'Channel 4' }
    ]);
  });

  it('numbers repeated names', () => {
    const list = voices([use(0, [], 40), use(1, [], 40), use(2, [], 42)], gmInstrument);
    expect(list.map((v) => v.name)).toEqual(['Violin 1', 'Violin 2', 'Cello']);
  });
});

describe('the General MIDI names', () => {
  it('cover all 128 programs and nothing past them', () => {
    expect(gmInstrument(0)).toBe('Acoustic Grand Piano');
    expect(gmInstrument(42)).toBe('Cello');
    expect(gmInstrument(52)).toBe('Choir Aahs');
    expect(gmInstrument(127)).toBe('Gunshot');
    expect(gmInstrument(128)).toBeNull();
  });

  it('treat channel 10 of each port as drums', () => {
    expect([9, 25].map(isDrums)).toEqual([true, true]);
    expect([0, 8, 10, 16].map(isDrums)).toEqual([false, false, false, false]);
  });
});

describe('mute and solo', () => {
  it('hears everything at first', () => {
    expect([0, 1, 2].every((c) => audible(c, FULL_MIX))).toBe(true);
  });

  it('mutes and unmutes one voice', () => {
    const muted = toggleMute(FULL_MIX, 1);
    expect([0, 1, 2].map((c) => audible(c, muted))).toEqual([true, false, true]);
    expect(toggleMute(muted, 1)).toEqual(FULL_MIX);
  });

  it('lets solo win over mute, and hears only the soloed voices', () => {
    const mix = toggleSolo(toggleSolo(toggleMute(FULL_MIX, 2), 2), 0);
    expect(mix).toEqual({ muted: [2], solo: [0, 2] });
    expect([0, 1, 2].map((c) => audible(c, mix))).toEqual([true, false, true]);
    // Unsoloing everything brings the mutes back.
    const unsoloed = toggleSolo(toggleSolo(mix, 0), 2);
    expect([0, 1, 2].map((c) => audible(c, unsoloed))).toEqual([true, true, false]);
  });

  it("doesn't change the mix it was given", () => {
    const mix = { muted: [1], solo: [] };
    toggleMute(mix, 3);
    toggleSolo(mix, 3);
    expect(mix).toEqual({ muted: [1], solo: [] });
  });
});
