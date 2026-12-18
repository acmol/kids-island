#!/usr/bin/env python3
"""block_maze 自动化求解器与关卡校验工具。

规则与 templates_src/block_maze.src.html 保持严格一致：
- 状态：(x, y, d, collect_mask, has_key, switch_on)
- 障碍：#（墙）、R（石头）、W（水洼）、T（树桩）均不可通行
- 收集：*（需全部收集后再到终点 G 才通关）
- 机关：K 拾取钥匙开所有 D 锁门；A/B 成对传送门瞬间传送；P 踩踏开关放下所有 X 断桥
- 循环积木求解：通过动态规划把最短指令序列折叠为合法的 block_maze 积木树（允许单层 repeat×2..8）
"""
from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))  # N, E, S, W
DIR_NAME = {"N": 0, "E": 1, "S": 2, "W": 3}
WALL_CHARS = {"#", "R", "W", "T"}


@dataclass(frozen=True)
class ParsedLevel:
    w: int
    h: int
    walls: dict[tuple[int, int], str]
    start: tuple[int, int]
    goal: tuple[int, int]
    dir: int
    items: tuple[tuple[int, int], ...]
    item_index: dict[tuple[int, int], int]
    keys: frozenset[tuple[int, int]]
    doors: frozenset[tuple[int, int]]
    portal_map: dict[tuple[int, int], tuple[int, int]]
    switches: frozenset[tuple[int, int]]
    bridges: frozenset[tuple[int, int]]
    allow: tuple[str, ...]
    max_blocks: int
    par_blocks: int | None
    title: str = ""


def parse_level(raw: dict[str, Any]) -> ParsedLevel:
    rows = [str(r) for r in raw["map"]]
    w = max(len(r) for r in rows)
    rows = [r.ljust(w, "#") for r in rows]
    walls: dict[tuple[int, int], str] = {}
    start = goal = None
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
    if start is None or goal is None:
        raise ValueError("level missing S or G")
    portal_map: dict[tuple[int, int], tuple[int, int]] = {}
    for pk, pts in portals.items():
        if len(pts) == 2:
            portal_map[pts[0]] = pts[1]
            portal_map[pts[1]] = pts[0]
        elif len(pts) not in (0, 2):
            raise ValueError(f"portal {pk} must appear in pair (got {len(pts)})")
    allow = list(raw.get("allow") or ["forward"])
    if "forward" not in allow:
        allow.insert(0, "forward")
    max_b = int(raw.get("max_blocks", 10))
    par_b = int(raw["par_blocks"]) if raw.get("par_blocks") is not None else None
    return ParsedLevel(
        w=w, h=len(rows), walls=walls, start=start, goal=goal,
        dir=DIR_NAME.get(raw.get("dir", "E"), 1),
        items=tuple(items), item_index=item_index,
        keys=frozenset(keys), doors=frozenset(doors), portal_map=portal_map,
        switches=frozenset(switches), bridges=frozenset(bridges),
        allow=tuple(allow), max_blocks=max_b, par_blocks=par_b,
        title=str(raw.get("title", "")),
    )


def _apply_tile(lv: ParsedLevel, x: int, y: int, mask: int, has_key: bool, switch_on: bool):
    pos = (x, y)
    if pos in lv.item_index:
        mask |= 1 << lv.item_index[pos]
    if pos in lv.keys:
        has_key = True
    if pos in lv.switches:
        switch_on = True
    if pos in lv.portal_map:
        x, y = lv.portal_map[pos]
        pos2 = (x, y)
        if pos2 in lv.item_index:
            mask |= 1 << lv.item_index[pos2]
        if pos2 in lv.keys:
            has_key = True
        if pos2 in lv.switches:
            switch_on = True
    return x, y, mask, has_key, switch_on


def simulate_actions(lv: ParsedLevel, actions: str) -> dict[str, Any]:
    """按前端完全相同的规则模拟展开后的动作字符串（由 f/l/r 组成）。"""
    x, y, d = lv.start[0], lv.start[1], lv.dir
    mask, has_key, switch_on = 0, False, False
    all_mask = (1 << len(lv.items)) - 1
    used_portal = False
    opened_door = False
    crossed_bridge = False
    for idx, ch in enumerate(actions):
        if ch == "l":
            d = (d + 3) % 4
        elif ch == "r":
            d = (d + 1) % 4
        elif ch == "f":
            nx, ny = x + DIRS[d][0], y + DIRS[d][1]
            if nx < 0 or ny < 0 or nx >= lv.w or ny >= lv.h:
                return {"reached": False, "bump": idx, "reason": "edge", "end": (x, y)}
            if (nx, ny) in lv.walls:
                return {"reached": False, "bump": idx, "reason": "wall", "end": (x, y)}
            if (nx, ny) in lv.doors and not has_key:
                return {"reached": False, "bump": idx, "reason": "door", "end": (x, y)}
            if (nx, ny) in lv.bridges and not switch_on:
                return {"reached": False, "bump": idx, "reason": "bridge", "end": (x, y)}
            if (nx, ny) in lv.doors and has_key:
                opened_door = True
            if (nx, ny) in lv.bridges and switch_on:
                crossed_bridge = True
            if (nx, ny) in lv.portal_map:
                used_portal = True
            x, y, mask, has_key, switch_on = _apply_tile(lv, nx, ny, mask, has_key, switch_on)
        else:
            raise ValueError(f"unknown action {ch!r}")
        if (x, y) == lv.goal and mask == all_mask:
            return {
                "reached": True, "bump": -1, "reason": None, "end": (x, y),
                "used_portal": used_portal, "opened_door": opened_door, "crossed_bridge": crossed_bridge,
                "steps_used": idx + 1,
            }
    return {
        "reached": (x, y) == lv.goal and mask == all_mask,
        "bump": -1,
        "reason": "missing_items" if (x, y) == lv.goal and mask != all_mask else "short",
        "end": (x, y),
        "used_portal": used_portal, "opened_door": opened_door, "crossed_bridge": crossed_bridge,
        "steps_used": len(actions),
    }


def solve_shortest_actions(lv: ParsedLevel) -> str | None:
    """全状态 BFS，返回仅使用 lv.allow 允许动作的最短解（字符串 f/l/r）。"""
    allowed_moves = []
    if "forward" in lv.allow:
        allowed_moves.append("f")
    if "left" in lv.allow:
        allowed_moves.append("l")
    if "right" in lv.allow:
        allowed_moves.append("r")
    all_mask = (1 << len(lv.items)) - 1
    start_state = (lv.start[0], lv.start[1], lv.dir, 0, False, False)
    q = deque([(start_state, "")])
    seen = {start_state}
    while q:
        (x, y, d, mask, has_key, switch_on), path = q.popleft()
        if (x, y) == lv.goal and mask == all_mask:
            return path
        for mv in allowed_moves:
            if mv == "l":
                ns = (x, y, (d + 3) % 4, mask, has_key, switch_on)
            elif mv == "r":
                ns = (x, y, (d + 1) % 4, mask, has_key, switch_on)
            else:
                nx, ny = x + DIRS[d][0], y + DIRS[d][1]
                if nx < 0 or ny < 0 or nx >= lv.w or ny >= lv.h:
                    continue
                if (nx, ny) in lv.walls:
                    continue
                if (nx, ny) in lv.doors and not has_key:
                    continue
                if (nx, ny) in lv.bridges and not switch_on:
                    continue
                nx, ny, nmask, nkey, nsw = _apply_tile(lv, nx, ny, mask, has_key, switch_on)
                ns = (nx, ny, d, nmask, nkey, nsw)
            if ns not in seen:
                seen.add(ns)
                q.append((ns, path + mv))
    return None


def compress_to_blocks(actions: str, allow_repeat: bool) -> tuple[int, str]:
    """用动态规划把动作序列压缩为最少块数的 block_maze 合法积木程序（单层 repeat 2..8）。"""
    n = len(actions)
    if not allow_repeat:
        return n, actions.upper()
    dp_cost = [10**9] * (n + 1)
    dp_code = [""] * (n + 1)
    dp_cost[0] = 0
    for i in range(n):
        if dp_cost[i] + 1 < dp_cost[i + 1]:
            dp_cost[i + 1] = dp_cost[i] + 1
            dp_code[i + 1] = dp_code[i] + actions[i].upper()
        for pat_len in range(1, min(9, n - i + 1)):
            pat = actions[i:i + pat_len]
            for rep in range(2, 9):
                end = i + pat_len * rep
                if end > n:
                    break
                if actions[i:end] != pat * rep:
                    break
                cand_cost = dp_cost[i] + 1 + pat_len
                if cand_cost < dp_cost[end]:
                    dp_cost[end] = cand_cost
                    dp_code[end] = dp_code[i] + f"R{rep}({pat.upper()})"
    return dp_cost[n], dp_code[n]


def solve_best_program(lv: ParsedLevel) -> dict[str, Any]:
    """求最短动作解并计算最优积木数（含允许结尾多余动作被提前到达终点截断的循环模式，例如 R3(FFFR)）。"""
    actions = solve_shortest_actions(lv)
    if actions is None:
        return {"solvable": False}
    allow_rep = "repeat" in lv.allow
    best_blocks, best_code = compress_to_blocks(actions, allow_rep)
    # 若允许 repeat，也检查把路径末尾补上 1~2 个无害旋转后提前抵达终点的经典对称循环（如 R3(FFFR) / R3(FRFL)）
    if allow_rep:
        for tail in ("l", "r", "fl", "fr"):
            cand_actions = actions + tail
            sim = simulate_actions(lv, cand_actions)
            if sim["reached"]:
                b, c = compress_to_blocks(cand_actions, True)
                if b < best_blocks:
                    best_blocks, best_code = b, c
    sim = simulate_actions(lv, actions)
    return {
        "solvable": True,
        "actions": actions,
        "min_steps": len(actions),
        "min_blocks": best_blocks,
        "program": best_code,
        "max_blocks": lv.max_blocks,
        "par_blocks": lv.par_blocks,
        "within_max": best_blocks <= lv.max_blocks,
        "within_par": True if lv.par_blocks is None else best_blocks <= lv.par_blocks,
        "sim": sim,
    }


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    mod = json.loads((root / "courses" / "island" / "weeks" / "block_maze.json").read_text("utf-8"))
    total = 0
    failed = 0
    for w in mod["weeks"]:
        for les in w["lessons"]:
            print(f"\n=== {les['id']} ({les['title']}) ===")
            for idx, raw in enumerate(les["args"]["levels"], 1):
                total += 1
                lv = parse_level(raw)
                res = solve_best_program(lv)
                ok = res.get("solvable") and res.get("within_max") and res.get("within_par")
                status = "OK" if ok else "FAIL"
                if not ok:
                    failed += 1
                print(
                    f"  [{status}] L{idx} {lv.title}: steps={res.get('min_steps')} "
                    f"blocks={res.get('min_blocks')}/{lv.max_blocks} (par={lv.par_blocks}) "
                    f"prog={res.get('program')}"
                )
    print(f"\nTotal levels checked: {total}, failed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
