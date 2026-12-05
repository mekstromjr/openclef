/**
 * Whether this device shows two pages side by side when the screen is
 * wider than tall (openclef#76). Per device, like half-page turns: it
 * suits one screen and one stand. Its own key; signing out keeps it.
 */
const KEY = 'openclef.twoPages';

function read(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(KEY) === 'wide';
  } catch {
    return false;
  }
}

export const twoPages = $state<{ on: boolean }>({ on: read() });

export function setTwoPages(on: boolean) {
  twoPages.on = on;
  try {
    if (on) localStorage.setItem(KEY, 'wide');
    else localStorage.removeItem(KEY);
  } catch {
    // Storage blocked: the choice lasts until the page closes.
  }
}
