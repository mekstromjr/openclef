/// <reference types="@sveltejs/kit" />
/// <reference no-default-lib="true"/>
/// <reference lib="esnext" />
/// <reference lib="webworker" />
/**
 * Keeps the app shell on the device, so OpenClef opens without a network
 * (openclef#57). Each release gets its own cache; the previous one is
 * deleted once this worker takes over. Saved setlists live in a separate
 * cache that the page manages, and are never touched here.
 *
 * A new release's worker installs alongside and waits: it takes over only
 * once no tab runs the previous release. Taking over at once would delete
 * the cached files those tabs still load their routes from, and offline
 * they would break (openclef#101). Pages come from the server first, so a
 * reload shows a new release straight away either way.
 */
import { build, files, version } from '$service-worker';
import { OFFLINE_TIMEOUT_MS, inShell, serverDown, shellRoute } from '$lib/offline/shell';

const sw = self as unknown as ServiceWorkerGlobalScope;
const SHELL = `openclef-shell-${version}`;
const PAGE = '/';
const ASSETS = new Set([...build, ...files].filter(inShell));

sw.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL);
      // The page straight from the server: through the HTTP cache it could
      // be the previous release's, naming scripts this cache doesn't hold,
      // and the app wouldn't open offline.
      await cache.addAll([...ASSETS, new Request(PAGE, { cache: 'reload' })]);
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
        const response = await fetch(request, { signal: AbortSignal.timeout(OFFLINE_TIMEOUT_MS) });
        // The proxy's error page when the server is down: the saved app
        // is more use than that.
        return serverDown(response.status) ? saved : response;
      } catch {
        return saved;
      }
    })()
  );
});
