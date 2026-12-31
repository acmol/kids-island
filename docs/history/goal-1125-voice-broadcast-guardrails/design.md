# 目标 #1125 设计文档：十期语音播报性能、可靠性与禁绕大模型防复发护栏（VB1~VB6）

## 1. 设计目标与正交分层
前九期护栏（`V1~V35`、`VA1~VA6`、`K1~K5`）主要守护语音建连、字幕通道纯度、模板语音覆盖与三通道语义路由；第 14 次故障 `#1122` 暴露出缺失的正交维度——**播报传输性能预算、播放可靠性状态机与防假绿灯测试契约**。

十期护栏（`VB1~VB6`）设计为与九期完全正交的独立防线：
1. **声明式契约真相源**（`tools/voice_broadcast_perf_contract.json`）：将首声延迟、缓存命中延迟、音频压缩格式、载荷字节上限、后端单条缓存下限、解码波形 RMS 下限、看门狗阶段分离、共享播放器复用与反假绿灯测试规则统一声明，避免散落硬编码。
2. **静态 + 契约 + 棘轮检查器**（`tools/check_voice_broadcast_guardrails.py` + `tools/voice_broadcast_baseline.json`）：
   - 零冲突对接并行在跑的 `#1122`（Task `#3324`）：精确登记 6 条待 `#1122` 清零的现网缺陷与 1 条 `#1108` 既有假绿灯债务，默认棘轮模式 0 扩张、`--strict-no-debt` 全量阻断；
   - 提供 `evaluate_broadcast_sla(contract, sample)` 纯函数，支持线上真实生产样本回归回放。
3. **后端单测 + 全量反向变异击杀 + 安全真测**（`backend/tests/test_goal1125_voice_broadcast_guardrails.py`）：对 `VB1~VB6` 每条规则分别构造独立临时副本变异并验证 100% 击杀，并实测 `/api/tts` 令牌隔离/SSRF/输入边界。
4. **端到端真浏览器必跑契约 E2E**（`frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py`）：经 `tools/e2e_shards.py` 自动动态纳入 CI 8 分片必跑，覆盖未连麦 `sentence_builder` 自动读题、0 绕大模型、真实解码 RMS > 0.2、首声延迟与缓存命中、连麦/未连麦双态切换、真实 `NotAllowedError` 拒播暴露与手势补播、高频单飞行抢占与盲听脱敏。

## 2. 零冲突文件边界
本设计严格不触碰 Task `#3324` 占用的运行时源码（`backend/app/main.py`、`frontend/app.js`、`frontend/js/*`、`frontend/dist/*`、`templates*/*`），确保两路 PR 可任意顺序无冲突合入。
