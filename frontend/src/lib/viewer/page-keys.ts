/**
 * Which key presses turn the page (openclef#58). Bluetooth page-turn pedals
 * present as keyboards and send ordinary keys: arrows, Page Up / Page Down,
 * Space or Enter, depending on the pedal's mode. Those work out of the box.
 * A pedal that sends anything else can be taught on the Settings page; what
 * it learned is stored per device, since a pedal pairs with one device.
 */

/** The parts of a KeyboardEvent the rules read, so they can be tested. */
export interface KeyPress {
  key: string;
  code: string;
  shiftKey: boolean;
  altKey: boolean;
  ctrlKey: boolean;
  metaKey: boolean;
  repeat: boolean;
}

export type Turn = 'next' | 'previous';

/** A key learned from a pedal. Matched by `code`, the physical key, so a
 * keyboard layout can't change it; `key` is kept to show to the user. */
export interface LearnedKey {
  code: string;
  key: string;
  shift: boolean;
}

export type PedalKeys = Record<Turn, LearnedKey | null>;

export function noPedal(): PedalKeys {
  return { next: null, previous: null };
}

const NEXT = ['ArrowRight', 'ArrowDown', 'PageDown'];
const PREVIOUS = ['ArrowLeft', 'ArrowUp', 'PageUp'];

/** Keys the viewer already uses for something else. */
const RESERVED = ['Escape', 'Home', 'End', 'Tab', 'f', 'F', 'm', 'M'];
const MODIFIERS = ['Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'Fn', 'OS'];

function matches(press: KeyPress, learned: LearnedKey | null): boolean {
  return learned !== null && press.code === learned.code && press.shiftKey === learned.shift;
}

/** The turn a key gives out of the box, with no learning. Space and Enter
 * go forward, and back with Shift. */
export function defaultTurn(press: Pick<KeyPress, 'key' | 'shiftKey'>): Turn | null {
  if (press.key === ' ' || press.key === 'Enter') return press.shiftKey ? 'previous' : 'next';
  if (NEXT.includes(press.key)) return 'next';
  if (PREVIOUS.includes(press.key)) return 'previous';
  return null;
}

/**
 * What a key press does to the page: turn it, or `held` when a turn key is
 * held down. Holding a pedal repeats its key many times a second, and that
 * must not race through the score, so repeats are swallowed. `null` means
 * the press isn't a page turn at all.
 */
export function pageTurn(press: KeyPress, learned: PedalKeys): Turn | 'held' | null {
  if (press.metaKey || press.ctrlKey || press.altKey) return null;
  const turn = matches(press, learned.next)
    ? 'next'
    : matches(press, learned.previous)
      ? 'previous'
      : defaultTurn(press);
  if (turn && press.repeat) return 'held';
  return turn;
}

/** Why a key can't be learned, or the key to store. */
export function learnable(press: KeyPress): { key: LearnedKey } | { refused: string } {
  if (MODIFIERS.includes(press.key)) return { refused: 'waiting' };
  if (press.metaKey || press.ctrlKey || press.altKey)
    return { refused: 'That key works with Command, Control or Option held. Use a pedal key on its own.' };
  if (RESERVED.includes(press.key)) return { refused: `${keyName(press.key)} is already used by the viewer.` };
  return { key: { code: press.code, key: press.key, shift: press.shiftKey } };
}

/** "Right arrow", "Page Down", "Space", "Shift + K". */
export function keyName(key: string, shift = false): string {
  const names: Record<string, string> = {
    ArrowRight: 'Right arrow',
    ArrowLeft: 'Left arrow',
    ArrowUp: 'Up arrow',
    ArrowDown: 'Down arrow',
    PageDown: 'Page Down',
    PageUp: 'Page Up',
    ' ': 'Space',
    MediaTrackNext: 'Next track',
    MediaTrackPrevious: 'Previous track',
    AudioVolumeUp: 'Volume up',
    AudioVolumeDown: 'Volume down'
  };
  const name = names[key] ?? (key.length === 1 ? key.toUpperCase() : key);
  return shift ? `Shift + ${name}` : name;
}
