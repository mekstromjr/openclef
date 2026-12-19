/**
 * Which requests the service worker answers (openclef#57). It keeps only
 * the app shell: the built assets, the static files and the SPA page.
 * The API is never touched, so sign-in, sign-out and SSO redirects always
 * reach the server, and saved scores are read by the page itself.
 */
export type ShellRoute = 'asset' | 'page' | 'network';

/** SvelteKit's record of the deployed release, polled by `updated.check()`. */
const VERSION_FILE = '/_app/version.json';

/** Static files fetched only when needed, never kept in the shell: the MIDI
 * synthesizer and its 8 MB of sounds (openclef#95). Saving them with every
 * release would download them to every device, MIDI or not; the browser's
 * own cache keeps them for whoever plays a MIDI track. */
export function inShell(path: string): boolean {
  return !path.startsWith('/midi/');
}

/** Answers from the proxy in front of the server when the server itself
 * isn't there (502, 503, 504). For the app and the service worker alike,
 * these mean "unreachable": use what's saved on the device. */
export const UNREACHABLE_STATUSES: readonly number[] = [502, 503, 504];

/** How long to wait for the server before using the copy saved on this
 * device. Long enough for a slow but working connection; a network that
 * accepts connections but never answers (a weak venue Wi-Fi) would
 * otherwise hang for a minute. */
export const OFFLINE_TIMEOUT_MS = 4000;

/** Whether an answer only says the server can't be reached, so a page
 * load should get the saved shell instead (openclef#101). */
export function serverDown(status: number): boolean {
  return UNREACHABLE_STATUSES.includes(status);
}

export function shellRoute(
  url: URL,
  origin: string,
  mode: RequestMode,
  method: string,
  assets: ReadonlySet<string>
): ShellRoute {
  if (method !== 'GET' || url.origin !== origin) return 'network';
  if (url.pathname.startsWith('/api/') || url.pathname === '/health') return 'network';
  // Which release the server runs (openclef#83): from the cache it would
  // always be this release, and an open tab would never hear of a new one.
  if (url.pathname === VERSION_FILE) return 'network';
  if (assets.has(url.pathname)) return 'asset';
  // A page load (typing a URL, reloading): the SPA shell answers every route.
  if (mode === 'navigate') return 'page';
  return 'network';
}
