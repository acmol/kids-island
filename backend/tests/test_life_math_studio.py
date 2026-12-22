"""目标 #794 后端专项测试：life_math_studio 四模式生活数学工坊、Schema、语义校验、#735 Meta 覆盖、导航路由、安全与反向变异。"""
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
ALICE = {"x-supai-user-id": "alice-794"}


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids794.db",
        ai_provider="director",
        secret="sec-794",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_life_math_studio_registered_built_and_schema_valid():
    """life_math_studio 已注册、源构建一致、JSON Schema 与 4 模式示例全量通过校验。"""
    assert "life_math_studio" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "life_math_studio" in schemas

    tpl_file = ROOT / "templates" / "life_math_studio.html"
    src_file = ROOT / "templates_src" / "life_math_studio.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "life-math-studio" in html

    # 安全与零外链校验（含无真钞扫描图 data:image/）
    src_html = src_file.read_text("utf-8")
    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"life_math_studio.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"life_math_studio.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "life_math_studio.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["life_math_studio"])
        modes.add(ex["args"]["mode"])
    assert modes == {"shapes_3d", "clock", "money", "ruler"}


def test_life_math_week_pack_valid_meta_coverage_and_static_protection(client: TestClient):
    """模块化关卡包 courses/island/weeks/life_math.json 全量通过校验、覆盖 4 大数学空白 KP 且静态路由 404。"""
    # 静态直访被安全屏蔽
    assert client.get("/courses/island/weeks/life_math.json").status_code == 404

    # 合并后通过完整课程包校验器（Schema + 数学语义 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    lm_file = island_dir / "weeks" / "life_math.json"
    merged = _merge_week_modules(island_dir, base, [lm_file])
    # 仅验证 life_math_studio 关卡（island base 含 stage_count 兼容老模板）
    lm_only_pack = {
        **base,
        "weeks": json.loads(lm_file.read_text("utf-8"))["weeks"],
    }
    summary = validate_course_pack(lm_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 4
    assert summary["lessons"] == 12
    assert summary["templates"] == {"life_math_studio": 12}

    # 目录接口可见且全部具备规范多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    lm_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "life_math_studio"]
    assert len(lm_lessons) == 12
    modes_seen = set()
    stages_seen = set()
    for les in lm_lessons:
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "math"
        assert len(meta["knowledge_points"]) >= 2
        assert meta["difficulty"] in ("L1", "L2", "L3")
        stages_seen.update(meta["stage_codes"])
        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        modes_seen.add(detail["stage"]["args"]["mode"])

    assert modes_seen == {"shapes_3d", "clock", "money", "ruler"}
    assert {"preschool_5_6", "grade1_up", "grade1_down", "grade2_up"} <= stages_seen

    # 覆盖度：4 个核心生活数学 KP 全部由 0 变为 >=3 关覆盖，完整保留 #793 173 KP 知识图谱
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) >= 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    math_cat = next(c for c in cov["by_category"] if c["category"] == "math")
    assert math_cat["covered"] >= 26
    assert math_cat["total"] >= 50
    kp_counts: dict[str, int] = {}
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.meta:
                    for kp_id in les.meta.knowledge_points:
                        kp_counts[kp_id] = kp_counts.get(kp_id, 0) + 1
    for kp_id in ("math.shapes_3d", "math.clock_time", "math.money_rmb", "math.length_measurement"):
        assert kp_counts.get(kp_id, 0) >= 3, f"{kp_id} 覆盖不足: {kp_counts.get(kp_id, 0)}"

    # Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/life_math_studio.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/life_math_studio.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_life_math_studio(tmp_path: Path):
    """语音与导航接口按“立体图形/拨钟/人民币/找零/直尺/测量”准确命中 life_math_studio。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "乐乐"}, headers=ALICE).json()["id"]

    for q in ("我想玩立体图形", "教我拨钟表看时间", "玩小超市人民币找零", "用直尺测量厘米长度"):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "life_math_studio", (q, r.json())

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波我想去超市买东西算找零"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "life_math_studio"


def test_site_manifest_and_system_prompt_include_life_math_studio():
    """site.json 与 tonglu.py 系统提示词均已纳入 life_math_studio 引导。"""
    from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert "life_math_studio" in text


def test_negative_mutations_rejected_by_schema_and_semantic_validator():
    """反向变异验证：破坏钟表经过时间、找零可构造性、断尺越界、立体图形物理规律及 Schema 必须全部报错拒绝。"""
    lm_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "life_math.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-794",
        "title": "变异测试包",
        "domains": [{"id": "math", "name": "数学"}],
        "weeks": copy.deepcopy(lm_weeks),
    }

    # 变异 1：钟表经过时间算错（9:00 + 30分 错写成 10:00）
    m_clock = copy.deepcopy(base_pack)
    m_clock["weeks"][1]["lessons"][2]["args"]["rounds"][0]["target_hour"] = 10
    m_clock["weeks"][1]["lessons"][2]["args"]["rounds"][0]["target_minute"] = 0
    with pytest.raises(ValidationFailure, match="elapsed_time mismatch"):
        validate_course_pack(m_clock, None, check_assets=False)

    # 变异 2：找零用给定面值无法凑出（需找 4 元，但只给 5 元面值）
    m_money = copy.deepcopy(base_pack)
    m_money["weeks"][2]["lessons"][1]["args"]["rounds"][1]["available_denoms"] = [50, 100]
    with pytest.raises(ValidationFailure, match="not constructible"):
        validate_course_pack(m_money, None, check_assets=False)

    # 变异 3：断尺起点 + 长度超出 15cm 尺面
    m_ruler = copy.deepcopy(base_pack)
    m_ruler["weeks"][3]["lessons"][1]["args"]["rounds"][2]["fixed_start_cm"] = 6
    m_ruler["weeks"][3]["lessons"][1]["args"]["rounds"][2]["length_cm"] = 12
    m_ruler["weeks"][3]["lessons"][1]["args"]["rounds"][2]["choices"] = [10, 12, 13]
    with pytest.raises(ValidationFailure, match="out of"):
        validate_course_pack(m_ruler, None, check_assets=False)

    # 变异 4：立体图形滚动实验物理结论写反（声称正方体会滚）
    m_shape = copy.deepcopy(base_pack)
    m_shape["weeks"][0]["lessons"][0]["args"]["rounds"][0]["expected"] = ["cube"]
    with pytest.raises(ValidationFailure, match="physics mismatch"):
        validate_course_pack(m_shape, None, check_assets=False)

    # 变异 5：Schema 非法模式与非法面值
    m_schema = copy.deepcopy(base_pack)
    m_schema["weeks"][2]["lessons"][0]["args"]["rounds"][1]["available_denoms"] = [3, 7]
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m_schema, None, check_assets=False)
