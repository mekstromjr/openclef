// The voices of a MIDI track (openclef#95): one per MIDI channel the file
// plays on, named so a singer or player finds their line. Mute and solo
// work on these. Pure, so it's tested without a synthesizer.

/** What a MIDI file says about one channel. */
export type ChannelUse = {
  channel: number;
  /** Names of the tracks that play only on this channel. */
  trackNames: string[];
  /** The first instrument chosen for it; null if none (General MIDI: piano). */
  program: number | null;
};

export type Voice = { channel: number; name: string };

/** Which voices are heard. Solo wins: with anything soloed, only the
 * soloed voices sound. */
export type Mix = { muted: number[]; solo: number[] };

export const FULL_MIX: Mix = { muted: [], solo: [] };

/** The parts of a parsed MIDI file this reads (spessasynth_core's BasicMIDI). */
export type MidiShape = {
  tracks: {
    name: string;
    port: number;
    channels: Set<number>;
    events: ArrayLike<{ statusByte: number; data: ArrayLike<number> }>;
  }[];
  portChannelOffsetMap: number[];
};

const PROGRAM_CHANGE = 0xc0;

/** Channel 10 (index 9 on each port) is drums in General MIDI. */
export function isDrums(channel: number): boolean {
  return channel % 16 === 9;
}

/** Channels used by the file, in order, with their names and first program.
 * A channel is a port's channel number plus that port's offset, as the
 * synthesizer numbers them. */
export function channelUses(midi: MidiShape): ChannelUse[] {
  const uses = new Map<number, ChannelUse>();
  for (const track of midi.tracks) {
    const offset = midi.portChannelOffsetMap[track.port] ?? 0;
    const name = usefulName(track.name);
    for (const local of track.channels) {
      const channel = offset + local;
      const use = uses.get(channel) ?? { channel, trackNames: [], program: null };
      // A track over several channels (a type-0 file's only track) is named
      // after the song, not a voice.
      if (name && track.channels.size === 1 && !use.trackNames.includes(name)) use.trackNames.push(name);
      uses.set(channel, use);
    }
    for (let i = 0; i < track.events.length; i++) {
      const event = track.events[i];
      if ((event.statusByte & 0xf0) !== PROGRAM_CHANGE) continue;
      const channel = offset + (event.statusByte & 0x0f);
      const use = uses.get(channel) ?? { channel, trackNames: [], program: null };
      if (use.program === null) use.program = event.data[0] ?? 0;
      uses.set(channel, use);
    }
  }
  return [...uses.values()].sort((a, b) => a.channel - b.channel);
}

/** A track name worth showing: not empty, not "Track 3". */
function usefulName(raw: string): string | null {
  const name = raw.replace(/\s+/g, ' ').trim();
  if (!name || /^(track|tr\.?|untitled)\s*\d*$/i.test(name)) return null;
  return name;
}

/**
 * One voice per channel: the track's own name ("Soprano", "Cello"), else the
 * instrument's ("Acoustic Grand Piano"), else "Channel 3". Repeated names get
 * a number ("Violin 2").
 */
export function voices(uses: ChannelUse[], instrument: (program: number) => string | null): Voice[] {
  const named = uses.map((use) => ({
    channel: use.channel,
    name:
      use.trackNames[0] ??
      (isDrums(use.channel) ? 'Drums' : instrument(use.program ?? 0)) ??
      `Channel ${use.channel + 1}`
  }));
  const seen = new Map<string, number>();
  const total = new Map<string, number>();
  for (const voice of named) total.set(voice.name, (total.get(voice.name) ?? 0) + 1);
  return named.map((voice) => {
    if ((total.get(voice.name) ?? 0) < 2) return voice;
    const n = (seen.get(voice.name) ?? 0) + 1;
    seen.set(voice.name, n);
    return { ...voice, name: `${voice.name} ${n}` };
  });
}

export function audible(channel: number, mix: Mix): boolean {
  if (mix.solo.length) return mix.solo.includes(channel);
  return !mix.muted.includes(channel);
}

function flip(list: number[], channel: number): number[] {
  return list.includes(channel) ? list.filter((c) => c !== channel) : [...list, channel].sort((a, b) => a - b);
}

export function toggleMute(mix: Mix, channel: number): Mix {
  return { ...mix, muted: flip(mix.muted, channel) };
}

export function toggleSolo(mix: Mix, channel: number): Mix {
  return { ...mix, solo: flip(mix.solo, channel) };
}

/** The 128 General MIDI instruments, by program number. */
const GM_INSTRUMENTS = [
  'Acoustic Grand Piano',
  'Bright Acoustic Piano',
  'Electric Grand Piano',
  'Honky-tonk Piano',
  'Electric Piano 1',
  'Electric Piano 2',
  'Harpsichord',
  'Clavinet',
  'Celesta',
  'Glockenspiel',
  'Music Box',
  'Vibraphone',
  'Marimba',
  'Xylophone',
  'Tubular Bells',
  'Dulcimer',
  'Drawbar Organ',
  'Percussive Organ',
  'Rock Organ',
  'Church Organ',
  'Reed Organ',
  'Accordion',
  'Harmonica',
  'Tango Accordion',
  'Nylon Guitar',
  'Steel Guitar',
  'Jazz Guitar',
  'Clean Electric Guitar',
  'Muted Electric Guitar',
  'Overdriven Guitar',
  'Distortion Guitar',
  'Guitar Harmonics',
  'Acoustic Bass',
  'Fingered Bass',
  'Picked Bass',
  'Fretless Bass',
  'Slap Bass 1',
  'Slap Bass 2',
  'Synth Bass 1',
  'Synth Bass 2',
  'Violin',
  'Viola',
  'Cello',
  'Contrabass',
  'Tremolo Strings',
  'Pizzicato Strings',
  'Orchestral Harp',
  'Timpani',
  'String Ensemble 1',
  'String Ensemble 2',
  'Synth Strings 1',
  'Synth Strings 2',
  'Choir Aahs',
  'Voice Oohs',
  'Synth Voice',
  'Orchestra Hit',
  'Trumpet',
  'Trombone',
  'Tuba',
  'Muted Trumpet',
  'French Horn',
  'Brass Section',
  'Synth Brass 1',
  'Synth Brass 2',
  'Soprano Sax',
  'Alto Sax',
  'Tenor Sax',
  'Baritone Sax',
  'Oboe',
  'English Horn',
  'Bassoon',
  'Clarinet',
  'Piccolo',
  'Flute',
  'Recorder',
  'Pan Flute',
  'Blown Bottle',
  'Shakuhachi',
  'Whistle',
  'Ocarina',
  'Square Lead',
  'Sawtooth Lead',
  'Calliope Lead',
  'Chiff Lead',
  'Charang Lead',
  'Voice Lead',
  'Fifths Lead',
  'Bass Lead',
  'New Age Pad',
  'Warm Pad',
  'Polysynth Pad',
  'Choir Pad',
  'Bowed Pad',
  'Metallic Pad',
  'Halo Pad',
  'Sweep Pad',
  'Rain',
  'Soundtrack',
  'Crystal',
  'Atmosphere',
  'Brightness',
  'Goblins',
  'Echoes',
  'Sci-fi',
  'Sitar',
  'Banjo',
  'Shamisen',
  'Koto',
  'Kalimba',
  'Bagpipe',
  'Fiddle',
  'Shanai',
  'Tinkle Bell',
  'Agogo',
  'Steel Drums',
  'Woodblock',
  'Taiko Drum',
  'Melodic Tom',
  'Synth Drum',
  'Reverse Cymbal',
  'Guitar Fret Noise',
  'Breath Noise',
  'Seashore',
  'Bird Tweet',
  'Telephone Ring',
  'Helicopter',
  'Applause',
  'Gunshot'
];

export function gmInstrument(program: number): string | null {
  return GM_INSTRUMENTS[program] ?? null;
}
