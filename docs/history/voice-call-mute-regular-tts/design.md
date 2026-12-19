# 目标 #707 设计说明：语音通话期间自动静音站点常规语音与全通道抑制

## 1. 问题现象与根因（附真实日志与引入时间线）

- **用户原话**（2026-12-19 10:16:26 UTC，Task 2100 `ref_id=24624`）：
  > 因为我也是研发人员嘛，那个你把，你跟主控说一声，就是。嗯，那个就是你说话的时候，你要把那个正常的那个语音给关了呀。你现在你也在说，然后那个语音也在说。
- **真实回采日志**（Task 2100）：
  - `2026-12-19T10:14:42.760848+00:00`（`ref_id=24619`）与 `2026-12-19T10:15:24.760517+00:00`（`ref_id=24622`）：线上启蒙岛 `template=story_theater` 在 `in_voice_call=true` 期间仍触发 20s 停顿提示语 `subtitle_text="小探险家，是不是在认真思考呀？波波给你一个小提示，我们一起试试吧！"`，并被麦克风完整回采进语音通话 ASR，形成自激循环。
- **引入 commit 与时间线**：
  - `1743d56`（PR #13，`2026-12-19T09:29:09Z` 合入，`09:30:33Z` 作为 v12 部署线上）首次接入 `/_supai/sdk.js` 启用 #699 实时语音通话，但存在 4 处缺口：
    1. `frontend/js/audio.js`（`SubtitleTrack`）仅判断 `videoPlaying` 与 `userMuted`，未感知语音通话态；
    2. `templates_src/kit.js`（编译进全部 7 个 `templates/*.html` 沙箱 iframe）的 `Kit.speak()` 直接调用 `window.speechSynthesis.speak()`，完全脱离父窗口静音状态；且每个模板 `init()` 会执行 `Kit.voiceOn = cfg.voice`；
    3. `frontend/js/bridge.js`（`StateBridgeClient`）的 20 秒 `idleTimer` 在语音通话期间仍持续发送 `stage.idle`，触发后端 `director.py` 下发卡壳提示语；
    4. `frontend/js/supai-sdk-bridge.js` 的 `init()` 中若 `sdk.init()` 同步触发 `onVoiceState({active:true})`，此时 `this.state.voiceOwned` 尚未置 `true`，导致 `app.js` 丢弃初始通话状态。

## 2. 修复方案

1. **统一通话抑制源（`frontend/app.js` + `frontend/js/supai-sdk-bridge.js`）**：
   - 新增 `isVoiceCallSuppressing()`，聚合 `SupaiSdkBridge`（`voiceActive` 或 `voiceState` 属于 `connecting/connected/listening/speaking/thinking/muted`）、`VoiceCompanion`（`callActive`/`tonglu_vcall`）、`VoiceCallClient`（`connected`/`wsConnected`）；
   - 修复 `SupaiSdkBridge.init()` 竞态：在 `voiceOwned` 就绪后补发一次带最新 `voiceOwned/voiceActive` 的 `onVoiceState`；
   - 新增 `syncVoiceCallAudioSuppression(reason)` 同步驱动 `SubtitleTrack` 与 `StageManager`。
2. **父页面 `SubtitleTrack` 独立通话静音态（`frontend/js/audio.js`）**：
   - 新增 `voiceCallMuted`（与用户手动 `userMuted` 解耦，退出通话原样恢复 `userMuted`）与 `suppressedCalls` 诊断计数；
   - 进入通话立即 `token += 1`、`_teardownAudio()`（`speechSynthesis.cancel()` + 暂停清空 `<audio>`）、清掉 `pending`；
   - 通话期间 `speak()` 仅静默更新字幕与情绪，绝不触发 `_playNarration` / `_fallbackTts`；`replay()` / `setVideoPlaying(false)` / `toggleVoice()` 均受保护；
   - 复用既有 `#audio-status` 芯片展示“语音通话中 · 已静音常规播报”与 `#btn-voice` 状态标识（不新增任何常驻占空间行/横幅）。
3. **沙箱模板 iframe 全通道零竞态静音（`frontend/js/stage.js` + `templates_src/kit.js`）**：
   - `StageManager.setVoiceMuted(muted)` 记录静音态并经 `postMessage` 下发 `voice.tts_mute`；
   - `bridgeBootstrap` 在模板脚本执行前注入 `window.__kidsVoiceCallMuted`，并在 `message` 监听中立即执行 `speechSynthesis.cancel()`（覆盖定制 HTML 沙箱）；
   - `Kit` 使用独立标志 `Kit.voiceCallMuted`（不被模板 `init()` 的 `Kit.voiceOn = cfg.voice` 覆盖）与 `Kit.stopSpeech()`，并运行 `tools/build_templates.py` 重建全部 7 个模板产物。
4. **抑制通话期 20s 自动卡壳提示（`frontend/js/bridge.js`）**：
   - `idleTimer` 在 `getVoiceActive() === true` 时跳过自动上报 `stage.idle`；即便手动或后端直接下发 `subtitle.speak`，`SubtitleTrack` 仍兜底静默更新文字不发声。
5. **PWA 缓存失效更新（`frontend/sw.js`）**：
   - 升级缓存名 `kids-island-shell-v7` → `kids-island-shell-v8`，确保老访问者立即拉取最新静音逻辑。
6. **诊断与可观测**：
   - 状态切换输出脱敏日志 `[kids-island][voice-mute] subtitle { voiceCallMuted, userMuted, reason }` 与示范播报日志 `[kids-island][voice-demo] play { textLen, inVoiceCall, micDucking }`；
   - `window.__kidsIsland.getState().subtitle` 暴露 `voiceCallMuted`、`suppressedCalls` 与 `demoCalls`；再出现时可在 DevTools 控制台过滤 `[kids-island][voice-mute]` 或 `[kids-island][voice-demo]` 或查看 `window.__kidsIsland.getState()` 确认通话态与抑制计数。
7. **`speak_quest`「听波波示范」点击无声修复与通话麦克风避让（追加反馈，11:18 UTC）**：
   - **根因**：① 沙箱 `srcdoc` iframe（`sandbox="allow-scripts"` 无 `allow-same-origin`）在真实 Chrome/Safari/iOS 中直接调 `window.speechSynthesis.speak()` 易被静默拦截且未选中文音色、无 `SpeechSynthesisUtterance` GC 持有；② `speak-word-04` 单字 `"五"` 未拼示范语境且点击无视觉反馈；③ 若直接被通话静音拦截也会无声。
   - **修复**：`Kit.speak(text, lang, { userInitiated: true, target })` 在托管于父窗口时经 `postMessage("stage.demo_speak")` 委托给顶层父窗口 `SubtitleTrack.speakUserDemo()` 播报（带 `zh-CN` 音色与防 GC 持有），`speak_quest` 拼接清晰示范语（如 `"跟着波波念：五，五"`）并弹出 `Kit.flash("波波示范：五")`；通话活跃期间播报前调用 `SupaiSdkBridge.setMicMuted(true)` 临时静音麦克风、播完经 350ms 尾音窗自动 `setMicMuted(false)`，并在保护窗内屏蔽被动 ASR 转录，防止自激误判过关；自动背景提示（如 `speak_quest` 260ms 自动念题、`story_theater` 自动朗读与 20s 卡壳提示）不带 `userInitiated`，通话期间仍严格保持 0 次发声。

## 3. `list_lessons` 504 核查结论
- 容器内直连 `127.0.0.1:8000` 实测 `/healthz` 14.18ms、`/api/agent/lessons` 58.09ms、`/api/profiles` 3.19ms；
- 同期平台 `call_site_api` 调用 `list_lessons` / `list_profiles` / `get_stage_state` 均 504 且请求未到达启蒙岛容器，证实为 `supai` 主平台转发链路问题（主控已另立专项排查目标）；启蒙岛侧补充高并发回归测试 `backend/tests/test_agent_api_performance.py`。
