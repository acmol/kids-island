const CACHE = "kids-island-shell-v25";

// 仅预缓存站点最精简基础外壳（严禁在此放入课程课件、模板、音视频、大图标或玩法专用模块）
const SHELL = [
  "/",
  "/index.html",
  "/styles.css",
  "/app.js",
  "/js/api.js",
  "/js/audio-arbiter.js",
  "/js/audio.js",
  "/js/stage.js",
  "/js/companion.js",
  "/js/rewards.js",
  "/js/icons.js",
  "/js/voice-call-client.js",
  "/js/bridge.js",
  "/js/voice.js",
  "/js/supai-sdk-bridge.js",
  "/js/assistant-status.js",
  "/manifest.webmanifest",
  "/assets/companion-valley.svg",
  "/icons/icon.svg",
  "/fonts/kids-shell.woff2",
];

// 玩法专用按需模块：严禁在 install 期提前下载，仅在进入对应课件触发按需 import 后做运行时缓存
const ON_DEMAND_LESSON_MODULES = new Set([
  "/js/sdk-context.js",
  "/js/sdk-actions.js",
  "/js/speak-voice-router.js",
  "/js/game-finish-bridge.js",
  "/js/platform-tts.js",
  "/js/parent-report.js",
  "/js/overlay-styles.js",
  "/js/lesson-result.js",
  "/js/voice-stage-bridge.js",
  "/js/action-sync.js",
]);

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
  // 接口与 SSE 始终直连网络，保证数据实时
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/_supai/")) return;
  // 课程课件模板与媒体由浏览器 HTTP Cache-Control / ETag + 前端内存缓存接管，绝不做全量预缓存
  if (url.pathname.startsWith("/templates/") || url.pathname.startsWith("/courses/") || url.pathname.startsWith("/media/")) return;
  // 沙箱 iframe 与字体分片交给浏览器直连（带不可变 Cache-Control 与 CORS 头）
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

  // JS 模块采用网络优先 + 离线缓存回退（目标 #745：确保部署更新在首次访问立即生效，杜绝旧版语音路由/静音代码滞留）
  if (ON_DEMAND_LESSON_MODULES.has(url.pathname) || (SHELL.includes(url.pathname) && url.pathname.endsWith(".js"))) {
    event.respondWith(
      fetch(req).then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(req, copy));
        }
        return res;
      }).catch(() => caches.match(req))
    );
    return;
  }

  // 非 JS 静态资源（CSS/SVG/字体图标）走运行时缓存（stale-while-revalidate）
  if (SHELL.includes(url.pathname)) {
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
  }
});
