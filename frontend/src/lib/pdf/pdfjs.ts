/**
 * Lazy pdf.js loader shared by the upload preview and the score viewer.
 * The library (and its ~1.2 MB worker) downloads on first use only.
 */
let pdfjs: typeof import('pdfjs-dist') | null = null;

export async function loadPdfjs(): Promise<typeof import('pdfjs-dist')> {
  if (!pdfjs) {
    const lib = await import('pdfjs-dist');
    const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
    lib.GlobalWorkerOptions.workerSrc = worker.default;
    pdfjs = lib;
  }
  return pdfjs;
}

/**
 * Where pdf.js finds the files it loads at runtime (copied into static/ by
 * scripts/pdfjs-assets.mjs), and how large an image it decodes at full size.
 *
 * Without `wasmUrl` pdf.js 6 can't decode JBIG2 or CCITT images, the usual
 * compression of scanned scores (IMSLP's among them), and the page stays
 * blank. `canvasMaxAreaInBytes` caps a decoded image at 4096 x 4096 pixels
 * (4 bytes each): pdf.js shrinks anything bigger before drawing, by halves.
 * A 1200-dpi scan page is 136 megapixels, far past what iPad Safari draws,
 * and a screen-sized page needs a small part of that.
 */
declare const __PDFJS_VERSION__: string;

/** Where scripts/pdfjs-assets.mjs puts pdf.js's runtime files: a folder per
 * pdf.js version (see vite.config.ts). */
export const PDFJS_ASSETS = `/pdfjs/${__PDFJS_VERSION__}/`;

export const DOCUMENT_OPTIONS = {
  wasmUrl: `${PDFJS_ASSETS}wasm/`,
  standardFontDataUrl: `${PDFJS_ASSETS}standard_fonts/`,
  cMapUrl: `${PDFJS_ASSETS}cmaps/`,
  cMapPacked: true,
  canvasMaxAreaInBytes: 4096 * 4096 * 4
} as const;

