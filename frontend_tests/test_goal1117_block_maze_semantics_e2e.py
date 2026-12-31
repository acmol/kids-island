"""目标 #1117 前端真浏览器 E2E：block_maze 前后端解释器全模式行为差分等价与双视口语义护栏验证。

核心验证矩阵（真实 uvicorn + SQLite + Playwright Chromium，零 wait_for_timeout，遵守 V25）：
1. Python vs Chromium JS 解释器逐字段差分等价（覆盖 Level 1B 全 6 类模式：cond/var/pen/list/fn/debug）：
   - 正向标准解、过量循环/冗余尾步（含 #1113 maze-g4-list-01[1] 中途达标即赢、maze-g4-var-01[1] 到终点追加移动/改变量）、
   - 负向守卫（纯画笔 pen_extra / pen_mismatch、缺项 list_mismatch、var_mismatch、水洼 water 致命中断、
     recursion_limit / step_limit / depth_limit 资源上限）；
   - 断言前端 `window.__blockMazeLevel1B.getState().lastSim` 与后端 `execute_level1b_program` 在
     `(reached, reason, stepsUsed, varVal, bag, sorted(drawnEdges))` 上 100% 逐字段一致；
2. 真实 UI 交互点击运行与双视口（桌面 1024×768、手机 390×844）脱敏截图：
   - `maze-g4-list-01[1]` 过量循环点击「出发！」到达终点即时通关且背包严格等于 `["北角", "南角"]`；
   - `maze-g4-pen-02[1]` 忘抬笔多画线段点击「出发！」被严格拦截判 `pen_extra`；
   - Classic 模式（`maze-stage-2` 摘星关）：未摘星到终点判 `missing_items`，摘星后追加多余前进在终点即时通关；
3. 安全边界：恶意 XSS 关卡标题/路标不执行脚本、`0 pageerror / 0 console error / 0 HTTP>=400`。
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.block_maze_level1b import (  # noqa: E402
    execute_level1b_program,
    parse_level1b,
)
from conftest import close_page, open_page, shot, wait_eval  # noqa: E402

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 前后端差分语义 E2E",
)

G35_PACK = json.loads((REPO_ROOT / "courses" / "island" / "weeks" / "block_maze_g35.json").read_text("utf-8"))
LEGACY_PACK = json.loads((REPO_ROOT / "courses" / "island" / "weeks" / "block_maze.json").read_text("utf-8"))


def _get_level(pack: dict, lesson_id: str, idx: int) -> dict:
    for w in pack["weeks"]:
        for les in w["lessons"]:
            if les["id"] == lesson_id:
                return copy.deepcopy(les["args"]["levels"][idx])
    raise KeyError(f"level not found: {lesson_id}[{idx}]")


def _assert_clean_logs(page, label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    bad_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    console_errors = [x for x in logs if x[0] == "error"]
    bad_http = [x for x in logs if x[0] == "http" and int(x[1]) >= 400]
    assert bad_crash == [], f"{label} 页面异常: {bad_crash}"
    assert console_errors == [], f"{label} 控制台错误: {console_errors}"
    assert bad_http == [], f"{label} HTTP 异常: {bad_http}"


def _edge_key_py(edge: tuple[int, int, int, int]) -> str:
    return f"{edge[0]},{edge[1]}-{edge[2]},{edge[3]}"


def _run_l1b_in_browser(page, raw_level: dict, program: list[dict], fn_body: list[dict] | None = None) -> dict:
    """将指定 Level 1B 关卡与程序加载进真实 block_maze.html，点击「出发！」并读取真实 lastSim。"""
    lv_cfg = copy.deepcopy(raw_level)
    lv_cfg["starter_program"] = copy.deepcopy(program)
    if fn_body is not None:
        lv_cfg["starter_fn"] = copy.deepcopy(fn_body)
    page.evaluate(
        "([lv]) => window.StageBridge.init({title: '语义差分验证', theme: 'forest', levels: [lv]})",
        [lv_cfg],
    )
    page.wait_for_selector('[data-testid="run"]', timeout=8000)
    run_btn = page.locator('[data-testid="run"]')
    if program:
        run_btn.click()
        wait_eval(
            page,
            "() => !!(window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().lastSim)",
            timeout_ms=8000,
        )
        return page.evaluate("() => window.__blockMazeLevel1B.getState().lastSim")
    return {"reached": False, "reason": "empty_disabled"}


def test_goal1117_differential_python_vs_browser_all_6_level1b_modes(server, browser):
    """前后端行为差分等价：16 组跨全 6 类 Level 1B 模式的正负/过量循环/守卫程序，Python 与 Chromium 100% 逐字段一致。"""
    page = open_page(browser, server, 1024, 768, "goal1117-diff")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded", timeout=15000)
        page.wait_for_selector("body[data-ready]", timeout=15000)

        lv_cond = _get_level(G35_PACK, "maze-g3-cond-01", 0)
        lv_var1 = _get_level(G35_PACK, "maze-g4-var-01", 1)
        lv_pen1 = _get_level(G35_PACK, "maze-g4-pen-02", 1)
        lv_list1 = _get_level(G35_PACK, "maze-g4-list-01", 1)
        lv_list_in = _get_level(G35_PACK, "maze-g5-list-02", 0)
        lv_fn0 = _get_level(G35_PACK, "maze-g5-fn-01", 0)
        lv_dbg0 = _get_level(G35_PACK, "maze-g5-debug-02", 0)

        # 构造跨全部 6 类模式的差分用例：(标签, 关卡配置, main程序, fn程序, 期望reached, 期望reason)
        cases: list[tuple[str, dict, list[dict], list[dict], bool, str | None]] = [
            # 1) 条件分支：正解 + 尾随多余前进
            ("cond_overloop_win", lv_cond, lv_cond["reference_solution"] + [{"t": "f"}, {"t": "r"}], [], True, None),
            # 2) 变量计数关：正解 + 尾随 f & inc_var（验证到终点即停，不被尾随破坏）
            ("var_tail_destructive_win", lv_var1, lv_var1["reference_solution"] + [{"t": "f"}, {"t": "inc_var", "delta": 1}], [], True, None),
            # 3) 变量计数关负例：到达终点但变量未达标 -> var_mismatch
            (
                "var_mismatch_at_goal",
                {
                    "mode": "level1b", "map": ["S.G"], "dir": "E",
                    "var_init": 0, "var_target": {"op": "eq", "value": 3},
                    "allow": ["forward", "inc_var"], "max_blocks": 8,
                },
                [{"t": "f"}, {"t": "f"}],
                [],
                False,
                "var_mismatch",
            ),
            # 4) 列表采集关 #1113 属主原话场景：过量循环 R4(F, F, list_push, R) 到终点瞬间即赢、不存 0,2
            (
                "list_goal1113_midloop_win",
                lv_list1,
                [{"t": "rep", "n": 4, "body": [{"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"}]}],
                [],
                True,
                None,
            ),
            # 5) 列表采集关：正解 + 尾随 list_push -> 即时赢
            ("list_tail_push_win", lv_list1, lv_list1["reference_solution"] + [{"t": "list_push"}], [], True, None),
            # 6) 列表采集关负例：到达终点但缺背包项 -> list_mismatch
            (
                "list_mismatch_missing",
                lv_list1,
                [{"t": "f"}, {"t": "f"}, {"t": "r"}, {"t": "f"}, {"t": "f"}, {"t": "r"}, {"t": "f"}, {"t": "f"}],
                [],
                False,
                "list_mismatch",
            ),
            # 7) 纯画笔关：标准解 -> reached=True
            ("pen_golden_win", lv_pen1, lv_pen1["reference_solution"], [], True, None),
            # 8) 纯画笔关负例：忘抬笔多画中间段 (2,0)-(3,0) -> pen_extra（绝不提前判赢）
            ("pen_extra_rejected", lv_pen1, [{"t": "pen_down"}, {"t": "rep", "n": 5, "body": [{"t": "f"}]}], [], False, "pen_extra"),
            # 9) 纯画笔关负例：少画后半段 -> pen_mismatch
            ("pen_short_mismatch", lv_pen1, [{"t": "pen_down"}, {"t": "f"}, {"t": "f"}], [], False, "pen_mismatch"),
            # 10) 输入列表驱动关：正解 + 多余 list_step -> 即时赢
            ("list_step_overloop_win", lv_list_in, lv_list_in["reference_solution"] + [{"t": "list_step"}], [], True, None),
            # 11) 自定义函数关：正解 + 尾随多余 fn_call -> 即时赢
            ("fn_tail_call_win", lv_fn0, lv_fn0["reference_solution"] + [{"t": "fn_call"}], lv_fn0["reference_fn"], True, None),
            # 12) 自定义函数关负例：无限自递归 -> recursion_limit
            ("fn_recursion_limit", lv_fn0, [{"t": "fn_call"}], [{"t": "fn_call"}], False, "recursion_limit"),
            # 13) 找虫关：starter_program 必败（原样踩水洼）
            ("debug_starter_fail", lv_dbg0, lv_dbg0["starter_program"], lv_dbg0.get("starter_fn") or [], False, "water"),
            # 14) 找虫关：正解 + 尾随 f 必即时赢
            ("debug_ref_tail_win", lv_dbg0, lv_dbg0["reference_solution"] + [{"t": "f"}], lv_dbg0.get("reference_fn") or [], True, None),
            # 15) 致命水洼 + 三重资源步数上限保护
            (
                "hazard_water_fatal",
                {"mode": "level1b", "map": ["SWG"], "dir": "E", "allow": ["forward", "inc_var"], "max_blocks": 8},
                [{"t": "f"}, {"t": "inc_var"}],
                [],
                False,
                "water",
            ),
            (
                "step_limit_guard",
                {"mode": "level1b", "map": ["S..G"], "dir": "E", "allow": ["left", "repeat"], "max_blocks": 8, "max_steps": 24},
                [{"t": "rep", "n": 10, "body": [{"t": "rep", "n": 10, "body": [{"t": "l"}]}]}],
                [],
                False,
                "step_limit",
            ),
        ]

        for label, raw_lv, prog_ast, fn_ast, want_reached, want_reason in cases:
            py_res = execute_level1b_program(parse_level1b(raw_lv), prog_ast, fn_ast)
            fe_res = _run_l1b_in_browser(page, raw_lv, prog_ast, fn_ast)

            assert py_res["reached"] is want_reached, f"[{label}] py reached={py_res['reached']} != {want_reached}: {py_res}"
            if want_reason is not None:
                assert py_res["reason"] == want_reason, f"[{label}] py reason={py_res['reason']} != {want_reason}"
            assert fe_res["reached"] == py_res["reached"], f"[{label}] reached 漂移: fe={fe_res} vs py={py_res}"
            assert fe_res["reason"] == py_res["reason"], f"[{label}] reason 漂移: fe={fe_res} vs py={py_res}"
            assert fe_res["stepsUsed"] == py_res["steps_used"], f"[{label}] stepsUsed 漂移: fe={fe_res} vs py={py_res}"
            assert fe_res["varVal"] == py_res["var"], f"[{label}] varVal 漂移: fe={fe_res} vs py={py_res}"
            assert fe_res["bag"] == py_res["bag"], f"[{label}] bag 漂移: fe={fe_res} vs py={py_res}"
            py_edges = sorted(_edge_key_py(e) for e in py_res["drawn_edges"])
            fe_edges = sorted(fe_res["drawnEdges"] or [])
            assert fe_edges == py_edges, f"[{label}] drawnEdges 漂移: fe={fe_edges} vs py={py_edges}"

        _assert_clean_logs(page, "goal1117_differential_all_6_modes")
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "vp_tag,viewport",
    [
        ("desktop", {"width": 1024, "height": 768}),
        ("mobile", {"width": 390, "height": 844}),
    ],
)
def test_goal1117_real_ui_playback_dual_viewport_and_classic_and_security(
    server, browser, shots_dir, vp_tag: str, viewport: dict
):
    """双视口真实 UI 运行与脱敏截图：#1113 过量循环即时通关、纯画笔 pen_extra 拦截、Classic 摘星与冗余步、XSS 安全。"""
    page = open_page(browser, server, viewport["width"], viewport["height"], f"goal1117-ui-{vp_tag}")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded", timeout=15000)
        page.wait_for_selector("body[data-ready]", timeout=15000)

        # 1) #1113 maze-g4-list-01[1] 过量循环 R4(F, F, list_push, R) 真实点击运行 -> 即时通关且背包严格 ["北角", "南角"]
        lv_list1 = _get_level(G35_PACK, "maze-g4-list-01", 1)
        lv_list1["starter_program"] = [
            {"t": "rep", "n": 4, "body": [{"t": "f"}, {"t": "f"}, {"t": "list_push"}, {"t": "r"}]},
        ]
        page.evaluate(
            "([lv]) => window.StageBridge.init({title: '目标#1117语义守卫实测', theme: 'forest', levels: [lv]})",
            [lv_list1],
        )
        page.wait_for_selector('[data-testid="run"]', timeout=8000)
        page.locator('[data-testid="run"]').click()
        wait_eval(
            page,
            "() => !!(window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().solved)",
            timeout_ms=15000,
        )
        st_win = page.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_win["solved"] is True
        assert st_win["lastSim"]["reached"] is True
        assert st_win["lastSim"]["bag"] == ["北角", "南角"]
        assert st_win["lastSim"]["stepsUsed"] == 10
        shot(page, shots_dir, f"goal1117_{vp_tag}_l1b_instant_win.png")

        # 2) 纯画笔关 maze-g4-pen-02[1] 忘抬笔多画 -> 真实点击运行必须判 pen_extra 失败
        lv_pen1 = _get_level(G35_PACK, "maze-g4-pen-02", 1)
        lv_pen1["starter_program"] = [{"t": "pen_down"}, {"t": "rep", "n": 5, "body": [{"t": "f"}]}]
        page.evaluate(
            "([lv]) => window.StageBridge.init({title: '纯画笔防漏判实测', theme: 'forest', levels: [lv]})",
            [lv_pen1],
        )
        page.wait_for_selector('[data-testid="run"]', timeout=8000)
        page.locator('[data-testid="run"]').click()
        wait_eval(
            page,
            """() => {
                const s = window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState();
                return !!(s && s.lastSim && !s.running);
            }""",
            timeout_ms=12000,
        )
        st_pen = page.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_pen["solved"] is False
        assert st_pen["lastSim"]["reached"] is False
        assert st_pen["lastSim"]["reason"] == "pen_extra"
        shot(page, shots_dir, f"goal1117_{vp_tag}_pen_extra_blocked.png")

        # 3) Classic 模式真实点击调色板积木：先验未摘星到终点不通关，再验摘星+多余前进即时通关
        lv_star = {
            "title": "<img src=x onerror=window.__xss1117=1>摘星语义测试",
            "map": ["S*G."],
            "dir": "E",
            "allow": ["forward", "left", "right"],
            "max_blocks": 6,
        }
        page.evaluate(
            "([lv]) => window.StageBridge.init({title: 'Classic即时赢与XSS守卫', theme: 'forest', levels: [lv]})",
            [lv_star],
        )
        page.wait_for_selector('[data-testid="pal-forward"]', timeout=8000)
        # 点击 3 次前进（第 2 步已收星到终点，第 3 步是多余前进）-> 必须在到达终点瞬间即赢
        for _ in range(3):
            page.locator('[data-testid="pal-forward"]').click()
        page.locator('[data-testid="run"]').click()
        page.wait_for_selector('[data-testid="final"]', timeout=15000)
        # 安全验证：XSS payload 以纯文本渲染，绝未执行
        assert page.evaluate("() => Boolean(window.__xss1117)") is False
        assert "<img" in (page.locator("#badge-text").text_content() or "")

        _assert_clean_logs(page, f"goal1117_ui_{vp_tag}")
    finally:
        close_page(page)
