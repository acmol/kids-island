# 游戏结束主动通知常驻站点助手与 HTML 小游戏 `postMessage` 协议设计（#713）

## 1. 背景与用户原话
- 用户原话 1：「这种小熊游戏我玩结束之后，你最好能得到一个通知吧，每个游戏玩结束的时候。」
- 用户原话 2：「我觉得当前你这个设计也行，就用户只有说话的时候，告诉你，需要你的时候再再叫你，除非一些重要事件。就比如说通关了，那么切你切给你是吧？有些重要事件必须要你响应的事件，那时候推给你。其他的时候呢，只有用户需要你的时候，会把状态推给你。这个好像这个设计也合理，当前这个设计。」
- 用户原话 3：「我觉得这你刚才那个方向是可以的，那个方向的好处在于说也不是说，不然话如果每个事件都推，那么主，那你的这个流流量消耗太大了，这个模型的消耗太大了，对吧？所以还是要精简的这个事件。那个，但是呢，有些重要的，必须要你响应的一些事件，还是要推过去的。」

## 2. 现状问题
1. 启蒙岛全部内置游戏模板（`block_maze`、`classify_lab`、`count_bond`、`flash_card`、`pattern_strip`、`speak_quest`、`story_theater`、`stage_count`、`sample_tap` 及课程内置 HTML `island-hanzi`/`island-hanzi-2`）通关时都会经 `postMessage` 发送 `lesson.result` 给宿主 `frontend/app.js`，但 `submitLessonResult` 只上报后端 `/api/profiles/{pid}/lesson-result`，**从未调用 `#699` 接入的 `SupaiSdkBridge.pushState({ notifyAgent: true, summary })`**。
2. AI 通过 `stage_command`（`stage_kind=html`）现场生成的沙箱小游戏（如「小熊森林数数」）缺乏统一的 `iframe -> host` `postMessage` 上报协议，宿主缺少安全校验、防刷限流与状态转发，且站点助手系统提示词（`site.json` / `backend/app/tonglu.py`）未告知 AI 如何在编写 HTML 小游戏时上报结束事件。

## 3. 核心架构与实现决策
1. **统一通知器 `frontend/js/game-finish-bridge.js`**：
   - 汇聚内置游戏（`submitLessonResult`）与 AI 现场 HTML 小游戏（`kids-island:game_finished`）两条路径，统一经 `SupaiSdkBridge.pushState({ notifyAgent: true, summary })`（即线上 `/_supai/sdk.js` 的 `POST /_supai/agent/state`，`notify_agent: true` + `event_summary` + 最新 `<8KB` `state` 快照）送达常驻站点助手。
   - **严格克制推送**：仅整局结束/通关发 1 条极简结构化摘要（≤240 字）+ 快照字段 `last_game_finish`；`game_progress` 仅限流静默写入本地状态快照，永不触发 `notifyAgent: true`。
2. **安全 `postMessage` 协议（`protocol: "kids-island-game"`, `version: 1`）**：
   - 强制校验 `event.source === activeIframe.contentWindow`（防主窗/异源/旧 iframe 伪造）；
   - 校验消息体积 ≤ 4096 字节、协议名、版本号、可选每舞台随机 `stageNonce`；
   - 白名单字段裁剪与敏感信息脱敏（剥离 `cookie`/`token`/`parent_token`/`Bearer`）；
   - 同局幂等去重（共享 `stageToken` + `run_id`，即使同时触发 `lesson.result` 和 `game_finished` 也只发 1 次）+ 1200ms 冷却防刷 + 单舞台上限（20 次）。
3. **沙箱零门槛辅助 API `window.KidsGame`**：
   - 在 `frontend/js/stage.js` 的 `bridgeBootstrap` 为所有沙箱 iframe 注入 `window.KidsGame.finish(data)` 与 `window.KidsGame.progress(data)`，自动附带 `stageNonce` 并内置同局防重复，同时 100% 兼容原生 `window.parent.postMessage`。
4. **角色设定与文档同步**：
   - 同步写入 `site.json`（`agent.system_prompt`、`site_agent.system_prompt`）、`backend/app/tonglu.py`（`SITE_AGENT_SYSTEM_PROMPT`）和 `docs/architecture.md` §3.3。
   - `frontend/sw.js` 缓存清单纳入 `/js/game-finish-bridge.js` 并升级至 `kids-island-shell-v8`。

## 4. 诊断与可观测性
- 所有拒绝、去重、限流与发射均输出脱敏 `[kids-island][game-finish]` 控制台日志，并在 `window.__kidsIsland.getState().gameFinish` 与 `window.__kidsIsland.getState().supaiSdk` 暴露完整计数器（`notifiedCount`、`sdkDeliveredCount`、`dedupedCount`、`rejectedCount`、`throttledCount`、`lastRejectReason`、`lastFinish`、`history`）。
