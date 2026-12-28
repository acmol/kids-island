"""目标 #982 后端专项测试：list_lessons 课程列表天然返回逐关学习记录与已玩/已通关标记（防助手重复推荐已玩关卡）。

覆盖范围：
1. 单次 GET /api/agent/lessons（含省略 profile_id 与显式传 profile_id）天然返回每门课逐关学习记录，无需二次查接口；
2. coding（含 maze-stage-1 方向小向导）与多学科/动态关状态完整跃迁：unplayed -> played_not_passed（仅进关/低分/AI协助）-> passed（独立通关），且单次进关+结算不双计数；
3. 波波演示（play_mode='demo'）不污染孩子已玩状态；
4. 存量 /data/kids.db 历史记录（含 pack_id='' 老格式与 game_session_id='' 记录）自动聚合兼容，零破坏；
5. play_status 过滤、未玩优先排序、全通关兜底排序（低星/最久未玩优先）、家长学习方向偏好兼容；
6. POST /api/agent/navigate 模糊 query/template 寻课自动避开已玩/已通关关卡，显式 lesson_id 仍允许主动重玩；
7. 跨孩子档案隔离、跨账号越权 profile_id 严格 404 拒绝、非法 play_status/SQLi 防护；
8. /api/courses/{pack_id}/catalog?profile_id=... 附带轻量 learning_record 且 ETag 随进度变化实时失效；
9. site.json 工具定义与三处 system_prompt 字节一致且 <= 4000 字符。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"X-Supai-User": "u-982-alice"}
BOB = {"X-Supai-User": "u-982-bob"}


def _make_profile(client: TestClient, headers: dict[str, str], nickname: str) -> int:
    r = client.post("/api/profiles", json={"nickname": nickname}, headers=headers)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _unlock_parent(client: TestClient, headers: dict[str, str]) -> str:
    ch = client.post("/api/parent/challenge", headers=headers)
    assert ch.status_code == 200, ch.text
    d = ch.json()
    q = d["question"]
    a, b = [int(x.strip()) for x in q.split("=")[0].split("×")]
    u = client.post(
        "/api/parent/unlock",
        json={"challenge": d["challenge"], "answer": a * b},
        headers=headers,
    )
    assert u.status_code == 200, u.text
    return str(u.json()["parent_token"])


def test_list_lessons_returns_per_lesson_learning_records_for_coding_lifecycle(client: TestClient):
    """单次 list_lessons 覆盖 maze-stage-1 完整生命周期：unplayed -> played_not_passed -> passed，且省略 profile_id 自动生效。"""
    pid = _make_profile(client, ALICE, "乐乐")

    # 1. 初始状态（故意不传 profile_id，验证助手默认调用 list_lessons 也能天然拿到当前孩子记录）
    r0 = client.get("/api/agent/lessons", params={"pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE)
    assert r0.status_code == 200, r0.text
    d0 = r0.json()
    assert d0["profile_id"] == pid
    assert d0["progress_summary"]["unplayed_count"] == d0["progress_summary"]["total_matched"]
    assert d0["progress_summary"]["played_count"] == 0
    assert d0["progress_summary"]["passed_count"] == 0
    assert d0["progress_summary"]["all_played"] is False
    assert "unplayed" in d0["status_legend"] and "passed" in d0["status_legend"]
    assert "严禁" in d0["recommendation_hint"]

    m0 = next(x for x in d0["lessons"] if x["id"] == "maze-stage-1")
    assert m0["play_status"] == "unplayed"
    assert m0["played"] is False
    assert m0["passed"] is False
    assert m0["completed"] is False
    assert m0["play_count"] == 0
    assert m0["best_score"] is None
    assert m0["best_stars"] == 0
    assert m0["last_score"] is None
    assert m0["last_played_at"] is None
    assert m0["learning_record"]["status"] == "unplayed"
    assert m0["learning_record"]["result_count"] == 0

    # 2. 孩子点开 maze-stage-1 游玩但中途退出（仅产生 game_sessions，尚未结算 results）
    r_nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "island", "lesson_id": "maze-stage-1"},
        headers=ALICE,
    )
    assert r_nav.status_code == 200, r_nav.text
    sid1 = r_nav.json()["game_session"]["session_id"]

    r1 = client.get("/api/agent/lessons", params={"pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE)
    assert r1.status_code == 200
    d1 = r1.json()
    m1 = next(x for x in d1["lessons"] if x["id"] == "maze-stage-1")
    assert m1["play_status"] == "played_not_passed"
    assert m1["played"] is True
    assert m1["passed"] is False
    assert m1["completed"] is False
    assert m1["play_count"] == 1
    assert m1["learning_record"]["result_count"] == 0
    assert m1["last_played_at"] is not None
    # 未玩关排在已玩未通关之前，因此 maze-stage-1 自动退居列表末尾
    assert d1["lessons"][0]["play_status"] == "unplayed"
    assert d1["lessons"][-1]["id"] == "maze-stage-1"
    assert d1["progress_summary"]["played_not_passed_count"] == 1

    # 3. 同一会话低分结算（<40 分，0 星）——不应双计数，仍为 played_not_passed
    r_low = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-stage-1",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 25,
            "attempts": 4,
            "wrong_count": 3,
            "hints_used": 2,
            "duration_sec": 35,
            "game_session_id": sid1,
        },
        headers=ALICE,
    )
    assert r_low.status_code == 200, r_low.text
    assert r_low.json()["stars"] == 0

    r2 = client.get("/api/agent/lessons", params={"pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE)
    d2 = r2.json()
    m2 = next(x for x in d2["lessons"] if x["id"] == "maze-stage-1")
    assert m2["play_status"] == "played_not_passed"
    assert m2["played"] is True
    assert m2["passed"] is False
    assert m2["play_count"] == 1, "同一 game_session_id 的进入与结算不得重复计次"
    assert m2["learning_record"]["result_count"] == 1
    assert m2["best_score"] == 25
    assert m2["best_stars"] == 0
    assert m2["last_score"] == 25

    # 4. 第二次进入并独立通关（100 分，3 星）
    r_nav2 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "island", "lesson_id": "maze-stage-1"},
        headers=ALICE,
    )
    sid2 = r_nav2.json()["game_session"]["session_id"]
    r_pass = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-stage-1",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 100,
            "attempts": 8,
            "wrong_count": 0,
            "hints_used": 0,
            "duration_sec": 58,
            "game_session_id": sid2,
        },
        headers=ALICE,
    )
    assert r_pass.status_code == 200, r_pass.text
    assert r_pass.json()["stars"] == 3

    r3 = client.get("/api/agent/lessons", params={"pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE)
    d3 = r3.json()
    m3 = next(x for x in d3["lessons"] if x["id"] == "maze-stage-1")
    assert m3["play_status"] == "passed"
    assert m3["played"] is True
    assert m3["passed"] is True
    assert m3["completed"] is True
    assert m3["play_count"] == 2
    assert m3["learning_record"]["result_count"] == 2
    assert m3["best_score"] == 100
    assert m3["best_stars"] == 3
    assert m3["last_score"] == 100
    assert m3["learning_record"]["last_stars"] == 3
    assert m3["last_played_at"] is not None
    assert d3["progress_summary"]["passed_count"] == 1
    assert d3["progress_summary"]["played_not_passed_count"] == 0
    # 未玩关始终排在已通关关前面
    assert d3["lessons"][0]["play_status"] == "unplayed"
    assert d3["lessons"][-1]["id"] == "maze-stage-1"


def test_demo_mode_not_polluting_and_tainted_marks_played_not_passed_and_dynamic_lesson(client: TestClient):
    """波波演示不误标为孩子已玩；AI 协助局标 played_not_passed（不误通关也不漏玩过）；动态关与多学科同样生效。"""
    pid = _make_profile(client, ALICE, "甜甜")

    # 1. 纯波波演示 play_mode='demo' -> 孩子未玩，仍为 unplayed
    r_demo = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-stage-2",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 100,
            "attempts": 5,
            "wrong_count": 0,
            "duration_sec": 30,
            "play_mode": "demo",
        },
        headers=ALICE,
    )
    assert r_demo.status_code == 200
    d_demo = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE).json()
    m2 = next(x for x in d_demo["lessons"] if x["id"] == "maze-stage-2")
    assert m2["play_status"] == "unplayed" and m2["played"] is False and m2["play_count"] == 0

    # 2. AI 改写/协助局（play_mode='normal', tainted_by_ai=True）-> played=True, passed=False (played_not_passed)
    r_taint = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-stage-3",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 95,
            "attempts": 5,
            "wrong_count": 0,
            "duration_sec": 40,
            "tainted_by_ai": True,
            "taint_reason": "host_js_injected",
        },
        headers=ALICE,
    )
    assert r_taint.status_code == 200
    d_taint = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE).json()
    m3 = next(x for x in d_taint["lessons"] if x["id"] == "maze-stage-3")
    assert m3["play_status"] == "played_not_passed"
    assert m3["played"] is True
    assert m3["passed"] is False
    assert m3["best_stars"] == 0
    assert m3["best_score"] == 95

    # 3. 多学科（math / science / english）+ 动态关均准确回显
    for pk, lid, dom in [
        ("age-4-5", "w01-math-count", "math"),
        ("english", "en-k34-rhyme-animals", "english"),
    ]:
        rr = client.post(
            f"/api/profiles/{pid}/lesson-result",
            json={"lesson_id": lid, "pack_id": pk, "domain": dom, "score": 90, "attempts": 5, "wrong_count": 0, "duration_sec": 25},
            headers=ALICE,
        )
        assert rr.status_code == 200
    r_dyn = client.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "dyn-982-coding",
            "pack_id": "island",
            "week": 99,
            "title": "专属迷宫挑战",
            "domain": "coding",
            "kind": "html",
            "html": "<p>ok</p>",
        },
        headers=ALICE,
    )
    assert r_dyn.status_code == 201
    client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "island", "lesson_id": "dyn-982-coding"},
        headers=ALICE,
    )

    d_math = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "age-4-5", "q": "w01-math-count"}, headers=ALICE).json()
    assert d_math["lessons"][0]["play_status"] == "passed" and d_math["lessons"][0]["best_stars"] == 3

    d_en = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "english", "q": "en-k34-rhyme-animals"}, headers=ALICE).json()
    assert d_en["lessons"][0]["play_status"] == "passed"

    d_dyn = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "q": "dyn-982-coding"}, headers=ALICE).json()
    assert d_dyn["lessons"][0]["id"] == "dyn-982-coding"
    assert d_dyn["lessons"][0]["play_status"] == "played_not_passed"
    assert d_dyn["lessons"][0]["played"] is True


def test_legacy_kids_db_historical_records_compatible(client: TestClient):
    """兼容 /data/kids.db 存量历史数据（含 pack_id='' 老记录与无 game_session_id 记录），无需清库直接反映。"""
    pid = _make_profile(client, ALICE, "老用户宝")
    db_path = client.app.state.settings.db_path
    conn = sqlite3.connect(db_path)
    try:
        # 模拟老版本写入的历史记录：1) pack_id='' 的 maze-stage-1 通关；2) 常规 pack_id='island' 的 maze-stage-2 两次记录
        conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,"
            "attempts,wrong_count,hints_used,duration_sec,day,created_at,play_mode,tainted_by_ai,taint_reason,js_injected,game_session_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'normal',0,'',0,'')",
            (pid, "", "maze-stage-1", "coding", "block_maze", 85, 2, 2, 8, 1, 0, 62, "2026-12-20", "2026-12-20T09:15:00+00:00"),
        )
        conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,"
            "attempts,wrong_count,hints_used,duration_sec,day,created_at,play_mode,tainted_by_ai,taint_reason,js_injected,game_session_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'normal',0,'',0,'')",
            (pid, "island", "maze-stage-2", "coding", "block_maze", 30, 0, 0, 5, 4, 2, 40, "2026-12-21", "2026-12-21T10:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,"
            "attempts,wrong_count,hints_used,duration_sec,day,created_at,play_mode,tainted_by_ai,taint_reason,js_injected,game_session_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'normal',0,'',0,'')",
            (pid, "island", "maze-stage-2", "coding", "block_maze", 100, 3, 3, 6, 0, 0, 55, "2026-12-22", "2026-12-22T11:30:00+00:00"),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "domain": "coding", "limit": 30}, headers=ALICE)
    assert r.status_code == 200
    items = {x["id"]: x for x in r.json()["lessons"]}
    assert items["maze-stage-1"]["play_status"] == "passed"
    assert items["maze-stage-1"]["played"] is True
    assert items["maze-stage-1"]["best_score"] == 85
    assert items["maze-stage-1"]["best_stars"] == 2
    assert items["maze-stage-1"]["play_count"] == 1
    assert items["maze-stage-1"]["last_played_at"] == "2026-12-20T09:15:00+00:00"

    assert items["maze-stage-2"]["play_status"] == "passed"
    assert items["maze-stage-2"]["play_count"] == 2
    assert items["maze-stage-2"]["best_score"] == 100
    assert items["maze-stage-2"]["best_stars"] == 3
    assert items["maze-stage-2"]["last_score"] == 100


def test_play_status_filter_sorting_parent_prefs_and_all_passed_fallback(client: TestClient):
    """验证 play_status 过滤、未玩优先排序、家长偏好优先兼容，以及全通关时低星优先兜底。"""
    pid = _make_profile(client, ALICE, "排排")
    pt = _unlock_parent(client, ALICE)
    ph = {**ALICE, "X-Parent-Token": pt}

    # 设置 coding 为重点多推、english 为完全屏蔽
    r_pref = client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={"modes": {"coding": "prioritized", "english": "blocked"}},
        headers=ph,
    )
    assert r_pref.status_code == 200

    # 在 sample 包（共 4 关）全部通关，给不同星数验证全通关兜底排序（低星在前）
    sample_lessons = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "sample", "limit": 30}, headers=ALICE).json()["lessons"]
    assert len(sample_lessons) >= 2
    # 第一关拿 3 星，第二关拿 1 星，其余拿 2 星
    for idx, les in enumerate(sample_lessons):
        score = 100 if idx == 0 else (50 if idx == 1 else 75)
        client.post(
            f"/api/profiles/{pid}/lesson-result",
            json={"lesson_id": les["id"], "pack_id": "sample", "domain": les["domain"], "score": score, "attempts": 3, "wrong_count": 0, "duration_sec": 20},
            headers=ALICE,
        )

    r_all_done = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "sample", "limit": 30}, headers=ALICE).json()
    assert r_all_done["progress_summary"]["all_played"] is True
    assert r_all_done["progress_summary"]["all_passed"] is True
    assert "全部通关" in r_all_done["recommendation_hint"]
    # 1 星关（idx==1）应排在 3 星关（idx==0）之前
    ordered_ids = [x["id"] for x in r_all_done["lessons"]]
    assert ordered_ids.index(sample_lessons[1]["id"]) < ordered_ids.index(sample_lessons[0]["id"])

    # 通关 maze-stage-1，验证在 coding 重点类里，未玩 coding 排第一，maze-stage-1 沉到未玩 coding 之后
    client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "maze-stage-1", "pack_id": "island", "domain": "coding", "score": 100, "attempts": 8, "wrong_count": 0, "duration_sec": 45},
        headers=ALICE,
    )
    r_mix = client.get("/api/agent/lessons", params={"profile_id": pid, "limit": 40}, headers=ALICE).json()
    assert all((x.get("meta") or {}).get("category") != "english" for x in r_mix["lessons"])
    assert r_mix["lessons"][0].get("prioritized") is True
    assert r_mix["lessons"][0]["play_status"] == "unplayed"
    assert r_mix["lessons"][0]["id"] != "maze-stage-1"

    # play_status 精确过滤：unplayed / passed / played
    r_unplayed = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "domain": "coding", "play_status": "unplayed"}, headers=ALICE).json()
    assert all(x["play_status"] == "unplayed" for x in r_unplayed["lessons"])
    assert "maze-stage-1" not in {x["id"] for x in r_unplayed["lessons"]}
    # progress_summary 仍反映该筛选域的全集进度
    assert r_unplayed["progress_summary"]["passed_count"] == 1

    r_passed = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "domain": "coding", "play_status": "passed"}, headers=ALICE).json()
    assert [x["id"] for x in r_passed["lessons"]] == ["maze-stage-1"]

    r_played = client.get("/api/agent/lessons", params={"profile_id": pid, "pack_id": "island", "domain": "coding", "play_status": "played"}, headers=ALICE).json()
    assert [x["id"] for x in r_played["lessons"]] == ["maze-stage-1"]


def test_agent_navigate_fuzzy_avoids_already_played_lessons(client: TestClient):
    """POST /api/agent/navigate 按 query/template 模糊寻课时自动避开已玩/已通关关卡，显式 lesson_id 仍精确打开。"""
    pid = _make_profile(client, ALICE, "迷宫侠")

    r1 = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "迷宫"}, headers=ALICE)
    assert r1.status_code == 200, r1.text
    lid1 = r1.json()["lesson"]["id"]
    pk1 = r1.json()["lesson"]["pack_id"]

    # 通关第一关
    client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": lid1, "pack_id": pk1, "domain": "coding", "score": 100, "attempts": 5, "wrong_count": 0, "duration_sec": 30},
        headers=ALICE,
    )

    # 再次按 query="迷宫" 寻课 -> 自动切到未玩的新迷宫关，绝不重复推荐 lid1
    r2 = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "迷宫"}, headers=ALICE)
    assert r2.status_code == 200, r2.text
    lid2 = r2.json()["lesson"]["id"]
    assert lid2 != lid1, f"模糊导航应避开已通关关卡 {lid1}，实际重复返回 {lid2}"

    # 显式按 lesson_id 导航（主动重玩）仍精确打开 lid1
    r3 = client.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": lid1, "pack_id": pk1}, headers=ALICE)
    assert r3.status_code == 200
    assert r3.json()["lesson"]["id"] == lid1


def test_security_profile_and_owner_isolation_and_input_validation(client: TestClient):
    """安全验证：同账号多孩子隔离、跨账号越权 profile_id 严格 404 拒绝、catalog 防泄漏、非法参数 422。"""
    kid_a = _make_profile(client, ALICE, "大宝")
    kid_b = _make_profile(client, ALICE, "二宝")
    bob_kid = _make_profile(client, BOB, "小博")

    # 大宝通关 maze-stage-1
    client.post(
        f"/api/profiles/{kid_a}/lesson-result",
        json={"lesson_id": "maze-stage-1", "pack_id": "island", "domain": "coding", "score": 100, "attempts": 8, "wrong_count": 0, "duration_sec": 42},
        headers=ALICE,
    )

    # 1. 同账号跨孩子隔离：大宝 passed，二宝仍是 unplayed
    la = client.get("/api/agent/lessons", params={"profile_id": kid_a, "pack_id": "island", "q": "maze-stage-1"}, headers=ALICE).json()["lessons"][0]
    lb = client.get("/api/agent/lessons", params={"profile_id": kid_b, "pack_id": "island", "q": "maze-stage-1"}, headers=ALICE).json()["lessons"][0]
    assert la["play_status"] == "passed" and la["played"] is True and la["best_stars"] == 3
    assert lb["play_status"] == "unplayed" and lb["played"] is False and lb["play_count"] == 0

    # 2. 跨账号越权：Bob 指定 Alice 的 kid_a -> 严格 404 拒绝
    r_idor = client.get("/api/agent/lessons", params={"profile_id": kid_a, "pack_id": "island", "q": "maze-stage-1"}, headers=BOB)
    assert r_idor.status_code == 404

    # Bob 查自己的孩子 -> 完全不受大宝记录影响
    r_bob = client.get("/api/agent/lessons", params={"profile_id": bob_kid, "pack_id": "island", "q": "maze-stage-1"}, headers=BOB)
    assert r_bob.status_code == 200
    assert r_bob.json()["lessons"][0]["play_status"] == "unplayed"

    # 3. /api/courses/island/catalog 越权防护：Bob 传 Alice 的 profile_id 不附带 learning_record
    r_cat_idor = client.get(f"/api/courses/island/catalog?view=summary&profile_id={kid_a}", headers=BOB)
    assert r_cat_idor.status_code == 200
    all_cat_bob = [l for w in r_cat_idor.json()["weeks"] for l in w["lessons"]]
    m_bob = next(l for l in all_cat_bob if l["id"] == "maze-stage-1")
    assert "learning_record" not in m_bob

    # 4. 非法 play_status（SQLi / XSS 载荷）-> 422 且不反射脚本
    for bad in ("' OR 1=1--", "<script>alert(1)</script>", "invalid_enum"):
        r_bad = client.get("/api/agent/lessons", params={"profile_id": kid_a, "play_status": bad}, headers=ALICE)
        assert r_bad.status_code == 422
        assert "<script>" not in r_bad.text


def test_catalog_learning_record_and_etag_invalidation_and_manifest_contract(client: TestClient):
    """验证 /catalog?profile_id=... 附带轻量 learning_record、ETag 随进度更新失效，以及 site.json 与三处 system_prompt 契约。"""
    pid = _make_profile(client, ALICE, "目录宝")

    r_c0 = client.get(f"/api/courses/island/catalog?view=summary&profile_id={pid}", headers=ALICE)
    assert r_c0.status_code == 200
    etag0 = r_c0.headers.get("etag")
    assert etag0
    assert "no-cache" in (r_c0.headers.get("cache-control") or "")
    m0 = next(l for w in r_c0.json()["weeks"] for l in w["lessons"] if l["id"] == "maze-stage-1")
    assert m0["learning_record"]["status"] == "unplayed"
    assert m0["learning_record"]["played"] is False

    # 无变更时命中 304
    r_304 = client.get(f"/api/courses/island/catalog?view=summary&profile_id={pid}", headers={**ALICE, "If-None-Match": etag0})
    assert r_304.status_code == 304

    # 通关 maze-stage-1 后旧 ETag 必须失效并返回最新 passed 记录
    client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "maze-stage-1", "pack_id": "island", "domain": "coding", "score": 100, "attempts": 8, "wrong_count": 0, "duration_sec": 40},
        headers=ALICE,
    )
    r_c1 = client.get(f"/api/courses/island/catalog?view=summary&profile_id={pid}", headers={**ALICE, "If-None-Match": etag0})
    assert r_c1.status_code == 200
    assert r_c1.headers.get("etag") != etag0
    m1 = next(l for w in r_c1.json()["weeks"] for l in w["lessons"] if l["id"] == "maze-stage-1")
    assert m1["learning_record"]["status"] == "passed"
    assert m1["learning_record"]["played"] is True
    assert m1["learning_record"]["passed"] is True
    assert m1["learning_record"]["best_stars"] == 3

    # site.json list_lessons 工具定义 + 三处 system_prompt 字节一致且 <= 4000
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert site["agent"]["system_prompt"] == site["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000
    for token in ("list_lessons", "play_status", "unplayed", "played_not_passed", "passed", "严禁重复推荐"):
        assert token in SITE_AGENT_SYSTEM_PROMPT, f"system_prompt 缺少关键防重指引: {token}"

    ll_api = next(a for a in site["api"] if a["name"] == "list_lessons")
    assert ll_api["path"] == "/api/agent/lessons"
    props = ll_api["input_schema"]["properties"]
    assert {"profile_id", "pack_id", "domain", "category", "difficulty", "play_status", "q", "limit"} <= set(props.keys())
    assert "play_status" in ll_api["summary"] and "逐关学习记录" in ll_api["summary"]
