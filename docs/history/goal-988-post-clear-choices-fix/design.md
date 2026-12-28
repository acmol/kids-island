# 目标 #988 设计记录：修复启蒙岛通关后三关推荐面板缺失与全站模板统一覆盖

## 1. 背景、用户原话与精确溯源
- **用户原话（小小AI启蒙岛 助手 Task 2100，2026-12-28）**：
  - 「但我觉得有点奇怪啊，不是应该现在默认下来下面会呃会推荐我三个新游戏吗？你怎么现在没有推荐呀？」
  - 「通关后不应该推荐三个新新游戏吗？第一个是那个，第一个是原游戏的升级版本，后两个是别的游戏。」
  - 「这个我我不是之前专门让你加过那个，每次通关之后要有三个推荐。啥时候又被改没了呀？谁给他改没了？」
  - 「首页也应该要有那个推荐的。推荐功能啊，首页怎么现在也没有推荐了？啥？到底是哪个 commit 把这个推荐给整个都关了呀？」（2026-12-29 00:12 补充转达）
- **Git 历史精确溯源（`0a61982..HEAD`，v64 → v68）**：
  - `git diff 0a61982..HEAD -- frontend/js/daily-quest-overlay.js` 为 0 行变更，v64→v68 之间没有任何后续 PR 删掉或改坏 `renderPostClearChoices`。
  - **直接引入 Commit #1**：`0a6198217704e07b0ee835a6794d938a2d10c87a`（PR #78 / 目标 #962，合入时间 `2026-12-28 08:16:41 +0800`，上线为 v64）。`backend/app/main.py:1650` 将 `not js_injected` 误绑进 `next_choices` 触发门禁，导致本局只要助手调用过 `frontend_eval` 或 `site_agent_inject_js`，孩子正常通关时后端就静默不返回 `next_choices`（案例一 `w08-coding-classify` 23:18 根因）。
  - **直接引入 Commit #2**：`b0af8f8b6f81dd3497c9e96a2d749c48c9094a4b`（PR #21 / 目标 #714，合入时间 `2026-12-20 11:20:23 +0800`）。`frontend/app.js` 处理 `stage.show` 时遗漏对 `kind="template"` 重置 `state.gameSession`，`sdk-actions.js` 也未同步 `resp.game_session`，叠加后端 `_handle_result` 盲目信任前端传来的已 `superseded` 旧关 `game_session_id`，导致 `w08-coding-classify` 的 `js_injected=True` 污点经语音助手切关泄漏到下一关 `w09-coding-loop`，使新关即使未注入 JS 也被连坐吞掉 `next_choices` 并扣光星星（案例二 `w09-coding-loop` 23:24 根因）。
  - **直接引入 Commit #3（首页每日推荐区消失原因）**：`8847387eeb412406f51643904192bb0f42510a8b`（PR #67 / 目标 #925，2026-12-26 17:11 +0800）与 `17e1304b5bdd6f751453132b98e9dc45f6a250ad`（PR #57 / 目标 #864）在 `frontend/js/stage.js:494,502` 和 `frontend/app.js:1409,2873` 写死 `scene === "sleepy"` 跳过渲染首页每日推荐；叠加 `6b02246a`（PR #11）与 `fb07b7eb` 将护眼瞬态 `sleepy` 覆写进 `StageHub` 持久恢复态且 `closeRestScreen()` 关后未切回 `island`，导致线上 23:14 触发护眼后首页持续停留在 `sleepy`、首页 3 关推荐区消失。同时补齐 `reconcile_daily_quest_with_prefs` 对空 `slots_json="[]"` 自动重建兜底、`#btn-home` 回首页后端态同步防刷新回跳。
  - **缺口 #4 与 #5**：HTML 沙箱游戏经 `kids-island:game_finished` / `game-sessions/finish` 结算时未生成 `next_choices`；`GET /api/agent/state`（`get_stage_state`）与通关事件推送未暴露 3 个推荐槽位；`build_post_clear_choices` 尚未接入 #982 的 `lesson_learning_records` 三态防重（`unplayed < played_not_passed < passed`）。

## 2. 修复方案与核心决策
1. **解耦防刷星安全阀与通关三关推荐（`backend/app/main.py`）**：
   - `_handle_result` 生成 `next_choices` 的条件改为 `r.score >= 40 and play_mode == "normal"`；#714 防刷星安全阀（`js_injected` 默认 `stars_awarded=0`、`decision_status="default_zero_js_injected"`）与 `play_mode == "demo"` 不弹出推荐的逻辑均完整保留。
2. **端到端彻底阻断跨关 `gameSession` 污点泄漏（`stage.py` / `main.py` / `app.js` / `sdk-actions.js`）**：
   - `StageShow` 新增可选 `session_id` / `source_type`，`navigate()` 发出 `stage.show` 时附带新会话 ID；
   - 前端 `applyCommand(stage.show)` 对非 `html`/`companion`（即 `template`/`image`/`video`）在 `session_id` 变化或缺失时统一重置干净 `state.gameSession`，`syncLessonMetaFromResponse` 同步 `resp.game_session`；
   - 后端 `_handle_result` 拦截已 `superseded` 且归属不同旧关的过期 `game_session_id`，自动回退至当前关的活跃会话并写诊断告警日志，同时不影响同关内任何防作弊污点判定。
3. **全站所有模板 + HTML 沙箱统一覆盖与 #982/#971 联动（`daily_quest.py` / `main.py` / `app.js`）**：
   - `finish_profile_game_session` 在 `cleared=True` 且 `play_mode="normal"` 时同步返回 `next_choices` 并驱动前端展示同一 3 选 1 面板；
   - `build_post_clear_choices` 接入 #982 `scoring.lesson_learning_records`（`unplayed < played_not_passed < passed`）与 #971 家长学习方向偏好（重点多推/完全屏蔽不泄露）；
   - CI 新增全站 25 个模板通关钩子 + 全课程 3 选 1 静态/动态防复发护栏。
4. **语音助手状态可见性与通关推送同步（`bridge.py` / `main.py` / `game-finish-bridge.js` / `bridge.js` / `site.json`）**：
   - `StateBridge` 维护 `post_clear_choices`（通关时写入、切关或用户手动收起时清空），暴露在 `GET /api/agent/state` 顶层字段 `post_clear_choices` 与 `frontend_snapshot.post_clear_choices`；
   - `lesson.completed` 事件与前端 `game_finished` SDK 推送摘要附带精简 3 关槽位（①②③），严格守住 #917 200 字符 SDK Push 预算与 154KB 首屏壳体硬上限。
