"""目标 #809 后端专项测试：math_lab_g35 高阶计算与数论实验台模板、Schema、5 种确定性验算器、等式天平多路径变换、27 关 Meta/覆盖度、路由、system_prompt<=4000 守卫、安全与反向变异。"""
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
from backend.app.math_lab_solver import (
    EquationState,
    VALID_MODES,
    apply_equation_step,
    solve_area_distributive,
    solve_decimal_rail,
    solve_equation_balance,
    solve_fraction_lab,
    solve_prime_sieve,
    verify_equation_path,
)
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-809"}
MAX_SYSTEM_PROMPT_CHARS = 4000


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids809.db",
        ai_provider="director",
        secret="sec-809",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_math_lab_g35_registered_built_and_schema_valid():
    """math_lab_g35 已注册、源构建一致、零外链/零内联事件安全合规，且 5 模式示例全部通过 Schema 校验。"""
    assert "math_lab_g35" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "math_lab_g35" in schemas

    tpl_file = ROOT / "templates" / "math_lab_g35.html"
    src_file = ROOT / "templates_src" / "math_lab_g35.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "math-lab-g35" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"math_lab_g35.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"math_lab_g35.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "math_lab_g35.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["math_lab_g35"])
        modes.add(ex["args"]["mode"])
    assert modes == set(VALID_MODES)


def test_deterministic_math_lab_solvers_positive_and_negative():
    """5 种高阶数学实验室确定性验算器：正向精确解校验 + 非法/分母0/无解参数严格抛出异常。"""
    # 1. fraction_lab
    assert solve_fraction_lab({"subtype": "build", "target_num": 3, "target_den": 4})[0] == "3/4"
    assert solve_fraction_lab({"subtype": "simplify", "num_a": 6, "den_a": 8})[0] == "3/4"
    assert solve_fraction_lab({"subtype": "compare", "num_a": 2, "den_a": 3, "num_b": 3, "den_b": 4})[0] == "<"
    assert solve_fraction_lab({"subtype": "add_sub", "num_a": 1, "den_a": 2, "num_b": 1, "den_b": 3, "op": "+"})[0] == "5/6"
    assert solve_fraction_lab({"subtype": "add_sub", "num_a": 3, "den_a": 4, "num_b": 1, "den_b": 6, "op": "-"})[0] == "7/12"
    with pytest.raises(ValueError, match="out of visual range"):
        solve_fraction_lab({"subtype": "build", "target_num": 1, "target_den": 0})
    with pytest.raises(ValueError, match="already irreducible"):
        solve_fraction_lab({"subtype": "simplify", "num_a": 3, "den_a": 5})
    with pytest.raises(ValueError, match="are equal"):
        solve_fraction_lab({"subtype": "compare", "num_a": 1, "den_a": 2, "num_b": 2, "den_b": 4})

    # 2. decimal_rail
    assert solve_decimal_rail({"subtype": "shift", "base_value": "0.35", "shift_steps": 2})[0] == "35"
    assert solve_decimal_rail({"subtype": "shift", "base_value": "820", "shift_steps": -3})[0] == "0.82"
    assert solve_decimal_rail({"subtype": "add_sub", "a": "3.25", "b": "1.45", "op": "+"})[0] == "4.7"
    assert solve_decimal_rail({"subtype": "mul_div", "a": "1.2", "b": "0.5", "op": "*"})[0] == "0.6"
    assert solve_decimal_rail({"subtype": "mul_div", "a": "3.6", "b": "0.6", "op": "/"})[0] == "6"
    with pytest.raises(ValueError, match="not exact terminating decimal"):
        solve_decimal_rail({"subtype": "mul_div", "a": "1", "b": "3", "op": "/"})
    with pytest.raises(ValueError, match="shift_steps"):
        solve_decimal_rail({"subtype": "shift", "base_value": "1.2", "shift_steps": 0})

    # 3. area_distributive
    assert solve_area_distributive({"subtype": "split_add", "a": 6, "b": 100, "c": 3})[0] == 618
    assert solve_area_distributive({"subtype": "merge_factor", "a": 8, "b": 15, "c": 5, "sign": "-"})[0] == 80
    assert solve_area_distributive({"subtype": "associative", "a": 25, "b": 7, "c": 4, "pair_indices": [0, 2]})[0] == 700
    with pytest.raises(ValueError, match="requires b > c"):
        solve_area_distributive({"subtype": "merge_factor", "a": 5, "b": 4, "c": 6, "sign": "-"})

    # 4. prime_sieve
    assert solve_prime_sieve({"subtype": "sieve_primes", "limit": 20, "ask": "count"})[0] == 8
    assert solve_prime_sieve({"subtype": "sieve_primes", "limit": 50, "ask": "max_prime"})[0] == 47
    assert solve_prime_sieve({"subtype": "sieve_primes", "limit": 100, "ask": "count"})[0] == 25
    assert solve_prime_sieve({"subtype": "gcd_grid", "num_a": 12, "num_b": 18})[0] == 6
    assert solve_prime_sieve({"subtype": "lcm_grid", "num_a": 6, "num_b": 8, "limit": 40})[0] == 24
    with pytest.raises(ValueError, match="must satisfy"):
        solve_prime_sieve({"subtype": "lcm_grid", "num_a": 6, "num_b": 8, "limit": 20})

    # 5. equation_balance
    assert solve_equation_balance({"lx": 2, "lc": 6, "rx": 0, "rc": 14})[0] == 4
    assert solve_equation_balance({"lx": 3, "lc": 4, "rx": 1, "rc": 14})[0] == 5
    assert solve_equation_balance({"lx": 2, "lc": -4, "rx": 0, "rc": 10})[0] == 7
    with pytest.raises(ValueError, match="no unique x"):
        solve_equation_balance({"lx": 2, "lc": 4, "rx": 2, "rc": 8})
    with pytest.raises(ValueError, match="not integer"):
        solve_equation_balance({"lx": 2, "lc": 3, "rx": 0, "rc": 8})


def test_equation_balance_arbitrary_legal_transform_paths_and_illegal_rejection():
    """等式代数天平核心测试：支持任意顺序合法等式变换路径求解，并严格拦截单边破坏或不可整除操作。"""
    # 同一方程 2x + 6 = 14 的 3 条不同合法路径均解得 x = 4
    eq1 = EquationState(lx=2, lc=6, rx=0, rc=14)
    # 路径 A：先减 6 再除 2
    ok_a, st_a, _ = verify_equation_path(eq1, [("sub_const", 6), ("div_both", 2)])
    assert ok_a and st_a == EquationState(1, 0, 0, 4)
    # 路径 B：先除 2 再减 3
    ok_b, st_b, _ = verify_equation_path(eq1, [("div_both", 2), ("sub_const", 3)])
    assert ok_b and st_b == EquationState(1, 0, 0, 4)
    # 路径 C：分步减 2、减 4、再除 2
    ok_c, st_c, _ = verify_equation_path(eq1, [("sub_const", 2), ("sub_const", 4), ("div_both", 2)])
    assert ok_c and st_c == EquationState(1, 0, 0, 4)

    # 双侧方程 3x + 4 = x + 14 的两条合法路径均解得 x = 5
    eq2 = EquationState(lx=3, lc=4, rx=1, rc=14)
    ok_2a, st_2a, _ = verify_equation_path(eq2, [("sub_x", 1), ("sub_const", 4), ("div_both", 2)])
    assert ok_2a and st_2a.solved_value() == 5
    ok_2b, st_2b, _ = verify_equation_path(eq2, [("sub_const", 4), ("sub_x", 1), ("div_both", 2)])
    assert ok_2b and st_2b.solved_value() == 5

    # 右侧保留 x（如 10 = 2x -> 5 = x）同样判定已解出
    eq3 = EquationState(lx=1, lc=14, rx=3, rc=4)
    ok_3, st_3, _ = verify_equation_path(eq3, [("sub_x", 1), ("sub_const", 4), ("div_both", 2)])
    assert ok_3 and st_3 == EquationState(0, 5, 1, 0) and st_3.solved_value() == 5

    # 非法操作拦截：1) 单边破坏天平平衡
    ok_bad1, st_bad1, msg1 = apply_equation_step(eq1, "sub_const", 6, both_sides=False)
    assert not ok_bad1 and st_bad1 == eq1 and "平衡" in msg1

    # 非法操作拦截：2) 除数为 0 或 1
    ok_bad2, _, _ = apply_equation_step(eq1, "div_both", 0)
    assert not ok_bad2
    ok_bad3, _, _ = apply_equation_step(eq1, "div_both", 1)
    assert not ok_bad3

    # 非法操作拦截：3) 不可整除（2x + 5 = 11 不能直接两边 ÷2）
    eq_odd = EquationState(lx=2, lc=5, rx=0, rc=11)
    ok_bad4, st_bad4, msg4 = apply_equation_step(eq_odd, "div_both", 2)
    assert not ok_bad4 and st_bad4 == eq_odd and "整除" in msg4


def test_math_lab_g35_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/math_lab_g35.json 通过完整校验、覆盖 G3–G5 4 个目标模块与 5 种教具、支持懒加载且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 404，路径穿越 404
    assert client.get("/courses/island/weeks/math_lab_g35.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验器（Schema + 数学确定性验算器 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    mlg_file = island_dir / "weeks" / "math_lab_g35.json"
    mlg_raw = json.loads(mlg_file.read_text("utf-8"))

    merged = _merge_week_modules(island_dir, base, [mlg_file])
    assert len(merged["weeks"]) >= 5

    mlg_only_pack = {**base, "weeks": mlg_raw["weeks"]}
    summary = validate_course_pack(mlg_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 5
    assert summary["lessons"] == 27
    assert summary["templates"] == {"math_lab_g35": 27}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），27 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    mlg_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "math_lab_g35"]
    assert len(mlg_lessons) == 27

    modes_seen = set()
    stages_seen = set()
    total_rounds = 0
    for les in mlg_lessons:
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
    assert total_rounds == 81
    assert {
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 726（既有 699 + 新增 27），4 个目标模块全部覆盖
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 726
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]

    kp_to_module = {kp.id: kp.module_id for kp in kcat.knowledge_points}
    covered_modules = set()
    for les in mlg_lessons:
        for kp_id in les["meta"]["knowledge_points"]:
            if kp_id in kp_to_module:
                covered_modules.add(kp_to_module[kp_id])
    assert {
        "g3.math.multidigit_fraction_decimal",
        "g4.math.bignum_laws_decimals",
        "g5.math.decimal_fraction_number_theory",
        "g5.math.equation_geometry_volume",
    } <= covered_modules

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/math_lab_g35.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/math_lab_g35.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_math_lab_g35(tmp_path: Path):
    """语音与导航接口按“分数/通分/小数点/分配律/质数筛/解方程/代数天平”精准命中 math_lab_g35，且不破坏既有模板。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "数理小星"}, headers=ALICE).json()["id"]

    for q in (
        "我想玩分数通分和约分",
        "打开小数点滑轨",
        "练习乘法分配律和结合律",
        "去玩埃氏筛质数筛网找公因数",
        "用等式代数天平解方程",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "math_lab_g35", (q, r.json())

    # 不破坏既有 word_problem_atelier / life_math_studio / science_lab / idiom_vocab_arena 路由
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "打开天平代换"}, headers=ALICE).json()["command"]["template"] == "word_problem_atelier"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩鸡兔同笼"}, headers=ALICE).json()["command"]["template"] == "word_problem_atelier"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "做造雨科学实验"}, headers=ALICE).json()["command"]["template"] == "science_lab"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "音序查字典"}, headers=ALICE).json()["command"]["template"] == "idiom_vocab_arena"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去玩代数天平解方程和质数筛"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "math_lab_g35"


def test_site_manifest_and_system_prompt_include_math_lab_g35_and_within_4000_chars():
    """三处 system_prompt 严格一致、纳入 math_lab_g35 引导且全部 <= 4000 字符。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "math_lab_g35" in text, f"{label} 缺少 math_lab_g35 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )


def test_negative_mutations_rejected_by_math_lab_validator_and_schema():
    """7 种反向变异验证：分母非法、篡改约分/小数/分配律/质数标答、制造方程无解或非法 mode 必须全部拒绝。"""
    mlg_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "math_lab_g35.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-809",
        "title": "高阶计算实验台变异测试包",
        "domains": [{"id": "math", "name": "数学"}],
        "weeks": copy.deepcopy(mlg_weeks),
    }

    # 变异 1：分数分母篡改为 0（Schema + 验算器拦截）
    m1 = copy.deepcopy(base_pack)
    m1["weeks"][0]["lessons"][0]["args"]["rounds"][0]["target_den"] = 0
    with pytest.raises(ValidationFailure):
        validate_course_pack(m1, None, check_assets=False)

    # 变异 2：分数加法标答算错
    m2 = copy.deepcopy(base_pack)
    m2["weeks"][3]["lessons"][1]["args"]["rounds"][0]["answer"] = "2/5"
    with pytest.raises(ValidationFailure, match="mathematically computed '5/6'"):
        validate_course_pack(m2, None, check_assets=False)

    # 变异 3：小数点右移标答篡改
    m3 = copy.deepcopy(base_pack)
    m3["weeks"][1]["lessons"][0]["args"]["rounds"][1]["answer"] = "3.5"
    with pytest.raises(ValidationFailure, match="mathematically computed '35'"):
        validate_course_pack(m3, None, check_assets=False)

    # 变异 4：乘法分配律总积算错
    m4 = copy.deepcopy(base_pack)
    m4["weeks"][1]["lessons"][3]["args"]["rounds"][0]["answer"] = 88
    with pytest.raises(ValidationFailure, match="mathematically computed 96"):
        validate_course_pack(m4, None, check_assets=False)

    # 变异 5：质数筛标答错填
    m5 = copy.deepcopy(base_pack)
    m5["weeks"][3]["lessons"][3]["args"]["rounds"][0]["answer"] = 9
    with pytest.raises(ValidationFailure, match="mathematically computed 8"):
        validate_course_pack(m5, None, check_assets=False)

    # 变异 6：等式天平方程系数制造非整数解
    m6 = copy.deepcopy(base_pack)
    m6["weeks"][4]["lessons"][2]["args"]["rounds"][0]["rc"] = 15
    with pytest.raises(ValidationFailure, match="not integer"):
        validate_course_pack(m6, None, check_assets=False)

    # 变异 7：JSON Schema 拦截非法 mode
    m7 = copy.deepcopy(base_pack)
    m7["weeks"][0]["lessons"][0]["args"]["mode"] = "illegal_lab_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m7, None, check_assets=False)


def test_math_lab_g35_equation_tilt_reset_no_full_redraw_race():
    """目标 #1039 契约守卫：等式天平非法操作 420ms 复平回调不得触发全量 redrawEq(0) 销毁按钮 DOM，须管理 tiltTimer 并仅原地更新天平角度。"""
    src = (ROOT / "templates_src" / "math_lab_g35.src.html").read_text("utf-8")
    assert "clearTiltTimer" in src, "renderEquationBalance 必须定义并调用 clearTiltTimer 取消过期天平复平定时器"
    assert "updateBalanceTilt" in src, "420ms 天平复平必须仅原地更新天平 SVG 角度而不销毁重建 numBar"
    assert "data-eq-beam=\"1\"" in src, "天平横梁 SVG <g> 必须带 data-eq-beam=\"1\" 供原地旋转复平"
    assert "Kit.later(function () { redrawEq(0); }, 420)" not in src, (
        "禁止使用未取消的 Kit.later(() => redrawEq(0), 420) 在后台销毁重建按钮 DOM"
    )
