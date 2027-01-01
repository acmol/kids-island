"""目标 #1145 回归测试：count_bond 凑数/减法题缺陷修复 + 不再主动出减法/反向凑数题策略全链路守卫。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import courses as courses_mod
from backend.app import daily_quest, learning_prefs, variant_gen
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def client(tmp_path: Path):
    db_path = tmp_path / "kids_1145.db"
    app = create_app(Settings(db_path=db_path, allow_local_owner=True))
    with TestClient(app) as c:
        yield c, app


def _create_profile(client: TestClient, nickname: str = "七喜", difficulty: str = "easy") -> int:
    r = client.post("/api/profiles", json={"nickname": nickname, "theme": "island", "difficulty": difficulty})
    assert r.status_code in (200, 201), r.text
    return int(r.json()["id"])


def _assert_not_subtraction(app, lesson_id: str, pack_id: str | None = None, ctx: str = "") -> None:
    found = app.state.courses.find_lesson(lesson_id, pack_id or None) or app.state.courses.find_lesson(lesson_id)
    assert found is not None, f"{ctx}: lesson not found {lesson_id}"
    _, les, _ = found
    assert hasattr(courses_mod, "is_subtraction_or_reverse_bond_lesson"), (
        "缺少统一减法/反向凑数识别函数 is_subtraction_or_reverse_bond_lesson"
    )
    is_sub, reason = courses_mod.is_subtraction_or_reverse_bond_lesson(les)
    assert not is_sub, f"{ctx}: 主动推荐泄露了减法/反向凑数关 {lesson_id} ({les.title}): {reason}"


def test_subtraction_and_bond_detector_accuracy(client):
    _, app = client
    store = app.state.courses
    assert hasattr(courses_mod, "is_subtraction_or_reverse_bond_lesson"), (
        "缺少统一减法/反向凑数识别函数 is_subtraction_or_reverse_bond_lesson"
    )

    must_detect = [
        ("w05-math-bond", "age-4-5"),
        ("w06-math-bond", "age-4-5"),
        ("w08-math-bond", "age-4-5"),
        ("w10-math-sub", "age-4-5"),
        ("island-tpl-count-bond", "island"),
        ("arith-add-04", "island"),
        ("arith-sub-01", "island"),
        ("arith-sub-02", "island"),
        ("arith-sub-05", "island"),
        ("arith-mix-01", "island"),
        ("arith-mix-02", "island"),
        ("arith-all-01", "island"),
        ("pv100-sub20-01", "island"),
        ("pv100-sub100-02", "island"),
        ("pv100-chain-01", "island"),
        ("pv100-puzzle-01", "island"),
    ]
    for lid, pk in must_detect:
        found = store.find_lesson(lid, pk)
        assert found is not None, f"missing lesson {lid}"
        is_sub, reason = courses_mod.is_subtraction_or_reverse_bond_lesson(found[1])
        assert is_sub and reason, f"应当识别为减法/反向凑数关却漏检: {lid}"

    must_allow = [
        ("w01-math-count", "age-4-5"),
        ("w02-math-count", "age-4-5"),
        ("w03-math-compare", "age-4-5"),
        ("w09-math-add", "age-4-5"),
        ("arith-add-01", "island"),
        ("arith-add-02", "island"),
        ("arith-add-03", "island"),
        ("arith-mul-01", "island"),
        ("arith-div-01", "island"),
        ("pv100-num-01", "island"),
        ("pv100-add20-01", "island"),
    ]
    for lid, pk in must_allow:
        found = store.find_lesson(lid, pk)
        assert found is not None, f"missing lesson {lid}"
        is_sub, reason = courses_mod.is_subtraction_or_reverse_bond_lesson(found[1])
        assert not is_sub, f"纯点数/加法/乘除关不应被误判为减法关: {lid} ({reason})"


def test_preschool_intro_lessons_positive_and_w05_subtitle_accurate(client):
    """4-5 岁入门关 w02-math-count / w03-math-compare 已去除 bond 反向求差题；w05-math-bond 副标题与道具一致。"""
    _, app = client
    store = app.state.courses
    for lid in ("w02-math-count", "w03-math-compare"):
        found = store.find_lesson(lid, "age-4-5")
        assert found is not None
        rounds = (found[1].args or {}).get("rounds") or []
        rtypes = [r.get("type") for r in rounds]
        assert "bond" not in rtypes and "sub" not in rtypes, f"{lid} 仍混杂减法/反向凑数回合: {rtypes}"

    w05 = store.find_lesson("w05-math-bond", "age-4-5")
    assert w05 is not None
    sub_text = str(w05[1].subtitle or "")
    assert "小草莓" not in sub_text, f"w05-math-bond 副标题仍提及不存在的道具小草莓: {sub_text}"
    assert "苹果" in sub_text and "恐龙蛋" in sub_text


def test_post_clear_choices_never_recommend_subtraction_or_bond(client):
    """复现 Task #3194 现场：通关 w03-math-compare / w01-math-count / arith-add-01 后，3 选 1 绝不推出 w05-math-bond 或减法关。"""
    c, app = client
    pid = _create_profile(c, "七喜", "easy")
    with sqlite3.connect(app.state.settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        prow = conn.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
        for lid, pk in [
            ("w03-math-compare", "age-4-5"),
            ("w01-math-count", "age-4-5"),
            ("w02-math-count", "age-4-5"),
            ("arith-add-01", "island"),
            ("w05-math-bond", "age-4-5"),
        ]:
            nc = daily_quest.build_post_clear_choices(
                conn,
                prow,
                app.state.courses,
                lesson_id=lid,
                pack_id=pk,
                today="2027-01-01",
                now="2027-01-01T18:00:00+08:00",
            )
            items = nc.get("items") or []
            assert len(items) == 3, f"通关 {lid} 推荐不足 3 项: {items}"
            for it in items:
                assert it["lesson_id"] != "w05-math-bond", f"通关 {lid} 后仍推荐了事故关 w05-math-bond"
                _assert_not_subtraction(app, it["lesson_id"], it.get("pack_id"), ctx=f"post_clear({lid})")


def test_daily_quest_reroll_wrong_review_and_reconcile_exclude_subtraction(client):
    """每日三关生成、换一换、错题自动复习与历史未完成槽位纠偏均不推出减法/反向凑数关。"""
    c, app = client
    pid = _create_profile(c, "七喜", "easy")

    # 1. 写入 w05-math-bond 与 arith-sub-01 错题，确保不会通过错题复习槽 0 被重新主动推出
    for lid, pk in [("w05-math-bond", "age-4-5"), ("arith-sub-01", "island")]:
        r_ev = c.post(
            f"/api/profiles/{pid}/events",
            json={
                "event": "lesson.result",
                "lesson_id": lid,
                "pack_id": pk,
                "domain": "math",
                "template": "count_bond",
                "score": 40,
                "stars": 0,
                "correct": 1,
                "wrong": 4,
                "hints": 2,
                "duration_s": 30,
            },
        )
        assert r_ev.status_code == 200, r_ev.text

    r_dq = c.get(f"/api/profiles/{pid}/daily-quest")
    assert r_dq.status_code == 200, r_dq.text
    dq = r_dq.json()
    for sl in dq["slots"]:
        assert sl["lesson_id"] not in ("w05-math-bond", "arith-sub-01"), (
            f"每日三关初始槽位仍推了减法/凑数关: {sl}"
        )
        _assert_not_subtraction(app, sl["lesson_id"], sl.get("pack_id"), ctx="daily_quest_initial")

    # 2. 连续换一换 6 次也不出现减法/凑数关
    for slot_i in range(3):
        for _ in range(2):
            rr = c.post(f"/api/profiles/{pid}/daily-quest/reroll", json={"slot_index": slot_i})
            assert rr.status_code == 200, rr.text
            for sl in rr.json()["slots"]:
                _assert_not_subtraction(app, sl["lesson_id"], sl.get("pack_id"), ctx=f"daily_quest_reroll({slot_i})")

    # 3. 模拟线上旧数据：当日未完成槽位已经落库为 w05-math-bond，刷新接口必须自动纠偏替换
    with sqlite3.connect(app.state.settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT day, slots_json FROM daily_quests WHERE profile_id=?", (pid,)).fetchone()
        slots = json.loads(row["slots_json"])
        slots[0]["lesson_id"] = "w05-math-bond"
        slots[0]["pack_id"] = "age-4-5"
        slots[0]["title"] = "5 以内实物分与合"
        conn.execute(
            "UPDATE daily_quests SET slots_json=? WHERE profile_id=? AND day=?",
            (json.dumps(slots, ensure_ascii=False), pid, row["day"]),
        )
        conn.commit()

    r_dq2 = c.get(f"/api/profiles/{pid}/daily-quest")
    assert r_dq2.status_code == 200
    for sl in r_dq2.json()["slots"]:
        assert sl["lesson_id"] != "w05-math-bond", "已落库未完成减法/凑数槽位刷新时未被自动替换"
        _assert_not_subtraction(app, sl["lesson_id"], sl.get("pack_id"), ctx="daily_quest_reconcile")


def test_agent_lessons_and_navigate_exclude_subtraction_by_default_but_allow_explicit_with_security(client):
    """AI 默认查课与泛导航不推减法/反向凑数关；显式点名仍可控且严守家长屏蔽 403。"""
    c, app = client
    pid = _create_profile(c, "七喜", "easy")

    # 默认查数学课：零减法、零反向凑数
    r_list = c.get(f"/api/agent/lessons?profile_id={pid}&domain=math&limit=100")
    assert r_list.status_code == 200, r_list.text
    body = r_list.json()
    assert body["lessons"], "默认数学课列表不应为空"
    for item in body["lessons"]:
        assert item["id"] not in ("w05-math-bond", "arith-sub-01", "w10-math-sub"), (
            f"agent/lessons 默认仍返回减法/凑数关: {item['id']}"
        )
        _assert_not_subtraction(app, item["id"], item.get("pack_id"), ctx="agent_lessons_default")

    # 显式 include_subtraction=true 时仍可查到
    r_inc = c.get(f"/api/agent/lessons?profile_id={pid}&domain=math&include_subtraction=true&limit=100")
    assert r_inc.status_code == 200
    ids_inc = {x["id"] for x in r_inc.json()["lessons"]}
    assert "w05-math-bond" in ids_inc and "arith-sub-01" in ids_inc

    # 泛关键词导航（数学 / 算术 / template=count_bond）绝不挑出减法/反向凑数关
    for payload in [
        {"profile_id": pid, "query": "数学"},
        {"profile_id": pid, "query": "算术"},
        {"profile_id": pid, "template": "count_bond"},
    ]:
        r_nav = c.post("/api/agent/navigate", json=payload)
        assert r_nav.status_code == 200, r_nav.text
        lid = r_nav.json()["lesson"]["id"]
        pk = r_nav.json()["lesson"]["pack_id"]
        _assert_not_subtraction(app, lid, pk, ctx=f"agent_navigate({payload})")

    # 显式按 lesson_id 仍可直达（例如家长/测试手动点开）
    r_exact = c.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w05-math-bond"})
    assert r_exact.status_code == 200, r_exact.text
    assert r_exact.json()["lesson"]["id"] == "w05-math-bond"

    # 安全校验：家长屏蔽 math 类别后，即使显式 lesson_id 也必须 403 拦截
    with sqlite3.connect(app.state.settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        learning_prefs.set_profile_preferences(
            conn, pid, {"math": "blocked"}, now="2027-01-01T18:00:00+08:00", courses=app.state.courses
        )
    r_blk = c.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w05-math-bond"})
    assert r_blk.status_code == 403, f"家长屏蔽数学后直链应被 403 拦截，实际 {r_blk.status_code}"


def test_system_prompt_sync_budget_and_no_subtraction_rule():
    """site.json 与 tonglu.py 三处 system_prompt 一致、<=3400 字且含禁主动出减法约束。"""
    sj = json.loads((ROOT / "site.json").read_text("utf-8"))
    p1 = str(sj["agent"]["system_prompt"])
    p2 = str(sj["site_agent"]["system_prompt"])
    p3 = str(SITE_AGENT_SYSTEM_PROMPT)
    assert p1 == p2 == p3, "三处 system_prompt 发生漂移"
    assert len(p1) <= 3400, f"system_prompt 超出 3400 字健康预算: {len(p1)}"
    assert "减法" in p1, "system_prompt 缺少禁止主动出减法/反向凑数题约束"


def test_variant_gen_bond_extra_within_schema_bounds():
    """count_bond bond 变式生成的 extra 必须严格满足 Schema 上界 (0..5)。"""
    base_args = {
        "title": "10 凑数",
        "theme": "meadow",
        "item": "apple:red",
        "rounds": [{"type": "bond", "total": 10, "given": 2, "extra": 2, "prompt": "凑够 10 个"}],
    }
    for seed in range(1, 30):
        v_args, _ = variant_gen.generate_variant_args("count_bond", base_args, seed=seed, lesson_title="测试")
        rd = v_args["rounds"][0]
        assert 0 <= int(rd.get("extra", 2)) <= 5, f"seed={seed} 生成非法 extra={rd.get('extra')}"
