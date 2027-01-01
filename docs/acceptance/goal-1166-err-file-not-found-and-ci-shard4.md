# 目标 #1166 验收文档：修复现网 `net::ERR_FILE_NOT_FOUND` 资源错误与 `master` CI `test_goal1153` 失败并上线

## 1. 问题来源与引入 commit 时间线
- **问题来源**：独立验收 Task #3477（目标 #1145 R2，报告 `https://uesdjrmi4km7ztlr6u3zpce2.tonglu.ai/eg4fudzejqr2rejq2fcnog254b2xpkjn`）核验 `acmol/kids-island` 现网 v132/v133 与 `master` CI 时发现的两项阻塞性回归。
- **问题一：现网 `Failed to load resource: net::ERR_FILE_NOT_FOUND`**
  - **根因**：`frontend/js/audio.js` 的 `_finish()` 仅置空事件回调与 `this.audioEl = null`，遗漏对 `this.audioEl` 执行 `pause() / removeAttribute("src") / load()` 就紧接着调用 `this._revokeObjectUrl()`；同时 `frontend/js/platform-tts.js` 的 `_playChunkBlob()` 在共享 `<audio>` 切段时先 `track._revokeObjectUrl()` 后替换 `audio.src`。当无用户手势冷启动（如 `#865` 探针 `settle=12s/22s`）下 `/api/tts` 返回音频、`audio.play()` 命中 Chromium 自动播放拦截 `NotAllowedError` 走 `_handleTtsUnavailable() -> _finish()` 时，共享 `<audio>` 仍持有已撤销的 `blob:` URL，Chromium 媒体加载器直接报 `net::ERR_FILE_NOT_FOUND`。
  - **引入 commit 与时间线**：
    - `ef6c8804`（PR #50，2026-12-24 17:12:03Z）：引入 `_revokeObjectUrl()`，`_teardownPlaybackOnly()` 做了 `removeAttribute("src"); load()` 但 `_finish()` 遗漏；
    - `35026c3e`（PR #95，2026-12-29 06:30:48Z）：抽离 `platform-tts.js`，`_playChunkBlob()` 先 revoke 后切 `audio.src`；
    - `3bb5ad60`（PR #148，2026-12-31 22:39:17Z）：改用共享 `_getSharedAudio()` 单例并在 `play().catch(NotAllowedError)` 走 `_handleTtsUnavailable() -> _finish()`，直接暴露该缺陷。
    - 首次线上捕获于 Run E（2027-01-01T17:44Z，v132，`settle=12s`）与 Run F（18:02Z，v133，`settle=22s`），均晚于上述引入 commit 合入与上线时间。
- **问题二：`master` CI `test_goal1153` 失败（`er-task-next:not([disabled])` 4000ms 超时）**
  - **根因**：`frontend/js/speak-voice-router.js` 的 `_shouldRunLocalAsr()` 漏检 `this.nowFn() < this.echoGuardUntil`。当 `english_reader` 进入 `speak_echo` 读题结束触发 `handleLocalSpeechLifecycle("end", immediateRelease=true)`（`app.js:2725-2726`）时，`endDemoSpeak(120)` 刚置 `echoGuardUntil = now + 120` 并停掉 ASR，紧接着下一行 `releaseNow()` 同步调用 `syncVoiceCallConnection("web_tts_end")` 立刻违背 `endDemoSpeak` 第 640 行硬不变式重新拉起 `asrActive=true`（而 `echoGuardUntil` 仍剩余 +114ms），导致随后识别转写被 `rec.onresult` 静默丢弃（`echoSuppressedCount++`），`er-task-next` 永远保持 `disabled`。同时 `setAssistantSpeaking(false)` 冷却定时器未收敛 `echoGuardUntil`、`voice.request_local_capture` 在 `voiceRouter` 已就绪时仍多走一层 `.then()` 微任务、读题 120ms 避让窗内 `localCaptureActive` 误掉为 `false` 造成模板按钮文案闪烁，以及 `test_goal1153` 跨 iframe 读取文案未等 `postMessage` 送达。
  - **引入 commit 与时间线**：
    - `e14fcf79`（2026-12-19 13:24Z）：`_shouldRunLocalAsr()` 未校验 `echoGuardUntil`；
    - `df08cdc9`（2026-12-23 16:51Z）/ `ef6c8804`（2026-12-24 17:12Z）：`immediateRelease` 分支在 `endDemoSpeak(120)` 后同步 `releaseNow()`；
    - `10aa02af`（PR #159，goal #1153，2027-01-01T15:27:44Z 合入，v131 `15:34:26Z` 上线）：在 `syncVoiceCallConnection()` 中新增 `_shouldRunLocalAsr()` 拉起本地 ASR 分支并新增 `test_goal1153`；随后 CI Run `53176198848`（17:52:10Z，shard 4/8 mobile）与 Run `53184329646`（18:58:56Z，shard 5/8 iPad+mobile 双视口）连续触发。

## 2. 核心修复方案
1. `frontend/js/audio.js`：抽离 `_detachAudioEl(el)`（清回调 + `pause()` + `removeAttribute("src")` + `load()`），在 `_teardownPlaybackOnly()` 与 `_finish()` 中均严格先解绑 `<audio>` 再调用 `_revokeObjectUrl()`。
2. `frontend/js/platform-tts.js`：`_playChunkBlob()` 严格先解绑共享 `<audio>` 再 `track._revokeObjectUrl()`，随后创建并绑定新 `blob:` URL。
3. `frontend/js/speak-voice-router.js`：
   - `_shouldRunLocalAsr()` 增加 `if (this.nowFn() < this.echoGuardUntil) return false;` 严守冷却窗内绝不置 `asrActive=true` 的硬不变式；
   - `setAssistantSpeaking(false)` 冷却定时器回调内收敛 `echoGuardUntil = Math.min(this.echoGuardUntil, this.nowFn())`；
   - 新增 `_isLocalCaptureArmed()` 使读题短时回声保护窗内 `localCaptureActive` 保持稳定不闪烁（`asrActive` 仍严格 `false`）；
   - `getState()` 暴露 `echoGuardRemainingMs` 提升可观测性。
4. `frontend/app.js`：`voice.request_local_capture` 在 `state.voiceRouter` 已就绪时同步执行 `requestLocalCapture("stage_mic_tap")`，零多余微任务延迟。
5. `frontend_tests/test_goal1153_ai_call_vs_local_mic_e2e.py`：不降低任何断言强度，补齐跨 iframe `postMessage` 文案同步与 `echoGuardRemainingMs === 0` 确定性等待。
6. `frontend_tests/test_goal1166_blob_err_and_voice_echo_guard_e2e.py`：新增先红后绿回归套件，覆盖 `NotAllowedError` + 连续切段 0 `ERR_FILE_NOT_FOUND`、`SpeakVoiceRouter` 冷却窗硬不变式、以及 `file://`/`javascript:` 恶意 `audio_url` 安全拦截。

## 3. 验证与上线标准
- 重编 `frontend/dist/*` 并通过 `tools/build_frontend.py --check` 与全部静态护栏；
- 新增 `test_goal1166` 先红后绿、`test_goal1153` 本地连续 3 轮全绿、GitHub PR 全量 CI（backend + 8 分片 E2E + e2e-summary）100% 绿；
- Squash 合入 `master`、等 GHCR 镜像构建成功、`tools/build_site_zip.py` + `tools/verify_site_release.py` 强校验并发布至正式永久站 `https://kids-island.tonglu.ai/`，双视口与 `#865` 活体语音实测通过且 `/data/kids.db` 零污染。
