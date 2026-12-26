# Goal #947 · 启蒙岛语音通话中途断流检测、长旁白看门狗与静态守卫 V7

## 1. 线上事故取证结论（2026-12-26T22:03:48Z–22:05:28Z）

- 主根因位于 `acmol/supai`（PR #1464 引入 commit `51094521f33f41595155b686f4c477d162bf4fd6`）：Android APK（`SupaiApp/0.6.40-call`）在 `22:04:21.268Z` 发生 1.005s `visibilitychange` 切后台时，`ShellActivity.onPause()` 停止原生 `AudioRecord` 并发送 `mic_stopped("activity_pause")`，`onResume()` 与 `site-sdk.js` 均未重启采音，导致后续 67.3s 上行 0 字节。
- **启蒙岛前端盲区（本 PR 修复）**：
  1. `frontend/js/supai-sdk-bridge.js` 的 `_pollVoiceHealth()` 此前只在 `eng.uplinkFrames === 0` 时报断流；一旦第 1 轮已发送过帧（`uplinkFrames > 0`），即使 `eng.trackReadyState === "ended"` 或帧计数停止增长 67 秒，顶栏 `#btn-call` 依然保持绿灯假象，孩子与家长完全不知道麦克风已失效；
  2. `frontend/js/audio-arbiter.js` 默认 `defaultWatchdogMs = 12000`，线上 `22:04:48Z` 的 86 字长旁白（2.36s 平台 TTS 合成 + 15s 播放）被 12s 看门狗提前触发 `web_tts_watchdog_timeout` 截断。

## 2. 本 PR 改动

1. **`frontend/js/supai-sdk-bridge.js` & `frontend/app.js`**：
   - 监测 `eng.trackReadyState === "ended"`（`diagReason = "track_ended"`）、`diag.uplinkStalled` 与 `uplinkFrames > 0` 后的帧增长停滞（`uplinkStallWarnMs` 默认 6000ms，`diagReason = "uplink_stalled_midcall"`）；
   - 页面处于 `document.visibilityState === "hidden"` 期间暂停计时避免误报；切回前台若采音未恢复则立刻离开绿灯切至 `no_audio` 橘色重连态，并打结构化脱敏诊断日志 `voice_uplink_track_ended` / `voice_uplink_stalled_midcall`；帧恢复增长自动解除；
   - `window.__kidsIsland.getState().voiceDiag` 透出 `trackReadyState` / `lastStopReason` / `nativeResumeCount` / `framesPlayed`。
2. **`frontend/js/audio-arbiter.js`**：
   - 将 `defaultWatchdogMs` 上限从 12000ms 提升至 24000ms（`text.length * 280 + 3200`），避免长旁白被误判卡死截断。
3. **测试机制升级**：
   - `tools/check_voice_wakeup_guardrails.py` 新增规则 `V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD`；
   - `backend/tests/test_goal947_voice_midcall_guardrails.py`（含变异测试，退回旧版 0 帧判断必红）；
   - `frontend_tests/test_goal947_midcall_uplink_stall_and_resume_e2e.py`（390×844 Playwright 真实服务回归）。

## 3. 再出现时怎么查

- 浏览器控制台或遥测日志搜 `[kids-island][voice-diag]`：
  - `voice_uplink_track_ended`：看 `trackReadyState`、`lastStopReason`（如 `activity_pause`）、`uplinkFrames`；
  - `voice_uplink_stalled_midcall`：看 `elapsedMs`、`sdkStalled`、`ctxState`；
- 配合主平台 `supai-web` 日志搜 `site.voice_event`（`native_mic_stopped` / `native_mic_resumed` / `uplink_stalled_midcall` / `playback_diag`）与 `vcall.uplink_stalled`。
