"""目标 #854 后端专项测试：data_chart_lab 统计图、概率转盘与组合博弈工坊模板、Schema、4 大确定性数学验算器（含天平三分法 3^k>=N 精确边界与容斥/概率验算）、28 关 Meta/覆盖度（数学 50/50 = 100%）、路由、system_prompt<=4000 与发布权限守卫、安全与反向变异。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore, _merge_week_modules
from backend.app.data_chart_lab_solver import (
    VALID_MODES,
    is_valid_optimal_split,
    min_weighings_for_coins,
    optimal_ternary_split,
    solve_balance_game,
    solve_chart_average,
    solve_prob_spinner,
    solve_venn_combo,
)
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack
from tools.build_site_zip import build_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-854"}
MAX_SYSTEM_PROMPT_CHARS = 4000


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids854.db",
        ai_provider="director",
        secret="sec-854",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_data_chart_lab_registered_built_and_schema_valid():
    """data_chart_lab 已注册、源构建一致、零外链/零内联事件安全合规，且 4 模式示例全部通过 Schema 校验。"""
    assert "data_chart_lab" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "data_chart_lab" in schemas

    tpl_file = ROOT / "templates" / "data_chart_lab.html"
    src_file = ROOT / "templates_src" / "data_chart_lab.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "data_chart_lab" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"data_chart_lab.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"data_chart_lab.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "data_chart_lab.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["data_chart_lab"])
        modes.add(ex["args"]["mode"])
    assert modes == set(VALID_MODES)


def test_ternary_weighing_exact_integer_boundaries():
    """天平三分法最少称量次数（纯整数 3^k >= N 杜绝 log(27,3) 浮点陷阱）与最优三分分组全范围验算。"""
    expected = {1: 0, 2: 1, 3: 1, 4: 2, 8: 2, 9: 2, 10: 3, 27: 3, 28: 4, 81: 4, 82: 5}
    for n, k in expected.items():
        assert min_weighings_for_coins(n) == k, (n, k)

    for n in range(2, 82):
        left, right, out = optimal_ternary_split(n)
        assert is_valid_optimal_split(n, left, right, out), f"invalid split for n={n}: {(left, right, out)}"

    with pytest.raises(ValueError, match="positive integer"):
        min_weighings_for_coins(0)


def test_deterministic_data_chart_solvers_positive_and_negative():
    """4 大统计/概率/组合/博弈确定性验算器：正向精确解校验 + 非法/矛盾/无解参数严格抛错。"""
    # 1. chart_average
    assert solve_chart_average({
        "subtype": "tally_bar", "ask": "max_label",
        "items": [{"label": "草莓", "count": 9}, {"label": "苹果", "count": 4}],
    })[0] == "草莓"
    assert solve_chart_average({
        "subtype": "tally_bar", "ask": "diff_pair", "target_a": "小狗", "target_b": "仓鼠",
        "items": [{"label": "小狗", "count": 12}, {"label": "仓鼠", "count": 5}],
    })[0] == "7"
    assert solve_chart_average({
        "subtype": "average_level", "ask": "average",
        "items": [{"label": "A", "value": 3}, {"label": "B", "value": 7}, {"label": "C", "value": 5}, {"label": "D", "value": 9}],
    })[0] == "6"
    assert solve_chart_average({
        "subtype": "average_level", "ask": "move_count",
        "items": [{"label": "A", "value": 11}, {"label": "B", "value": 5}, {"label": "C", "value": 8}],
    })[0] == "3"
    assert solve_chart_average({
        "subtype": "grouped_bar", "ask": "series1_avg",
        "series_names": ["一班", "二班"],
        "categories": [{"label": "三月", "v1": 30, "v2": 20}, {"label": "四月", "v1": 40, "v2": 30}],
    })[0] == "35"
    assert solve_chart_average({
        "subtype": "line_trend", "ask": "max_rise_interval",
        "points": [{"label": "周一", "value": 16}, {"label": "周二", "value": 18}, {"label": "周三", "value": 25}],
    })[0] == "周二→周三"
    with pytest.raises(ValueError, match="not divisible"):
        solve_chart_average({
            "subtype": "average_level", "ask": "average",
            "items": [{"label": "A", "value": 3}, {"label": "B", "value": 4}],
        })
    with pytest.raises(ValueError, match="has tie"):
        solve_chart_average({
            "subtype": "tally_bar", "ask": "max_label",
            "items": [{"label": "A", "count": 5}, {"label": "B", "count": 5}],
        })

    # 2. prob_spinner
    assert solve_prob_spinner({"subtype": "certainty_bag", "ask": "certainty", "total_balls": 6, "target_count": 6})[0] == "一定"
    assert solve_prob_spinner({"subtype": "certainty_bag", "ask": "certainty", "total_balls": 6, "target_count": 0})[0] == "不可能"
    assert solve_prob_spinner({"subtype": "certainty_bag", "ask": "certainty", "total_balls": 6, "target_count": 2})[0] == "可能"
    assert solve_prob_spinner({"subtype": "spinner_paint", "ask": "prob_fraction", "sectors": 12, "target_count": 9})[0] == "3/4"
    assert solve_prob_spinner({"subtype": "fair_game", "ask": "fairness", "total_sectors": 8, "player_a_count": 4, "player_b_count": 4})[0] == "公平"
    assert solve_prob_spinner({"subtype": "fair_game", "ask": "fairness", "total_sectors": 8, "player_a_count": 5, "player_b_count": 3})[0] == "不公平，甲更容易赢"
    with pytest.raises(ValueError, match="invalid counts"):
        solve_prob_spinner({"subtype": "fair_game", "ask": "fairness", "total_sectors": 6, "player_a_count": 4, "player_b_count": 4})

    # 3. venn_combo
    assert solve_venn_combo({
        "subtype": "venn_place", "ask": "union",
        "stickers": [
            {"id": "1", "region": "only_a"},
            {"id": "2", "region": "both"},
            {"id": "3", "region": "only_b"},
            {"id": "4", "region": "outside"},
        ],
    })[0] == "3"
    assert solve_venn_combo({
        "subtype": "venn_formula", "ask": "union",
        "set_a": 26, "set_b": 22, "intersection": 8, "outside": 0,
    })[0] == "40"
    assert solve_venn_combo({
        "subtype": "combo_tree", "op": "mul",
        "groups": [{"label": "A", "items": ["1", "2", "3"]}, {"label": "B", "items": ["a", "b"]}],
    })[0] == "6"
    assert solve_venn_combo({
        "subtype": "combo_tree", "op": "add",
        "groups": [{"label": "A", "items": ["1", "2", "3"]}, {"label": "B", "items": ["a", "b"]}],
    })[0] == "5"
    with pytest.raises(ValueError, match="intersection="):
        solve_venn_combo({"subtype": "venn_formula", "ask": "union", "set_a": 10, "set_b": 8, "intersection": 9})

    # 4. balance_game
    assert solve_balance_game({"subtype": "find_fake_coin", "ask": "min_weighings", "total_coins": 27, "fake_weight": "lighter"})[0] == "3次"
    assert solve_balance_game({"subtype": "find_fake_coin", "ask": "locate_fake", "total_coins": 9, "fake_weight": "lighter", "fake_index": 7})[0] == "7号"
    assert solve_balance_game({"subtype": "find_fake_coin", "ask": "first_split", "total_coins": 8, "fake_weight": "lighter"})[0] == "3, 3, 2"
    assert solve_balance_game({"subtype": "pigeonhole", "model": "at_least_in_drawer", "items": 10, "drawers": 3})[0] == "4"
    assert solve_balance_game({"subtype": "pigeonhole", "model": "worst_case_draw", "colors": 4, "target_same": 3})[0] == "9"
    assert solve_balance_game({"subtype": "nim_take", "ask": "first_move", "total_stones": 10, "max_take": 2})[0] == "1颗"
    assert solve_balance_game({"subtype": "nim_take", "ask": "winner", "total_stones": 12, "max_take": 3})[0] == "后手必胜"
    with pytest.raises(ValueError, match="total %"):
        solve_balance_game({"subtype": "nim_take", "ask": "first_move", "total_stones": 12, "max_take": 3})


def test_data_chart_lab_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/data_chart_lab.json 通过完整校验、周号 109–112 独立不撞号、数学 KP 达 50/50 (100%)、支持懒加载且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 404，路径穿越 404
    assert client.get("/courses/island/weeks/data_chart_lab.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 独立周号 109–112 + 全包完整校验
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    dcl_file = island_dir / "weeks" / "data_chart_lab.json"
    dcl_raw = json.loads(dcl_file.read_text("utf-8"))
    assert [w["week"] for w in dcl_raw["weeks"]] == [109, 110, 111, 112]

    merged = _merge_week_modules(island_dir, base, sorted((island_dir / "weeks").glob("*.json")))
    all_weeks = [w["week"] for w in merged["weeks"]]
    assert len(all_weeks) == len(set(all_weeks)), f"duplicate week numbers detected: {all_weeks}"

    dcl_only_pack = {**base, "weeks": dcl_raw["weeks"]}
    summary = validate_course_pack(dcl_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 4
    assert summary["lessons"] == 28
    assert summary["templates"] == {"data_chart_lab": 28}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），28 关全含合法 Meta
    cat = client.get("/api/courses/island/catalog").json()
    dcl_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "data_chart_lab"]
    assert len(dcl_lessons) == 28

    modes_seen = set()
    stages_seen = set()
    total_rounds = 0
    for les in dcl_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "math"
        assert len(meta["knowledge_points"]) >= 1
        assert meta["difficulty"] in ("L3", "L4", "L5")
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        modes_seen.add(args["mode"])
        total_rounds += len(args["rounds"])

    assert modes_seen == set(VALID_MODES)
    assert total_rounds == 84
    assert {"grade2_down", "grade4_down", "grade5_up", "grade5_down"} <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 831（既有 803 + 新增 28），数学 KP 达成 50/50 (100.0%)
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 831
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]
    math_cov = [c for c in cov["by_category"] if c["category"] == "math"][0]
    assert math_cov["covered"] == 50 and math_cov["total"] == 50

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/data_chart_lab.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/data_chart_lab.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_data_chart_lab(tmp_path: Path):
    """语音与导航接口按统计/概率/韦恩图/找次品关键词精准命中 data_chart_lab，且不破坏既有模板路由。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "数据小星"}, headers=ALICE).json()["id"]

    for q in (
        "我想玩复式条形图和移多补少平均数",
        "打开幸运概率转盘和摸球试验",
        "练习双圈韦恩图容斥原理和搭配树",
        "玩天平三分法找次品",
        "玩抽屉原理和报数取石子博弈",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "data_chart_lab", (q, r.json())

    # 不破坏既有模板路由
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩透明量角器量角"}, headers=ALICE).json()["command"]["template"] == "geometry_sandbox"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "用等式代数天平解方程"}, headers=ALICE).json()["command"]["template"] == "math_lab_g35"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩鸡兔同笼"}, headers=ALICE).json()["command"]["template"] == "word_problem_atelier"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩阅读策略预测小侦探"}, headers=ALICE).json()["command"]["template"] == "reading_detective"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩拨钟表看时间"}, headers=ALICE).json()["command"]["template"] == "life_math_studio"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去玩概率转盘和天平找次品"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "data_chart_lab"


def test_site_manifest_system_prompt_within_4000_and_release_zip_guard(tmp_path: Path):
    """三处 system_prompt 严格一致、纳入 data_chart_lab 引导且 <= 4000 字符；打包 zip 通过 verify_site_release 守卫。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "data_chart_lab" in text, f"{label} 缺少 data_chart_lab 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )

    assert manifest["permissions"] == ["microphone", "voice:call", "site_agent:task", "site_agent:control"]
    assert len(manifest["platform_scopes"]) == 4

    zip_out = tmp_path / "site-854.zip"
    m = build_manifest(
        image="ghcr.io/acmol/kids-island-backend:deadbeef00000000000000000000000000000854",
        mode="full",
        safe_api_only=True,
    )
    write_zip(m, zip_out)
    rep = verify_zip_bundle(zip_out)
    assert rep["ok"] is True, rep


def test_negative_mutations_rejected_by_data_chart_validator_and_schema():
    """8 种反向变异验证：平均数算错、不可整除平均数、概率未约分、交集大于单圈、容斥算错、搭配树算错、找次品次数算错、非法 mode 必须全部拒绝。"""
    dcl_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "data_chart_lab.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-854",
        "title": "统计概率博弈工坊变异测试包",
        "domains": [{"id": "math", "name": "数学"}],
        "weeks": copy.deepcopy(dcl_weeks),
    }

    # 变异 1：平均数标答算错
    m1 = copy.deepcopy(base_pack)
    m1["weeks"][0]["lessons"][2]["args"]["rounds"][0]["answer"] = "7"
    with pytest.raises(ValidationFailure, match="expected '6'"):
        validate_course_pack(m1, None, check_assets=False)

    # 变异 2：移多补少柱高总和无法整除（无法用整块拉平）
    m2 = copy.deepcopy(base_pack)
    m2["weeks"][0]["lessons"][2]["args"]["rounds"][0]["items"][0]["value"] = 4
    with pytest.raises(ValidationFailure, match="not divisible"):
        validate_course_pack(m2, None, check_assets=False)

    # 变异 3：概率转盘标答未约成最简分数（2/8 而非 1/4）
    m3 = copy.deepcopy(base_pack)
    m3["weeks"][1]["lessons"][2]["args"]["rounds"][1]["answer"] = "2/8"
    with pytest.raises(ValidationFailure, match="expected '1/4'"):
        validate_course_pack(m3, None, check_assets=False)

    # 变异 4：韦恩图交集大于某单圈人数（容斥逻辑矛盾）
    m4 = copy.deepcopy(base_pack)
    m4["weeks"][2]["lessons"][2]["args"]["rounds"][0]["intersection"] = 30
    with pytest.raises(ValidationFailure, match="intersection=30 > min"):
        validate_course_pack(m4, None, check_assets=False)

    # 变异 5：韦恩图容斥并集忘记减重叠（26+22=48）
    m5 = copy.deepcopy(base_pack)
    m5["weeks"][2]["lessons"][2]["args"]["rounds"][0]["answer"] = "48"
    with pytest.raises(ValidationFailure, match="expected '40'"):
        validate_course_pack(m5, None, check_assets=False)

    # 变异 6：搭配计数树误把乘法原理当加法（3+4=7）
    m6 = copy.deepcopy(base_pack)
    m6["weeks"][2]["lessons"][4]["args"]["rounds"][0]["answer"] = "7"
    with pytest.raises(ValidationFailure, match="expected '12'"):
        validate_course_pack(m6, None, check_assets=False)

    # 变异 7：27 枚金币三分法找次品标答误填 4次
    m7 = copy.deepcopy(base_pack)
    m7["weeks"][3]["lessons"][2]["args"]["rounds"][0]["answer"] = "4次"
    with pytest.raises(ValidationFailure, match="expected '3次'"):
        validate_course_pack(m7, None, check_assets=False)

    # 变异 8：JSON Schema 拦截非法 mode
    m8 = copy.deepcopy(base_pack)
    m8["weeks"][0]["lessons"][0]["args"]["mode"] = "illegal_chart_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m8, None, check_assets=False)
