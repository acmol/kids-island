"""目标 #1069：数感、四则运算、规律与生活数学全量 72 课真实用户点击/拖拽通关 E2E。"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_math_core_levels_user_playthrough(server, shots_dir):
    assert not server["external"]
    entries = get_playable_entries_for_group("math_core")
    assert len(entries) >= 72
    report = run_group_all_levels(server, "math_core", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == len(entries)
