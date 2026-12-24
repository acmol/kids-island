# 目标 #847 验收与设计记录：Android WebView 平台 TTS 兜底与语音慢连/0 帧收音诊断

## 1. 2026-12-24 15:20–15:27 UTC 线上双端铁证根因摘要

通过只读排查宿主机 `supai-web-1` / `supai-site-c6a10e8f-ff0` / `supai-postgres-1` 真实日志与双仓源码，确认本次「v41 权限正常但真机仍既没声音也听不到我说话」为**双端独立根因叠加**（客户端为同路 Android App `0.6.29-call` / APK v42 WebView）：

1. **启蒙岛端（本 PR 修复）**：
   - `frontend/js/audio.js` 依赖 `window.speechSynthesis`（全站 130+ 课仅 1 个静态配音 `welcome.wav`）。Android WebView 缺失或为空壳 `speechSynthesis`，旧代码仍先调用 `setSpeaking(true)` 并跑 1.8~9s 假定时器，导致静默无声同时通过 `uplinkGate.acquire("web_tts")` 把通话上行麦锁死；且 `"speechSynthesis" in window` 误判。
   - `frontend/js/supai-sdk-bridge.js` / `voice-call-client.js` / `app.js` 缺少慢连接（15:21 实测 16.2s 建连）、已连上但 0 帧上行（15:26/15:27 实测 `connected` + `bytes_in=0`）与音频引擎挂起（`audioSuspended`）监测，按钮始终伪装绿灯「通话中」。
2. **同路主平台端 `acmol/supai`（已钉死代码行号与引入 commit，交主控独立立项，严禁擅自重启主平台）**：
   - `apk/.../ReportDirect.kt:169-223` + `DirectPostBridge.kt:265-300` + `site-sdk.js:1848`：托管站点 WebSocket 无直连桥，被迫绕海外 Cloudflare `lax12`（导致 16.2s 慢连与 8.7s 连不上）。
   - `site-sdk.js:2026-2038` + `ShellActivity.kt:98-110` + `site-sdk.js:717-753`：`startVoice` 先经跨线程桥 `await requestVoiceTicket()` 再建 `AudioContext` 丢手势、`ShellActivity` 未设 `mediaPlaybackRequiresUserGesture = false`、`audio_diag` 漏报 `ctxState`/`uplinkFrames` 且无 `AudioWorklet` 0 帧回退。

## 2. 本 PR 改动清单（`acmol/kids-island`）

- **后端同源平台 TTS 兜底**（`backend/app/config.py`, `backend/app/main.py`）：
  - 新增 `Settings.supai_platform_url`（仅读环境变量 `SUPAI_PLATFORM_URL`，严禁客户端头/参数覆盖，防 SSRF）。
  - 新增 `POST /api/tts`（强制 `Owner` 鉴权 + 仅使用代理注入的 `X-Supai-Token` 调 `SUPAI_PLATFORM_URL/_platform/site/voice/tts`，LRU 缓存 64 条/16MB，8s 超时，所有响应与日志严禁泄露令牌）。
  - `GET /api/voice-call/config` 暴露 `endpoints.tts` 与 `platform_tts_configured`。
- **前端本地朗读兜底与防误锁麦**（`frontend/js/audio.js`, `frontend/app.js`）：
  - 修正 `hasWebSpeechSynthesis()` 能力探测与 Android WebView 0 语音包识别。
  - Web Speech 不可用/报错时自动请求 `POST /api/tts` 并以 `<audio>` 播放真实 WAV；若双路均不可用，**零延迟**调用 `_finish(..., "tts_unavailable")` 立即释放 `uplinkGate`，不假播报、不锁麦，字幕区显示「朗读暂不可用（可看字幕）」并弹可见提示。
- **前端语音通话健康看门狗与脱敏诊断**（`frontend/js/supai-sdk-bridge.js`, `frontend/js/voice-call-client.js`, `frontend/app.js`, `frontend/styles.css`, `frontend/sw.js`）：
  - 连接超时（默认 5s）→ 切琥珀告警态「连接慢」；已连上且 `uplinkFrames === 0` 持续 3.5s → 摘掉绿灯「通话中」切「无收音」；`audioSuspended === true` → 切「点此恢复」；点击顶部按钮用新手势重连。
  - `classifySdkVoiceError` / `onVoiceState` 对 `Bearer` / `x-supai-token` / `supai_session` 自动脱敏；`window.__kidsIsland.getState().voiceDiag` 暴露完整脱敏诊断字段。
  - Service Worker 缓存升级至 `kids-island-shell-v16`。

## 3. 再出现时怎么查（可观测诊断日志）

前端控制台统一检索关键字 `[kids-island][voice-diag]`：
- `platform_tts_playing`：WebView 成功走 `/api/tts` 播 WAV，看 `fromError` / `bytes`。
- `tts_unavailable`：Web Speech 与 `/api/tts` 均不可用，看 `code`（`tts_missing_token` / `tts_forbidden` / `tts_unavailable`）与 `status`。
- `voice_connect_slow`：WS 建连超过 5s，看 `elapsedMs`、`androidWebView`。
- `voice_uplink_zero`：WS 已连上但 `uplinkFrames===0` 超 3.5s，看 `ctxState`、`audioSuspended`、`elapsedMs`。
- `voice_audio_suspended`：音频上下文被挂起，看 `ctxState`。
- 后端日志检索 `tts.upstream_http_error` / `tts.upstream_network_error`（仅含脱敏 `status` 与 `text_len`）。
