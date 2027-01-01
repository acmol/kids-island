#!/usr/bin/env python3
"""小小AI启蒙岛 block_maze 执行引擎语义与全量关卡状态机防复发守卫（目标 #1117 · BMS1~BMS6 严格零债务）。

复盘近 14 天内 `block_maze` 四次重复故障（#930/#1034/#1066/#1113）及首期 #1082（BM1~BM8）护栏盲区：
首期 BM1~BM8 聚焦 DOM 拖拽协议、CSS 高度、SVG 对比度与静态枚举，未对执行引擎运行时语义建立行为级不变量，
导致 Level 1B 中 `has_end_checks` 误把 `var_target`/`list_target`（有终点关）纳入禁用即时判赢，引发 #1113
（到达终点已达标仍续跑多余循环并污染背包判错）。

本守卫建立 6 条行为执行 + 静态同构门禁（严格零债务，CI 必跑）：
- BMS1 (`BMS1_GOAL_ARRIVAL_INSTANT_WIN_ALL_80_LEVELS`):
  全仓全部 `block_maze` 有终点关卡（56 Classic + 18 `require_goal=True` Level 1B）到达终点且条件全部满足时
  必须立即停步判赢：追加多余移动/转向/存背包/变量修改/双倍程序/末位循环过量迭代绝不倒退判错，步数与终态锁死
  在首次达标瞬间；同时校验 Classic 56 关在 Classic 与 Level 1B 解释器上的行为等价性。
- BMS2 (`BMS2_END_CONDITION_AND_PURE_PEN_STRICTNESS`):
  全量 6 个 `require_goal=False` 纯画笔关保持程序结束精确比对（BFS 自动寻找未画合法边落笔必判 `pen_extra`，
  缺画必判 `pen_mismatch`）；全部找虫关 `starter_program` 必败；有前置条件关卡未达标到终点绝不误放行
  （`missing_items`/`var_mismatch`/`list_mismatch`），先路过未达标终点再完成条件折返终点必在二次到达瞬间判赢。
- BMS3 (`BMS3_HAZARD_BOUNDARY_AND_RESOURCE_GUARDS`):
  全量物理与安全状态机边界校验：越界/实心挡板(`#`/`R`/`T`)非致命 `bonk` 停原位续跑；水洼(`W`)/无钥匙锁门(`D`)/
  未开断桥(`X`)立即致命中断且后续指令不执行；传送门(`A`/`B`)原子传送并触发落点格效果；`step_limit`/
  `depth_limit`(`rep` & `rep_var`)/`recursion_limit`(`fn_call`)/变量钳位 `[-99,99]`/`rep_var(var<=0)` 零次安全跳过。
- BMS4 (`BMS4_FRONTEND_BACKEND_SEMANTIC_ISOMORPHISM`):
  前后端解释器语义契约同构：前端 `executeLevel1B` 与后端 `execute_level1b_program` 同构实现 `allowEarlyWin`/
  `allow_early_win`（`requireGoal` 门控）、Classic `simulate` 循环内即时判赢、`checkGoals1B` 与 `_check_goals_met`
  五项失败原因优先级一致（`missing_items` -> `short` -> `pen_extra`/`pen_mismatch` -> `var_mismatch` -> `list_mismatch`），
  且 `templates/block_maze.html` 与源码字节一致。
- BMS5 (`BMS5_ALL_LEVELS_DISCOVERY_AND_SOLVABILITY`):
  动态扫描全仓 `courses/**/*.json`（禁硬编码子集）所有 `block_maze` 子关，强检总量 >= 80 且 100% 可解、满足
  `max_blocks`/`par_blocks` 与 Level 1B 校验器。
- BMS6 (`BMS6_CI_WIRING_AND_E2E_HYGIENE`):
  护栏自完备与 CI 接线：强检 `.github/workflows/backend-tests.yml` 已接线本守卫、必检文档与测试套件完整存在、
  且目标 #1117 前端差分 E2E 零 `wait_for_timeout`（严格遵守 V25）。
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import re
import sys
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_RULES: tuple[str, ...] = (
    "BMS1_GOAL_ARRIVAL_INSTANT_WIN_ALL_80_LEVELS",
    "BMS2_END_CONDITION_AND_PURE_PEN_STRICTNESS",
    "BMS3_HAZARD_BOUNDARY_AND_RESOURCE_GUARDS",
    "BMS4_FRONTEND_BACKEND_SEMANTIC_ISOMORPHISM",
    "BMS5_ALL_LEVELS_DISCOVERY_AND_SOLVABILITY",
    "BMS6_CI_WIRING_AND_E2E_HYGIENE",
)

REQUIRED_FILES: tuple[str, ...] = (
    "tools/check_block_maze_semantics_guardrails.py",
    "backend/app/block_maze_level1b.py",
    "tools/block_maze_solver.py",
    "templates_src/block_maze.src.html",
    "templates/block_maze.html",
    "templates_src/kit.css",
    "templates_src/kit.js",
    "backend/tests/test_goal1117_block_maze_semantics_guardrails.py",
    "frontend_tests/test_goal1117_block_maze_semantics_e2e.py",
    "docs/postmortems/goal-1117-block-maze-semantics-reflection.md",
    "docs/acceptance/goal-1117-block-maze-semantics-guardrails.md",
    ".github/workflows/backend-tests.yml",
)

DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))  # N, E, S, W


@dataclass
class Finding:
    rule: str
    finding_id: str
    path: str
    line: int
    message: str
    details: dict[str, Any] | None = None


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _line_no(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _load_py_module(path: Path, prefix: str) -> Any:
    resolved = path.resolve()
    mod_name = f"_{prefix}_{abs(hash(str(resolved)))}"
    spec = importlib.util.spec_from_file_location(mod_name, str(resolved))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 Python 模块: {resolved}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _extract_js_function(src: str, func_name: str) -> tuple[str | None, int]:
    m = re.search(rf"\bfunction\s+{re.escape(func_name)}\s*\([^)]*\)\s*\{{", src)
    if not m:
        return None, 1
    start_brace = m.end() - 1
    depth = 0
    i = start_brace
    n = len(src)
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[m.start() : i + 1], _line_no(src, m.start())
        i += 1
    return None, _line_no(src, m.start())


def _extract_py_function(src: str, func_name: str) -> tuple[str | None, int]:
    m = re.search(rf"^def\s+{re.escape(func_name)}\s*\(", src, re.M)
    if not m:
        return None, 1
    start = m.start()
    rest = src[m.end() :]
    m_next = re.search(r"^(?:def|class)\s+\w+", rest, re.M)
    end = m.end() + m_next.start() if m_next else len(src)
    return src[start:end], _line_no(src, start)


def discover_all_block_maze_levels(root: Path) -> list[tuple[str, str, int, dict[str, Any]]]:
    """动态扫描全仓 courses/**/*.json，返回 (rel_path, lesson_id, sub_idx, raw_level)。"""
    courses_dir = root / "courses"
    found: list[tuple[str, str, int, dict[str, Any]]] = []
    if not courses_dir.is_dir():
        return found

    def _walk(obj: Any, rel_p: str) -> None:
        if isinstance(obj, dict):
            if obj.get("template") == "block_maze":
                lid = str(obj.get("id") or "unknown")
                for idx, lv in enumerate((obj.get("args") or {}).get("levels") or []):
                    if isinstance(lv, dict):
                        found.append((rel_p, lid, idx, lv))
            for v in obj.values():
                _walk(v, rel_p)
        elif isinstance(obj, list):
            for it in obj:
                _walk(it, rel_p)

    for p in sorted(courses_dir.rglob("*.json")):
        try:
            data = json.loads(p.read_text("utf-8"))
        except Exception:
            continue
        _walk(data, _rel(root, p))
    return found


def _find_extra_pen_ops(
    lv: Any,
    end_pos: tuple[int, int],
    end_dir: int,
    has_key: bool,
    switch_on: bool,
    canon_edge_fn: Any,
) -> list[dict[str, Any]] | None:
    """BFS 寻找从终态位置可达的最近未画合法边，生成 [pen_up, ...移动..., pen_down, f] 序列以测试 pen_extra。"""
    start_state = (end_pos[0], end_pos[1], end_dir)
    q: deque[tuple[tuple[int, int, int], list[dict[str, Any]]]] = deque([(start_state, [])])
    seen = {start_state}
    while q:
        (x, y, d), path = q.popleft()
        # 1) 尝试向前一步
        dx, dy = DIRS[d]
        nx, ny = x + dx, y + dy
        if (
            0 <= nx < lv.w
            and 0 <= ny < lv.h
            and (nx, ny) not in lv.walls
            and ((nx, ny) not in lv.doors or has_key)
            and ((nx, ny) not in lv.bridges or switch_on)
            and (nx, ny) not in lv.portal_map
        ):
            edge = canon_edge_fn(x, y, nx, ny)
            if edge not in lv.pen_target:
                return [{"t": "pen_up"}] + path + [{"t": "pen_down"}, {"t": "f"}]
            nxt_state = (nx, ny, d)
            if nxt_state not in seen:
                seen.add(nxt_state)
                q.append((nxt_state, path + [{"t": "f"}]))
        # 2) 左转/右转
        for op, nd in (("l", (d + 3) % 4), ("r", (d + 1) % 4)):
            nxt_state = (x, y, nd)
            if nxt_state not in seen:
                seen.add(nxt_state)
                q.append((nxt_state, path + [{"t": op}]))
    return None


def check_bms1_goal_arrival_instant_win(
    root: Path,
    bm1b: Any,
    solver: Any,
    all_levels: list[tuple[str, str, int, dict[str, Any]]],
) -> list[Finding]:
    """BMS1：全量有终点关到达终点瞬间即停判赢，多余步骤/过量循环绝不倒退判错。"""
    rule = "BMS1_GOAL_ARRIVAL_INSTANT_WIN_ALL_80_LEVELS"
    findings: list[Finding] = []
    if not all_levels:
        findings.append(Finding(
            rule=rule, finding_id="bms1:no-levels-found", path="courses", line=1,
            message="未扫描到任何 block_maze 关卡",
        ))
        return findings

    for rel_p, lid, idx, raw in all_levels:
        tag = f"{lid}[{idx}]"
        if not bm1b.is_level1b_level(raw):
            lv = solver.parse_level(raw)
            res = solver.solve_best_program(lv)
            if not res.get("solvable"):
                findings.append(Finding(
                    rule=rule, finding_id=f"bms1:classic-unsolvable:{tag}", path=rel_p, line=1,
                    message=f"Classic 关卡 {tag} 不可解",
                ))
                continue
            base_act = res["best_actions"]
            base_sim = solver.simulate_actions(lv, base_act)
            win_steps = base_sim["steps_used"]
            for suf_name, suf in (
                ("f", "f"), ("fff", "fff"), ("l", "l"), ("r", "r"), ("ll", "ll"),
                ("frlf", "frlf"), ("double", base_act),
            ):
                s2 = solver.simulate_actions(lv, base_act + suf)
                if not s2["reached"] or s2["reason"] is not None or s2["steps_used"] != win_steps:
                    findings.append(Finding(
                        rule=rule, finding_id=f"bms1:classic-tail-regression:{tag}:{suf_name}",
                        path=rel_p, line=1,
                        message=(
                            f"Classic 关卡 {tag} 追加多余步骤 {suf_name!r} 后违背到达即停不变式: "
                            f"reached={s2['reached']} reason={s2['reason']} steps={s2['steps_used']}!=win_steps({win_steps})"
                        ),
                    ))
                    break
            # 交叉检验 Classic 地图在 Level 1B 解释器上的同构即时判赢
            lv1b = bm1b.parse_level1b(raw)
            ast_prog = [{"t": ch} for ch in base_act]
            s1b = bm1b.execute_level1b_program(lv1b, ast_prog + [{"t": "f"}, {"t": "r"}])
            if not s1b["reached"] or s1b["steps_used"] != win_steps or s1b["end"] != base_sim["end"]:
                findings.append(Finding(
                    rule=rule, finding_id=f"bms1:classic-l1b-divergence:{tag}",
                    path=rel_p, line=1,
                    message=(
                        f"Classic 关卡 {tag} 在 Level 1B 解释器中与 Classic 行为偏离: "
                        f"l1b={s1b['reached']}/{s1b['steps_used']}/{s1b['end']} vs classic={base_sim['reached']}/{win_steps}/{base_sim['end']}"
                    ),
                ))
        else:
            lv = bm1b.parse_level1b(raw)
            if not lv.require_goal:
                continue
            ref_prog = copy.deepcopy(raw.get("reference_solution") or [])
            ref_fn = copy.deepcopy(raw.get("reference_fn") or [])
            base = bm1b.execute_level1b_program(lv, ref_prog, ref_fn)
            if not base["reached"]:
                findings.append(Finding(
                    rule=rule, finding_id=f"bms1:l1b-ref-failed:{tag}", path=rel_p, line=1,
                    message=f"Level 1B 关卡 {tag} reference_solution 未通关: reason={base['reason']}",
                ))
                continue
            win_steps = base["steps_used"]
            mutations: list[tuple[str, list[dict[str, Any]]]] = [
                ("tail_f", ref_prog + [{"t": "f"}]),
                ("tail_r", ref_prog + [{"t": "r"}]),
                ("tail_list_push", ref_prog + [{"t": "list_push"}]),
                ("tail_inc_var", ref_prog + [{"t": "inc_var", "delta": 1}]),
                ("tail_dec_var", ref_prog + [{"t": "dec_var", "delta": 1}]),
                ("tail_set_var", ref_prog + [{"t": "set_var", "val": 9}]),
                ("tail_double_prog", ref_prog + copy.deepcopy(ref_prog)),
            ]
            if ref_prog and ref_prog[-1].get("t") == "rep":
                bumped = copy.deepcopy(ref_prog)
                bumped[-1]["n"] = min(12, int(bumped[-1].get("n", 2)) + 2)
                mutations.append(("overloop_last_rep_plus2", bumped))
            for mut_name, prog2 in mutations:
                s2 = bm1b.execute_level1b_program(lv, prog2, ref_fn)
                if (
                    not s2["reached"]
                    or s2["reason"] is not None
                    or s2["steps_used"] != win_steps
                    or s2["end"] != base["end"]
                    or s2["var"] != base["var"]
                    or s2["bag"] != base["bag"]
                    or s2["drawn_edges"] != base["drawn_edges"]
                ):
                    findings.append(Finding(
                        rule=rule, finding_id=f"bms1:l1b-instant-win-broken:{tag}:{mut_name}",
                        path=rel_p, line=1,
                        message=(
                            f"Level 1B 有终点关 {tag} 在 {mut_name} 下未在达标瞬间停步判赢: "
                            f"reached={s2['reached']} reason={s2['reason']} steps={s2['steps_used']}!=win({win_steps}) "
                            f"bag={s2['bag']}!=win({base['bag']}) var={s2['var']}!=win({base['var']})"
                        ),
                    ))
                    break

            # 针对 #1113 属主原话真实场景：maze-g4-list-01[1] 嵌套过量循环 R3(R2(F, list_push, R), F) 必须到达终点瞬间即赢
            if lid == "maze-g4-list-01" and idx == 1:
                # 场景：前两角准确收集 [北角, 南角]，到达终点后循环内仍有 list_push/前进
                overloop_prog = [
                    {"t": "rep", "n": 4, "body": [
                        {"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"},
                    ]},
                ]
                s_u = bm1b.execute_level1b_program(lv, overloop_prog, [])
                if not s_u["reached"] or s_u["bag"] != ["北角", "南角"] or s_u["end"] != (0, 2):
                    findings.append(Finding(
                        rule=rule, finding_id="bms1:goal1113-maze-g4-list-01-midloop-win",
                        path=rel_p, line=1,
                        message=(
                            f"#1113 真实场景回归：maze-g4-list-01[1] 过量循环中途达标未即时判赢: "
                            f"reached={s_u['reached']} reason={s_u['reason']} bag={s_u['bag']} end={s_u['end']}"
                        ),
                    ))

    return findings


def check_bms2_end_condition_and_pure_pen_strictness(
    root: Path,
    bm1b: Any,
    solver: Any,
    all_levels: list[tuple[str, str, int, dict[str, Any]]],
) -> list[Finding]:
    """BMS2：纯画笔无终点关严禁提前误判赢（pen_extra 必拦截）；前置未达标到终点严禁误放行。"""
    rule = "BMS2_END_CONDITION_AND_PURE_PEN_STRICTNESS"
    findings: list[Finding] = []

    pen_checked = 0
    debug_checked = 0
    for rel_p, lid, idx, raw in all_levels:
        tag = f"{lid}[{idx}]"
        if not bm1b.is_level1b_level(raw):
            continue
        lv = bm1b.parse_level1b(raw)
        ref_prog = copy.deepcopy(raw.get("reference_solution") or [])
        ref_fn = copy.deepcopy(raw.get("reference_fn") or [])

        if not lv.require_goal and lv.pen_target:
            pen_checked += 1
            base = bm1b.execute_level1b_program(lv, ref_prog, ref_fn)
            if not base["reached"]:
                findings.append(Finding(
                    rule=rule, finding_id=f"bms2:pen-ref-failed:{tag}", path=rel_p, line=1,
                    message=f"纯画笔关 {tag} reference_solution 失败: {base['reason']}",
                ))
                continue
            # 1) 空程序必判 pen_mismatch
            s_empty = bm1b.execute_level1b_program(lv, [], ref_fn)
            if s_empty["reached"] or s_empty["reason"] != "pen_mismatch":
                findings.append(Finding(
                    rule=rule, finding_id=f"bms2:pen-empty-not-mismatch:{tag}", path=rel_p, line=1,
                    message=f"纯画笔关 {tag} 空程序应判 pen_mismatch，实际 reached={s_empty['reached']} reason={s_empty['reason']}",
                ))
            # 2) BFS 寻找一条未画合法边落笔续画，必判 pen_extra（防 allow_early_win 误放开到 require_goal=False）
            extra_ops = _find_extra_pen_ops(
                lv, base["end"], base["dir"], base["has_key"], base["switch_on"], bm1b.canon_edge,
            )
            if extra_ops is None:
                findings.append(Finding(
                    rule=rule, finding_id=f"bms2:pen-no-extra-edge:{tag}", path=rel_p, line=1,
                    message=f"纯画笔关 {tag} 找不到可达未画边以验证 pen_extra",
                ))
            else:
                s_ex = bm1b.execute_level1b_program(lv, ref_prog + extra_ops, ref_fn)
                if s_ex["reached"] or s_ex["reason"] != "pen_extra":
                    findings.append(Finding(
                        rule=rule, finding_id=f"bms2:pen-extra-leaked:{tag}", path=rel_p, line=1,
                        message=(
                            f"纯画笔关 {tag} 多画线段未被拦截（疑似提前判赢泄漏到 require_goal=False）: "
                            f"reached={s_ex['reached']} reason={s_ex['reason']}"
                        ),
                    ))

        if raw.get("starter_program") is not None:
            debug_checked += 1
            s_st = bm1b.execute_level1b_program(lv, raw.get("starter_program") or [], raw.get("starter_fn") or [])
            if s_st["reached"]:
                findings.append(Finding(
                    rule=rule, finding_id=f"bms2:debug-starter-passes:{tag}", path=rel_p, line=1,
                    message=f"找虫调试关 {tag} 的 starter_program 竟然直接通关",
                ))

    if pen_checked == 0:
        findings.append(Finding(
            rule=rule, finding_id="bms2:no-pen-levels", path="courses", line=1,
            message="未扫描到任何 require_goal=False 纯画笔关",
        ))
    if debug_checked == 0:
        findings.append(Finding(
            rule=rule, finding_id="bms2:no-debug-levels", path="courses", line=1,
            message="未扫描到任何找虫调试关",
        ))

    # 3) 合成状态机反例：到达终点但未满足前置条件（缺收集品/变量不符/列表错序或缺失）必判败；
    #    且“先路过未达标终点 -> 补齐条件 -> 折返终点 + 多余破坏步骤”必须在第二次达标瞬间判赢！
    # 3a) Classic & Level 1B 缺收集品到终点 -> missing_items
    raw_item = {"map": ["S.G*"], "dir": "E", "allow": ["forward", "left", "right"], "max_blocks": 12}
    s_c_miss = solver.simulate_actions(solver.parse_level(raw_item), "ff")
    if s_c_miss["reached"] or s_c_miss["reason"] != "missing_items":
        findings.append(Finding(
            rule=rule, finding_id="bms2:classic-missing-items-leaked", path="tools/block_maze_solver.py", line=1,
            message=f"Classic 缺星星到达终点应判 missing_items，实际 {s_c_miss}",
        ))
    s_1b_miss = bm1b.execute_level1b_program(bm1b.parse_level1b(raw_item), [{"t": "f"}, {"t": "f"}])
    if s_1b_miss["reached"] or s_1b_miss["reason"] != "missing_items":
        findings.append(Finding(
            rule=rule, finding_id="bms2:l1b-missing-items-leaked", path="backend/app/block_maze_level1b.py", line=1,
            message=f"Level 1B 缺星星到达终点应判 missing_items，实际 {s_1b_miss}",
        ))
    # 路过 G(2,0) 未摘星(3,0) -> 继续走拿星 -> 折返 G(2,0) + 多余 f -> 必在第 7 步即时赢！
    pass_then_win = [{"t": "f"}, {"t": "f"}, {"t": "f"}, {"t": "l"}, {"t": "l"}, {"t": "f"}, {"t": "f"}, {"t": "f"}]
    s_ptw = bm1b.execute_level1b_program(bm1b.parse_level1b(raw_item), pass_then_win)
    if not s_ptw["reached"] or s_ptw["steps_used"] != 6 or s_ptw["end"] != (2, 0):
        findings.append(Finding(
            rule=rule, finding_id="bms2:pass-goal-then-collect-return-failed", path="backend/app/block_maze_level1b.py", line=1,
            message=f"先路过终点再摘星折返应在第 6 步达标瞬间赢，实际 {s_ptw}",
        ))

    # 3b) var_target 未达标到终点 -> var_mismatch；先到终点再 inc_var 达标 + 多余 inc_var -> 达标瞬间即赢
    lv_var = bm1b.parse_level1b({
        "mode": "level1b", "map": ["S.G"], "dir": "E",
        "var_init": 0, "var_target": {"op": "eq", "value": 2},
        "allow": ["forward", "inc_var"], "max_blocks": 10,
    })
    s_vm = bm1b.execute_level1b_program(lv_var, [{"t": "f"}, {"t": "f"}])
    if s_vm["reached"] or s_vm["reason"] != "var_mismatch":
        findings.append(Finding(
            rule=rule, finding_id="bms2:var-mismatch-leaked", path="backend/app/block_maze_level1b.py", line=1,
            message=f"var_target 未达标到终点应判 var_mismatch，实际 {s_vm}",
        ))
    s_v_inst = bm1b.execute_level1b_program(
        lv_var, [{"t": "f"}, {"t": "f"}, {"t": "inc_var"}, {"t": "inc_var"}, {"t": "inc_var"}, {"t": "f"}],
    )
    if not s_v_inst["reached"] or s_v_inst["steps_used"] != 4 or s_v_inst["var"] != 2:
        findings.append(Finding(
            rule=rule, finding_id="bms2:var-instant-win-at-goal-failed", path="backend/app/block_maze_level1b.py", line=1,
            message=f"已在终点补齐 var_target 瞬间应立即停步判赢，实际 {s_v_inst}",
        ))

    # 3c) list_target 缺项/倒序到终点 -> list_mismatch
    lv_list = bm1b.parse_level1b({
        "mode": "list", "map": ["S..G"], "dir": "E",
        "cell_tokens": [{"x": 1, "y": 0, "label": "甲"}, {"x": 2, "y": 0, "label": "乙"}],
        "list_target": ["甲", "乙"],
        "allow": ["forward", "list_push"], "max_blocks": 10,
    })
    s_lm = bm1b.execute_level1b_program(lv_list, [{"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "f"}])
    if s_lm["reached"] or s_lm["reason"] != "list_mismatch":
        findings.append(Finding(
            rule=rule, finding_id="bms2:list-mismatch-leaked", path="backend/app/block_maze_level1b.py", line=1,
            message=f"list_target 缺项到终点应判 list_mismatch，实际 {s_lm}",
        ))

    return findings


def check_bms3_hazard_boundary_and_resource_guards(root: Path, bm1b: Any, solver: Any) -> list[Finding]:
    """BMS3：越界/实心挡板非致命、水洼/锁门/断桥致命截断、传送门原子结算及三重资源保护。"""
    rule = "BMS3_HAZARD_BOUNDARY_AND_RESOURCE_GUARDS"
    findings: list[Finding] = []
    be_rel = "backend/app/block_maze_level1b.py"

    # 1) 越界 + 实心挡板 (#/R/T) 全部非致命 bonk 且不丢位，随后可正常通关
    lv_bonk = bm1b.parse_level1b({
        "mode": "level1b", "map": ["R#T", "S.G"], "dir": "N",
        "allow": ["forward", "left", "right"], "max_blocks": 16,
    })
    # (0,1)面N撞R -> l面W撞边界 -> r面N -> r面E走(1,1) -> l面N撞# -> r面E走(2,1)=G
    prog_bonk = [
        {"t": "f"}, {"t": "l"}, {"t": "f"}, {"t": "r"}, {"t": "r"}, {"t": "f"},
        {"t": "l"}, {"t": "f"}, {"t": "r"}, {"t": "f"},
    ]
    sb = bm1b.execute_level1b_program(lv_bonk, prog_bonk)
    if not sb["reached"] or sb["bumper_hits"] != 3 or sb["end"] != (2, 1):
        findings.append(Finding(
            rule=rule, finding_id="bms3:bumper-edge-nonfatal-broken", path=be_rel, line=1,
            message=f"越界/实心挡板非致命 bonk 语义异常: {sb}",
        ))

    # 2) 水洼 W / 无钥匙锁门 D / 未开断桥 X 致命截断，后续指令绝不执行
    for kind, row in (("water", "SWG"), ("door", "SDG"), ("bridge", "SXG")):
        lv_h = bm1b.parse_level1b({
            "mode": "level1b", "map": [row], "dir": "E",
            "allow": ["forward", "inc_var", "list_push"], "max_blocks": 10,
        })
        sh = bm1b.execute_level1b_program(lv_h, [{"t": "f"}, {"t": "inc_var"}, {"t": "list_push"}])
        if sh["reached"] or sh["reason"] != kind or sh["steps_used"] != 1 or sh["var"] != 0 or sh["bag"] != []:
            findings.append(Finding(
                rule=rule, finding_id=f"bms3:hazard-fatal-halt:{kind}", path=be_rel, line=1,
                message=f"致命障碍 {kind} 未立即中断或续跑了后续指令: {sh}",
            ))
        sc = solver.simulate_actions(solver.parse_level({"map": [row], "dir": "E", "allow": ["forward"]}), "ff")
        if sc["reached"] or sc["reason"] != kind:
            findings.append(Finding(
                rule=rule, finding_id=f"bms3:classic-hazard-fatal:{kind}", path="tools/block_maze_solver.py", line=1,
                message=f"Classic 致命障碍 {kind} 判定异常: {sc}",
            ))

    # 3) 传送门 A-A 原子传送并立刻触发落点处钥匙/收集品/开关状态
    lv_port = bm1b.parse_level1b({
        "mode": "level1b", "map": ["SA#AG"], "dir": "E",
        "allow": ["forward"], "max_blocks": 6,
    })
    sp = bm1b.execute_level1b_program(lv_port, [{"t": "f"}, {"t": "f"}, {"t": "f"}])
    if not sp["reached"] or sp["steps_used"] != 2 or sp["end"] != (4, 0):
        findings.append(Finding(
            rule=rule, finding_id="bms3:portal-atomic-warp-broken", path=be_rel, line=1,
            message=f"传送门原子传送或到达即赢异常: {sp}",
        ))

    # 4) 三重资源保护 + var 钳位 + rep_var(var<=0) 零次安全跳过
    lv_guard = bm1b.parse_level1b({
        "mode": "function", "map": ["S...G"], "dir": "E",
        "allow": ["forward", "left", "repeat", "rep_var", "set_var", "dec_var", "inc_var", "fn_call"],
        "max_blocks": 20, "max_steps": 25, "max_repeat_depth": 2, "max_call_depth": 3,
    })
    s_step = bm1b.execute_level1b_program(
        lv_guard, [{"t": "rep", "n": 10, "body": [{"t": "rep", "n": 10, "body": [{"t": "l"}]}]}],
    )
    if s_step["reached"] or s_step["reason"] != "step_limit" or s_step["steps_used"] != 25:
        findings.append(Finding(
            rule=rule, finding_id="bms3:step-limit-guard-broken", path=be_rel, line=1,
            message=f"step_limit 保护异常: {s_step}",
        ))
    s_dep = bm1b.execute_level1b_program(
        lv_guard, [{"t": "rep_var", "body": [{"t": "rep", "n": 2, "body": [{"t": "rep_var", "body": [{"t": "l"}]}]}]}],
    )
    # var_init=0 时外层 rep_var=0 会跳过循环体，先 set_var=1 再测试深度
    s_dep2 = bm1b.execute_level1b_program(
        lv_guard,
        [{"t": "set_var", "val": 1}, {"t": "rep_var", "body": [{"t": "rep", "n": 2, "body": [{"t": "rep_var", "body": [{"t": "l"}]}]}]}],
    )
    if s_dep2["reached"] or s_dep2["reason"] != "depth_limit":
        findings.append(Finding(
            rule=rule, finding_id="bms3:depth-limit-guard-broken", path=be_rel, line=1,
            message=f"rep_var/rep 混套 depth_limit 保护异常: {s_dep2}",
        ))
    if s_dep["reached"] or s_dep["steps_used"] != 0:
        findings.append(Finding(
            rule=rule, finding_id="bms3:rep-var-zero-unsafe", path=be_rel, line=1,
            message=f"rep_var 在 var=0 时未安全跳过循环体: {s_dep}",
        ))
    s_rec = bm1b.execute_level1b_program(lv_guard, [{"t": "fn_call"}], fn_body=[{"t": "fn_call"}])
    if s_rec["reached"] or s_rec["reason"] != "recursion_limit" or s_rec["fn_calls"] != 3:
        findings.append(Finding(
            rule=rule, finding_id="bms3:recursion-limit-guard-broken", path=be_rel, line=1,
            message=f"fn_call recursion_limit 保护异常: {s_rec}",
        ))
    # 负变量安全跳过 rep_var 与 [-99, 99] 钳位
    s_neg = bm1b.execute_level1b_program(
        lv_guard,
        [{"t": "dec_var", "delta": 5}, {"t": "rep_var", "body": [{"t": "f"}]}, {"t": "inc_var", "delta": 200}],
    )
    if s_neg["var"] != 99 or s_neg["end"] != (0, 0):
        findings.append(Finding(
            rule=rule, finding_id="bms3:var-clamp-or-neg-rep-broken", path=be_rel, line=1,
            message=f"变量 [-99,99] 钳位或负值 rep_var 安全跳过异常: {s_neg}",
        ))

    return findings


def check_bms4_frontend_backend_semantic_isomorphism(root: Path) -> list[Finding]:
    """BMS4：前后端执行语义（即时判赢门控、Classic 即时判赢、五项终态优先级、模板构建同步）严格同构。"""
    rule = "BMS4_FRONTEND_BACKEND_SEMANTIC_ISOMORPHISM"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    built_path = root / "templates" / "block_maze.html"
    kit_css = root / "templates_src" / "kit.css"
    kit_js = root / "templates_src" / "kit.js"
    py_path = root / "backend" / "app" / "block_maze_level1b.py"

    if not (src_path.is_file() and py_path.is_file()):
        return findings

    src = src_path.read_text("utf-8")
    py_src = py_path.read_text("utf-8")
    rel_src = _rel(root, src_path)
    rel_py = _rel(root, py_path)

    # 1) 前端 executeLevel1B 必须具备 requireGoal 门控的 allowEarlyWin，且在 runList 内调用 checkGoals1B
    exec_js, exec_js_ln = _extract_js_function(src, "executeLevel1B")
    if not exec_js:
        findings.append(Finding(
            rule=rule, finding_id="bms4:fe-missing-executeLevel1B", path=rel_src, line=1,
            message="前端缺少 executeLevel1B() 函数",
        ))
    else:
        if not re.search(r"allowEarlyWin\s*=\s*!hasEndChecks\s*\|\|\s*lv\.requireGoal", exec_js):
            findings.append(Finding(
                rule=rule, finding_id="bms4:fe-missing-allowEarlyWin-contract", path=rel_src, line=exec_js_ln,
                message="前端 executeLevel1B() 缺少 `allowEarlyWin = !hasEndChecks || lv.requireGoal` 即时判赢门控契约",
            ))
        if not re.search(r"if\s*\(\s*!st\.halted\s*&&\s*allowEarlyWin\s*\)\s*\{[\s\S]{0,160}checkGoals1B\s*\(\s*st\s*\)", exec_js):
            findings.append(Finding(
                rule=rule, finding_id="bms4:fe-early-win-not-checking-goals", path=rel_src, line=exec_js_ln,
                message="前端 executeLevel1B() 未在每步后以 allowEarlyWin 门控调用 checkGoals1B(st)",
            ))

    # 2) 后端 execute_level1b_program 必须同构具备 allow_early_win = (not has_end_checks) or lv.require_goal
    exec_py, exec_py_ln = _extract_py_function(py_src, "execute_level1b_program")
    if not exec_py:
        findings.append(Finding(
            rule=rule, finding_id="bms4:be-missing-execute_level1b_program", path=rel_py, line=1,
            message="后端缺少 execute_level1b_program() 函数",
        ))
    else:
        if not re.search(r"allow_early_win\s*=\s*\(?\s*not\s+has_end_checks\s*\)?\s+or\s+lv\.require_goal", exec_py):
            findings.append(Finding(
                rule=rule, finding_id="bms4:be-missing-allow_early_win-contract", path=rel_py, line=exec_py_ln,
                message="后端 execute_level1b_program() 缺少 `allow_early_win = (not has_end_checks) or lv.require_goal` 契约",
            ))
        if not re.search(r"if\s+not\s+st\.halted\s+and\s+allow_early_win\s*:[\s\S]{0,160}_check_goals_met\s*\(\s*lv\s*,\s*st\s*\)", exec_py):
            findings.append(Finding(
                rule=rule, finding_id="bms4:be-early-win-not-checking-goals", path=rel_py, line=exec_py_ln,
                message="后端 execute_level1b_program() 未在每步后以 allow_early_win 门控调用 _check_goals_met(lv, st)",
            ))

    # 3) Classic simulate() 必须在步进循环内即时判赢
    sim_js, sim_js_ln = _extract_js_function(src, "simulate")
    if not sim_js or not re.search(
        r"s\.x\s*===\s*lv\.goal\.x\s*&&\s*s\.y\s*===\s*lv\.goal\.y\s*&&\s*s\.mask\s*===\s*lv\.allItemsMask[\s\S]{0,120}reached\s*:\s*true",
        sim_js,
    ):
        findings.append(Finding(
            rule=rule, finding_id="bms4:classic-simulate-missing-instant-win", path=rel_src, line=sim_js_ln,
            message="Classic simulate() 缺少步进循环内到达终点且收齐宝贝即刻 return reached:true 的逻辑",
        ))

    # 4) checkGoals1B (JS) 与 _check_goals_met (Py) 五项原因顺序必须完全一致
    expected_reasons = ("missing_items", "short", "pen_extra", "pen_mismatch", "var_mismatch", "list_mismatch")
    cg_js, cg_js_ln = _extract_js_function(src, "checkGoals1B")
    cg_py, cg_py_ln = _extract_py_function(py_src, "_check_goals_met")
    for side, body, rel_f, ln in (
        ("fe", cg_js, rel_src, cg_js_ln),
        ("be", cg_py, rel_py, cg_py_ln),
    ):
        if not body:
            findings.append(Finding(
                rule=rule, finding_id=f"bms4:{side}-missing-check-goals", path=rel_f, line=1,
                message=f"{side} 缺少通关判定函数",
            ))
            continue
        positions = [body.find(f'"{r}"') for r in expected_reasons]
        if any(p < 0 for p in positions):
            missing = [r for r, p in zip(expected_reasons, positions) if p < 0]
            findings.append(Finding(
                rule=rule, finding_id=f"bms4:{side}-missing-goal-reasons", path=rel_f, line=ln,
                message=f"{side} 通关判定函数缺少失败原因码 {missing}",
            ))
        elif positions != sorted(positions):
            findings.append(Finding(
                rule=rule, finding_id=f"bms4:{side}-goal-reason-order-drift", path=rel_f, line=ln,
                message=f"{side} 通关判定优先级顺序漂移（应严格为 {list(expected_reasons)}）",
            ))

    # 5) 模板构建产物同步校验
    if built_path.is_file() and kit_css.is_file() and kit_js.is_file():
        expected = (
            src
            .replace("<!--@kit-css-->", f"<style>\n{kit_css.read_text('utf-8').strip()}\n</style>")
            .replace("<!--@kit-js-->", f"<script>\n{kit_js.read_text('utf-8').strip()}\n</script>")
        )
        if built_path.read_text("utf-8") != expected:
            findings.append(Finding(
                rule=rule, finding_id="bms4:template-out-of-sync", path=_rel(root, built_path), line=1,
                message="templates/block_maze.html 与 templates_src/block_maze.src.html 构建不一致",
            ))

    return findings


def check_bms5_all_levels_discovery_and_solvability(
    root: Path,
    bm1b: Any,
    solver: Any,
    all_levels: list[tuple[str, str, int, dict[str, Any]]],
    *,
    min_expected_levels: int = 78,
) -> list[Finding]:
    """BMS5：全仓 block_maze 正式关卡自动发现无漏关（>=78，目标 #1151 已移除 2 节早期体验小关），100% 可解且满足块数/三星上限。"""
    rule = "BMS5_ALL_LEVELS_DISCOVERY_AND_SOLVABILITY"
    findings: list[Finding] = []

    if len(all_levels) < min_expected_levels:
        findings.append(Finding(
            rule=rule, finding_id="bms5:level-count-dropped", path="courses", line=1,
            message=f"全仓仅发现 {len(all_levels)} 个 block_maze 子关（低于基线 {min_expected_levels}），疑似发生静默删关或漏扫",
        ))

    for rel_p, lid, idx, raw in all_levels:
        tag = f"{lid}[{idx}]"
        try:
            if bm1b.is_level1b_level(raw):
                res = bm1b.validate_level1b_level(raw)
                if not (res["solvable"] and res["within_max"] and res["within_par"]):
                    findings.append(Finding(
                        rule=rule, finding_id=f"bms5:l1b-invalid:{tag}", path=rel_p, line=1,
                        message=f"Level 1B 关卡 {tag} 未通过可解性/块数校验: {res}",
                    ))
            else:
                lv = solver.parse_level(raw)
                res = solver.solve_best_program(lv)
                if not (res.get("solvable") and res.get("within_max") and res.get("within_par")):
                    findings.append(Finding(
                        rule=rule, finding_id=f"bms5:classic-invalid:{tag}", path=rel_p, line=1,
                        message=f"Classic 关卡 {tag} 未通过最优求解/par 校验: {res}",
                    ))
        except Exception as exc:  # noqa: BLE001
            findings.append(Finding(
                rule=rule, finding_id=f"bms5:level-exception:{tag}", path=rel_p, line=1,
                message=f"关卡 {tag} 校验抛异常: {exc}",
            ))

    return findings


def check_bms6_ci_wiring_and_e2e_hygiene(root: Path) -> list[Finding]:
    """BMS6：护栏必检文件齐全、CI 必跑接线、新增前端差分 E2E 零 wait_for_timeout（V25）。"""
    rule = "BMS6_CI_WIRING_AND_E2E_HYGIENE"
    findings: list[Finding] = []

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            findings.append(Finding(
                rule=rule, finding_id=f"bms6:missing-file:{rel}", path=rel, line=1,
                message=f"缺少目标 #1117 必检文件: {rel}",
            ))

    wf_path = root / ".github" / "workflows" / "backend-tests.yml"
    if wf_path.is_file():
        wf_txt = wf_path.read_text("utf-8")
        if "check_block_maze_semantics_guardrails.py" not in wf_txt:
            findings.append(Finding(
                rule=rule, finding_id="bms6:ci-not-wired", path=_rel(root, wf_path), line=1,
                message=".github/workflows/backend-tests.yml 尚未接入 tools/check_block_maze_semantics_guardrails.py",
            ))

    e2e_path = root / "frontend_tests" / "test_goal1117_block_maze_semantics_e2e.py"
    if e2e_path.is_file():
        e2e_txt = e2e_path.read_text("utf-8")
        m_wt = re.search(r"\bwait_for_timeout\s*\(", e2e_txt)
        if m_wt:
            findings.append(Finding(
                rule=rule, finding_id="bms6:e2e-fixed-wait", path=_rel(root, e2e_path),
                line=_line_no(e2e_txt, m_wt.start()),
                message="目标 #1117 E2E 严禁使用脆弱固定等待 wait_for_timeout()（违反 V25）",
            ))

    return findings


def run_all_checks(root: Path = REPO_ROOT, *, min_expected_levels: int = 78) -> dict[str, Any]:
    py_1b_path = root / "backend" / "app" / "block_maze_level1b.py"
    solver_path = root / "tools" / "block_maze_solver.py"

    all_findings: list[Finding] = []
    all_findings.extend(check_bms6_ci_wiring_and_e2e_hygiene(root))
    all_findings.extend(check_bms4_frontend_backend_semantic_isomorphism(root))

    levels = discover_all_block_maze_levels(root)
    if py_1b_path.is_file() and solver_path.is_file():
        bm1b = _load_py_module(py_1b_path, "bms_l1b")
        solver = _load_py_module(solver_path, "bms_solver")
        all_findings.extend(check_bms1_goal_arrival_instant_win(root, bm1b, solver, levels))
        all_findings.extend(check_bms2_end_condition_and_pure_pen_strictness(root, bm1b, solver, levels))
        all_findings.extend(check_bms3_hazard_boundary_and_resource_guards(root, bm1b, solver))
        all_findings.extend(
            check_bms5_all_levels_discovery_and_solvability(
                root, bm1b, solver, levels, min_expected_levels=min_expected_levels,
            )
        )

    by_rule = {r: 0 for r in ALL_RULES}
    for f in all_findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1

    classic_cnt = 0
    l1b_cnt = 0
    if py_1b_path.is_file():
        bm1b_ref = _load_py_module(py_1b_path, "bms_l1b_cnt")
        for _, _, _, raw in levels:
            if bm1b_ref.is_level1b_level(raw):
                l1b_cnt += 1
            else:
                classic_cnt += 1

    return {
        "ok": len(all_findings) == 0,
        "blocking": len(all_findings),
        "levels_checked": len(levels),
        "classic_levels": classic_cnt,
        "level1b_levels": l1b_cnt,
        "by_rule": by_rule,
        "findings": [asdict(f) for f in all_findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="block_maze 执行引擎语义与全量关卡状态机防复发守卫（目标 #1117 · BMS1~BMS6 严格零债务）"
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 报告")
    parser.add_argument("--min-levels", type=int, default=78, help="全仓 block_maze 最小子关数量基线")
    args = parser.parse_args(argv)

    result = run_all_checks(args.root, min_expected_levels=args.min_levels)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        print(
            f"[block-maze-semantics-guardrails] {status} | mode=STRICT (BMS1~BMS6 零债务) | "
            f"levels={result['levels_checked']} (classic={result['classic_levels']}, level1b={result['level1b_levels']}) | "
            f"blocking={result['blocking']}"
        )
        for rule in ALL_RULES:
            print(f"  - {rule}: blocking={result['by_rule'][rule]}")
        if result["findings"]:
            print("\n阻断项明细:")
            for f in result["findings"]:
                print(f"  [{f['rule']}] {f['finding_id']} @ {f['path']}:{f['line']} -> {f['message']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
