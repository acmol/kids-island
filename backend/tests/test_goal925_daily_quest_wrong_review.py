"""目标 #925 后端与契约专项测试：每日 5 分钟探险主线 + 错题智能变式巩固闭环（盘活 43 条错题）。"""
from __future__ import annotations

import copy
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app import db  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.courses import CourseStore  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from tools.build_site_zip import build_manifest, write_zip  # noqa: E402
from tools.verify_site_release import verify_zip_bundle  # noqa: E402

OWNER_A = "owner_goal925_a"
OWNER_B = "owner_goal925_b"
HDR_A = {"X-Supai-User": OWNER_A}
HDR_B = {"X-Supai-User": OWNER_B}

C_TIER_TEMPLATES = {"stage_count", "story_theater", "sample_tap", "flash_card"}


def _mk_app(tmp_path: Path, *, clock_fn=None) -> tuple[TestClient, Path]:
    db_path = tmp_path / "kids925.db"
    settings = Settings(
        db_path=db_path,
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal925-test-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    app = create_app(settings, clock=clock_fn)
    return TestClient(app), db_path


def _mk_profile(client: TestClient, headers: dict[str, str], name: str = "小探险家") -> int:
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _seed_43_legacy_wrong_items(db_path: Path, pid: int, courses: CourseStore) -> list[str]:
    """向已有老库注入 43 条历史未解决 wrong_items（覆盖 6 大变式模板及其他模板），模拟线上真实老档案。"""
    target_templates = [
        "count_bond",
        "pattern_strip",
        "hanzi_magic",
        "pinyin_magic",
        "life_math_studio",
        "word_problem_atelier",
        "science_lab",
        "block_maze",
    ]
    picked: list[tuple[str, str, str, str]] = []
    for lp in courses.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.kind == "template" and les.template in target_templates:
                    picked.append((lp.pack.pack_id, les.id, les.domain, les.template))
    # 确保每个目标模板至少命中，总计插入 43 条 wrong_items（允许同课多条错题模拟真实场景）
    by_tpl: dict[str, list[tuple[str, str, str, str]]] = {}
    for row in picked:
        by_tpl.setdefault(row[3], []).append(row)
    ordered: list[tuple[str, str, str, str]] = []
    idx = 0
    while len(ordered) < 43:
        for tpl in target_templates:
            items = by_tpl.get(tpl) or []
            if items:
                ordered.append(items[idx % len(items)])
                if len(ordered) >= 43:
                    break
        idx += 1

    conn = db.connect(db_path)
    try:
        now = "2026-12-20T10:00:00+08:00"
        day = "2026-12-20"
        seeded_lessons: list[str] = []
        for i, (pack_id, lesson_id, domain, tpl) in enumerate(ordered):
            cur = conn.execute(
                "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,"
                "attempts,wrong_count,hints_used,duration_sec,day,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, pack_id, lesson_id, domain, tpl, 55, 1, 1, 5, 2, 1, 45, day, now),
            )
            rid = cur.lastrowid
            conn.execute(
                "INSERT INTO wrong_items(profile_id,result_id,lesson_id,domain,detail,resolved,created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (pid, rid, lesson_id, domain, json.dumps({"round": i % 3, "selected": "wrong"}, ensure_ascii=False), 0, now),
            )
            seeded_lessons.append(lesson_id)
        conn.commit()
        return seeded_lessons
    finally:
        conn.close()


def test_variant_gen_six_templates_deterministic_valid_and_no_spoiler():
    """确定性错题变式引擎：覆盖 6 大高频模板，参数真实改变、不污染原数据、100% 合法无剧透。"""
    from backend.app.variant_gen import SUPPORTED_VARIANT_TEMPLATES, generate_variant_args

    cs = CourseStore(REPO_ROOT / "courses")
    samples: dict[str, tuple[str, dict]] = {}
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.kind == "template" and les.template in SUPPORTED_VARIANT_TEMPLATES and les.template not in samples:
                    samples[les.template] = (les.title, les.args)

    assert set(samples.keys()) == set(SUPPORTED_VARIANT_TEMPLATES), f"缺少模板样例: {set(SUPPORTED_VARIANT_TEMPLATES) - set(samples.keys())}"

    for tpl in SUPPORTED_VARIANT_TEMPLATES:
        title, orig_args = samples[tpl]
        before = copy.deepcopy(orig_args)
        v1, meta1 = generate_variant_args(tpl, orig_args, seed=1, lesson_title=title)
        v1_again, _ = generate_variant_args(tpl, orig_args, seed=1, lesson_title=title)
        v2, meta2 = generate_variant_args(tpl, orig_args, seed=2, lesson_title=title)

        # 不污染原字典
        assert orig_args == before, f"{tpl} 污染了原始 args"
        # 确定性
        assert v1 == v1_again, f"{tpl} 相同 seed 变式结果不确定"
        # 必须与原题业务参数有实质差异（剥离 _variant_seed 元数据后仍严格不同）
        assert meta1["applied"] is True, f"{tpl} 未应用变式: {meta1}"
        assert len(meta1["changes"]) >= 1, f"{tpl} 缺少真实变式改动记录: {meta1}"
        v1_biz = {k: v for k, v in v1.items() if k != "_variant_seed"}
        assert v1_biz != before, f"{tpl} 变式业务参数与原题完全一致"
        assert meta1["summary"], f"{tpl} 缺少温和变式摘要"
        # 不同 seed 产生差异（至少在 seed 1 vs 2 有变化或明确记录）
        assert v1 != v2 or meta1["seed"] != meta2["seed"]

        # 校验合法性（count_bond 每轮 answer/count 必须在 choices 中且无直接剧透）
        if tpl == "count_bond":
            for rd in v1.get("rounds") or []:
                if rd.get("type") == "count":
                    ans = int(rd["count"])
                    assert ans in [int(x) for x in rd.get("choices", [])]
                    assert f"{ans} 颗" not in str(rd.get("prompt", ""))
                    assert f"{ans} 个" not in str(rd.get("prompt", ""))
        elif tpl == "word_problem_atelier":
            for rd in v1.get("rounds") or []:
                if rd.get("subtype") == "total_by_front_back":
                    expected = int(rd["front"]) + 1 + int(rd["back"])
                    assert int(rd["answer"]) == expected
                    assert expected in [int(x) for x in rd.get("choices", [])]


def test_fresh_profile_daily_quest_generation_persistence_and_reroll(tmp_path: Path):
    """无错题新档：确定性生成 3 关（热身+新探索+彩蛋），不含 C 级老模板，刷新持久化不乱跳，支持单槽换一换。"""
    client, _ = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A, "新档宝宝")

    r1 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A)
    assert r1.status_code == 200, r1.text
    q1 = r1.json()
    assert q1["total_slots"] == 3
    assert q1["completed_count"] == 0
    assert q1["pending_wrong_count"] == 0
    assert q1["chest_opened"] is False
    assert len(q1["slots"]) == 3
    assert q1["slots"][0]["role"] == "warmup"
    assert q1["slots"][1]["role"] == "explore"
    assert q1["slots"][2]["role"] == "bonus"

    # 全部为可玩模板且不含 C 级老模板、三关不重复
    ids = [s["lesson_id"] for s in q1["slots"]]
    assert len(set(ids)) == 3, f"3 关出现重复: {ids}"
    for s in q1["slots"]:
        assert s["kind"] == "template"
        assert s["template"] not in C_TIER_TEMPLATES, f"不应推荐 C 级老模板: {s}"

    # 再次刷新必须完全一致（持久化不乱跳）
    r2 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A)
    assert r2.status_code == 200
    assert [s["lesson_id"] for s in r2.json()["slots"]] == ids

    # 单槽换一换：换第 2 关（slot_index=1）
    rr = client.post(f"/api/profiles/{pid}/daily-quest/reroll", json={"slot_index": 1}, headers=HDR_A)
    assert rr.status_code == 200, rr.text
    q3 = rr.json()
    assert q3["slots"][1]["lesson_id"] != ids[1], "换一换未切换课程"
    assert len({s["lesson_id"] for s in q3["slots"]}) == 3
    assert q3["slots"][1]["reroll_count"] >= 1


def test_legacy_43_wrong_items_revival_leitner_closure_and_daily_chest(tmp_path: Path):
    """模拟 43 条历史 wrong_items 老档：盘活错题、变式开玩、Leitner 1→3→7 连续 2 次独立过关置 resolved=1、3/3 开宝箱。"""
    now_box = [datetime(2026, 12, 26, 10, 0, 0)]
    client, db_path = _mk_app(tmp_path, clock_fn=lambda: now_box[0])
    pid = _mk_profile(client, HDR_A, "老档探险家")
    _seed_43_legacy_wrong_items(db_path, pid, client.app.state.courses)

    # 校验老数据 43 条 wrong_items 完好无损
    conn = db.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM wrong_items WHERE profile_id=? AND resolved=0", (pid,)).fetchone()[0] == 43
    conn.close()

    # 拉取今日 3 关：第 1 关必为错题变式巩固关，且展示 43 条待攻克错题
    q = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A).json()
    assert q["pending_wrong_count"] == 43
    slot0 = q["slots"][0]
    assert slot0["role"] == "review"
    assert slot0["is_wrong_review"] is True
    assert slot0["variant_applied"] is True
    assert slot0["box_level"] == 1

    # 导航打开第 1 关变式舞台：下发的参数必须已变式且与原课不同
    orig_found = client.app.state.courses.find_lesson(slot0["lesson_id"], slot0["pack_id"])
    assert orig_found is not None
    orig_args = orig_found[1].args

    nav0 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": slot0["lesson_id"], "pack_id": slot0["pack_id"], "quest_slot": 0},
        headers=HDR_A,
    )
    assert nav0.status_code == 200, nav0.text
    nav0_data = nav0.json()
    nav0_biz = {k: v for k, v in nav0_data["command"]["args"].items() if k != "_variant_seed"}
    assert nav0_biz != orig_args, "变式关下发的舞台业务参数必须与原题不同"
    assert nav0_data["quest"]["slot_index"] == 0
    assert nav0_data["quest"]["is_wrong_review"] is True

    # 未完成 3 关前开宝箱必须被拒（409）
    r_early = client.post(f"/api/profiles/{pid}/daily-quest/chest", headers=HDR_A)
    assert r_early.status_code == 409

    # 第 1 次零错通关错题变式关：点亮 1/3，Leitner 升至 box_level=2（+3 天），此时尚未最终 resolved=1（需连续 2 次独立巩固）
    res0 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": slot0["lesson_id"],
            "pack_id": slot0["pack_id"],
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 35,
            "quest_slot": 0,
            "is_wrong_review": True,
        },
        headers=HDR_A,
    )
    assert res0.status_code == 200, res0.text
    r0_json = res0.json()
    assert r0_json["daily_quest"]["completed_count"] == 1
    assert r0_json["daily_quest"]["slot_completed"] is True
    assert r0_json["daily_quest"]["wrong_review"]["box_level"] == 2
    assert r0_json["daily_quest"]["wrong_review"]["mastered"] is False

    # 已完成的槽位不允许再 reroll（409）
    rr_done = client.post(f"/api/profiles/{pid}/daily-quest/reroll", json={"slot_index": 0}, headers=HDR_A)
    assert rr_done.status_code == 409

    # 通关第 2 关与第 3 关 -> 3/3 完成
    for idx in (1, 2):
        sl = q["slots"][idx]
        res_i = client.post(
            f"/api/profiles/{pid}/lesson-result",
            json={
                "lesson_id": sl["lesson_id"],
                "pack_id": sl["pack_id"],
                "score": 95,
                "attempts": 4,
                "wrong_count": 0,
                "duration_sec": 40,
                "quest_slot": idx,
            },
            headers=HDR_A,
        )
        assert res_i.status_code == 200, res_i.text
        assert res_i.json()["daily_quest"]["completed_count"] == idx + 1

    # 开启每日小岛宝箱：200 且幂等不重复通胀星星
    stars_before_chest = client.get("/api/profiles", headers=HDR_A).json()[0]["stars"]
    c1 = client.post(f"/api/profiles/{pid}/daily-quest/chest", headers=HDR_A)
    assert c1.status_code == 200, c1.text
    cd1 = c1.json()
    assert cd1["chest_opened"] is True
    assert cd1["already_opened"] is False
    assert cd1["reward"]["stamp_id"] and cd1["reward"]["title"]
    stars_after_chest = client.get("/api/profiles", headers=HDR_A).json()[0]["stars"]
    assert stars_after_chest == stars_before_chest, "宝箱采用视觉印章/装饰奖励，不得突破每日星星配额通胀"

    # 重复开启幂等
    c2 = client.post(f"/api/profiles/{pid}/daily-quest/chest", headers=HDR_A)
    assert c2.status_code == 200
    assert c2.json()["already_opened"] is True
    assert c2.json()["reward"] == cd1["reward"]

    # 模拟 3 天后（Leitner 第 2 箱到期），同一错题再次零错独立通关 -> 晋级 mastered 并同步置 wrong_items.resolved=1
    now_box[0] = now_box[0] + timedelta(days=3)
    res0_second = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": slot0["lesson_id"],
            "pack_id": slot0["pack_id"],
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 30,
            "quest_slot": 0,
            "is_wrong_review": True,
        },
        headers=HDR_A,
    )
    assert res0_second.status_code == 200, res0_second.text
    assert res0_second.json()["daily_quest"]["wrong_review"]["mastered"] is True

    conn = db.connect(db_path)
    try:
        unresolved_for_lesson = conn.execute(
            "SELECT COUNT(*) FROM wrong_items WHERE profile_id=? AND lesson_id=? AND resolved=0",
            (pid, slot0["lesson_id"]),
        ).fetchone()[0]
        assert unresolved_for_lesson == 0, "连续 2 次独立过关后 wrong_items 应同步置 resolved=1"
        q_row = conn.execute(
            "SELECT status, box_level, clean_streak FROM wrong_review_queue WHERE profile_id=? AND lesson_id=?",
            (pid, slot0["lesson_id"]),
        ).fetchone()
        assert q_row["status"] == "mastered"
        assert q_row["clean_streak"] >= 2
    finally:
        conn.close()


def test_daily_quest_auth_isolation_and_agent_context_guardrails(tmp_path: Path):
    """安全防线与 #917 护栏：跨 owner 越权被拒、非法输入 422、agent/state 携带精简 daily_quest、site.json 守卫全绿。"""
    client, _ = _mk_app(tmp_path)
    pid_a = _mk_profile(client, HDR_A, "甲宝宝")
    _mk_profile(client, HDR_B, "乙宝宝")

    # 跨 owner 越权访问必须 404/403
    assert client.get(f"/api/profiles/{pid_a}/daily-quest", headers=HDR_B).status_code in (403, 404)
    assert client.post(f"/api/profiles/{pid_a}/daily-quest/reroll", json={"slot_index": 0}, headers=HDR_B).status_code in (403, 404)
    assert client.post(f"/api/profiles/{pid_a}/daily-quest/chest", headers=HDR_B).status_code in (403, 404)

    # 非法 slot_index 返回 422
    assert client.post(f"/api/profiles/{pid_a}/daily-quest/reroll", json={"slot_index": 99}, headers=HDR_A).status_code == 422

    # /api/agent/state 返回精简 daily_quest 摘要（#917 Pull 准则）
    st_r = client.get("/api/agent/state", params={"profile_id": pid_a}, headers=HDR_A)
    assert st_r.status_code == 200, st_r.text
    st = st_r.json()
    assert "daily_quest" in st
    dq = st["daily_quest"]
    assert dq["total_slots"] == 3
    assert len(json.dumps(dq, ensure_ascii=False).encode("utf-8")) <= 600

    # site.json 打包守卫与 <= 500 字符上限检查
    manifest = build_manifest(image="ghcr.io/acmol/kids-island-backend:goal925check", mode="full")
    assert len(manifest["agent"]["state_summary_hint"]) <= 500
    zpath = write_zip(manifest, tmp_path / "site925.zip")
    rep = verify_zip_bundle(zpath)
    assert rep["ok"] is True, rep


def test_legacy_db_idempotent_migration_and_gentle_wrong_fallback(tmp_path: Path):
    """老库（无 daily_quests/wrong_review_queue 表）幂等升级零破坏；变式关有错温和回落箱 1 换新种子。"""
    db_path = tmp_path / "legacy.db"
    # 1. 先手工建一套不含新表的老库，写入档案与 1 条历史错题
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE profiles (
          id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id TEXT NOT NULL, nickname TEXT NOT NULL,
          theme TEXT NOT NULL DEFAULT 'default', stars INTEGER NOT NULL DEFAULT 5,
          unlocked_outfits TEXT NOT NULL DEFAULT '[]', daily_limit_minutes INTEGER NOT NULL DEFAULT 20,
          difficulty TEXT NOT NULL DEFAULT 'normal', parent_note TEXT NOT NULL DEFAULT '',
          parent_note_week TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE TABLE results (
          id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id INTEGER NOT NULL, pack_id TEXT NOT NULL DEFAULT '',
          lesson_id TEXT NOT NULL, domain TEXT NOT NULL, template TEXT NOT NULL DEFAULT '',
          score INTEGER NOT NULL, stars INTEGER NOT NULL, stars_awarded INTEGER NOT NULL,
          attempts INTEGER NOT NULL, wrong_count INTEGER NOT NULL, hints_used INTEGER NOT NULL,
          duration_sec INTEGER NOT NULL, day TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE wrong_items (
          id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id INTEGER NOT NULL, result_id INTEGER NOT NULL,
          lesson_id TEXT NOT NULL, domain TEXT NOT NULL, detail TEXT NOT NULL,
          resolved INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE TABLE dynamic_lessons (
          id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id TEXT NOT NULL, pack_id TEXT NOT NULL DEFAULT 'island',
          week INTEGER NOT NULL DEFAULT 99, lesson_id TEXT NOT NULL, title TEXT NOT NULL,
          domain TEXT NOT NULL, kind TEXT NOT NULL, template TEXT, args_json TEXT NOT NULL DEFAULT '{}',
          html TEXT, subtitle TEXT, hanzi_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
        );
        INSERT INTO profiles(id,owner_id,nickname,stars,created_at) VALUES (1,'owner_goal925_a','老用户',12,'2026-12-01T10:00:00+08:00');
        INSERT INTO results(id,profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,attempts,wrong_count,hints_used,duration_sec,day,created_at)
        VALUES (1,1,'age-4-5','w01-math-count','math','count_bond',50,1,1,4,2,0,30,'2026-12-10','2026-12-10T10:00:00+08:00');
        INSERT INTO wrong_items(id,profile_id,result_id,lesson_id,domain,detail,resolved,created_at)
        VALUES (1,1,1,'w01-math-count','math','{"round":0}',0,'2026-12-10T10:00:00+08:00');
        """
    )
    conn.commit()
    conn.close()

    # 2. 连续两次 init_db（验证幂等）且原有 12 颗星与 1 条错题完好无损
    db.init_db(db_path)
    db.init_db(db_path)
    settings = Settings(
        db_path=db_path,
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal925-legacy-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    client = TestClient(create_app(settings))
    profs = client.get("/api/profiles", headers=HDR_A).json()
    assert profs[0]["stars"] == 12

    q = client.get("/api/profiles/1/daily-quest", headers=HDR_A).json()
    assert q["pending_wrong_count"] == 1
    assert q["slots"][0]["lesson_id"] == "w01-math-count"
    seed_before = q["slots"][0]["variant_seed"]

    # 3. 变式关有错通关（score=60, wrong_count=2）：温和回落箱 1、递增新种子，不报错、不清空原错题
    res_wrong = client.post(
        "/api/profiles/1/lesson-result",
        json={
            "lesson_id": "w01-math-count",
            "pack_id": "age-4-5",
            "score": 60,
            "attempts": 5,
            "wrong_count": 2,
            "duration_sec": 40,
            "quest_slot": 0,
            "is_wrong_review": True,
        },
        headers=HDR_A,
    )
    assert res_wrong.status_code == 200, res_wrong.text
    wr = res_wrong.json()["daily_quest"]["wrong_review"]
    assert wr["box_level"] == 1
    assert wr["mastered"] is False
    c2 = db.connect(db_path)
    try:
        qrow = c2.execute("SELECT variant_seed, box_level, status FROM wrong_review_queue WHERE profile_id=1 AND lesson_id='w01-math-count'").fetchone()
        assert int(qrow["variant_seed"]) == seed_before + 1
        assert int(qrow["box_level"]) == 1
        assert qrow["status"] == "pending"
    finally:
        c2.close()

