"""目标 #1069：语文 7 大模板全量 133 课真实用户点击/拖拽通关 E2E。"""
from __future__ import annotations

from frontend_tests.all_levels_catalog import get_playable_entries_for_group
from frontend_tests.all_levels_player import run_group_all_levels


def test_goal1069_all_chinese_lang_levels_user_playthrough(server, shots_dir):
    assert not server["external"]
    entries = get_playable_entries_for_group("chinese_lang")
    assert len(entries) >= 132
    report = run_group_all_levels(server, "chinese_lang", concurrency=4, shots_dir=shots_dir)
    assert report["passed"] == len(entries)
