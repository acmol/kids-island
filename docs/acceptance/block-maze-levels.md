# 编程积木小游戏（`block_maze`）4 阶 24 关验收对照（目标 #687）

## 一、运行命令
```bash
# 1. 模板源码与构建产物一致性校验
python tools/build_templates.py --check

# 2. 全 24 关自动化求解器验证
python tools/block_maze_solver.py

# 3. 后端全量测试（含模块化加载、安全、Schema、全关卡可解性、反向变异验证）
python -m pytest backend/tests -v

# 4. Playwright 端到端与 iPad 横竖屏（1024×768 / 768×1024）实测截图
KIDS_SHOTS_DIR=artifacts/maze python -m pytest frontend_tests/test_block_maze_levels.py frontend_tests/test_stage3_templates.py -v
```

## 二、验收项对照
| 验收项 | 实现位置 | 自动化/实测证据 |
|---|---|---|
| 保留原有质感与协议、数据模板解耦 | `templates_src/block_maze.src.html` → `templates/block_maze.html`、`templates/schemas/block_maze.json` | `tools/build_templates.py --check`、`test_stage3_templates.py` 全通过 |
| 扩充 4 阶 24 关递进关卡 | `courses/island/weeks/block_maze.json` | `test_catalog_includes_4_stage_24_maze_levels`、`tools/block_maze_solver.py` 24/24 OK |
| 模块化注册与静态安全 | `courses/island/weeks/block_maze.json`（复用 `CourseStore` `weeks/*.json` 与 `_NoCacheDirs`） | `test_module_json_blocked_from_static_serving`、`test_weeks_module_hot_reload_on_change` |
| 全关卡可解性与反向变异验证 | `tools/block_maze_solver.py`、`backend/tests/test_block_maze_pack.py` | `test_all_24_levels_solvable_with_par_and_mechanics_required`、`test_mutation_negative_solver_catches_broken_maps_and_mechanics` |
| 收集/循环三星/机关交互与错步高亮 | `frontend_tests/test_block_maze_levels.py` | `test_stage2_collectible_missing_and_bump_debug`、`test_stage3_repeat_loop_and_par_star_encouragement`、`test_stage4_mechanics_and_main_stage_db_persistence` |
| iPad 横竖屏满屏零滚动条与零裁切 | `frontend_tests/test_block_maze_levels.py` | `test_ipad_dual_viewport_catalog_and_all_4_stages`（1024×768 & 768×1024 双视口截图 + 零裁切断言） |
| 主舞台无 AI 连续闯关与 SQLite 落库 | `frontend_tests/test_block_maze_levels.py` | 真实查 SQLite `results`、`wrong_items`、`profiles.stars` 并验选课抽屉星级更新 |
