import { readFileSync } from 'node:fs';
import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vite';
import { midiFolder } from './scripts/midi-files.mjs';

// pdf.js loads its decoders, fonts and character maps from a folder named
// after its version (scripts/pdfjs-assets.mjs). A new pdf.js then asks for
// new paths, which a service worker still running the previous release
// sends to the server instead of answering with the previous release's
// files from its cache (openclef#101).
const pdfjsVersion: string = JSON.parse(
  readFileSync(new URL('./node_modules/pdfjs-dist/package.json', import.meta.url), 'utf8')
).version;

export default defineConfig({
  plugins: [tailwindcss(), sveltekit()],
  define: {
    __PDFJS_VERSION__: JSON.stringify(pdfjsVersion),
    // The same idea for MIDI playback's worklet and sounds (scripts/midi-files.mjs).
    __MIDI_FOLDER__: JSON.stringify(midiFolder())
  },
  server: {
    port: 5173,
    // The Vite dev server passes API calls to the FastAPI backend, so the
    // app runs on one origin as it does in production, where the Python
    // app serves both the static build and the API.
    proxy: {
      '/api': 'http://localhost:8000',
      '/health': 'http://localhost:8000'
    }
  }
});
