/**
 * Whether this device is in Pencil mode (openclef#68): a stylus draws at
 * any time and fingers turn pages. Per device, like half turns: it belongs
 * to the tablet and pen, and must work offline. Signing out keeps it.
 *
 * Until it is chosen in Settings it switches itself on the first time a
 * stylus draws in Annotate. Turned off in Settings, it stays off.
 */
const KEY = 'openclef.pencil';

type Stored = 'on' | 'off' | null;

function read(): Stored {
  try {
    const value = typeof localStorage === 'undefined' ? null : localStorage.getItem(KEY);
    return value === 'on' || value === 'off' ? value : null;
  } catch {
    return null;
  }
}

const initial = read();
export const pencil = $state<{ on: boolean; chosen: boolean }>({ on: initial === 'on', chosen: initial !== null });

export function setPencil(on: boolean) {
  pencil.on = on;
  pencil.chosen = true;
  try {
    localStorage.setItem(KEY, on ? 'on' : 'off');
  } catch {
    // Storage blocked: the choice lasts until the page closes.
  }
}

/** A stylus drew in Annotate. Turns Pencil mode on if nobody has chosen;
 * true when it did. */
export function stylusDrew(): boolean {
  if (pencil.chosen) return false;
  setPencil(true);
  return true;
}
