// Put the files MIDI playback loads at runtime (openclef#95) into
// static/midi/, so the app serves them itself:
//   spessasynth_processor.min.js  the synthesizer's AudioWorklet, copied from
//                                 the installed spessasynth_lib (they must match)
//   GeneralUserGS.sf3             the General MIDI sounds: GeneralUser GS 2.0.3
//                                 by S. Christian Collins, as compressed by the
//                                 SpessaSynth project. Downloaded from a pinned
//                                 commit and checked against its SHA-256.
// The folder is ignored by git (the sounds are 8 MB) and kept out of the
// service worker's app shell: only someone who plays a MIDI track fetches
// them. A downloaded copy is kept in node_modules/.cache, so `vite dev`
// doesn't fetch it again each start.
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SOUNDFONT = {
  name: 'GeneralUserGS.sf3',
  url: 'https://raw.githubusercontent.com/spessasus/SpessaSynth/6f7505087eba09bdbf345c97f5cf573fc547412e/soundfonts/GeneralUserGS.sf3',
  sha256: 'e2ed326ff44d15f78f2fdc72403b6fa6b77ee7266d3aad0d2198bc95797bc66c'
};

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const target = join(root, 'static', 'midi');
const cache = join(root, 'node_modules', '.cache', 'openclef-midi');

const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

async function soundfont() {
  const cached = join(cache, SOUNDFONT.name);
  if (existsSync(cached) && sha256(readFileSync(cached)) === SOUNDFONT.sha256) return cached;
  console.log(`Downloading ${SOUNDFONT.name} ...`);
  const response = await fetch(SOUNDFONT.url);
  if (!response.ok) throw new Error(`${SOUNDFONT.url}: HTTP ${response.status}`);
  const bytes = Buffer.from(await response.arrayBuffer());
  const got = sha256(bytes);
  if (got !== SOUNDFONT.sha256) {
    throw new Error(`${SOUNDFONT.name}: SHA-256 is ${got}, expected ${SOUNDFONT.sha256}. Not using it.`);
  }
  mkdirSync(cache, { recursive: true });
  writeFileSync(cached, bytes);
  return cached;
}

rmSync(target, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
copyFileSync(
  join(root, 'node_modules', 'spessasynth_lib', 'dist', 'spessasynth_processor.min.js'),
  join(target, 'spessasynth_processor.min.js')
);
copyFileSync(await soundfont(), join(target, SOUNDFONT.name));
console.log(`MIDI assets ready in ${target}`);
