"""目标 #687：编程积木迷宫 4 阶 24 关模块化加载、Schema、安全与自动化求解器验证。"""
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


def test_catalog_includes_4_stage_24_maze_levels(client):
    cat = client.get("/api/courses/island/catalog").json()
    maze_ids = ["maze-stage-1", "maze-stage-2", "maze-stage-3", "maze-stage-4"]
    all_lessons = {les["id"]: les for w in cat["weeks"] for les in w["lessons"]}
    # 原有体验课保持兼容
    assert "island-tpl-maze" in all_lessons
    for lid in maze_ids:
        assert lid in all_lessons, f"目录缺少 {lid}"
        assert all_lessons[lid]["domain"] == "coding"
        assert all_lessons[lid]["template"] == "block_maze"
    total_new = 0
    for lid in maze_ids:
        detail = client.get(f"/api/courses/island/lessons/{lid}").json()
        levels = detail["stage"]["args"]["levels"]
        assert len(levels) == 6
        total_new += len(levels)
    assert total_new == 24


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


def test_all_24_levels_solvable_with_par_and_mechanics_required():
    """全部 24 关通过自动化求解器验证：必然可解、满足 max_blocks 与 par_blocks、且机关不可绕过。"""
    mod = _load_module()
    checked = 0
    for w in mod["weeks"]:
        for les in w["lessons"]:
            for idx, raw in enumerate(les["args"]["levels"], 1):
                checked += 1
                lv = parse_level(raw)
                res = solve_best_program(lv)
                assert res["solvable"], f"{les['id']} L{idx} 不可解"
                assert res["within_max"], f"{les['id']} L{idx} 最优积木 {res['min_blocks']} 超出上限 {lv.max_blocks}"
                assert res["within_par"], f"{les['id']} L{idx} 最优积木 {res['min_blocks']} 超出三星目标 {lv.par_blocks}"
                sim = res["sim"]
                if lv.doors:
                    assert sim["opened_door"], f"{les['id']} L{idx} 存在锁门但解未开门"
                if lv.bridges:
                    assert sim["crossed_bridge"], f"{les['id']} L{idx} 存在断桥但解未过桥"
                if lv.portal_map:
                    assert sim["used_portal"], f"{les['id']} L{idx} 存在传送门但解未使用"
    assert checked == 24


def test_stage2_collectible_missing_cannot_win():
    """第 2 阶 2-4 直冲终点但不摘星，必须被判 missing_items 而不能通关。"""
    mod = _load_module()
    l24 = mod["weeks"][0]["lessons"][1]["args"]["levels"][3]
    lv = parse_level(l24)
    sim = simulate_actions(lv, "fff")
    assert sim["reached"] is False
    assert sim["reason"] == "missing_items"


def test_stage4_locked_door_and_closed_bridge_block_before_trigger():
    """未拿钥匙撞门返回 door；未踩开关撞桥返回 bridge。"""
    mod = _load_module()
    l43 = mod["weeks"][0]["lessons"][3]["args"]["levels"][2]
    lv43 = parse_level(l43)
    sim_bridge = simulate_actions(lv43, "ff")
    assert sim_bridge["reached"] is False and sim_bridge["reason"] == "bridge" and sim_bridge["bump"] == 1

    # 构造直面锁门测试
    lv_door = parse_level({"map": ["SDG", ".K."], "dir": "E", "allow": ["forward", "left", "right"], "max_blocks": 8})
    sim_door = simulate_actions(lv_door, "f")
    assert sim_door["reached"] is False and sim_door["reason"] == "door" and sim_door["bump"] == 0


def test_mutation_negative_solver_catches_broken_maps_and_mechanics():
    """反向/变异验证：破坏地图连通性、去掉钥匙、去掉开关、拆散传送门、压低 par_blocks 时校验必须失败。"""
    mod = _load_module()
    lessons = mod["weeks"][0]["lessons"]

    # 变异 1：封死 1-1 路径 -> 不可解
    m1 = copy.deepcopy(lessons[0]["args"]["levels"][0])
    m1["map"] = ["S#..G"]
    assert solve_shortest_actions(parse_level(m1)) is None

    # 变异 2：移除 4-1 金钥匙 K -> 无法开门，不可解
    m2 = copy.deepcopy(lessons[3]["args"]["levels"][0])
    m2["map"] = [r.replace("K", ".") for r in m2["map"]]
    assert solve_shortest_actions(parse_level(m2)) is None

    # 变异 3：移除 4-3 开关 P -> 断桥放不下，不可解
    m3 = copy.deepcopy(lessons[3]["args"]["levels"][2])
    m3["map"] = [r.replace("P", ".") for r in m3["map"]]
    assert solve_shortest_actions(parse_level(m3)) is None

    # 变异 4：破坏 4-2 传送门配对（只留一个 A）-> 抛 ValueError
    m4 = copy.deepcopy(lessons[3]["args"]["levels"][1])
    m4["map"][0] = m4["map"][0].replace("A", ".")
    with pytest.raises(ValueError, match="pair"):
        parse_level(m4)

    # 变异 5：把 3-1 的 par_blocks 改为不可能的 1 -> within_par=False
    m5 = copy.deepcopy(lessons[2]["args"]["levels"][0])
    m5["par_blocks"] = 1
    res5 = solve_best_program(parse_level(m5))
    assert res5["solvable"] is True and res5["within_par"] is False
