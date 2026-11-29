/**
 * Which requests the service worker answers (openclef#57). It keeps only
 * the app shell: the built assets, the static files and the SPA page.
 * The API is never touched, so sign-in, sign-out and SSO redirects always
 * reach the server, and saved scores are read by the page itself.
 */
export type ShellRoute = 'asset' | 'page' | 'network';

export function shellRoute(url: URL, origin: string, mode: RequestMode, method: string, assets: ReadonlySet<string>): ShellRoute {
  if (method !== 'GET' || url.origin !== origin) return 'network';
  if (url.pathname.startsWith('/api/') || url.pathname === '/health') return 'network';
  if (assets.has(url.pathname)) return 'asset';
  // A page load (typing a URL, reloading): the SPA shell answers every route.
  if (mode === 'navigate') return 'page';
  return 'network';
}
