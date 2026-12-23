"""目标 #802 后端专项测试：word_problem_atelier 数学逻辑思维游乐场模板、Schema、6 种确定性验算器、24 关 Meta/覆盖度、导航路由、system_prompt<=4000 守卫、安全与反向变异。"""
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
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from backend.app.word_problem_solver import (
    VALID_MODES,
    solve_balance_sub,
    solve_bar_model,
    solve_chicken_rabbit,
    solve_motion_timeline,
    solve_queue_line,
    solve_tree_interval,
)
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-802"}
MAX_SYSTEM_PROMPT_CHARS = 4000


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids802.db",
        ai_provider="director",
        secret="sec-802",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_word_problem_atelier_registered_built_and_schema_valid():
    """word_problem_atelier 已注册、源构建一致、零外链/零内联事件安全合规，且 6 模式示例全部通过 Schema 校验。"""
    assert "word_problem_atelier" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "word_problem_atelier" in schemas

    tpl_file = ROOT / "templates" / "word_problem_atelier.html"
    src_file = ROOT / "templates_src" / "word_problem_atelier.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "word-problem-atelier" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"word_problem_atelier.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"word_problem_atelier.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "word_problem_atelier.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["word_problem_atelier"])
        modes.add(ex["args"]["mode"])
    assert modes == set(VALID_MODES)


def test_deterministic_math_solvers_positive_and_negative():
    """6 种物理建模确定性数学验算器：正向唯一解校验 + 非法/无解参数严格抛出异常。"""
    # 1. queue_line
    assert solve_queue_line({"subtype": "total_by_front_back", "front": 3, "back": 4})[0] == 8
    assert solve_queue_line({"subtype": "total_by_ranks", "from_front": 5, "from_back": 6})[0] == 10
    assert solve_queue_line({"subtype": "between_two", "pos_a": 3, "pos_b": 10, "total": 12})[0] == 6
    with pytest.raises(ValueError, match="no person between"):
        solve_queue_line({"subtype": "between_two", "pos_a": 4, "pos_b": 5, "total": 10})

    # 2. balance_sub
    assert solve_balance_sub({"subtype": "direct_scale", "left_count": 2, "right_count": 6, "query_count": 3})[0] == 9
    assert solve_balance_sub({"subtype": "chain_scale", "a_to_b": 2, "b_to_c": 3, "query_a": 2})[0] == 12
    assert solve_balance_sub({"subtype": "sum_diff_scale", "sum_ab": 20, "ratio": 3, "query_target": "A"})[0] == 15
    with pytest.raises(ValueError, match="not divisible"):
        solve_balance_sub({"subtype": "direct_scale", "left_count": 2, "right_count": 5, "query_count": 3})

    # 3. bar_model
    assert solve_bar_model({"subtype": "sum_diff", "total": 30, "diff": 6, "query_target": "large"})[0] == 18
    assert solve_bar_model({"subtype": "sum_mult", "total": 53, "mult": 3, "extra": 5, "query_target": "small"})[0] == 12
    assert solve_bar_model({"subtype": "diff_mult", "diff": 34, "mult": 3, "extra": 4, "query_target": "small"})[0] == 15
    with pytest.raises(ValueError, match="unsolvable"):
        solve_bar_model({"subtype": "sum_diff", "total": 31, "diff": 6, "query_target": "small"})

    # 4. chicken_rabbit
    assert solve_chicken_rabbit({"heads": 8, "legs": 22, "small_legs": 2, "big_legs": 4, "query_target": "big"})[0] == 3
    assert solve_chicken_rabbit({"heads": 10, "legs": 46, "small_legs": 4, "big_legs": 6, "query_target": "small"})[0] == 7
    with pytest.raises(ValueError, match="unsolvable"):
        solve_chicken_rabbit({"heads": 8, "legs": 23, "small_legs": 2, "big_legs": 4, "query_target": "big"})

    # 5. motion_timeline
    assert solve_motion_timeline({"subtype": "meeting", "distance": 450, "speed_a": 40, "speed_b": 50, "ask": "time"})[0] == 5
    assert solve_motion_timeline({"subtype": "chasing", "distance": 180, "speed_a": 50, "speed_b": 80, "ask": "dist_b"})[0] == 480
    assert solve_motion_timeline({"subtype": "bridge_train", "train_len": 120, "bridge_len": 360, "speed_a": 30, "ask": "time"})[0] == 16
    with pytest.raises(ValueError, match="speed_b > speed_a"):
        solve_motion_timeline({"subtype": "chasing", "distance": 100, "speed_a": 60, "speed_b": 50, "ask": "time"})

    # 6. tree_interval
    assert solve_tree_interval({"subtype": "both_ends", "road_len": 40, "gap": 5, "sides": 2, "ask": "trees"})[0] == 18
    assert solve_tree_interval({"subtype": "one_end", "road_len": 36, "gap": 6, "sides": 1, "ask": "trees"})[0] == 6
    assert solve_tree_interval({"subtype": "no_ends", "road_len": 35, "gap": 5, "sides": 1, "ask": "trees"})[0] == 6
    assert solve_tree_interval({"subtype": "closed_ring", "road_len": 48, "gap": 6, "sides": 1, "ask": "trees"})[0] == 8
    with pytest.raises(ValueError, match="not divisible"):
        solve_tree_interval({"subtype": "both_ends", "road_len": 42, "gap": 5, "sides": 1, "ask": "trees"})


def test_word_problem_atelier_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/word_problem_atelier.json 通过完整校验、覆盖 K56–G5 6 个 math_logic 模块与 6 种教具、支持懒加载且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 404，路径穿越 404
    assert client.get("/courses/island/weeks/word_problem_atelier.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验器（Schema + 数学确定性验算器 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    wpa_file = island_dir / "weeks" / "word_problem_atelier.json"
    wpa_raw = json.loads(wpa_file.read_text("utf-8"))

    merged = _merge_week_modules(island_dir, base, [wpa_file])
    assert len(merged["weeks"]) >= 8

    wpa_only_pack = {**base, "weeks": wpa_raw["weeks"]}
    summary = validate_course_pack(wpa_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 6
    assert summary["lessons"] == 24
    assert summary["templates"] == {"word_problem_atelier": 24}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），24 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    wpa_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "word_problem_atelier"]
    assert len(wpa_lessons) == 24

    modes_seen = set()
    stages_seen = set()
    total_rounds = 0
    for les in wpa_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "math"
        assert len(meta["knowledge_points"]) >= 2
        assert meta["difficulty"] in ("L2", "L3", "L4", "L5")
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        modes_seen.add(args["mode"])
        total_rounds += len(args["rounds"])

    assert modes_seen == set(VALID_MODES)
    assert total_rounds == 72
    assert {
        "preschool_5_6",
        "grade1_up", "grade1_down",
        "grade2_up", "grade2_down",
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 699（保留既有 675 关 + 新增 24 关），G-P1-03 6 个 math_logic 模块全部覆盖
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 699
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]

    kp_to_module = {kp.id: kp.module_id for kp in kcat.knowledge_points}
    covered_modules = set()
    for les in wpa_lessons:
        for kp_id in les["meta"]["knowledge_points"]:
            if kp_id in kp_to_module:
                covered_modules.add(kp_to_module[kp_id])
    assert {
        "k56.math.bond10_ops10_shapes3d",
        "g1.math.clock_money_logic",
        "g2.math.measure_geometry_logic",
        "g3.math.area_word_problems_g3",
        "g4.math.modeling_trip_counting",
        "g5.math.olympiad_prob_coding",
    } <= covered_modules

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/word_problem_atelier.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/word_problem_atelier.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_word_problem_atelier(tmp_path: Path):
    """语音与导航接口按“排队问题/等量代换/线段图/鸡兔同笼/相遇追及/植树”精准命中 word_problem_atelier，且不破坏既有模板。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "思源"}, headers=ALICE).json()["id"]

    for q in (
        "我想玩排队问题",
        "打开天平等量代换",
        "去画和倍动态线段图",
        "挑战鸡兔同笼抬脚动画",
        "玩双车相遇和追及行程问题",
        "去玩植树问题小公园",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "word_problem_atelier", (q, r.json())

    # 不破坏既有 pattern_strip / life_math_studio / idiom_vocab_arena 路由
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩找规律"}, headers=ALICE).json()["command"]["template"] == "pattern_strip"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "拨钟表看时间"}, headers=ALICE).json()["command"]["template"] == "life_math_studio"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "音序查字典"}, headers=ALICE).json()["command"]["template"] == "idiom_vocab_arena"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去玩鸡兔同笼和线段图"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "word_problem_atelier"


def test_site_manifest_and_system_prompt_include_word_problem_atelier_and_within_4000_chars():
    """三处 system_prompt 严格一致、纳入 word_problem_atelier 引导且全部 <= 4000 字符。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "word_problem_atelier" in text, f"{label} 缺少 word_problem_atelier 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )


def test_negative_mutations_rejected_by_math_validator_and_schema():
    """6 种物理建模反向变异验证：篡改标答、制造无解条件、破坏公式一致或非法 mode 必须全部拒绝。"""
    wpa_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "word_problem_atelier.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-802",
        "title": "数学逻辑游乐场变异测试包",
        "domains": [{"id": "math", "name": "数学"}],
        "weeks": copy.deepcopy(wpa_weeks),
    }

    # 变异 1：排队问题漏算自己（answer 改错）
    m_q = copy.deepcopy(base_pack)
    m_q["weeks"][0]["lessons"][0]["args"]["rounds"][0]["answer"] = 5
    with pytest.raises(ValidationFailure, match="answer=5 != mathematically computed 6"):
        validate_course_pack(m_q, None, check_assets=False)

    # 变异 2：天平等量代换不可整除无解
    m_b = copy.deepcopy(base_pack)
    m_b["weeks"][0]["lessons"][3]["args"]["rounds"][1]["right_count"] = 5
    with pytest.raises(ValidationFailure, match="direct_scale not divisible"):
        validate_course_pack(m_b, None, check_assets=False)

    # 变异 3：动态线段图和差奇偶矛盾无整数解
    m_bar = copy.deepcopy(base_pack)
    m_bar["weeks"][2]["lessons"][2]["args"]["rounds"][0]["total"] = 29
    with pytest.raises(ValidationFailure, match="sum_diff unsolvable"):
        validate_course_pack(m_bar, None, check_assets=False)

    # 变异 4：鸡兔同笼脚数奇偶矛盾无解
    m_cr = copy.deepcopy(base_pack)
    m_cr["weeks"][3]["lessons"][3]["args"]["rounds"][0]["legs"] = 17
    with pytest.raises(ValidationFailure, match="chicken_rabbit unsolvable"):
        validate_course_pack(m_cr, None, check_assets=False)

    # 变异 5：双车追及快车比慢车慢无解
    m_mt = copy.deepcopy(base_pack)
    m_mt["weeks"][4]["lessons"][3]["args"]["rounds"][0]["speed_b"] = 15
    with pytest.raises(ValidationFailure, match="chasing requires speed_b > speed_a"):
        validate_course_pack(m_mt, None, check_assets=False)

    # 变异 6：植树间隔路长不能被间距整除
    m_tr = copy.deepcopy(base_pack)
    m_tr["weeks"][3]["lessons"][1]["args"]["rounds"][0]["road_len"] = 41
    with pytest.raises(ValidationFailure, match="not divisible by gap"):
        validate_course_pack(m_tr, None, check_assets=False)

    # 变异 7：JSON Schema 拦截非法 mode
    m_sc = copy.deepcopy(base_pack)
    m_sc["weeks"][0]["lessons"][0]["args"]["mode"] = "illegal_math_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m_sc, None, check_assets=False)
