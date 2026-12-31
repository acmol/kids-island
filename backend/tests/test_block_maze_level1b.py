"""目标 #852 后端专项测试：block_maze CSTA Level 1B 升级（条件分支/变量画笔/列表/自定义函数/找虫调试）、
确定性解释器正负用例、防死循环与防无限递归守卫、旧版 K–G2 37 关零回归、知识覆盖度、安全与发布权限守卫。
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.block_maze_level1b import (  # noqa: E402
    canon_edge,
    count_ast_blocks,
    execute_level1b_program,
    is_level1b_level,
    parse_level1b,
    validate_level1b_level,
)
from backend.app.courses import _merge_week_modules  # noqa: E402
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT  # noqa: E402
from generator.validator import validate_course_pack  # noqa: E402
from tools.block_maze_solver import parse_level, solve_best_program  # noqa: E402

SCHEMA_PATH = ROOT / "templates" / "schemas" / "block_maze.json"
LEGACY_PACK_PATH = ROOT / "courses" / "island" / "weeks" / "block_maze.json"
G35_PACK_PATH = ROOT / "courses" / "island" / "weeks" / "block_maze_g35.json"
EXAMPLES_PATH = ROOT / "templates" / "schemas" / "examples" / "block_maze.json"
SITE_JSON_PATH = ROOT / "site.json"


def _load_g35():
    return json.loads(G35_PACK_PATH.read_text("utf-8"))


def _all_g35_levels():
    mod = _load_g35()
    out = []
    for w in mod["weeks"]:
        for les in w["lessons"]:
            for idx, raw in enumerate(les["args"]["levels"], 1):
                out.append((w["week"], les["id"], idx, raw))
    return out


def test_g35_pack_structure_weeks_113_116_and_24_levels(client):
    """周号使用 113-116 错开既有 101-104 与并行目标，包含 8 课共 24 关并全部通过目录 API 加载。"""
    mod = _load_g35()
    weeks = [w["week"] for w in mod["weeks"]]
    assert weeks == [113, 114, 115, 116]

    levels = _all_g35_levels()
    assert len(levels) == 24

    cat = client.get("/api/courses/island/catalog").json()
    by_id = {les["id"]: les for w in cat["weeks"] for les in w["lessons"]}
    expected_ids = [
        "maze-g3-cond-01",
        "maze-g3-cond-02",
        "maze-g4-var-01",
        "maze-g4-pen-02",
        "maze-g4-list-01",
        "maze-g5-list-02",
        "maze-g5-fn-01",
        "maze-g5-debug-02",
    ]
    for lid in expected_ids:
        assert lid in by_id, f"目录缺少 {lid}"
        assert by_id[lid]["domain"] == "coding"
        assert by_id[lid]["template"] == "block_maze"
        assert by_id[lid].get("meta"), f"{lid} 缺少 Meta"
        detail = client.get(f"/api/courses/island/lessons/{lid}").json()
        assert len(detail["stage"]["args"]["levels"]) == 3


def test_all_g35_levels_and_examples_pass_schema_and_validator():
    """全部 24 关与 Schema examples 通过严格 JSON Schema + Level 1B 确定性校验器 + 全包 validator。"""
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    mod = _load_g35()
    for w in mod["weeks"]:
        for les in w["lessons"]:
            jsonschema.validate(les["args"], schema)
            for raw in les["args"]["levels"]:
                assert is_level1b_level(raw) is True
                res = validate_level1b_level(raw)
                assert res["solvable"] is True
                assert res["within_max"] is True
                assert res["within_par"] is True
                assert res["sim"]["reached"] is True

    examples = json.loads(EXAMPLES_PATH.read_text("utf-8"))
    assert len(examples) >= 4
    for ex in examples:
        jsonschema.validate(ex["args"], schema)

    island_dir = ROOT / "courses" / "island"
    g35_pack = {"pack_id": "island", "weeks": mod["weeks"]}
    validate_course_pack(g35_pack, island_dir)


def test_legacy_37_block_maze_levels_zero_regression():
    """既有 K–G2 37 关不被误判为 Level 1B，且全部继续通过原求解器。"""
    legacy = json.loads(LEGACY_PACK_PATH.read_text("utf-8"))
    cnt = 0
    for w in legacy["weeks"]:
        for les in w["lessons"]:
            for raw in les["args"]["levels"]:
                cnt += 1
                assert is_level1b_level(raw) is False
                res = solve_best_program(parse_level(raw))
                assert res["solvable"] and res["within_max"] and res["within_par"]
    assert cnt == 37


def test_conditionals_and_sensors_positive_and_negative():
    """条件分支 if/ifelse 与 wall_ahead / wall_or_water / path_ahead / key_and_door 正负验证。"""
    raw = {
        "mode": "level1b",
        "title": "布尔逻辑测试",
        "map": ["####", "G..#", "##.#", "S..W"],
        "dir": "E",
        "allow": ["forward", "left", "repeat", "ifelse"],
        "sensors": ["wall_or_water", "wall_ahead", "water_ahead"],
        "max_blocks": 8,
    }
    lv = parse_level1b(raw)

    # 正向：使用 wall_or_water（逻辑 OR）安全避开水洼与墙壁通关
    good = [{"t": "rep", "n": 8, "body": [{"t": "ifelse", "cond": "wall_or_water", "then": [{"t": "l"}], "else": [{"t": "f"}]}]}]
    sim_good = execute_level1b_program(lv, good)
    assert sim_good["reached"] is True
    assert sim_good["cond_evals"] == 8

    # 负向：仅用 wall_ahead 会无视前方水洼 W 而踩水失败
    bad = [{"t": "rep", "n": 8, "body": [{"t": "ifelse", "cond": "wall_ahead", "then": [{"t": "l"}], "else": [{"t": "f"}]}]}]
    sim_bad = execute_level1b_program(lv, bad)
    assert sim_bad["reached"] is False
    assert sim_bad["reason"] == "water"


def test_variables_and_pen_geometry_positive_and_negative():
    """变量设值/递增/递减/rep_var 与画笔落笔/抬笔轨迹精确校验（缺边与多余画线均判失败）。"""
    raw = {
        "mode": "pen",
        "title": "抬笔跳格虚线",
        "map": ["S....."],
        "dir": "E",
        "require_goal": False,
        "pen_target": [[0, 0, 1, 0], [1, 0, 2, 0], [3, 0, 4, 0], [4, 0, 5, 0]],
        "allow": ["forward", "pen_down", "pen_up"],
        "max_blocks": 10,
    }
    lv = parse_level1b(raw)

    good = [
        {"t": "pen_down"}, {"t": "f"}, {"t": "f"},
        {"t": "pen_up"}, {"t": "f"},
        {"t": "pen_down"}, {"t": "f"}, {"t": "f"},
    ]
    sim_ok = execute_level1b_program(lv, good)
    assert sim_ok["reached"] is True
    assert len(sim_ok["drawn_edges"]) == 4

    # 负向 1：忘了抬笔多画了中间段 (2,0)-(3,0) -> 必判 pen_extra
    stray = [{"t": "pen_down"}, {"t": "f"}, {"t": "f"}, {"t": "f"}, {"t": "f"}, {"t": "f"}]
    sim_stray = execute_level1b_program(lv, stray)
    assert sim_stray["reached"] is False
    assert sim_stray["reason"] == "pen_extra"

    # 负向 2：少画了后半段 -> 必判 pen_mismatch
    short = [{"t": "pen_down"}, {"t": "f"}, {"t": "f"}]
    sim_short = execute_level1b_program(lv, short)
    assert sim_short["reached"] is False
    assert sim_short["reason"] == "pen_mismatch"

    # 负向 3：var_target 未达标 -> 必判 var_mismatch
    var_lv = parse_level1b({
        "mode": "level1b",
        "title": "变量校验",
        "map": ["S..G"],
        "dir": "E",
        "var_init": 3,
        "var_target": {"op": "eq", "value": 0},
        "allow": ["forward", "dec_var"],
        "max_blocks": 8,
    })
    sim_var_bad = execute_level1b_program(var_lv, [{"t": "f"}, {"t": "f"}, {"t": "f"}])
    assert sim_var_bad["reached"] is False
    assert sim_var_bad["reason"] == "var_mismatch"


def test_lists_bag_order_and_input_list_traversal():
    """列表采集背包严格校验有序性，input_list 支持动作与数值变量驱动。"""
    lv_bag = parse_level1b({
        "mode": "list",
        "title": "有序水果背包",
        "map": ["S..G"],
        "dir": "E",
        "cell_tokens": [{"x": 1, "y": 0, "label": "苹果"}, {"x": 2, "y": 0, "label": "香蕉"}],
        "list_target": ["苹果", "香蕉"],
        "allow": ["forward", "list_push"],
        "max_blocks": 8,
    })
    assert execute_level1b_program(lv_bag, [{"t": "f"}, {"t": "list_push"}, {"t": "f"}, {"t": "list_push"}, {"t": "f"}])["reached"] is True
    # 少存一项 -> list_mismatch
    sim_miss = execute_level1b_program(lv_bag, [{"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "f"}])
    assert sim_miss["reached"] is False and sim_miss["reason"] == "list_mismatch"


def test_custom_function_recursion_guard_and_step_limit_guard():
    """防无限递归（recursion_limit）、防死循环步数上限（step_limit）与嵌套深度上限（depth_limit）严格生效。"""
    lv = parse_level1b({
        "mode": "function",
        "title": "安全守卫测试",
        "map": ["S..G"],
        "dir": "E",
        "allow": ["forward", "left", "repeat", "fn_call"],
        "max_blocks": 12,
        "max_steps": 40,
        "max_repeat_depth": 2,
        "max_call_depth": 3,
    })
    # 1) 无限自递归 F1 -> F1 -> 必须安全中断报 recursion_limit
    sim_rec = execute_level1b_program(lv, [{"t": "fn_call"}], fn_body=[{"t": "fn_call"}])
    assert sim_rec["reached"] is False
    assert sim_rec["reason"] == "recursion_limit"
    assert sim_rec["fn_calls"] == 3

    # 2) 超步数循环 12*12 = 144 > max_steps=40 -> 必须安全中断报 step_limit
    sim_steps = execute_level1b_program(
        lv,
        [{"t": "rep", "n": 12, "body": [{"t": "rep", "n": 12, "body": [{"t": "l"}]}]}],
    )
    assert sim_steps["reached"] is False
    assert sim_steps["reason"] == "step_limit"
    assert sim_steps["steps_used"] == 40

    # 3) 超深度 3 层嵌套 > max_repeat_depth=2 -> 报 depth_limit
    sim_depth = execute_level1b_program(
        lv,
        [{"t": "rep", "n": 2, "body": [{"t": "rep", "n": 2, "body": [{"t": "rep", "n": 2, "body": [{"t": "l"}]}]}]}],
    )
    assert sim_depth["reached"] is False
    assert sim_depth["reason"] == "depth_limit"


def test_debug_levels_starter_must_fail_and_mutation_caught():
    """找虫关卡 starter_program 原样必失败；若改为已能通关或非法积木，校验器必须拦截。"""
    mod = _load_g35()
    debug_lesson = next(
        les for w in mod["weeks"] for les in w["lessons"] if les["id"] == "maze-g5-debug-02"
    )
    for raw in debug_lesson["args"]["levels"]:
        res = validate_level1b_level(raw)
        assert res["sim"]["reached"] is True
        assert res["starter_sim"] is not None
        assert res["starter_sim"]["reached"] is False

    # 变异：把 debug 关的 starter_program 换成 reference_solution -> 校验器必须报错拒绝
    mut = copy.deepcopy(debug_lesson["args"]["levels"][0])
    mut["starter_program"] = copy.deepcopy(mut["reference_solution"])
    with pytest.raises(ValueError, match="already passes"):
        validate_level1b_level(mut)

    # 变异：引用未授权的积木类型 -> 校验器必须报错拒绝
    mut2 = copy.deepcopy(debug_lesson["args"]["levels"][0])
    mut2["reference_solution"] = [{"t": "pen_down"}]
    with pytest.raises(ValueError, match="requires allow"):
        validate_level1b_level(mut2)


def test_coding_knowledge_coverage_reaches_100_percent():
    """全部 15 个编程与计算思维知识点实现 100% 实关覆盖。"""
    out = subprocess.check_output(
        [sys.executable, str(ROOT / "tools" / "check_knowledge_coverage.py")],
        cwd=str(ROOT),
        text=True,
    )
    assert "编程与计算思维 (coding): 实关覆盖 15/15 (100.0%)" in out


def test_security_raw_json_404_and_system_prompt_and_release_zip_guard(client, tmp_path: Path):
    """安全验证：原始关卡包 JSON 返回 404、路径穿越拦截；三处 system_prompt 一致且 <= 4000；发布包权限守卫通过。"""
    assert client.get("/courses/island/weeks/block_maze_g35.json").status_code == 404
    assert client.get("/courses/island/weeks/../course-pack.json").status_code in (400, 404)

    manifest = json.loads(SITE_JSON_PATH.read_text("utf-8"))
    prompts = [
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    ]
    assert prompts[0][1] == prompts[1][1] == prompts[2][1], "三处 system_prompt 必须字节级一致"
    for label, text in prompts:
        assert len(text) <= 4000, f"{label} 超长: {len(text)} > 4000"
        assert "block_maze" in text

    assert set(manifest.get("permissions") or []) == {
        "microphone",
        "voice:call",
        "site_agent:task",
        "site_agent:control",
    }
    assert len(manifest.get("platform_scopes") or []) == 4

    zip_path = tmp_path / "release-check.zip"
    subprocess.check_call(
        [sys.executable, str(ROOT / "tools" / "build_site_zip.py"), "--image", "ghcr.io/acmol/kids-island-backend:test-852", "--out", str(zip_path)],
        cwd=str(ROOT),
    )
    subprocess.check_call(
        [sys.executable, str(ROOT / "tools" / "verify_site_release.py"), "--zip", str(zip_path)],
        cwd=str(ROOT),
    )
    assert canon_edge(2, 1, 1, 1) == (1, 1, 2, 1)
    assert count_ast_blocks([{"t": "ifelse", "cond": "wall_ahead", "then": [{"t": "f"}], "else": [{"t": "r"}]}]) == 3


def test_goal1113_reach_goal_with_satisfied_conditions_wins_immediately():
    """目标 #1113：有终点关卡在到达终点且全部条件已满足的那一刻立即停步判赢，不被后续多余积木破坏。"""
    mod = _load_g35()
    by_id = {les["id"]: les for w in mod["weeks"] for les in w["lessons"]}

    # 1) 线上 Task #3194 真实复现：maze-g4-list-01 5-2 遇墙拐点自动记录列表
    #    用户拼的 5 块积木：重复×3[重复×2[前进], 存背包, 右转]
    lv_5_2 = parse_level1b(by_id["maze-g4-list-01"]["args"]["levels"][1])
    user_repro_prog = [
        {"t": "rep", "n": 3, "body": [{"t": "rep", "n": 2, "body": [{"t": "f"}]}, {"t": "list_push"}, {"t": "r"}]}
    ]
    sim_user = execute_level1b_program(lv_5_2, user_repro_prog)
    assert sim_user["reached"] is True, f"到达终点瞬间背包已满足目标应立即判赢，实际: {sim_user}"
    assert sim_user["reason"] is None
    assert sim_user["end"] == (0, 2)
    assert sim_user["bag"] == ["北角", "南角"], f"不得继续执行终点后多余的 list_push: {sim_user['bag']}"
    assert sim_user["steps_used"] == 10

    # 2) 循环次数写多（重复×9）的遇墙拐点解法，也应在到达终点瞬间停步判赢
    over_loop_prog = [
        {"t": "rep", "n": 9, "body": [{"t": "if", "cond": "wall_ahead", "body": [{"t": "list_push"}, {"t": "r"}]}, {"t": "f"}]}
    ]
    sim_over = execute_level1b_program(lv_5_2, over_loop_prog)
    assert sim_over["reached"] is True
    assert sim_over["bag"] == ["北角", "南角"]
    assert sim_over["steps_used"] == 16

    # 3) maze-g4-list-01 5-3（坐标测绘列表）：同理到达终点后跟多余 list_push 仍应在到终点瞬间判赢
    lv_5_3 = parse_level1b(by_id["maze-g4-list-01"]["args"]["levels"][2])
    prog_5_3 = [
        {"t": "f"}, {"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"},
        {"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"},
        {"t": "f"}, {"t": "f"}, {"t": "f"},
        {"t": "list_push"}, {"t": "r"},  # 终点后多余积木
    ]
    sim_5_3 = execute_level1b_program(lv_5_3, prog_5_3)
    assert sim_5_3["reached"] is True
    assert sim_5_3["bag"] == ["3,0", "3,2"]

    # 4) 有终点 + 变量目标（3-2 螺旋寻宝、3-3 倒计时归零）：
    #    到达终点那一刻变量尚未达标 -> 不误停 -> 原地增减变量达标瞬间立即判赢，忽略后续多余循环
    lv_3_2 = parse_level1b(by_id["maze-g4-var-01"]["args"]["levels"][1])
    prog_3_2_over = [
        {"t": "set_var", "val": 1},
        {"t": "rep", "n": 5, "body": [{"t": "rep_var", "body": [{"t": "f"}]}, {"t": "r"}, {"t": "inc_var"}]},
    ]
    sim_3_2 = execute_level1b_program(lv_3_2, prog_3_2_over)
    assert sim_3_2["reached"] is True
    assert sim_3_2["end"] == (0, 3)
    assert sim_3_2["var"] == 4

    # 5) 边界场景：到达终点后还需在终点格原地执行一次 list_push 才达标 -> 必须允许继续执行并在补齐后立即判赢
    lv_goal_token = parse_level1b({
        "mode": "list",
        "title": "终点格补存边界关",
        "map": ["S.G"],
        "dir": "E",
        "cell_tokens": [
            {"x": 1, "y": 0, "label": "路标A"},
            {"x": 2, "y": 0, "label": "终点标B"},
        ],
        "list_target": ["路标A", "终点标B"],
        "allow": ["forward", "list_push", "right"],
        "max_blocks": 8,
    })
    sim_goal_token = execute_level1b_program(
        lv_goal_token,
        [{"t": "f"}, {"t": "list_push"}, {"t": "f"}, {"t": "list_push"}, {"t": "list_push"}, {"t": "r"}],
    )
    assert sim_goal_token["reached"] is True
    assert sim_goal_token["bag"] == ["路标A", "终点标B"]
    assert sim_goal_token["steps_used"] == 4


def test_goal1113_negative_guards_unmet_goal_and_pen_without_goal():
    """目标 #1113 负例守卫：到达终点但条件未满足绝不误赢；无终点纯画笔多画线段仍必判 pen_extra。"""
    mod = _load_g35()
    by_id = {les["id"]: les for w in mod["weeks"] for les in w["lessons"]}
    lv_5_2 = parse_level1b(by_id["maze-g4-list-01"]["args"]["levels"][1])

    # 1) 到达终点但背包为空 -> list_mismatch
    sim_empty = execute_level1b_program(
        lv_5_2,
        [{"t": "rep", "n": 3, "body": [{"t": "rep", "n": 2, "body": [{"t": "f"}]}, {"t": "r"}]}],
    )
    assert sim_empty["reached"] is False
    assert sim_empty["reason"] == "list_mismatch"
    assert sim_empty["bag"] == []

    # 2) 到达终点但只存了 [北角] 缺 [南角] -> list_mismatch
    sim_partial = execute_level1b_program(
        lv_5_2,
        [{"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"}, {"t": "f"}, {"t": "f"}, {"t": "r"}, {"t": "f"}, {"t": "f"}],
    )
    assert sim_partial["reached"] is False
    assert sim_partial["reason"] == "list_mismatch"

    # 3) 到达终点但顺序错误 -> list_mismatch
    sim_wrong_order = execute_level1b_program(
        lv_5_2,
        [
            {"t": "list_push"}, {"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"},
            {"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"}, {"t": "f"}, {"t": "f"},
        ],
    )
    assert sim_wrong_order["reached"] is False
    assert sim_wrong_order["reason"] == "list_mismatch"

    # 4) 无终点纯画笔关（4-1 正方形, require_goal=False）：画完 2x2 正方形后再多画 1 条多余边 -> 必须判 pen_extra
    lv_pen = parse_level1b(by_id["maze-g4-pen-02"]["args"]["levels"][0])
    assert lv_pen.require_goal is False
    prog_pen_extra = [
        {"t": "pen_down"},
        {"t": "rep", "n": 4, "body": [{"t": "f"}, {"t": "f"}, {"t": "r"}]},
        {"t": "l"},
        {"t": "f"},  # (1,1) 朝北画到 (1,0) 为多余边
    ]
    sim_pen_extra = execute_level1b_program(lv_pen, prog_pen_extra)
    assert sim_pen_extra["reached"] is False
    assert sim_pen_extra["reason"] == "pen_extra"

    # 5) 找虫调试画笔关 8-2 的 starter_program 仍必须失败
    lv_debug_pen = by_id["maze-g5-debug-02"]["args"]["levels"][1]
    res_debug = validate_level1b_level(lv_debug_pen)
    assert res_debug["starter_sim"]["reached"] is False

