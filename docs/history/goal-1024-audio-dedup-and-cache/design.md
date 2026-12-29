# 目标 #1024 设计说明：消除懒加载模块静态回流已打包模块与 `/dist/*` 缓存排查闭环

## 1. 背景与线上复现（#1023 巡检）
- **引入 commit**：`35026c3efbcd40d30f060ba71072e2b40a212e7e`（PR #95，`2026-12-29 14:30:48 +0800`）引入首屏 12 模块 ESM 打包（`/dist/app.<hash>.js`），但未阻断非打包懒加载模块对已打包入口模块的静态回流导入。
- **线上抓包复现（v83 `13084e1`，`https://kids-island.tonglu.ai/`）**：
  1. 托管站启动 `SupaiSiteSDK` 按需加载 `/js/sdk-context.js` 时，因第 6 行静态 `import { stripSayPrefix } from "./audio.js"`，导致浏览器额外网络请求已打包的 `/js/audio.js`（8.9 KB gzip）并连锁拉取 `/js/audio-arbiter.js`（4.3 KB gzip），共浪费 13.2 KB gzip 并引发双实例化；全仓扫描还同步发现 `frontend/js/secondary-panels.js:2` 静态回流导入已打包的 `./companion.js`。
  2. 对线上 `/dist/*` 二次导航 `from_cache: false` 执行三场景（`no_sw` / `with_sw_immediate` / `with_sw_ready`）CDP + W3C ResourceTiming 对照抓包实证：
     - 平台 `site_proxy` 响应头完全健康（`Cache-Control: private, max-age=31536000, immutable`、`Vary: Accept-Encoding`、`ETag`、无 `Set-Cookie`、无 `Vary: Cookie`），**并非同路平台 Bug**；
     - 无论是否启用 Service Worker，二次导航 `/dist/*` 真实网络传输量均为 **0 B**（`ResourceTiming.transferSize === 0`、`CDP loadingFinished.encodedDataLength === 0`）；
     - #1023 误判源于双重原因：(a) SW 注册绑定在 `window.load` 上且缺少 `document.readyState === "complete"` 即时注册保护，线上首屏加载完毕前二次导航走 Blink Memory Cache；(b) `test_goal1012` 及巡检沿用的 CDP 录制器漏监听 `Network.requestServedFromCache` 且误取 `max(response.encodedDataLength, loadingFinished.encodedDataLength)`，把 Memory Cache 历史体积误记为本次网络重传。

## 2. 方案设计
1. **彻底阻断懒加载静态回流（0 回流）**：
   - `frontend/js/sdk-context.js` 移除 `./audio.js` 导入，内建同口径零依赖纯函数 `_stripSayPrefix`；
   - `frontend/js/secondary-panels.js` 移除 `./companion.js` 导入，改为由 `frontend/app.js` 在 `createSecondaryPanels({ ..., BoboView })` 显式注入（与 `eyecare-rest.js` 一致）。
2. **构建期 + CI 防回流硬门禁与按需热点模块哈希长缓存**：
   - `tools/build_frontend.py` 新增 `find_lazy_backflow_to_bundled()`，在构建与 `--check` 时强检全仓所有非打包 JS 严禁静态导入任何已打包模块；
   - 为托管站高频按需模块（`js/sdk-context.js`、`js/platform-tts.js`）产出独立内容哈希长缓存副本 `/dist/sdk-context.<hash>.js`、`/dist/platform-tts.<hash>.js`（保持源文件原地兼容既有单测与 V20/E8 守卫；不打入 `app.<hash>.js`、不写入 `sw.js` `SHELL` 预缓存数组、0 字节影响首屏预算），并在 `app.<hash>.js` 中重写对应动态 `import()` 指向 `/dist/<name>.<hash>.js`，自动享受 `max-age=31536000, immutable` 与 `sw.js` `HASHED_DIST_RE` cache-first 0 RTT 命中。
3. **SW 注册防护与 E2E CDP 缓存观测修复**：
   - `frontend/app.js` `registerServiceWorker()` 增加 `document.readyState === "complete"` 立即注册分支；
   - `frontend_tests/test_goal1012_boot_tts_and_esm_bundle_e2e.py` 修复 `_attach_cdp_recorder` 监听 `Network.requestServedFromCache` 并仅对非缓存响应累加 `response.encodedDataLength`，新增托管站模拟 SDK + 换装间 + 禁用 SW Memory Cache 0 B 命中 E2E 用例。
