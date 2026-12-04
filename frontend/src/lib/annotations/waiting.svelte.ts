/**
 * Notes waiting on this device to be saved (openclef#69), and the saving
 * of them once the server can be reached: at start-up, when the browser
 * says the network is back, and when the app comes back to the screen.
 * The part on screen is the viewer's to save; every other part's notes
 * are saved here. The rules are in ./pending and ./sync.
 */
import { api } from '$lib/api';
import { OFFLINE_TIMEOUT_MS } from '$lib/offline/prepared';
import { annotationsUrl, hasSavedPdf, keepAnnotations } from '$lib/offline/store.svelte';
import { authState } from '$lib/stores/auth.svelte';
import type { Layer } from './annotator.svelte';
import { readAll, type PendingPart } from './pending';
import { saveWaiting, type Server } from './sync';

/** Whether the server answered the last save, from the viewer or the
 * list. A session that started offline still finds it once it's back:
 * the next piece then loads from and saves to the server. */
let answered = false;

export function serverAnswered(): boolean {
  return answered;
}

export function setServerAnswered(value: boolean) {
  answered = value;
}

/** The part being sent now, so the viewer can wait before loading it. */
let busyPart: string | null = null;

export const server: Server<Layer> = {
  put(partId, page, visibility, parent, strokes) {
    return api.put<Layer>(
      `${annotationsUrl(partId)}/${page}/${visibility}`,
      { parent_revision_id: parent, strokes },
      // A network that accepts but never answers mustn't hold up the
      // saves after it, or the next piece's notes.
      { timeoutMs: OFFLINE_TIMEOUT_MS }
    );
  },
  layers(partId) {
    return api.get<Layer[]>(annotationsUrl(partId), { timeoutMs: OFFLINE_TIMEOUT_MS });
  }
};

const tracked: Server<Layer> = {
  put: (partId, ...rest) => ((busyPart = partId), server.put(partId, ...rest)),
  layers: (partId) => ((busyPart = partId), server.layers(partId))
};

export const waiting = $state<{
  /** By part id. */
  parts: Record<string, PendingPart>;
  /** The server answered that nobody is signed in: they wait for a sign-in. */
  signIn: boolean;
}>({ parts: {}, signIn: false });

/** Read again what's waiting (after the viewer changed it). */
export function refreshWaiting() {
  waiting.parts = readAll();
}

let onScreen: { partId: string; retry: () => void } | null = null;

/** The viewer shows this part and saves its notes itself. `retry` is
 * called when the server may be back. */
export function showing(partId: string, retry: () => void) {
  onScreen = { partId, retry };
}

export function hidden(partId: string) {
  if (onScreen?.partId === partId) onScreen = null;
}

let running: Promise<void> | null = null;
let again = false;

/** Resolves once this part's notes aren't being sent from here. */
export function settled(partId: string): Promise<void> {
  return running && busyPart === partId ? running.catch(() => undefined) : Promise.resolve();
}

/** Save every waiting part but the one on screen. One run at a time; a
 * call during a run makes it go round again. */
export function saveAllWaiting(): Promise<void> {
  if (!authState.user) return Promise.resolve();
  if (running) {
    again = true;
    return running;
  }
  running = (async () => {
    do {
      again = false;
      const result = await saveWaiting(tracked, (partId) => partId === onScreen?.partId, keepCopy);
      waiting.signIn = result.stopped === 'signed-out';
      if (result.saved.length) answered = true;
      if (result.stopped === 'unreachable') answered = false;
    } while (again);
  })().finally(() => {
    running = null;
    busyPart = null;
    refreshWaiting();
  });
  return running;
}

/** Once a part's notes are saved, the copy kept with a saved setlist
 * takes the server's: only now, never from what's still waiting. */
async function keepCopy(partId: string) {
  if (hasSavedPdf(partId)) await keepAnnotations(partId, await tracked.layers(partId));
}

/** The server may be reachable again. */
export function reconnected() {
  onScreen?.retry();
  void saveAllWaiting();
}
