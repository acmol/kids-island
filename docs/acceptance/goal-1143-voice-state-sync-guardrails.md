# 目标 #1143 验收手册（第十一期 `VS1~VS7` 防复发护栏）

## 1. 本地与 CI 验证命令
```bash
python tools/build_templates.py --check
python tools/build_frontend.py --check
python tools/check_voice_state_sync_nav_guardrails.py
python tools/check_voice_state_sync_nav_guardrails.py --json
pytest backend/tests/test_goal1143_voice_state_sync_nav_guardrails.py -v
pytest frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py -v
```

## 2. 核心验收清单
- [ ] **引入链与盲区复盘**：`docs/postmortems/goal-1143-voice-state-sync-and-nav-guardrails-reflection.md` 覆盖 `#1142-A`、`#1142-B`、`#1144`、`#1146` 四大故障链的精确引入 commit（完整 SHA 与时间线）、真实改前复现输出及 10 期 52 条既有护栏盲区矩阵。
- [ ] **静态与语义护栏 `VS1~VS7`**：`python tools/check_voice_state_sync_nav_guardrails.py` 退出码 0，严格锁死安全/语速/契约/自完备零债务，棘轮精准锁定并行在途债务（待 `#1142/#1144/#1146` 合入后可 `--strict-no-debt` 全零通过）。
- [ ] **反向变异 100% 击杀**：`test_goal1143_voice_state_sync_nav_guardrails.py` 中覆盖 `VS1~VS7` 的全部临时副本反向变异（包括调慢语速、破坏算式误触检查、破坏同步队列检查、破坏 `open_layer` 合并检查、削弱关麦 409 安全底线、引入固定等待）全部红灯击杀。
- [ ] **真浏览器契约 E2E**：`test_goal1143_voice_state_nav_and_transcript_e2e.py` 在本地真实 `uvicorn` + SQLite + 无头 Chromium 全绿，严格 0 处未标注 `wait_for_timeout` / `time.sleep`。
- [ ] **安全与语速底线**：验证家长区脱敏零泄露、关麦 409 底线不退化、跨端伪造 `client_secret` 409 拦截、语速基线 `zh >= 0.92` / `en >= 0.86` 未被动慢。
- [ ] **测试环境边界**：严禁使用 `test.simishu.ai` 或调用 `acquire_test_env`（本 PR 无运行时业务代码变更，适用【测试环境豁免】并附本地真实服务 + Chromium E2E 实测与脱敏截图）。
