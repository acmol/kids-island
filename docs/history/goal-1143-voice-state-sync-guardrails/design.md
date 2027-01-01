# 目标 #1143 架构设计与防复发护栏方案（第十一期 `VS1~VS7`）

## 1. 设计目标
针对 `voice_site_wakeup` 域近 14 天 17 次故障（重点覆盖 `#1134` 上线后集中爆发的 `#1142-A` 重开语音切课 409/家长区黏滞、`#1142-B` `hanzi-blocks-huiyi` 选课抽屉未关与冲刷、`#1144` `count_bond` 念算式「3+几=5」误放东西连点提交、`#1146` `hanzi_grade` 双声打架及语速禁调慢红线），建立**声明式契约 + AST/语义静态门禁 + 棘轮基线 + 后端状态机与安全单测 + 真浏览器 Playwright E2E + 反向变异 100% 击杀**的全链路防复发体系。

## 2. 架构边界与文件清单（与 `#1142/#1144/#1146` 严格零运行时冲突）
- **新增独立文件**：
  - `tools/voice_state_sync_nav_contract.json`：第十一期声明式契约真相源；
  - `tools/voice_state_sync_nav_baseline.json`：棘轮基线（仅锁定 `#1142/#1144/#1146` 正在修复的存量运行时债务，安全/语速/契约/自完备项严格 0 债务）；
  - `tools/check_voice_state_sync_nav_guardrails.py`：`VS1~VS7` 静态与语义守卫脚本；
  - `backend/tests/test_goal1143_voice_state_sync_nav_guardrails.py`：护栏单测、全规则临时副本反向变异击杀、FastAPI 真实往返状态机与安全边界单测；
  - `frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py`：本地真实 `uvicorn` + SQLite + Chromium 端到端契约回归（0 处未标注固定等待）；
  - `docs/postmortems/goal-1143-voice-state-sync-and-nav-guardrails-reflection.md`：深度复盘文档；
  - `docs/history/goal-1143-voice-state-sync-guardrails/design.md`：本设计文档；
  - `docs/acceptance/goal-1143-voice-state-sync-guardrails.md`：验收手册。
- **最小增量修改**：
  - `docs/design/voice-audio-wakeup-invariants.md`：追加第 9 节；
  - `.github/workflows/backend-tests.yml`：追加 `VS1~VS7` CI 必填门禁步骤。

## 3. 核心状态机不变量（`VS1~VS7`）
1. **同步不丢包不变量（`VS2`）**：`StateBridgeClient.syncNow` 在 `_syncInFlight` 时必须记录 `_pendingSync` / `_pendingForce` 并在 `finally` 补发，严禁静默丢弃 `voice_call_on` / `voice_call_off`；切换通话态双通道强刷 `/bridge/sync` 与 `/frontend/state`；前端经 SDK 发起 `navigate_stage` 前对齐语音态。
2. **双仓版本单调与去黏滞不变量（`VS3`）**：后端 `StateBridge` 防止旧快照/旧时间戳覆写新语音态；`/api/agent/state` 合并 `open_layer` 按较新源覆盖而非 `sb or hub` 黏滞 `parent_private`；409 拦截与 `parent_private` 场景提供结构化 `correction_hint`。
3. **切关留驻与防抽屉倒灌不变量（`VS4`）**：`applyCommand("stage.show")` 切入非 `companion` 关卡时自动关闭冲突非私密弹层（`lessons-layer` / `talk-layer` / `dress-layer` / `chest-layer`）；`openLessonDrawer()` 异步返回后校验导航代际，已切关则取消弹出。
4. **上行语音零误触不变量（`VS5`）**：非语音题型模板（特别是 `count_bond` / `flash_card` / `pattern_strip`）严禁监听裸语音分片提取首个数字即放东西或自动点击提交；`Kit.VoiceCall.on` 严禁 `init()` 重复叠加未清理；壳层派发 `voice.transcript` 严禁将流式中间态硬编码为 `isFinal: true`；算式/复述句必须排斥。
5. **单音频焦点互斥 + 语速禁调慢 + 安全底线不变量（`VS6`）**：收到 AI `assistant` 转写或说话态信号必须同步维护 `AudioArbiter` 保护态，杜绝本地读题与 AI 下行双声打架；锁死 `zh-CN rate >= 0.92`、`en rate >= 0.86`、禁新增 `< 0.95` 降速参数；严禁削弱 `#1010` 关麦 409 安全底线或泄露家长私密层信息。
6. **工程自完备与零脆弱等待不变量（`VS7`）**：门禁接入 CI、文档完备、新增 E2E 严格 0 处未标注 `wait_for_timeout` / `time.sleep`。

## 4. 回滚方案
本 PR 仅新增独立护栏脚本、契约/基线 JSON、测试与文档，零修改线上运行时逻辑。若需回滚，直接 `git revert <merge_commit>` 即可 100% 原子撤回，不影响线上 `kids-island.tonglu.ai` 运行与数据。
