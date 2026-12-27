const CACHE_NAME = "finora-static-v3";
const STATIC_ASSETS = [
  "/",
  "/manifest.json",
  "/static/css/styles.css",
  "/static/css/brand-theme.css",
  "/static/js/app.js",
  "/static/js/api.js",
  "/static/js/ui.js",
  "/static/js/modals/quick_add.js",
  "/static/js/views/dashboard.js",
  "/static/icons/icon.svg",
  "/static/icons/brand-mark.svg",
  "/static/icons/favicon-light.svg",
  "/static/icons/favicon-dark.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/icon-192-maskable.png",
  "/static/icons/icon-512-maskable.png",
  "/static/icons/apple-touch-icon.png",
  "/static/icons/favicon-16.png",
  "/static/icons/favicon-32.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(STATIC_ASSETS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== CACHE_NAME)
            .map((oldKey) => caches.delete(oldKey)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Regra AppSec: nunca armazenar dados financeiros, sessao ou docs em cache.
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/auth/") ||
    url.pathname === "/health" ||
    url.pathname.startsWith("/docs") ||
    url.pathname.startsWith("/redoc") ||
    url.pathname === "/openapi.json"
  ) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok && response.type === "basic") {
            const copy = response.clone();
            caches
              .open(CACHE_NAME)
              .then((cache) => cache.put("/", copy))
              .catch(() => undefined);
          }
          return response;
        })
        .catch(() =>
          caches.match("/").then((cached) => cached || Response.error()),
        ),
    );
    return;
  }

  if (
    url.pathname.startsWith("/static/") ||
    url.pathname === "/manifest.json" ||
    url.pathname === "/favicon.ico" ||
    url.pathname === "/apple-touch-icon.png"
  ) {
    const networkPromise = fetch(request)
      .then((response) => {
        if (response.ok && response.type === "basic") {
          const copy = response.clone();
          return caches
            .open(CACHE_NAME)
            .then((cache) => cache.put(request, copy))
            .catch(() => undefined)
            .then(() => response);
        }
        return response;
      })
      .catch(() => undefined);

    event.waitUntil(networkPromise);
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) {
          return cached;
        }
        return networkPromise.then((response) => response || Response.error());
      }),
    );
  }
});
