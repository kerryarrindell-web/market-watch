/* Market watch service worker.
   Online: always fetch fresh (network first), and save a copy.
   Offline or very slow: serve the last saved copy, marked so the page can say
   it is showing saved prices. Prices are never altered or estimated here. */
const CACHE = "market-watch-v11";
const SHELL = ["./", "index.html", "styles.css", "app.js", "portfolio.js", "lookthrough.js", "manifest.webmanifest",
  "icons/apple-touch-icon.png", "icons/icon-192.png", "icons/icon-512.png",
  "data/prices.json", "data/commentary.json", "data/holdings.json", "data/status.json"];
const TIMEOUT_MS = 5000;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

function cacheKey(request) {
  const url = new URL(request.url);
  url.search = "";            // the page adds ?t=… to bypass HTTP caches; store one copy
  return url.href;
}

async function fromCache(request) {
  const hit = await caches.match(cacheKey(request)) ||
    (request.mode === "navigate" ? await caches.match(new URL("index.html", self.registration.scope).href) : null);
  if (!hit) return Response.error();
  const headers = new Headers(hit.headers);
  headers.set("X-Market-Watch-Offline", "1");
  return new Response(await hit.blob(), { status: hit.status, statusText: hit.statusText, headers });
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;
  e.respondWith((async () => {
    try {
      const res = await Promise.race([
        fetch(req, { cache: "no-store" }),
        new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), TIMEOUT_MS)),
      ]);
      if (res.ok && !res.redirected) {          // never store a sign-in page in place of the app
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(cacheKey(req), copy));
      }
      return res;
    } catch (err) {
      return fromCache(req);
    }
  })());
});
