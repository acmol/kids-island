# 目标 #821 验收文档：去掉「网站播报开关」、轻音效保留与单一音频仲裁

## 验收范围
1. **彻底移除「网站播报开关」**：
   - 页面 DOM 不存在 `#btn-voice`、`[data-testid="voice-toggle"]` 及任何手动切换网站播报开/关的控件；
   - `SubtitleTrack.prototype.toggleVoice` 已彻底移除；
   - 手机端（390×844）与 iPad 横屏（1024×768）无横向溢出、无新增常驻占空间行/横幅。
2. **轻提示音效（SFX）独立保留**：
   - 语音通话活跃及 AI 说话期间，`sfx.enabled === true`，交互仍正常触发短促轻音效，并自动轻柔闪避增益（`0.2 < mixGain < 0.8`），绝不哑巴。
3. **人声通道单一仲裁（`AudioArbiter`）与零叠音**：
   - 通话待命（`listening`）下进入关卡（如 `story_theater`）或点击小喇叭，本地非 AI 播报正常发声；
   - AI 开口说话（`speaking`）或用户开口打断（`user_speaking` / `onLocalSpeechInterrupt` / 用户转录 / 假麦克风正常音量语音能量）时，毫秒级打断全部本地播报并清空排队队列，硬不变式 `maxConcurrentSpeakers <= 1`、`overlapViolations === 0`；
   - AI 说话期间新的自动导语让路不叠音，盲听 `essentialPrompt` 单槽错峰排队待 AI 说完自动补播，用户打断立即清空；
   - 看门狗超时兜底：模拟播报挂死不触发 `onend`/`onerror`，看门狗到期自动自愈（`watchdogRescues >= 1`、`localSpeech.speaking === false`）且 0ms 释放上行麦门控不锁死收音。
4. **`localSpeech` 状态同步给 AI 助手波波**：
   - `getSnapshot()`、`SDK pushState`、`GET /api/profiles/{pid}/frontend/state`、`window.__kidsIsland.getState().localSpeech` 均包含 `{ speaking, currentText, lastSpokenText, endedAt, source }`；
   - 向后兼容调用 `sdk.reportLocalSpeechStart/End`（如存在）；
   - 盲听模式 `localSpeech` 严格脱敏零泄题，且过滤敏感凭证；
   - `site.json` 与 `backend/app/tonglu.py` 三处 `system_prompt` 一致、包含 `localSpeech` 协同规则且 `<= 4000` 字。
5. **自动化测试、反向变异与 CI**：
   - `frontend_tests/test_goal821_audio_arbiter.py`（前端 ES 模块单测 + Playwright 假麦克风正常音量 WAV 双视口 E2E + 安全校验）全绿；
   - `frontend_tests/test_voice_call_mute_regular_tts.py`、`frontend_tests/test_goal745_hanzi_guide_and_voice_gate.py`、`frontend_tests/test_goal812_voice_sdk_error_status.py` 与全量既有前后端测试零回归；
   - 至少 1 项真实代码级先红后绿反向变异验证；
   - `python3 tools/build_templates.py --check` 通过；
   - PR 提交至 `acmol/kids-island`，云端 CI 全部绿灯且 `mergeable_state=clean`。

## 自动化测试清单
- `frontend_tests/test_goal821_audio_arbiter.py`
- `frontend_tests/test_voice_call_mute_regular_tts.py`
- `frontend_tests/test_goal745_hanzi_guide_and_voice_gate.py`
- `frontend_tests/test_goal812_voice_sdk_error_status.py`
- `backend/tests/test_voice_agent_bridge.py`
- `python3 tools/build_templates.py --check`
