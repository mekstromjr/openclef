/**
 * Where sign-in sends you afterwards (openclef#101). A page that needs
 * signing in sends you to `/login?next=<that page>`; signing in brings you
 * back to it rather than to the library.
 */

/** Pages that never make sense to come back to after signing in. */
const NOT_A_DESTINATION = ['/login', '/setup'];

/** The `next` to sign in with from `url`, or none from the library itself. */
export function loginPath(url: URL): string {
  const here = url.pathname + url.search + url.hash;
  if (url.pathname === '/' && !url.search && !url.hash) return '/login';
  if (NOT_A_DESTINATION.includes(url.pathname)) return '/login';
  return `/login?next=${encodeURIComponent(here)}`;
}

/** A `next` value made safe to go to: a path on this site, else the
 * library. Parsed as a browser would, so `//elsewhere` and `/\elsewhere`
 * (a backslash counts as a slash) can't lead off the site. */
export function safeNext(value: string | null, origin: string): string {
  if (!value) return '/';
  let url: URL;
  try {
    url = new URL(value, origin);
  } catch {
    return '/';
  }
  if (url.origin !== origin || NOT_A_DESTINATION.includes(url.pathname)) return '/';
  return url.pathname + url.search + url.hash;
}
