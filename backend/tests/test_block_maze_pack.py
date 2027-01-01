"""目标 #687 & #696 & #721：编程积木迷宫 6 阶 37 关模块化加载、Schema、关卡节奏审计、挡板借力与水洼区分、嵌套循环专题、防死循环保护、安全与求解器验证。"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.block_maze_solver import (  # noqa: E402
    compress_to_blocks,
    compress_to_blocks_nested,
    expand_program,
    parse_level,
    simulate_actions,
    solve_best_program,
    solve_shortest_actions,
)

SCHEMA_PATH = ROOT / "templates" / "schemas" / "block_maze.json"
MODULE_PATH = ROOT / "courses" / "island" / "weeks" / "block_maze.json"
EXAMPLES_PATH = ROOT / "templates" / "schemas" / "examples" / "block_maze.json"


def _load_schema():
    return json.loads(SCHEMA_PATH.read_text("utf-8"))


def _load_module():
    return json.loads(MODULE_PATH.read_text("utf-8"))


def _all_levels_in_order():
    mod = _load_module()
    out = []
    for w in mod["weeks"]:
        for les in w["lessons"]:
            for idx, raw in enumerate(les["args"]["levels"], 1):
                out.append((les["id"], idx, raw))
    return out


def test_catalog_includes_6_stage_37_maze_levels(client):
    cat = client.get("/api/courses/island/catalog").json()
    expected_counts = {
        "maze-stage-1": 8,
        "maze-stage-2": 6,
        "maze-stage-3": 6,
        "maze-stage-4": 6,
        "maze-stage-5": 6,
        "maze-stage-6": 5,
    }
    all_lessons = {les["id"]: les for w in cat["weeks"] for les in w["lessons"]}
    # 目标 #1151：早期复杂体验关 island-tpl-maze 已从目录移除，旧链接走平滑重定向
    assert "island-tpl-maze" not in all_lessons
    redir = client.get("/api/courses/island/lessons/island-tpl-maze")
    assert redir.status_code == 200 and redir.json()["id"] == "w01-coding-maze"
    total_new = 0
    for lid, want_cnt in expected_counts.items():
        assert lid in all_lessons, f"目录缺少 {lid}"
        assert all_lessons[lid]["domain"] == "coding"
        assert all_lessons[lid]["template"] == "block_maze"
        detail = client.get(f"/api/courses/island/lessons/{lid}").json()
        levels = detail["stage"]["args"]["levels"]
        assert len(levels) == want_cnt, f"{lid} 期望 {want_cnt} 关，实际 {len(levels)}"
        total_new += len(levels)
    assert total_new == 37


def test_module_json_blocked_from_static_serving(client):
    """安全验证：模块化关卡 JSON 不得通过静态路由暴露。"""
    assert client.get("/courses/island/course-pack.json").status_code == 404
    assert client.get("/courses/island/weeks/block_maze.json").status_code == 404


def test_weeks_module_hot_reload_on_change(client, settings):
    """模块化课程包修改 weeks/*.json 后，无需重启即热重载。"""
    d = settings.courses_dir / "mod-demo"
    (d / "weeks").mkdir(parents=True)
    mod_file = d / "weeks" / "extra.json"
    mod_file.write_text(
        json.dumps({"weeks": [{"week": 2, "title": "附加", "lessons": [
            {"id": "m-1", "title": "旧标题", "domain": "coding", "kind": "template", "template": "block_maze",
             "args": {"levels": [{"map": ["S.G"]}]}}
        ]}]}),
        "utf-8",
    )
    (d / "course-pack.json").write_text(
        json.dumps({"pack_id": "mod-demo", "weeks": []}),
        "utf-8",
    )
    assert client.get("/api/courses/mod-demo/lessons/m-1").json()["title"] == "旧标题"
    mod_file.write_text(
        json.dumps({"weeks": [{"week": 2, "title": "附加", "lessons": [
            {"id": "m-1", "title": "热更新标题", "domain": "coding", "kind": "template", "template": "block_maze",
             "args": {"levels": [{"map": ["S..G"]}]}}
        ]}]}),
        "utf-8",
    )
    assert client.get("/api/courses/mod-demo/lessons/m-1").json()["title"] == "热更新标题"


def test_all_maze_lessons_and_examples_pass_schema():
    schema = _load_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    mod = _load_module()
    for w in mod["weeks"]:
        for les in w["lessons"]:
            jsonschema.validate(les["args"], schema)
    examples = json.loads(EXAMPLES_PATH.read_text("utf-8"))
    for ex in examples:
        jsonschema.validate(ex["args"], schema)


def test_all_37_levels_solvable_with_par_and_mechanics_required():
    """全部 37 关通过自动化求解器验证：必然可解、满足 max_blocks 与 par_blocks、且机关不可绕过。"""
    levels = _all_levels_in_order()
    assert len(levels) == 37
    for lid, idx, raw in levels:
        lv = parse_level(raw)
        res = solve_best_program(lv)
        assert res["solvable"], f"{lid} L{idx} ({lv.title}) 不可解"
        assert res["within_max"], f"{lid} L{idx} 最优积木 {res['min_blocks']} 超出上限 {lv.max_blocks}"
        assert res["within_par"], f"{lid} L{idx} 最优积木 {res['min_blocks']} 超出三星目标 {lv.par_blocks}"
        sim = res["sim"]
        if lv.doors:
            assert sim["opened_door"], f"{lid} L{idx} 存在锁门但解未开门"
            no_key = copy.deepcopy(raw)
            no_key["map"] = [r.replace("K", ".") for r in no_key["map"]]
            assert solve_shortest_actions(parse_level(no_key)) is None, f"{lid} L{idx} 锁门可被绕过"
        if lv.bridges:
            assert sim["crossed_bridge"], f"{lid} L{idx} 存在断桥但解未过桥"
            no_sw = copy.deepcopy(raw)
            no_sw["map"] = [r.replace("P", ".") for r in no_sw["map"]]
            assert solve_shortest_actions(parse_level(no_sw)) is None, f"{lid} L{idx} 断桥可被绕过"
        if lv.portal_map:
            assert sim["used_portal"], f"{lid} L{idx} 存在传送门但解未使用"
            no_portal = copy.deepcopy(raw)
            no_portal["map"] = [r.replace("A", "#").replace("B", "#") for r in no_portal["map"]]
            assert solve_shortest_actions(parse_level(no_portal)) is None, f"{lid} L{idx} 传送门可被绕过"


def test_bumper_trick_levels_require_solid_bumper_and_distinguish_water():
    """目标 #696 R6：第 4 阶 4-1~4-3 借力关最优解真正利用实心挡板借力（bonks>=1），且换成水洼即失败。"""
    mod = _load_module()
    stage4 = mod["weeks"][0]["lessons"][3]["args"]["levels"]
    for idx in (0, 1, 2):
        raw = stage4[idx]
        lv = parse_level(raw)
        res = solve_best_program(lv)
        assert res["solvable"] and res["within_par"]
        assert res["sim"]["bumper_hits"] >= 1, f"{lv.title} 最优解应利用实心挡板借力: {res}"
        # 对比无借力常规最短路径压缩，借力解必须显著更省积木
        non_bumper_blocks, _ = compress_to_blocks(res["actions"], allow_repeat=True)
        assert res["min_blocks"] <= non_bumper_blocks - 2, (
            f"{lv.title} 借力巧解未明显优于常规解: {res['min_blocks']} vs {non_bumper_blocks}"
        )
        # 变异验证：把石头 R 替换为危险水洼 W 后，同一借力巧解必须踩水洼失败！
        water_mut = copy.deepcopy(raw)
        water_mut["map"] = [r.replace("R", "W") for r in water_mut["map"]]
        sim_mut = simulate_actions(parse_level(water_mut), res["best_actions"])
        assert sim_mut["reached"] is False and sim_mut["reason"] == "water", (
            f"{lv.title} 石头换水洼后应踩水失败，实际 {sim_mut}"
        )

    # 4-3 直接多走一步进水洼 W(3,0) -> reason == 'water'
    lv43 = parse_level(stage4[2])
    sim_w = simulate_actions(lv43, "fff")
    assert sim_w["reached"] is False and sim_w["reason"] == "water" and sim_w["bump"] == 2


def test_level_pacing_gives_every_new_mechanic_at_least_two_followup_levels():
    """目标 #696 节奏审计：每个新机制引入后至少紧接 2 关稍复杂巩固发挥价值，杜绝前期每关冒新东西。"""
    levels = _all_levels_in_order()
    parsed = [(lid, idx, raw, parse_level(raw)) for lid, idx, raw in levels]
    solved = [solve_best_program(lv) for _, _, _, lv in parsed]

    mechanics_order = [
        ("right", lambda lv, res: "right" in lv.allow),
        ("left", lambda lv, res: "left" in lv.allow),
        ("collectible", lambda lv, res: len(lv.items) > 0),
        ("repeat", lambda lv, res: "repeat" in lv.allow),
        ("bumper_trick", lambda lv, res: res["sim"].get("bumper_hits", 0) > 0),
        ("key_door", lambda lv, res: len(lv.doors) > 0),
        ("portal", lambda lv, res: len(lv.portal_map) > 0),
        ("switch_bridge", lambda lv, res: len(lv.bridges) > 0),
    ]
    first_seen: dict[str, int] = {}
    for pos, ((_, _, _, lv), res) in enumerate(zip(parsed, solved)):
        for name, pred in mechanics_order:
            if name not in first_seen and pred(lv, res):
                first_seen[name] = pos

    positions = [first_seen[name] for name, _ in mechanics_order]
    assert positions == sorted(positions), f"机制引入顺序错乱: {first_seen}"
    assert positions[0] >= 2, f"前进基础应至少练 2 关再引出右转，实际 first right={positions[0]}"
    for i in range(len(positions) - 1):
        m_cur = mechanics_order[i][0]
        m_nxt = mechanics_order[i + 1][0]
        span = positions[i + 1] - positions[i]
        assert span >= 3, f"机制 {m_cur}（第 {positions[i]+1} 关）到 {m_nxt}（第 {positions[i+1]+1} 关）仅隔 {span} 关，不足“1初见+2进阶”"

    for name, pred in mechanics_order:
        start = first_seen[name]
        window = list(zip(parsed[start:start + 3], solved[start:start + 3]))
        assert len(window) == 3
        intro_lv = window[0][0][3]
        intro_res = window[0][1]
        for offset, ((lid, idx, _, lv), res) in enumerate(window):
            assert pred(lv, res), f"{name} 巩固窗口内 {lid} L{idx} 未使用该机制"
            if offset > 0:
                richer = (
                    res["min_steps"] > intro_res["min_steps"]
                    or len(lv.items) > len(intro_lv.items)
                    or len(lv.doors) > len(intro_lv.doors)
                    or len(lv.bridges) > len(intro_lv.bridges)
                    or len(lv.portal_map) > len(intro_lv.portal_map)
                )
                assert richer, f"{name} 进阶关 {lid} L{idx} 未比初见关更丰富"

    for (lid, idx, _, lv), res in zip(parsed, solved):
        if lid == "maze-stage-3":
            plain_blocks, _ = compress_to_blocks(res["actions"], allow_repeat=False)
            assert res["min_blocks"] <= plain_blocks - 3, (
                f"{lid} L{idx} ({lv.title}) 循环省积木不明显: {res['min_blocks']} vs {plain_blocks}"
            )


def test_stage2_collectible_missing_cannot_win():
    """第 2 阶 2-2 岔路先摘星：直冲终点但不摘星，必须被判 missing_items 而不能通关。"""
    mod = _load_module()
    l22 = mod["weeks"][0]["lessons"][1]["args"]["levels"][1]
    lv = parse_level(l22)
    sim = simulate_actions(lv, "fff")
    assert sim["reached"] is False
    assert sim["reason"] == "missing_items"


def test_locked_door_and_closed_bridge_block_before_trigger():
    """未拿钥匙撞门返回 door；未踩开关撞桥返回 bridge。"""
    mod = _load_module()
    l54 = mod["weeks"][0]["lessons"][4]["args"]["levels"][3]  # 5-4 开关搭小桥初体验
    lv54 = parse_level(l54)
    sim_bridge = simulate_actions(lv54, "ff")
    assert sim_bridge["reached"] is False and sim_bridge["reason"] == "bridge" and sim_bridge["bump"] == 1

    l46 = mod["weeks"][0]["lessons"][3]["args"]["levels"][5]  # 4-6 一钥开双锁长廊
    lv46 = parse_level(l46)
    sim_door = simulate_actions(lv46, "fff")
    assert sim_door["reached"] is False and sim_door["reason"] == "door" and sim_door["bump"] == 2


def test_mutation_negative_solver_catches_broken_maps_and_mechanics():
    """反向/变异验证：破坏地图连通性、去掉钥匙、去掉开关、拆散传送门、压低 par_blocks 时校验必须失败。"""
    mod = _load_module()
    lessons = mod["weeks"][0]["lessons"]

    # 变异 1：封死 1-1 路径 -> 不可解
    m1 = copy.deepcopy(lessons[0]["args"]["levels"][0])
    m1["map"] = ["S#.G"]
    assert solve_shortest_actions(parse_level(m1)) is None

    # 变异 2：移除 4-4 金钥匙 K -> 无法开门，不可解
    m2 = copy.deepcopy(lessons[3]["args"]["levels"][3])
    m2["map"] = [r.replace("K", ".") for r in m2["map"]]
    assert solve_shortest_actions(parse_level(m2)) is None

    # 变异 3：移除 5-4 开关 P -> 断桥放不下，不可解
    m3 = copy.deepcopy(lessons[4]["args"]["levels"][3])
    m3["map"] = [r.replace("P", ".") for r in m3["map"]]
    assert solve_shortest_actions(parse_level(m3)) is None

    # 变异 4：破坏 5-1 传送门配对（只留一个 A）-> 抛 ValueError
    m4 = copy.deepcopy(lessons[4]["args"]["levels"][0])
    m4["map"][0] = m4["map"][0].replace("A", ".")
    with pytest.raises(ValueError, match="pair"):
        parse_level(m4)

    # 变异 5：把 3-1 的 par_blocks 改为不可能的 1 -> within_par=False
    m5 = copy.deepcopy(lessons[2]["args"]["levels"][0])
    m5["par_blocks"] = 1
    res5 = solve_best_program(parse_level(m5))
    assert res5["solvable"] is True and res5["within_par"] is False

    # 变异 6：关闭 6-4 的 allow_nested_repeat 后，仅靠单层循环无法达成 par_blocks=4
    m6 = copy.deepcopy(lessons[5]["args"]["levels"][3])
    m6["allow_nested_repeat"] = False
    res6 = solve_best_program(parse_level(m6))
    assert res6["solvable"] is True and res6["min_blocks"] > 4 and res6["within_par"] is False


def test_nested_repeat_policy_and_showcase_levels_and_guard():
    """目标 #721：低阶循环启蒙关保持单层清爽，中高阶默认允许嵌套；6-4/6-5 展现嵌套省块价值，且展开器强制深度与步数保护。"""
    mod = _load_module()
    lessons = {les["id"]: les["args"]["levels"] for les in mod["weeks"][0]["lessons"]}

    # 低阶循环初见 3-1、3-2 保持单层清爽
    for idx in (0, 1):
        lv = parse_level(lessons["maze-stage-3"][idx])
        assert lv.allow_nested_repeat is False and lv.max_repeat_depth == 1

    # 中高阶 3-3..3-6 与 4/5/6 阶均允许嵌套循环
    for idx in range(2, 6):
        lv = parse_level(lessons["maze-stage-3"][idx])
        assert lv.allow_nested_repeat is True and lv.max_repeat_depth >= 2
    for lid in ("maze-stage-4", "maze-stage-5", "maze-stage-6"):
        for raw in lessons[lid]:
            lv = parse_level(raw)
            assert lv.allow_nested_repeat is True and lv.max_repeat_depth >= 2

    # 6-4 双循环大回廊 & 6-5 钥匙锁门套娃城：嵌套循环仅需 4 块，比单层循环至少省 3 块
    for idx, expected_prog in ((3, "R3(R6(F)R)"), (4, "R4(R5(F)R)")):
        lv = parse_level(lessons["maze-stage-6"][idx])
        res = solve_best_program(lv)
        assert res["solvable"] and res["within_par"]
        assert res["min_blocks"] == 4
        assert res["single_loop_min_blocks"] >= 7, f"{lv.title} 单层循环应明显多于嵌套解: {res}"
        exp = expand_program(expected_prog, max_depth=lv.max_repeat_depth, max_steps=lv.max_steps)
        assert exp["truncated"] is False and exp["blocks"] == 4 and exp["max_depth_seen"] == 2
        sim = simulate_actions(lv, exp["actions"])
        assert sim["reached"] is True, f"{lv.title} 嵌套程序 {expected_prog} 未通关: {sim}"

    # 区间 DP 嵌套压缩验证
    cost, code = compress_to_blocks_nested("fffffr" * 4, max_depth=3)
    assert cost == 4 and code == "R4(R5(F)R)"

    # 展开器防死循环保护：超步数 / 超深度严格截断
    over_steps = expand_program("R8(R8(R8(L)))", max_depth=3, max_steps=120)
    assert over_steps["truncated"] is True and over_steps["limit_reason"] == "steps" and len(over_steps["actions"]) == 120
    over_depth = expand_program("R2(R2(R2(R2(F))))", max_depth=3, max_steps=120)
    assert over_depth["truncated"] is True and over_depth["limit_reason"] == "depth" and over_depth["max_depth_seen"] == 4
