<script lang="ts">
  /**
   * Score viewer: one page at a time, fitted to the available space.
   *
   * No persistent toolbar. Tap the right side (or swipe left) for the next
   * page, the left side for the previous one, the top strip for the menu.
   * Keys: Space / Enter / → / ↓ / PageDown next, Shift+Space / Shift+Enter
   * / ← / ↑ / PageUp previous, Home / End, F fullscreen. Bluetooth page-turn
   * pedals send these; one that sends something else is learned in
   * Settings ($lib/viewer/page-keys).
   *
   * Each page renders once into an off-screen canvas; turning copies it to
   * the visible canvas. After every turn the neighbouring pages render
   * ahead, so turns feel instant.
   *
   * Half-page turns, when this device has them on (openclef#66): a turn
   * forward first shows the top half of the next page over the bottom half
   * of this one, drawn from the two cached pages; the next turn shows the
   * next page whole ($lib/viewer/half-turn). Pages of different shapes,
   * and the ends of a piece, turn whole. The split falls in a gap between
   * lines of music where there is one (openclef#70, $lib/viewer/split-line):
   * each page is scanned for empty rows once, when it renders.
   *
   * Dark scores (openclef#41, $lib/viewer/dark-page): each page is turned
   * over once, as it renders, after the scan for gaps (which reads ink as
   * dark). A device too slow for that gets a CSS filter over the page and
   * its notes instead, for the rest of the session.
   *
   * With a `partId`, the part's pencil markings are drawn over the page,
   * and Annotate in the menu draws them (openclef#59; $lib/annotations).
   * In Pencil mode (openclef#68) a stylus draws at any time and fingers
   * keep turning pages; Annotate only opens the tools ($lib/viewer/pencil).
   *
   * Full size (openclef#75): the viewer can fill the window, covering the
   * app's navigation and the page around it (`filled`). The setlist player
   * always fills (`alwaysFill`); a piece's page switches it from the menu,
   * the corner button or F. Browser fullscreen is a step further, hiding
   * the browser's own bars. The page counter, the title and the corner
   * button show for a moment after each turn, then fade.
   *
   * Two pages side by side (openclef#76, $lib/viewer/two-page): with the
   * device setting on and the viewer wider than tall, pages show in pairs
   * on the one canvas, at one height, each with its own notes, and a turn
   * moves a pair. Half-page turns don't apply then.
   *
   * Inside a setlist the player passes `onEnd` / `onStart`: turning past
   * the last page (or before the first) moves to the next (or previous)
   * piece instead of stopping. The component stays mounted across pieces,
   * so fullscreen survives; only `url` changes. It also passes a piece
   * list (openclef#79) as `overlay`, drawn inside the viewer so it shows in
   * fullscreen; while it is open (`paused`) the viewer leaves keys alone,
   * and `onKey` sees every key first.
   */
  import type { PDFDocumentProxy } from 'pdfjs-dist';
  import { onDestroy, tick, untrack, type Snippet } from 'svelte';
  import { DOCUMENT_OPTIONS, loadPdfjs } from '$lib/pdf/pdfjs';
  import { keepAwake, type WakeState } from '$lib/viewer/wake-lock';
  import { pageTurn } from '$lib/viewer/page-keys';
  import { pedal } from '$lib/viewer/pedal.svelte';
  import { sameShape, type PageShape } from '$lib/viewer/half-turn';
  import { halfTurns } from '$lib/viewer/half-turns.svelte';
  import { fitSpread, nextPair, pairStart, pairing, partner, previousPair } from '$lib/viewer/two-page';
  import { setTwoPages, twoPages } from '$lib/viewer/two-pages.svelte';
  import { keptPages, shouldPrepare, toClose, type Neighbours } from '$lib/viewer/standby';
  import { PageGestures, gestureKind, penDraws, undoPage } from '$lib/viewer/pencil';
  import { pencil } from '$lib/viewer/pencil.svelte';
  import { HALF, SCAN, MIN_GAP_POINTS, gapsFromRows, inkByRow, chooseSplit, type Gap, type Split } from '$lib/viewer/split-line';
  import { darkenPixels } from '$lib/viewer/dark-page';
  import { currentLook, recordDarkening } from '$lib/viewer/score-theme.svelte';
  import { Annotator } from '$lib/annotations/annotator.svelte';
  import type { PageSize } from '$lib/annotations/strokes';
  import AnnotationOverlay from './AnnotationOverlay.svelte';
  import AnnotationToolbar from './AnnotationToolbar.svelte';
  import ExportNotes from './ExportNotes.svelte';
  import FlowEditor from './FlowEditor.svelte';
  import { api } from '$lib/api';
  import { isUnreachable } from '$lib/offline/prepared';
  import { fallbackTimeout, hasSavedPdf, keepFlow, savedFlow } from '$lib/offline/store.svelte';
  import {
    backStep,
    forwardStep,
    isPlain,
    jumpsAfter,
    ordinal,
    playing,
    sequence,
    stepOf,
    timeThrough,
    type SavedFlow,
    type Segment
  } from '$lib/viewer/flow';
  import MusicTools from './MusicTools.svelte';
  import { tools, viewerMounted, viewerUnmounted } from '$lib/tools/tools.svelte';
  import Icon from '$lib/components/Icon.svelte';

  let {
    url,
    downloadUrl,
    onEnd,
    onStart,
    endLabel,
    startAt = 'first',
    preloaded = null,
    partId = null,
    title = null,
    heading = null,
    alwaysFill = false,
    menu,
    overlay,
    paused = false,
    onKey,
    neighbours = null,
    piece = null
  }: {
    url: string;
    downloadUrl: string;
    /** Called when turning forward on the last page. */
    onEnd?: () => void;
    /** Called when turning back on the first page. */
    onStart?: () => void;
    /** Shown on the last page, e.g. "Next: Ave Maria". */
    endLabel?: string;
    /** Page to open on: the first, or the last (when coming back a piece). */
    startAt?: 'first' | 'last';
    /** The PDF's bytes, already fetched; falls back to `url` if it fails. */
    preloaded?: Promise<ArrayBuffer> | null;
    /** The part shown, for its annotations (openclef#59). None: no notes. */
    partId?: string | null;
    /** The piece's name, for the list of notes waiting to be saved. */
    title?: string | null;
    /** Extra controls for the top menu. */
    menu?: Snippet<[{ close: () => void }]>;
    /** Shown for a moment when a document opens, e.g. the piece and its
     * place in the setlist. */
    heading?: string | null;
    /** Always fill the window (the setlist player). */
    alwaysFill?: boolean;
    /** Drawn over the score inside the viewer (stays in fullscreen). */
    overlay?: Snippet;
    /** Something over the score has the keys: don't turn pages. */
    paused?: boolean;
    /** Sees each key first; true means it was handled. */
    onKey?: (event: KeyboardEvent) => boolean;
    /** The pieces either side in a setlist, kept open so turning past
     * either end is instant (openclef#90). */
    neighbours?: Neighbours | null;
    /** The piece shown, for the Tools panel's practice tracks (openclef#95). */
    piece?: { id: string; title: string } | null;
  } = $props();

  let container: HTMLDivElement;
  let canvas: HTMLCanvasElement;
  let doc = $state<PDFDocumentProxy | null>(null);
  let pageCount = $state(0);
  let page = $state(1);
  // Your page flow for this part (openclef#86): the order pages play in.
  // `step` is the place in it; with no flow the order is every page.
  let flowSegments = $state<Segment[]>([]);
  // Switched off, the flow is kept and pages play in order (openclef#88).
  let flowOn = $state(true);
  let flowSwitching = $state(false);
  /** The viewer is wider than tall: two pages can show (openclef#89). */
  let wide = $state(false);
  const order = $derived(sequence(playing({ segments: flowSegments, enabled: flowOn }), pageCount));
  /** A flow is saved for this part, on or off. */
  const flowSaved = $derived(pageCount > 0 && flowSegments.length > 0 && !isPlain(flowSegments, pageCount));
  /** A flow is saved and on: turns follow it. */
  const hasFlow = $derived(flowSaved && flowOn);
  let step = $state(0);
  let flowOpen = $state(false);
  /** Showing the top half of `page + 1` over the bottom half of `page`. */
  let split = $state(false);
  /** Where the screen splits, as fractions of the page height. */
  let splitAt = $state<Split>(HALF);
  /** Showing pages in pairs: `page` is the left one. */
  let paired = $state(false);
  /** The pair on screen: each page's size, and how much of the width the
   * left page takes. */
  let pair = $state<{ left: PageSize; right: PageSize | null; leftShare: number } | null>(null);
  const pairRight = $derived(paired && pair?.right ? page + 1 : null);
  let status = $state<'loading' | 'ready' | 'failed'>('loading');
  /** A page of this score has been drawn. Until then the page stays
   * hidden: a canvas not yet drawn is a small blank box, and a large scan
   * can take seconds to draw its first page. */
  let painted = $state(false);
  let menuOpen = $state(false);
  let menuElement = $state<HTMLElement>();
  // Where focus was before the keyboard opened the menu, to go back to.
  let menuReturn: HTMLElement | null = null;
  /** The metronome, tuner and pitch pipe panel (openclef#80-#82). */
  let toolsOpen = $state(false);
  viewerMounted();
  onDestroy(viewerUnmounted);
  // Download with notes (openclef#67).
  let exportOpen = $state(false);
  /** Covering the window, app navigation included (not browser fullscreen). */
  let filled = $state(untrack(() => alwaysFill));
  /** Filling only because browser fullscreen isn't available or didn't
   * answer: Exit fullscreen undoes it. */
  let fillInstead = $state(false);
  let fullscreen = $state(false);
  let wake = $state<WakeState>('off');
  // Performing: fullscreen, or the overlay that stands in for it. The
  // screen stays on for as long as it lasts.
  const performing = $derived(fullscreen || filled);

  // What sits over the page (counter, title, corner button) shows after a
  // turn and fades, so nothing covers the music while playing.
  const HUD_MS = 2500;
  let hud = $state(true);
  let hudTimer: ReturnType<typeof setTimeout> | undefined;
  let headingShown = $state(false);
  let headingTimer: ReturnType<typeof setTimeout> | undefined;
  function showHud() {
    hud = true;
    clearTimeout(hudTimer);
    hudTimer = setTimeout(() => (hud = false), HUD_MS);
  }
  function showHeading() {
    headingShown = true;
    clearTimeout(headingTimer);
    headingTimer = setTimeout(() => (headingShown = false), HUD_MS);
  }
  onDestroy(() => {
    clearTimeout(hudTimer);
    clearTimeout(headingTimer);
  });

  /** Fill the window, or stop. The player always fills. */
  export function toggleFill() {
    menuOpen = false;
    if (alwaysFill) return;
    filled = !filled;
  }
  $effect(() => {
    if (!performing) return;
    const release = keepAwake((state) => (wake = state));
    return () => {
      release();
      wake = 'off';
    };
  });
  let jumpTo = $state('');

  // Dark scores: darkened pixel by pixel, or by the filter once this
  // device has proved too slow for that.
  const look = $derived(currentLook());
  $effect(() => {
    void look;
    void twoPages.on;
    untrack(() => status === 'ready' && void show(page, split));
  });

  /** Turn a rendered page dark, timing it against the budget. */
  function darken(rendered: HTMLCanvasElement) {
    const started = performance.now();
    const context = rendered.getContext('2d');
    if (!context) return;
    const image = context.getImageData(0, 0, rendered.width, rendered.height);
    darkenPixels(image.data);
    context.putImageData(image, 0, 0);
    recordDarkening(performance.now() - started);
  }

  // Pencil markings (openclef#59). One annotator for the viewer's life, so
  // a setlist moving between pieces saves the last one's notes first.
  const annotator = new Annotator();
  let pageSize = $state<PageSize | null>(null);
  $effect(() => {
    const id = partId;
    const name = title;
    untrack(() => {
      // A setlist moving on closes the download panel: it was for that piece.
      exportOpen = false;
      void annotator.open(id, name);
    });
  });

  /** Every pointer draws, so none turns pages (Annotate without Pencil mode). */
  const fingersOwnPage = $derived(annotator.drawing && !pencil.on);
  /** The page undo and redo act on (the half last drawn on, mid half turn). */
  const toolsPage = $derived(undoPage(page, split || pairRight !== null, annotator.lastPage));

  function startDrawing() {
    menuOpen = false;
    // Fingers will draw, and their strokes belong to one page: finish a
    // half turn first. In Pencil mode the stylus draws on either half.
    if (split && !pencil.on) void goStep(step + 1);
    annotator.setPreference('visible', true);
    annotator.drawing = true;
  }

  function stopDrawing() {
    annotator.drawing = false;
    void annotator.flush();
  }

  const cache = new Map<number, HTMLCanvasElement>();
  let cacheKey = '';
  let renderQueue: Promise<void> = Promise.resolve();

  /** A piece held open beside the one on screen (openclef#90): its
   * document, your flow for it, and the pages drawn for where it opens,
   * at the size, look and layout in `key`. */
  interface Standby {
    url: string;
    doc: PDFDocumentProxy;
    flow: SavedFlow;
    pages: Map<number, HTMLCanvasElement>;
    shapes: Map<number, PageShape>;
    key: string;
  }
  const standby = new Map<string, Standby>();
  let preparing: string | null = null;
  /** The url the document on screen was opened from. */
  let openedUrl: string | null = null;

  function closeStandby(url: string) {
    const held = standby.get(url);
    standby.delete(url);
    void held?.doc.loadingTask.destroy();
  }

  /** The document on screen is being replaced: keep it open (with the
   * pages on screen) if it is now a piece either side, else close it.
   * Pieces held open that are no longer either side are closed. */
  function retire() {
    const leaving = doc;
    const url = openedUrl;
    const around = untrack(() => neighbours);
    if (leaving && url && !standby.has(url) && toClose([url], around).length === 0) {
      const pages = new Map<number, HTMLCanvasElement>();
      for (const number of keptPages(page, split || pairRight !== null, pageCount)) {
        const drawn = cache.get(number);
        if (drawn) pages.set(number, drawn);
      }
      standby.set(url, { url, doc: leaving, flow: { segments: flowSegments, enabled: flowOn }, pages, shapes: new Map(shapes), key: cacheKey });
    } else {
      void leaving?.loadingTask.destroy();
    }
    for (const gone of toClose(standby.keys(), around)) closeStandby(gone);
    doc = null;
  }

  /** Pairs for a document with this flow, on this screen. */
  function pairsFor(flow: SavedFlow, count: number) {
    const flowPlays = playing(flow).length > 0 && !isPlain(flow.segments, count);
    return !flowPlays && pairing(twoPages.on, container.clientWidth, container.clientHeight);
  }

  /** Open the next piece ahead: document, flow, and the page(s) it opens
   * on, drawn through the same one-at-a-time queue as the pages on screen.
   * Runs after the piece on screen has shown its page. */
  async function prepareNext(token: number) {
    const next = untrack(() => neighbours?.next);
    if (!shouldPrepare(next, standby.keys(), preparing, openedUrl)) return;
    preparing = next.url;
    let loaded: PDFDocumentProxy | null = null;
    try {
      const lib = await loadPdfjs();
      // A copy: pdf.js takes the buffer it's given, and the player may still
      // hand its own to the viewer if this one is closed unused.
      const fetched = next.bytes?.() ?? null;
      const data = fetched ? await fetched.then((b) => new Uint8Array(b).slice(), () => null) : null;
      loaded = await lib.getDocument({ ...DOCUMENT_OPTIONS, ...(data ? { data } : { url: next.url, withCredentials: true }) }).promise;
      const flow = await loadFlow(next.partId);
      const stillNext = () => token === loadToken && untrack(() => neighbours?.next?.url) === next.url;
      if (!stillNext()) return;
      const pairedAs = pairsFor(flow, loaded.numPages);
      const entry: Standby = { url: next.url, doc: loaded, flow, pages: new Map(), shapes: new Map(), key: keyFor(pairedAs) };
      standby.set(next.url, entry);
      const source = loaded;
      loaded = null;
      if (next.drawAhead === false) return;
      const first = sequence(playing(flow), source.numPages)[0] ?? 1;
      const pages = pairedAs ? [pairStart(first), partner(pairStart(first), source.numPages)].filter((n): n is number => !!n) : [first];
      for (const number of pages) {
        const job = renderQueue.then(() => drawPage(source, number, pairedAs, () => standby.get(next.url) === entry));
        renderQueue = job.then(() => undefined, () => undefined);
        const { canvas: drawn, base } = await job;
        if (standby.get(next.url) !== entry) return;
        entry.pages.set(number, drawn);
        entry.shapes.set(number, { width: base.width, height: base.height });
      }
    } catch {
      // Not ready ahead: it opens the usual way when reached.
    } finally {
      void loaded?.loadingTask.destroy();
      if (preparing === next.url) preparing = null;
    }
  }
  let loadToken = 0;
  /** Page sizes in PDF units, for deciding whether two pages can split. */
  const shapes = new Map<number, PageShape>();
  let showToken = 0;
  /** Gaps between lines of music on each rendered page, found once. */
  const gapsOf = new WeakMap<HTMLCanvasElement, Gap[]>();

  /** Scan a rendered page for bands of empty rows. Only the rows a split
   * can use are read. A page that can't be read gets none: half. */
  function scanGaps(rendered: HTMLCanvasElement, pagePoints: number) {
    try {
      const firstRow = Math.floor(rendered.height * SCAN[0]);
      const rows = Math.ceil(rendered.height * SCAN[1]) - firstRow;
      const context = rendered.getContext('2d');
      if (!context || rows <= 0) return;
      const { data } = context.getImageData(0, firstRow, rendered.width, rows);
      const minRows = Math.max(1, Math.round((MIN_GAP_POINTS / pagePoints) * rendered.height));
      gapsOf.set(rendered, gapsFromRows(inkByRow(data, rendered.width, rows), firstRow, rendered.height, minRows));
    } catch {
      // Unreadable canvas: the split stays at half.
    }
  }

  // Only `url` opens a document: whatever open() reads before its first
  // await (the page on screen, the flow, the screen size) must not.
  $effect(() => {
    const source = url;
    untrack(() => void open(source));
  });

  onDestroy(() => {
    annotator.close();
    loadToken++;
    void doc?.loadingTask.destroy();
    for (const url of [...standby.keys()]) closeStandby(url);
  });

  async function open(source: string) {
    const token = ++loadToken;
    // Take the piece out of standby before retiring the one on screen:
    // retiring closes what isn't either side, and this one is about to be
    // on screen, not beside it.
    const ready = standby.get(source);
    standby.delete(source);
    retire();
    openedUrl = source;
    status = 'loading';
    painted = false;
    cache.clear();
    shapes.clear();
    page = 1;
    step = 0;
    split = false;
    // Read once per document, without making them dependencies of the effect.
    const [bytes, openAt] = untrack(() => [preloaded, startAt] as const);
    if (ready) return adopt(ready, token, openAt);
    const flowLoading = loadFlow(untrack(() => partId));
    try {
      const lib = await loadPdfjs();
      // pdf.js hands the buffer to its worker, so each preload opens once.
      const data = bytes ? await bytes.then((b) => new Uint8Array(b), () => null) : null;
      const loaded = await lib.getDocument({ ...DOCUMENT_OPTIONS, ...(data ? { data } : { url: source, withCredentials: true }) }).promise;
      if (token !== loadToken) return void loaded.loadingTask.destroy();
      doc = loaded;
      // Clear again: a render for the previous document may have finished
      // since open() started (renderPage won't cache it, but be certain).
      cache.clear();
      pageCount = loaded.numPages;
      const flow = await flowLoading;
      flowSegments = flow.segments;
      flowOn = flow.enabled !== false;
      if (token !== loadToken) return;
      status = 'ready';
      showHeading();
      await goStep(openAt === 'last' ? order.length - 1 : 0);
      await settle(token, loaded);
    } catch {
      if (token === loadToken) status = 'failed';
    }
  }

  /** Open a piece held ready: its pages drawn for this screen show at
   * once (openclef#90). */
  async function adopt(ready: Standby, token: number, openAt: 'first' | 'last') {
    doc = ready.doc;
    pageCount = ready.doc.numPages;
    flowSegments = ready.flow.segments;
    flowOn = ready.flow.enabled !== false;
    for (const [number, shape] of ready.shapes) shapes.set(number, shape);
    // Drawn for this size, look and layout: use them. Otherwise drawn again.
    const key = keyFor(pairsFor(ready.flow, pageCount));
    if (ready.key === key) {
      cacheKey = key;
      for (const [number, drawn] of ready.pages) cache.set(number, drawn);
    }
    status = 'ready';
    showHeading();
    try {
      await goStep(openAt === 'last' ? order.length - 1 : 0);
      await settle(token, ready.doc);
    } catch {
      if (token === loadToken) status = 'failed';
    }
  }

  /** After a piece shows its page: open the next one ahead, and learn
   * every page's size in the background (a fast run of presses must not
   * reach a page that hasn't been measured, or it turns whole). */
  async function settle(token: number, shown: PDFDocumentProxy) {
    void prepareNext(token);
    for (let number = 1; number <= shown.numPages && token === loadToken; number++) {
      await measure(number).catch(() => {});
    }
  }

  /** Your flow for a part, from the server, or this device's saved copy
   * when the server can't be reached. None: page order. */
  async function loadFlow(id: string | null): Promise<SavedFlow> {
    const none: SavedFlow = { segments: [] };
    if (!id) return none;
    try {
      // A saved part doesn't wait on a network that never answers.
      const flow = await api.get<SavedFlow>(`/api/v1/parts/${id}/flow`, hasSavedPdf(id) ? fallbackTimeout() : {});
      void keepFlow(id, flow);
      return flow;
    } catch (error) {
      if (!isUnreachable(error)) return none;
      return (await savedFlow<SavedFlow>(id)) ?? none;
    }
  }

  /** Switch your flow off (page order, kept) or on again, staying on the
   * page you're looking at. Needs the server, like changing the flow. */
  async function switchFlow(on: boolean) {
    if (!partId || flowSwitching || on === flowOn) return;
    const id = partId;
    const at = page;
    flowSwitching = true;
    flowOn = on;
    void goStep(stepOf(order, at, 0));
    try {
      const saved = await api.patch<SavedFlow>(`/api/v1/parts/${id}/flow`, { enabled: on });
      void keepFlow(id, saved);
    } catch {
      // Not saved: show what the server still has.
      if (partId === id) {
        flowOn = !on;
        void goStep(stepOf(order, page, 0));
      }
    } finally {
      flowSwitching = false;
    }
  }

  /** Show a place in the order (the flow, or page order). */
  function goStep(target: number, asSplit = false) {
    step = Math.min(Math.max(0, target), Math.max(0, order.length - 1));
    const shown = show(order[step] ?? 1, asSplit);
    // A jump's destination isn't page + 1: render it ahead too.
    const upcoming = order[step + 1];
    if (upcoming && upcoming !== order[step] + 1) void renderPage(upcoming).catch(() => {});
    return shown;
  }

  /** Size the page should render at: fit inside the container, HiDPI-aware. */
  function targetSize(width: number, height: number, pairedAs = paired) {
    const box = container.getBoundingClientRect();
    // In pairs a page gets about half the width (exactly, for two pages of
    // one shape); the spread is fitted precisely when drawn.
    const fit = Math.min((pairedAs ? box.width / 2 : box.width) / width, box.height / height);
    return { scale: fit * (window.devicePixelRatio || 1), cssWidth: width * fit, cssHeight: height * fit };
  }

  function renderPage(number: number): Promise<HTMLCanvasElement> {
    const cached = cache.get(number);
    if (cached) return Promise.resolve(cached);
    // Serialise renders: one at a time keeps memory flat on tablets.
    const job = renderQueue.then(async () => {
      if (!doc) throw new Error('no document');
      // The viewer outlives a document (a setlist swaps `url`), so a render
      // can finish after the next piece has opened. Remember which document
      // this page belongs to, and never cache it under another one.
      const source = doc;
      const drawnAs = look;
      const pairedAs = paired;
      const { canvas: offscreen, base } = await drawPage(source, number, pairedAs, () => doc === source);
      if (doc !== source) return offscreen;
      // Switched theme meanwhile: the page shown is drawn again.
      if (look !== drawnAs || paired !== pairedAs) return offscreen;
      shapes.set(number, { width: base.width, height: base.height });
      cache.set(number, offscreen);
      // Keep only pages near the current one.
      for (const key of cache.keys()) if (Math.abs(key - page) > 3) cache.delete(key);
      return offscreen;
    });
    renderQueue = job.then(() => undefined, () => undefined);
    return job;
  }

  /** Draw one page of `source` off screen at the viewer's size and look,
   * as one page or one of a pair. Gaps are found and the page darkened
   * only while `current()` says it is still wanted. */
  async function drawPage(source: PDFDocumentProxy, number: number, pairedAs: boolean, current: () => boolean) {
    const drawnAs = look;
    const pdfPage = await source.getPage(number);
    const base = pdfPage.getViewport({ scale: 1 });
    const { scale } = targetSize(base.width, base.height, pairedAs);
    const viewport = pdfPage.getViewport({ scale });
    const canvas = document.createElement('canvas');
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    await pdfPage.render({ canvas, viewport }).promise;
    if (current()) {
      // Here, off the turn: a turn only reads the result. Gaps first: the
      // scan reads dark pixels as ink.
      scanGaps(canvas, base.height);
      if (drawnAs === 'dark') darken(canvas);
    }
    return { canvas, base };
  }

  /** Learn a page's size without rendering it (cheap: no drawing). */
  async function measure(number: number) {
    const source = doc;
    if (!source || shapes.has(number) || number < 1 || number > pageCount) return;
    const base = (await source.getPage(number)).getViewport({ scale: 1 });
    if (doc === source) shapes.set(number, { width: base.width, height: base.height });
  }

  /** `number` and the page after it can share the screen. A page not yet
   * measured can't: the turn is whole rather than late. */
  const canSplit = (number: number) => sameShape(shapes.get(number), shapes.get(number + 1));

  /** Pages render at the viewer's size, look and layout: drop them when
   * any of those changed. */
  function keyFor(pairedAs: boolean) {
    return `${container.clientWidth}x${container.clientHeight}:${look}:${pairedAs ? 'pairs' : 'single'}`;
  }

  function sizeCache() {
    const key = keyFor(paired);
    if (key !== cacheKey) {
      cache.clear();
      cacheKey = key;
    }
  }

  /** Show the pair holding page `number`, side by side at one height. */
  async function showPair(number: number, token: number, shown: PDFDocumentProxy) {
    const first = pairStart(Math.min(Math.max(1, number), pageCount));
    const second = partner(first, pageCount);
    if (first !== page) void annotator.flush();
    page = first;
    split = false;
    splitAt = HALF;
    sizeCache();
    const [left, right] = await Promise.all([renderPage(first), second ? renderPage(second) : null]);
    if (token !== showToken || doc !== shown) return;
    const sizes = [first, ...(second ? [second] : [])].map((number) => shapes.get(number));
    if (sizes.some((size) => !size)) return;
    const [leftSize, rightSize] = sizes as PageSize[];
    const box = container.getBoundingClientRect();
    const spread = fitSpread(sizes as PageSize[], box.width, box.height);
    const ratio = window.devicePixelRatio || 1;
    const widths = spread.widths.map((width) => Math.round(width * ratio));
    const height = Math.round(spread.height * ratio);
    canvas.width = widths.reduce((sum, width) => sum + width, 0);
    canvas.height = height;
    canvas.style.width = `${spread.widths.reduce((sum, width) => sum + width, 0)}px`;
    canvas.style.height = `${spread.height}px`;
    const context = canvas.getContext('2d');
    context?.drawImage(left, 0, 0, widths[0], height);
    if (right) context?.drawImage(right, widths[0], 0, widths[1], height);
    painted = true;
    pageSize = leftSize;
    pair = { left: leftSize, right: rightSize ?? null, leftShare: widths[0] / canvas.width };
    // Render ahead: the next pair first, then the previous one.
    for (const ahead of [first + 2, first + 3, first - 2, first - 1]) {
      if (ahead >= 1 && ahead <= pageCount) void renderPage(ahead).catch(() => {});
    }
  }

  async function show(number: number, asSplit = false) {
    if (!doc) return;
    showHud();
    const shown = doc;
    // Each call supersedes the last: a slow render must not paint over a
    // later turn, and a half step leaves `page` the same.
    const token = ++showToken;
    // A flow shows one page at a time: pairs go by page number (1-2, 3-4).
    wide = container.clientWidth > container.clientHeight;
    paired = !hasFlow && pairing(twoPages.on, container.clientWidth, container.clientHeight);
    if (paired) return showPair(number, token, shown);
    pair = null;
    const target = Math.min(Math.max(1, number), pageCount);
    const splitting = asSplit && target < pageCount;
    // Save this page's notes before showing another.
    if (target !== page) void annotator.flush();
    page = target;
    split = splitting;
    sizeCache();
    // Know the neighbours' sizes before the next press asks.
    void measure(target + 1).catch(() => {});
    void measure(target - 1).catch(() => {});
    if (splitting) void measure(target + 2).catch(() => {});
    const [rendered, above] = await Promise.all([renderPage(target), splitting ? renderPage(target + 1) : null]);
    if (token !== showToken || doc !== shown) return;
    const pdfPage = await shown.getPage(target);
    if (token !== showToken || doc !== shown) return;
    const base = pdfPage.getViewport({ scale: 1 });
    const { cssWidth, cssHeight } = targetSize(base.width, base.height);
    pageSize = { width: base.width, height: base.height };
    shapes.set(target, pageSize);
    canvas.width = rendered.width;
    canvas.height = rendered.height;
    canvas.style.width = `${cssWidth}px`;
    canvas.style.height = `${cssHeight}px`;
    const context = canvas.getContext('2d');
    context?.drawImage(rendered, 0, 0);
    if (above) {
      // The next page's top over this one, down to a gap between lines of
      // music; this page shows from its own next gap, with blank paper in
      // between. Same shape, so fractions of the height line up (to within
      // a pixel; the top is scaled to fit exactly).
      splitAt = chooseSplit(gapsOf.get(above) ?? null, gapsOf.get(rendered) ?? null, base.height);
      const topRows = Math.round(rendered.height * splitAt.top);
      const fromRows = Math.round(rendered.height * splitAt.from);
      if (context && fromRows > topRows) {
        context.fillStyle = look === 'dark' ? '#000' : '#fff';
        context.fillRect(0, topRows, rendered.width, fromRows - topRows);
      }
      context?.drawImage(above, 0, 0, above.width, Math.round(above.height * splitAt.top), 0, 0, rendered.width, topRows);
    } else {
      splitAt = HALF;
    }
    painted = true;
    // Render ahead: next first (the common direction), then previous.
    if (target < pageCount) void renderPage(target + 1).catch(() => {});
    if (splitting && target + 1 < pageCount) void renderPage(target + 2).catch(() => {});
    if (target > 1) void renderPage(target - 1).catch(() => {});
  }

  /** Half turns, unless fingers draw: their strokes go on whole pages. */
  const halving = () => halfTurns.on && !fingersOwnPage;

  function next() {
    if (paired) {
      const to = nextPair(page, pageCount);
      return to === 'end' ? onEnd?.() : goStep(to - 1);
    }
    const to = forwardStep({ step, split }, order, halving(), canSplit);
    if (to === 'end') return onEnd?.();
    return goStep(to.step, to.split);
  }

  function previous() {
    if (paired) {
      const to = previousPair(page);
      return to === 'start' ? onStart?.() : goStep(to - 1);
    }
    const to = backStep({ step, split }, order, halving(), canSplit);
    if (to === 'start') return onStart?.();
    return goStep(to.step, to.split);
  }

  // --- Input --------------------------------------------------------------

  // Taps and swipes, kept apart from a stylus that draws and a hand
  // resting beside it. Pointers are seen on the way down (capture), before
  // the notes overlay keeps a stylus's events to itself, and released
  // anywhere in the window.
  const gestures = new PageGestures();

  function onPointerDown(event: PointerEvent) {
    // Fingers drawing: every pointer belongs to the pen, not to page turns.
    if (fingersOwnPage) {
      gestures.reset();
      return;
    }
    gestures.down(event, Boolean(partId) && penDraws({ pencil: pencil.on, tools: annotator.drawing, editable: annotator.editable }));
  }

  function onPointerUp(event: PointerEvent) {
    const gesture = gestures.up(event);
    if (!gesture || fingersOwnPage || status !== 'ready') return;
    const kind = gestureKind(gesture);
    if (kind === 'next' || kind === 'previous') {
      void (kind === 'next' ? next() : previous());
      return;
    }
    if (kind === 'drag') return;
    const box = container.getBoundingClientRect();
    if (gesture.y - box.top < box.height * 0.15) {
      menuOpen = !menuOpen;
      return;
    }
    menuOpen = false;
    void (gesture.x - box.left < box.width / 2 ? previous() : next());
  }

  /** Open the menu from the keyboard (M, or the Menu button): focus moves
   * into it, so its controls can be reached without a pointer, and comes
   * back when it closes (openclef#101). A tap opens it without moving
   * focus, which on an iPad would raise the on-screen keyboard.
   *
   * Focus lands on Close menu: a pedal in Enter mode pressed meanwhile
   * then only closes the menu, rather than pressing whatever came first
   * (in the player, Leave). */
  async function openMenuFromKeyboard() {
    menuReturn = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    menuOpen = true;
    await tick();
    menuElement?.querySelector<HTMLElement>('[data-close-menu]')?.focus();
  }

  function closeMenu() {
    const hadFocus = menuElement?.contains(document.activeElement) ?? false;
    menuOpen = false;
    if (hadFocus && menuReturn?.isConnected) menuReturn.focus();
    menuReturn = null;
  }

  function onKeydown(event: KeyboardEvent) {
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest('input, textarea, select, [contenteditable]')) return;
    if (onKey?.(event)) {
      event.preventDefault();
      return;
    }
    if (paused || status !== 'ready') return;
    if (annotator.drawing && (event.metaKey || event.ctrlKey) && (event.key === 'z' || event.key === 'Z')) {
      event.preventDefault();
      if (event.shiftKey) annotator.redo(toolsPage);
      else annotator.undo(toolsPage);
      return;
    }
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    // A focused control inside the open menu keeps its own keys.
    // Escape closes the tools panel, from inside it too.
    if (toolsOpen && event.key === 'Escape') {
      tools.stopListening();
      tools.silence();
      toolsOpen = false;
      event.preventDefault();
      return;
    }
    if (flowOpen && event.key === 'Escape') {
      flowOpen = false;
      event.preventDefault();
      return;
    }
    if (menuOpen && event.key === 'Escape') {
      closeMenu();
      event.preventDefault();
      return;
    }
    // Enter and Space press a focused button. Any other page-turn key (a
    // pedal's arrows) still turns the page from the menu or its button,
    // closing the menu first, rather than being swallowed there.
    const pressesButton = event.key === 'Enter' || event.key === ' ';
    const turnsPage = !pressesButton && pageTurn(event, pedal.keys) !== null;
    if (menuOpen && turnsPage && target?.closest('[data-viewer-menu]')) closeMenu();
    else if ((menuOpen || exportOpen || flowOpen) && target?.closest('[data-viewer-menu]')) return;
    if (pressesButton && target?.closest('[data-viewer-menu-button]')) return;
    if (exportOpen && event.key === 'Escape') {
      exportOpen = false;
      event.preventDefault();
      return;
    }
    const turn = pageTurn(event, pedal.keys);
    if (turn === 'next') void next();
    else if (turn === 'previous') void previous();
    else if (turn === 'held') {
      // A held pedal turns once; swallow the repeats.
    } else if (event.key === 'Home') void goStep(0);
    else if (event.key === 'm' || event.key === 'M') {
      if (menuOpen) closeMenu();
      else void openMenuFromKeyboard();
    }
    else if (event.key === 'End') void goStep(order.length - 1);
    else if (event.key === 'f' || event.key === 'F') {
      // F makes the score bigger: fill the window, or (already filling)
      // go fullscreen.
      if (filled && !fullscreen) void toggleFullscreen();
      else if (!filled) toggleFill();
      else void toggleFullscreen();
    }
    else if (event.key === 'Escape' && annotator.drawing) stopDrawing();
    else if (event.key === 'Escape' && filled && !alwaysFill && !document.fullscreenElement) filled = false;
    else return;
    event.preventDefault();
  }

  /** Enter or leave fullscreen. Call it from a tap or a key: browsers
   * allow fullscreen only in answer to one. */
  export async function toggleFullscreen() {
    menuOpen = false;
    if (document.fullscreenElement) {
      await document.exitFullscreen();
      return;
    }
    // Without fullscreen, the fill was standing in for it: stop filling
    // (the player keeps filling).
    if (filled && !alwaysFill && fillInstead) {
      filled = false;
      fillInstead = false;
      return;
    }
    // Real fullscreen where allowed; otherwise a viewport-filling overlay.
    // Older iPad Safari has no element fullscreen, some browsers refuse it,
    // and some embedded ones never answer: give it a second, then overlay.
    const target = container.parentElement;
    if (!target || typeof target.requestFullscreen !== 'function') {
      filled = fillInstead = true;
      return;
    }
    const entered = await Promise.race([
      target.requestFullscreen().then(
        () => true,
        () => false
      ),
      new Promise<boolean>((resolve) => setTimeout(() => resolve(false), 1000))
    ]);
    if (!entered && !document.fullscreenElement && !filled) filled = fillInstead = true;
  }

  function jump(event: SubmitEvent) {
    event.preventDefault();
    const number = Number(jumpTo);
    if (Number.isInteger(number) && number >= 1 && number <= pageCount) void goStep(stepOf(order, number, step));
    jumpTo = '';
    menuOpen = false;
  }

  // Re-fit after resizes and fullscreen changes.
  let resizeTimer: ReturnType<typeof setTimeout> | undefined;
  $effect(() => {
    const observer = new ResizeObserver(() => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => status === 'ready' && void show(page, split), 120);
    });
    observer.observe(container);
    return () => observer.disconnect();
  });
</script>

<!-- Capture: the notes overlay stops a drawing stylus's events from
     bubbling, and the stylus lifting must still be seen. -->
<svelte:window onkeydown={onKeydown} onpointerupcapture={onPointerUp} onpointercancelcapture={(event) => gestures.cancel(event)} />
<svelte:document
  onvisibilitychange={() => document.visibilityState === 'hidden' && void annotator.flush()}
  onfullscreenchange={() => {
    fullscreen = document.fullscreenElement !== null && document.fullscreenElement === container.parentElement;
    // Fullscreen arrived after the overlay took over: one is enough.
    if (fullscreen && fillInstead) {
      filled = alwaysFill;
      fillInstead = false;
    }
    if (status === 'ready') void show(page, split);
  }}
/>

<!-- Pointer movement only shows the page counter and corner button. -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
  class="viewer bg-clef-charcoal select-none {filled ? 'fixed inset-0 z-50' : 'relative h-full w-full'}"
  aria-label="Score viewer"
  onpointermove={(event) => event.pointerType === 'mouse' && showHud()}
>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <!-- touch-action pan-y: the browser may scroll the page up and down, but
       a sideways swipe is ours (a page turn). With pan in every direction
       it took a swipe for the start of a pan and cancelled it. -->
  <div
    bind:this={container}
    onpointerdowncapture={onPointerDown}
    class="absolute inset-0 flex items-center justify-center overflow-hidden cursor-pointer"
    style="touch-action: {fingersOwnPage ? 'none' : 'pan-y'}"
  >
    <!-- The filter covers the page and its notes alike. -->
    <div
      class="relative shadow-lg {status === 'ready' && painted ? '' : 'invisible'}"
      style={look === 'filter' ? 'filter: invert(1) hue-rotate(180deg)' : undefined}
      data-look={look}
      data-testid="score-page"
    >
      <canvas bind:this={canvas} class="block {look === 'dark' ? 'bg-black' : 'bg-white'}"></canvas>
      {#if partId && pageSize && status === 'ready'}
        {#if paired && pair}
          <!-- Each page of the pair carries its own notes. -->
          <div class="pointer-events-none absolute inset-y-0 left-0" style="width: {pair.leftShare * 100}%">
            <AnnotationOverlay {annotator} {page} size={pair.left} dark={look === 'dark'} />
          </div>
          {#if pair.right}
            <div class="pointer-events-none absolute inset-y-0 right-0" style="width: {(1 - pair.leftShare) * 100}%">
              <AnnotationOverlay {annotator} page={page + 1} size={pair.right} dark={look === 'dark'} />
            </div>
          {/if}
        {:else if split}
          <!-- Each half carries its own page's notes. -->
          <div class="pointer-events-none absolute inset-0" style="clip-path: inset(0 0 {(1 - splitAt.top) * 100}% 0)">
            <AnnotationOverlay {annotator} page={page + 1} size={pageSize} dark={look === 'dark'} />
          </div>
          <div class="pointer-events-none absolute inset-0" style="clip-path: inset({splitAt.from * 100}% 0 0 0)">
            <AnnotationOverlay {annotator} {page} size={pageSize} dark={look === 'dark'} />
          </div>
        {:else}
          <AnnotationOverlay {annotator} {page} size={pageSize} dark={look === 'dark'} />
        {/if}
      {/if}
      {#if split && status === 'ready'}
        <div
          class="pointer-events-none absolute inset-x-0 h-0.5 -translate-y-1/2 bg-clef-claret/70"
          style="top: {splitAt.top * 100}%"
          data-testid="half-turn-divider"
        ></div>
      {/if}
    </div>
    {#if status === 'loading' || (status === 'ready' && !painted)}
      <p class="absolute flex items-center gap-2 text-clef-stone-300/70 text-sm" role="status" data-testid="score-loading">
        <span class="inline-block size-4 animate-spin rounded-full border-2 border-clef-stone-300/30 border-t-clef-stone-300/80" aria-hidden="true"></span>
        Loading score…
      </p>
    {:else if status === 'failed'}
      <p class="absolute text-clef-claret text-sm">This score couldn't be opened.</p>
    {/if}
  </div>

  {#if status === 'ready'}
    {#if heading}
      <div
        class="pointer-events-none absolute top-3 left-1/2 max-w-[80%] -translate-x-1/2 truncate rounded-full bg-black/70 px-4 py-1.5 text-sm text-clef-stone-100 transition-opacity duration-500 {headingShown ? 'opacity-100' : 'opacity-0'}"
        data-testid="viewer-heading"
      >
        {heading}
      </div>
    {/if}
    {#if !alwaysFill}
      <!-- Outside the page's gesture area, so a tap here doesn't turn. -->
      <button
        type="button"
        onclick={toggleFill}
        class="absolute top-3 right-3 rounded-full bg-black/60 p-2 text-clef-stone-100 transition-opacity duration-500 hover:bg-black/80 {hud ? 'opacity-100' : 'pointer-events-none opacity-0'}"
        aria-label={filled ? 'Leave fill screen' : 'Fill screen'}
        title={filled ? 'Leave fill screen (Esc)' : 'Fill screen (F)'}
        data-testid="fill-button"
      ><Icon name={filled ? 'shrink' : 'expand'} /></button>
    {/if}
    <div class="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-black/60 px-3 py-1 text-xs tabular-nums text-clef-stone-100 transition-opacity duration-500 {hud ? 'opacity-100' : 'opacity-0'}" data-testid="page-counter">
      {split || pairRight ? `${page}–${page + 1}` : page} / {pageCount}{#if hasFlow && timeThrough(order, step) > 1}{` · ${ordinal(timeThrough(order, step))} time`}{/if}{#if hasFlow && jumpsAfter(order, step) && !split}{` · next: page ${order[step + 1]}`}{/if}
    </div>
    {#if look === 'filter'}
      <div
        class="pointer-events-none absolute bottom-3 left-3 rounded-full bg-black/60 px-3 py-1 text-xs text-clef-stone-300 transition-opacity duration-500 {hud ? 'opacity-100' : 'opacity-0'}"
        title="This device was slow to darken pages, so a simpler filter is used: colours may shift a little."
        data-testid="dark-filter-badge"
      >
        Quick dark
      </div>
    {/if}
    {#if endLabel && (hasFlow ? step === order.length - 1 : page === pageCount || pairRight === pageCount) && !split}
      <div class="pointer-events-none absolute bottom-3 right-3 max-w-[45%] truncate rounded-full bg-clef-claret/90 px-3 py-1 text-xs text-clef-ivory transition-opacity duration-500 {hud ? 'opacity-100' : 'opacity-0'}">
        {endLabel} →
      </div>
    {/if}
  {/if}

  {#if annotator.drawing && status === 'ready'}
    <AnnotationToolbar {annotator} page={toolsPage} onDone={stopDrawing} />
  {/if}
  {#if annotator.notice}
    <!-- At the bottom: the drawing tools and the menu use the top. -->
    <p class="absolute bottom-12 left-1/2 z-10 max-w-[90%] -translate-x-1/2 rounded bg-clef-charcoal/95 px-3 py-1.5 text-xs text-clef-gold shadow" role="status">
      {annotator.notice}
      <button type="button" class="ml-2 text-clef-stone-300 hover:text-clef-ivory" onclick={() => (annotator.notice = null)} aria-label="Dismiss">✕</button>
    </p>
  {/if}

  {#if exportOpen && partId && annotator.online}
    <ExportNotes {annotator} {partId} onClose={() => (exportOpen = false)} />
  {/if}

  {#if flowOpen && partId}
    <FlowEditor
      {partId}
      {pageCount}
      segments={flowSegments}
      enabled={flowOn}
      switching={flowSwitching}
      online={annotator.online}
      onSwitch={switchFlow}
      onSaved={(saved) => {
        flowSegments = saved.segments;
        flowOn = saved.enabled !== false;
        // Stay on the page you're looking at, in the new order.
        void goStep(stepOf(order, page, 0));
      }}
      onClose={() => (flowOpen = false)}
    />
  {/if}

  {#if status === 'ready'}
    <!-- Hidden until it has keyboard focus: the menu otherwise opens only
         by tapping the top of the page (openclef#101). Kept while the menu
         is open, so closing it can give focus back here. -->
    <button
      type="button"
      onclick={openMenuFromKeyboard}
      class="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-20 focus:rounded focus:bg-clef-charcoal focus:px-3 focus:py-1 focus:text-sm focus:text-clef-ivory"
      data-viewer-menu-button
      data-testid="viewer-menu-button"
    >Menu (M)</button>
  {/if}
  {#if menuOpen}
    <div bind:this={menuElement} data-viewer-menu role="group" aria-label="Viewer menu" class="absolute top-3 left-1/2 -translate-x-1/2 flex flex-wrap items-center gap-2 rounded-lg border border-clef-graphite-500 bg-clef-charcoal/95 px-3 py-2 text-sm shadow-xl">
      <form onsubmit={jump} class="flex items-center gap-1">
        <label for="page-jump" class="text-clef-stone-300">Page</label>
        <input
          id="page-jump"
          bind:value={jumpTo}
          inputmode="numeric"
          placeholder={String(page)}
          class="w-14 rounded border border-clef-graphite-500 bg-clef-graphite-700 px-2 py-1 text-center"
        />
        <span class="text-clef-stone-300/70">of {pageCount}</span>
      </form>
      {#if menu}{@render menu({ close: () => (menuOpen = false) })}{/if}
      {#if partId && annotator.editable}
        <button type="button" onclick={startDrawing} class="rounded px-2 py-1 hover:bg-clef-graphite-700">{pencil.on ? 'Drawing tools' : 'Annotate'}</button>
      {/if}
      {#if partId && annotator.status === 'ready'}
        <button type="button" onclick={() => annotator.setPreference('visible', !annotator.prefs.visible)} class="rounded px-2 py-1 hover:bg-clef-graphite-700">
          {annotator.prefs.visible ? 'Hide notes' : 'Show notes'}
        </button>
      {/if}
      {#if !alwaysFill}
        <button type="button" onclick={toggleFill} class="rounded px-2 py-1 hover:bg-clef-graphite-700" data-testid="fill-toggle">{filled && !fillInstead ? 'Leave fill screen' : 'Fill screen'}</button>
      {/if}
      {#if partId}
        <span class="flex items-center gap-1 rounded bg-clef-graphite-700/40 pr-2">
          <button type="button" onclick={() => ((menuOpen = false), (flowOpen = true))} class="rounded px-2 py-1 hover:bg-clef-graphite-700" data-testid="flow-open">Page flow</button>
          {#if flowSaved}
            <label class="flex items-center gap-1 text-xs text-clef-stone-300" title={annotator.online ? '' : "Can't be changed offline"}>
              <input
                type="checkbox"
                checked={flowOn}
                disabled={!annotator.online || flowSwitching}
                onchange={(e) => void switchFlow(e.currentTarget.checked)}
                data-testid="flow-on"
              />
              On
            </label>
          {/if}
        </span>
      {/if}
      <span class="flex items-center gap-1" role="group" aria-label="Pages shown" data-testid="pages-switch">
        <span class="pl-1 text-xs text-clef-stone-300">Pages</span>
        <button type="button" onclick={() => setTwoPages(false)} aria-pressed={!twoPages.on} class="rounded px-2 py-1 {twoPages.on ? 'hover:bg-clef-graphite-700' : 'bg-clef-graphite-500 text-clef-ivory'}">One</button>
        <button type="button" onclick={() => setTwoPages(true)} aria-pressed={twoPages.on} class="rounded px-2 py-1 {twoPages.on ? 'bg-clef-graphite-500 text-clef-ivory' : 'hover:bg-clef-graphite-700'}">Two</button>
        {#if twoPages.on && !wide}
          <span class="text-xs text-clef-stone-300/70">(when wider than tall)</span>
        {:else if twoPages.on && hasFlow}
          <span class="text-xs text-clef-stone-300/70">(one at a time while a flow is on)</span>
        {/if}
      </span>
      <button type="button" onclick={toggleFullscreen} class="rounded px-2 py-1 hover:bg-clef-graphite-700">{fullscreen || fillInstead ? 'Exit fullscreen' : 'Fullscreen'}</button>
      <button type="button" onclick={() => ((menuOpen = false), (toolsOpen = true))} class="rounded px-2 py-1 hover:bg-clef-graphite-700" data-testid="tools-open">Tools</button>
      <a href={downloadUrl} class="rounded px-2 py-1 hover:bg-clef-graphite-700">Download</a>
      {#if partId && annotator.online}
        <button type="button" onclick={() => ((menuOpen = false), (exportOpen = true))} class="rounded px-2 py-1 hover:bg-clef-graphite-700" data-testid="download-with-notes">Download with notes</button>
      {/if}
      <button type="button" onclick={closeMenu} data-close-menu class="rounded px-2 py-1 text-clef-stone-300 hover:bg-clef-graphite-700" aria-label="Close menu"><Icon name="close" /></button>
      {#if partId && annotator.editable && !annotator.reachable}
        <p class="w-full text-xs text-clef-stone-300/70" data-testid="notes-offline">Offline: new notes are kept on this device and saved once the server can be reached.</p>
      {/if}
      {#if performing}
        <p class="w-full text-xs text-clef-stone-300/70" data-testid="wake-state">
          {wake === 'on' ? 'The screen stays on.' : wake === 'unsupported' ? "This browser can't keep the screen on; it may sleep." : 'The screen may sleep.'}
        </p>
      {/if}
    </div>
  {/if}

  <MusicTools open={toolsOpen} onOpen={() => (toolsOpen = true)} onClose={() => (toolsOpen = false)} {piece} {partId} />

  {#if overlay}{@render overlay()}{/if}
</div>
