# 目标 #1146 验收文档：启蒙岛本地朗读与 AI 语音双声互斥协调（严禁调慢语速）

## 1. 用户原话与红线
- **投诉原话**（2027-01-01 10:02 UTC，Task #3194 转达）：
  > 「没有，它是两个不同的那声音没调好，它两个人在打架，两个人呀。」「点 AI 语音。……这你让小朋友干什么呢？」
- **更正原话**（2027-01-01 10:03 UTC，最高权威）：
  > 「我觉得语速太快不是啥问题，就是两个打架是问题。你不要最后把语速给我调慢了。」
- **绝对红线**：
  1. 严禁调慢 AI 语音或本地朗读语速（`frontend/js/audio.js` 保持 `u.rate = isEn ? 0.86 : 0.92`，`templates_src/kit.js` 保持 `u.rate = 0.88`，`/api/tts` 无降速参数）。
  2. 保持用户界面零变化（iPad 1024×768 与手机 390×844 均维持 14 控件、0 新增按钮/开关/技术术语）。

## 2. 根因与引入 Commit 溯源
- **引入 commit**：`3dbdd39bebe7cc7170f6a88cf927583f0c795bcf`（PR #149，2027-01-01 06:55:47 UTC 合入，v123 于 06:58:02 UTC 部署上线；3 小时后于 10:02 UTC 首次触发站长投诉）。
- **5 处技术根因**：
  1. 平台 `site-sdk.js` 推完音频帧后提前发 `state="listening"`，但浏览器 `AudioEngine` 仍有 `engine.activeSources > 0` 尾音在播；旧代码未探测 `activeSources`，直接放行本地读题导致正面叠音。
  2. `extractSdkSpeakerFlags` 漏读 `vs.localSpeech.aiSpeaking`、`vs.localSpeech.userSpeaking` 与 `state="hearing"`。
  3. `onTranscript(role="assistant")` 仅中断当前本地播报，未锁定 AI 说话保护窗，导致 `hanzi_grade` 260ms 自动读题在首帧音频抵达窗口冲出抢话。
  4. `onLocalSpeechInterrupt({ reason: "ai_speaking" })` 被误判为 `userSpeaking` 1.2s 脉冲，而非锁定 `aiSpeaking` 尾音排空监控。
  5. 线上 `site-sdk.js` 暂无 `stopPlayback` 钩子，AI 播报中用户主动点读未转入单槽排队，且 `AudioArbiter.setAiSpeaking(true)` 重入时误清空已排队请求；`hanzi_grade` 快切字卡旧 `Kit.later` 自动读题定时未清理。

## 3. 核心修复方案
1. `frontend/js/supai-sdk-bridge.js`：补齐 `extractSdkSpeakerFlags`；新增 `probeLiveSpeakerState()` 实时探测 `engine.activeSources` / `localSpeech.aiSpeaking` / `assistant` 字幕保护窗；新增 80ms 轻量尾音排空监视器 `_syncAiDrainWatch()`（空闲零开销）与 `noteAssistantTranscript` / `noteAiInterrupt` / `noteStopPlayback` / `setLocalSpeechMonitor`；`requestAiYieldForLocalSpeech` 仅在确实调通 `stopPlayback` 时同步清除 AI 态。
2. `frontend/js/audio-arbiter.js`：注入 `isExternalBusy` 实时硬件探测；修复 `setAiSpeaking(true)` 重入误清 `_deferredPrompt`；支持 `deferWhenAiSpeaking` 单槽最新覆盖排队。
3. `frontend/js/audio.js` & `frontend/js/platform-tts.js`：新增 `_prePlayYielded()` 最终起播前音频焦点门禁，拦截 24ms `speechSynthesis` 延迟与异步 `/api/tts` 飞行期间的 AI 抢入竞态。
4. `frontend/app.js`：接线 `isExternalAudioBusy`、`onLocalSpeechInterrupt` AI 分流、`onTranscript(assistant)` 保护窗、本地播报期间 AI 帧监测，以及无 `stopPlayback` 钩子时用户主动点读平滑排队避让。
5. `templates_src/hanzi_grade.src.html`：增加 `scheduleAutoSpeak` / `clearAutoSpeak` 防止快速切字卡/切阶段时旧 260ms 延迟自动读题叠加。

## 4. 平台侧分界建议（不跨仓混改）
- 当前 `acmol/supai` 仓 `supai/web/site_sdk_src/70-sdk-core.js` 未导出 `stopPlayback()` 钩子，且服务端切 `listening` 时未等待 `AudioEngine.sources.size === 0` 再切状态；本次已在 `acmol/kids-island` 侧通过 `getAudioDiagnostics().engine.activeSources` 实时探测与排队避让彻底根治双声打架，后续如平台 `site-sdk.js` 导出 `stopPlayback()` 钩子，启蒙岛侧已做好特性检测自动接入。

## 5. 回归验证与回滚
- 单测与变异守卫：`backend/tests/test_goal1146_audio_mutex_and_rate_guard.py`
- 真浏览器 Playwright E2E：`frontend_tests/test_goal1146_audio_mutex_e2e.py`
- 回滚方案：如上线后需回退，直接调用 `rollback_site(site_id="c6a10e8f-ff03-465b-94ca-3adf9a3e682a", to_version=123)` 或 revert 本 PR 即可秒级回滚，不影响 `/data/kids.db`。
