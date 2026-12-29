# 目标 #1033 设计说明：关麦冷启动顶栏一致显示「已关麦」与通关配饰 Toast 顶部避让

## 背景与根因
1. **问题 1（关麦冷启动顶栏误显「准备中」）**：
   - 溯源：`d818aeff`（PR #56）在 `VoiceCallClient.init()` 新增 `__kidsSupaiSdkVoiceOwned` 分支直接传 `requestedEnabled: !sdkState.voiceExplicitOff`；上游 `1743d565` 将 `SupaiSdkBridge.state.voiceExplicitOff` 构造初值硬编码为 `false`，且 `ec09e5ae` 在 `init()` 计算出 `userClosedNow` 后未写回 `voiceExplicitOff`。当用户本端已显式关麦（`call-enabled="0"`、`vcall-disabled="1"`）冷启动且 SDK 未主动回调 `explicitOff: true` 时，`mapSdkVoiceStateToCallState()` 落入 `standby`（「准备中」）。
   - 修复：
     - `frontend/js/supai-sdk-bridge.js`：构造期由 `isUserExplicitOffPref()` 初始化 `_sessionExplicitOff` 与 `voiceExplicitOff`；`init()` 判定 `userClosedNow && !this.state.voiceActive` 时同步置 `voiceExplicitOff = true`。
     - `frontend/js/voice-call-client.js`：`init()` / `connect()` / `delegated_to_sdk` 以持久化显式偏好 `readPreference() && !sdkState.voiceExplicitOff` 传入 `requestedEnabled`（避免误用易被 `waking`/`standby` 覆写的运行时 `this.enabled`）。
     - `frontend/app.js`：`onVoiceState` / `onStatusChange` / `onLateRecovered` 综合本端 `isLocalExplicitVoiceOffPref()` 保护关麦态不被未同步回调冲回 `standby`。
2. **问题 2（3 星通关解锁配饰 Toast 遮挡三选一中卡）**：
   - 溯源：`9580aeb0`（PR #85）将 `.toast` 移至底部 `bottom: max(84px, ...)` 并仅对 `body.parent-open .toast` 写了顶部避让，遗漏 `0a619821`（PR #78）的底部 `#quest-next-banner` 三选一面板。
   - 修复：利用 `index.html` 中 `#quest-next-banner` 与 `#toast` 的兄弟 DOM 结构，在 `frontend/styles.css` 新增 `body:not(.parent-open) #quest-next-banner:not([hidden]) ~ .toast` 规则（桌面 `top: max(74px, calc(env(safe-area-inset-top) + 70px))`、手机 `@media (max-width: 640px)` `top: max(66px, calc(env(safe-area-inset-top) + 64px))`，均置 `bottom: auto`），确保与 `.stage-top`、`#quest-next-banner` 及全部 3 张推荐卡/按钮零重叠，关闭面板后自动恢复底部定位。
