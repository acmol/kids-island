# 目标 #950：开启通话/站点助手时下方文字提示严格仅显示 Agent say 设计与决策记录

## 1. 背景与用户原话（最高权威）

来源：2026-12-27 03:07:25~03:07:53 UTC 主控 Task 17 属主语音原话（转写中“c”为英文 `say`）：
1. （03:07:25）且那个下面那个文字也有问题，那个文字提示，网站里面那个站点里面那个文字提示一直是有问题的。说的话和文字提示对不上。
2. （03:07:53）这是不能符不能符合预期的。不是 c 的东西，你自己那些提示你只提示给他就行了。除非是关闭了通话的情况下，你按照机器去提示。开启通话的开启这个站点的 agent 的时候，那个提示文字不能，就是你一定要和 agent 说，只显示 agent c 的这些东西。

## 2. 根因分析与平台侧核查

### 2.1 主平台 `acmol/supai` 核查结论（无需改动主平台）
- `supai/core/site_agent.py:1096` 创建站点助手 Task 时强制 `task.say_mode = True`（线上 Task #2100 实测 `say_enabled: true`）。
- `supai/voice_call/agent.py:320-355,543-555` 在 `say_mode=True` 下严格过滤 `thinking` / 普通 `text_delta`，仅放行 `say_delta` / `say_lines`。
- `supai/voice_call/session.py:1024` 仅在实际进入 TTS 合成播报该句时发送 `{"type":"transcript","role":"assistant","text":sentence,"final":true,"epoch":epoch}`。
- `supai/web/static/site-sdk.js:3399-3440` 已校验 16-bit `epoch` 并暴露 `onTranscript` 与 `onStopPlayback`。

### 2.2 启蒙岛前端写入 `#subtitle-text` 的 8 类缺陷入口
1. `frontend/app.js` `applyCommand("subtitle.speak")`（主要由 #917 commit `439672b3` 固化）：通话在线时 `advisory` 提示虽停播但仍调用 `state.subtitle.speak(..., { local: true, silent: true })` 覆盖底部字幕；非 `advisory` 与 `idle_nag` 更是直接写入。
2. `frontend/app.js` `showWelcomeCompanion()`：静态欢迎语直接写进 `#subtitle-text`，开启通话后滞留伪装成波波刚说的话。
3. `frontend/index.html` 初始静态文本 `"正在唤醒小岛…"`：通话开启且未收到 Agent `say` 前若未清空则残留。
4. `frontend/app.js` `stage.blind_mode`：进入盲听直接写机器安全文案覆盖字幕。
5. `frontend/app.js` `handleUserDemoSpeak()` -> `frontend/js/audio.js` `speakUserDemo()`：点读示范覆盖 `#subtitle-text`。
6. `frontend/app.js` `handleSupaiSdkAction("open_lesson")`：将工具调用入参 `p.subtitle || p.speak` 写入字幕，与语音 `say` 脱节。
7. `frontend/app.js` `onTranscript(role="assistant")` / `onAgentSay` 与 `supai-sdk-bridge.js`：复用普通 `speak()` 无来源隔离、无 `epoch` 乱序拦截、未透传 `onStopPlayback`。
8. `frontend/js/assistant-status.js`：无差别把本地机器字幕回写到诊断面板 `assistantEcho`。

## 3. 核心设计（状态机单一真相源）

1. **双层硬门控（`SubtitleTrack.state.agentSayOnly`）**：
   - 与 `voiceCallActive` 同步绑定为单一真相源（同步反映到 `#subtitle-rail[data-agent-say-only]`）。
   - **进入开启态（`agentSayOnly = true`）**：若当前字幕 `source !== "agent_say"`，立即清空 `#subtitle-text`，杜绝旧静态欢迎语或关通话期间遗留的机器提示伪装成 Agent 说的话。
   - **退出开启态（`agentSayOnly = false`，即关闭通话）**：重置 `agentSayEpoch = null`，完整恢复本地机器提示文案与本地朗读。
2. **专用 Agent Say 通道**：
   - 新增 `SubtitleTrack.setAgentSay(raw, { mood, epoch })` 与 `SubtitleTrack.handleAgentStopPlayback({ epoch, reason })`；
   - 仅该通道设置 `source = "agent_say"`，在 `agentSayOnly = true` 时唯一有权写入 `#subtitle-text`，并按 16-bit 环形序丢弃过期 `epoch` 乱序包；
   - `supai-sdk-bridge.js` 与 `voice-call-client.js` 均透传 `onStopPlayback` 到 `handleAgentStopPlayback`，确保打断与切句 1:1 同步不串字。
3. **本地提示转交 Agent**：
   - 通话开启态下，除显式课程配音 `<audio>` 仅经 `AudioArbiter` 音频仲裁（文字仍被底层 `agentSayOnly` 禁写）外，一切本地 `subtitle.speak` 均不覆写 `#subtitle-text`、不本地抢播，改为脱敏后通过 `supaiSdk.notifyMajorEvent` 转交给站点 Agent；
   - 盲听模式在通话开启态不写机器提示文案，仅当当前 Agent `say` 恰好含禁词时清空防泄题（守住 #702 红线）；
   - `site.json` 与 `backend/app/tonglu.py` 三处 `system_prompt` 同步补充约束说明（总长 <= 4000 字符）。

## 4. 决策记录（历史冲突处理）
- **覆盖 #917 旧行为**：#917 曾要求语音在线切关时把 `advisory` 本地导语静默写入 `#subtitle-text`。依据 #916 权威层级原则，2026-12-27 03:07 UTC 属主新原话为最高权威，明确废止该行为并同步更新 `test_goal917`、`test_goal720`、`test_voice_call_mute_regular_tts`、`test_goal745` 中的对应历史断言。
- **首屏 160 KB 预算守护**：精简新增代码及同文件冗余注释，保证 `V9` 静态壳与 `test_lazy_loading_1mbps_e2e.py` 160 KB 冷启动传输预算全绿。
