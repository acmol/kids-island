"""目标 #857 专项后端单测：启蒙岛生命、地球宇宙与工程迭代实验室（#790 G-P2-03 收官项）。

覆盖要点：
1. 4 大新实验台确定性科学验算器（plant_eco_lab / body_lifecycle_lab / astro_earth_lab / eng_iter_lab）正向与负向反例；
2. 独立关卡包 courses/island/weeks/life_earth_eng_lab.json（周号 117–120，24 关 × 3 轮 = 72 轮）Schema + 验算器全量通过；
3. 全站 173/173 权威大纲知识点首次达成 100.0% 实关覆盖，自然科学 23/23 (100.0%)，13 学期全部 100.0%；
4. 既有 15 种 K–G2 science_lab 与 #853 4 大物理电路实验台 100% 零回归；
5. 模板构建零差异、纯前端零外联、原始 JSON 404 与路径穿越拦截；
6. director / main 关键词导航路由、三处 system_prompt 字节级一致且 <= 4000 字符、site.json 4 项权限与 4 项 platform_scopes 零删改。
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.life_earth_lab_solver import (
    LIFE_EARTH_LABS,
    can_tool_scratch_mineral,
    classify_eclipse,
    classify_moon_phase,
    evaluate_bridge_prototype,
    evaluate_erosion_level,
    evaluate_food_web_perturbation,
    evaluate_magnet_poles,
    evaluate_nutrition_plate,
    evaluate_plant_growth,
    evaluate_thermos_prototype,
    evaluate_water_filter,
    validate_life_earth_lab_args,
)
from backend.app.main import create_app
from backend.app.physics_lab_solver import LEGACY_SCIENCE_LABS, PHYSICS_LABS, validate_physics_lab_args
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-857"}


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids857.db",
        ai_provider="director",
        secret="sec-857",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


# ============================================================================
# 1. 4 大新实验台确定性验算器（正向 & 负向反例）
# ============================================================================
def test_plant_eco_lab_solver_positive_and_negative():
    # 植物控制变量：暗室适宜温水种子可萌发，但光合阶段暗室会黄化
    assert evaluate_plant_growth("proper", "dark", "warm", "germinate") == "sprouted"
    assert evaluate_plant_growth("proper", "dark", "warm", "photosynthesis") == "etiolated"
    assert evaluate_plant_growth("proper", "sun", "warm", "photosynthesis") == "thriving"
    assert evaluate_plant_growth("flood", "sun", "warm", "germinate") == "rot"

    # 磁极同斥异吸
    assert evaluate_magnet_poles("N", "N") == "repel"
    assert evaluate_magnet_poles("S", "S") == "repel"
    assert evaluate_magnet_poles("N", "S") == "attract"

    # 食物网生态扰动
    edges = [("grass", "rabbit"), ("rabbit", "wolf")]
    eff_rm_wolf = evaluate_food_web_perturbation(edges, "wolf", "remove")
    assert eff_rm_wolf["rabbit"] == "increase"
    eff_rm_grass = evaluate_food_web_perturbation(edges, "grass", "remove")
    assert eff_rm_grass["rabbit"] == "decrease" and eff_rm_grass["wolf"] == "decrease"

    # 反例 1：食物链箭头反向（老鹰→青草）必须被拒绝
    bad_chain = {
        "lab": "plant_eco_lab",
        "rounds": [{
            "subtype": "food_web",
            "eco_task": "build_chain",
            "species_pool": ["grass", "rabbit", "fox"],
            "expected_chain": ["fox", "rabbit", "grass"],
            "prompt": "谁吃谁？",
            "answer": "狐狸→兔→草",
            "choices": ["狐狸→兔→草", "草→兔→狐狸"],
        }],
    }
    errs = validate_life_earth_lab_args("bad-chain", bad_chain)
    assert any("must start with producer" in e for e in errs), errs

    # 反例 2：声称铜丝会被磁铁吸住必须被拒绝
    bad_mag = {
        "lab": "plant_eco_lab",
        "rounds": [{
            "subtype": "magnet_explore",
            "magnet_task": "materials",
            "magnet_items": ["iron_nail", "copper_wire", "wood_block"],
            "goal": "find_magnetic",
            "expected_items": ["iron_nail", "copper_wire"],
            "prompt": "谁能被磁铁吸住？",
            "answer": "铁钉和铜丝",
            "choices": ["铁钉", "铁钉和铜丝"],
        }],
    }
    errs2 = validate_life_earth_lab_args("bad-mag", bad_mag)
    assert any("physics ['iron_nail']" in e for e in errs2), errs2

    # 反例 3：把 N-N 同极错标为 attract 必须被拒绝
    bad_pole = {
        "lab": "plant_eco_lab",
        "rounds": [{
            "subtype": "magnet_explore",
            "magnet_task": "poles",
            "target_left_pole": "N",
            "target_right_pole": "N",
            "expected_interaction": "attract",
            "prompt": "N对N？",
            "answer": "相吸",
            "choices": ["相吸", "相斥"],
        }],
    }
    errs3 = validate_life_earth_lab_args("bad-pole", bad_pole)
    assert any("physics='repel'" in e for e in errs3), errs3


def test_body_lifecycle_lab_solver_positive_and_negative():
    # 营养均衡餐盘正反例
    assert evaluate_nutrition_plate(3, 3, 2, 1)["balanced"] is True
    assert evaluate_nutrition_plate(1, 0, 0, 4)["balanced"] is False

    # 反例 1：颠倒消化器官顺序（口腔→胃→食道）必须被拒绝
    bad_digest = {
        "lab": "body_lifecycle_lab",
        "rounds": [{
            "subtype": "human_system",
            "body_task": "trace_path",
            "system_name": "digestion",
            "expected_path": ["mouth", "stomach", "esophagus", "small_intestine", "large_intestine"],
            "prompt": "消化顺序？",
            "answer": "错序",
            "choices": ["错序", "正序"],
        }],
    }
    errs = validate_life_earth_lab_args("bad-digest", bad_digest)
    assert any("canonical" in e for e in errs), errs

    # 反例 2：给不完全变态蝗虫强行加上蛹期 pupa 必须被拒绝
    bad_locust = {
        "lab": "body_lifecycle_lab",
        "rounds": [{
            "subtype": "animal_lifecycle",
            "animal": "locust",
            "expected_stages": ["egg", "larva", "pupa", "adult"],
            "metamorphosis_kind": "incomplete_metamorphosis",
            "prompt": "蝗虫生命周期？",
            "answer": "含蛹期",
            "choices": ["含蛹期", "无蛹期"],
        }],
    }
    errs2 = validate_life_earth_lab_args("bad-locust", bad_locust)
    assert any("biology ['egg', 'nymph', 'adult']" in e for e in errs2), errs2


def test_astro_earth_lab_solver_positive_and_negative():
    # 月相与日食月食几何验证
    assert classify_moon_phase(0) == "new_moon"
    assert classify_moon_phase(90) == "first_quarter"
    assert classify_moon_phase(180) == "full_moon"
    assert classify_moon_phase(270) == "last_quarter"
    assert classify_eclipse(0, True) == "solar_eclipse"
    assert classify_eclipse(180, True) == "lunar_eclipse"
    assert classify_eclipse(180, False) == "none"

    # 莫氏硬度划痕与土壤侵蚀
    assert can_tool_scratch_mineral("fingernail", "gypsum") is True
    assert can_tool_scratch_mineral("steel_knife", "quartz") is False
    assert evaluate_erosion_level("steep", "bare", "heavy") == "severe"
    assert evaluate_erosion_level("gentle", "forest", "light") == "minimal"

    # 反例 1：把 180° 满月错标成 new_moon 必须被拒绝
    bad_moon = {
        "lab": "astro_earth_lab",
        "rounds": [{
            "subtype": "moon_orrery",
            "astro_task": "phase",
            "init_angle_deg": 90,
            "target_angle_deg": 180,
            "expected_phase": "new_moon",
            "prompt": "180°是什么月相？",
            "answer": "新月",
            "choices": ["新月", "满月"],
        }],
    }
    errs = validate_life_earth_lab_args("bad-moon", bad_moon)
    assert any("astronomy='full_moon'" in e for e in errs), errs

    # 反例 2：声称钢小刀(5.5)能刻动石英(7.0)必须被拒绝
    bad_mohs = {
        "lab": "astro_earth_lab",
        "rounds": [{
            "subtype": "rock_soil",
            "geo_task": "mineral_test",
            "mineral": "quartz",
            "test_tool": "steel_knife",
            "expected_scratched": True,
            "prompt": "钢小刀能刻动石英吗？",
            "answer": "能",
            "choices": ["能", "不能"],
        }],
    }
    errs2 = validate_life_earth_lab_args("bad-mohs", bad_mohs)
    assert any("scratched=False" in e for e in errs2), errs2

    # 反例 3：声称黏质土渗水最快必须被拒绝
    bad_soil = {
        "lab": "astro_earth_lab",
        "rounds": [{
            "subtype": "rock_soil",
            "geo_task": "soil_percolation",
            "goal": "fastest_drain",
            "expected_soil": "clay",
            "prompt": "谁渗水最快？",
            "answer": "黏质土",
            "choices": ["沙质土", "黏质土"],
        }],
    }
    errs3 = validate_life_earth_lab_args("bad-soil", bad_soil)
    assert any("science 'sandy'" in e for e in errs3), errs3


def test_eng_iter_lab_solver_positive_and_negative():
    # 工程力学、净水过滤与保温杯模型
    b_flat = evaluate_bridge_prototype("flat", "paper", "none")
    b_truss = evaluate_bridge_prototype("truss", "paper", "tri_brace")
    assert b_flat["load_kg"] == 4 and b_truss["load_kg"] == 18

    f_bad = evaluate_water_filter(["cotton", "fine_sand", "pebbles"])
    f_ok = evaluate_water_filter(["pebbles", "coarse_sand", "charcoal", "fine_sand", "cotton"])
    assert f_bad["clogged"] is True and f_bad["clarity_pct"] < 60
    assert f_ok["clogged"] is False and f_ok["odor_removed"] is True and f_ok["clarity_pct"] >= 95

    t_bad = evaluate_thermos_prototype("metal", "air", "open")
    t_ok = evaluate_thermos_prototype("wood", "vacuum", "sealed")
    assert t_bad["temp_30min_c"] == 38 and t_ok["temp_30min_c"] == 79

    # 反例 1：初版就已经达标（缺少迭代改进闭环）必须被拒绝
    bad_no_iter = {
        "lab": "eng_iter_lab",
        "rounds": [{
            "subtype": "bridge_truss",
            "init_design": {"structure": "truss", "material": "wood", "brace": "tri_brace"},
            "solution_design": {"structure": "truss", "material": "wood", "brace": "tri_brace"},
            "target_load_kg": 20,
            "max_budget": 25,
            "prompt": "搭桥",
            "answer": "达标",
            "choices": ["达标", "不达标"],
        }],
    }
    errs = validate_life_earth_lab_args("bad-no-iter", bad_no_iter)
    assert any("already passes" in e for e in errs), errs

    # 反例 2：参考方案超预算必须被拒绝
    bad_budget = {
        "lab": "eng_iter_lab",
        "rounds": [{
            "subtype": "bridge_truss",
            "init_design": {"structure": "flat", "material": "paper", "brace": "none"},
            "solution_design": {"structure": "truss", "material": "steel", "brace": "tri_brace"},
            "target_load_kg": 30,
            "max_budget": 15,
            "prompt": "限预算搭桥",
            "answer": "达标",
            "choices": ["达标", "不达标"],
        }],
    }
    errs2 = validate_life_earth_lab_args("bad-budget", bad_budget)
    assert any("cost=" in e and "max_budget=15" in e for e in errs2), errs2

    # 反例 3：净水要求除味但参考方案缺活性炭必须被拒绝
    bad_filter = {
        "lab": "eng_iter_lab",
        "rounds": [{
            "subtype": "water_filter",
            "init_layers": ["cotton", "fine_sand", "pebbles"],
            "solution_layers": ["pebbles", "coarse_sand", "fine_sand", "cotton"],
            "target_clarity_pct": 85,
            "require_odor_free": True,
            "prompt": "去味净水",
            "answer": "达标",
            "choices": ["达标", "不达标"],
        }],
    }
    errs3 = validate_life_earth_lab_args("bad-filter", bad_filter)
    assert any("missing charcoal" in e for e in errs3), errs3


# ============================================================================
# 2. 独立关卡包结构、周号防冲突、全站 100% KP 覆盖与零回归验证
# ============================================================================
def test_life_earth_eng_lab_pack_validation_and_100pct_kp_coverage(client):
    pack_path = ROOT / "courses" / "island" / "weeks" / "life_earth_eng_lab.json"
    assert pack_path.is_file()
    raw = json.loads(pack_path.read_text("utf-8"))
    weeks = raw["weeks"]
    assert [w["week"] for w in weeks] == [117, 118, 119, 120]

    # 确认与 island 其他周模块零撞号
    other_weeks: set[int] = set()
    base = json.loads((ROOT / "courses" / "island" / "course-pack.json").read_text("utf-8"))
    for w in base.get("weeks", []):
        other_weeks.add(w["week"])
    for wf in (ROOT / "courses" / "island" / "weeks").glob("*.json"):
        if wf.name == "life_earth_eng_lab.json":
            continue
        for w in json.loads(wf.read_text("utf-8")).get("weeks", []):
            other_weeks.add(w["week"])
    assert other_weeks.isdisjoint({117, 118, 119, 120}), f"周号冲突: {other_weeks & {117, 118, 119, 120}}"

    # 24 关 × 3 轮 = 72 轮，4 大新实验台各 6 关
    schemas = load_schemas()
    sci_schema = schemas["science_lab"]
    lessons = [les for w in weeks for les in w["lessons"]]
    assert len(lessons) == 24
    lab_counts: dict[str, int] = {}
    total_rounds = 0
    for les in lessons:
        assert les["template"] == "science_lab"
        assert les["domain"] == "science"
        jsonschema.validate(les["args"], sci_schema)
        errs = validate_life_earth_lab_args(les["id"], les["args"])
        assert errs == [], f"{les['id']} 验算失败: {errs}"
        lab = les["args"]["lab"]
        lab_counts[lab] = lab_counts.get(lab, 0) + 1
        total_rounds += len(les["args"]["rounds"])
    assert lab_counts == {
        "plant_eco_lab": 6,
        "body_lifecycle_lab": 6,
        "astro_earth_lab": 6,
        "eng_iter_lab": 6,
    }
    assert total_rounds == 72

    # 通过 validate_course_pack 端到端校验（含 Meta + Schema + 确定性验算器）
    mini_pack = {"pack_id": "island", "title": "test", "weeks": weeks}
    validate_course_pack(mini_pack, ROOT / "courses" / "island")

    # 确认全站权威 KP 达成 173/173 (100.0%)，自然科学 23/23 (100.0%)
    from backend.app.courses import CourseStore

    store = CourseStore(ROOT / "courses")
    assert not store.invalid, store.invalid
    cov = compute_coverage(store, catalog=load_knowledge_catalog())
    assert cov["summary"]["total_knowledge_points"] == 173
    assert cov["summary"]["covered_knowledge_points"] == 173
    assert cov["summary"]["uncovered_count"] == 0
    assert cov["summary"]["coverage_pct"] == 100.0
    by_cat = {c["category"]: c for c in cov["by_category"]}
    assert by_cat["science"]["covered"] == 23 and by_cat["science"]["total"] == 23
    assert by_cat["science"]["coverage_pct"] == 100.0
    for st in cov["by_stage"]:
        assert st["coverage_pct"] == 100.0, f"学段未达100%: {st}"

    # 原始 JSON 禁止静态直出，路径穿越拦截
    assert client.get("/courses/island/weeks/life_earth_eng_lab.json").status_code == 404
    assert client.get("/templates/../../courses/island/weeks/life_earth_eng_lab.json").status_code == 404


def test_legacy_and_physics_science_lab_zero_regression():
    """既有 15 种 K–G2 science_lab 与 #853 4 大物理实验台 100% 零回归。"""
    schemas = load_schemas()
    sci_schema = schemas["science_lab"]
    for leg in LEGACY_SCIENCE_LABS:
        args = {"lab": leg, "title": "旧版回归", "theme": "meadow"}
        jsonschema.validate(args, sci_schema)
        assert validate_physics_lab_args(f"leg-{leg}", args) == []
    # 验证全部 #853 24 关依旧零回归
    p54 = json.loads((ROOT / "courses" / "island" / "weeks" / "physics_circuit_lab.json").read_text("utf-8"))
    for w in p54["weeks"]:
        for les in w["lessons"]:
            jsonschema.validate(les["args"], sci_schema)
            assert validate_physics_lab_args(les["id"], les["args"]) == []
            assert les["args"]["lab"] in PHYSICS_LABS
    # 验证全部 Schema examples 均合法
    examples = json.loads((ROOT / "templates" / "schemas" / "examples" / "science_lab.json").read_text("utf-8"))
    assert len(examples) >= 9
    for ex in examples:
        jsonschema.validate(ex["args"], sci_schema)
        if ex["args"]["lab"] in LIFE_EARTH_LABS:
            assert validate_life_earth_lab_args(ex["name"], ex["args"]) == []
        else:
            assert validate_physics_lab_args(ex["name"], ex["args"]) == []


def test_templates_sync_prompt_budget_permissions_and_routing(tmp_path: Path):
    """三处 system_prompt 字节一致且 <=4000，site.json 权限完整，模板无外联，关键词路由正常。"""
    site = json.loads((ROOT / "site.json").read_text("utf-8"))
    p_agent = site["agent"]["system_prompt"]
    p_site = site["site_agent"]["system_prompt"]
    assert p_agent == p_site == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000, f"system_prompt 超长: {len(SITE_AGENT_SYSTEM_PROMPT)}"
    assert "月相食物网/工程迭代" in SITE_AGENT_SYSTEM_PROMPT

    assert site["permissions"] == ["microphone", "voice:call", "site_agent:task", "site_agent:control"]
    scopes = [s["scope"] for s in site["platform_scopes"]]
    assert scopes == ["profile:read", "tasks:read", "voice:tts", "voice:asr"]

    html = (ROOT / "templates" / "science_lab.html").read_text("utf-8")
    html_no_svg_ns = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in html_no_svg_ns and "https://" not in html_no_svg_ns
    assert "plant_eco_lab" in html and "body_lifecycle_lab" in html
    assert "astro_earth_lab" in html and "eng_iter_lab" in html

    # 验证关键词导航路由到 science_lab
    tc = _director_client(tmp_path)
    p = tc.post("/api/profiles", json={"nickname": "小科学家"}, headers=ALICE).json()
    for kw in ("三球仪", "食物网", "桁架桥", "净水器"):
        r = tc.post(
            "/api/agent/navigate",
            json={"profile_id": p["id"], "query": f"我想玩{kw}"},
            headers=ALICE,
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data.get("command", {}).get("template") == "science_lab", f"kw={kw} -> {data}"
