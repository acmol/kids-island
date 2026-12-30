"""目标 #1069：分年级识字大纲第 3 组（三年级上～四年级上，3 学段全量 96 单元）真实用户点击通关 E2E。"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_hanzi_grade_group3_units_user_playthrough(server, shots_dir):
    assert not server["external"]
    entries = get_playable_entries_for_group("hanzi_grade_3")
    assert len(entries) >= 96
    report = run_group_all_levels(server, "hanzi_grade_3", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == len(entries)
