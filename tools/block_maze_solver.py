#!/usr/bin/env python3
"""block_maze 自动化求解器与关卡校验工具。

规则与 templates_src/block_maze.src.html 保持严格一致：
- 状态：(x, y, d, collect_mask, has_key, switch_on)
- 实心挡板（Bumper）：#（墙）、R（石头）、T（树桩）与地图边界——撞上原地停住不失败，继续执行下一条指令（可供 repeat 借力对齐）
- 危险障碍（Hazard）：W（小水洼）——踩入立即中断失败
- 收集：*（需全部收集后再到终点 G 才通关）
- 机关：K 拾取钥匙开所有 D 锁门（未拿钥匙撞 D 失败）；A/B 成对传送门瞬间传送；P 踩踏开关放下所有 X 断桥（未踩开关撞 X 失败）
- 最省积木求解：结合最短路径 DP 折叠 + 借力挡板循环最优解搜索（支持单层 repeat×2..8）
"""
from __future__ import annotations

import heapq
import itertools
import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))  # N, E, S, W
DIR_NAME = {"N": 0, "E": 1, "S": 2, "W": 3}
BUMPER_CHARS = {"#", "R", "T"}
HAZARD_CHARS = {"W"}
WALL_CHARS = BUMPER_CHARS | HAZARD_CHARS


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
    allow_nested_repeat: bool = False
    max_repeat_depth: int = 0
    max_steps: int = 120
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
    has_rep = "repeat" in allow
    if has_rep:
        if isinstance(raw.get("allow_nested_repeat"), bool):
            allow_nested = raw["allow_nested_repeat"]
        elif raw.get("max_repeat_depth") is not None:
            allow_nested = int(raw["max_repeat_depth"]) > 1
        else:
            allow_nested = True
        max_rep_depth = max(2, min(4, int(raw.get("max_repeat_depth", 3)))) if allow_nested else 1
    else:
        allow_nested = False
        max_rep_depth = 0
    max_steps = max(16, min(500, int(raw.get("max_steps", 120))))
    return ParsedLevel(
        w=w, h=len(rows), walls=walls, start=start, goal=goal,
        dir=DIR_NAME.get(raw.get("dir", "E"), 1),
        items=tuple(items), item_index=item_index,
        keys=frozenset(keys), doors=frozenset(doors), portal_map=portal_map,
        switches=frozenset(switches), bridges=frozenset(bridges),
        allow=tuple(allow), max_blocks=max_b, par_blocks=par_b,
        allow_nested_repeat=allow_nested, max_repeat_depth=max_rep_depth, max_steps=max_steps,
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
    bumper_hits = 0
    for idx, ch in enumerate(actions):
        if ch == "l":
            d = (d + 3) % 4
        elif ch == "r":
            d = (d + 1) % 4
        elif ch == "f":
            nx, ny = x + DIRS[d][0], y + DIRS[d][1]
            if nx < 0 or ny < 0 or nx >= lv.w or ny >= lv.h:
                bumper_hits += 1
                continue
            wch = lv.walls.get((nx, ny))
            if wch in HAZARD_CHARS:
                return {
                    "reached": False, "bump": idx, "reason": "water", "end": (x, y),
                    "bumper_hits": bumper_hits,
                }
            if wch in BUMPER_CHARS:
                bumper_hits += 1
                continue
            if (nx, ny) in lv.doors and not has_key:
                return {
                    "reached": False, "bump": idx, "reason": "door", "end": (x, y),
                    "bumper_hits": bumper_hits,
                }
            if (nx, ny) in lv.bridges and not switch_on:
                return {
                    "reached": False, "bump": idx, "reason": "bridge", "end": (x, y),
                    "bumper_hits": bumper_hits,
                }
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
                "bumper_hits": bumper_hits, "steps_used": idx + 1,
            }
    return {
        "reached": (x, y) == lv.goal and mask == all_mask,
        "bump": -1,
        "reason": "missing_items" if (x, y) == lv.goal and mask != all_mask else "short",
        "end": (x, y),
        "used_portal": used_portal, "opened_door": opened_door, "crossed_bridge": crossed_bridge,
        "bumper_hits": bumper_hits, "steps_used": len(actions),
    }


def _allowed_basic(lv: ParsedLevel) -> list[str]:
    allowed_moves = []
    if "forward" in lv.allow:
        allowed_moves.append("f")
    if "left" in lv.allow:
        allowed_moves.append("l")
    if "right" in lv.allow:
        allowed_moves.append("r")
    return allowed_moves


def solve_shortest_actions(lv: ParsedLevel) -> str | None:
    """全状态 BFS，返回仅使用 lv.allow 允许动作的最短解（字符串 f/l/r）。"""
    allowed_moves = _allowed_basic(lv)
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


def _step_state(lv: ParsedLevel, state: tuple[int, int, int, int, bool, bool], ch: str):
    """单步转移（含实心挡板原地停住不失败）；若遇危险障碍返回 None。"""
    x, y, d, mask, has_key, switch_on = state
    if ch == "l":
        return (x, y, (d + 3) % 4, mask, has_key, switch_on)
    if ch == "r":
        return (x, y, (d + 1) % 4, mask, has_key, switch_on)
    nx, ny = x + DIRS[d][0], y + DIRS[d][1]
    if nx < 0 or ny < 0 or nx >= lv.w or ny >= lv.h:
        return state
    wch = lv.walls.get((nx, ny))
    if wch in HAZARD_CHARS:
        return None
    if wch in BUMPER_CHARS:
        return state
    if (nx, ny) in lv.doors and not has_key:
        return None
    if (nx, ny) in lv.bridges and not switch_on:
        return None
    nx, ny, nmask, nkey, nsw = _apply_tile(lv, nx, ny, mask, has_key, switch_on)
    return (nx, ny, d, nmask, nkey, nsw)


def _gen_repeat_patterns(allowed: list[str], max_len: int) -> list[str]:
    pats: list[str] = []
    for length in range(1, max_len + 1):
        for tup in itertools.product(allowed, repeat=length):
            p = "".join(tup)
            if "f" not in p:
                continue
            if "lr" in p or "rl" in p or "lll" in p or "rrr" in p:
                continue
            pats.append(p)
    return pats


def solve_min_blocks_with_bumpers(
    lv: ParsedLevel,
    upper_bound: int,
    max_pat_len: int = 5,
) -> tuple[int, str, str] | None:
    """支持“实心挡板借力对齐”的最省积木求解：
    1) 先检查单循环 R_n(pat)（pat 长度 1..max_pat_len，n=2..8），极速命中借力巧解如 R3(FFFR) / R3(FFRFL)；
    2) 再在块数上界内运行 Dijkstra（动作 f/l/r + 循环宏 len<=4），寻找组合型最省积木解。
    """
    allowed = _allowed_basic(lv)
    all_mask = (1 << len(lv.items)) - 1
    start_state = (lv.start[0], lv.start[1], lv.dir, 0, False, False)

    best: tuple[int, int, str, str] | None = None  # (blocks, steps, code, expanded_actions)

    # 1) 快速扫描单循环 R_n(pat)（允许 pat 长度到 5，如 R3(FFRFL)）
    for pat in _gen_repeat_patterns(allowed, max_pat_len):
        cost = 1 + len(pat)
        if cost >= upper_bound and (best is None or cost >= best[0]):
            continue
        cur = start_state
        steps = 0
        ok = True
        for rep in range(1, 9):
            for ch in pat:
                nxt = _step_state(lv, cur, ch)
                if nxt is None:
                    ok = False
                    break
                cur = nxt
                steps += 1
                if (cur[0], cur[1]) == lv.goal and cur[3] == all_mask:
                    if rep >= 2:
                        code = f"R{rep}({pat.upper()})"
                        cand = (cost, steps, code, pat * rep)
                        if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                            best = cand
                    ok = False
                    break
            if not ok:
                break

    bound = min(upper_bound, best[0] if best else upper_bound)

    # 2) 在块数上界内跑宏边 Dijkstra（len<=4 的循环宏 + 单步）
    if bound > 2:
        macro_pats = _gen_repeat_patterns(allowed, 4)
        dist: dict[tuple[int, int, int, int, bool, bool], tuple[int, int]] = {start_state: (0, 0)}
        pq: list[tuple[int, int, str, str, tuple[int, int, int, int, bool, bool]]] = [
            (0, 0, "", "", start_state)
        ]
        while pq:
            blocks, steps, code, actions, st = heapq.heappop(pq)
            if blocks >= bound:
                break
            if dist.get(st, (10**9, 10**9)) < (blocks, steps):
                continue
            if (st[0], st[1]) == lv.goal and st[3] == all_mask:
                cand = (blocks, steps, code, actions)
                if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                    best = cand
                    bound = best[0]
                continue
            # 单步边
            if blocks + 1 < bound:
                for mv in allowed:
                    ns = _step_state(lv, st, mv)
                    if ns is None or ns == st:
                        continue
                    nc = (blocks + 1, steps + 1)
                    if nc < dist.get(ns, (10**9, 10**9)):
                        dist[ns] = nc
                        heapq.heappush(pq, (nc[0], nc[1], code + mv.upper(), actions + mv, ns))
            # 循环宏边
            for pat in macro_pats:
                m_blocks = blocks + 1 + len(pat)
                if m_blocks >= bound:
                    continue
                cur = st
                m_steps = steps
                for rep in range(1, 9):
                    hit_fatal = False
                    reached = False
                    for ch in pat:
                        nxt = _step_state(lv, cur, ch)
                        if nxt is None:
                            hit_fatal = True
                            break
                        cur = nxt
                        m_steps += 1
                        if (cur[0], cur[1]) == lv.goal and cur[3] == all_mask:
                            reached = True
                            break
                    if hit_fatal:
                        break
                    if rep >= 2:
                        nc = (m_blocks, m_steps)
                        if reached:
                            cand = (m_blocks, m_steps, code + f"R{rep}({pat.upper()})", actions + pat * rep)
                            if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                                best = cand
                                bound = best[0]
                            break
                        if cur != st and nc < dist.get(cur, (10**9, 10**9)):
                            dist[cur] = nc
                            heapq.heappush(
                                pq,
                                (m_blocks, m_steps, code + f"R{rep}({pat.upper()})", actions + pat * rep, cur),
                            )
                    elif reached:
                        break

    if best is None:
        return None
    return best[0], best[2], best[3]


def compress_to_blocks_nested(actions: str, max_depth: int = 3) -> tuple[int, str]:
    """区间 DP：将动作序列压缩为允许嵌套 repeat(2..8)（最深 max_depth 层）的最少积木程序。"""
    n = len(actions)
    if max_depth <= 0 or n == 0:
        return n, actions.upper()
    if max_depth == 1:
        return compress_to_blocks(actions, allow_repeat=True)

    memo: dict[tuple[int, int, int], tuple[int, str]] = {}

    def dp(l: int, r: int, depth: int) -> tuple[int, str]:
        key = (l, r, depth)
        if key in memo:
            return memo[key]
        seg = actions[l:r]
        length = r - l
        if length == 1 or depth == 0:
            res = (length, seg.upper())
            memo[key] = res
            return res
        best_cost = length
        best_code = seg.upper()
        # 整段重复
        for rep in range(2, 9):
            if length % rep != 0:
                continue
            unit = length // rep
            if seg == seg[:unit] * rep:
                sc, scode = dp(l, l + unit, depth - 1)
                if 1 + sc < best_cost:
                    best_cost = 1 + sc
                    best_code = f"R{rep}({scode})"
        # 区间切分
        for mid in range(l + 1, r):
            lc, lcode = dp(l, mid, depth)
            if lc >= best_cost:
                continue
            rc, rcode = dp(mid, r, depth)
            if lc + rc < best_cost:
                best_cost = lc + rc
                best_code = lcode + rcode
        res = (best_cost, best_code)
        memo[key] = res
        return res

    return dp(0, n, max_depth)


def expand_program(code: str, max_depth: int = 3, max_steps: int = 120) -> dict[str, Any]:
    """解析并展开形如 R4(R5(F)R) 的积木程序，严格执行嵌套深度与总步数保护。"""
    s = code.strip().upper()
    pos = 0
    blocks = 0

    def parse_list() -> list[Any]:
        nonlocal pos, blocks
        items: list[Any] = []
        while pos < len(s) and s[pos] != ")":
            ch = s[pos]
            if ch == "R" and pos + 2 < len(s) and s[pos + 1].isdigit() and s[pos + 2] == "(":
                n = int(s[pos + 1])
                if n < 2 or n > 8:
                    raise ValueError(f"repeat count out of range: {n}")
                pos += 3
                blocks += 1
                body = parse_list()
                if pos >= len(s) or s[pos] != ")":
                    raise ValueError("unclosed repeat '('")
                pos += 1
                items.append(("rep", n, body))
            elif ch in ("F", "L", "R"):
                pos += 1
                blocks += 1
                items.append(("op", ch.lower()))
            else:
                raise ValueError(f"unexpected token at {pos}: {s[pos:]!r}")
        return items

    ast = parse_list()
    if pos != len(s):
        raise ValueError(f"unexpected trailing token at {pos}: {s[pos:]!r}")

    out: list[str] = []
    truncated = False
    limit_reason: str | None = None
    max_depth_seen = 0

    def walk(items: list[Any], depth: int) -> None:
        nonlocal truncated, limit_reason, max_depth_seen
        for node in items:
            if truncated:
                return
            if node[0] == "rep":
                nd = depth + 1
                if nd > max_depth_seen:
                    max_depth_seen = nd
                if nd > max_depth:
                    truncated = True
                    limit_reason = "depth"
                    return
                if not node[2]:
                    continue
                for _ in range(node[1]):
                    walk(node[2], nd)
                    if truncated:
                        return
            else:
                if len(out) >= max_steps:
                    truncated = True
                    limit_reason = "steps"
                    return
                out.append(node[1])

    walk(ast, 0)
    return {
        "actions": "".join(out),
        "truncated": truncated,
        "limit_reason": limit_reason,
        "max_depth_seen": max_depth_seen,
        "blocks": blocks,
    }


def solve_best_program(lv: ParsedLevel) -> dict[str, Any]:
    """求最短动作解并计算最优积木数（含嵌套循环、实心挡板借力对齐与对称循环截断）。"""
    actions = solve_shortest_actions(lv)
    if actions is None:
        return {"solvable": False}
    allow_rep = "repeat" in lv.allow
    single_blocks, single_code = compress_to_blocks(actions, allow_rep)
    best_blocks, best_code, best_actions = single_blocks, single_code, actions
    if allow_rep:
        tails = ("", "l", "r", "fl", "fr", "ff", "ffr", "ffl", "fffr", "fffl")
        for tail in tails:
            cand_actions = actions + tail
            sim_t = simulate_actions(lv, cand_actions)
            if not sim_t["reached"]:
                continue
            b1, c1 = compress_to_blocks(cand_actions, True)
            if b1 < single_blocks:
                single_blocks = b1
            if b1 < best_blocks:
                best_blocks, best_code, best_actions = b1, c1, cand_actions
            if lv.allow_nested_repeat and lv.max_repeat_depth >= 2:
                bn, cn = compress_to_blocks_nested(cand_actions, lv.max_repeat_depth)
                if bn < best_blocks:
                    best_blocks, best_code, best_actions = bn, cn, cand_actions
        bumper_opt = solve_min_blocks_with_bumpers(lv, upper_bound=best_blocks)
        if bumper_opt is not None and bumper_opt[0] < best_blocks:
            best_blocks, best_code, best_actions = bumper_opt
    sim = simulate_actions(lv, best_actions)
    assert sim["reached"], f"best program failed simulation for {lv.title}: {best_code}"
    return {
        "solvable": True,
        "actions": actions,
        "best_actions": best_actions,
        "min_steps": len(actions),
        "min_blocks": best_blocks,
        "single_loop_min_blocks": single_blocks,
        "program": best_code,
        "max_blocks": lv.max_blocks,
        "par_blocks": lv.par_blocks,
        "within_max": best_blocks <= lv.max_blocks,
        "within_par": True if lv.par_blocks is None else best_blocks <= lv.par_blocks,
        "sim": sim,
    }


def main() -> int:
    import sys

    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from backend.app.block_maze_level1b import is_level1b_level, validate_level1b_level

    pack_files = [root / "courses" / "island" / "weeks" / "block_maze.json"]
    g35_file = root / "courses" / "island" / "weeks" / "block_maze_g35.json"
    if g35_file.is_file():
        pack_files.append(g35_file)

    total = 0
    failed = 0
    for pack_path in pack_files:
        mod = json.loads(pack_path.read_text("utf-8"))
        for w in mod["weeks"]:
            for les in w["lessons"]:
                print(f"\n=== {les['id']} ({les['title']}) ===")
                for idx, raw in enumerate(les["args"]["levels"], 1):
                    total += 1
                    if is_level1b_level(raw):
                        try:
                            res = validate_level1b_level(raw)
                            sim = res["sim"]
                            print(
                                f"  [OK] L{idx} {raw.get('title', '')}: mode={raw.get('mode', 'level1b')} "
                                f"steps={sim['steps_used']} blocks={res['min_blocks']}/{raw.get('max_blocks')} "
                                f"var={sim['var']} pen={len(sim['drawn_edges'])} bag={sim['bag']}"
                            )
                        except Exception as exc:  # noqa: BLE001
                            failed += 1
                            print(f"  [FAIL] L{idx} {raw.get('title', '')}: {exc}")
                        continue
                    lv = parse_level(raw)
                    res = solve_best_program(lv)
                    ok = res.get("solvable") and res.get("within_max") and res.get("within_par")
                    status = "OK" if ok else "FAIL"
                    if not ok:
                        failed += 1
                    bh = res.get("sim", {}).get("bumper_hits", 0)
                    bh_txt = f" bonks={bh}" if bh else ""
                    print(
                        f"  [{status}] L{idx} {lv.title}: steps={res.get('min_steps')} "
                        f"blocks={res.get('min_blocks')}/{lv.max_blocks} (par={lv.par_blocks}){bh_txt} "
                        f"prog={res.get('program')}"
                    )
    print(f"\nTotal levels checked: {total}, failed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
