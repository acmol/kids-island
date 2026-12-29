# 目标 #1012 设计文档：首屏并发 POST /api/tts 延迟触发与 15 模块 ESM 打包哈希长缓存

## 1. 问题来源与根因（衍生自目标 #1009）
1. **首屏 `onPageFinished` 前并发 3 笔 738 KB `POST /api/tts`**：
   - `boot()` 在 `window.load` 尚未触发前即执行 `restoreStageState()` 与 `announceSiteStartingOnce()`；
   - 在 Android WebView（无 `window.speechSynthesis` 或 `voices.length === 0`）下，自动播报直接懒加载 `platform-tts.js` 并立即 `POST /api/tts` 下载 200~336 KB 未压缩 WAV；
   - `announceSiteStartingOnce` 内 140ms 检测定时器未豁免 `platform-tts` 请求中态，且前端缺少首屏门控、单飞行并发控制与同文本内存缓存，导致 1 Mbps 出口被占满近 6 秒，拖垮 `onPageFinished` 至 `5928ms`。
2. **首屏 15 文件未打包 ESM 串行瀑布 + `max-age=300`**：
   - `index.html` → `/app.js` → 11 个静态 `import` 子模块 + `/styles.css` 在 Android WebView 单线程 `shouldInterceptRequest` 下形成十余次串行往返，且 `_FrontendStatic` 仅返回 `max-age=300`（5 分钟）。

## 2. 改造架构
1. **首屏自动 `POST /api/tts` 延迟门控 + 单飞行队列 + 有界内存 Blob LRU 缓存**：
   - `frontend/js/audio.js`：`SubtitleTrack` 增加 `document.readyState !== "complete"` 门控（`_schedulePlatformTtsAfterLoad`），将非用户主动（`!userInitiated`）的平台网络 TTS 延后至 `window.load + 120ms`（含 6s 超时兜底与单槽最新覆盖，且通话就绪或中断时自动取消）；用户主动手势（`userInitiated: true`）立即放行不延迟；
   - `frontend/app.js`：`announceSiteStartingOnce` 透传 `userInitiated: !!fromGesture`，140ms 定时检查豁免 `platform-tts` / `platform-tts-deferred` 状态；
   - `frontend/js/platform-tts.js`：实现全局单飞行（`max in-flight <= 1`）+ 同 `(endpoint, lang, format, text)` 在途复用与有界内存 Blob LRU 缓存（上限 16 条 / 4 MB），暴露 `platformTtsDeferredForLoad`、`platformTtsDeduped`、`platformTtsCacheHits`、`platformTtsMaxInFlight` 诊断指标。
2. **零 Node 依赖纯 Python 入口 ESM 打包器与 `immutable` 长缓存**：
   - `tools/build_frontend.py`：递归拓扑解析 `frontend/app.js` 顶层 12 个必载 ESM 模块，按作用域隔离 IIFE 工厂打包为 `frontend/dist/app.<sha256前10位>.js`，重写所有相对动态 `import()` 为 `"/js/..."`（15 个按需懒加载模块继续按需加载、0 回流），生成 `frontend/dist/styles.<hash10>.css` 与 `frontend/dist/manifest.json`，并自动同步 `frontend/index.html` 与 `frontend/sw.js`（`kids-island-shell-v26`，对 `/dist/*.<hash>.(js|css)` 走 cache-first）；
   - `backend/app/main.py`：`_FrontendStatic` 对匹配 `^dist/[a-zA-Z0-9_-]+\.[0-9a-f]{8,16}\.(?:js|css)$` 的资源返回 `Cache-Control: public, max-age=31536000, immutable`；入口 `index.html` / `sw.js` / `manifest.webmanifest` 保持 `no-cache`；原始源码路径 `/app.js`、`/styles.css`、`/js/*.js` 完整保留以兼容所有单测与静态守卫；
   - `.github/workflows/backend-tests.yml` 与 `.github/workflows/frontend-tests.yml` 接入 `python tools/build_frontend.py --check`。

## 3. 安全与回滚
- 严守路径穿越拦截、非哈希 `manifest.json` 不标 `immutable`、`index.html` 保持 `no-cache`；
- 回滚方式：站点层可通过 `rollback_site` 一键切回上一版本镜像；代码层回退本 PR 即可恢复原入口加载。
