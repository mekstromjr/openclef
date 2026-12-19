/**
 * The markings on the part open in the viewer (openclef#59): loading them,
 * drawing, undo, and saving, online or off (openclef#69). The viewer makes one and keeps it across the
 * pieces of a setlist; `open` switches parts.
 *
 * Each page has up to two layers of your own, private and general, plus
 * other people's general layers, which are shown but never changed here.
 * A change saves a moment after the last stroke, and at once on a page
 * turn, a piece change, leaving drawing, or the page being hidden. A save
 * names the revision it started from; if another device saved first, the
 * two are combined (`rebased`) and saved again.
 *
 * Every change is also kept on this device at once (./pending) until the
 * server has it. Offline, or with the server down, that is where it stays:
 * the notes can still be changed, and are saved once the server answers
 * again (./waiting.svelte).
 */
import { api } from '$lib/api';
import { isUnreachable } from '$lib/offline/prepared';
import {
  annotationsUrl,
  fallbackTimeout,
  hasSavedPdf,
  keepAnnotations,
  savedAnnotations
} from '$lib/offline/store.svelte';
import { authState } from '$lib/stores/auth.svelte';
import { putLayer, readPart, refusePart, savedLayer, type Base } from './pending';
import {
  changed,
  history,
  rebased,
  redo,
  undo,
  type Color,
  type History,
  type Stroke,
  type Tool,
  type Visibility
} from './strokes';
import { failure, layerKey as key, saveLayer } from './sync';
import {
  hidden,
  refreshWaiting,
  saveAllWaiting,
  server,
  serverAnswered,
  setServerAnswered,
  settled,
  showing,
  waiting
} from './waiting.svelte';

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
  const defaults: Preferences = {
    visible: true,
    layer: 'private',
    tool: 'pen',
    penColor: 'black',
    highlighterColor: 'yellow'
  };
  try {
    const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(PREFERENCES_KEY);
    return raw ? { ...defaults, ...JSON.parse(raw) } : defaults;
  } catch {
    return defaults;
  }
}

/** Saved: the server has every change. Unsaved: about to be sent. Device:
 * kept on this device until the server can be reached. Failed: the server
 * answered but didn't take them (they're still kept on this device). */
export type SaveState = 'saved' | 'saving' | 'unsaved' | 'device' | 'failed';

const EMPTY: Base = { revision: null, strokes: [] };

const STORAGE_FULL =
  "This device's storage is full, so your latest notes are kept only while this tab stays open. They're saved once the server can be reached.";
const REFUSED =
  "The server won't take your notes on this piece: it may have been removed, or is no longer shared with you. They're kept on this device.";
const SIGNED_OUT =
  "You've been signed out, so your notes can't be saved yet. They're kept on this device: reload OpenClef and sign in to save them.";

export class Annotator {
  partId = $state<string | null>(null);
  /** The piece's name, for the list of notes waiting to be saved. */
  title: string | null = null;
  status = $state<'idle' | 'loading' | 'ready' | 'failed'>('idle');
  /** Loaded from this device rather than the server (openclef#57). */
  fromDevice = $state(false);
  /** Changes are sent to the server. False offline, or once it stops
   * answering: they're then only kept on this device until it's back. */
  reachable = $state(true);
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
  #base = new Map<string, Base>();
  #dirty = new Set<string>();
  #timer: ReturnType<typeof setTimeout> | undefined;
  #saving: Promise<void> = Promise.resolve();
  #loadToken = 0;
  /** The server refused this part's notes: they aren't sent again. */
  #refused = false;
  /** This device's storage is full: changes it couldn't keep, by part,
   * held for as long as the tab is open. */
  #memoryOnly = new Map<string, Record<string, { strokes: Stroke[]; base: Base }>>();
  #storageFull = false;

  /** The notes can be drawn on: loaded, from the server or this device. */
  get editable(): boolean {
    return this.status === 'ready';
  }

  /** Changes reach the server now, for what only it can do (a download
   * with notes). */
  get online(): boolean {
    return this.editable && this.reachable;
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

  /** Switch to another part. The last one's changes are already kept on
   * this device; online, they're sent first. */
  async open(partId: string | null, title: string | null = null) {
    if (partId === this.partId) {
      this.title = title ?? this.title;
      return;
    }
    const token = ++this.#loadToken;
    // Nothing is shown or drawn while switching (see `status`).
    this.status = partId ? 'loading' : 'idle';
    this.drawing = this.drawing && Boolean(partId);
    await this.flush();
    if (token !== this.#loadToken) return;
    const left = this.partId;
    if (left) {
      hidden(left);
      if (this.#storageFull && this.#dirty.size) this.#memoryOnly.set(left, this.#pending());
    }
    this.partId = partId;
    this.title = title;
    this.layers = [];
    this.edits = {};
    this.lastPage = null;
    this.#base.clear();
    this.#dirty.clear();
    this.#refused = false;
    this.notice = null;
    this.saveState = 'saved';
    refreshWaiting();
    // What's left waiting on the last part is now saved from the list.
    if (left && this.reachable) void saveAllWaiting();
    if (!partId) return;
    showing(partId, () => void this.retry());
    // Not while its waiting notes are being sent from the list.
    await settled(partId);
    if (token !== this.#loadToken) return;
    try {
      const { layers, fromDevice } = await this.#fetch(partId);
      if (token !== this.#loadToken) return;
      this.layers = layers;
      this.fromDevice = fromDevice;
      // Loaded from the server, even in a session that started offline:
      // changes go to it.
      this.reachable = !fromDevice;
      for (const layer of layers) {
        if (layer.mine)
          this.#base.set(key(layer.page_number, layer.visibility), {
            revision: layer.revision_id,
            strokes: layer.strokes
          });
      }
      this.status = 'ready';
      this.#restore(partId);
    } catch {
      if (token === this.#loadToken) this.status = 'failed';
    }
  }

  #pending() {
    const pending: Record<string, { strokes: Stroke[]; base: Base }> = {};
    for (const at of this.#dirty) {
      const strokes = this.edits[at]?.present;
      if (strokes) pending[at] = { strokes, base: this.#base.get(at) ?? EMPTY };
    }
    return pending;
  }

  /** Bring back this part's changes that haven't reached the server, with
   * the revision each started from (never the device copy's: it may be
   * older than what was drawn), and send them if it can be reached. */
  #restore(partId: string) {
    const stored = readPart(partId);
    const memory = this.#memoryOnly.get(partId);
    this.#memoryOnly.delete(partId);
    const waitingLayers = { ...stored?.layers, ...memory };
    if (!Object.keys(waitingLayers).length) return;
    const edits = { ...this.edits };
    for (const [at, { strokes, base }] of Object.entries(waitingLayers)) {
      this.#base.set(at, base);
      edits[at] = history(strokes);
      this.#dirty.add(at);
    }
    this.edits = edits;
    this.#refused = Boolean(stored?.refused);
    if (this.#refused) {
      this.saveState = 'failed';
      this.notice = REFUSED;
    } else if (this.reachable) {
      this.saveState = 'unsaved';
      clearTimeout(this.#timer);
      this.#timer = setTimeout(() => void this.flush(), SAVE_DELAY_MS);
    } else {
      this.saveState = 'device';
    }
  }

  async #fetch(partId: string): Promise<{ layers: Layer[]; fromDevice: boolean }> {
    // Started offline: the device's copy, unless the server has since
    // taken a save.
    if (authState.offline && !serverAnswered()) {
      return { layers: (await savedAnnotations<Layer>(partId)) ?? [], fromDevice: true };
    }
    try {
      const layers = await api.get<Layer[]>(annotationsUrl(partId), hasSavedPdf(partId) ? fallbackTimeout() : {});
      void keepAnnotations(partId, layers);
      return { layers, fromDevice: false };
    } catch (error) {
      const unreachable = isUnreachable(error);
      if (unreachable) setServerAnswered(false);
      const saved = unreachable ? await savedAnnotations<Layer>(partId) : null;
      if (saved) return { layers: saved, fromDevice: true };
      throw error;
    }
  }

  /** Your strokes on a page layer, as they are now. */
  own(page: number, visibility: Visibility): Stroke[] {
    const edited = this.edits[key(page, visibility)];
    if (edited) return edited.present;
    return (
      this.layers.find((layer) => layer.mine && layer.page_number === page && layer.visibility === visibility)
        ?.strokes ?? []
    );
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
    this.#keep(at);
    clearTimeout(this.#timer);
    if (this.#refused) {
      this.saveState = 'failed';
    } else if (!this.reachable) {
      this.saveState = 'device';
    } else {
      this.saveState = 'unsaved';
      this.#timer = setTimeout(() => void this.flush(), SAVE_DELAY_MS);
    }
  }

  /** Keep a changed layer on this device now, before any save: a tab
   * closed or killed a moment later still has it. */
  #keep(at: string) {
    const strokes = this.edits[at]?.present;
    const user = authState.user?.id;
    if (!strokes || !this.partId || !user) return;
    try {
      putLayer(this.partId, at, strokes, this.#base.get(at) ?? EMPTY, this.title, user);
    } catch {
      if (!this.#storageFull) this.notice = STORAGE_FULL;
      this.#storageFull = true;
    }
  }

  /** Send every changed layer now, if the server can be reached. */
  flush(): Promise<void> {
    clearTimeout(this.#timer);
    if (!this.reachable || this.#refused) return this.#saving;
    // One save at a time, so each starts from the revision the last made.
    this.#saving = this.#saving.then(() => this.#saveAll());
    return this.#saving;
  }

  /** The viewer is going: send what's waiting, then leave the part to
   * the list of notes waiting (./waiting.svelte). */
  close() {
    const partId = this.partId;
    void this.flush().finally(() => {
      if (partId) hidden(partId);
      if (this.reachable) void saveAllWaiting();
    });
  }

  /** The server may be back: send what's waiting. */
  retry(): Promise<void> {
    if (this.status !== 'ready' || this.#refused || !this.#dirty.size) return Promise.resolve();
    this.reachable = true;
    return this.flush();
  }

  async #saveAll() {
    const partId = this.partId;
    if (!partId || !this.#dirty.size) return;
    this.saveState = 'saving';
    const pending = [...this.#dirty];
    this.#dirty.clear();
    try {
      for (const at of pending) await this.#save(partId, at);
      setServerAnswered(true);
      if (partId !== this.partId) return;
      this.saveState = this.#dirty.size ? 'unsaved' : 'saved';
      // Only what the server has goes into the device's copy.
      void keepAnnotations(partId, $state.snapshot(this.layers));
      refreshWaiting();
      if (Object.entries(waiting.parts).some(([id, part]) => id !== partId && !part.refused)) void saveAllWaiting();
    } catch (error) {
      for (const at of pending) this.#dirty.add(at);
      if (partId !== this.partId) return;
      const why = failure(error);
      if (why === 'unreachable' || why === 'signed-out') {
        if (why === 'unreachable') setServerAnswered(false);
        this.reachable = false;
        this.saveState = 'device';
        if (why === 'signed-out') this.notice = SIGNED_OUT;
        else if (!this.fromDevice)
          this.notice =
            "Couldn't reach the server. Your notes are kept on this device and saved once it answers again.";
      } else if (why === 'refused') {
        refusePart(partId);
        this.#refused = true;
        this.saveState = 'failed';
        this.notice = REFUSED;
      } else {
        this.saveState = 'failed';
        this.notice =
          "Couldn't save your notes. They're kept on this device, and OpenClef tries again with your next change.";
      }
    }
  }

  async #save(partId: string, at: string): Promise<void> {
    const strokes = this.edits[at]?.present;
    if (!strokes) return;
    const saved = await saveLayer(server, partId, at, strokes, this.#base.get(at) ?? EMPTY);
    const now: Base = { revision: saved.layer.revision_id, strokes: saved.strokes };
    this.#base.set(at, now);
    savedLayer(partId, at, strokes, now);
    this.#replaceLayer(saved.layer);
    if (saved.merged) {
      // Anything drawn during the save stays, on top of the merge.
      const current = this.edits[at] ?? history(strokes);
      this.edits = { ...this.edits, [at]: changed(current, rebased(strokes, current.present, saved.strokes)) };
      this.notice = 'This page was also changed on another device. Both sets of notes are kept.';
    }
  }

  #replaceLayer(saved: Layer) {
    const others = this.layers.filter(
      (layer) => !(layer.mine && layer.page_number === saved.page_number && layer.visibility === saved.visibility)
    );
    this.layers = [...others, saved];
  }
}
