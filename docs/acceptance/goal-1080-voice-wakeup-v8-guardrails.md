# 目标 #1080 验收文档：重复故障深度反思与防复发护栏八期（V31~V35 + I1~I8）

## 1. 验收范围
- 系统复盘近 14 天 12+ 次 `voice_site_wakeup` 故障（含 `#950/#987/#989/#1010/#1043/#1069` 等）并落地 `docs/postmortems/goal-1080-voice-site-wakeup-12-faults-reflection.md`。
- 落地开发者防坑架构约定 `docs/design/voice-audio-wakeup-invariants.md`。
- 落地独立运行时不变量校验器 `frontend/js/audio-arbiter-invariants.js`（`I1~I8` + 探针）。
- 落地八期静态门禁 `tools/check_voice_wakeup_v8_guardrails.py`（`V31~V35` + 棘轮基线 `tools/voice_wakeup_v8_baseline.json`）并接入 `.github/workflows/backend-tests.yml`。
- 落地后端单测与反向变异击杀测试 `backend/tests/test_goal1080_voice_wakeup_v8_guardrails.py` 及真浏览器 Playwright E2E `frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py`。

## 2. 验证检查项
1. **静态护栏与构建一致性**：
   - `python tools/build_frontend.py --check` 与 `python tools/build_templates.py --check` 全绿；
   - `V1~V30`（现有 6 套语音护栏）与 `V31~V35`（本期八期护栏）全绿，零新增阻断项；
   - `git diff --name-only` 与开放 PR `#122/#123/#124` 零重叠。
2. **反向变异击杀验证**：
   - 在临时目录副本中分别破坏 `V31`、`V32`、`V33`、`V34`、`V35` 对应契约，确认守卫均返回非 0 且精准命中对应规则 ID；
   - 在真浏览器中触发 `I1~I8` 违例与 `AudioArbiter.stopLocalSpeech` 漏清 `_deferredPrompt` 诈尸竞态，确认 `evaluateAudioArbiterInvariants` 与 `createArbiterTransitionProbe` 100% 精准捕获。
3. **安全验证**：
   - 敏感凭证（`Bearer` / `supai_session=` / `x-supai-token` / `parent_token`）与 `[say]` 前缀泄露必被 `I8` 阻断；
   - 真实 FastAPI TestClient 验证 `/api/stage/navigate` 反代剥离 Header 仅传 JSON body `client_secret` 正常放行（200），错误/跨端密钥稳定拦截（403）。
4. **双视口真实浏览器 E2E 与正式站验证**：
   - `1024×768`（iPad 横屏）与 `352×626`（手机窄屏）切关零字幕残留、通话态/关麦态字幕切换正常并附脱敏截图；
   - 云端 CI（`backend-tests` + `frontend-tests` 4 分片 + `e2e-summary`）全绿。
