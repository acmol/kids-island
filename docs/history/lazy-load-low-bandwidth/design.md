# 目标 #737 设计文档：启蒙岛弱网（1 Mbps）首屏分层懒加载与缓存守卫

## 1. 背景与问题诊断

在 1 Mbps（125 KB/s）弱网且常开实时语音通话的家庭场景下，对基线版本（`7cdb1c9`）执行空缓存 Playwright 1 Mbps 抓包审计，发现首屏加载存在 5 类核心瓶颈：

1. **全量未压缩中文字体强拉（1,515 KB，占首屏 80.5%）**：`frontend/fonts/ZCOOLKuaiLe-Regular.ttf` 含 7,053 个全量字形，首页实际仅需 ~210 字，1 Mbps 下加载需 **15.9 秒**；且模板内嵌与 `stage.js` 每次进入课件还会再次拉取/转码 2 MB Base64 data URI。
2. **全站缺少响应压缩（Gzip）**：HTML/CSS/JS/SVG/JSON/课程模板全部明文传输，仅非字体首屏外壳就达 343 KB（Gzip 后仅 ~95 KB），单套课件模板（如 `block_maze.html` 153 KB）无压缩直接下发。
3. **首屏提前加载非首屏/课件级模块与完整目录**：
   - `frontend/app.js` 静态 `import` 了仅用于 `speak_quest` 关卡的 `speak-voice-router.js`（28 KB）和仅用于游戏的 `game-finish-bridge.js`（19 KB）；
   - `boot()` 首屏强拉完整 `/api/courses/{pack_id}/catalog`（14.5~34.6 KB）与 `/progress`；
   - `frontend/sw.js` 在 `install` 期预缓存 `icon-512.png`（49 KB）、`icon-192.png`（17 KB）及课件模块，在首屏刚落地时抢占 1 Mbps 语音带宽。
4. **回切已进入课件未命中缓存**：`frontend/js/stage.js` 使用 `cache: "no-store"` 拉取 `/templates/*.html`，且后端静态目录未配置 `Cache-Control`，回切同一课件重复下载全部模板字节。
5. **目录接口缺少摘要模式与 ETag 条件缓存**。

## 2. 分层加载架构设计

严格区分 **“站点基本素材（允许首屏提前加载）”** 与 **“课程课件素材（严禁首屏提前加载，必须单课件按需懒加载）”**：

### 2.1 站点基本素材层（首屏预载，压缩 + 缓存）
- **首页外壳**：`/`（`no-cache` + Gzip）、`/styles.css`（`max-age=300` + Gzip）、`/assets/companion-valley.svg`（`max-age=300` + Gzip）、核心外壳 JS（仅保留外壳必需模块，Gzip 压缩）。
- **核心字体分片**：通过 `tools/build_fonts.py` 将 `ZCOOLKuaiLe-Regular.ttf` 拆为 12 个 `unicode-range` WOFF2 分片：
  - `kids-shell.woff2`（213 字形，**26.9 KB**，独占 `0x00..0x7F` + 首页可见中文）：首屏唯一预载字体，配合 `Cache-Control: public, max-age=31536000, immutable`；
  - `kids-ui.woff2`（65.7 KB）：抽屉/面板次级 UI 汉字，打开抽屉时按需触发；
  - `kids-cjk-01..10.woff2`：原字体其余全部字形（合计 100% 覆盖 7,053 字形），仅当渲染对应汉字时由浏览器按 `unicode-range` 自动按需加载；
  - 原 `/fonts/ZCOOLKuaiLe-Regular.ttf` 保留兼容既有路径，但 CSS 与全部模板不再首屏引用。
- **极简启动数据**：`boot()` 并行拉取 `/api/courses`（新增轻量 `outfits` 摘要）与 `/api/profiles`，立即完成头部/星星/换装解锁与伙伴态渲染；不提前拉取完整课程目录与进度。

### 2.2 课程课件素材层（严禁首屏加载，单课件按需懒加载 + 缓存）
- **课程目录按需懒加载**：点击「选课」或切换课程包时才按需请求 `/api/courses/{pack_id}/catalog`（支持 `?view=summary` 极简模式、按用户隔离的 SHA-256 `ETag` + `304 Not Modified`、及前端 `catalogCache` 内存缓存）。
- **玩法专用 JS 模块动态 `import()`**：
  - `speak-voice-router.js`：仅进入 `speak_quest` 关卡时动态加载；未加载前 `publicState().voiceRoute` 返回兼容默认空闲态快照；
  - `game-finish-bridge.js`：仅进入 `template`/`html` 关卡或收到游戏协议 `postMessage` 时动态加载。
- **模板与媒体单关按需加载 + 双层缓存**：
  - `StageManager` 移除 `cache: "no-store"`，改用 `templateHtmlCache` 内存缓存 + `cache: "default"`；回切已进入课件 **0 次网络请求**；
  - `StageManager` 沙箱 `srcdoc` 仅复用一次内存缓存的 27 KB `kids-shell.woff2` data URI，并清理模板内残留远程 TTF `@font-face`，彻底消除切关拉 1.5 MB TTF 与 OPTIONS 预检；
  - `audio.js` 改 `audio.preload = "none"`，音视频/绘本 SVG 仅在进入对应课件时按需加载。
- **Service Worker 严禁全量预缓存课件**：`sw.js` 升级至 `kids-island-shell-v11`，`SHELL` 移除大图标与课件模块；`ON_DEMAND_LESSON_MODULES` 仅在首次按需访问后做运行时缓存；`/templates/`、`/courses/`、`/media/` 由 HTTP `Cache-Control` + 前端内存缓存接管，绝不做 `install` 期预载或后台静默 prefetch。

### 2.3 后端 SSE 安全 Gzip 压缩与分级缓存
- 新增 `_SafeGZipMiddleware(minimum_size=500, compresslevel=6)`：文本/JSON/HTML/CSS/JS/SVG 自动 Gzip 压缩；显式跳过 `/stage/stream`（确保 SSE 零缓冲）与已压缩二进制后缀（`.woff2`/`.png`/`.mp4`/`.webm` 等）。
- 分级缓存策略：
  - `/`, `/index.html`, `/sw.js`, `/manifest.webmanifest`: `no-cache`
  - `/fonts/*.woff2`: `public, max-age=31536000, immutable` + `Access-Control-Allow-Origin: *`
  - `/js/*`, `/app.js`, `/styles.css`, `/assets/*`: `public, max-age=300`
  - `/templates/*`: `public, max-age=3600` + `ETag`
  - `/courses/*`, `/media/*`: `public, max-age=86400` + `ETag`（保留 `.json` 404 防护不变）

## 3. 可观测与诊断指标
- 前端 `window.__kidsIsland.getState().lazyLoad` 暴露：`catalogLoaded`、`catalogFetchCount`、`catalogCacheHits`、`templateFetchCount`、`templateCacheHits`、`cachedTemplates`、`loadedModules`、`shellFontEmbedded`，便于 E2E 预算守卫与线上核查。
