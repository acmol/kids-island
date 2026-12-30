"""目标 #1069：科学实验（66 课）、AI 剧场（8 课）与 AI 分类实验室（5 课）全量 79 课真实用户点击/拖拽通关 E2E。"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_science_ai_levels_user_playthrough(server, shots_dir):
    assert not server["external"]
    entries = get_playable_entries_for_group("science_ai")
    assert len(entries) >= 79
    report = run_group_all_levels(server, "science_ai", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == len(entries)
