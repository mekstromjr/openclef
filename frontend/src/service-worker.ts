/// <reference types="@sveltejs/kit" />
/// <reference no-default-lib="true"/>
/// <reference lib="esnext" />
/// <reference lib="webworker" />
/**
 * Keeps the app shell on the device, so OpenClef opens without a network
 * (openclef#57). Each release gets its own cache; the previous one is
 * deleted once this worker takes over. Saved setlists live in a separate
 * cache that the page manages, and are never touched here.
 */
import { build, files, version } from '$service-worker';
import { inShell, shellRoute } from '$lib/offline/shell';

const sw = self as unknown as ServiceWorkerGlobalScope;
const SHELL = `openclef-shell-${version}`;
const PAGE = '/';
const ASSETS = new Set([...build, ...files].filter(inShell));
// How long a page load waits for the server before using the saved shell.
// A network that accepts connections but never answers (a weak venue
// Wi-Fi) would otherwise hang the reload for a minute.
const PAGE_TIMEOUT_MS = 4000;

sw.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL);
      // The page straight from the server: through the HTTP cache it could
      // be the previous release's, naming scripts this cache doesn't hold,
      // and the app wouldn't open offline.
      await cache.addAll([...ASSETS, new Request(PAGE, { cache: 'reload' })]);
      await sw.skipWaiting();
    })()
  );
});

sw.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) {
        if (key.startsWith('openclef-shell-') && key !== SHELL) await caches.delete(key);
      }
      await sw.clients.claim();
    })()
  );
});

sw.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  const route = shellRoute(url, sw.location.origin, request.mode, request.method, ASSETS);
  if (route === 'network') return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(SHELL);
      if (route === 'asset') return (await cache.match(url.pathname)) ?? fetch(request);
      // A page: the server first, so a new release shows at once; the
      // shell saved with this release when the server can't be reached.
      const saved = await cache.match(PAGE);
      // Nothing to fall back to (the first visit): wait as long as it takes.
      if (!saved) return fetch(request);
      try {
        return await fetch(request, { signal: AbortSignal.timeout(PAGE_TIMEOUT_MS) });
      } catch {
        return saved;
      }
    })()
  );
});
