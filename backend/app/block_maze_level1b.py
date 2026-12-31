"""block_maze CSTA Level 1B 确定性积木 AST 解释器与关卡校验器（目标 #852 / #790 G-P2-01）。

与前端 templates_src/block_maze.src.html 保持 100% 同构执行语义：
- 向后兼容既有 K–G2 迷宫规则（实心挡板 #/R/T 撞停不失败，W 水洼失败，* 收集，K/D 钥匙锁门，A/B 传送门，P/X 开关断桥）
- 扩展 CSTA Level 1B 四大能力：
  1. 条件分支（if / ifelse）与传感器（wall_ahead / water_ahead / wall_or_water / path_ahead /
     item_ahead / has_key / switch_on / key_and_door / var_gt_0 / var_lt_target / var_even / list_has_more）
  2. 变量与画笔几何（set_var / inc_var / dec_var / rep_var / pen_down / pen_up + 规范化无向线段轨迹精确比对）
  3. 列表与采集背包（list_push 有序采集记录 + list_step 顺序读取预设指令或数值列表）
  4. 自定义函数块与找虫调试（fn_call 调用 F1 子程序 + 递归调用栈深度守卫 + 调试关 starter_program 必错/正解必通）
- 确定性防护：步数上限（max_steps）、嵌套深度上限（max_repeat_depth）、函数调用栈深度上限（max_call_depth）、非法积木与越界参数校验。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))  # N, E, S, W
DIR_NAME = {"N": 0, "E": 1, "S": 2, "W": 3}
BUMPER_CHARS = {"#", "R", "T"}
HAZARD_CHARS = {"W"}
WALL_CHARS = BUMPER_CHARS | HAZARD_CHARS

LEGACY_ALLOW = frozenset({"forward", "left", "right", "repeat"})

BLOCK_TO_ALLOW: dict[str, str] = {
    "f": "forward",
    "l": "left",
    "r": "right",
    "rep": "repeat",
    "rep_var": "rep_var",
    "if": "if",
    "ifelse": "ifelse",
    "set_var": "set_var",
    "inc_var": "inc_var",
    "dec_var": "dec_var",
    "pen_down": "pen_down",
    "pen_up": "pen_up",
    "list_push": "list_push",
    "list_step": "list_step",
    "fn_call": "fn_call",
}

VALID_SENSORS = frozenset({
    "wall_ahead",
    "water_ahead",
    "wall_or_water",
    "path_ahead",
    "item_ahead",
    "has_key",
    "switch_on",
    "key_and_door",
    "var_gt_0",
    "var_lt_target",
    "var_even",
    "list_has_more",
})

LEVEL1B_MARKER_KEYS = frozenset({
    "mode",
    "sensors",
    "show_coords",
    "require_goal",
    "var_name",
    "var_init",
    "var_target",
    "pen_init_down",
    "pen_target",
    "cell_tokens",
    "list_target",
    "input_list",
    "fn_name",
    "starter_program",
    "starter_fn",
    "reference_solution",
    "reference_fn",
    "max_call_depth",
})


def is_level1b_level(raw: dict[str, Any]) -> bool:
    """判定该关卡是否启用了 Level 1B 进阶特性（用于严格保持旧版 K–G2 零回归）。"""
    if not isinstance(raw, dict):
        return False
    allow = set(raw.get("allow") or [])
    if allow - LEGACY_ALLOW:
        return True
    if raw.get("mode") and raw.get("mode") != "maze":
        return True
    for key in LEVEL1B_MARKER_KEYS:
        if key in raw and raw[key] is not None:
            if key == "mode" and raw[key] == "maze":
                continue
            return True
    return False


def canon_edge(x1: int, y1: int, x2: int, y2: int) -> tuple[int, int, int, int]:
    """将画笔相邻格线段规范化为无向边 (x1, y1, x2, y2)。"""
    if (x1, y1) <= (x2, y2):
        return (x1, y1, x2, y2)
    return (x2, y2, x1, y1)


@dataclass(frozen=True)
class Level1BSpec:
    w: int
    h: int
    walls: dict[tuple[int, int], str]
    start: tuple[int, int]
    goal: tuple[int, int] | None
    dir: int
    items: tuple[tuple[int, int], ...]
    item_index: dict[tuple[int, int], int]
    keys: frozenset[tuple[int, int]]
    doors: frozenset[tuple[int, int]]
    portal_map: dict[tuple[int, int], tuple[int, int]]
    switches: frozenset[tuple[int, int]]
    bridges: frozenset[tuple[int, int]]
    allow: frozenset[str]
    sensors: frozenset[str]
    max_blocks: int
    par_blocks: int | None
    max_repeat_depth: int
    max_call_depth: int
    max_steps: int
    require_goal: bool
    var_name: str
    var_init: int
    var_target: dict[str, Any] | None
    pen_init_down: bool
    pen_target: frozenset[tuple[int, int, int, int]]
    cell_tokens: dict[tuple[int, int], str]
    list_target: tuple[str, ...] | None
    input_list: tuple[Any, ...]
    mode: str
    title: str


def parse_level1b(raw: dict[str, Any]) -> Level1BSpec:
    rows = [str(r) for r in raw["map"]]
    if not rows:
        raise ValueError("empty map")
    w = max(len(r) for r in rows)
    rows = [r.ljust(w, "#") for r in rows]
    walls: dict[tuple[int, int], str] = {}
    start: tuple[int, int] | None = None
    goal: tuple[int, int] | None = None
    items: list[tuple[int, int]] = []
    item_index: dict[tuple[int, int], int] = {}
    keys: set[tuple[int, int]] = set()
    doors: set[tuple[int, int]] = set()
    portals: dict[str, list[tuple[int, int]]] = {"A": [], "B": []}
    switches: set[tuple[int, int]] = set()
    bridges: set[tuple[int, int]] = set()
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            pos = (x, y)
            if ch in WALL_CHARS:
                walls[pos] = ch
            elif ch == "S":
                start = pos
            elif ch == "G":
                goal = pos
            elif ch == "*":
                item_index[pos] = len(items)
                items.append(pos)
            elif ch == "K":
                keys.add(pos)
            elif ch == "D":
                doors.add(pos)
            elif ch in ("A", "B"):
                portals[ch].append(pos)
            elif ch == "P":
                switches.add(pos)
            elif ch == "X":
                bridges.add(pos)

    if start is None:
        raise ValueError("level missing S")

    require_goal = raw.get("require_goal")
    if require_goal is None:
        require_goal = goal is not None
    if require_goal and goal is None:
        raise ValueError("level requires goal G but map has no G")

    portal_map: dict[tuple[int, int], tuple[int, int]] = {}
    for pk, pts in portals.items():
        if len(pts) == 2:
            portal_map[pts[0]] = pts[1]
            portal_map[pts[1]] = pts[0]
        elif len(pts) not in (0, 2):
            raise ValueError(f"portal {pk} must appear in pair (got {len(pts)})")

    allow_list = list(raw.get("allow") or ["forward"])
    sensors_raw = raw.get("sensors")
    sensors = frozenset(sensors_raw) if sensors_raw else VALID_SENSORS
    unknown_sensors = sensors - VALID_SENSORS
    if unknown_sensors:
        raise ValueError(f"unknown sensors: {sorted(unknown_sensors)}")

    pen_target_edges: set[tuple[int, int, int, int]] = set()
    for seg in raw.get("pen_target") or []:
        if len(seg) != 4:
            raise ValueError(f"invalid pen_target segment: {seg!r}")
        x1, y1, x2, y2 = (int(v) for v in seg)
        if abs(x1 - x2) + abs(y1 - y2) != 1:
            raise ValueError(f"pen_target segment must connect adjacent grid cells: {seg!r}")
        if not (0 <= x1 < w and 0 <= x2 < w and 0 <= y1 < len(rows) and 0 <= y2 < len(rows)):
            raise ValueError(f"pen_target segment out of map bounds: {seg!r}")
        pen_target_edges.add(canon_edge(x1, y1, x2, y2))

    cell_tokens: dict[tuple[int, int], str] = {}
    for tk in raw.get("cell_tokens") or []:
        tx, ty = int(tk["x"]), int(tk["y"])
        if not (0 <= tx < w and 0 <= ty < len(rows)):
            raise ValueError(f"cell_token out of map bounds: {tk!r}")
        cell_tokens[(tx, ty)] = str(tk["label"])

    list_target_raw = raw.get("list_target")
    list_target = tuple(str(v) for v in list_target_raw) if list_target_raw is not None else None
    input_list = tuple(raw.get("input_list") or [])

    max_blocks = int(raw.get("max_blocks", 16))
    par_blocks = int(raw["par_blocks"]) if raw.get("par_blocks") is not None else None
    max_repeat_depth = max(1, min(4, int(raw.get("max_repeat_depth", 3))))
    max_call_depth = max(1, min(6, int(raw.get("max_call_depth", 4))))
    max_steps = max(16, min(500, int(raw.get("max_steps", 160))))

    return Level1BSpec(
        w=w,
        h=len(rows),
        walls=walls,
        start=start,
        goal=goal,
        dir=DIR_NAME.get(raw.get("dir", "E"), 1),
        items=tuple(items),
        item_index=item_index,
        keys=frozenset(keys),
        doors=frozenset(doors),
        portal_map=portal_map,
        switches=frozenset(switches),
        bridges=frozenset(bridges),
        allow=frozenset(allow_list),
        sensors=sensors,
        max_blocks=max_blocks,
        par_blocks=par_blocks,
        max_repeat_depth=max_repeat_depth,
        max_call_depth=max_call_depth,
        max_steps=max_steps,
        require_goal=bool(require_goal),
        var_name=str(raw.get("var_name") or "n"),
        var_init=int(raw.get("var_init", 0)),
        var_target=dict(raw["var_target"]) if raw.get("var_target") is not None else None,
        pen_init_down=bool(raw.get("pen_init_down", False)),
        pen_target=frozenset(pen_target_edges),
        cell_tokens=cell_tokens,
        list_target=list_target,
        input_list=input_list,
        mode=str(raw.get("mode") or "level1b"),
        title=str(raw.get("title") or ""),
    )


def count_ast_blocks(nodes: list[dict[str, Any]] | None) -> int:
    total = 0
    for node in nodes or []:
        total += 1
        t = node.get("t")
        if t in ("rep", "rep_var", "if"):
            total += count_ast_blocks(node.get("body"))
        elif t == "ifelse":
            total += count_ast_blocks(node.get("then"))
            total += count_ast_blocks(node.get("else"))
    return total


def validate_ast_against_allow(
    nodes: list[dict[str, Any]] | None,
    lv: Level1BSpec,
    *,
    repeat_depth: int = 0,
) -> list[str]:
    errs: list[str] = []
    for node in nodes or []:
        t = node.get("t")
        if t not in BLOCK_TO_ALLOW:
            errs.append(f"unknown block type {t!r}")
            continue
        req_allow = BLOCK_TO_ALLOW[t]
        if req_allow not in lv.allow:
            errs.append(f"block {t!r} requires allow={req_allow!r} not in {sorted(lv.allow)}")
        if t == "rep":
            n = int(node.get("n", 2))
            if n < 1 or n > 12:
                errs.append(f"repeat count {n} out of range 1..12")
            if repeat_depth + 1 > lv.max_repeat_depth:
                errs.append(f"repeat depth {repeat_depth + 1} > max_repeat_depth {lv.max_repeat_depth}")
            errs.extend(validate_ast_against_allow(node.get("body"), lv, repeat_depth=repeat_depth + 1))
        elif t == "rep_var":
            if repeat_depth + 1 > lv.max_repeat_depth:
                errs.append(f"rep_var depth {repeat_depth + 1} > max_repeat_depth {lv.max_repeat_depth}")
            errs.extend(validate_ast_against_allow(node.get("body"), lv, repeat_depth=repeat_depth + 1))
        elif t == "if":
            cond = node.get("cond")
            if cond not in lv.sensors:
                errs.append(f"if sensor {cond!r} not in allowed sensors {sorted(lv.sensors)}")
            errs.extend(validate_ast_against_allow(node.get("body"), lv, repeat_depth=repeat_depth))
        elif t == "ifelse":
            cond = node.get("cond")
            if cond not in lv.sensors:
                errs.append(f"ifelse sensor {cond!r} not in allowed sensors {sorted(lv.sensors)}")
            errs.extend(validate_ast_against_allow(node.get("then"), lv, repeat_depth=repeat_depth))
            errs.extend(validate_ast_against_allow(node.get("else"), lv, repeat_depth=repeat_depth))
        elif t == "set_var":
            val = int(node.get("val", 0))
            if val < 0 or val > 12:
                errs.append(f"set_var val {val} out of range 0..12")
    return errs


@dataclass
class ExecState:
    x: int
    y: int
    d: int
    mask: int = 0
    has_key: bool = False
    switch_on: bool = False
    var: int = 0
    pen_down: bool = False
    drawn_edges: set[tuple[int, int, int, int]] = field(default_factory=set)
    bag: list[str] = field(default_factory=list)
    list_idx: int = 0
    steps: int = 0
    bumper_hits: int = 0
    cond_evals: int = 0
    fn_calls: int = 0
    halted: bool = False
    halt_reason: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)


def _ahead_pos(st: ExecState) -> tuple[int, int]:
    dx, dy = DIRS[st.d]
    return st.x + dx, st.y + dy


def _is_wall_like(lv: Level1BSpec, st: ExecState, nx: int, ny: int) -> bool:
    if nx < 0 or ny < 0 or nx >= lv.w or ny >= lv.h:
        return True
    wch = lv.walls.get((nx, ny))
    if wch in BUMPER_CHARS:
        return True
    if (nx, ny) in lv.doors and not st.has_key:
        return True
    if (nx, ny) in lv.bridges and not st.switch_on:
        return True
    return False


def _is_water(lv: Level1BSpec, nx: int, ny: int) -> bool:
    return lv.walls.get((nx, ny)) in HAZARD_CHARS


def evaluate_sensor(lv: Level1BSpec, st: ExecState, cond: str) -> bool:
    nx, ny = _ahead_pos(st)
    if cond == "wall_ahead":
        return _is_wall_like(lv, st, nx, ny)
    if cond == "water_ahead":
        return _is_water(lv, nx, ny)
    if cond == "wall_or_water":
        return _is_wall_like(lv, st, nx, ny) or _is_water(lv, nx, ny)
    if cond == "path_ahead":
        return not _is_wall_like(lv, st, nx, ny) and not _is_water(lv, nx, ny)
    if cond == "item_ahead":
        idx = lv.item_index.get((nx, ny))
        return idx is not None and not (st.mask & (1 << idx))
    if cond == "has_key":
        return st.has_key
    if cond == "switch_on":
        return st.switch_on
    if cond == "key_and_door":
        return st.has_key and (nx, ny) in lv.doors
    if cond == "var_gt_0":
        return st.var > 0
    if cond == "var_lt_target":
        tgt = int(lv.var_target["value"]) if lv.var_target is not None else 5
        return st.var < tgt
    if cond == "var_even":
        return (st.var % 2) == 0
    if cond == "list_has_more":
        return st.list_idx < len(lv.input_list)
    raise ValueError(f"unknown sensor condition {cond!r}")


def _apply_tile(lv: Level1BSpec, st: ExecState) -> dict[str, Any]:
    pos = (st.x, st.y)
    ev: dict[str, Any] = {}
    if pos in lv.item_index:
        bit = 1 << lv.item_index[pos]
        if not (st.mask & bit):
            st.mask |= bit
            ev["item"] = pos
    if pos in lv.keys and not st.has_key:
        st.has_key = True
        ev["key"] = pos
    if pos in lv.switches and not st.switch_on:
        st.switch_on = True
        ev["sw"] = pos
    if pos in lv.portal_map:
        dst = lv.portal_map[pos]
        ev["portal"] = (pos, dst)
        st.x, st.y = dst
        if dst in lv.item_index:
            bit2 = 1 << lv.item_index[dst]
            if not (st.mask & bit2):
                st.mask |= bit2
                ev["item2"] = dst
        if dst in lv.keys and not st.has_key:
            st.has_key = True
            ev["key2"] = dst
        if dst in lv.switches and not st.switch_on:
            st.switch_on = True
            ev["sw2"] = dst
    return ev


def _check_var_target(lv: Level1BSpec, val: int) -> bool:
    if lv.var_target is None:
        return True
    op = lv.var_target["op"]
    tgt = int(lv.var_target["value"])
    if op == "eq":
        return val == tgt
    if op == "gte":
        return val >= tgt
    if op == "lte":
        return val <= tgt
    raise ValueError(f"unknown var_target op {op!r}")


def _check_goals_met(lv: Level1BSpec, st: ExecState) -> tuple[bool, str | None]:
    all_mask = (1 << len(lv.items)) - 1
    if st.mask != all_mask:
        return False, "missing_items"
    if lv.require_goal and (lv.goal is None or (st.x, st.y) != lv.goal):
        return False, "short"
    if lv.pen_target and st.drawn_edges != lv.pen_target:
        missing = lv.pen_target - st.drawn_edges
        extra = st.drawn_edges - lv.pen_target
        if extra and not missing:
            return False, "pen_extra"
        return False, "pen_mismatch"
    if not _check_var_target(lv, st.var):
        return False, "var_mismatch"
    if lv.list_target is not None and tuple(st.bag) != lv.list_target:
        return False, "list_mismatch"
    return True, None


def execute_level1b_program(
    lv: Level1BSpec,
    program: list[dict[str, Any]],
    fn_body: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """确定性执行 Level 1B 积木程序 AST，返回完整终态、轨迹与通关判定。"""
    st = ExecState(
        x=lv.start[0],
        y=lv.start[1],
        d=lv.dir,
        var=lv.var_init,
        pen_down=lv.pen_init_down,
    )
    fn_nodes = list(fn_body or [])
    has_end_checks = bool(lv.pen_target or lv.var_target is not None or lv.list_target is not None)
    # 目标 #1113：有终点目标（require_goal=True）的关卡，只要到达终点那一刻全部通关条件
    # （收集品/变量/画笔/列表背包等）已满足，立即停步判赢，避免后续多余循环/存背包破坏达标状态；
    # 仅无终点的纯画笔/终态关（require_goal=False 且有终态校验）需等程序跑完再精确比对（防多画 pen_extra）。
    allow_early_win = (not has_end_checks) or lv.require_goal

    def _consume_step() -> bool:
        if st.steps >= lv.max_steps:
            st.halted = True
            st.halt_reason = "step_limit"
            return False
        st.steps += 1
        return True

    def _do_forward() -> None:
        nx, ny = _ahead_pos(st)
        if nx < 0 or ny < 0 or nx >= lv.w or ny >= lv.h:
            st.bumper_hits += 1
            st.trace.append({"op": "bonk", "x": st.x, "y": st.y, "d": st.d, "reason": "edge"})
            return
        wch = lv.walls.get((nx, ny))
        if wch in HAZARD_CHARS:
            st.halted = True
            st.halt_reason = "water"
            st.trace.append({"op": "bump", "x": st.x, "y": st.y, "d": st.d, "reason": "water", "target": (nx, ny)})
            return
        if wch in BUMPER_CHARS:
            st.bumper_hits += 1
            st.trace.append({"op": "bonk", "x": st.x, "y": st.y, "d": st.d, "reason": "bumper"})
            return
        if (nx, ny) in lv.doors and not st.has_key:
            st.halted = True
            st.halt_reason = "door"
            st.trace.append({"op": "bump", "x": st.x, "y": st.y, "d": st.d, "reason": "door", "target": (nx, ny)})
            return
        if (nx, ny) in lv.bridges and not st.switch_on:
            st.halted = True
            st.halt_reason = "bridge"
            st.trace.append({"op": "bump", "x": st.x, "y": st.y, "d": st.d, "reason": "bridge", "target": (nx, ny)})
            return
        ox, oy = st.x, st.y
        st.x, st.y = nx, ny
        edge = None
        if st.pen_down:
            edge = canon_edge(ox, oy, nx, ny)
            st.drawn_edges.add(edge)
        ev = _apply_tile(lv, st)
        st.trace.append({
            "op": "f", "x": st.x, "y": st.y, "d": st.d,
            "var": st.var, "pen_down": st.pen_down, "edge": edge, "ev": ev,
        })

    def _run_list(nodes: list[dict[str, Any]], call_depth: int, rep_depth: int) -> None:
        for node in nodes:
            if st.halted:
                return
            t = node.get("t")
            if t == "f":
                if not _consume_step():
                    return
                _do_forward()
            elif t == "l":
                if not _consume_step():
                    return
                st.d = (st.d + 3) % 4
                st.trace.append({"op": "l", "x": st.x, "y": st.y, "d": st.d, "var": st.var})
            elif t == "r":
                if not _consume_step():
                    return
                st.d = (st.d + 1) % 4
                st.trace.append({"op": "r", "x": st.x, "y": st.y, "d": st.d, "var": st.var})
            elif t == "set_var":
                if not _consume_step():
                    return
                st.var = max(-99, min(99, int(node.get("val", 0))))
                st.trace.append({"op": "set_var", "x": st.x, "y": st.y, "d": st.d, "var": st.var})
            elif t == "inc_var":
                if not _consume_step():
                    return
                st.var = max(-99, min(99, st.var + int(node.get("delta", 1))))
                st.trace.append({"op": "inc_var", "x": st.x, "y": st.y, "d": st.d, "var": st.var})
            elif t == "dec_var":
                if not _consume_step():
                    return
                st.var = max(-99, min(99, st.var - int(node.get("delta", 1))))
                st.trace.append({"op": "dec_var", "x": st.x, "y": st.y, "d": st.d, "var": st.var})
            elif t == "pen_down":
                if not _consume_step():
                    return
                st.pen_down = True
                st.trace.append({"op": "pen_down", "x": st.x, "y": st.y, "d": st.d, "pen_down": True})
            elif t == "pen_up":
                if not _consume_step():
                    return
                st.pen_down = False
                st.trace.append({"op": "pen_up", "x": st.x, "y": st.y, "d": st.d, "pen_down": False})
            elif t == "list_push":
                if not _consume_step():
                    return
                val = lv.cell_tokens.get((st.x, st.y), f"{st.x},{st.y}")
                st.bag.append(val)
                st.trace.append({"op": "list_push", "x": st.x, "y": st.y, "d": st.d, "pushed": val, "bag": list(st.bag)})
            elif t == "list_step":
                if not _consume_step():
                    return
                if st.list_idx < len(lv.input_list):
                    item = lv.input_list[st.list_idx]
                    st.list_idx += 1
                    if isinstance(item, int):
                        st.var = max(-99, min(99, item))
                        st.trace.append({"op": "list_step", "kind": "num", "val": st.var, "list_idx": st.list_idx, "x": st.x, "y": st.y, "d": st.d})
                    else:
                        cmd = str(item).upper()
                        if cmd == "F":
                            _do_forward()
                        elif cmd == "L":
                            st.d = (st.d + 3) % 4
                            st.trace.append({"op": "list_step", "kind": "L", "list_idx": st.list_idx, "x": st.x, "y": st.y, "d": st.d})
                        elif cmd == "R":
                            st.d = (st.d + 1) % 4
                            st.trace.append({"op": "list_step", "kind": "R", "list_idx": st.list_idx, "x": st.x, "y": st.y, "d": st.d})
                        else:
                            raise ValueError(f"invalid input_list command {item!r}")
                else:
                    st.trace.append({"op": "list_step", "kind": "empty", "list_idx": st.list_idx, "x": st.x, "y": st.y, "d": st.d})
            elif t == "rep":
                nd = rep_depth + 1
                if nd > lv.max_repeat_depth:
                    st.halted = True
                    st.halt_reason = "depth_limit"
                    return
                body = node.get("body") or []
                n = max(1, min(12, int(node.get("n", 2))))
                if not body:
                    continue
                for _ in range(n):
                    _run_list(body, call_depth, nd)
                    if st.halted:
                        return
            elif t == "rep_var":
                nd = rep_depth + 1
                if nd > lv.max_repeat_depth:
                    st.halted = True
                    st.halt_reason = "depth_limit"
                    return
                body = node.get("body") or []
                n = max(0, min(20, st.var))
                if not body or n == 0:
                    continue
                for _ in range(n):
                    _run_list(body, call_depth, nd)
                    if st.halted:
                        return
            elif t == "if":
                if not _consume_step():
                    return
                cond = str(node.get("cond") or "wall_ahead")
                hit = evaluate_sensor(lv, st, cond)
                st.cond_evals += 1
                st.trace.append({"op": "cond", "cond": cond, "hit": hit, "x": st.x, "y": st.y, "d": st.d, "var": st.var})
                if hit:
                    _run_list(node.get("body") or [], call_depth, rep_depth)
            elif t == "ifelse":
                if not _consume_step():
                    return
                cond = str(node.get("cond") or "wall_ahead")
                hit = evaluate_sensor(lv, st, cond)
                st.cond_evals += 1
                st.trace.append({"op": "cond", "cond": cond, "hit": hit, "x": st.x, "y": st.y, "d": st.d, "var": st.var})
                branch = (node.get("then") or []) if hit else (node.get("else") or [])
                _run_list(branch, call_depth, rep_depth)
            elif t == "fn_call":
                if not _consume_step():
                    return
                if call_depth + 1 > lv.max_call_depth:
                    st.halted = True
                    st.halt_reason = "recursion_limit"
                    return
                st.fn_calls += 1
                st.trace.append({"op": "fn_call", "depth": call_depth + 1, "x": st.x, "y": st.y, "d": st.d})
                _run_list(fn_nodes, call_depth + 1, rep_depth)
            else:
                raise ValueError(f"unknown block type {t!r}")

            if not st.halted and allow_early_win:
                ok_now, _ = _check_goals_met(lv, st)
                if ok_now:
                    st.halted = True
                    st.halt_reason = "reached"
                    return

    _run_list(program, call_depth=0, rep_depth=0)

    if st.halt_reason == "reached":
        reached, reason = True, None
    elif st.halted and st.halt_reason is not None:
        reached, reason = False, st.halt_reason
    else:
        reached, reason = _check_goals_met(lv, st)

    return {
        "reached": reached,
        "reason": reason,
        "end": (st.x, st.y),
        "dir": st.d,
        "steps_used": st.steps,
        "bumper_hits": st.bumper_hits,
        "cond_evals": st.cond_evals,
        "fn_calls": st.fn_calls,
        "var": st.var,
        "pen_down": st.pen_down,
        "drawn_edges": sorted(st.drawn_edges),
        "bag": list(st.bag),
        "list_idx": st.list_idx,
        "has_key": st.has_key,
        "switch_on": st.switch_on,
        "trace": st.trace,
    }


def validate_level1b_level(raw: dict[str, Any]) -> dict[str, Any]:
    """严格校验单个 Level 1B 关卡：
    1. 解析与合法性校验；
    2. 必须提供 reference_solution，校验所有积木均在 allow/sensors 白名单内且块数 <= max_blocks / par_blocks；
    3. 执行 reference_solution 必须 100% 通关且未触发步数/深度/递归上限；
    4. 若存在 starter_program（找虫调试关），校验 starter_program 合法但原样执行必须失败（确有真 Bug）。
    """
    lv = parse_level1b(raw)
    ref_prog = raw.get("reference_solution")
    ref_fn = raw.get("reference_fn") or []
    if not ref_prog:
        raise ValueError(f"Level 1B level {lv.title!r} missing reference_solution")

    ast_errs = validate_ast_against_allow(ref_prog, lv)
    if ref_fn:
        if "fn_call" not in lv.allow:
            ast_errs.append("reference_fn provided without 'fn_call' in allow")
        ast_errs.extend(validate_ast_against_allow(ref_fn, lv))
    if ast_errs:
        raise ValueError("reference_solution invalid: " + "; ".join(ast_errs))

    total_blocks = count_ast_blocks(ref_prog) + count_ast_blocks(ref_fn)
    if total_blocks > lv.max_blocks:
        raise ValueError(f"reference_solution blocks={total_blocks} > max_blocks={lv.max_blocks}")
    if lv.par_blocks is not None and total_blocks > lv.par_blocks:
        raise ValueError(f"reference_solution blocks={total_blocks} > par_blocks={lv.par_blocks}")

    sim = execute_level1b_program(lv, ref_prog, ref_fn)
    if not sim["reached"]:
        raise ValueError(
            f"reference_solution failed for {lv.title!r}: reason={sim['reason']} "
            f"end={sim['end']} var={sim['var']} bag={sim['bag']} drawn={len(sim['drawn_edges'])}"
        )

    starter_prog = raw.get("starter_program")
    starter_fn = raw.get("starter_fn") or []
    starter_sim = None
    if starter_prog is not None:
        s_errs = validate_ast_against_allow(starter_prog, lv)
        if starter_fn:
            s_errs.extend(validate_ast_against_allow(starter_fn, lv))
        if s_errs:
            raise ValueError("starter_program invalid: " + "; ".join(s_errs))
        starter_sim = execute_level1b_program(lv, starter_prog, starter_fn)
        if starter_sim["reached"]:
            raise ValueError(f"debug level {lv.title!r} starter_program already passes without fixing")

    return {
        "solvable": True,
        "min_blocks": total_blocks,
        "within_max": total_blocks <= lv.max_blocks,
        "within_par": True if lv.par_blocks is None else total_blocks <= lv.par_blocks,
        "sim": sim,
        "starter_sim": starter_sim,
    }
