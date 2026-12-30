"""目标 #1054 后端单测：DELETE /api/profiles/{pid} 级联清理与安全保护（F2）+ 课程周次连续 display_week 与 L4/L5 筛选（F6）。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from backend.app import learning_memory
from backend.app.db import connect


_PROFILE_CHILD_TABLES = (
    "results",
    "wrong_items",
    "known_hanzi",
    "daily_usage",
    "profile_star_settings",
    "game_sessions",
    "star_ledger",
    "learning_skills",
    "learning_memory_meta",
    "learning_memory_revisions",
    "sunday_task_logs",
    "daily_quests",
    "wrong_review_queue",
    "profile_category_prefs",
)


def _seed_all_child_tables(db_path: Path, pid: int, memory_dir: Path) -> Path:
    """在全部 14 张与 profile_id 关联的子表及学习记忆磁盘文件中写入测试记录，验证级联清理无死角。"""
    now = "2026-12-30T10:00:00+08:00"
    day = "2026-12-30"
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,"
            "attempts,wrong_count,hints_used,duration_sec,day,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, "sample", "sample-math-1", "math", "count_tap", 80, 2, 2, 1, 1, 0, 25, day, now),
        )
        res_id = cur.lastrowid
        cur_w = conn.execute(
            "INSERT INTO wrong_items(profile_id,result_id,lesson_id,domain,detail,resolved,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (pid, res_id, "sample-math-1", "math", '{"selected":2,"expected":3}', 0, now),
        )
        wrong_id = cur_w.lastrowid
        conn.execute(
            "INSERT INTO known_hanzi(profile_id,hanzi,lesson_id,first_seen) VALUES (?,?,?,?)",
            (pid, "日", "w01-hanzi-1", now),
        )
        conn.execute(
            "INSERT INTO daily_usage(profile_id,day,seconds,extra_limit_seconds) VALUES (?,?,?,?)",
            (pid, day, 120, 300),
        )
        conn.execute(
            "INSERT INTO profile_star_settings(profile_id,daily_total_limit,daily_ai_limit,"
            "repeat_decay_enabled,ai_award_paused,updated_at) VALUES (?,?,?,?,?,?)",
            (pid, 15, 8, 1, 0, now),
        )
        conn.execute(
            "INSERT INTO game_sessions(session_id,profile_id,source_type,lesson_id,title,domain,template,"
            "started_at,started_ts,status) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"sess-{pid}", pid, "builtin", "sample-math-1", "数数", "math", "count_tap", now, 1700000000.0, "finished"),
        )
        conn.execute(
            "INSERT INTO star_ledger(profile_id,day,created_at,created_ts,source_type,decision_status,"
            "requested_stars,awarded_stars,balance_after,idempotency_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (pid, day, now, 1700000000.0, "builtin_lesson", "awarded", 2, 2, 2, f"idem-{pid}"),
        )
        conn.execute(
            "INSERT INTO learning_skills(profile_id,domain,skill_tag,label,status,updated_at) VALUES (?,?,?,?,?,?)",
            (pid, "math", "count_1_5", "1到5点数", "mastered", now),
        )
        conn.execute(
            "INSERT INTO learning_memory_meta(profile_id,version,age_pace,updated_at) VALUES (?,?,?,?)",
            (pid, 1, "4-5", now),
        )
        conn.execute(
            "INSERT INTO learning_memory_revisions(profile_id,version,actor,summary,snapshot_json,markdown,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (pid, 1, "parent", "init", "{}", "# mem", now),
        )
        conn.execute(
            "INSERT INTO sunday_task_logs(profile_id,week,completed,note,completed_at) VALUES (?,?,?,?,?)",
            (pid, 1, 1, "done", now),
        )
        conn.execute(
            "INSERT INTO daily_quests(profile_id,day,slots_json,completed_slots,chest_opened,chest_reward_json,"
            "generated_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (pid, day, "[]", "[]", 0, "{}", now, now),
        )
        conn.execute(
            "INSERT INTO wrong_review_queue(profile_id,wrong_item_id,pack_id,lesson_id,domain,template,"
            "next_review_day,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, wrong_id, "sample", "sample-math-1", "math", "count_tap", day, now, now),
        )
        conn.execute(
            "INSERT INTO profile_category_prefs(profile_id,category_id,mode,updated_at) VALUES (?,?,?,?)",
            (pid, "math", "prioritized", now),
        )
        conn.commit()
    finally:
        conn.close()

    memory_dir.mkdir(parents=True, exist_ok=True)
    mem_file = learning_memory.profile_memory_path(memory_dir, pid)
    mem_file.write_text(f"# profile {pid}\n", encoding="utf-8")
    return mem_file


def test_delete_profile_protects_last_profile_and_isolates_owners(client, alice, bob, kid):
    # 1. 仅剩 1 个档案时拒绝删除（409），且记录完好
    r_last = client.delete(f"/api/profiles/{kid}", headers=alice)
    assert r_last.status_code == 409, r_last.text
    assert len(client.get("/api/profiles", headers=alice).json()) == 1

    # 2. 不存在的档案返回 404
    r_missing = client.delete("/api/profiles/999999", headers=alice)
    assert r_missing.status_code == 404, r_missing.text

    # 3. 即使 alice 有 2 个档案，跨账号 bob 仍必须返回 404（防越权删除与存在性探测）
    p2 = client.post("/api/profiles", json={"nickname": "二宝", "theme": "island"}, headers=alice).json()
    r_cross = client.delete(f"/api/profiles/{p2['id']}", headers=bob)
    assert r_cross.status_code == 404, r_cross.text
    assert len(client.get("/api/profiles", headers=alice).json()) == 2


def test_delete_profile_cascades_all_child_tables_and_memory_file(client, settings, alice, kid):
    p2 = client.post("/api/profiles", json={"nickname": "待删二宝", "theme": "island"}, headers=alice).json()
    pid2 = p2["id"]
    mem_dir = settings.resolved_learning_memory_dir()
    keep_mem = _seed_all_child_tables(settings.db_path, kid, mem_dir)
    del_mem = _seed_all_child_tables(settings.db_path, pid2, mem_dir)
    assert keep_mem.is_file() and del_mem.is_file()

    resp = client.delete(f"/api/profiles/{pid2}", headers=alice)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted"] is True
    assert body["deleted_id"] == pid2
    assert body["remaining_count"] == 1

    # 验证被删档案与 14 张子表全部清零，磁盘记忆文件已删除
    assert client.get(f"/api/profiles/{pid2}", headers=alice).status_code == 404
    assert not del_mem.exists(), f"学习记忆文件未清理: {del_mem}"
    assert keep_mem.is_file(), "保留档案的学习记忆文件被误删"

    conn = sqlite3.connect(str(settings.db_path))
    try:
        assert conn.execute("SELECT COUNT(*) FROM profiles WHERE id=?", (pid2,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM profiles WHERE id=?", (kid,)).fetchone()[0] == 1
        for tbl in _PROFILE_CHILD_TABLES:
            cnt_del = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE profile_id=?", (pid2,)).fetchone()[0]
            cnt_keep = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE profile_id=?", (kid,)).fetchone()[0]
            assert cnt_del == 0, f"表 {tbl} 存在被删档案残留: {cnt_del}"
            assert cnt_keep >= 1, f"表 {tbl} 保留档案数据丢失"
    finally:
        conn.close()

    # 仅剩 1 个档案后再次删除必须触发 409 唯一档保护
    assert client.delete(f"/api/profiles/{kid}", headers=alice).status_code == 409


def test_catalog_display_week_continuous_across_all_packs_and_agent_l4_l5(client, alice):
    packs = client.get("/api/courses", headers=alice).json()["packs"]
    pack_ids = [p["pack_id"] for p in packs]
    assert "island" in pack_ids

    for pid in pack_ids:
        for view in ("full", "summary"):
            r = client.get(f"/api/courses/{pid}/catalog?view={view}", headers=alice)
            assert r.status_code == 200, (pid, view, r.text)
            weeks = r.json()["weeks"]
            display_weeks = [w.get("display_week") for w in weeks]
            assert display_weeks == list(range(1, len(weeks) + 1)), (
                f"pack={pid} view={view} display_week 不连续: {display_weeks[:12]}"
            )
            raw_weeks = [w["week"] for w in weeks]
            assert raw_weeks == sorted(raw_weeks), f"pack={pid} 原始 week 未按升序排列"

    # 体验课支持按 L4 / L5 难度查询
    for diff in ("L4", "L5"):
        r = client.get(f"/api/agent/lessons?pack_id=island&difficulty={diff}&limit=10", headers=alice)
        assert r.status_code == 200, (diff, r.text)
        items = r.json()["lessons"]
        assert len(items) > 0, f"体验课应存在 {diff} 课程"
        assert all((it.get("meta") or {}).get("difficulty") == diff for it in items)
