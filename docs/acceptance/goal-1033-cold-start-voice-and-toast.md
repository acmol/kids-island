# 目标 #1033 验收文档：关麦冷启动顶栏误显「准备中」与通关解锁配饰 Toast 遮挡三选一中卡修复

- **关联目标**：#1033（问题来源：#1032 2026-12-30 早间 v84 `ca90e888` 正式站活体巡检）
- **修复范围**：
  1. `frontend/js/supai-sdk-bridge.js`：构造期从 `isUserExplicitOffPref()` 初始化 `voiceExplicitOff` 与 `_sessionExplicitOff`；`init()` 检测到 `userClosedNow && !this.state.voiceActive` 时立即同步写回 `this.state.voiceExplicitOff = true`。
  2. `frontend/js/voice-call-client.js`：`init()` / `connect()` / `delegated_to_sdk` 在 `window.__kidsSupaiSdkVoiceOwned` 分支以 `readPreference() && !sdkState.voiceExplicitOff` 传入 `requestedEnabled`。
  3. `frontend/app.js`：`onVoiceState` / `onStatusChange` / `onLateRecovered` 综合本端 `isLocalExplicitVoiceOffPref()` 保护关麦态不被未同步的 `explicitOff: false` 覆写为 `standby`。
  4. `frontend/styles.css`：新增 `body:not(.parent-open) #quest-next-banner:not([hidden]) ~ .toast` 桌面与 `@media (max-width: 640px)` 顶部安全区避让定位（`top: max(74px, ...)` / `max(66px, ...)`，`bottom: auto`），确保 `#quest-next-banner` 可见时 `.toast` 与全部 3 张推荐卡零重叠。
  5. `frontend/dist/*`、`frontend/index.html`、`frontend/sw.js`：通过 `python tools/build_frontend.py` 同步最新哈希打包产物。

## 验收用例与门禁
1. **后端/静态单测**：`python -m pytest backend/tests/test_goal1033_cold_start_voice_and_toast.py -v`
2. **双视口 Playwright E2E**：`python -m pytest frontend_tests/test_goal1033_cold_start_voice_and_toast_e2e.py -v`
   - iPad `1024×768` + 手机 `390×844` 显式关麦冷启动/刷新/进关卡：顶栏 `#btn-call[data-call-status="disabled"]`、`#call-label === "已关麦"`、`voice.mode === "user_off"`，点击可一键恢复 `connected`；默认开麦零回归。
   - iPad `1024×768` + 手机 `390×844` 3 星通关 `island-tpl-flash` 解锁配饰：`#toast` 位于 `.stage-top` 下方安全区，与 `#quest-next-banner` 及全部 3 张推荐卡和按钮 bounding box 交集面积严格为 `0`；关闭三选一面板后恢复底部定位。
3. **全仓防复发门禁**：`build_frontend.py --check`、`build_templates.py --check`、`build_site_zip.py` + `verify_site_release.py`、E1~E10 / V1~V26 静态护栏及全量 CI 全绿。
4. **正式站上线与隔离活体复核**：合入 `master` 并等 GHCR 镜像构建后，发布至 `https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`），使用 `tools/probe_session_guard.py` 隔离会话双视口活体复核并确认 `profiles_unchanged: true`。
