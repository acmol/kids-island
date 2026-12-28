# 目标 #972 设计说明：关闭语音通话时彻底停止向站点小助手发任何消息并全部切回原有自动语音

## 1. 用户原话（最高权威）
> 来源：2026-12-27 主控 Task #17 语音转写原文
> 「然后以及说如果那个关闭，用户关闭了语音通话。那么那个就不用站点小助手那块都不需要再接收任何的消息了。然后全是由那个原来那个自动语音。」

## 2. 改前全链路漏发审计结论
1. **前端 SDK 层**：`SupaiSdkBridge.pushState` / `notifyMajorEvent` / `_callSdkLocalSpeech`（`reportLocalSpeechStart`/`End`）缺少语音通话活跃态门禁，导致关闭态下本地自动语音起止、游戏通关（`#713`）、语音答题未命中（`#722`）、文本触发均持续外发消息；平台 SDK 自身 15s 周期 `stateIntervalMs` 仍可能向 `/_supai/agent/state` 推送状态。
2. **前端挂断切回滞后**：`SupaiSdkBridge.setVoiceEnabled(false)` 未在 `stopVoice()` 不回推回调时主动清零 `aiSpeaking`/`userSpeaking` 并调用 `_emitVoiceHealthUpdate()`，且顶部 `#btn-call` 与抽屉 `#btn-vcall-toggle` 之间存在 `state.voice` / `state.voiceCall` / `state.supaiSdk` 三源收敛滞后风险。
3. **后端代理层**：`TongluSiteProvider.on_signal()` 未检查前端上报的 `voice_active=False`，在线上配置 `KIDS_TONGLU_API_BASE` 时仍向 `/supai/v1/site-agent/tasks` 及 `/state`、`/events` 发起 HTTP POST。

## 3. 核心架构设计（单一权威门禁 + 前后端双保险）
1. **单一权威通话态判定**：
   - `frontend/app.js`：`isVoiceCallExplicitlyOff()` 最高优先级收敛三方显式关麦标志（`sdk.voiceExplicitOff || vc.status === "disabled" || voice.userDisabled`），`isVoiceCallSuppressing()` 作为全站单一通话活跃态真相源并注入 `SupaiSdkBridge({ canSendToAgent })`。
2. **全通道零漏发拦截 + 挂断清队**：
   - `SupaiSdkBridge`：`pushState`、`notifyMajorEvent`（含跨 `await` epoch 复检）、`_callSdkLocalSpeech` 全部经 `_canOutboundToAgent()` 硬门禁；挂断或异常断开瞬间调用 `cancelPendingOutbound()` 递增 `_voiceEpoch` 并清空全部定时器。
   - `app.js`：`GameFinishBridge.onNotifySdk`、`SpeakVoiceRouter.onForwardToAi`、`sendChildSpeak`、`handleLocalSpeechLifecycle` 全部受 `isVoiceCallSuppressing()` 门禁；挂断切换瞬间调用 `clearPendingAssistantOutbound()` 清空 `syncDebounce`/`stateReportTimer`/`pendingSuggestedSpeech`；`installAuthFetchGuard()` 在浏览器网络层短路拦截非通话态发往 `/_supai/agent/(state|message|events|notify)` 的推送请求。
   - 迟到残留的 `onAgentSay` / `onTranscript(role === "assistant")` 在关闭态直接丢弃，防止干扰本地自动语音与字幕。
3. **关闭后 100% 切回原有自动语音**：
   - 挂断瞬间清零 `aiSpeaking`/`userSpeaking`，同步 `subtitle.setVoiceCallActive(false)`（关闭 `agentSayOnly`、重置 `agentSayEpoch`）、`stage.setVoiceMuted(false)`、`sfx.setMixDuck({ voiceCall: false })`，立即强制向本地后端同步一次 `voice_active: false`。
   - 后端 `StateBridge.is_voice_explicitly_off()` 与 `signal()` 透传 `_voice_call_off=True`，`TongluSiteProvider.on_signal()` 看到 `_voice_call_off=True` 后 0 次发 HTTP 给站点小助手，非静默事件全部回切 `DirectorProvider` 产出原有确定性自动语音 `subtitle.speak`。

## 4. 决策记录（常规交互与边界兜底）
- 依据属主 2026-12-27 授权，以下常规实现细节由开发按最佳实践直接决策：
  1. 挂断瞬间同步清空防抖定时器并递增 `_voiceEpoch`，跨异步回调中的待发事件直接作废不补发；
  2. 浏览器 `fetch` 层对关闭态 `/_supai/agent/(state|message|events|notify)` 返回合成 `200 {"ok":true,"suppressed":"voice_call_off"}`，既保证 0 网络外发又杜绝 console error；
  3. 后端 `BridgeSyncBody.voice_active` 设为 `bool | None = None`，前端每次请求均显式传布尔值，兼顾旧后端适配器单测兼容与真实前端 100% 精准切断。
