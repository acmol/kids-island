# 目标 #1046：重复故障深度反思与防复发护栏设计（七期 V27~V30 + 四期 E15~E17）

## 1. 触发背景与并发防冲突边界
- **触发来源**：平台 `master_check_plan` 重复故障硬护栏（`repeated_fault_alerts`），在六期语音防线 `#1018`（`V23~V26`）与三期窄屏防线 `#1036/#1037`（`E11~E14`）刚刚清零债务上线后，近 14 天两类故障集群仍各漏出新事故：
  1. `voice_site_wakeup`（近 14 天 11 次，最新 `#1043`）：真机通话在首页 `stage=companion` 语音说「帮我打开编程游戏」卡住 30 秒无响应，且 `site_agent_get_state` 仅返回 `{"stage":"companion"}`、`interactive_actions: null`；
  2. `topic:修复启蒙/发现的`（近 14 天 4 次，最新 `#1040`）：v88 午间巡检在 `352×626` 显式关麦态揪出 `speak_quest` 关麦黄条 `.fallback-note` 向下压盖底栏 `.dock` 10px 且上方 `#heard-bubble` 文案自相矛盾；以及未保分 / 示范局通关（`stars_awarded == 0`）时底部波波字幕误报「拿到 N 颗星星」。
- **并发防冲突铁律**：并行任务 Task 3070（`#1043`）与 Task 3071（`#1040+#1044`）正在修复业务代码。本目标**零修改业务展示/路由/模板/提示词/结算源码**，仅落地独立反思文档、七期/四期静态防复发守卫脚本、棘轮基线 JSON、后端契约与变异击杀单测、Playwright 双窄屏/语音导航/字幕一致性 E2E 以及 CI 接线。

## 2. 架构设计（双防线 + 棘轮基线 + 双层变异击杀）

### 2.1 七期语音导航、状态入口与结算字幕一致性静态守卫（`tools/check_voice_wakeup_v7_guardrails.py` · V27~V30）
- **`V27_VOICE_NAV_STAGE_REACHABILITY_AND_SCHEMA`**：
  1. 校验 `site.json` 中 `navigate_stage.input_schema.properties` 核心导航入参（`query`/`template`/`lesson_id`/`kind`）全部带非空 `description`；
  2. Python AST 扫描 `backend/app/main.py` `_find_lesson_for_agent_navigate` 的 `query_template_aliases` 字典，强制覆盖全学科口语导航词矩阵（本次实验额外揪出 `数学`/`语文` 缺失导致 `数学游戏`/`语文游戏` 404 或错路由到 `science_lab`）；
  3. 校验 `frontend/js/supai-sdk-bridge.js` 与 `frontend/js/sdk-actions.js` 完整注册并实现 `navigate_stage` / `click_stage_action` / `get_stage_actions`。
- **`V28_STATE_EXPOSES_EXECUTABLE_ENTRYPOINTS`**：
  1. 扫描 `frontend/js/supai-sdk-bridge.js` `api.create({ getState })` 与 `frontend/js/sdk-context.js`，禁止把丢弃 `interactive_actions` 的 200 字 Push 裁剪器直接裸绑给 `site_agent_get_state`；
  2. AST 扫描 `backend/app/main.py` `agent_state`（`/api/agent/state`），强检 `interactive_actions` 必须保留 `shell:home`、`shell:lessons` 兜底入口；
  3. 校验 `frontend/js/voice-stage-bridge.js` `collectShellActions` 在 `stageKind === "companion"` 时收集首页快捷卡与全局壳层入口。
- **`V29_SUBTITLE_SETTLEMENT_CONSISTENCY_STATIC`**：
  1. AST 扫描 `backend/app/director.py` `DirectorEngine.handle_signal("lesson.completed")` 与 `backend/app/ai.py` `MockProvider.on_signal("lesson.completed")`，强制读取并校验 `stars_awarded`、`tainted_by_ai`、`play_mode`，严禁仅按理论 `stars` 播报「拿到 N 颗星星」；
  2. 校验 `backend/app/main.py` `_handle_result` 派发 `lesson.completed` 时透传上述真相字段。
- **`V30_V7_GUARDRAIL_SELF_INTEGRITY`（严格零债务）**：
  - 必检文件存在性、CI 接线、配套 E2E 覆盖且严禁未标注 `wait_for_timeout` / `time.sleep`（对齐 `#1018` V25）。

### 2.2 四期跨模板窄屏非按钮提示块与关麦文案一致性静态守卫（`tools/check_experience_quality_v4_guardrails.py` · E15~E17）
- **`E15_PORTRAIT_STAGE_SCROLL_AND_NOTICE_OVERFLOW`**：
  - 扫描全仓 26 个模板源码 CSS：
    1. 拦截竖屏/窄屏 `@media` 下外层垂直舞台列容器（`.sq-stage`、`.*-stage` 等）设 `flex-direction:column; justify-content:center; max-height:100%` 却缺 `overflow-y:auto|scroll`；
    2. 拦截非按钮提示块（`.fallback-note` / `.heard-bubble` / `.phys-alert` / `.*-banner` / `.*-note` / `.toast` 等）设 `overflow:hidden` + `white-space:nowrap`/`height:Npx` 静默裁切。
- **`E16_VOICE_OFF_COPY_CONSISTENCY_STATIC`**：
  - 扫描同时含 `#voice-fallback` 与 `#heard-bubble` 的语音互动模板，强检 `syncCallUi()` 在关麦/禁麦分支必须同步收敛 `#heard-bubble` 文案，严禁与「语音已关闭」同屏矛盾。
- **`E17_V4_NON_BUTTON_COLLISION_E2E_INTEGRITY`（严格零债务）**：
  - 校验四期窄屏 E2E 必须覆盖 `352×626` / `390×844` 双视口、显式关麦态触发、通用非按钮提示块 `dockOverlapNotices` 审计及 CI 接线。

### 2.3 棘轮基线与 CI 集成
- `tools/voice_wakeup_v7_baseline.json`（登记 6 条当前 `origin/master` 并行存量，归属 `#1043` / `#1040`）与 `tools/experience_quality_v4_baseline.json`（登记 2 条 `speak_quest` 存量，归属 `#1040`）：默认模式允许存量减少/归零（自动标记 `RETIRED DEBT`），阻断一切新增违规；待业务 PR 合入后可一键切 `--strict-no-debt` 永久锁死 0 债务。
- `.github/workflows/backend-tests.yml` 新增两个必填门禁步骤；`frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py` 由 `tools/e2e_shards.py` 自动均衡纳入 4 分片 `frontend-tests` CI。
