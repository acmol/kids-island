# 目标 #982 验收文档：`list_lessons` 课程列表天然返回逐关学习记录与已玩/已通关标记

## 1. 验收范围
- 后端聚合引擎与索引：`backend/app/db.py`、`backend/app/scoring.py`
- 课程列表、模糊导航与目录接口：`backend/app/main.py`
- 工具定义与三处提示词：`site.json`、`backend/app/tonglu.py`
- 前端选课抽屉状态联动：`frontend/js/lesson-drawer.js`、`frontend/app.js`

## 2. 逐项验收清单
1. **单次 `list_lessons` 天然自带逐关学习记录**：
   - 调用 `GET /api/agent/lessons`（省略或显式传 `profile_id`）一次返回每门课的 `play_status`（`unplayed` / `played_not_passed` / `passed`）、`played`、`passed`、`completed`、`play_count`、`best_score`、`best_stars`、`last_score`、`last_played_at`、`learning_record` 及顶层 `progress_summary`/`status_legend`/`recommendation_hint`，无需另调任何单独接口。
2. **全部分类（含 `coding` `maze-stage-1`）实时落库与状态跃迁**：
   - 未玩 → `unplayed`；仅进入游玩（`game_sessions`）或低分/AI 协助局 → `played_not_passed`；独立达标通关（`stars>=1`）→ `passed`；单次进入+结算不双计数；`play_mode='demo'` 不误污染。
3. **存量 `/data/kids.db` 历史数据兼容**：
   - 老格式 `results`（含 `pack_id=''` 与无 `game_session_id`）直接聚合生效，不删表、不清数据。
4. **防重排序与模糊导航避重**：
   - `list_lessons` 默认按“家长重点方向 > 未玩 > 已玩未通关 > 已通关（低星/最久未玩在前）”排序；
   - `POST /api/agent/navigate` 模糊 `query`/`template` 寻课自动避开已玩/已通关关，显式 `lesson_id` 仍允许主动复玩。
5. **安全与隔离**：
   - 同账号多孩子档案隔离；跨账号传他人 `profile_id` 调 `/api/agent/lessons` 返回 404，调 `/catalog` 零泄漏；非法 `play_status`（含 SQLi/XSS）返回 422 且不反射载荷。
6. **契约、性能与前端双视口闭环**：
   - 三处 `system_prompt` 字节一致且 ≤4000 字符；`build_site_zip` + `verify_site_release` + 5 项静态门禁全绿；
   - 真实浏览器（桌面 1280×800 + 手机 390×844）验通 `maze-stage-1` 从「还没玩过」→「已玩过」→「已通关 · 最佳 3 星」闭环，0 console error / 0 pageerror / 0 水平溢出。

## 3. 自动化测试入口
- 后端专项：`pytest backend/tests/test_goal982_list_lessons_learning_records.py -v`
- 并发性能与关联回归：`pytest backend/tests/test_agent_api_performance.py backend/tests/test_goal971_parent_learning_prefs.py backend/tests/test_lazy_loading_and_cache.py -v`
- 双视口真实浏览器 E2E：`pytest frontend_tests/test_goal982_list_lessons_learning_records_e2e.py -v`
