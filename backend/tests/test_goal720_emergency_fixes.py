"""目标 #720 后端回归测试：
1. 连错 3 次 / 5 次 / 10 次绝不自动强切当前关卡（无 stage.show）；
2. 全仓上线课程零「汉字找朋友」（island-hanzi*）且零声控能量/吹气/大声喊能量条关卡与回合；
3. SQLite 已有旧课历史成绩/星星完好兼容 + 启动清理旧 dynamic_lessons + 禁止新建能量关；
4. add_level 契约（lesson_id + navigate_now + 兼容 open_now）；
5. navigate_stage 路由与错误透传（template/query/lesson_id、未知模板 422 返回合法清单、不静默回退 companion/default）；
6. stage.show 携带 lesson_id/lesson_title 元信息供前端精准记账；
7. 安全隔离（跨账号越权 404 + 恶意 HTML 422）。
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore, is_retired_lesson_spec
from backend.app.db import connect, init_db
from backend.app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-720"}
BOB = {"x-supai-user-id": "bob-720"}


def _director_client(tmp_path: Path):
    s = Settings(
        db_path=tmp_path / "kids720.db",
        ai_provider="director",
        secret="sec-720",
        allow_local_owner=False,
    )
    app = create_app(s)
    return TestClient(app), s


def test_consecutive_wrong_never_auto_switches_stage(tmp_path):
    """P0：连错 2/3/5/10 次绝不发 stage.show 切走当前关卡。"""
    c, _ = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "糖糖"}, headers=ALICE).json()["id"]
    nav = c.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-stage-6"}, headers=ALICE)
    assert nav.status_code == 200
    cursor = nav.json()["event_ids"][-1]

    for wrong_n in (1, 2, 3, 5, 10):
        resp = c.post(
            f"/api/profiles/{pid}/events",
            json={
                "event": "stage.wrong",
                "lesson_id": "maze-stage-6",
                "consecutive_wrong": wrong_n,
                "selected": "left",
                "expected": "right",
            },
            headers=ALICE,
        )
        assert resp.status_code == 200
        evs = c.get(f"/api/profiles/{pid}/stage/events?after={cursor}", headers=ALICE).json()["events"]
        for ev in evs:
            assert ev["command"]["op"] != "stage.show", f"连错 {wrong_n} 次不应强切舞台: {ev}"
        if wrong_n >= 2:
            ops = [e["command"]["op"] for e in evs]
            assert ops == ["subtitle.speak", "stage.act"]
        if evs:
            cursor = evs[-1]["id"]

    # 当前舞台仍停留在原始迷宫关
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["lesson_id"] == "maze-stage-6"
    assert st["stage"]["template"] == "block_maze"


def test_zero_retired_hanzi_and_zero_energy_blow_lessons_across_all_packs(tmp_path):
    """P0 全仓扫描：0 个 island-hanzi*、0 个 speak-energy*、0 个含 energy/吹气/大声喊能量条的关卡或回合。"""
    cs = CourseStore(ROOT / "courses")
    packs = cs.packs()
    assert len(packs) >= 2

    forbidden_energy_phrases = ("对着麦克风吹气", "魔法能量", "能量条", "吹大彩虹泡泡", "吹转七彩小风车", "叫醒瞌睡小熊", "吹跑调皮小乌云")
    scanned = 0
    kept_speak = []

    for lp in packs:
        for w in lp.pack.weeks:
            for les in w.lessons:
                scanned += 1
                assert not les.id.startswith("island-hanzi"), f"残留旧版汉字找朋友: {les.id}"
                assert "汉字找朋友" not in (les.title or ""), f"残留旧版汉字找朋友标题: {les.id}"
                assert "汉字找朋友" not in (les.html or ""), f"残留旧版汉字找朋友 HTML: {les.id}"
                assert not les.id.startswith("speak-energy"), f"残留声控能量关: {les.id}"
                retired, reason = is_retired_lesson_spec(
                    lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html
                )
                assert not retired, f"课程 {les.id} 命中下线规则: {reason}"

                if isinstance(les.args, dict) and isinstance(les.args.get("rounds"), list):
                    for idx, rnd in enumerate(les.args["rounds"]):
                        assert rnd.get("type") != "energy", f"课程 {les.id} 第 {idx+1} 轮残留 energy 回合"
                        p_txt = str(rnd.get("prompt") or "")
                        for phrase in forbidden_energy_phrases:
                            assert phrase not in p_txt, f"课程 {les.id} 残留能量/吹气文案 {phrase!r}"

                if les.template == "speak_quest":
                    kept_speak.append(les.id)

    assert scanned >= 100
    assert {"speak-word-01", "speak-word-02", "speak-word-03", "speak-word-04", "speak-word-05", "speak-mix-01", "speak-mix-04"} == set(kept_speak)

    # 同步核验 API /api/courses/island/catalog 与 /api/agent/lessons
    c, _ = _director_client(tmp_path)
    cat = c.get("/api/courses/island/catalog", headers=ALICE).json()
    cat_ids = {l["id"] for w in cat["weeks"] for l in w["lessons"]}
    assert not any(i.startswith("island-hanzi") or i.startswith("speak-energy") for i in cat_ids)
    assert {"speak-mix-02", "speak-mix-03", "speak-mix-05"}.isdisjoint(cat_ids)

    ag = c.get("/api/agent/lessons?limit=100", headers=ALICE).json()
    ag_ids = {l["id"] for l in ag["lessons"]}
    assert not any(i.startswith("island-hanzi") or i.startswith("speak-energy") for i in ag_ids)
    assert {"speak-mix-02", "speak-mix-03", "speak-mix-05"}.isdisjoint(ag_ids)


def test_legacy_db_records_preserved_and_retired_dynamic_lessons_cleaned(tmp_path):
    """P0 DB 兼容：保留既有星星/成绩/错题/识字统计，自动清理已下线的 dynamic_lessons 并拦截新建。"""
    db_path = tmp_path / "legacy_kids.db"
    init_db(db_path)
    conn = connect(db_path)
    try:
        conn.execute(
            "INSERT INTO profiles(id,owner_id,nickname,theme,stars,unlocked_outfits,daily_limit_minutes,difficulty,parent_note,parent_note_week,created_at) "
            "VALUES (1,'alice-720','小宝','island',9,'[\"dino_hat\"]',20,'normal','','','2026-12-19T00:00:00')"
        )
        conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,attempts,wrong_count,hints_used,duration_sec,day,created_at) "
            "VALUES (1,'island','island-hanzi-2','literacy','html',100,3,3,1,0,0,12,'2026-12-19','2026-12-19T10:00:00')"
        )
        conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,attempts,wrong_count,hints_used,duration_sec,day,created_at) "
            "VALUES (1,'island','speak-energy-01','science','speak_quest',95,3,3,2,0,0,20,'2026-12-19','2026-12-19T10:05:00')"
        )
        conn.execute(
            "INSERT INTO known_hanzi(profile_id,hanzi,lesson_id,first_seen) VALUES (1,'日','island-hanzi-2','2026-12-19T10:00:00')"
        )
        # 注入两条已下线动态课 + 一条合法动态课
        conn.execute(
            "INSERT INTO dynamic_lessons(owner_id,pack_id,week,lesson_id,title,domain,kind,template,args_json,html,subtitle,hanzi_json,created_at) "
            "VALUES ('alice-720','island',99,'speak-energy-99','旧吹泡泡','science','template','speak_quest',?,NULL,'','[]','2026-12-19T10:00:00')",
            (json.dumps({"rounds": [{"type": "energy", "scene": "bubble"}]}),),
        )
        conn.execute(
            "INSERT INTO dynamic_lessons(owner_id,pack_id,week,lesson_id,title,domain,kind,template,args_json,html,subtitle,hanzi_json,created_at) "
            "VALUES ('alice-720','island',99,'dyn-valid-say-01','合法开口关','literacy','template','speak_quest',?,NULL,'','[]','2026-12-19T10:00:00')",
            (json.dumps({"rounds": [{"type": "say", "target": "花"}]}),),
        )
        conn.commit()
    finally:
        conn.close()

    app = create_app(Settings(db_path=db_path, ai_provider="director", secret="sec-720", allow_local_owner=False))
    c = TestClient(app)

    # 1. 既有星星、历史成绩、统计与识字全部完好不报错
    prof = c.get("/api/profiles/1", headers=ALICE).json()
    assert prof["stars"] == 9
    prog = c.get("/api/profiles/1/progress", headers=ALICE).json()
    assert "island/island-hanzi-2" in prog and "island/speak-energy-01" in prog
    stats = c.get("/api/profiles/1/stats", headers=ALICE).json()
    assert stats["summary"]["total_stars"] == 9 and stats["summary"]["results"] == 2
    hanzi = c.get("/api/profiles/1/hanzi", headers=ALICE).json()
    assert [h["hanzi"] for h in hanzi] == ["日"]

    # 2. 旧下线动态课已在启动时清理，合法动态课保留
    dyn_list = c.get("/api/courses/dynamic/lessons", headers=ALICE).json()["lessons"]
    assert [d["lesson_id"] for d in dyn_list] == ["dyn-valid-say-01"]
    cat = c.get("/api/courses/island/catalog", headers=ALICE).json()
    cat_ids = {l["id"] for w in cat["weeks"] for l in w["lessons"]}
    assert "speak-energy-99" not in cat_ids and "dyn-valid-say-01" in cat_ids

    # 3. 禁止动态新建含 energy 回合或旧前缀的关卡
    bad_energy = c.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "dyn-bad-energy",
            "title": "吹泡泡新关",
            "domain": "science",
            "kind": "template",
            "template": "speak_quest",
            "args": {"rounds": [{"type": "energy", "scene": "bubble"}]},
        },
        headers=ALICE,
    )
    assert bad_energy.status_code == 422

    bad_hanzi = c.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "island-hanzi-9",
            "title": "汉字找朋友：山",
            "domain": "literacy",
            "kind": "html",
            "html": "<html><body>汉字找朋友</body></html>",
        },
        headers=ALICE,
    )
    assert bad_hanzi.status_code == 422


def test_add_level_contract_and_open_now_alias(tmp_path):
    """P1 #712 N-03：add_level 正确透传 lesson_id、navigate_now 并兼容 open_now 别名。"""
    c, _ = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "豆豆"}, headers=ALICE).json()["id"]

    # 1. 标准 navigate_now=True
    r1 = c.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "dyn-720-count",
            "title": "恐龙数数定制关",
            "domain": "math",
            "kind": "template",
            "template": "count_bond",
            "args": {"title": "数恐龙", "rounds": [{"target": 4, "choices": [3, 4, 5]}]},
            "profile_id": pid,
            "navigate_now": True,
        },
        headers=ALICE,
    )
    assert r1.status_code == 201, r1.text
    d1 = r1.json()
    assert d1["lesson_id"] == "dyn-720-count" and d1["navigate_now"] is True
    assert d1["stage"]["lesson_id"] == "dyn-720-count"
    assert d1["stage"]["lesson_title"] == "恐龙数数定制关"
    assert len(d1["event_ids"]) >= 1

    # 2. 旧别名 open_now=True（未传 navigate_now）同样立即导航
    r2 = c.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "dyn-720-alias",
            "title": "旧别名定制关",
            "domain": "literacy",
            "kind": "template",
            "template": "speak_quest",
            "args": {"rounds": [{"type": "say", "target": "月亮"}]},
            "profile_id": pid,
            "open_now": True,
        },
        headers=ALICE,
    )
    assert r2.status_code == 201, r2.text
    d2 = r2.json()
    assert d2["navigate_now"] is True and len(d2["event_ids"]) >= 1
    assert d2["stage"]["lesson_id"] == "dyn-720-alias"


def test_navigate_stage_routing_and_strict_error_reporting(tmp_path):
    """P1 #712 N-04：navigate_stage 支持 template/query/lesson_id，未知模板返回 422+合法清单，绝不静默回退。"""
    c, _ = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "乐乐"}, headers=ALICE).json()["id"]

    # 1. 未知模板 counting -> 422 + available_templates，绝不回退 companion/default
    bad_tpl = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "kind": "template", "template": "counting"},
        headers=ALICE,
    )
    assert bad_tpl.status_code == 422
    detail = bad_tpl.json()["detail"]
    assert detail["error"] == "unknown_template"
    assert "count_bond" in detail["available_templates"]
    assert "block_maze" in detail["available_templates"]

    # 2. kind="template" 但缺 template -> 422 + available_templates
    miss_tpl = c.post("/api/agent/navigate", json={"profile_id": pid, "kind": "template"}, headers=ALICE)
    assert miss_tpl.status_code == 422
    assert miss_tpl.json()["detail"]["error"] == "missing_template"

    # 3. 非法 kind -> 422
    bad_kind = c.post("/api/agent/navigate", json={"profile_id": pid, "kind": "vr_3d"}, headers=ALICE)
    assert bad_kind.status_code == 422
    assert bad_kind.json()["detail"]["error"] == "invalid_kind"

    # 4. 合法 template=count_bond -> 成功导航到 count_bond 课程并携带 lesson 元信息
    ok_tpl = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "kind": "template", "template": "count_bond", "speak": "一起来数数！"},
        headers=ALICE,
    )
    assert ok_tpl.status_code == 200, ok_tpl.text
    d_tpl = ok_tpl.json()
    assert d_tpl["command"]["kind"] == "template" and d_tpl["command"]["template"] == "count_bond"
    assert d_tpl["lesson"] and d_tpl["lesson"]["id"] == d_tpl["command"]["lesson_id"]

    # 5. 按 query="迷宫" -> 成功匹配 block_maze 课程
    ok_q = c.post("/api/agent/navigate", json={"profile_id": pid, "query": "迷宫"}, headers=ALICE)
    assert ok_q.status_code == 200, ok_q.text
    assert ok_q.json()["command"]["template"] == "block_maze"
    assert ok_q.json()["lesson"]["id"]

    # 6. 无法匹配的 query -> 404，不静默回退 companion/default
    miss_q = c.post("/api/agent/navigate", json={"profile_id": pid, "query": "火星不存在课程xyz999"}, headers=ALICE)
    assert miss_q.status_code == 404
    assert "available_templates" in miss_q.json()["detail"]

    # 7. 明确回 companion -> 200 companion
    ok_comp = c.post("/api/agent/navigate", json={"profile_id": pid, "kind": "companion", "scene": "island"}, headers=ALICE)
    assert ok_comp.status_code == 200
    assert ok_comp.json()["command"] == {"op": "stage.show", "kind": "companion", "scene": "island"}

    # 8. 安全验证：Bob 跨账号越权访问 Alice 的档案 -> 404
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "speak-word-03"}, headers=BOB).status_code == 404
    assert c.post(
        "/api/agent/command",
        json={"profile_id": pid, "command": {"op": "stage.show", "kind": "html", "html": "<script>document.cookie</script>"}},
        headers=ALICE,
    ).status_code == 422
