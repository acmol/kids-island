# 编程积木迷宫（`block_maze`）升级验收对照表（目标 #721）

| 验收项 | 实现位置 | 验证测试 / 证据 |
|---|---|---|
| 已放置积木点选编辑（替换方向、前移/后移、循环次数 ±、删除） | `templates_src/block_maze.src.html`（`renderEditor` / `blkEl`）→ `templates/block_maze.html` | `frontend_tests/test_block_maze_nested_and_edit.py::test_edit_placed_blocks_and_drag_out_to_remove` |
| 拖出放置区 / 拖回原始区松手撤销删除（鼠标 + Touch PointerEvent + 撤销视觉提示） | `templates_src/block_maze.src.html`（`computeDropTarget` / `updateDropVisuals` / `commitDrop`） | `test_edit_placed_blocks_and_drag_out_to_remove`、`test_block_maze_full_drag_and_drop_scenarios` |
| 中高阶支持嵌套循环 + 低阶启蒙关保持清爽 | `templates/schemas/block_maze.json`、`templates_src/block_maze.src.html`、`courses/island/weeks/block_maze.json` | `backend/tests/test_block_maze_pack.py::test_nested_repeat_policy_and_showcase_levels_and_guard`、`test_nested_repeat_levels_solve_and_loop_guard` |
| 防死循环保护（最大嵌套层数 3 + 总步数上限 120 + 自嵌套成环拦截） | `templates_src/block_maze.src.html`（`canNestInto` / `flattenProgram` / `runProgram`）、`tools/block_maze_solver.py`（`expand_program`） | `test_nested_repeat_policy_and_showcase_levels_and_guard`、`test_nested_repeat_levels_solve_and_loop_guard` |
| 全 6 阶 37 关可解性、新增 6-4/6-5 嵌套展示关与反向变异验证 | `courses/island/weeks/block_maze.json`、`tools/block_maze_solver.py` | `backend/tests/test_block_maze_pack.py` 全量通过 + `tools/block_maze_solver.py` 37/37 OK |
| iPad 横竖屏满屏零滚动零裁切 + 安全验证（XSS / `max_blocks` / 静态防泄漏） | `frontend_tests/test_block_maze_nested_and_edit.py`、`backend/tests/test_block_maze_pack.py` | `test_nested_loop_and_editor_ipad_dual_viewport_and_security`、`test_module_json_blocked_from_static_serving` |
| 线上 `https://kids-island.tonglu.ai/` `full` 模式发布与实测 | `tools/build_site_zip.py` + `publish_site` + `save_site` | 线上站点实测脚本 + 脱敏截图 + `#699` 权限与 `/data/kids.db` 保留校验 |
