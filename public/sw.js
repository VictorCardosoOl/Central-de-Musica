/* Central Studio — Service Worker (Installable PWA + Offline Shell Cache) */
const CACHE_NAME = "central-studio-v7.0.0-shell-1";

const CORE_ASSETS = [
  "/",
  "/manifest.webmanifest",
  "/icon.svg",
  "/pwa-192x192.png",
  "/pwa-512x512.png",
  "/pwa-maskable-512x512.png",
  "/apple-touch-icon.png",
  "/pwa-install.js",
  "/landing/landing.css",
  "/landing/landing.js",
  "/app/",
  "/app/styles.css",
  "/app/app.js",
  "/app/a11y.js",
  "/app/modules/constants.js",
  "/app/modules/audio-engine.js",
  "/app/modules/modals.js",
  "/app/modules/manager-view.js",
  "/app/modules/motion-system.js",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) =>
        Promise.all(
          CORE_ASSETS.map((url) =>
            cache.add(url).catch(() => {
              /* Ignore non-critical individual precache misses */
            })
          )
        )
      )
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never cache dynamic RPC or local media stream endpoints
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/media/")) {
    return;
  }

  // Network-first for HTML navigations so Vercel/dev updates appear immediately
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
          }
          return resp;
        })
        .catch(() =>
          caches.match(req).then((cached) => cached || caches.match("/app/") || caches.match("/"))
        )
    );
    return;
  }

  // Stale-while-revalidate for static assets (CSS, JS, images, icons, vendor bundles)
  event.respondWith(
    caches.match(req).then((cached) => {
      const networkFetch = fetch(req)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
          }
          return resp;
        })
        .catch(() => cached);

      return cached || networkFetch;
    })
  );
});
