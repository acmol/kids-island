# 目标 #1173 验收说明：重复故障深度反思与防复发护栏（启蒙岛语音交互与音频互斥三期）

## 1. 交付范围
- **深度复盘**：`docs/postmortems/goal-1173-voice-mutex-and-input-guardrails-reflection.md`（系统复盘 `#1143` 后 `#1144` 与 `#1146` 引入链、11 期既有护栏盲区及全仓 30 模板/27 前端模块盘点矩阵）。
- **残余漏洞精准修复**：
  1. `templates_src/english_phonics_lab.src.html`：移除裸 `window.speechSynthesis` 与可降速 `opts.rate`，统一收口至 `Kit.speak(spoken, "en-US", ...)`；
  2. `templates_src/kit.js`：独立态中英文语速统一严格保持 `0.88`（不降速）；`Kit.VoiceCall.on` 补齐同回调去重 + `opts.key` 命名槽替换；新增 `Kit.VoiceCall.matchExactCommand` 精确整句指令校验；
  3. `templates_src/science_lab.src.html` 及其余 9 个交互实验台模板：彻底移除 `science_lab` 听「太阳/下雨/转」等闲聊词自动调用 `currentLabCtrl.next()` 的误触漏洞；10 个模板统一升级为 `{ key: "stage_transcript" }` + `matchExactCommand` 防叠加防闲聊误触；
  4. `templates/stage_count.html`：补齐 `voice.call_state(voiceCallMuted=true)` 停播响应；
  5. 十一期 `VS2~VS6` 剩余 5 项在途债务彻底清零：`frontend/js/sdk-actions.js` 切关语音态对齐、`backend/app/main.py` 409 `correction_hint`、`frontend/app.js` `openLessonDrawer` 导航代际防倒灌、`tools/voice_state_sync_nav_baseline.json` 清零并切 `--strict-no-debt`。
- **十二期不可绕过门禁（`VM1~VM6`）**：
  - `tools/voice_mutex_input_contract.json`
  - `tools/check_voice_mutex_and_input_guardrails.py`（已接入 `.github/workflows/backend-tests.yml` `--strict-no-debt`）
  - `backend/tests/test_goal1173_voice_mutex_input_guardrails.py`（含 14 组反向变异击杀，覆盖 kit.js 0.88→0.86 降速击杀 + 409 `correction_hint` 实测）
  - `frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py`（真浏览器 Chromium 端到端回归，0 处未标注固定等待）
  - `docs/design/voice-audio-wakeup-invariants.md`（追加第 10 节）

## 2. 红线核验
- **严禁调慢语速**：`frontend/js/audio.js`（`zh=0.92 / en=0.86`）、`templates_src/kit.js`（`zh=0.88 / en=0.88`）、`templates/stage_count.html`（`0.88`）一字未调慢，且新增 `VM4` 全仓语速防调慢硬门禁锁死。
- **严禁使用 `test.simishu.ai`**：全流程未调用 `acquire_test_env` 或引用同路测试环境。
- **首屏壳层预算**：`shell_wire=147.99KB/154KB`（0 预警）。
