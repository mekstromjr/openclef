/**
 * The piece page's back button (openclef#84 feedback): it goes back to
 * where you came from (a setlist, the library with its filters), named
 * after it. Opened straight from a link, there's nowhere to go back to,
 * so it leads to the library.
 */
export function backLabel(from: URL | null): string {
  if (!from) return 'Library';
  const path = from.pathname;
  if (path === '/') return 'Library';
  if (path === '/setlists') return 'Setlists';
  if (/^\/setlists\/[^/]+\/play$/.test(path)) return 'Player';
  if (/^\/setlists\/[^/]+$/.test(path)) return 'Setlist';
  if (path.startsWith('/arrangements/')) return 'Previous piece';
  if (path.startsWith('/settings')) return 'Settings';
  return 'Back';
}
