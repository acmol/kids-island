"""目标 #846 后端专项测试：geometry_sandbox 几何空间沙盒模板、Schema、4 大确定性几何验算器（含 35 种六连块 3D 折叠穷举校验 11 种正方体展开图）、28 关 Meta/覆盖度、路由、system_prompt<=4000 与发布权限守卫、安全与反向变异。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore, _merge_week_modules
from backend.app.geometry_sandbox_solver import (
    VALID_MODES,
    classify_angle_deg,
    fold_cube_net,
    solve_area_cut_fill,
    solve_net_3d_folder,
    solve_protractor_angle,
    solve_volume_water_lab,
)
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack
from tools.build_site_zip import build_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-846"}
MAX_SYSTEM_PROMPT_CHARS = 4000


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids846.db",
        ai_provider="director",
        secret="sec-846",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_geometry_sandbox_registered_built_and_schema_valid():
    """geometry_sandbox 已注册、源构建一致、零外链/零内联事件安全合规，且 4 模式示例全部通过 Schema 校验。"""
    assert "geometry_sandbox" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "geometry_sandbox" in schemas

    tpl_file = ROOT / "templates" / "geometry_sandbox.html"
    src_file = ROOT / "templates_src" / "geometry_sandbox.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "geometry_sandbox" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"geometry_sandbox.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"geometry_sandbox.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "geometry_sandbox.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["geometry_sandbox"])
        modes.add(ex["args"]["mode"])
    assert modes == set(VALID_MODES)


def test_fold_cube_net_exhaustive_all_35_free_hexominoes():
    """穷举全部 35 种自由六连块：3D 正交标架 BFS 折叠算法精确识别全部 11 种合法正方体展开图并拒绝全部 24 种非法图形。"""
    def canonical(cells):
        res = []
        for sx in (1, -1):
            for sy in (1, -1):
                for sw in (False, True):
                    pts = [(c * sy, r * sx) if sw else (r * sx, c * sy) for r, c in cells]
                    mr = min(p[0] for p in pts)
                    mc = min(p[1] for p in pts)
                    res.append(tuple(sorted((r - mr, c - mc) for r, c in pts)))
        return min(res)

    poly = {((0, 0),)}
    for _ in range(5):
        nxt = set()
        for p in poly:
            ps = set(p)
            for r, c in p:
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    if (r + dr, c + dc) not in ps:
                        nxt.add(canonical(ps | {(r + dr, c + dc)}))
        poly = nxt

    assert len(poly) == 35
    valid_nets = [p for p in poly if fold_cube_net(list(p))[0]]
    invalid_nets = [p for p in poly if not fold_cube_net(list(p))[0]]
    assert len(valid_nets) == 11
    assert len(invalid_nets) == 24

    # 校验每个合法展开图均产生 3 对互逆相对面（对称无自反）
    for net in valid_nets:
        ok, normals, opp = fold_cube_net(list(net))
        assert ok and len(normals) == 6 and len(opp) == 6
        for cell, partner in opp.items():
            assert partner != cell
            assert opp[partner] == cell


def test_deterministic_geometry_solvers_positive_and_negative():
    """4 大几何空间确定性验算器：正向精确解校验 + 非法/越界/无解参数严格抛错。"""
    # 1. protractor_angle
    assert classify_angle_deg(35) == "锐角"
    assert classify_angle_deg(90) == "直角"
    assert classify_angle_deg(135) == "钝角"
    assert classify_angle_deg(180) == "平角"
    assert classify_angle_deg(360) == "周角"
    assert solve_protractor_angle({"subtype": "measure_angle", "angle_deg": 60})[0] == "60°"
    assert solve_protractor_angle({"subtype": "classify_angle", "angle_deg": 180})[0] == "平角"
    assert solve_protractor_angle({"subtype": "draw_angle", "target_deg": 120, "tolerance_deg": 5})[0] == "120°"
    assert solve_protractor_angle({"subtype": "triangle_sum", "angle_a": 60, "angle_b": 50})[0] == "70°"
    with pytest.raises(ValueError, match="out of range"):
        classify_angle_deg(0)
    with pytest.raises(ValueError, match="triangle_sum invalid angles"):
        solve_protractor_angle({"subtype": "triangle_sum", "angle_a": 100, "angle_b": 90})
    with pytest.raises(ValueError, match="draw_angle target_deg"):
        solve_protractor_angle({"subtype": "draw_angle", "target_deg": 250})

    # 2. area_cut_fill
    assert solve_area_cut_fill({"subtype": "perimeter_shift", "ask": "perimeter", "outer_w": 8, "outer_h": 5, "cut_w": 3, "cut_h": 2})[0] == "26"
    assert solve_area_cut_fill({"subtype": "perimeter_shift", "ask": "area", "outer_w": 8, "outer_h": 5, "cut_w": 3, "cut_h": 2})[0] == "34"
    assert solve_area_cut_fill({"subtype": "parallelogram_cut", "base": 6, "height": 4, "offset": 2})[0] == "24"
    assert solve_area_cut_fill({"subtype": "triangle_double", "base": 9, "height": 5, "apex_x": 3})[0] == "22.5"
    assert solve_area_cut_fill({"subtype": "trapezoid_double", "top_base": 4, "bottom_base": 8, "height": 5, "top_offset": 2})[0] == "30"
    assert solve_area_cut_fill({"subtype": "composite_split", "op": "sub", "w1": 10, "h1": 7, "w2": 4, "h2": 3})[0] == "58"
    with pytest.raises(ValueError, match="strictly inside"):
        solve_area_cut_fill({"subtype": "perimeter_shift", "ask": "area", "outer_w": 5, "outer_h": 5, "cut_w": 5, "cut_h": 2})
    with pytest.raises(ValueError, match="strictly inside"):
        solve_area_cut_fill({"subtype": "composite_split", "op": "sub", "w1": 5, "h1": 4, "w2": 6, "h2": 2})

    # 3. net_3d_folder
    valid_cross = [[0, 1], [1, 0], [1, 1], [1, 2], [1, 3], [2, 1]]
    invalid_tian = [[0, 0], [0, 1], [1, 0], [1, 1], [1, 2], [2, 2]]
    assert solve_net_3d_folder({"subtype": "cube_net_valid", "cells": valid_cross})[0] == "可以折成正方体"
    assert solve_net_3d_folder({"subtype": "cube_net_valid", "cells": invalid_tian})[0] == "不能（面会重叠）"
    assert solve_net_3d_folder({
        "subtype": "cube_opposite",
        "cells": valid_cross,
        "labels": ["1", "2", "3", "4", "5", "6"],
        "query_label": "1",
    })[0] == "6"
    assert solve_net_3d_folder({"subtype": "cuboid_surface", "length": 5, "width": 3, "height": 2, "ask": "surface_area"})[0] == "62"
    assert solve_net_3d_folder({"subtype": "cuboid_surface", "length": 5, "width": 4, "height": 3, "ask": "open_top_surface"})[0] == "74"
    assert solve_net_3d_folder({"subtype": "cuboid_surface", "length": 8, "width": 5, "height": 3, "ask": "edge_sum"})[0] == "64"
    assert solve_net_3d_folder({
        "subtype": "three_views",
        "blocks": [[0, 0, 0], [1, 0, 0], [2, 0, 0], [1, 0, 1], [1, 1, 0]],
        "view": "front",
    })[0] == "4"
    with pytest.raises(ValueError, match="NOT a valid foldable"):
        solve_net_3d_folder({
            "subtype": "cube_opposite",
            "cells": invalid_tian,
            "labels": ["1", "2", "3", "4", "5", "6"],
            "query_label": "1",
        })
    with pytest.raises(ValueError, match="floating block"):
        solve_net_3d_folder({"subtype": "three_views", "blocks": [[0, 0, 1]], "view": "front"})

    # 4. volume_water_lab
    assert solve_volume_water_lab({"subtype": "cuboid_volume", "length": 4, "width": 3, "height": 2})[0] == "24"
    assert solve_volume_water_lab({
        "subtype": "water_displacement", "capacity_ml": 500, "initial_ml": 200,
        "object_volume_ml": 80, "object_count": 1, "ask": "object_volume",
    })[0] == "80"
    assert solve_volume_water_lab({
        "subtype": "water_displacement", "capacity_ml": 500, "initial_ml": 200,
        "object_volume_ml": 40, "object_count": 3, "ask": "single_volume",
    })[0] == "40"
    assert solve_volume_water_lab({
        "subtype": "water_displacement", "capacity_ml": 500, "initial_ml": 180,
        "object_volume_ml": 65, "object_count": 2, "ask": "final_ml",
    })[0] == "310"
    assert solve_volume_water_lab({"subtype": "unit_convert", "value": "2.5", "from_unit": "L", "to_unit": "mL"})[0] == "2500"
    assert solve_volume_water_lab({"subtype": "unit_convert", "value": "750", "from_unit": "L", "to_unit": "m3"})[0] == "0.75"
    with pytest.raises(ValueError, match="water overflow"):
        solve_volume_water_lab({
            "subtype": "water_displacement", "capacity_ml": 300, "initial_ml": 250,
            "object_volume_ml": 80, "object_count": 1, "ask": "object_volume",
        })
    with pytest.raises(ValueError, match="cannot be identical"):
        solve_volume_water_lab({"subtype": "unit_convert", "value": "5", "from_unit": "L", "to_unit": "L"})


def test_geometry_sandbox_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/geometry_sandbox.json 通过完整校验、覆盖 G3–G5 3 个目标几何模块与 4 种教具、支持懒加载且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 404，路径穿越 404
    assert client.get("/courses/island/weeks/geometry_sandbox.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验器（Schema + 确定性几何验算器 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    geo_file = island_dir / "weeks" / "geometry_sandbox.json"
    geo_raw = json.loads(geo_file.read_text("utf-8"))

    merged = _merge_week_modules(island_dir, base, [geo_file])
    assert len(merged["weeks"]) >= 6

    geo_only_pack = {**base, "weeks": geo_raw["weeks"]}
    summary = validate_course_pack(geo_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 4
    assert summary["lessons"] == 28
    assert summary["templates"] == {"geometry_sandbox": 28}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），28 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    geo_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "geometry_sandbox"]
    assert len(geo_lessons) == 28

    modes_seen = set()
    stages_seen = set()
    total_rounds = 0
    for les in geo_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "math"
        assert len(meta["knowledge_points"]) >= 2
        assert meta["difficulty"] in ("L3", "L4", "L5")
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        modes_seen.add(args["mode"])
        total_rounds += len(args["rounds"])

    assert modes_seen == set(VALID_MODES)
    assert total_rounds == 84
    assert {
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 754（既有 726 + 新增 28），数学覆盖率跃升至 49/50 (98%)
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 779
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]
    math_cov = [c for c in cov["by_category"] if c["category"] == "math"][0]
    assert math_cov["covered"] >= 49 and math_cov["total"] == 50

    kp_to_module = {kp.id: kp.module_id for kp in kcat.knowledge_points}
    covered_modules = set()
    for les in geo_lessons:
        for kp_id in les["meta"]["knowledge_points"]:
            if kp_id in kp_to_module:
                covered_modules.add(kp_to_module[kp_id])
    assert {
        "g3.math.area_word_problems_g3",
        "g4.math.geometry_polygons_stats",
        "g5.math.equation_geometry_volume",
    } <= covered_modules

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/geometry_sandbox.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/geometry_sandbox.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_geometry_sandbox(tmp_path: Path):
    """语音与导航接口按几何关键词精准命中 geometry_sandbox，且不破坏既有模板路由。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "几何小星"}, headers=ALICE).json()["id"]

    for q in (
        "我想玩透明量角器量角和画角",
        "练习多边形面积割补和平行四边形面积",
        "打开正方体展开图 3D 折叠",
        "玩阿基米德排水法量筒测体积",
        "看看积木城堡三视图和表面积",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "geometry_sandbox", (q, r.json())

    # 不破坏既有 math_lab_g35 / word_problem_atelier / life_math_studio / science_lab / idiom_vocab_arena 路由
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "用等式代数天平解方程"}, headers=ALICE).json()["command"]["template"] == "math_lab_g35"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩鸡兔同笼"}, headers=ALICE).json()["command"]["template"] == "word_problem_atelier"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩拨钟表看时间"}, headers=ALICE).json()["command"]["template"] == "life_math_studio"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "做造雨科学实验"}, headers=ALICE).json()["command"]["template"] == "science_lab"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "音序查字典"}, headers=ALICE).json()["command"]["template"] == "idiom_vocab_arena"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去玩透明量角器和排水法量筒"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "geometry_sandbox"


def test_site_manifest_system_prompt_within_4000_and_release_zip_guard(tmp_path: Path):
    """三处 system_prompt 严格一致、纳入 geometry_sandbox 引导且 <= 4000 字符；打包 zip 通过 verify_site_release 守卫。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "geometry_sandbox" in text, f"{label} 缺少 geometry_sandbox 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )

    zip_out = tmp_path / "site-846.zip"
    m = build_manifest(
        image="ghcr.io/acmol/kids-island-backend:deadbeef00000000000000000000000000000846",
        mode="full",
        safe_api_only=True,
    )
    write_zip(m, zip_out)
    rep = verify_zip_bundle(zip_out)
    assert rep["ok"] is True, rep


def test_negative_mutations_rejected_by_geometry_validator_and_schema():
    """8 种反向变异验证：错误角度/面积/展开图折叠判定/相对面/排水体积/液面溢出/悬空积木/非法 mode 必须全部拒绝。"""
    geo_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "geometry_sandbox.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-846",
        "title": "几何空间沙盒变异测试包",
        "domains": [{"id": "math", "name": "数学"}],
        "weeks": copy.deepcopy(geo_weeks),
    }

    # 变异 1：周长平移标答算错
    m1 = copy.deepcopy(base_pack)
    m1["weeks"][0]["lessons"][0]["args"]["rounds"][0]["answer"] = "21"
    with pytest.raises(ValidationFailure, match="mathematically computed '26'"):
        validate_course_pack(m1, None, check_assets=False)

    # 变异 2：三角形面积忘记除以 2
    m2 = copy.deepcopy(base_pack)
    m2["weeks"][0]["lessons"][5]["args"]["rounds"][0]["answer"] = "24"
    with pytest.raises(ValidationFailure, match="mathematically computed '12'"):
        validate_course_pack(m2, None, check_assets=False)

    # 变异 3：三角形内角和超 180°
    m3 = copy.deepcopy(base_pack)
    m3["weeks"][1]["lessons"][5]["args"]["rounds"][0]["angle_a"] = 120
    m3["weeks"][1]["lessons"][5]["args"]["rounds"][0]["angle_b"] = 70
    with pytest.raises(ValidationFailure, match="triangle_sum invalid angles"):
        validate_course_pack(m3, None, check_assets=False)

    # 变异 4：田字格非法展开图被篡改为“可以折成正方体”
    m4 = copy.deepcopy(base_pack)
    m4["weeks"][2]["lessons"][0]["args"]["rounds"][1]["answer"] = "可以折成正方体"
    with pytest.raises(ValidationFailure, match="不能（面会重叠）"):
        validate_course_pack(m4, None, check_assets=False)

    # 变异 5：正方体相对面标答错填
    m5 = copy.deepcopy(base_pack)
    m5["weeks"][2]["lessons"][2]["args"]["rounds"][0]["answer"] = "3"
    with pytest.raises(ValidationFailure, match="mathematically computed '6'"):
        validate_course_pack(m5, None, check_assets=False)

    # 变异 6：阿基米德量筒排水液面溢出量程
    m6 = copy.deepcopy(base_pack)
    m6["weeks"][3]["lessons"][2]["args"]["rounds"][0]["object_volume_ml"] = 400
    with pytest.raises(ValidationFailure, match="water overflow"):
        validate_course_pack(m6, None, check_assets=False)

    # 变异 7：三视图悬空积木（缺少下方物理支撑）
    m7 = copy.deepcopy(base_pack)
    m7["weeks"][2]["lessons"][6]["args"]["rounds"][0]["blocks"] = [[0, 0, 2]]
    with pytest.raises(ValidationFailure, match="floating block"):
        validate_course_pack(m7, None, check_assets=False)

    # 变异 8：JSON Schema 拦截非法 mode
    m8 = copy.deepcopy(base_pack)
    m8["weeks"][0]["lessons"][0]["args"]["mode"] = "illegal_geo_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m8, None, check_assets=False)
