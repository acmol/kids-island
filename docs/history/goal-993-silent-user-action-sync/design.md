# 目标 #993 设计文档：启蒙岛日常用户操作事件静默同步与免强制播报

## 一、背景与用户原始诉求
孩子在小小AI启蒙岛开启语音通话游玩时，日常操作（选课、切关、打开/关闭抽屉、点击游戏选项、答题、重玩、回首页等）此前未实时同步给站点助手，导致：
1. 孩子向波波提问时，波波不知道页面刚刚发生了什么，频繁先说“我先查一下页面状态”再去调 `get_stage_state`，响应迟缓、打断陪玩心流；
2. 点击 `hanzi_magic` 等模板中的「听提示」求助按钮时，通话下本地 TTS 被抑制但求助操作未实时送达波波，导致听不到提示声；
3. 同时必须守住两条红线：(a) 同步日常操作绝不能强迫波波每步都插嘴说话；(b) 关闭语音通话（`voice_active=false`）时严格遵守 `#972` 停推红线（0 外发）；(c) 必须提醒波波“用户完全看不到普通聊天窗口，要告诉用户的必须用 `[say]`、不带等于没说”，只有纯日常操作同步且无需打扰时才故意不带 `[say]` 保持沉默。

## 二、平台 `/_supai/sdk.js` 能力核查结论与跨仓 #990 衔接
- **现状核查**：
  - 同路平台 `/_supai/sdk.js` 当前稳定提供 `sdk.pushState({ notifyAgent, summary })` 与 `sdk.setStateSyncEnabled(bool)`；
  - `notifyAgent: false` 仅更新平台状态缓存（下次对话附带 diff），不主动触发新对话轮次；`notifyAgent: true` 会唤醒站点助手 Task 推理；
  - 现有旧版 SDK 尚未统一暴露“纯静默写入助手会话上下文而不强制发声”的专用原生方法（平台侧由 `#990` 补齐）。
- **启蒙岛侧双通道兼容架构**：
  1. **原生优先**：`SupaiSdkBridge.syncUserAction` 运行时自动探测 `sdk.reportUserAction` / `sdk.reportEvent` / `sdk.pushContextEvent`，一旦平台 `#990` 下发新 SDK 即零改造升级走原生通道，传入标准结构化静默载荷 `{ kind: "user_action", silent: true, allow_silence: true, force_speech: false, actions, page_state, summary }`；
  2. **标准兼容**：当前版 SDK 自动回落 `sdk.pushState({ notifyAgent: false, silent: true, eventType: "user_action", summary, actionEvent })`，同时在极简 Push 快照（`buildSdkPushSnapshot`）新增低优先级无时间戳字段 `act` / `q` / `btns`（严格 ≤200 字符 / ≤380 字节，超预算最先裁剪，100% 兼容 `#917`）。

## 三、紧凑事件结构、去噪节流与边界策略
1. **事件结构**：单条精简结构 `{ ts, action, target, lesson_id, detail }`（按需省略空字段，剥离 `cookie/token/secret/password/challenge/answer/parent_lock` 及 Bearer 凭据）；
2. **环形缓冲上限**：前端 `StateBridgeClient.recentActions` 上限 `18` 条（15–20 条规范内），后端 `StateBridge` 上限 `20` 条，并随 `/api/profiles/{pid}/bridge/sync` 实时反映在 `GET /api/agent/state`（`get_stage_state`）；接近 `<8KB` 上限时平滑裁剪较早条目，绝不触发 422；
3. **去噪与防抖合并**：
   - 沙箱 iframe 点击捕获（懒加载 `frontend/js/stage-bootstrap.js` `bridgeBootstrap`）：仅监听交互控件（`button/[role=button]/[data-testid]/a`），120ms 最小间隔，零侵入覆盖全部 20+ 模板与 AI 现场 HTML 游戏；
   - 本地 `pushAction`：300ms 内连续相同 `(action, target)` 原地合并递增 `repeat`；
   - SDK 外发 `syncUserAction`：350ms 防抖合批（最多合 6 条）+ 600ms 语义签名去重，摘要明确标注 `【操作同步·静默可不说】`，严禁强制播报催促；
4. **「听提示 / 读一遍」求助分流**：
   - 仅当孩子显式点击求助类按钮（匹配 `HELP_HINT_BTN_RE`：`听提示 / 帮帮我 / 求提示 / btn-guide-hear / btn-.*hear`，及点击后 500ms 内触发的 `stage.demo_speak`）且 `voice_active=true` 时，才通过 `notifyMajorEvent(eventKind="user_help_hint", wakeAgent=true, allowSilence=false)` 将脱敏后的当前题目提示文本直推给通话中的波波，让波波顺势 `[say]` 念出；普通模板自动/点选播报绝不误触发 `notifyAgent: true`；
5. **关麦红线（`#972`）与隐私脱敏**：
   - `voice_active=false` 时前端 `_canOutboundToAgent()` 拦死所有 SDK 外发、挂断瞬间清空防抖队列，后端 `TongluSiteProvider` 严格 0 次 HTTP 调用站点助手；本地与后端 `get_stage_state` 照常记录轨迹，重新开启通话时自动补发 `voice_call_on` 同步；
   - 家长锁/家长看板统一脱敏为 `parent_private` 且省略 `act/q/btns/page_context`；盲听模式自动屏蔽命中禁词防泄题；
6. **首屏预算守卫（`#949 V9` / `#737` 160 KB 弱网首屏）**：
   - 新增页面上下文提取、脱敏过滤、摘要拼接、批处理投递及沙箱 iframe 内嵌引导脚本分别下沉至按需懒加载模块 `frontend/js/action-sync.js`、`frontend/js/sdk-context.js` 与 `frontend/js/stage-bootstrap.js`，首屏静态壳 `shell_wire=149.6 KB`（远低于 `154 KB` 硬上限），1 Mbps 首屏总传输稳守 `< 160 KB` 预算内。

## 四、给同路主平台（`acmol/supai` `#990`）的底座衔接建议
1. 在 `/_supai/sdk.js` 实例上暴露原生 `reportUserAction(payload)`（或 `reportEvent(payload)`）并识别 `silent: true / allow_silence: true / force_speech: false`，支持将静默操作流写入站点助手上下文缓冲区而不强制触发语音播报；
2. 对 `pushState({ notifyAgent: false, eventType: "user_action", summary, actionEvent })` 在服务端保留最近操作摘要，确保即使用户紧接着开口发问也能直接将最新操作轨迹与页面上下文附带进本轮推理，彻底消除“先调 `get_stage_state`”的往返延迟。
