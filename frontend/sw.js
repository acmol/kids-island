const CACHE = "kids-island-shell-v27";
// @tpl-cache-start
const TEMPLATE_CACHE = "kids-island-tpl-e476b90a5f";
// @tpl-cache-end

// 仅预缓存站点最精简基础外壳（严禁在此放入课程课件、模板、音视频、大图标或玩法专用模块）
const SHELL = [
  "/",
  "/index.html",
  // @hashed-shell-start
  "/dist/styles.33ec03a8f1.css",
  "/dist/app.2a3305475b.js",
  // @hashed-shell-end
  "/manifest.webmanifest",
  "/assets/companion-valley.svg",
  "/icons/icon.svg",
  "/fonts/kids-shell.woff2",
];

// 内容哈希不可变入口产物（/dist/<name>.<hash>.(js|css)），走 cache-first 0 RTT 秒开
const HASHED_DIST_RE = /^\/dist\/[a-zA-Z0-9_-]+\.[0-9a-f]{8,16}\.(?:js|css)$/;
// 静态互动游戏模板（/templates/<name>.html）：严禁进 install 预缓存，仅在用户进入对应关卡后按需运行时缓存；
// TEMPLATE_CACHE 绑定全量模板内容哈希，发版更新模板后 activate 自动清理旧缓存立即生效（目标 #1060 P1-F2）
const TEMPLATE_HTML_RE = /^\/templates\/[a-zA-Z0-9_.-]+\.html$/;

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
  const keep = new Set([CACHE, TEMPLATE_CACHE]);
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => !keep.has(k)).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // 接口与 SSE 始终直连网络，保证数据与登录态实时
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/_supai/")) return;
  // 静态游戏模板按需运行时缓存（绕开私有网关 private, no-store 透传，严禁缓存重定向/非200/非HTML响应）
  if (TEMPLATE_HTML_RE.test(url.pathname) && !url.search) {
    event.respondWith(
      caches.open(TEMPLATE_CACHE).then((cache) =>
        cache.match(req).then((cached) => {
          if (cached) return cached;
          return fetch(req).then((res) => {
            const ctype = (res && res.headers && res.headers.get("content-type")) || "";
            if (res && res.ok && res.status === 200 && !res.redirected && ctype.toLowerCase().includes("text/html")) {
              const copy = res.clone();
              cache.put(req, copy).catch(() => {});
            }
            return res;
          });
        })
      )
    );
    return;
  }
  // 课程媒体与动态路径不进 SW 全量预缓存
  if (url.pathname.startsWith("/templates/") || url.pathname.startsWith("/courses/") || url.pathname.startsWith("/media/")) return;
  // 核心外壳字体分片走缓存优先（仅缓存 200 非重定向响应）；其余字体直连
  if (url.pathname === "/fonts/kids-shell.woff2") {
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(req).then((cached) => {
          if (cached) return cached;
          return fetch(req).then((res) => {
            if (res && res.ok && res.status === 200 && !res.redirected) {
              const copy = res.clone();
              cache.put(req, copy).catch(() => {});
            }
            return res;
          });
        })
      )
    );
    return;
  }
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

  // 内容哈希入口打包产物不可变：优先命中缓存 0 RTT 秒开，未命中拉网落盘
  if (HASHED_DIST_RE.test(url.pathname)) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE).then((cache) => cache.put(req, copy));
          }
          return res;
        });
      })
    );
    return;
  }

  // 按需懒加载模块（未带哈希）采用网络优先 + 离线缓存回退（目标 #745：确保部署更新在首次访问立即生效）
  if (ON_DEMAND_LESSON_MODULES.has(url.pathname)) {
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

  // 非 JS 静态资源（SVG/manifest）走运行时缓存（stale-while-revalidate）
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
