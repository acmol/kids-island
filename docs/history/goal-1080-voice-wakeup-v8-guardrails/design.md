# 目标 #1080 设计记录：语音通话 / 托管站点唤醒与音频防复发八期护栏（V31~V35 + I1~I8）

## 1. 设计背景与约束
- 触发原因：`repeated_fault_alerts` 告警显示启蒙岛 `voice_site_wakeup` 域 14 天内发生 12+ 次故障，即使前 7 期（`V1~V30`）全部绿灯，仍持续出现 `#1052/#1060/#1061/#1064/#1079`。
- 并行隔离约束：本目标与在跑目标 `#1064`（PR #124，改动 70 个文件）、`#1065`（PR #122，改动 15 个文件）、`#1069`、`#1079` 并行推进，设计上采用**零业务文件冲突的增量护栏架构 + 棘轮基线追踪存量债务**，严禁触碰热点业务文件与 `frontend/dist/` 产物。

## 2. 核心架构方案
1. **运行时统一不变量校验模块（`frontend/js/audio-arbiter-invariants.js`）**：
   - 纯按需 ESM 模块（0 字节首屏回流，完全不触碰 `frontend/app.js` 与 `frontend/dist/`）；
   - 固化 `I1~I8` 8 条状态机硬不变量，提供 `evaluateAudioArbiterInvariants`、`assertAudioArbiterInvariants`、`createArbiterTransitionProbe`。
2. **八期静态与契约门禁（`tools/check_voice_wakeup_v8_guardrails.py` + `tools/voice_wakeup_v8_baseline.json`）**：
   - `V31` 四层动作协议闭环校验（覆盖 `#1064` `unknown_action:stage.act` 盲区）；
   - `V32` 全量 23 模板音频仲裁合规与 `read_aloud` 矩阵；
   - `V33` 切关原子清理、`AudioArbiter` 延迟队列防诈尸、`audio.js` 延迟门控与不变量模块完整性；
   - `V34` 托管站点反代双通道 `client_secret`、关麦 409、防 `frontend_eval` 回流、单 WS 互斥与 401 分类；
   - `V35` 八期自完备、CI 接线、复盘/防坑文档完整性与新增 E2E 零固定等待。
3. **测试与 CI 闭环**：
   - 接入 `.github/workflows/backend-tests.yml`；
   - 配套后端单测 + 全规则反向变异击杀 + 反代鉴权安全测试（`backend/tests/test_goal1080_voice_wakeup_v8_guardrails.py`）；
   - 配套真浏览器 Playwright E2E 状态机压力测试 + 双视口切关与字幕切换回归（`frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py`）。

## 3. 存量债务清零衔接
`tools/voice_wakeup_v8_baseline.json` 精准登记 9 条既有存量债务（7 条归属在跑 PR #124/`#1064` 与 `#1079`，2 条为本轮 Chromium 实测新发现的 `audio-arbiter.js` / `audio.js` 竞态隐患），对任何新增违规 0 容忍阻断；待并行 PR 合入与小步清债后自动归零并切 `--strict-no-debt`。
