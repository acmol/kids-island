"""目标 #1069：分年级识字大纲第 2 组（二年级上～二年级下，2 学段全量 118 单元）真实用户点击通关 E2E。"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_hanzi_grade_group2_units_user_playthrough(server, shots_dir):
    assert not server["external"]
    entries = get_playable_entries_for_group("hanzi_grade_2")
    assert len(entries) >= 118
    report = run_group_all_levels(server, "hanzi_grade_2", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == len(entries)
