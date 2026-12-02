/**
 * Whether this device turns half pages (openclef#66). Per device, like the
 * pedal: it suits how one stand and one screen are set up, and it must work
 * when OpenClef starts without a network. Its own key, so forgetting the
 * pedal's learned keys leaves it alone. Signing out keeps it.
 */
const KEY = 'openclef.halfTurns';

function read(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(KEY) === 'on';
  } catch {
    return false;
  }
}

export const halfTurns = $state<{ on: boolean }>({ on: read() });

export function setHalfTurns(on: boolean) {
  halfTurns.on = on;
  try {
    if (on) localStorage.setItem(KEY, 'on');
    else localStorage.removeItem(KEY);
  } catch {
    // Storage blocked: the choice lasts until the page closes.
  }
}
