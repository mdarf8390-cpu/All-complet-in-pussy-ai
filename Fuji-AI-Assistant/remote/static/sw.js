/* আয়েশা রিমোট service worker: offline shell only.
   Caches the page + icons so the app opens (and shows the Wake-on-LAN
   instructions + saved MAC) even when the PC is off. API calls are
   never cached -- they always go to the network, and fail honestly
   when the PC is unreachable.
   Note: service workers need a secure context (HTTPS or localhost);
   on plain LAN http:// registration may be refused by the browser. */
const CACHE = 'ayesha-remote-v1';
const SHELL = ['/', '/index.html', '/manifest.json',
               '/icon-192.png', '/icon-512.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.pathname.startsWith('/api/')) {
    return; // network only
  }
  // Network-first for the shell so updates arrive, cache as offline
  // fallback (PC off -> instructions page still opens).
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok && SHELL.includes(url.pathname)) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() => caches.match(event.request)
        .then((hit) => hit || caches.match('/index.html')))
  );
});
