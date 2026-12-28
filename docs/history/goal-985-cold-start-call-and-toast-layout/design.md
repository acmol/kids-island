# 目标 #985 设计记录：修复启蒙岛 v68 活体巡检 2 项前端边界缺陷

## 1. 背景与来源
- 目标 `#983`（2026-12-28 晚间小小AI启蒙岛 v68 活体巡检，Task `#2889` 报告 `tecbxhay6n5kkru46esevmuqsosxmg3j` + Task `#2891` 独立验收通过）在正式永久站 `https://kids-island.tonglu.ai/` 捕获了 2 项启蒙岛前端边界缺陷：
  1. **P1-1（中高·冷启动单击 `#btn-call` 竞态）**：进页约 2.5s 内（`sdkStatus="loading"`）从「已关麦」单击 `#btn-call` 一次后按钮落回 `standby`（「准备中」）并停滞 >12s，需点第 2 次才连上。
  2. **P2-2（低·双视口视觉遮挡）**：① 手机竖屏（390×844）家长看板保存偏好时顶部 `#toast` 骑跨 `.parent-sheet` 圆角顶边被半遮；② 双视口首页进入 `slow_connect` 过渡态时提示条（`#toast`）压盖波波头顶气泡（`.companion-hint`）。
- 遵循属主 2026-12-27 明确授权，常规交互与视觉细节由执行 Agent 按最佳实践拍板留痕；严守核心约束 §8（手机端不新增常驻占空行）、不弱化既有 `#979/#980` 护栏二期与 14 模板覆盖门禁、守住 `#949` 首屏 154KB 静态外壳预算红线。

## 2. 修复设计决策

### 2.1 P1-1：冷启动 `sdkStatus="loading"` 期间单击 `#btn-call` 意图队列与防重入复位
- **根因**：
  1. `frontend/js/supai-sdk-bridge.js` 仅在 `_runInit()` 末尾才赋值 `window.__kidsSupaiSdk = this`，导致 `loading` 期 `window.__kidsSupaiSdk` 为 `undefined`，`VoiceCallClient.setEnabled(true)` 跳过 `await window.__kidsSupaiSdk.init()`，误入 `connect()` → 返回 `sdk_required` → 强落回 `standby`；
  2. 缺少初始化期间用户通话意图标志 `pendingVoiceStart`，即使桥已挂载，`sdk.init()` 期间回调的 `onVoiceState({ state: "off" })` 也会覆盖按钮态且不自动补发建连；
  3. 取消与失败边界：若初始化期间用户再次点击取消，SDK 随后发出的 `onVoiceState({ state: "off", explicitOff: false })` 会覆写 `voiceExplicitOff`；若 `sdk.init()` 失败，紧随其后的 `startAssistantWarmup() -> voiceCall.init()` 会因 `enabled===false` 将 `error` 覆写回 `disabled`。
- **修复方案**：
  - `frontend/js/supai-sdk-bridge.js`：
    - 构造函数立即挂载 `window.__kidsSupaiSdk = this`，新增 `state.pendingVoiceStart`、`_pendingVoiceEpoch`、`_voiceOpEpoch`、`_autoStartPromise` 及 `requestVoiceStartPending()` / `cancelPendingVoiceStart(reason)` 方法，并在关键节点输出可检索诊断日志（`[kids-island][voice-diag] pending_voice_start_*`）；
    - `onVoiceState` 在 `pendingVoiceStart && stateName === "off"` 时不将 `voiceExplicitOff` 置真，在用户已显式关麦（`this.state.voiceExplicitOff || isUserExplicitOffPref()`）且 `stateName === "off"` 时保真 `voiceExplicitOff = true`；
    - `_runInit()` 成功且 `ownsVoice && pendingVoiceStart && !voiceExplicitOff` 时原子消费标志并自动补发 1 次 `setVoiceEnabled(true)`（由 `_autoStartPromise` 协调防并发双发）；
    - `_runInit()` 异常/不可用/超时/403/401 及 `destroy()` 均强制清除 `pendingVoiceStart`，失败时回传错误态避免卡死；`setVoiceEnabled(true)` 通过 `_voiceOpEpoch` 防止中途取消后异步 `startVoice` 返回误绿灯。
  - `frontend/js/voice-call-client.js`：
    - `mapSdkVoiceStateToCallState()` 对 `s.pendingVoiceStart && !explicitOff` 返回 `connecting`（「正在叫醒小助手…」），杜绝闪退回 `standby`；
    - `setEnabled(next)` 引入单调序号 `reqSeq = ++this._seq`：开启且 `!voiceOwned` 时立即登记 `requestVoiceStartPending()`、呈现 `connecting` 并等待 `supaiSdk.init()` 及 `_autoStartPromise`；若等待期间被取消直接早退；若 `init()` 失败（error/not_approved/auth_expired/timeout/needs_consent）明确复位而非卡死；关闭时立即调用 `cancelPendingVoiceStart()` 并同步双键；
    - `init()` 保留既有 `error / denied / slow_connect / connected` 终态，不再被后到的预热 `voiceCall.init()` 覆写回 `disabled`。
  - `frontend/app.js`：`#btn-call` 点击处理器增加单调点击序号 `callClickSeq`，防止旧异步点击返回后覆写新一次点击的双键状态与提示。

### 2.2 P2-2：家长看板 `#toast` 安全区定位与慢连提示条避让波波气泡
- **常规 `.toast`（含 `slow_connect` 过渡提示条）**：
  - 由原 `top: 62px`（直接与桌面 `y=79..114`、手机 `y=70..101` 的 `.companion-hint` 波波气泡重叠 4237 / 5320 px²）调整至底部字幕轨上方安全区：`top: auto; bottom: max(84px, calc(env(safe-area-inset-bottom) + 78px))`（手机 `<=640px` 为 `bottom: max(74px, calc(env(safe-area-inset-bottom) + 70px))`），与顶栏 `.stage-top`、波波头顶气泡 `.companion-hint` 及底部 `#subtitle-rail` 全部几何零重叠，且增加清晰描边（`border: 2px solid #ecd09c`），保持 `pointer-events: none` 与 `overflowX = 0`。
- **家长看板开启态（`body.parent-open .toast`）**：
  - 宽屏（`>960px`）：置于右侧家长抽屉之外的左侧模糊安全区顶中（`top: max(16px, env(safe-area-inset-top)); left: calc((100vw - min(88vw, 620px)) / 2); max-width: min(44vw, calc(100vw - min(88vw, 620px) - 28px), 440px)`），确保与 `.parent-sheet` 零骑跨、零重叠；
  - 窄屏（`<=960px` 与手机 `390×844`）：置于 `.sheet-head` 下方的家长层顶部可见安全区内（`top: calc(max(10px, env(safe-area-inset-top)) + 96px); left: 50%; max-width: min(calc(88vw - 24px), 340px); border-color: #e6a855`），100% 落于 `.parent-sheet` 圆角顶边（`y=10px`）与标题栏（`b=104px`）之下，彻底消除顶边裁切半遮，且与「已保存并生效」（`y>=160px`）几何零重叠；
  - 入场动效 `@keyframes toastIn` 改为温和向上回正（`translate(-50%, 4px) -> translate(-50%, 0)`），避免入场瞬间向上越出安全顶边。
