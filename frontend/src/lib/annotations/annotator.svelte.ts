/**
 * The markings on the part open in the viewer (openclef#59): loading them,
 * drawing, undo, and saving. The viewer makes one and keeps it across the
 * pieces of a setlist; `open` switches parts.
 *
 * Each page has up to two layers of your own, private and general, plus
 * other people's general layers, which are shown but never changed here.
 * A change saves a moment after the last stroke, and at once on a page
 * turn, a piece change, leaving drawing, or the page being hidden. A save
 * names the revision it started from; if another device saved first, the
 * two are combined (`rebased`) and saved again.
 */
import { ApiError, api } from '$lib/api';
import { OFFLINE_TIMEOUT_MS, isUnreachable } from '$lib/offline/prepared';
import { annotationsUrl, fallbackTimeout, hasSavedPdf, keepAnnotations, savedAnnotations } from '$lib/offline/store.svelte';
import { authState } from '$lib/stores/auth.svelte';
import { changed, history, rebased, redo, undo, type Color, type History, type Stroke, type Tool, type Visibility } from './strokes';

export interface Layer {
  id: string;
  page_number: number;
  visibility: Visibility;
  author_id: string;
  author_username: string;
  mine: boolean;
  revision_id: string | null;
  strokes: Stroke[];
  updated_at: string;
}

export type DrawTool = Tool | 'eraser';

/** Per device: what's shown and the last tool used. */
interface Preferences {
  visible: boolean;
  layer: Visibility;
  tool: DrawTool;
  penColor: Color;
  highlighterColor: Color;
}

const PREFERENCES_KEY = 'openclef.annotations';
const SAVE_DELAY_MS = 1500;

function readPreferences(): Preferences {
  const defaults: Preferences = { visible: true, layer: 'private', tool: 'pen', penColor: 'black', highlighterColor: 'yellow' };
  try {
    const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(PREFERENCES_KEY);
    return raw ? { ...defaults, ...JSON.parse(raw) } : defaults;
  } catch {
    return defaults;
  }
}

const key = (page: number, visibility: Visibility) => `${page}:${visibility}`;

export type SaveState = 'saved' | 'saving' | 'unsaved' | 'failed';

export class Annotator {
  partId = $state<string | null>(null);
  status = $state<'idle' | 'loading' | 'ready' | 'failed'>('idle');
  /** Loaded from this device rather than the server: shown, not changed. */
  fromDevice = $state(false);
  layers = $state<Layer[]>([]);
  /** Your own strokes as you've changed them, by page and layer. */
  edits = $state<Record<string, History>>({});
  drawing = $state(false);
  /** The page last drawn on, for undo during a half turn (openclef#68). */
  lastPage = $state<number | null>(null);
  saveState = $state<SaveState>('saved');
  notice = $state<string | null>(null);
  prefs = $state<Preferences>(readPreferences());

  /** What the server had when last loaded or saved, per page and layer. */
  #base = new Map<string, { revision: string | null; strokes: Stroke[] }>();
  #dirty = new Set<string>();
  #timer: ReturnType<typeof setTimeout> | undefined;
  #saving: Promise<void> = Promise.resolve();
  #loadToken = 0;
  /** Changes that couldn't be saved, by part, so they come back when the
   * part opens again (a setlist moves on while the network is down). Kept
   * for as long as the tab is open. */
  #unsaved = new Map<string, Map<string, { strokes: Stroke[]; base: { revision: string | null; strokes: Stroke[] } }>>();

  /** Drawing is possible: online, and the notes came from the server. */
  get editable(): boolean {
    return this.status === 'ready' && !this.fromDevice && !authState.offline;
  }

  setPreference<K extends keyof Preferences>(name: K, value: Preferences[K]) {
    this.prefs = { ...this.prefs, [name]: value };
    try {
      localStorage.setItem(PREFERENCES_KEY, JSON.stringify(this.prefs));
    } catch {
      // Kept until the page closes.
    }
  }

  get color(): Color {
    return this.prefs.tool === 'highlighter' ? this.prefs.highlighterColor : this.prefs.penColor;
  }

  /** Switch to another part. Unsaved changes on the last one are saved first. */
  async open(partId: string | null) {
    if (partId === this.partId) return;
    const token = ++this.#loadToken;
    // Nothing is shown or drawn while switching (see `status`); the last
    // part's changes are saved before its state goes.
    this.status = partId ? 'loading' : 'idle';
    this.drawing = this.drawing && Boolean(partId);
    await this.flush();
    if (token !== this.#loadToken) return;
    const kept = Boolean(this.partId && this.#dirty.size);
    if (kept) this.#unsaved.set(this.partId!, this.#pending());
    this.partId = partId;
    this.layers = [];
    this.edits = {};
    this.lastPage = null;
    this.#base.clear();
    this.#dirty.clear();
    this.notice = kept
      ? "Couldn't save your notes on the last piece. OpenClef keeps them while this tab stays open, and saves them when you go back to it."
      : null;
    this.saveState = 'saved';
    if (!partId) return;
    try {
      const { layers, fromDevice } = await this.#fetch(partId);
      if (token !== this.#loadToken) return;
      this.layers = layers;
      this.fromDevice = fromDevice;
      for (const layer of layers) {
        if (layer.mine) this.#base.set(key(layer.page_number, layer.visibility), { revision: layer.revision_id, strokes: layer.strokes });
      }
      this.status = 'ready';
      if (fromDevice) this.drawing = false;
      this.#restore(partId);
    } catch {
      if (token === this.#loadToken) this.status = 'failed';
    }
  }

  #pending() {
    const pending = new Map<string, { strokes: Stroke[]; base: { revision: string | null; strokes: Stroke[] } }>();
    for (const at of this.#dirty) {
      const strokes = this.edits[at]?.present;
      if (strokes) pending.set(at, { strokes, base: this.#base.get(at) ?? { revision: null, strokes: [] } });
    }
    return pending;
  }

  /** Bring back changes to this part that couldn't be saved earlier, and
   * try again. If the server moved on meanwhile, the save merges. */
  #restore(partId: string) {
    const pending = this.#unsaved.get(partId);
    if (!pending) return;
    this.#unsaved.delete(partId);
    const edits = { ...this.edits };
    for (const [at, { strokes, base }] of pending) {
      this.#base.set(at, base);
      edits[at] = history(strokes);
      this.#dirty.add(at);
    }
    this.edits = edits;
    this.saveState = 'unsaved';
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => void this.flush(), SAVE_DELAY_MS);
  }

  async #fetch(partId: string): Promise<{ layers: Layer[]; fromDevice: boolean }> {
    if (authState.offline) {
      return { layers: (await savedAnnotations<Layer>(partId)) ?? [], fromDevice: true };
    }
    try {
      const layers = await api.get<Layer[]>(annotationsUrl(partId), hasSavedPdf(partId) ? fallbackTimeout() : {});
      void keepAnnotations(partId, layers);
      return { layers, fromDevice: false };
    } catch (error) {
      const saved = isUnreachable(error) ? await savedAnnotations<Layer>(partId) : null;
      if (saved) return { layers: saved, fromDevice: true };
      throw error;
    }
  }

  /** Your strokes on a page layer, as they are now. */
  own(page: number, visibility: Visibility): Stroke[] {
    const edited = this.edits[key(page, visibility)];
    if (edited) return edited.present;
    return this.layers.find((layer) => layer.mine && layer.page_number === page && layer.visibility === visibility)?.strokes ?? [];
  }

  /** Everyone else's general layers on a page. */
  others(page: number): Layer[] {
    return this.layers.filter((layer) => !layer.mine && layer.page_number === page);
  }

  /** Replace your strokes on the layer you're drawing on. */
  change(page: number, next: Stroke[]) {
    const at = key(page, this.prefs.layer);
    const current = this.edits[at] ?? history(this.own(page, this.prefs.layer));
    const updated = changed(current, next);
    if (updated === current) return;
    this.edits = { ...this.edits, [at]: updated };
    this.lastPage = page;
    this.#touched(at);
  }

  canUndo(page: number): boolean {
    return Boolean(this.edits[key(page, this.prefs.layer)]?.past.length);
  }

  canRedo(page: number): boolean {
    return Boolean(this.edits[key(page, this.prefs.layer)]?.future.length);
  }

  undo(page: number) {
    this.#step(page, undo);
  }

  redo(page: number) {
    this.#step(page, redo);
  }

  #step(page: number, move: (state: History) => History) {
    const at = key(page, this.prefs.layer);
    const current = this.edits[at];
    if (!current) return;
    const moved = move(current);
    if (moved === current) return;
    this.edits = { ...this.edits, [at]: moved };
    this.#touched(at);
  }

  #touched(at: string) {
    this.#dirty.add(at);
    this.saveState = 'unsaved';
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => void this.flush(), SAVE_DELAY_MS);
  }

  /** Save every changed layer now. */
  flush(): Promise<void> {
    clearTimeout(this.#timer);
    // One save at a time, so each starts from the revision the last made.
    this.#saving = this.#saving.then(() => this.#saveAll());
    return this.#saving;
  }

  async #saveAll() {
    const partId = this.partId;
    if (!partId || !this.#dirty.size) return;
    this.saveState = 'saving';
    const pending = [...this.#dirty];
    this.#dirty.clear();
    try {
      for (const at of pending) await this.#save(partId, at);
      if (partId === this.partId) this.saveState = this.#dirty.size ? 'unsaved' : 'saved';
      void keepAnnotations(partId, this.#snapshot());
    } catch {
      for (const at of pending) this.#dirty.add(at);
      if (partId === this.partId) {
        this.saveState = 'failed';
        this.notice = "Couldn't save your notes. OpenClef keeps them while this tab stays open, and tries again with your next change.";
      }
    }
  }

  async #save(partId: string, at: string, retried = false): Promise<void> {
    const [page, visibility] = [Number(at.split(':')[0]), at.split(':')[1] as Visibility];
    const strokes = this.edits[at]?.present;
    if (!strokes) return;
    const base = this.#base.get(at) ?? { revision: null, strokes: [] };
    try {
      // A network that accepts but never answers must not hold up every
      // later save, or the next piece's notes, which wait for this one.
      const saved = await api.put<Layer>(
        `${annotationsUrl(partId)}/${page}/${visibility}`,
        { parent_revision_id: base.revision, strokes },
        { timeoutMs: OFFLINE_TIMEOUT_MS }
      );
      this.#base.set(at, { revision: saved.revision_id, strokes });
      this.#replaceLayer(saved);
    } catch (error) {
      if (retried || !(error instanceof ApiError) || error.status !== 409) throw error;
      // Saved meanwhile on another device: keep both sets of changes.
      const server = (await api.get<Layer[]>(annotationsUrl(partId), { timeoutMs: OFFLINE_TIMEOUT_MS })).find(
        (layer) => layer.mine && layer.page_number === page && layer.visibility === visibility
      );
      const theirs = server?.strokes ?? [];
      this.#base.set(at, { revision: server?.revision_id ?? null, strokes: theirs });
      const merged = rebased(base.strokes, strokes, theirs);
      const current = this.edits[at] ?? history(strokes);
      this.edits = { ...this.edits, [at]: changed(current, merged) };
      this.notice = 'This page was also changed on another device. Both sets of notes are kept.';
      await this.#save(partId, at, true);
    }
  }

  #replaceLayer(saved: Layer) {
    const others = this.layers.filter(
      (layer) => !(layer.mine && layer.page_number === saved.page_number && layer.visibility === saved.visibility)
    );
    this.layers = [...others, saved];
  }

  /** The layers as they now are, for the copy kept on this device. */
  #snapshot(): Layer[] {
    return this.layers.map((layer) => {
      const edited = layer.mine ? this.edits[key(layer.page_number, layer.visibility)] : undefined;
      return edited ? { ...layer, strokes: edited.present } : layer;
    });
  }
}
