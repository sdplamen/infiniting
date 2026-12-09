{% autoescape off %}/* Infiniting service worker (rendered by infiniting/pwa.py). */
const VERSION = '{{ version }}';
const PRECACHE = 'infiniting-precache-' + VERSION;
const STATIC = 'infiniting-static-' + VERSION;
const IMAGES = 'infiniting-images';
const CURRENT = [PRECACHE, STATIC, IMAGES];
const OFFLINE_URL = '{{ offline_url|escapejs }}';
const PRECACHE_URLS = [{% for url in precache %}'{{ url|escapejs }}'{% if not forloop.last %}, {% endif %}{% endfor %}];
const MAX_IMAGES = 150;

// third-party CSS, fonts and scripts the pages load (Bootstrap, icons, fonts, HTMX)
const CDN_HOSTS = ['cdn.jsdelivr.net', 'cdnjs.cloudflare.com', 'fonts.googleapis.com', 'fonts.gstatic.com'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(PRECACHE)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key.startsWith('infiniting-') && !CURRENT.includes(key)).map((key) => caches.delete(key)),
      ))
      .then(() => self.clients.claim()),
  );
});

async function trimCache(name, max) {
  const cache = await caches.open(name);
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - max; i++) await cache.delete(keys[i]);
}

/** Answer from the cache at once and refresh it in the background. */
async function staleWhileRevalidate(event, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(event.request);
  const network = fetch(event.request)
    .then((response) => {
      if (response.ok || response.type === 'opaque') cache.put(event.request, response.clone());
      return response;
    })
    .catch(() => cached || Response.error());
  if (cached) {
    event.waitUntil(network);
    return cached;
  }
  return network;
}

/** Photos never change once uploaded: keep the most recent ones for offline viewing. */
async function cacheFirstImage(event) {
  const cache = await caches.open(IMAGES);
  const cached = await cache.match(event.request);
  if (cached) return cached;
  const response = await fetch(event.request);
  if (response.ok || response.type === 'opaque') {
    await cache.put(event.request, response.clone());
    event.waitUntil(trimCache(IMAGES, MAX_IMAGES));
  }
  return response;
}

/**
 * Pages are always loaded from the network, so nobody sees another session's
 * (or a signed-out) page from the cache; without a connection the offline page shows.
 */
async function networkWithOfflineFallback(request) {
  try {
    return await fetch(request);
  } catch (error) {
    return (await caches.match(OFFLINE_URL)) || Response.error();
  }
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);

  if (request.mode === 'navigate') {
    event.respondWith(networkWithOfflineFallback(request));
    return;
  }

  if (url.origin === self.location.origin) {
    if (url.pathname.startsWith('{{ static_prefix|escapejs }}')) {
      event.respondWith(staleWhileRevalidate(event, STATIC));
    }
    // HTMX partials, the API, admin and uploads always go to the network
    return;
  }

  if (url.hostname === 'res.cloudinary.com') {
    event.respondWith(cacheFirstImage(event));
  } else if (CDN_HOSTS.includes(url.hostname)) {
    event.respondWith(staleWhileRevalidate(event, STATIC));
  }
});
{% endautoescape %}
