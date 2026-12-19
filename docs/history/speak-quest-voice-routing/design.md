# 语音答题关（`speak_quest`）单通道语音分流设计文档（#722）

## 1. 背景与原始诉求
用户实测反馈：开启 #699 常开语音通话后进入 `speak_quest` 语音答题关，小朋友开口作答时同一句话会同时被游戏本地逻辑和外部 AI 语音通话处理，出现两边同时或先后重复回应，体验割裂且浪费音频与模型流量。

用户原始诉求：
- 进入自带本地语音答题的关卡时，先临时禁用向外部 AI 直发语音通话上行；
- 孩子开口先本地判题：说对/成功时直接就地过关，**不再发给 AI**；说错/失败/求助时才把该句话转交给 AI 助手响应；
- 离开关卡自动无感恢复通话上行；同步排查 iframe 麦克风权限/抢占与「听波波示范」播音回采问题。

## 2. 平台 SDK 实测与能力探测策略
实测线上 `https://kids-island.tonglu.ai/_supai/sdk.js`（28,810 字节）确认：
- 当前平台 SDK 尚未导出 `setUplinkPaused` / `setMicPaused` 专用方法，但已原生提供 `sdk.setMuted(boolean)`：在 AudioWorklet 回调内直接阻断 16kHz PCM16 上行帧发送并静音 SDK 音轨，同时**保持 WebSocket 长连接、AI 语音下行播报与 `pushState({ notifyAgent: true, summary })` 通道在线**。
- 为兼容平台后续扩展专用方法，本设计在 `SupaiSdkBridge.setUplinkPaused(paused, reason)` 中按优先级探测：
  1. `sdk.setUplinkPaused(bool, reason)`
  2. `sdk.setMicPaused(bool, reason)`
  3. `sdk.pauseUplink(bool)` / `sdk.resumeUplink()`
  4. `sdk.setMuted(bool)`（当前线上真实生效路径）
- 对于本地/直连 WS 模式（`VoiceCallClient`），新增 `setUplinkPaused(paused, reason)`，在 `onaudioprocess` 中严格跳过 `ws.send(pcm)`，但保留 WS 连接、下行播报与本地麦克风电平（`onLevel`）。

## 3. 核心架构：`SpeakVoiceRouter`（`frontend/js/speak-voice-router.js`）
```text
进入 speak_quest ─▶ 加入暂停原因 "speak_quest" ─▶ 暂停 AI 上行 (setUplinkPaused/setMuted)
                                                       │
                                                       ▼
                         启动父窗口单路本地 SpeechRecognition（say 关）/ 轻量本地电平（energy 关）
                                                       │
                    ┌──────────────────────────────────┴──────────────────────────────────┐
                    ▼                                                                     ▼
        本地判题命中 (matched)                                               本地判题未命中/求助 (unmatched)
        - 游戏就地过关与奖励反馈                                             - 校验非 agent_action、非回声窗
        - 0 次转发给 AI 助手                                                - utteranceId + 2.5s 文本去重 + 1s 限流
                                                                            - 脱敏并附关卡/目标词上下文 (<=220字)
                                                                            - pushState({notifyAgent:true, summary})
                                                                            - 助手教读播音时本地 ASR 自动暂避回声
```

### 3.1 多原因引用计数（避免与 #707「听波波示范」冲突）
- 使用 `pauseReasons: Set<string>` 统一管理 `"speak_quest"` 与 `"demo_speak"`：
  - 进入 `speak_quest` 加入 `"speak_quest"`；
  - 点击「听波波示范」加入 `"demo_speak"` 并立即暂停本地 ASR 与设置回声保护窗；
  - 示范播完且尾音冷却后移除 `"demo_speak"`：**若仍在 `speak_quest` 中（`"speak_quest"` 仍在集合内），AI 上行继续保持暂停，仅恢复本地 ASR**；若已离开关卡，集合为空，自动恢复 AI 上行；
  - 离开 `speak_quest`（切关/回陪伴/整局通关 `finished: true`/`pagehide`）先停本地 ASR 与电平采集，再移除 `"speak_quest"`，恢复 AI 上行。
- 示范播报与助手教读结束时，将 `echoGuardUntil` 收敛为精确尾音冷却窗（约 380–450ms），避免预估超时残留吞掉孩子后续作答。

### 3.2 iframe 最小权限与防麦克风抢占
- `frontend/js/stage.js` 严格维持 `sandbox="allow-scripts"`（绝不加 `allow-same-origin`）；
- 仅对内置受信任的 `speak_quest` 模板设置 `allow="autoplay; microphone"`，AI 现场 HTML 沙箱保持 `allow="autoplay"`；
- 真正的本地 `SpeechRecognition` 与按需电平采集统一由顶层同源父窗口单一时序调度（先停 AI 上行再启本地采集；离开先停本地采集再恢复 AI 上行），消除沙箱 opaque-origin 限制与双路麦克风抢占。

## 4. 安全与防滥用边界
1. `stage.voice_judge` 经由父窗口 `isActiveFrame(ev.source)` 校验，伪造跨源或非活跃 frame 消息直接丢弃；
2. 敏感凭据样式（`Bearer ...`、`supai_session=...`、`x-supai-token`、`parent_token`、`cookie`）与控制字符在转发前自动脱敏并截断（`<= 220` 字）；
3. 来自 `stage.act("voice_answer")` 的 `source: "agent_action"` 判错结果绝不回环重发给 AI；
4. 具备同 `utterance_id` 幂等去重、2.5s 归一化文本去重、1s 最小转发间隔节流与脱敏诊断日志（搜索关键字 `[kids-island][voice-route]`）。

## 5. 平台侧联动建议
当前在线上已通过原生 `sdk.setMuted(bool)` 完整实现单通道分流。建议后续同路平台 `site-sdk.js` 新增专用 `setUplinkPaused(bool)` 方法（仅暂停向 WS 上传 PCM 帧而不静音本地 MediaStreamTrack），启蒙岛端已在 `detectUplinkPauseCapability` 中置为第一优先级，上线后可零改动自动无缝切换。
