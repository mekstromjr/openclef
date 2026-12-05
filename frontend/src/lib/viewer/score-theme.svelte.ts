/**
 * Whether scores show dark (openclef#41): the account's Theme setting,
 * `light`, `dark`, or `system` (follow the device's own light or dark
 * appearance, as it changes). The app around the score is dark either way.
 *
 * The setting lives on the server, with the account, and a copy is kept
 * on this device so a score opens in the right theme at once, and when
 * OpenClef starts without a network. A choice the server didn't take (made
 * offline) is sent at the next start rather than replaced by the server's.
 * Signing out forgets the copy.
 */
import { api, type UserSettings } from '$lib/api';
import { DarkBudget, pageLook, type PageLook } from './dark-page';

export type Theme = UserSettings['theme'];

const KEY = 'openclef.theme';
/** Set while the choice on this device hasn't reached the account. */
const UNSAVED_KEY = 'openclef.theme-unsaved';
const THEMES: readonly Theme[] = ['light', 'dark', 'system'];

function read(): Theme {
  try {
    const value = typeof localStorage === 'undefined' ? null : localStorage.getItem(KEY);
    return THEMES.includes(value as Theme) ? (value as Theme) : 'system';
  } catch {
    return 'system';
  }
}

function keep(theme: Theme) {
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // Storage blocked: the choice lasts until the page closes.
  }
}

function markUnsaved(unsaved: boolean) {
  try {
    if (unsaved) localStorage.setItem(UNSAVED_KEY, '1');
    else localStorage.removeItem(UNSAVED_KEY);
  } catch {
    // Storage blocked: nothing to remember it by.
  }
}

function unsaved(): boolean {
  try {
    return localStorage.getItem(UNSAVED_KEY) === '1';
  } catch {
    return false;
  }
}

const query = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

export const scoreTheme = $state<{ choice: Theme; systemDark: boolean }>({
  choice: read(),
  systemDark: query?.matches ?? false
});

query?.addEventListener('change', (event) => {
  scoreTheme.systemDark = event.matches;
});

/** Scores show dark now. */
export function darkScores(): boolean {
  return scoreTheme.choice === 'dark' || (scoreTheme.choice === 'system' && scoreTheme.systemDark);
}

/** Whether this tab's device is too slow to darken pages one pixel at a
 * time: measured once per tab, across every piece opened in it. */
export const darkDevice = $state<{ slow: boolean }>({ slow: false });
const budget = new DarkBudget();

export function recordDarkening(ms: number) {
  budget.record(ms);
  if (budget.slow) darkDevice.slow = true;
}

/** How score pages are drawn now. */
export function currentLook(): PageLook {
  return pageLook(darkScores(), darkDevice.slow);
}

/** The account's setting, from the server (signed in and online); or, if
 * this device's choice never reached it, that choice, sent now. */
export async function loadTheme(): Promise<void> {
  try {
    if (unsaved()) {
      await api.patch<UserSettings>('/api/v1/users/me/settings', { theme: scoreTheme.choice });
      markUnsaved(false);
      return;
    }
    const settings = await api.get<UserSettings>('/api/v1/users/me/settings');
    // Chosen here while the answer was on its way: that choice stands.
    if (unsaved()) return;
    scoreTheme.choice = settings.theme;
    keep(settings.theme);
  } catch {
    // Unreachable: the copy on this device stands.
  }
}

/** Choose a theme: shown at once, then saved to the account. Throws if
 * the server didn't take it; this device keeps it all the same. */
export async function setTheme(theme: Theme): Promise<void> {
  scoreTheme.choice = theme;
  keep(theme);
  markUnsaved(true);
  await api.patch<UserSettings>('/api/v1/users/me/settings', { theme });
  // A later choice may be on its way; it clears the mark itself.
  if (scoreTheme.choice === theme) markUnsaved(false);
}

/** Signing out: the next account brings its own. */
export function forgetTheme() {
  scoreTheme.choice = 'system';
  markUnsaved(false);
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing more to do.
  }
}
