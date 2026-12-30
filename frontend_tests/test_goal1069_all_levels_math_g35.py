"""目标 #1069：中高年级数学实验、应用题、几何沙盒与数据统计全量 107 课真实用户点击/拖拽通关 E2E。"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_math_g35_levels_user_playthrough(server, shots_dir):
    assert not server["external"]
    entries = get_playable_entries_for_group("math_g35")
    assert len(entries) >= 107
    report = run_group_all_levels(server, "math_g35", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == len(entries)
