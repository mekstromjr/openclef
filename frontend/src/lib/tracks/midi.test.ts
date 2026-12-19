import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { PROCESSOR_URL, SOUNDS_URL } from './midi';

// The browser keeps these files a year (main.static_file), so their address
// must change whenever the synthesizer does: a new spessasynth_lib with the
// previous release's worklet from the cache would not play.
const libVersion: string = JSON.parse(
  readFileSync(new URL('../../../node_modules/spessasynth_lib/package.json', import.meta.url), 'utf8')
).version;

describe('MIDI file addresses', () => {
  it('name the installed synthesizer version', () => {
    expect(PROCESSOR_URL).toMatch(
      new RegExp(`^/midi/${libVersion.replaceAll('.', '\\.')}-[0-9a-f]{12}/spessasynth_processor\\.min\\.js$`)
    );
  });

  it('keep the sounds beside the worklet', () => {
    expect(SOUNDS_URL.replace('GeneralUserGS.sf3', '')).toBe(PROCESSOR_URL.replace('spessasynth_processor.min.js', ''));
  });
});
