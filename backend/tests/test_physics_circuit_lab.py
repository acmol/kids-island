"""目标 #853 专项后端单测：小学物理与电路动手实验室（水三态/声光电热/串并联电路/杠杆，#790 G-P2-02）。

覆盖要点：
1. 4 大物理实验台确定性验算器（thermal_states / circuit_bench / optics_sound / lever_mechanics）正向与负向物理规律校验；
2. 既有 15 种 K–G2 science_lab 关卡 100% 零回归与 Schema 严格校验；
3. 独立关卡包 courses/island/weeks/physics_circuit_lab.json（周号 105–108，24 关 × 3 轮 = 72 轮）全量合法性、#735 Meta 与 6 大 G3–G5 物质科学 KP 实关覆盖；
4. 模板构建零差异、纯前端零外联零 XSS 危险标签、原始 JSON 404 与路径穿越拦截；
5. director / main 关键词导航路由与三处 system_prompt 字节级一致且 <= 4000 字符、site.json 权限零删改。
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.main import create_app
from backend.app.physics_lab_solver import (
    LEGACY_SCIENCE_LABS,
    PHYSICS_LABS,
    classify_lever,
    classify_water_state,
    compute_machine_force,
    compute_reflection_angle,
    compute_shadow_length,
    compute_torque,
    evaluate_circuit,
    evaluate_dissolve_rate,
    evaluate_string_sound,
    validate_physics_lab_args,
)
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-853"}


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids853.db",
        ai_provider="director",
        secret="sec-853",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


# ============================================================================
# 1. 4 大物理实验台确定性验算器（正向 & 负向反例）
# ============================================================================
def test_thermal_states_physics_and_negative_cases():
    assert classify_water_state(-15) == "solid"
    assert classify_water_state(0) == "melting_point"
    assert classify_water_state(37) == "liquid"
    assert classify_water_state(100) == "gas"
    assert evaluate_dissolve_rate("hot", True) == 4
    assert evaluate_dissolve_rate("cold", False) == 1

    # 反例 1：把 105°C 错标为 solid 必须被验算器拒绝
    bad_phase = {
        "lab": "thermal_states",
        "rounds": [{
            "subtype": "water_phase",
            "init_temp_c": 20,
            "target_temp_min": 100,
            "target_temp_max": 110,
            "target_state": "solid",
            "prompt": "加热到沸腾是什么状态？",
            "answer": "固态",
            "choices": ["固态", "气态"],
        }],
    }
    errs = validate_physics_lab_args("bad-phase", bad_phase)
    assert any("physical state" in e for e in errs), errs

    # 反例 2：声称木头比铜导热更快必须被拒绝
    bad_cond = {
        "lab": "thermal_states",
        "rounds": [{
            "subtype": "heat_conduction",
            "materials": ["copper", "wood", "plastic"],
            "goal": "fastest_conductor",
            "expected_material": "wood",
            "prompt": "谁导热最快？",
            "answer": "木头",
            "choices": ["铜", "木头"],
        }],
    }
    errs2 = validate_physics_lab_args("bad-cond", bad_cond)
    assert any("expected_material='wood' != physics 'copper'" in e for e in errs2), errs2

    # 反例 3：分离食盐沙子颠倒步骤顺序必须被拒绝
    bad_sep = {
        "lab": "thermal_states",
        "rounds": [{
            "subtype": "dissolve_separate",
            "task": "separate_steps",
            "expected_sequence": ["evaporate", "filter", "dissolve"],
            "prompt": "如何分离沙盐？",
            "answer": "蒸发-过滤-溶解",
            "choices": ["蒸发-过滤-溶解", "溶解-过滤-蒸发"],
        }],
    }
    errs3 = validate_physics_lab_args("bad-sep", bad_sep)
    assert any("expected_sequence" in e for e in errs3), errs3


def test_circuit_bench_physics_and_negative_cases():
    # 串联分压变暗 & 支路断开全灭
    s_on = evaluate_circuit(topology="series", batteries=1, main_switch=True)
    assert s_on["state"] == "closed" and s_on["bulb1"] == "dim" and s_on["bulb2"] == "dim" and s_on["lit_count"] == 2
    s_cut = evaluate_circuit(topology="series", batteries=1, main_switch=True, branch1_switch=False)
    assert s_cut["state"] == "open" and s_cut["lit_count"] == 0

    # 并联独立控制且更亮
    p_one = evaluate_circuit(topology="parallel", batteries=1, main_switch=True, branch1_switch=False, branch2_switch=True)
    assert p_one["state"] == "closed" and p_one["bulb1"] == "off" and p_one["bulb2"] == "bright" and p_one["lit_count"] == 1

    # 短路告警
    short = evaluate_circuit(topology="single", batteries=1, main_switch=True, short_wire=True)
    assert short["state"] == "short_circuit" and short["hazard"] is True and short["lit_count"] == 0

    # 反例 1：把串联 1 节电池闭合错标为 bright 必须被拒绝
    bad_series = {
        "lab": "circuit_bench",
        "rounds": [{
            "subtype": "series_parallel",
            "target_config": {"topology": "series", "batteries": 1, "main_switch": True},
            "expected_state": "closed",
            "expected_lit_count": 2,
            "expected_bulb1": "bright",
            "prompt": "串联两灯亮度如何？",
            "answer": "明亮",
            "choices": ["明亮", "较暗"],
        }],
    }
    errs = validate_physics_lab_args("bad-series", bad_series)
    assert any("expected_bulb1='bright' != simulated 'dim'" in e for e in errs), errs

    # 反例 2：把橡皮错标成导体必须被拒绝
    bad_cond = {
        "lab": "circuit_bench",
        "rounds": [{
            "subtype": "conductor_test",
            "items": ["copper_wire", "eraser", "dry_wood"],
            "goal": "find_conductors",
            "expected_items": ["copper_wire", "eraser"],
            "prompt": "谁是导体？",
            "answer": "铜丝和橡皮",
            "choices": ["铜丝", "铜丝和橡皮"],
        }],
    }
    errs2 = validate_physics_lab_args("bad-cond-test", bad_cond)
    assert any("physics ['copper_wire']" in e for e in errs2), errs2


def test_optics_sound_physics_and_negative_cases():
    assert compute_reflection_angle(45) == 45
    assert compute_shadow_length(30, 60) > compute_shadow_length(60, 60) > compute_shadow_length(90, 60) == Decimal("0")
    high_snd = evaluate_string_sound("short", "tight", "strong")
    low_snd = evaluate_string_sound("long", "loose", "soft")
    assert high_snd["pitch"] == "high" and high_snd["loudness"] == "loud"
    assert low_snd["pitch"] == "low" and low_snd["loudness"] == "quiet"
    assert high_snd["freq_hz"] > low_snd["freq_hz"]

    # 反例 1：违背反射角 = 入射角必须被拒绝
    bad_mirror = {
        "lab": "optics_sound",
        "rounds": [{
            "subtype": "mirror_reflect",
            "incident_deg": 40,
            "expected_reflected_deg": 55,
            "init_mirror_deg": 10,
            "target_mirror_deg": 45,
            "tolerance_deg": 5,
            "prompt": "入射角 40°，反射角多少？",
            "answer": "55°",
            "choices": ["40°", "55°"],
        }],
    }
    errs = validate_physics_lab_args("bad-mirror", bad_mirror)
    assert any("reflection law violated" in e for e in errs), errs

    # 反例 2：把短紧弦错标为低音必须被拒绝
    bad_snd = {
        "lab": "optics_sound",
        "rounds": [{
            "subtype": "sound_string",
            "target_length": "short",
            "target_tension": "tight",
            "target_force": "medium",
            "expected_pitch": "low",
            "expected_loudness": "medium",
            "prompt": "短紧弦音高？",
            "answer": "低音",
            "choices": ["高音", "低音"],
        }],
    }
    errs2 = validate_physics_lab_args("bad-snd", bad_snd)
    assert any("expected_pitch='low' != physics 'high'" in e for e in errs2), errs2


def test_lever_mechanics_physics_and_negative_cases():
    assert compute_torque([{"pos": 2, "weights": 3}, {"pos": 4, "weights": 1}]) == 10
    assert classify_lever(4, 2) == "省力杠杆"
    assert classify_lever(2, 4) == "费力杠杆"
    assert classify_lever(3, 3) == "等臂杠杆"
    assert compute_machine_force(machine_type="fixed_pulley", weight_n=Decimal("10")) == Decimal("10")
    assert compute_machine_force(machine_type="movable_pulley", weight_n=Decimal("10")) == Decimal("5")
    assert compute_machine_force(machine_type="pulley_block", weight_n=Decimal("18"), rope_strands=3) == Decimal("6")
    assert compute_machine_force(
        machine_type="inclined_plane", weight_n=Decimal("20"), slope_height=Decimal("2"), slope_length=Decimal("4")
    ) == Decimal("10")

    # 反例 1：违背 F1*L1 = F2*L2 必须被拒绝
    bad_lever = {
        "lab": "lever_mechanics",
        "rounds": [{
            "subtype": "lever_balance",
            "left_loads": [{"pos": 2, "weights": 3}],
            "fixed_right_pos": 3,
            "solution_pos": 3,
            "solution_weights": 3,
            "lever_type": "省力杠杆",
            "prompt": "需要几个砝码？",
            "answer": "3个",
            "choices": ["2个", "3个"],
        }],
    }
    errs = validate_physics_lab_args("bad-lever", bad_lever)
    assert any("lever torque mismatch" in e for e in errs), errs

    # 反例 2：把动滑轮理想拉力算错（12N 写成 12N 而非 6N）必须被拒绝
    bad_pulley = {
        "lab": "lever_mechanics",
        "rounds": [{
            "subtype": "pulley_slope",
            "target_machine": "movable_pulley",
            "weight_n": 12,
            "rope_strands": 2,
            "expected_force_n": 12,
            "prompt": "动滑轮拉 12N 需多少力？",
            "answer": "12 N",
            "choices": ["6 N", "12 N"],
        }],
    }
    errs2 = validate_physics_lab_args("bad-pulley", bad_pulley)
    assert any("expected_force_n=12 != physics 6" in e for e in errs2), errs2


# ============================================================================
# 2. 关卡包、周号 105–108、6 大 KP 覆盖与全站零回归
# ============================================================================
def test_physics_circuit_lab_pack_structure_weeks_and_validation(client):
    pack_path = ROOT / "courses" / "island" / "weeks" / "physics_circuit_lab.json"
    assert pack_path.is_file()
    raw = json.loads(pack_path.read_text("utf-8"))
    weeks = raw.get("weeks") or []
    assert [w["week"] for w in weeks] == [105, 106, 107, 108]

    lessons = [les for w in weeks for les in w["lessons"]]
    assert len(lessons) == 24
    lab_counts: dict[str, int] = {}
    for les in lessons:
        assert les["template"] == "science_lab"
        assert les["domain"] == "science"
        lab = les["args"]["lab"]
        assert lab in PHYSICS_LABS
        lab_counts[lab] = lab_counts.get(lab, 0) + 1
        assert len(les["args"]["rounds"]) == 3
    assert lab_counts == {
        "thermal_states": 6,
        "circuit_bench": 6,
        "optics_sound": 6,
        "lever_mechanics": 6,
    }

    # 用 validate_course_pack 严格校验本 24 关物理实验模块（Schema + 确定性物理验算器 + #735 Meta）
    phys_pack = {
        "pack_id": "physics-circuit-853",
        "title": "小学物理与电路动手实验室",
        "domains": [{"id": "science", "name": "科普与习惯"}],
        "weeks": weeks,
    }
    report = validate_course_pack(phys_pack, ROOT / "courses" / "island", check_assets=False)
    assert report["lessons"] == 24
    assert report["templates"] == {"science_lab": 24}

    # 全站 CourseStore 零无效包，且既有全部 K-G2 science_lab 关卡通过新 Schema 与验算器零回归
    from backend.app.courses import CourseStore

    store = CourseStore(ROOT / "courses")
    assert not store.invalid, f"存在无效课程包: {store.invalid}"
    schemas = load_schemas()
    legacy_checked = 0
    for pid in ("age-4-5", "island"):
        lp = store.get(pid)
        assert lp is not None
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.template == "science_lab":
                    jsonschema.validate(les.args, schemas["science_lab"])
                    assert validate_physics_lab_args(les.id, les.args) == []
                    if les.args.get("lab") in LEGACY_SCIENCE_LABS:
                        legacy_checked += 1
    assert legacy_checked >= 18, f"既有 K-G2 science_lab 关数不足: {legacy_checked}"

    # 校验 6 大 G3-G5 物质科学 KP 全部实现实体关覆盖
    cov = compute_coverage(store, catalog=load_knowledge_catalog())
    by_cat = {c["category"]: c for c in cov["by_category"]}
    sci_cov = by_cat["science"]
    assert sci_cov["covered"] >= 17, sci_cov
    sci_missing = {mp["id"] for mp in sci_cov.get("missing_points") or []}
    declared_kps = {kp for les in lessons for kp in (les.get("meta") or {}).get("knowledge_points") or []}
    target_kps = {
        "science.water_states_dissolve_filter",
        "science.air_mechanics_motion",
        "science.sound_vibration_pitch",
        "science.simple_circuits_conductors",
        "science.optics_reflection_heat_transfer",
        "science.simple_machines_levers_pulleys",
    }
    assert target_kps <= declared_kps, f"关卡包缺少 KP 声明: {target_kps - declared_kps}"
    assert target_kps.isdisjoint(sci_missing), f"仍有目标 KP 未被实体关覆盖: {target_kps & sci_missing}"

    # 既有 15 种 K-G2 science_lab 依然完整通过校验且全站关数 >= 827
    assert cov["summary"]["total_lessons"] >= 827
    assert len(LEGACY_SCIENCE_LABS) == 15
    for legacy in LEGACY_SCIENCE_LABS:
        assert validate_physics_lab_args(f"legacy-{legacy}", {"lab": legacy}) == []

    # 原始 JSON 与路径穿越必须返回 404
    assert client.get("/courses/island/weeks/physics_circuit_lab.json").status_code == 404
    assert client.get("/courses/island/weeks/..%2Fcourse-pack.json").status_code == 404


def test_schema_examples_and_template_self_contained():
    schemas = load_schemas()
    examples = json.loads((ROOT / "templates" / "schemas" / "examples" / "science_lab.json").read_text("utf-8"))
    assert len(examples) >= 6
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["science_lab"])
        assert validate_physics_lab_args(ex["name"], ex["args"]) == []

    tpl_html = (ROOT / "templates" / "science_lab.html").read_text("utf-8")
    assert "http://" not in tpl_html.replace("http://www.w3.org", "") and "https://" not in tpl_html
    assert "<script src" not in tpl_html
    assert "mountPhysicsLab" in tpl_html and "evalCircuitPhysics" in tpl_html


def test_director_navigation_and_system_prompt_budget(tmp_path):
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "实验员"}, headers=ALICE).json()["id"]

    for q in ("我想玩串并联电路实验", "我要做杠杆力矩实验", "我想看三棱镜和潜望镜"):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, r.text
        assert r.json()["command"]["template"] == "science_lab"

    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = [
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.agent.system_prompt", manifest["agent"]["system_prompt"]),
        ("site.site_agent.system_prompt", manifest["site_agent"]["system_prompt"]),
    ]
    base = prompts[0][1]
    for name, txt in prompts:
        assert txt == base, f"{name} 与 tonglu.SITE_AGENT_SYSTEM_PROMPT 不一致"
        assert len(txt) <= 4000, f"{name} 超过 4000 字符上限: {len(txt)}"
        assert "science_lab" in txt and "水三态" in txt and "电路" in txt and "杠杆" in txt

    # site.json 4 项权限与 4 项 platform_scopes 零丢失
    assert set(manifest["permissions"]) >= {"microphone", "voice:call", "site_agent:task", "site_agent:control"}
    scopes = {x["scope"] for x in manifest["platform_scopes"]}
    assert scopes >= {"profile:read", "tasks:read", "voice:tts", "voice:asr"}
