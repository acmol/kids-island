# 目标 #1151：全面盘点并去掉启蒙岛各类体验关（设计文档）

## 1. 背景与用户原话
- 用户原话（2027-01-01 13:20Z，属主 Web）：
  1. 「一些体验关卡有点影响体验，比如走迷宫，上来搞个复杂的体验关，把小朋友都搞郁闷了」
  2. 「正常来说，去掉体验关吧」
- 根因定位：
  - `courses/island/course-pack.json` 仍沿用阶段 2 历史名称「小小AI启蒙岛 · 体验课」，并在顶部保留第 1 周「欢迎来到启蒙岛」（5 节演示关）与第 2 周「通用模板试玩周」（9 节试玩关），共 14 节早期体验/试玩关；
  - 其中 `island-tpl-maze`（积木走迷宫试玩关）排在正式《编程积木冒险岛》`maze-stage-1` 与 `age-4-5/w01-coding-maze` 之前，且第 2 小关直接是 7 步右转+左转 S 形双转弯（`["S.#", "#..", "#.G"]`）；
  - `templates_src/block_maze.src.html` 内置兜底 `DEFAULT_LEVELS[0]` 同样为 `["S.#", "#.#", "#.G"]`；
  - `frontend/app.js` 默认选中 `island`（「体验课」）且快捷入口硬编码了 `island-count`，后端语音秒切默认 `island` 优先于 `age-4-5`。

## 2. 方案
1. **彻底移除全部 14 节早期体验/试玩关与「体验课」标签**：
   - 清空 `courses/island/course-pack.json` 静态 `weeks`（保留全部 77 个正式专题周 `courses/island/weeks/*.json`，共 365 节正式课），将包名更新为「小小AI启蒙岛 · 专题闯关」；
   - 将 `templates_src/block_maze.src.html` 的 `DEFAULT_LEVELS` 改为纯直线友好首关（`S.G` / `S..G`），严格保留 `#1149` 卡关实时操作试玩辅助功能；
   - 将前端默认选课包与后端语音导航优先级调整为 `age-4-5`（4～5 岁 12 周正式启蒙课）优先于 `island`（专题闯关），清理 `frontend/app.js` 与 `frontend/js/lesson-drawer.js` 对 `island-count` / `恐龙蛋` 的硬编码。
2. **历史进度与旧链接平滑重定向（零 404 / 零白屏 / 零数据破坏）**：
   - 在 `backend/app/courses.py` 定义 `RETIRED_TRIAL_LESSON_REDIRECTS` 与 `resolve_retired_trial_redirect`，覆盖全部 14 个已下线体验关 ID 映射至对应模块友好正式第 1 关；
   - 在 `/api/courses/{pack_id}/lessons/{lesson_id}`、`/api/stage/navigate`（含 `/api/agent/navigate`）、`/api/profiles/{pid}/lesson-result` 与 `/api/profiles/{pid}/stage/state` 统一平滑回退（严格保留家长屏蔽 403 权限校验），并纳入 `is_retired_lesson_spec` 禁止动态重建；
   - 不删改 `/data/kids.db` 历史学习记录。
3. **边界与零误伤**：
   - 严格保留 `#1149` `block_maze` 卡关实时操作试玩辅助功能；
   - 同步更新 `tools/check_block_maze_semantics_guardrails.py`（全仓正式 `block_maze` 子关由 80 调整为 78，BMS1~BMS6 严格零债务不变）及受旧体验关 ID 影响的既有测试。
