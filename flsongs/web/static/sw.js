// Minimal service worker: caches the app shell so it opens instantly / installs
// as an app on Android. API calls always go to the network (never cached).
const CACHE = "flsongs-v4";
const SHELL = ["/", "/static/app.js", "/static/style.css", "/manifest.webmanifest",
               "/static/icon-192.png", "/static/icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
  ).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  // Stale-while-revalidate: answer from cache instantly (so the app opens even while a
  // sleeping free-tier server wakes up), and refresh the cache in the background.
  // "/?listen=1" etc. share the cached "/" page.
  const key = url.pathname === "/" ? "/" : e.request;
  e.respondWith(caches.open(CACHE).then(async (c) => {
    const cached = await c.match(key);
    const fresh = fetch(e.request).then((r) => {
      if (r.ok) c.put(key, r.clone());
      return r;
    }).catch(() => cached);
    return cached || fresh;
  }));
});
