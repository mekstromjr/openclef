// Copy the files pdf.js loads at runtime into static/pdfjs/<version>/, so
// the app serves them (and the service worker keeps them for offline use).
// The folder is named after the pdf.js version, which the app reads the
// same way (vite.config.ts): files from two releases never share a path.
//   wasm/            decoders for JBIG2 and CCITT scans and JPEG 2000 images
//   standard_fonts/  the 14 standard fonts, for PDFs that don't embed theirs
//   cmaps/           character maps for CJK text
// Without them pdf.js can't decode a scanned page, which then stays blank
// (black with dark scores on). Run before `vite dev` and `vite build`; the
// copy is ignored by git, so it always matches the installed pdfjs-dist.
import { cpSync, mkdirSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const source = join(root, 'node_modules', 'pdfjs-dist');
const { version } = JSON.parse(readFileSync(join(source, 'package.json'), 'utf8'));
const folder = join(root, 'static', 'pdfjs');
const target = join(folder, version);

// Only this version's files: an older one's are left out of the build.
rmSync(folder, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
for (const folder of ['wasm', 'standard_fonts', 'cmaps']) {
  cpSync(join(source, folder), join(target, folder), {
    recursive: true,
    // quickjs is pdf.js's sandbox for form scripts, which OpenClef never runs.
    filter: (path) => !path.includes('quickjs')
  });
}
console.log(`pdf.js assets copied to ${target}`);
