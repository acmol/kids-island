"""目标 #796 后端专项测试：poetry_garden 古诗词花园/成语寓言剧场/小古文竹简断句模板、Schema、语义校验、Meta 覆盖、导航路由、安全与反向变异。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore, _merge_week_modules
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.main import create_app
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-796"}


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids796.db",
        ai_provider="director",
        secret="sec-796",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_poetry_garden_registered_built_and_schema_valid():
    """poetry_garden 已注册、源构建一致、零外链/零内联事件安全合规，且 3 模式示例全量通过 Schema 校验。"""
    assert "poetry_garden" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "poetry_garden" in schemas

    tpl_file = ROOT / "templates" / "poetry_garden.html"
    src_file = ROOT / "templates_src" / "poetry_garden.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "poetry-garden" in html

    # 安全与零外链校验（纯内联 SVG，零外链与 data:image）
    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"poetry_garden.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"poetry_garden.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "poetry_garden.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["poetry_garden"])
        modes.add(ex["args"]["mode"])
    assert modes == {"poem_canvas", "idiom_theater", "bamboo_scroll"}


def test_poetry_garden_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/poetry_garden.json 通过完整校验、覆盖 G1-G5 六大语文 KP、支持按需懒加载且屏蔽静态直访。"""
    # 1. 静态直访被安全屏蔽 404，路径穿越 404
    assert client.get("/courses/island/weeks/poetry_garden.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404

    # 2. 完整课程包校验器（Schema + 语义 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    pg_file = island_dir / "weeks" / "poetry_garden.json"
    pg_raw = json.loads(pg_file.read_text("utf-8"))
    merged = _merge_week_modules(island_dir, base, [pg_file])
    assert len(merged["weeks"]) >= 7

    pg_only_pack = {**base, "weeks": pg_raw["weeks"]}
    summary = validate_course_pack(pg_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 5
    assert summary["lessons"] == 20
    assert summary["templates"] == {"poetry_garden": 20}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），且 20 关全部具备合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    pg_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "poetry_garden"]
    assert len(pg_lessons) == 20

    modes_seen = set()
    stages_seen = set()
    g12_poems: set[str] = set()
    idioms_seen: set[str] = set()
    classical_works: set[str] = set()

    for les in pg_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "literacy"
        assert len(meta["knowledge_points"]) >= 2
        assert meta["difficulty"] in ("L2", "L3", "L4", "L5")
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        modes_seen.add(args["mode"])
        for r in args["rounds"]:
            if args["mode"] == "poem_canvas" and any(s.startswith(("grade1", "grade2")) for s in meta["stage_codes"]):
                g12_poems.add(r["poem_title"])
            if args["mode"] == "idiom_theater":
                if r["type"] == "fable_story":
                    idioms_seen.update(r["options"])
                elif r["type"] == "word_origin_match":
                    idioms_seen.update(p["left"].split("·")[0].strip() for p in r["pairs"])
            if args["mode"] == "bamboo_scroll" and r.get("work_title"):
                classical_works.add(r["work_title"])

    assert modes_seen == {"poem_canvas", "idiom_theater", "bamboo_scroll"}
    assert {"grade1_up", "grade1_down", "grade2_up", "grade2_down", "grade3_up", "grade3_down", "grade4_up", "grade4_down", "grade5_up", "grade5_down"} <= stages_seen
    assert len(g12_poems) >= 20, f"1-2 年级古诗数量不足 20 首: {len(g12_poems)} {sorted(g12_poems)}"
    assert len(idioms_seen) >= 20, f"成语数量不足 20 个: {len(idioms_seen)} {sorted(idioms_seen)}"
    for req_work in ("司马光", "守株待兔", "精卫填海", "王戎不取道旁李", "自相矛盾", "杨氏之子"):
        assert any(req_work in w for w in classical_works), f"缺少课标小古文: {req_work} ({classical_works})"

    # 4. 覆盖度：6 大古诗/成语/小古文核心 KP 全部 >=3 关实体覆盖，知识图谱 173 KP 零改动
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    lit_cat = next(c for c in cov["by_category"] if c["category"] == "literacy")
    assert lit_cat["covered"] >= 29
    kp_counts: dict[str, int] = {}
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.meta:
                    for kp_id in les.meta.knowledge_points:
                        kp_counts[kp_id] = kp_counts.get(kp_id, 0) + 1
    for kp_id in (
        "literacy.poetry_idioms_g12",
        "literacy.poetry_idioms_g2",
        "literacy.homophone_idiom_g3",
        "literacy.classical_chinese_intro_g3",
        "literacy.classical_chinese_g4",
        "literacy.classical_chinese_g5",
    ):
        assert kp_counts.get(kp_id, 0) >= 3, f"{kp_id} 覆盖不足: {kp_counts.get(kp_id, 0)}"

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/poetry_garden.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/poetry_garden.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_poetry_garden(tmp_path: Path):
    """语音与导航接口按“古诗/飞花令/成语/寓言/小古文/竹简/断句/司马光/自相矛盾”准确命中 poetry_garden。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "诗涵"}, headers=ALICE).json()["id"]

    for q in ("我想背古诗玩飞花令", "看成语寓言剧场", "玩小古文竹简断句", "想读司马光和自相矛盾"):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "poetry_garden", (q, r.json())

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波我想去古诗词花园读小古文断句"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "poetry_garden"


def test_site_manifest_and_system_prompt_include_poetry_garden():
    """site.json 与 tonglu.py 系统提示词均已纳入 poetry_garden 引导。"""
    from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert "poetry_garden" in text


def test_negative_mutations_rejected_by_schema_and_semantic_validator():
    """反向变异验证：破坏竹简断句位置、原文与标点不一致、词义不在原文、飞花令答案不在选项及 Schema 必须全部报错拒绝。"""
    pg_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "poetry_garden.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-796",
        "title": "变异测试包",
        "domains": [{"id": "literacy", "name": "语文"}],
        "weeks": copy.deepcopy(pg_weeks),
    }

    # 变异 1：竹简断句索引越界（raw_text 长 14，却在 35 处断句）
    m_break = copy.deepcopy(base_pack)
    m_break["weeks"][2]["lessons"][2]["args"]["rounds"][0]["breaks"] = [5, 35]
    with pytest.raises(ValidationFailure, match="slash_break index 35 out of range"):
        validate_course_pack(m_break, None, check_assets=False)

    # 变异 2：竹简标点版与原句文字错字不一致
    m_punc = copy.deepcopy(base_pack)
    m_punc["weeks"][2]["lessons"][2]["args"]["rounds"][0]["punctuated"] = "群儿戏于园，一儿登瓮，足跌没水中。"
    with pytest.raises(ValidationFailure, match="punctuated text mismatch"):
        validate_course_pack(m_punc, None, check_assets=False)

    # 变异 3：文言词义配对中的关键词根本不在原文 excerpt 中
    m_gloss = copy.deepcopy(base_pack)
    m_gloss["weeks"][2]["lessons"][2]["args"]["rounds"][1]["pairs"][0]["word"] = "不存在词"
    with pytest.raises(ValidationFailure, match="not found in excerpt"):
        validate_course_pack(m_gloss, None, check_assets=False)

    # 变异 4：飞花令诗眼答案不在 options 选项列表中
    m_feihua = copy.deepcopy(base_pack)
    m_feihua["weeks"][0]["lessons"][0]["args"]["rounds"][2]["answer"] = "北"
    with pytest.raises(ValidationFailure, match="feihua_eye answer"):
        validate_course_pack(m_feihua, None, check_assets=False)

    # 变异 5：JSON Schema 拦截非法 mode
    m_schema = copy.deepcopy(base_pack)
    m_schema["weeks"][0]["lessons"][0]["args"]["mode"] = "invalid_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m_schema, None, check_assets=False)
