# 目标 #912 设计说明：12-26 活体巡检 3 项 P2 问题修复

## 1. 背景与根因
基于 2026-12-26 05:59 CST（Task #2631，巡检窗口 2026-12-25 21:45–21:58 UTC）对正式站 `https://kids-island.tonglu.ai/`（v50）的反自嗨活体巡检报告，集中修复 3 项确定性 P2 问题：

1. **P2-1：`srcdoc` 模板 iframe 加载 `/fonts/kids-shell.woff2` 字体 CORS 报错与错误 MIME**
   - 后端原因：最小容器环境 Python `mimetypes` 未注册 `.woff2`/`.woff`/`.ttf`/`.otf`，`/fonts/kids-shell.woff2` 返回 `application/octet-stream`，且未显式下发 `Cross-Origin-Resource-Policy: cross-origin` 与 `Access-Control-Allow-Methods`。
   - 前端原因：`frontend/js/stage.js` 中 `buildTemplateDocument()` 仅在 `if (fontUri)` 为真时才剥离模板中的 `@font-face{...url("/fonts/...")...}`，且 `embeddedFontUri()` 一旦冷启动单次超时（1500ms）便永久置 `fontEmbedDisabled = true`；导致 `srcdoc` 沙箱（opaque origin `'null'`）向 `/fonts/kids-shell.woff2` 发起跨域请求，在站点反代剥离 CORS 头时稳定产生控制台 CORS 报错与 `net::ERR_FAILED`。

2. **P2-2：手机 390×844 顶栏“小探险家”贴边裁切 + 冷启动早点「选课」无反馈**
   - 顶栏原因：`frontend/styles.css` `@media (max-width: 640px)` 下右侧 `.corner-actions` 占宽 256px，`.brand-copy` 被挤压至 44px，而 `.brand-kid` 硬编码 `max-width: 78px` 超过父容器宽，在 102 星三位数场景下“小探险家”（54px）越界被 `.brand` 硬裁切并紧贴右侧绿色通话按钮。
   - 早点「选课」原因：`openLessonDrawer()` 异步等待动态 `import("./js/lesson-drawer.js")` 与 `/api/courses/<pack>/catalog` 完成后才显示抽屉，期间按钮与界面无加载反馈；在 `boot()` 尚未 `ready` 时早点亦缺少排队自动展开机制。

3. **P2-3：过期会话客户端静默轮询持续触发大量 HTTP 401（24h 355 条）**
   - 根因：`api.js`、`app.js`（`pollStageEvents`、`connectSSE`、`startPlaytime`、`visibilitychange`）、`bridge.js`（`syncTimer`）、`supai-sdk-bridge.js`（含平台 SDK 内部 1200ms/15000ms 定时器）均未在收到 HTTP 401 时中止静默轮询与提示用户刷新。

## 2. 修复方案与关键取舍（对照 core-constraints）
1. **双重防线根治字体 CORS（最小权限范围）**：
   - 后端 `backend/app/main.py`：显式注册字体 MIME 类型，仅对 `/fonts/*` 静态响应下发 `Content-Type: font/woff2`、`Access-Control-Allow-Origin: *`、`Access-Control-Allow-Methods: GET, HEAD, OPTIONS`、`Cross-Origin-Resource-Policy: cross-origin`（绝不扩散至 `/api/*` 或普通 JS/HTML）。
   - 前端 `frontend/js/stage.js`：`buildTemplateDocument()` 始终剥离 `srcdoc` 内的远程 `/fonts/` `@font-face`（内联成功走 `data:font/woff2;base64,...`，拉取异常平滑回退系统圆体，零 `origin: null` 字体请求）；`embeddedFontUri()` 改为 2500ms 超时 + 15s 冷却可恢复，不再单次失败永久锁死会话。
2. **390px 顶栏紧凑排布 + 早点「选课」即时加载态与排队**：
   - `frontend/styles.css`：`@media (max-width: 640px)` 适当收紧 `.brand-island`（28px）、按钮内边距与 `.jar-count` 字号，保持全部 4 按钮 `>= 44×44px` 触控区与「选课」文字可见；`.brand-kid` 改为 `max-width: 100%; box-sizing: border-box;`，`.stage-top` 保持 `gap: 8px`，使 `.brand-copy` 宽度从 44px 提升至 ~86px，“小小AI启蒙岛”与“小探险家”均完整显示且与绿色通话按钮留足安全间距。
   - `frontend/app.js`：早于 `state.ready` 点击 `#btn-lessons` 记录 `pendingOpenLessons` 并立即给按钮旋转加载态与轻提示，待 `boot()` 就绪后自动弹出；已就绪但目录/模块未缓存时立即展示按钮 `aria-busy="true"` / “加载中” 与轻提示“正在加载课程目录…”，就绪后一次性完整展开抽屉（保持 `lessons-layer:not([hidden])` 展开即列表就绪的向后兼容契约）。
3. **统一 401 会话过期守卫（遵守 `core-constraints.md §8`）**：
   - `frontend/js/api.js`、`frontend/js/bridge.js`、`frontend/js/supai-sdk-bridge.js`、`frontend/app.js`：统一接入 `handleAuthExpired()` 与同源 `/api/` & `/_supai/` `fetch` 401 观察器；首次遇 401 即停止全部轮询/SSE/心跳/Bridge/SDK 定时器并拦截后续后台静默轮询，展示温和悬浮条 `#auth-expired-banner`（“登录已过期，点击刷新重新进入小岛” + “点我刷新”按钮）；正常 200 态保持 `hidden` 占 0px 空间，不新增手机端常驻行。
   - 同步输出结构化诊断日志 `[kids-island][auth] session_expired_401`（脱敏记录 `source`、`path`、`status`、`count`）。
   - `frontend/sw.js` 缓存版本升至 `kids-island-shell-v19`，保证发版后客户端及时刷新壳子样式与脚本。
