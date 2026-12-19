import { describe, expect, it } from 'vitest';
import {
  PageGestures,
  SWIPE_DISTANCE,
  draws,
  gestureKind,
  fingersDraw,
  overlayListens,
  penDraws,
  undoPage,
  type InkState
} from './pencil';

const state = (overrides: Partial<InkState> = {}): InkState => ({
  pencil: false,
  tools: false,
  editable: true,
  ...overrides
});

describe('who draws', () => {
  it('draws nothing without Pencil mode or the tools', () => {
    for (const type of ['pen', 'touch', 'mouse']) expect(draws(type, state())).toBe(false);
    expect(overlayListens(state())).toBe(false);
  });

  it('lets every pointer draw while the tools are open without Pencil mode', () => {
    for (const type of ['pen', 'touch', 'mouse']) expect(draws(type, state({ tools: true }))).toBe(true);
    expect(fingersDraw(state({ tools: true }))).toBe(true);
    expect(overlayListens(state({ tools: true }))).toBe(true);
  });

  it('lets only a stylus draw in Pencil mode, tools open or not', () => {
    for (const tools of [false, true]) {
      const pencilMode = state({ pencil: true, tools });
      expect(draws('pen', pencilMode)).toBe(true);
      expect(draws('touch', pencilMode)).toBe(false);
      expect(draws('mouse', pencilMode)).toBe(false);
      expect(fingersDraw(pencilMode)).toBe(false);
      expect(overlayListens(pencilMode)).toBe(true);
    }
  });

  it('draws nothing when the notes cannot be changed', () => {
    for (const overrides of [{ tools: true }, { pencil: true }, { pencil: true, tools: true }]) {
      const readOnly = state({ ...overrides, editable: false });
      for (const type of ['pen', 'touch', 'mouse']) expect(draws(type, readOnly)).toBe(false);
      expect(overlayListens(readOnly)).toBe(false);
      expect(penDraws(readOnly)).toBe(false);
    }
  });
});

describe('undoPage', () => {
  it('is the page shown on a whole page', () => {
    expect(undoPage(4, false, 5)).toBe(4);
    expect(undoPage(4, false, null)).toBe(4);
  });

  it('follows the half last drawn on during a half turn', () => {
    expect(undoPage(4, true, 5)).toBe(5);
    expect(undoPage(4, true, 4)).toBe(4);
    expect(undoPage(4, true, null)).toBe(4);
    expect(undoPage(4, true, 9)).toBe(4);
  });
});

const at = (pointerId: number, pointerType: string, clientX = 0, clientY = 0) => ({
  pointerId,
  pointerType,
  clientX,
  clientY
});

describe('PageGestures', () => {
  it('reports a tap or swipe from one pointer', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'touch', 100, 50), true);
    expect(gestures.up(at(1, 'touch', 30, 60))).toEqual({ dx: -70, dy: 10, x: 30, y: 60 });
    gestures.down(at(2, 'mouse', 10, 10), true);
    expect(gestures.up(at(2, 'mouse', 10, 10))).toEqual({ dx: 0, dy: 0, x: 10, y: 10 });
  });

  it('ignores a touch that starts while a drawing stylus is down', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'pen'), true);
    gestures.down(at(2, 'touch'), true);
    expect(gestures.up(at(2, 'touch'))).toBeNull();
    expect(gestures.up(at(1, 'pen'))).toBeNull();
    // Once the stylus is up, taps work again.
    gestures.down(at(3, 'touch'), true);
    expect(gestures.up(at(3, 'touch'))).not.toBeNull();
  });

  it('cancels a touch when a drawing stylus lands during it', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'touch'), true);
    gestures.down(at(2, 'pen'), true);
    gestures.up(at(2, 'pen'));
    expect(gestures.up(at(1, 'touch'))).toBeNull();
  });

  it('lets a stylus that does not draw turn pages like a finger', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'pen', 0, 0), false);
    expect(gestures.up(at(1, 'pen', 0, 0))).not.toBeNull();
    gestures.down(at(2, 'pen'), false);
    gestures.down(at(3, 'touch'), true);
    expect(gestures.up(at(3, 'touch'))).toBeNull();
  });

  it('cancels a tap when a second pointer lands, until both are up', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'touch'), true);
    gestures.down(at(2, 'touch'), true);
    expect(gestures.up(at(2, 'touch'))).toBeNull();
    expect(gestures.up(at(1, 'touch'))).toBeNull();
    gestures.down(at(1, 'touch'), true);
    gestures.down(at(2, 'touch'), true);
    gestures.up(at(1, 'touch'));
    // The second finger is still down: a new touch isn't a tap.
    gestures.down(at(3, 'touch'), true);
    expect(gestures.up(at(3, 'touch'))).toBeNull();
  });

  it('only finishes a tap with the pointer that started it', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'touch'), true);
    expect(gestures.up(at(7, 'touch'))).toBeNull();
    expect(gestures.up(at(1, 'touch'))).not.toBeNull();
  });

  it('drops a cancelled pointer', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'touch'), true);
    gestures.cancel(at(1, 'touch'));
    expect(gestures.up(at(1, 'touch'))).toBeNull();
    gestures.down(at(2, 'pen'), true);
    gestures.cancel(at(2, 'pen'));
    gestures.down(at(3, 'touch'), true);
    expect(gestures.up(at(3, 'touch'))).not.toBeNull();
  });

  it('forgets a pointer whose up was lost when it goes down again', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'mouse'), true);
    // Released outside the window: no up. The next press is a fresh tap.
    gestures.down(at(1, 'mouse', 5, 5), true);
    expect(gestures.up(at(1, 'mouse', 5, 5))).toEqual({ dx: 0, dy: 0, x: 5, y: 5 });
  });

  it('forgets everything on reset', () => {
    const gestures = new PageGestures();
    gestures.down(at(1, 'pen'), true);
    gestures.down(at(2, 'touch'), true);
    gestures.reset();
    gestures.down(at(3, 'touch'), true);
    expect(gestures.up(at(3, 'touch'))).not.toBeNull();
  });
});

describe('gestureKind', () => {
  it('turns on a sideways swipe', () => {
    expect(gestureKind({ dx: -(SWIPE_DISTANCE + 1), dy: 0 })).toBe('next');
    expect(gestureKind({ dx: SWIPE_DISTANCE + 1, dy: 10 })).toBe('previous');
  });

  it('is a tap when it barely moves', () => {
    expect(gestureKind({ dx: SWIPE_DISTANCE, dy: SWIPE_DISTANCE })).toBe('tap');
    expect(gestureKind({ dx: -SWIPE_DISTANCE, dy: 0 })).toBe('tap');
    expect(gestureKind({ dx: 0, dy: 0 })).toBe('tap');
  });

  it('is a drag when it moves up or down further than sideways', () => {
    expect(gestureKind({ dx: 0, dy: SWIPE_DISTANCE + 1 })).toBe('drag');
    expect(gestureKind({ dx: -(SWIPE_DISTANCE + 5), dy: -(SWIPE_DISTANCE + 10) })).toBe('drag');
  });
});
