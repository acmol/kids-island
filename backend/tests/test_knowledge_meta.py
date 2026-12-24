"""目标 #735 自动化守卫测试：统一关卡多知识点 Meta、权威课标总清单与分年级字库覆盖度。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore
from backend.app.db import init_db
from backend.app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
COURSES_DIR = ROOT / "courses"


def test_authority_catalog_and_hanzi_curriculum_integrity():
    """权威知识点总清单（K–G5 全学段 + 英语学科）与分阶段识字字库完整性（含 #714 skill_tag 与 DAG 无环）。"""
    from backend.app.knowledge import (
        load_hanzi_curriculum,
        load_knowledge_catalog,
        validate_catalog_integrity,
    )

    cat = load_knowledge_catalog()
    assert cat.version == "2.0.0"
    assert len(cat.categories) == 9
    assert len(cat.stages) == 13
    assert len(cat.knowledge_points) == 173
    assert validate_catalog_integrity(cat) == []
    # 关键学科（含英语、拼音、数学、识字、编程、AI、科普、习惯、语言）全部在册
    for req_cat in ("math", "literacy", "pinyin", "language", "coding", "ai_literacy", "science", "habit_safety", "english"):
        assert req_cat in cat.category_map
    assert cat.category_map["english"].domain == "english"
    # K小班至小学五年级下册共 13 个有序学期代码（8 学段）全部在册
    expected_stages = [
        "preschool_3_4", "preschool_4_5", "preschool_5_6",
        "grade1_up", "grade1_down", "grade2_up", "grade2_down",
        "grade3_up", "grade3_down", "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    ]
    assert [s.id for s in cat.stages] == expected_stages
    assert len({s.stage_group for s in cat.stages}) == 8
    # 每个知识点均具备 #714 互通所需的 domain、skill_tag、合法 difficulty 与非空 module_id
    for kp in cat.knowledge_points:
        assert kp.domain in ("math", "literacy", "coding", "science", "english")
        assert kp.skill_tag and ":" not in kp.skill_tag
        assert kp.difficulty in ("L1", "L2", "L3", "L4", "L5")
        assert kp.module_id

    hc = load_hanzi_curriculum()
    stage_map = {s["id"]: s for s in hc["stages"]}
    assert stage_map["preschool_4_5"]["char_count"] == 64
    assert stage_map["grade1_up"]["char_count"] == 300
    assert stage_map["grade1_down"]["char_count"] >= 400
    assert stage_map["grade2_up"]["char_count"] >= 450
    assert stage_map["grade2_down"]["char_count"] >= 450
    assert hc["grade1_2_unique_count"] == 1600


def test_catalog_integrity_negative_mutations():
    """反向变异守卫：非法学段、英语分类/领域错配、KP 前置依赖成环与悬空引用必须全部被拦截。"""
    import copy
    from backend.app.knowledge import KnowledgeCatalog, load_knowledge_catalog, validate_catalog_integrity

    raw = load_knowledge_catalog().model_dump()

    # 1. 非法学段
    bad_stage = copy.deepcopy(raw)
    bad_stage["knowledge_points"][0]["stage"] = "grade9_unknown"
    errs_stage = validate_catalog_integrity(KnowledgeCatalog.model_validate(bad_stage))
    assert any("未知学段" in e for e in errs_stage), errs_stage

    # 2. 英语分类与领域错配
    bad_en = copy.deepcopy(raw)
    en_kp = next(kp for kp in bad_en["knowledge_points"] if kp["category"] == "english")
    en_kp["domain"] = "literacy"
    errs_en = validate_catalog_integrity(KnowledgeCatalog.model_validate(bad_en))
    assert any("分类与领域错配" in e for e in errs_en), errs_en

    # 3. 制造 KP 前置依赖环（非 DAG）
    bad_cycle = copy.deepcopy(raw)
    k0 = bad_cycle["knowledge_points"][0]["id"]
    k1 = bad_cycle["knowledge_points"][1]["id"]
    bad_cycle["knowledge_points"][0]["prerequisites"].append(k1)
    bad_cycle["knowledge_points"][1]["prerequisites"].append(k0)
    errs_cycle = validate_catalog_integrity(KnowledgeCatalog.model_validate(bad_cycle))
    assert any("存在环" in e for e in errs_cycle), errs_cycle

    # 4. 悬空前置依赖引用
    bad_dangling = copy.deepcopy(raw)
    bad_dangling["knowledge_points"][0]["prerequisites"].append("english.nonexistent_kp")
    errs_dangling = validate_catalog_integrity(KnowledgeCatalog.model_validate(bad_dangling))
    assert any("悬空前置依赖" in e for e in errs_dangling), errs_dangling


def test_all_builtin_lessons_have_valid_multi_kp_meta_and_no_dangling_ids():
    """全站所有内置关卡 100% 补齐合法结构化 meta，零悬空知识点 ID，且多知识点关卡真实存在。"""
    from backend.app.knowledge import (
        load_knowledge_catalog,
        skill_key_for_lesson,
        validate_meta_against_catalog,
    )

    cat = load_knowledge_catalog()
    store = CourseStore(COURSES_DIR)
    packs = store.packs()
    assert not store.invalid, f"存在非法课程包: {store.invalid}"
    assert len(packs) >= 3

    total_lessons = 0
    multi_kp_lessons = 0
    for lp in packs:
        for w in lp.pack.weeks:
            for les in w.lessons:
                total_lessons += 1
                assert les.meta is not None, f"{lp.pack.pack_id}/{les.id} 缺少 meta"
                errs = validate_meta_against_catalog(les.meta, cat)
                assert not errs, f"{lp.pack.pack_id}/{les.id} meta 非法: {errs}"
                assert len(les.meta.knowledge_points) >= 1
                if len(les.meta.knowledge_points) >= 2:
                    multi_kp_lessons += 1
                sk = skill_key_for_lesson(les, cat)
                assert sk.startswith(f"skill:{les.domain}:") and sk.endswith(f":{les.meta.difficulty}")

    assert total_lessons >= 119
    assert multi_kp_lessons >= 60, f"多知识点关卡数量过少: {multi_kp_lessons}/{total_lessons}"


def test_knowledge_coverage_and_hanzi_on_demand_api(client: TestClient):
    """覆盖度统计接口与按需分学段识字查询接口（弱网默认轻量、不首屏全量下发 1600 字）。"""
    # 1. 知识点总清单（支持按学科、学段与学段组过滤）
    r_cat = client.get("/api/knowledge/catalog")
    assert r_cat.status_code == 200
    cat_body = r_cat.json()
    assert len(cat_body["knowledge_points"]) == 173
    assert len(cat_body["categories"]) == 9
    assert len(cat_body["stages"]) == 13

    r_en = client.get("/api/knowledge/catalog", params={"category": "english"})
    assert r_en.status_code == 200
    assert len(r_en.json()["knowledge_points"]) == 22

    r_g3 = client.get("/api/knowledge/catalog", params={"stage_group": "grade3"})
    assert r_g3.status_code == 200
    assert len(r_g3.json()["knowledge_points"]) >= 18
    assert all(kp["stage"] in ("grade3_up", "grade3_down") for kp in r_g3.json()["knowledge_points"])

    # 2. 全站覆盖度默认轻量响应（不携带全量 3000 个 missing_chars，保障 1 Mbps 弱网轻量）
    r_cov = client.get("/api/knowledge/coverage")
    assert r_cov.status_code == 200
    assert len(r_cov.content) < 40_000, f"覆盖度摘要响应过大: {len(r_cov.content)} bytes"
    cov = r_cov.json()
    s = cov["summary"]
    assert s["total_lessons"] >= 565
    assert s["lessons_with_meta"] == s["total_lessons"]
    assert s["multi_kp_lessons"] >= 555
    assert s["lesson_covered_count"] == s["covered_knowledge_points"] >= 90
    assert s["planned_only_count"] == s["uncovered_count"] == s["total_knowledge_points"] - s["lesson_covered_count"]
    assert s["catalog_stages_count"] == 13
    assert s["catalog_categories_count"] == 9
    assert s["catalog_dag_ok"] is True
    assert s["coverage_pct"] == 100.0  # #857 收官：全站 9 学科 13 学期 173/173 权威知识点 100% 实关覆盖
    assert s["uncovered_count"] == 0 and s["planned_only_count"] == 0
    by_cat = {c["category"]: c for c in cov["by_category"]}
    assert by_cat["science"]["covered"] == 23 and by_cat["science"]["coverage_pct"] == 100.0
    assert by_cat["pinyin"]["covered"] == 6
    assert by_cat["pinyin"]["uncovered"] == 0
    assert by_cat["pinyin"]["coverage_pct"] == 100.0
    assert by_cat["english"]["covered"] >= 13
    assert by_cat["english"]["planned_only"] == 22 - by_cat["english"]["covered"]
    assert by_cat["math"]["covered"] >= 18
    assert by_cat["coding"]["covered"] >= 6
    by_st = {st["stage"]: st for st in cov["by_stage"]}
    for st_code in ("grade3_up", "grade3_down", "grade4_up", "grade4_down", "grade5_up", "grade5_down"):
        assert st_code in by_st and by_st[st_code]["total"] > 0
        assert by_st[st_code]["covered"] > 0
        assert by_st[st_code]["planned_only"] == by_st[st_code]["total"] - by_st[st_code]["covered"] >= 0
    assert by_st["grade5_up"]["coverage_pct"] == 100.0

    # 3. 识字大纲覆盖：默认摘要仅含样本缺失字，不含全量 1600 字数组
    hc_map = {st["id"]: st for st in cov["hanzi_coverage"]["stages"]}
    assert hc_map["preschool_4_5"]["covered_count"] == 64
    assert hc_map["preschool_4_5"]["coverage_pct"] == 100.0
    assert hc_map["grade1_up"]["target_count"] == 300
    assert hc_map["grade1_up"]["covered_count"] >= 50
    assert len(hc_map["grade1_up"]["missing_chars_sample"]) <= 24
    assert "missing_chars" not in hc_map["grade1_up"]

    # 4. 按学科/课程包筛选覆盖度
    r_island = client.get("/api/knowledge/coverage", params={"pack_id": "island", "category": "math"})
    assert r_island.status_code == 200
    cov_i = r_island.json()
    assert len(cov_i["by_category"]) == 1
    assert cov_i["by_category"][0]["category"] == "math"

    # 5. 按需查询单学段识字明细（支持分页）
    r_hz = client.get("/api/knowledge/hanzi", params={"stage": "grade1_up", "offset": 0, "limit": 50})
    assert r_hz.status_code == 200
    hz = r_hz.json()
    assert hz["stage"]["id"] == "grade1_up"
    assert hz["stage"]["target_count"] == 300
    assert len(hz["items"]) == 50
    assert all("char" in it and "covered" in it for it in hz["items"])

    # 6. 非法学段 / 非法 pack_id / 非法 stage_group 安全拦截
    assert client.get("/api/knowledge/hanzi", params={"stage": "../etc/passwd"}).status_code == 404
    assert client.get("/api/knowledge/coverage", params={"pack_id": "../bad"}).status_code == 404
    assert client.get("/api/knowledge/catalog", params={"stage_group": "../bad"}).status_code == 404
    assert client.get("/api/knowledge/catalog", params={"category": "' OR 1=1--"}).status_code == 404


def test_dynamic_lesson_multi_kp_meta_and_backward_compat(client: TestClient):
    """动态关卡写入多知识点 meta、悬空 ID 拒收 422、不传 meta 向后兼容，并在各接口透出。"""
    p = client.post("/api/profiles", json={"nickname": "糖糖"}).json()
    pid = p["id"]

    # 1. 带多知识点合法 meta 创建动态关
    body = {
        "lesson_id": "dyn-meta-01",
        "pack_id": "island",
        "title": "声母与自然字综合闯关",
        "domain": "literacy",
        "kind": "template",
        "template": "flash_card",
        "args": {"title": "试玩", "cards": [], "quiz": {"options": 2, "questions": []}},
        "hanzi": ["日", "月"],
        "meta": {
            "category": "literacy",
            "secondary_categories": ["pinyin"],
            "tags": ["象形字", "拼音衔接"],
            "knowledge_points": ["literacy.pictograph_nature", "pinyin.initials_23"],
            "difficulty": "L2",
            "age_range": "5-6",
            "stage_codes": ["preschool_5_6", "grade1_up"],
            "learning_goals": ["巩固自然象形字", "初识声母"],
        },
        "profile_id": pid,
        "navigate_now": True,
    }
    r_ok = client.post("/api/courses/dynamic/lessons", json=body)
    assert r_ok.status_code == 201, r_ok.text
    created = r_ok.json()
    assert created["lesson"]["meta"]["category"] == "literacy"
    assert created["lesson"]["meta"]["knowledge_points"] == ["literacy.pictograph_nature", "pinyin.initials_23"]

    # 2. 在 catalog 与 agent/lessons 中可检索并透出 meta
    r_ag = client.get("/api/agent/lessons", params={"knowledge_point": "pinyin.initials_23"})
    assert r_ag.status_code == 200
    found = [x for x in r_ag.json()["lessons"] if x["id"] == "dyn-meta-01"]
    assert len(found) == 1
    assert found[0]["meta"]["difficulty"] == "L2"

    # 3. 悬空知识点 ID 必须被 422 拦截
    bad = {**body, "lesson_id": "dyn-meta-bad", "meta": {**body["meta"], "knowledge_points": ["math.not_exist_kp"]}}
    r_bad = client.post("/api/courses/dynamic/lessons", json=bad)
    assert r_bad.status_code == 422

    # 4. 空 knowledge_points 数组必须被 422 拦截
    bad_empty = {**body, "lesson_id": "dyn-meta-empty", "meta": {**body["meta"], "knowledge_points": []}}
    r_empty = client.post("/api/courses/dynamic/lessons", json=bad_empty)
    assert r_empty.status_code == 422

    # 5. 不传 meta 的旧调用方 100% 向后兼容
    legacy = {
        "lesson_id": "dyn-legacy-01",
        "pack_id": "island",
        "title": "旧版动态关",
        "domain": "math",
        "kind": "template",
        "template": "count_bond",
        "args": {"rounds": []},
    }
    r_leg = client.post("/api/courses/dynamic/lessons", json=legacy)
    assert r_leg.status_code == 201

    # 6. /api/agent/state 状态注入包含精简 current_lesson_meta 且总大小严格 <8KB
    st_resp = client.get("/api/agent/state", params={"profile_id": pid})
    assert st_resp.status_code == 200
    assert len(st_resp.content) < 8192
    st = st_resp.json()
    assert st.get("current_lesson_meta") is not None
    assert st["current_lesson_meta"]["knowledge_points"] == ["literacy.pictograph_nature", "pinyin.initials_23"]

    # 7. 支持新增英语领域（english）与 G5 高阶难度（L4）动态关卡及 #714 技能键互通
    en_body = {
        "lesson_id": "dyn-en-g5-01",
        "pack_id": "island",
        "title": "RAZ Q-U 章节书英语探索",
        "domain": "english",
        "kind": "template",
        "template": "flash_card",
        "args": {"title": "English", "cards": [], "quiz": {"options": 2, "questions": []}},
        "meta": {
            "category": "english",
            "tags": ["RAZ", "五年级"],
            "knowledge_points": ["english.level2_vocab_future_tenses", "english.raz_qu_chapter_reading"],
            "difficulty": "L4",
            "age_range": "10-11",
            "stage_codes": ["grade5_up", "grade5_down"],
        },
    }
    r_en = client.post("/api/courses/dynamic/lessons", json=en_body)
    assert r_en.status_code == 201, r_en.text
    assert r_en.json()["domain"] == "english"
    assert r_en.json()["lesson"]["meta"]["difficulty"] == "L4"

    # 非法高学段 stage_code 仍须被 422 拦截
    bad_st = {**en_body, "lesson_id": "dyn-en-bad-st", "meta": {**en_body["meta"], "stage_codes": ["grade9_up"]}}
    assert client.post("/api/courses/dynamic/lessons", json=bad_st).status_code == 422


def test_sqlite_legacy_dynamic_lessons_idempotent_migration(tmp_path: Path):
    """老库（无 meta_json 列）升级启动时无损保留所有既有数据与星星。"""
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE profiles (
          id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id TEXT NOT NULL, nickname TEXT NOT NULL,
          theme TEXT NOT NULL DEFAULT 'default', stars INTEGER NOT NULL DEFAULT 0,
          unlocked_outfits TEXT NOT NULL DEFAULT '[]', daily_limit_minutes INTEGER NOT NULL,
          difficulty TEXT NOT NULL DEFAULT 'normal', parent_note TEXT NOT NULL DEFAULT '',
          parent_note_week TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE TABLE dynamic_lessons (
          id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id TEXT NOT NULL, pack_id TEXT NOT NULL DEFAULT 'island',
          week INTEGER NOT NULL DEFAULT 99, lesson_id TEXT NOT NULL, title TEXT NOT NULL,
          domain TEXT NOT NULL, kind TEXT NOT NULL, template TEXT, args_json TEXT NOT NULL DEFAULT '{}',
          html TEXT, subtitle TEXT, hanzi_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL,
          UNIQUE(owner_id, lesson_id)
        );
        INSERT INTO profiles(owner_id,nickname,stars,daily_limit_minutes,created_at)
          VALUES ('local_owner','果果',88,20,'2026-12-01T10:00:00+08:00');
        INSERT INTO dynamic_lessons(owner_id,pack_id,week,lesson_id,title,domain,kind,template,args_json,created_at)
          VALUES ('local_owner','island',99,'old-dyn','旧动态关','math','template','count_bond','{}','2026-12-01T10:00:00+08:00');
        """
    )
    conn.commit()
    conn.close()

    # 连续初始化两次确认幂等
    init_db(db_path)
    init_db(db_path)
    app = create_app(Settings(db_path=db_path, courses_dir=COURSES_DIR, allow_local_owner=True))
    with TestClient(app) as tc:
        profs = tc.get("/api/profiles").json()
        assert profs[0]["stars"] == 88
        dyns = tc.get("/api/courses/dynamic/lessons").json()["lessons"]
        assert any(d["lesson_id"] == "old-dyn" for d in dyns)
