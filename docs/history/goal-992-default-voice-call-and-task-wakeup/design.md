# 目标 #992 设计记录：恢复启蒙岛首页语音通话默认开启与进站默认唤醒常驻 Task

## 1. 用户原话与背景（最高权威）
1. 「我理解这个应该 默认是开启通话吧？跟主控说一声吧。开启通话应该是默认的。」（Task 2100 转达，2026-12-29 00:12）
2. 「对，以及说那个启动这个站点的时候，我觉得嗯应该要，嗯，那个就是默认就要把这个 task 给唤醒起来，如果没唤醒起来的话。是要 有一些提示的，就是至少是说。 让用户知道正在唤醒中，对吧？然后那个嗯就是是不可用状态，比如说那个至少通话是不可用状态，或者就直接如果它比较快的话，启动比较快的话，是不是就直接应该等到 task 好了？ 这个页面才能打开。」（Task 2100 补充转达，2026-12-29 00:18）
3. 「对，或者是说就是那个 task 还没好的时候，是要有一些那个语音提示的，说站点正在启动中。 否则老是说话说半天没反应也很很难受。」（Task 2100 补充转达，2026-12-29 00:18）

## 2. 现状与历史 Commit 溯源
- `site.json` 中 `agent.voice_default_on` 自 `1743d56`（PR #13，2026-12-19）起始终为 `true`。
- 实际打开启蒙岛首页默认未开启通话的四重叠加根因：
  1. **`SupaiSdkBridge._runInit()` 默认不自动补发建连（`1743d56` → `9580aeb`）**：`frontend/js/supai-sdk-bridge.js` 原仅在 `pendingVoiceStart === true`（用户手动点过 `#btn-call`）时调用 `setVoiceEnabled(true)`；而 `VoiceCallClient.init()` 见 `window.__kidsSupaiSdkVoiceOwned` 直接返回。
  2. **平台服务端 `voice_enabled_pref=false` 与 `supai:site_voice_off` 污染**：历史会话或活体巡检（如 `#975`/`#983`）调用 `sdk.stopVoice()` 会把服务端 `SiteAgentBinding.voice_enabled_pref` 置为 `false` 并写入平台本地键，导致后续新会话被平台 `site-sdk.js` 判为 `explicitOff: true`（`detail: "user_disabled"`）拒绝自动启动。
  3. **浏览器手势拦截态 `needs_gesture` / `awaiting_gesture` 未被启蒙岛映射**：`voice-call-client.js:mapSdkVoiceStateToCallState()` 未识别该态，直接落入 `standby`（按钮灰显「准备中」）。
  4. **冷启动唤醒缺少短等待直达、通话不可用保护与本地语音提示**：`boot()` 此前未并行提前唤醒常驻 Task，也未消费 `POST /_supai/agent/session` 的 `task_state` / `woken` 字段，且未在慢唤醒期间置 `#btn-call` 不可用或用本地语音播报「站点正在启动中」。

## 3. 核心改造与决策留痕（按属主 2026-12-27 项目自治授权拍板）
1. **默认开启语音通话与服务端残留自愈（`frontend/js/supai-sdk-bridge.js`）**：
   - 本地未显式关麦（`!isUserExplicitOffPref()`）且未在当次会话关麦时，清理陈旧平台 `supai:site_voice_off:<origin>` 键；`sdk.init()` 完成后若尚未活跃且非错误态，自动通过 `setVoiceEnabled(true, { auto: !pendingStart })`（传 SDK `{ explicit: false }` 防无手势软拦截误报红错）发起语音建连；若服务端曾残留 `voice_enabled_pref === false`（且 `detail` 为空或 `"user_disabled"`），同步 `POST /_supai/agent/voice-pref { voice_enabled: true }` 自愈。
   - 新增 `_armGestureResume` / `_disarmGestureResume`：遇 `needs_gesture` / `awaiting_gesture` 或自动建连软手势拦截时进入 `awaiting_gesture`（「轻触开麦」），自动绑定页面首次 `pointerdown`/`keydown` 无感续连（点击 `#btn-call` 交由按钮处理器避免重入）；无麦设备（`NotFoundError`）或策略拒权则优雅降级不卡死舞台。
2. **进站即唤醒 Task、短等待直达、通话不可用保护与本地语音提示（`frontend/app.js` / `voice-call-client.js` / `assistant-status.js` / `styles.css`）**：
   - `boot()` 启动即并行发起 `supaiSdk.init()`，并消费 `task_state` / `woken`（非活跃态如 `stop/starting/creating/pending/queued/waking` 标为 `taskWaking: true` 并轻量轮询直至就绪或超时复位）。
   - **短等待窗口（默认 `950ms`，可由 `window.__kidsBootWakeWaitMs` 配置，兼顾 `#864` `< 1.8s` 与 `#863` `< 2.2s` 非阻塞契约）**：热态快速就绪直接以已唤醒+默认开启通话状态打开主舞台（0 多余启动语音）；超过短等待窗口则立即解除 `#boot-overlay` 允许先选课游玩，同时保持 `#btn-call` 为 `waking` 不可用保护态（`aria-disabled="true"` / `data-call-unavailable="true"` / 文案「唤醒中」，防误点触发建连），并立即用前端本地语音播报 1 次「站点正在启动中，波波正在醒来，请稍等一下哦！」（绝不依赖未就绪的 Agent；若被浏览器无手势拦截则在首次轻触或点击置灰 `#btn-call` 时立刻补播；通话就绪瞬间 `interruptLocalSpeech("voice_call_woke")` 严守 `#821` 单音频仲裁零叠音）。
3. **严守 `#972` 与既有守卫**：
   - 主动点击 `#btn-call` 关麦时立刻清零 `taskWaking`/`pendingVoiceStart`/`gestureResume` 并彻底停止外发站点助手消息、切回本地自动语音；保持 `localStorage` 双键（`E7`）、V1~V17、`E7~E10`、154KB 首屏预算全绿，并递增 `frontend/sw.js` 缓存至 `kids-island-shell-v25`。
