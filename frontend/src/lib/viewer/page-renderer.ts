/**
 * Drawing a score's pages off screen for the viewer (openclef#107): one
 * render at a time, a cache of the pages near the one shown, each page's
 * size, and the gaps between lines of music found on it.
 *
 * The viewer outlives a document (a setlist swaps pieces), so every render
 * remembers which document it was for and is never cached under another
 * one. Nothing here is reactive: the component reads what it needs and
 * keeps its own state.
 */
import type { PDFDocumentProxy } from 'pdfjs-dist';
import type { PageLook } from './dark-page';
import type { PageShape } from './half-turn';
import { darken, findGaps } from './page-pixels';
import type { Gap } from './split-line';

/** What the renderer reads from the viewer, at the moment it needs it. */
export interface RenderContext {
  /** The document on screen. */
  current(): PDFDocumentProxy | null;
  look(): PageLook;
  /** Pages are shown in pairs. */
  paired(): boolean;
  /** The page on screen (pages far from it leave the cache). */
  page(): number;
  pageCount(): number;
  /** The scale to draw a page of this size at, for one page or a pair. */
  scaleFor(width: number, height: number, pairedAs: boolean): number;
  /** The viewer's size, look and layout, as one string. */
  key(pairedAs: boolean): string;
}

/** How many pages either side of the one shown stay drawn. */
const KEEP_NEAR = 3;

export class PageRenderer {
  /** Drawn pages of the document on screen, by number. */
  readonly cache = new Map<number, HTMLCanvasElement>();
  /** The size, look and layout the cached pages were drawn for. */
  cacheKey = '';
  /** Page sizes in PDF units, for deciding whether two pages can split. */
  readonly shapes = new Map<number, PageShape>();
  /** Gaps between lines of music on each drawn page, found once. */
  readonly gapsOf = new WeakMap<HTMLCanvasElement, Gap[]>();
  private queue: Promise<void> = Promise.resolve();

  constructor(private readonly context: RenderContext) {}

  /** Run `job` after every render already asked for. One at a time keeps
   * memory flat on tablets. */
  enqueue<T>(job: () => Promise<T>): Promise<T> {
    const run = this.queue.then(job);
    this.queue = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  /** A new document: nothing drawn or measured yet. */
  reset() {
    this.cache.clear();
    this.shapes.clear();
  }

  /** Drop the drawn pages if the viewer's size, look or layout changed. */
  fit() {
    const key = this.context.key(this.context.paired());
    if (key !== this.cacheKey) {
      this.cache.clear();
      this.cacheKey = key;
    }
  }

  /** Page `number` of the document on screen, drawn at the viewer's size
   * and look: from the cache, or drawn now. */
  render(number: number): Promise<HTMLCanvasElement> {
    const cached = this.cache.get(number);
    if (cached) return Promise.resolve(cached);
    return this.enqueue(async () => {
      const source = this.context.current();
      if (!source) throw new Error('no document');
      const drawnAs = this.context.look();
      const pairedAs = this.context.paired();
      const { canvas, base } = await this.draw(source, number, pairedAs, () => this.context.current() === source);
      if (this.context.current() !== source) return canvas;
      // Switched theme or layout meanwhile: the page shown is drawn again.
      if (this.context.look() !== drawnAs || this.context.paired() !== pairedAs) return canvas;
      this.shapes.set(number, { width: base.width, height: base.height });
      this.cache.set(number, canvas);
      const page = this.context.page();
      for (const key of this.cache.keys()) if (Math.abs(key - page) > KEEP_NEAR) this.cache.delete(key);
      return canvas;
    });
  }

  /** Draw one page of `source` off screen at the viewer's size and look,
   * as one page or one of a pair. Gaps are found and the page darkened
   * only while `current()` says it is still wanted. */
  async draw(source: PDFDocumentProxy, number: number, pairedAs: boolean, current: () => boolean) {
    const drawnAs = this.context.look();
    const pdfPage = await source.getPage(number);
    const base = pdfPage.getViewport({ scale: 1 });
    const viewport = pdfPage.getViewport({ scale: this.context.scaleFor(base.width, base.height, pairedAs) });
    const canvas = document.createElement('canvas');
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    await pdfPage.render({ canvas, viewport }).promise;
    if (current()) {
      // Here, off the turn: a turn only reads the result. Gaps first: the
      // scan reads dark pixels as ink.
      const gaps = findGaps(canvas, base.height);
      if (gaps) this.gapsOf.set(canvas, gaps);
      if (drawnAs === 'dark') darken(canvas);
    }
    return { canvas, base };
  }

  /** Learn a page's size without drawing it. */
  async measure(number: number) {
    const source = this.context.current();
    if (!source || this.shapes.has(number) || number < 1 || number > this.context.pageCount()) return;
    const base = (await source.getPage(number)).getViewport({ scale: 1 });
    if (this.context.current() === source) this.shapes.set(number, { width: base.width, height: base.height });
  }
}
