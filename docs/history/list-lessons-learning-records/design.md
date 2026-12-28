# 目标 #982 设计文档：`list_lessons` 课程列表天然返回逐关学习记录与防重推荐

## 1. 背景与用户原话
> 来源：2026-12-28，由「小小AI启蒙岛 助手」Task #2100 转达
> - 「不是，这一关我早都玩过了，你为什么老是给我重复的弄玩过的游戏呢？ 这个你跟主控说一下吧。 玩过没玩过，你得标记清楚啊。」
> - 「这个我我觉得 就我觉得天然就应该去，获得课程列表的时候，就应该天然要有，一起要拿到这个学习的这个记录。 不能单独的接口去查。」

### 根因
1. `GET /api/agent/lessons`（站点工具 `list_lessons`）此前仅返回静态课程目录与动态关元数据，完全未关联 `results` / `game_sessions` 表中的当前孩子学习记录；
2. `POST /api/agent/navigate` 按 `query` / `template` 模糊寻课时始终取首个匹配项（如搜“迷宫”反复落入已玩首关）；
3. `GET /api/courses/{pack_id}/catalog` 携带 `profile_id` 时未附带逐关学习记录，且前端选课抽屉将“已进入玩过但未拿星”的关卡误显为“还没玩过”；
4. `site.json` 与三处 `system_prompt` 缺少逐关学习状态字段说明与“有未玩关时严禁重复推荐已玩关”规则。

## 2. 核心设计方案

### 2.1 统一逐关学习记录聚合引擎（`backend/app/scoring.py` + `backend/app/db.py`）
- **零破坏索引升级**：在 `db.py` 幂等追加复合索引 `idx_results_profile_lesson(profile_id, lesson_id, id DESC)` 与 `idx_game_sessions_profile_lesson(profile_id, lesson_id, started_ts DESC)`，不修改表结构、不清空 `/data/kids.db`。
- **单次查询 O(N) 内存聚合（`lesson_learning_records(conn, pid)`）**：
  - 仅查询当前 `profile_id` 且 `play_mode='normal'` 的 `results` 与 `game_sessions`（纯波波示范 `play_mode='demo'` 不污染孩子已玩状态）；
  - 兼顾 `/data/kids.db` 存量历史记录：`results` 中 `pack_id=''` 的老格式记录按 `lesson_id` 自动兜底归并，与 `game_sessions` 通过 `game_session_id` 去重合并，确保“单次进关 + 结算”准确记 `play_count = 1` 不双计数；
  - **三态明确口径**：
    - `unplayed`（`played=false, passed=false, completed=false`）：尚无正常游玩或结算记录；
    - `played_not_passed`（`played=true, passed=false, completed=false`）：曾进入游玩（如多小关迷宫中途退出）、低分未达标（`<40` 分 / `0` 星）或 AI 协助/注入局；
    - `passed`（`played=true, passed=true, completed=true`）：至少一次独立正常结算（`play_mode='normal' AND tainted_by_ai=0`）达到通关线（`stars>=1` 即 `score>=40`）。

### 2.2 `GET /api/agent/lessons`（`list_lessons`）天然返回与防重排序
- 单次调用即自动解析当前孩子（显式 `profile_id` 严格校验归属、跨账号 404；省略 `profile_id` 自动解析当前账号默认孩子）；
- 每门课同时附带结构化 `learning_record` 对象与顶层直读字段（`play_status`, `played`, `passed`, `completed`, `play_count`, `best_score`, `best_stars`, `last_score`, `last_played_at`）；
- 顶层返回 `profile_id`、`progress_summary`（全集匹配统计：`total_matched`, `unplayed_count`, `played_not_passed_count`, `passed_count`, `played_count`, `all_played`, `all_passed`）、`status_legend` 与 `recommendation_hint`；
- 支持可选白名单筛选 `play_status`（`unplayed` / `played_not_passed` / `passed` / `played`，非法值直接 422 且不反射用户输入）；
- 默认排序：`(家长 prioritized 优先, play_status: unplayed < played_not_passed < passed, 已通关按 best_stars 升序 + last_played_at 升序, 原顺序)`。

### 2.3 模糊导航防重 & 前端选课目录同步
- `POST /api/agent/navigate` 按 `query` / `template` 模糊选关时复用同一学习记录索引，优先选未玩过 → 已玩未通关 → 低星/最久未玩已通关；显式指定 `lesson_id` 时仍精确打开（支持主动复玩）；
- `GET /api/courses/{pack_id}/catalog` 当认证用户传入归属自己的 `profile_id` 时，为每门课附带轻量 `learning_record`，自动参与 `ETag` 哈希并切为 `private, no-cache, must-revalidate`；未传或越权 `profile_id` 绝不泄漏任何记录；
- 前端懒加载模块 `frontend/js/lesson-drawer.js` 同步读取 `learning_record`，区分呈现「还没玩过 / 已玩过（已玩 N 次 · 待通关）/ 已通关（最佳 N 星）」，首屏外壳 gzip 增幅仅 ~0.01 KB。

### 2.4 属主授权边界决策留痕（依据 2026-12-27 授权）
1. **全已玩/全通关兜底**：当某分类或全集全部已通关时，`list_lessons` 将低星与最久未玩关卡排在前面，并在 `recommendation_hint` 中提示助手先向孩子说明全通关，再建议换领域/进阶难度或冲三星；
2. **波波示范隔离**：`play_mode='demo'` 不计入孩子已玩，防止示范完导致孩子失去首玩推荐；
3. **前端徽章呈现**：选课抽屉卡片同步展示绿色「已通关」与橙色「已玩过」徽标，保持 UI 与助手认知一致。

### 2.5 工具定义与三处 `system_prompt` 同步
- 更新 `site.json` 中 `list_lessons` 的 `summary`/`desc`/`description`/`input_schema`；
- 同步更新 `backend/app/tonglu.py`、`site.json[agent].system_prompt`、`site.json[site_agent].system_prompt`，保持字节级一致且 ≤4000 字符（3956 字符）。
