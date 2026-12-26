"""目标 #940 回归与安全防线测试：
1. P1-2：当天未建探险（或槽 0 为未完成 warmup）前首次普通答题产生错题，不得把刚排进槽 0 的「错题小怪兽」变式巩固关当场误标为已完成，也不得推迟 next_review_day 或误增 variant_seed；
2. P2-2：w03-coding-maze 及全仓 block_maze 题干不得向幼儿暴露 R / * / G 等内部地图字符，且 curriculum/age-4-5.yaml 与 course-pack.json 同步一致；
3. P2-5②：age-4-5 新档每日探险（含初始生成与多次换一换）严格按 4~5 岁适龄题库抽题，严禁跨龄抽到小学二年级两步竖式等高年级课程；同时兼容高年级/进阶档案与安全防线。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app import db  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402

OWNER_A = "owner_goal940_a"
OWNER_B = "owner_goal940_b"
HDR_A = {"X-Supai-User": OWNER_A}
HDR_B = {"X-Supai-User": OWNER_B}

PRIMARY_ABOVE_PRESCHOOL_STAGES = {
    "grade1_down",
    "grade2_up",
    "grade2_down",
    "grade3_up",
    "grade3_down",
    "grade4_up",
    "grade4_down",
    "grade5_up",
    "grade5_down",
}


def _mk_app(tmp_path: Path, *, clock_fn=None) -> tuple[TestClient, Path]:
    db_path = tmp_path / "kids940.db"
    settings = Settings(
        db_path=db_path,
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal940-test-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    app = create_app(settings, clock=clock_fn or (lambda: datetime(2026, 12, 26, 21, 10, 0)))
    return TestClient(app), db_path


def _mk_profile(client: TestClient, headers: dict[str, str], name: str = "小探险家", difficulty: str = "normal") -> int:
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    pid = int(r.json()["id"])
    if difficulty != "normal":
        pr = client.patch(f"/api/profiles/{pid}", json={"difficulty": difficulty}, headers=headers)
        assert pr.status_code == 200, pr.text
    return pid


def test_p1_2_first_wrong_before_daily_quest_must_not_mark_slot0_completed(tmp_path: Path):
    """P1-2 场景 1：当天未建探险前首次普通答题答错（score=50>=40, wrong_count=2），绝不能误标槽 0 已完成或推迟复习日。"""
    client, db_path = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A, "首答错宝宝")

    # 尚未调用 GET /daily-quest，直接普通选课答题并答错 2 题
    res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w01-math-count",
            "pack_id": "age-4-5",
            "score": 50,
            "attempts": 4,
            "wrong_count": 2,
            "duration_sec": 30,
            "wrong_details": [
                {"round": 0, "expected": 3, "actual": 4},
                {"round": 1, "expected": 5, "actual": 2},
            ],
        },
        headers=HDR_A,
    )
    assert res.status_code == 200, res.text
    dq_res = res.json()["daily_quest"]
    assert dq_res["completed_count"] == 0, f"普通首答错不应点亮槽 0: {dq_res}"
    assert dq_res["slot_completed"] is False
    assert dq_res["newly_completed"] is False
    assert dq_res["wrong_review"] is None, f"普通首答错不应触发变式复习失败推迟: {dq_res}"

    # 回到首页拉取 daily-quest：顶部 2 题待变身，槽 0 为未完成的错题小怪兽变式关
    q = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q["pending_wrong_count"] == 2
    assert q["completed_count"] == 0
    slot0 = q["slots"][0]
    assert slot0["role"] == "review"
    assert slot0["is_wrong_review"] is True
    assert slot0["lesson_id"] == "w01-math-count"
    assert slot0["completed"] is False, f"槽 0 刚排入的错题小怪兽不应被误标完成: {slot0}"
    assert slot0["variant_seed"] == 1

    # 数据库 wrong_review_queue 应保持当日到期（today）、seed=1、尚未复习过
    conn = db.connect(db_path)
    try:
        wrow = conn.execute(
            "SELECT box_level, clean_streak, next_review_day, variant_seed, status, last_reviewed_at "
            "FROM wrong_review_queue WHERE profile_id=? AND lesson_id='w01-math-count'",
            (pid,),
        ).fetchone()
        assert wrow is not None
        assert wrow["status"] == "pending"
        assert int(wrow["box_level"]) == 1
        assert int(wrow["clean_streak"]) == 0
        assert wrow["next_review_day"] == "2026-12-26", f"刚产生的错题不应被推迟到次日: {dict(wrow)}"
        assert int(wrow["variant_seed"]) == 1, f"刚产生的错题不应提前递增 variant_seed: {dict(wrow)}"
        assert wrow["last_reviewed_at"] == ""
    finally:
        conn.close()

    # 玩家真正进入槽 0 变式巩固关并零错通关 -> 此时才点亮槽 0 并推进 Leitner 到箱 2
    nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w01-math-count", "pack_id": "age-4-5", "quest_slot": 0},
        headers=HDR_A,
    )
    assert nav.status_code == 200, nav.text
    assert nav.json()["quest"]["is_wrong_review"] is True

    rev = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w01-math-count",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 28,
            "quest_slot": 0,
            "is_wrong_review": True,
        },
        headers=HDR_A,
    )
    assert rev.status_code == 200, rev.text
    rev_dq = rev.json()["daily_quest"]
    assert rev_dq["completed_count"] == 1
    assert rev_dq["slot_completed"] is True
    assert rev_dq["newly_completed"] is True
    assert rev_dq["wrong_review"]["box_level"] == 2
    assert rev_dq["wrong_review"]["mastered"] is False

    q_after = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q_after["completed_count"] == 1
    assert q_after["slots"][0]["completed"] is True


def test_p1_2_existing_warmup_upgraded_to_review_and_repeat_plain_wrong(tmp_path: Path):
    """P1-2 场景 2 & 3：当天已建 warmup 槽 0 后普通答错升级为 review 槽 0、或重玩原题又答错，均不得误标槽 0 完成。"""
    client, db_path = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A, "热身升级宝宝")

    # 1. 先建当日探险（槽 0 为 warmup）
    q0 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q0["slots"][0]["role"] == "warmup"
    assert q0["completed_count"] == 0

    # 2. 选一门不在 slots[1:] 里的课普通答错，触发槽 0 平滑升级为错题变式关
    other_ids = {s["lesson_id"] for s in q0["slots"][1:]}
    target_lid = "w02-math-count" if "w02-math-count" not in other_ids else "w03-math-compare"
    r1 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": target_lid,
            "pack_id": "age-4-5",
            "score": 55,
            "attempts": 4,
            "wrong_count": 2,
            "duration_sec": 26,
            "wrong_details": [{"round": 0, "expected": 6, "actual": 5}],
        },
        headers=HDR_A,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["daily_quest"]["completed_count"] == 0
    q1 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q1["slots"][0]["role"] == "review"
    assert q1["slots"][0]["lesson_id"] == target_lid
    assert q1["slots"][0]["completed"] is False

    # 3. 再次在普通模式重玩同一门课并再次答错（score=60 >= 40, wrong_count=1, is_wrong_review=False）
    r2 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": target_lid,
            "pack_id": "age-4-5",
            "score": 60,
            "attempts": 4,
            "wrong_count": 1,
            "duration_sec": 24,
            "wrong_details": [{"round": 1, "expected": 8, "actual": 7}],
        },
        headers=HDR_A,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["daily_quest"]["completed_count"] == 0
    q2 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q2["slots"][0]["completed"] is False

    conn = db.connect(db_path)
    try:
        wrow = conn.execute(
            "SELECT next_review_day, status FROM wrong_review_queue WHERE profile_id=? AND lesson_id=?",
            (pid, target_lid),
        ).fetchone()
        assert wrow["status"] == "pending"
        assert wrow["next_review_day"] == "2026-12-26"
    finally:
        conn.close()

    # 4. 普通模式零错高分彻底攻克原题（score=100, wrong_count=0）-> 错题被真正解决，允许点亮槽 0
    r3 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": target_lid,
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 4,
            "wrong_count": 0,
            "duration_sec": 22,
        },
        headers=HDR_A,
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["daily_quest"]["completed_count"] == 1
    q3 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q3["slots"][0]["completed"] is True
    assert q3["pending_wrong_count"] == 0


def test_p2_2_w03_coding_maze_and_all_maze_prompts_free_of_internal_map_chars():
    """P2-2：w03-coding-maze 与全仓所有 block_maze 题干不得暴露 R / * / G 等内部地图字符，且 YAML 与 JSON 同步一致。"""
    pack = json.loads((REPO_ROOT / "courses" / "age-4-5" / "course-pack.json").read_text("utf-8"))
    yaml_data = yaml.safe_load((REPO_ROOT / "curriculum" / "age-4-5.yaml").read_text("utf-8"))

    json_prompt = None
    for w in pack["weeks"]:
        for les in w["lessons"]:
            if les["id"] == "w03-coding-maze":
                json_prompt = les["args"]["levels"][0]["prompt"]
                break

    yaml_prompt = None
    for w in yaml_data["weeks"]:
        for les in w.get("units") or []:
            if les["id"] == "w03-coding-maze":
                yaml_prompt = les["args"]["levels"][0]["prompt"]
                break

    assert json_prompt, "未找到 w03-coding-maze JSON 题干"
    assert yaml_prompt, "未找到 w03-coding-maze YAML 题干"
    assert json_prompt == yaml_prompt, f"YAML 与 JSON 题干不一致: {yaml_prompt!r} != {json_prompt!r}"

    # 不得暴露内部地图符号 R / * / G
    for forbidden in ("R", "*", "G"):
        assert forbidden not in json_prompt, f"w03-coding-maze 题干仍泄露内部字符 {forbidden!r}: {json_prompt!r}"
    # 必须是 4~5 岁自然语言表达（提到石头、星星、旗/终点）
    assert "石头" in json_prompt and "星星" in json_prompt and ("旗" in json_prompt or "终点" in json_prompt)

    # 全仓所有 block_maze 题干巡检：严禁出现独立内部地图符号 R / * / G / #
    internal_char_re = re.compile(r"(?:^|[\s，。、；！])([RGS#*]|\*)(?:$|[\s，。、；！])")
    offenders: list[tuple[str, str, str]] = []
    for path in sorted(list((REPO_ROOT / "courses").glob("*/course-pack.json")) + list((REPO_ROOT / "courses" / "island" / "weeks").glob("*.json"))):
        data = json.loads(path.read_text("utf-8"))
        weeks = data.get("weeks") if "weeks" in data else [data]
        for wk in weeks:
            for les in wk.get("lessons") or []:
                if les.get("template") != "block_maze":
                    continue
                for lv in (les.get("args") or {}).get("levels") or []:
                    pr = str(lv.get("prompt") or "")
                    if internal_char_re.search(pr) or "*" in pr:
                        offenders.append((str(path.relative_to(REPO_ROOT)), str(les.get("id")), pr))
    assert not offenders, f"发现暴露内部地图字符的迷宫题干: {offenders}"


def test_p2_5_age_4_5_new_profiles_never_draw_primary_vertical_arithmetic(tmp_path: Path):
    """P2-5②：age-4-5 新档每日探险（初始生成 + 多次换一换）严格匹配 4~5 岁适龄池，绝不跨龄抽到小学二年级两步竖式。"""
    client, _ = _mk_app(tmp_path)
    courses = client.app.state.courses

    for i in range(30):
        hdr = {"X-Supai-User": f"age45_owner_{i}"}
        diff = "easy" if i % 3 == 0 else "normal"
        pid = _mk_profile(client, hdr, f"启蒙新档{i}", difficulty=diff)
        q = client.get(f"/api/profiles/{pid}/daily-quest", headers=hdr).json()
        assert len(q["slots"]) == 3
        for sl in q["slots"]:
            assert sl["pack_id"] != "sample", f"不应推荐 sample 测试包: {sl}"
            assert "竖式" not in sl["title"], f"4~5岁新档抽到小学竖式题: {sl}"
            found = courses.find_lesson(sl["lesson_id"], sl["pack_id"])
            assert found is not None
            les = found[1]
            sc = set(les.meta.stage_codes) if (les.meta and les.meta.stage_codes) else set()
            assert not (sc & PRIMARY_ABOVE_PRESCHOOL_STAGES), (
                f"4~5岁新档 slot{sl['slot_index']} 跨龄抽到小学课: {sl['pack_id']}/{sl['lesson_id']} {sl['title']} stages={sc}"
            )
            assert sc & {"preschool_3_4", "preschool_4_5"}, (
                f"4~5岁新档 slot{sl['slot_index']} 非学龄前适龄课: {sl['pack_id']}/{sl['lesson_id']} stages={sc}"
            )

        # 对前 5 个新档额外连测 3 次单槽换一换（含槽 0 热身关）
        if i < 5:
            for slot_idx in (0, 1, 2):
                rr = client.post(
                    f"/api/profiles/{pid}/daily-quest/reroll",
                    json={"slot_index": slot_idx},
                    headers=hdr,
                )
                assert rr.status_code == 200, rr.text
                sl = rr.json()["slots"][slot_idx]
                assert sl["pack_id"] != "sample"
                assert "竖式" not in sl["title"], f"reroll 槽 {slot_idx} 跨龄抽到竖式: {sl}"
                found = courses.find_lesson(sl["lesson_id"], sl["pack_id"])
                les = found[1]
                sc = set(les.meta.stage_codes) if (les.meta and les.meta.stage_codes) else set()
                assert not (sc & PRIMARY_ABOVE_PRESCHOOL_STAGES), f"reroll 跨龄: {sl} stages={sc}"

    # 显式传 pack_id=age-4-5 时，三槽均严格来自 age-4-5 包适龄课
    hdr_explicit = {"X-Supai-User": "age45_explicit_owner"}
    pid_ex = _mk_profile(client, hdr_explicit, "显式45档")
    q_ex = client.get(f"/api/profiles/{pid_ex}/daily-quest", params={"pack_id": "age-4-5"}, headers=hdr_explicit).json()
    for sl in q_ex["slots"]:
        assert sl["pack_id"] == "age-4-5", f"显式 pack_id=age-4-5 应限定于 age-4-5 包: {sl}"


def test_p2_5_older_grade_profile_remains_supported(tmp_path: Path):
    """兼容性验证：当档案历史已通关小学二年级课程或难度设为 hard/家长叮嘱二年级时，不阻塞小学适龄课推荐。"""
    client, _ = _mk_app(tmp_path)
    hdr = {"X-Supai-User": "grade2_owner"}
    pid = _mk_profile(client, hdr, "二年级哥哥", difficulty="hard")
    # 家长备注指向二年级数学
    r_patch = client.patch(
        f"/api/profiles/{pid}",
        json={"parent_note": "二年级重点练习两位数加减竖式"},
        headers=hdr,
    )
    assert r_patch.status_code == 200
    q = client.get(f"/api/profiles/{pid}/daily-quest", headers=hdr).json()
    assert len(q["slots"]) == 3
    assert all(sl["pack_id"] != "sample" for sl in q["slots"])


def test_security_auth_validation_and_anti_spoof_for_goal940(tmp_path: Path):
    """安全验证（按路由逐项）：
    1. 未授权访问（allow_local_owner=False 且无会话/鉴权头）返回 401；
    2. GET /daily-quest 与 POST /daily-quest/reroll 传入路径穿越/SQL 注入/未知 pack_id 精确返回 404 且无堆栈、DB 零写入；
    3. 跨 owner 越权访问 GET /daily-quest、POST /daily-quest/reroll、POST /lesson-result 精确返回 404，响应不泄露档案/关卡信息且 DB 零写入/零篡改；
    4. AI 演示（play_mode=demo）与错课伪造 is_wrong_review=True 均无法点亮槽 0。
    """
    client, db_path = _mk_app(tmp_path)
    pid_a = _mk_profile(client, HDR_A, "甲宝宝")
    _mk_profile(client, HDR_B, "乙宝宝")

    # 0. 未授权访问（关闭 allow_local_owner 时无认证头精确返回 401）
    strict_settings = Settings(
        db_path=tmp_path / "strict_auth.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal940-strict-secret",
        allow_local_owner=False,
        ai_provider="none",
    )
    strict_client = TestClient(create_app(strict_settings))
    for method, url, payload in (
        ("GET", f"/api/profiles/{pid_a}/daily-quest", None),
        ("POST", f"/api/profiles/{pid_a}/daily-quest/reroll", {"slot_index": 0}),
        ("POST", f"/api/profiles/{pid_a}/lesson-result", {"lesson_id": "w01-math-count", "pack_id": "age-4-5", "score": 100, "attempts": 3, "wrong_count": 0, "duration_sec": 20}),
    ):
        resp = strict_client.request(method, url, json=payload)
        assert resp.status_code == 401, f"未授权 {method} {url} 应返回 401: {resp.status_code} {resp.text}"
        assert "Traceback" not in resp.text

    # 1. GET /daily-quest 与 POST /daily-quest/reroll 非法/注入式 pack_id 必须精确返回 404，无堆栈且不写入 daily_quests
    for bad_pack in ("../etc/passwd", "age-4-5' OR 1=1--", "nonexistent-pack"):
        r_get = client.get(f"/api/profiles/{pid_a}/daily-quest", params={"pack_id": bad_pack}, headers=HDR_A)
        assert r_get.status_code == 404, f"GET 非法 pack_id={bad_pack!r} 应返回 404: {r_get.status_code} {r_get.text}"
        assert "Traceback" not in r_get.text and "slots" not in r_get.text

        r_reroll = client.post(
            f"/api/profiles/{pid_a}/daily-quest/reroll",
            json={"slot_index": 0, "pack_id": bad_pack},
            headers=HDR_A,
        )
        assert r_reroll.status_code == 404, f"POST reroll 非法 pack_id={bad_pack!r} 应返回 404: {r_reroll.status_code} {r_reroll.text}"
        assert "Traceback" not in r_reroll.text and "slots" not in r_reroll.text

    # 校验非法 pack_id 期间对 daily_quests 零写入
    conn = db.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM daily_quests WHERE profile_id=?", (pid_a,)).fetchone()[0] == 0
    finally:
        conn.close()

    # 先为 Owner A 正常生成今日探险，记录原始快照用于核验跨 owner 零篡改
    dq_before = client.get(f"/api/profiles/{pid_a}/daily-quest", headers=HDR_A)
    assert dq_before.status_code == 200
    slots_before = [s["lesson_id"] for s in dq_before.json()["slots"]]

    # 2. 跨 owner 越权访问三接口必须精确返回 404，响应不得泄露任何业务字段，且 DB 零写入/零篡改
    r_cross_get = client.get(f"/api/profiles/{pid_a}/daily-quest", headers=HDR_B)
    assert r_cross_get.status_code == 404
    assert "甲宝宝" not in r_cross_get.text and "slots" not in r_cross_get.text and slots_before[0] not in r_cross_get.text

    r_cross_reroll = client.post(
        f"/api/profiles/{pid_a}/daily-quest/reroll",
        json={"slot_index": 0, "pack_id": "age-4-5"},
        headers=HDR_B,
    )
    assert r_cross_reroll.status_code == 404
    assert "slots" not in r_cross_reroll.text

    r_cross_result = client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={"lesson_id": "w01-math-count", "pack_id": "age-4-5", "score": 100, "attempts": 3, "wrong_count": 0, "duration_sec": 20},
        headers=HDR_B,
    )
    assert r_cross_result.status_code == 404
    assert "daily_quest" not in r_cross_result.text

    # 核验数据库对 Owner A 零写入/零篡改
    conn = db.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM results WHERE profile_id=?", (pid_a,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM wrong_items WHERE profile_id=?", (pid_a,)).fetchone()[0] == 0
        row_dq = conn.execute("SELECT slots_json, completed_slots FROM daily_quests WHERE profile_id=?", (pid_a,)).fetchone()
        assert [s["lesson_id"] for s in json.loads(row_dq["slots_json"])] == slots_before
        assert json.loads(row_dq["completed_slots"]) == []
    finally:
        conn.close()

    # 3. 制造一条槽 0 错题变式关，随后尝试用 demo/AI 污点局或错课伪造 is_wrong_review=True -> 均不得点亮槽 0
    client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={
            "lesson_id": "w01-math-count",
            "pack_id": "age-4-5",
            "score": 50,
            "attempts": 4,
            "wrong_count": 2,
            "duration_sec": 25,
            "wrong_details": [{"round": 0, "expected": 3, "actual": 1}],
        },
        headers=HDR_A,
    )
    # 3a. demo 模式试图点亮槽 0
    r_demo = client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={
            "lesson_id": "w01-math-count",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 15,
            "play_mode": "demo",
            "quest_slot": 0,
            "is_wrong_review": True,
        },
        headers=HDR_A,
    )
    assert r_demo.status_code == 200
    assert "daily_quest" not in r_demo.json()
    # 3b. 用别的课伪造 quest_slot=0 + is_wrong_review=True
    client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={
            "lesson_id": "w02-math-count",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 20,
            "quest_slot": 0,
            "is_wrong_review": True,
        },
        headers=HDR_A,
    )
    q_check = client.get(f"/api/profiles/{pid_a}/daily-quest", headers=HDR_A).json()
    assert q_check["slots"][0]["completed"] is False, f"AI demo 或错课伪造不得点亮槽 0: {q_check}"
