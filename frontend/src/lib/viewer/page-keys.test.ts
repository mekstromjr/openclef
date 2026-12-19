import { describe, expect, it } from 'vitest';
import { defaultTurn, keyName, learnable, noPedal, pageTurn, type KeyPress, type PedalKeys } from './page-keys';

function press(key: string, extra: Partial<KeyPress> = {}): KeyPress {
  const codes: Record<string, string> = { ' ': 'Space', k: 'KeyK', j: 'KeyJ', f: 'KeyF' };
  return {
    key,
    code: codes[key] ?? key,
    shiftKey: false,
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    repeat: false,
    ...extra
  };
}

describe('pageTurn, out of the box', () => {
  it('turns forward with the keys pedals send', () => {
    for (const key of ['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter']) {
      expect(pageTurn(press(key), noPedal())).toBe('next');
    }
  });
  it('turns back with their opposites, and Space or Enter with Shift', () => {
    for (const key of ['ArrowLeft', 'ArrowUp', 'PageUp']) expect(pageTurn(press(key), noPedal())).toBe('previous');
    expect(pageTurn(press(' ', { shiftKey: true }), noPedal())).toBe('previous');
    expect(pageTurn(press('Enter', { shiftKey: true }), noPedal())).toBe('previous');
  });
  it('turns once for a held pedal, however long it is held', () => {
    expect(pageTurn(press('ArrowRight', { repeat: true }), noPedal())).toBe('held');
    expect(pageTurn(press('ArrowLeft', { repeat: true }), noPedal())).toBe('held');
  });
  it('leaves other keys and shortcuts alone', () => {
    expect(pageTurn(press('k'), noPedal())).toBeNull();
    expect(pageTurn(press('k', { repeat: true }), noPedal())).toBeNull();
    expect(pageTurn(press('ArrowRight', { metaKey: true }), noPedal())).toBeNull();
    expect(pageTurn(press('ArrowLeft', { altKey: true }), noPedal())).toBeNull();
    expect(pageTurn(press('PageDown', { ctrlKey: true }), noPedal())).toBeNull();
  });
});

describe('pageTurn, with a learned pedal', () => {
  const pedal: PedalKeys = {
    next: { code: 'KeyK', key: 'k', shift: false },
    previous: { code: 'KeyJ', key: 'j', shift: false }
  };
  it('turns with the learned keys, matched by physical key', () => {
    expect(pageTurn(press('k'), pedal)).toBe('next');
    expect(pageTurn(press('j'), pedal)).toBe('previous');
    // Another layout labels the key differently; the code is the same.
    expect(pageTurn({ ...press('k'), key: 'x' }, pedal)).toBe('next');
    expect(pageTurn(press('k', { repeat: true }), pedal)).toBe('held');
  });
  it('tells Shift apart', () => {
    expect(pageTurn(press('k', { shiftKey: true }), pedal)).toBeNull();
  });
  it('wins over a default, for a pedal wired the other way round', () => {
    const reversed: PedalKeys = { next: { code: 'ArrowLeft', key: 'ArrowLeft', shift: false }, previous: null };
    expect(pageTurn(press('ArrowLeft'), reversed)).toBe('next');
    expect(pageTurn(press('ArrowRight'), reversed)).toBe('next');
  });
});

describe('defaultTurn', () => {
  it('says whether a pedal works without learning', () => {
    expect(defaultTurn(press('PageDown'))).toBe('next');
    expect(defaultTurn(press('MediaTrackNext'))).toBeNull();
  });
});

describe('learnable', () => {
  it('stores the physical key and Shift', () => {
    expect(learnable(press('k', { shiftKey: true }))).toEqual({ key: { code: 'KeyK', key: 'k', shift: true } });
    expect(learnable(press('MediaTrackNext'))).toEqual({
      key: { code: 'MediaTrackNext', key: 'MediaTrackNext', shift: false }
    });
  });
  it('keeps waiting through a modifier pressed alone', () => {
    expect(learnable(press('Shift'))).toEqual({ refused: 'waiting' });
  });
  it("refuses the viewer's own keys and shortcuts", () => {
    for (const key of ['f', 'm', 'Escape', 'Home', 'End', 'Tab']) {
      expect(learnable(press(key))).toHaveProperty('refused');
    }
    expect(learnable(press('k', { metaKey: true }))).toHaveProperty('refused');
  });
});

describe('keyName', () => {
  it('reads like the key', () => {
    expect(keyName('ArrowRight')).toBe('Right arrow');
    expect(keyName(' ')).toBe('Space');
    expect(keyName('k', true)).toBe('Shift + K');
    expect(keyName('F13')).toBe('F13');
  });
});
