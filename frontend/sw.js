const CACHE = "kids-island-shell-v11";
const SHELL = [
  "/",
  "/index.html",
  "/styles.css",
  "/app.js",
  "/js/api.js",
  "/js/audio.js",
  "/js/stage.js",
  "/js/companion.js",
  "/js/rewards.js",
  "/js/icons.js",
  "/js/voice-call-client.js",
  "/js/bridge.js",
  "/js/voice.js",
  "/js/speak-voice-router.js",
  "/js/supai-sdk-bridge.js",
  "/js/game-finish-bridge.js",
  "/manifest.webmanifest",
  "/assets/companion-valley.svg",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // 接口、SSE、课程包、模板与媒体始终走网络，保证数据实时
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/_supai/")) return;
  if (url.pathname.startsWith("/templates/") || url.pathname.startsWith("/courses/") || url.pathname.startsWith("/media/")) return;
  // 沙箱 iframe 以 opaque origin 加载字体，交给浏览器直连并带上 CORS 头，避免 SW 拦截触发预检
  if (url.pathname.startsWith("/fonts/")) return;

  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put("/index.html", copy));
        }
        return res;
      }).catch(() => caches.match("/index.html"))
    );
    return;
  }

  event.respondWith(
    caches.match(req).then((cached) => {
      const network = fetch(req).then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(req, copy));
        }
        return res;
      }).catch(() => cached);
      return cached || network;
    })
  );
});
