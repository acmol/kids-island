# 目标 #1125 验收文档：十期语音播报防复发护栏（VB1~VB6）与端到端契约测试

## 1. 验收项对照
1. **14 天 14 次故障深度复盘**：`docs/postmortems/goal-1125-voice-broadcast-14-faults-reflection.md` 完整包含 14 次演进表、`#662` 引入 commit 与时间线、`#669` 真实生产日志（Task `#3194` + `supai-web-1` 63/66 条实测）及本地 Chromium 复现输出、5 大漏测盲区与清债路线。
2. **十期静/契约棘轮护栏（`VB1~VB6`）**：
   - `python tools/check_voice_broadcast_guardrails.py` 在仓库上返回 `exit 0`（`blocking=0`，`VB1/VB2/VB6` 严格 `tracked_debt=0`）；
   - `python tools/check_voice_broadcast_guardrails.py --strict-no-debt` 在 `#1122` 合入前精准捕获全部 7 项现网真实债务（`exit 1`），证明护栏真实有效；
   - `.github/workflows/backend-tests.yml` 已接入 CI 必跑。
3. **反向变异击杀与安全验证**：
   - `pytest backend/tests/test_goal1125_voice_broadcast_guardrails.py -v` 全绿，覆盖 `VB1~VB6` 全部 6 组临时副本变异击杀、生产真实慢样本回放以及 `/api/tts` 令牌隔离/SSRF/输入边界安全实测。
4. **端到端真浏览器必跑契约 E2E**：
   - `pytest frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py -v` 全绿（零未标注固定等待，且绝不吞掉 `audio.play()` reject）；
   - `python tools/e2e_shards.py --verify --total 8` 确认新 E2E 自动进入 8 分片 CI；
   - 桌面 `1280×800` 与手机竖屏 `390×844` 双视口脱敏截图可读且与测试证据一致。
5. **全量 CI 与线上只读核验**：
   - GitHub PR 上 `backend-tests` 与 `frontend-tests`（8 分片 + summary）全绿；
   - 对启蒙岛正式站 `https://kids-island.tonglu.ai/` 完成只读浏览器观测核验，物理真机硬件限制如实记入未验证项。
