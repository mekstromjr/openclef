/**
 * Pencil-only drawing (openclef#68): on a device in Pencil mode a stylus
 * draws on the score at any time, while fingers (and a mouse) keep turning
 * pages and opening the menu. Without it, drawing is a mode (Annotate) in
 * which every pointer draws.
 *
 * The rules here are pure; the viewer and the notes overlay apply them.
 */

/** What the viewer knows when a pointer lands. */
export interface InkState {
  /** Pencil mode is on for this device. */
  pencil: boolean;
  /** The drawing tools are open (Annotate). */
  tools: boolean;
  /** The part's notes can be changed now (loaded, online, not from the device's copy). */
  editable: boolean;
}

/** Every pointer draws: the tools are open and Pencil mode is off. Page
 * turns, and half turns, wait until drawing ends. */
export function fingersDraw(state: InkState): boolean {
  return state.editable && state.tools && !state.pencil;
}

/** A stylus draws: Pencil mode, with notes that can be changed. Otherwise
 * a stylus is just another pointer and turns pages. */
export function penDraws(state: InkState): boolean {
  return state.editable && state.pencil;
}

/** Whether a pointer of this type that lands on a page draws on it. */
export function draws(pointerType: string, state: InkState): boolean {
  if (fingersDraw(state)) return true;
  return pointerType === 'pen' && penDraws(state);
}

/** Whether the notes overlay listens to pointers at all. When it does, it
 * also stops the browser's own touch gestures (pan, zoom) on the page: iOS
 * picks a gesture before it knows what kind of pointer is down, and a
 * stroke it takes for a pan is cancelled. */
export function overlayListens(state: InkState): boolean {
  return fingersDraw(state) || penDraws(state);
}

/** The page undo and redo act on. Normally the page shown; during a half
 * turn, the one of the two shown halves last drawn on. */
export function undoPage(page: number, split: boolean, lastDrawn: number | null): number {
  return split && lastDrawn === page + 1 ? page + 1 : page;
}

/** Movement (CSS pixels) that makes a touch a swipe or a drag, not a tap. */
export const SWIPE_DISTANCE = 40;

/** What a finished gesture does: a sideways swipe turns, a short touch is
 * a tap, anything else is a drag (an attempt to scroll the page, which
 * Pencil mode's notes layer stops) and does nothing. */
export function gestureKind({ dx, dy }: Pick<Gesture, 'dx' | 'dy'>): 'next' | 'previous' | 'tap' | 'drag' {
  if (Math.abs(dx) > SWIPE_DISTANCE && Math.abs(dx) > Math.abs(dy)) return dx < 0 ? 'next' : 'previous';
  if (Math.abs(dy) > SWIPE_DISTANCE) return 'drag';
  return 'tap';
}

export interface Gesture {
  dx: number;
  dy: number;
  x: number;
  y: number;
}

interface Landed {
  pointerId: number;
  pointerType: string;
  clientX: number;
  clientY: number;
}

/**
 * Taps and swipes that turn pages, with a stylus in use. A tap is one
 * pointer going down and up. It doesn't count when:
 * - a drawing stylus is down when it starts, or touches down before it
 *   ends (a hand resting on the screen while writing);
 * - a second pointer goes down before it ends (a second finger, a palm);
 * - the browser cancels it.
 * `drawingPen` says whether a stylus landing now would draw: if not, it is
 * just another pointer.
 */
export class PageGestures {
  #pens = new Set<number>();
  #start: { id: number; x: number; y: number } | null = null;
  /** Pointers down that aren't drawing pens: while any is down after a
   * cancel, a new tap can't start mid-gesture. */
  #others = new Set<number>();

  down(event: Landed, drawingPen: boolean) {
    // A pointer can't go down twice: one we still hold has lost its up
    // (a mouse released outside the window), so forget it.
    this.#pens.delete(event.pointerId);
    this.#others.delete(event.pointerId);
    if (event.pointerType === 'pen' && drawingPen) {
      this.#pens.add(event.pointerId);
      this.#start = null;
      return;
    }
    const alone = this.#others.size === 0;
    this.#others.add(event.pointerId);
    if (this.#pens.size || !alone) {
      this.#start = null;
      return;
    }
    this.#start = { id: event.pointerId, x: event.clientX, y: event.clientY };
  }

  /** The finished tap or swipe, if this pointer made one. */
  up(event: Landed): Gesture | null {
    this.#pens.delete(event.pointerId);
    this.#others.delete(event.pointerId);
    const start = this.#start;
    if (!start || start.id !== event.pointerId) return null;
    this.#start = null;
    return { dx: event.clientX - start.x, dy: event.clientY - start.y, x: event.clientX, y: event.clientY };
  }

  cancel(event: Pick<Landed, 'pointerId'>) {
    this.#pens.delete(event.pointerId);
    this.#others.delete(event.pointerId);
    if (this.#start?.id === event.pointerId) this.#start = null;
  }

  /** Forget every pointer (drawing started, the viewer lost them). */
  reset() {
    this.#pens.clear();
    this.#others.clear();
    this.#start = null;
  }
}
