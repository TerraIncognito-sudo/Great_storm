// Gridfrost service worker: keeps the pages you've opened available offline.
// Pages: network first (fresh when online), cached copy when the network is gone.
// Static assets: cache first.
const VERSION = 'gridfrost-v1';
const PRECACHE = [
  '/offline',
  '/static/gridfrost.css',
  '/static/outage.js',
  '/static/print.css',
  '/static/icon.svg',
];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(VERSION).then(c => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Pages worth having when the power and internet are out.
const OFFLINE_PAGES = [/^\/outage\/$/, /^\/results\/\d+(\/print)?$/, /^\/dashboard\/$/];

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.origin === location.origin && url.pathname.startsWith('/static/')) {
    event.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then(c => c.put(req, copy)); }
      return res;
    })));
    return;
  }
  if (url.hostname === 'unpkg.com') {
    event.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {
      const copy = res.clone(); caches.open(VERSION).then(c => c.put(req, copy));
      return res;
    })));
    return;
  }
  if (req.mode !== 'navigate' || url.origin !== location.origin) return;

  const keep = OFFLINE_PAGES.some(re => re.test(url.pathname));
  event.respondWith(
    fetch(req).then(res => {
      if (keep && res.ok && !res.redirected) {
        const copy = res.clone();
        caches.open(VERSION).then(c => c.put(url.pathname, copy));
      }
      return res;
    }).catch(() => caches.match(url.pathname).then(hit => hit || caches.match('/offline')))
  );
});
