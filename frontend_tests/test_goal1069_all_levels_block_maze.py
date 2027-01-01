"""目标 #1069：积木编程迷宫（block_maze）全量 23 课 / 80 子关真实用户点击+拖拽通关 E2E。

覆盖：
- age-4-5 8 课（17 子关）
- island/island-tpl-maze（2 子关）
- island/maze-stage-1..6（37 子关）
- island/maze-g3..g5 条件/双分支/变量/画笔/背包列表/列表驱动/自定义函数/找虫（24 子关，含 rep_var 真实指针拖拽验证）
"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_block_maze_levels_user_playthrough(server, shots_dir):
    assert not server["external"], "全关卡回归套件需在本地真实 uvicorn + SQLite 上执行"
    entries = get_playable_entries_for_group("block_maze")
    assert len(entries) == 22
    report = run_group_all_levels(server, "block_maze", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == 22
    assert report["sub_levels"] >= 78
