/**
 * Pieces held open beside the one on screen (openclef#90, #107): the next
 * and previous pieces of a setlist, opened and their first pages drawn
 * ahead, so turning past either end of a piece shows the next at once.
 * Which pieces to keep, and when to prepare one, is decided in standby.ts.
 */
import type { PDFDocumentProxy } from 'pdfjs-dist';
import type { SavedFlow } from './flow';
import type { PageShape } from './half-turn';

/** A piece held open: its document, your flow for it, and the pages drawn
 * for where it opens, at the size, look and layout in `key`. */
export interface Standby {
  url: string;
  doc: PDFDocumentProxy;
  flow: SavedFlow;
  pages: Map<number, HTMLCanvasElement>;
  shapes: Map<number, PageShape>;
  key: string;
}

export class StandbyPool {
  private readonly held = new Map<string, Standby>();
  /** The url being opened ahead right now, if any. */
  preparing: string | null = null;

  has(url: string) {
    return this.held.has(url);
  }

  get(url: string) {
    return this.held.get(url);
  }

  urls() {
    return this.held.keys();
  }

  keep(entry: Standby) {
    this.held.set(entry.url, entry);
  }

  /** Take a piece out to show it: it is no longer beside the one on screen. */
  take(url: string) {
    const entry = this.held.get(url);
    this.held.delete(url);
    return entry;
  }

  /** Close a piece held open and let its document go. */
  close(url: string) {
    const entry = this.take(url);
    void entry?.doc.loadingTask.destroy();
  }

  closeAll() {
    for (const url of [...this.held.keys()]) this.close(url);
  }
}
