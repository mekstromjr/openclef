// Where MIDI playback's runtime files live, shared by scripts/midi-assets.mjs
// (which puts them there) and vite.config.ts (which tells the app).
//
// The folder is named after the spessasynth_lib version and the soundfont's
// hash. The browser keeps these files a year without asking again
// (main.static_file), so a new synthesizer must never find an old worklet
// at the same address: the library and its worklet have to match.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const SOUNDFONT = {
  name: 'GeneralUserGS.sf3',
  url: 'https://raw.githubusercontent.com/spessasus/SpessaSynth/6f7505087eba09bdbf345c97f5cf573fc547412e/soundfonts/GeneralUserGS.sf3',
  sha256: 'e2ed326ff44d15f78f2fdc72403b6fa6b77ee7266d3aad0d2198bc95797bc66c'
};

export const PROCESSOR = 'spessasynth_processor.min.js';

export const frontendRoot = join(dirname(fileURLToPath(import.meta.url)), '..');

/** The folder under static/midi/, e.g. "4.4.13-e2ed326ff44d". */
export function midiFolder() {
  const lib = join(frontendRoot, 'node_modules', 'spessasynth_lib', 'package.json');
  const { version } = JSON.parse(readFileSync(lib, 'utf8'));
  return `${version}-${SOUNDFONT.sha256.slice(0, 12)}`;
}
