# Goal #1108 设计与根因复盘：启蒙岛连麦听不到波波声音、点波波全无声与 `inject_js` 卡 `pending`

## 1. 背景与用户原话（最高权威）

- **用户原话 #1**（2026-12-31 11:47 UTC / 19:47 CST，启蒙岛站内助手 Task #3194 转报属主语音原话）：
  - `"可是我听不到你的声音呀。"`
  - `"你这个完全没有声音了，我得点这个波波，它都没有声音。"`
  - `"聋子治成一个哑巴了吗？你把那个，这个问题报给主控吧。"`
- **用户原话 #2**（2026-12-31 11:48 UTC / 19:48 CST，主控 Task #17 属主语音原话）：
  - `"为什么这个为什么这个基本的功能持续出问题呢？"`
- **用户原话 #3**（2026-12-31 11:48 UTC / 19:48 CST，主控 Task #17 属主语音原话）：
  - `"这最基本的 case 你没有办法去写个写个测试程序吗？"`

## 2. 线上三路实锤根因与引入 Commit

| 现象 | 归属仓 | 实锤根因 | 引入 Commit |
|---|---|---|---|
| 连麦中首页点「点一点波波」（6 次）完全无声 | `acmol/kids-island` | `#950` (`9c0497fe`) 在连麦期拦截了所有非 `audio_url` 的 `subtitle.speak` 且 `wakeAgent=false`；`#972` (`f1505544`) 又在 `source === "companion_tap"` 时跳过 `notifyAgent:true`；`#1094` (`87ab4aa`) 只放行了模板内 `handleUserDemoSpeak`，漏掉了首页 `onCompanionTap` | `9c0497fe` (PR #74, 2026-12-27) + `f1505544` (PR #79, 2026-12-28) |
| 连麦中下行 TTS 帧已下发且 `client_play_delay_ms=81ms` 但真机完全无声 | `acmol/supai` | `SiteNativeAudioBridge.kt` 打开 `AudioRecord(VOICE_COMMUNICATION)` 时未管理 Android `AudioManager` 扬声器路由（API 31+ `setCommunicationDevice(TYPE_BUILTIN_SPEAKER)`），华为 Android 16 (SDK 36) 陷入听筒/零声道路由；且 `site-sdk.js` 原先无 `playback_rms` 与 `audioRoute` 上报，造成服务端“假绿” | `51094521` (PR #1464, 2026-12-25) |
| Task #3194 调 `site_agent_inject_js` 探测卡 `pending` 后 `expired` | `acmol/supai` | 客户端 `11:45:14Z` 因 `pagehide` 关闭语音 WS 时，`set_voice_call_active(..., active=False)` 反过来刷新了 `last_seen_at=now` 且保留 `visibility="visible"`，令已退场标签在 45s 窗口内继续抢占活跃客户端槽位 | `supai/core/site_agent.py` `set_voice_call_active` |

## 3. 本仓（`acmol/kids-island`）改动方案

1. `frontend/app.js`：
   - `onCompanionTap` 在语音连麦期间直接走 `state.subtitle.speakUserDemo({ text: greet, mood: "happy" }, { userInitiated: true, keepSubtitle: true })` 触发受仲裁保护的本地 `/api/tts` 发声（不覆盖 `#950` `agent_say` 字幕），并输出 `[kids-island][audio-route] companion_tap_local_direct` 诊断日志；非连麦时后端空返回/离线也回退本地直呼。
   - `applyCommand` 处理 `subtitle.speak` 时，若 `speakCmd.user_initiated === true` 放行至 `speakUserDemo`。
2. `frontend/js/audio.js`：
   - `Sfx.getMixState()` 暴露 `ctxState`；`Sfx.unlock()` 返回 `resume()` Promise；当 `ctx.state === "suspended"` 时 `Sfx.play()` 等待解锁后再排程振荡器，避免移动 WebView 首次手势时丢音。
3. `frontend/js/platform-tts.js`：
   - 保护 `track.state.source`：当 `track.state.agentSayOnly` 为真时不覆写来源，守住 `#950` 字幕专有性。
4. `tools/check_voice_audio_routing_guardrails.py`：
   - 新增静态门禁 `VA2:companion_tap_silent_in_voice_call`，强制校验 `onCompanionTap` 包含 `speakUserDemo` 与 `userInitiated: true`。
5. `frontend_tests/test_basic_voice_playback_matrix_e2e.py`：
   - 接入 8-shard CI 必跑，覆盖连麦下行波形 RMS>0、首页点波波真实 `/api/tts` WAV RMS>0、`template_read_aloud` 零重叠不死锁、`site_agent_inject_js` 只读探测秒级返回、移动端 `AudioContext suspended` 解锁与静音开关边界。
