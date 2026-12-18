/**
 * Which requests the service worker answers (openclef#57). It keeps only
 * the app shell: the built assets, the static files and the SPA page.
 * The API is never touched, so sign-in, sign-out and SSO redirects always
 * reach the server, and saved scores are read by the page itself.
 */
export type ShellRoute = 'asset' | 'page' | 'network';

/** SvelteKit's record of the deployed release, polled by `updated.check()`. */
export const VERSION_FILE = '/_app/version.json';

/** Static files fetched only when needed, never kept in the shell: the MIDI
 * synthesizer and its 8 MB of sounds (openclef#95). Saving them with every
 * release would download them to every device, MIDI or not; the browser's
 * own cache keeps them for whoever plays a MIDI track. */
export function inShell(path: string): boolean {
  return !path.startsWith('/midi/');
}

export function shellRoute(url: URL, origin: string, mode: RequestMode, method: string, assets: ReadonlySet<string>): ShellRoute {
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
