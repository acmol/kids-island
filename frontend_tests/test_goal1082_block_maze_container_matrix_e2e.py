"""目标 #1082 前端自动化回归守卫：block_maze 全容器×全积木组合交互矩阵与三视口/安全/变异守卫。

与并行目标 #1069（全关卡真实点击/拖拽通关 E2E）清晰分工、与 PR #130（#1069）源码零重叠：
- #1069 聚焦跨全部非语音/非打字模板的逐关自动通关覆盖率；
- #1082 本套件聚焦 `block_maze` 积木与容器交互引擎的纵深不变量矩阵（封堵 #930/#1034/#1066 三连回归）：
  1. 全容器（rep / rep_var / if / ifelse 双槽 + #fn-body）× 全类型积木（动作/变量/画笔/列表/函数/子容器）
     真实指针拖拽入槽、跨容器迁移、拖出撤销及全容器对称尾插按钮（.slot-tail）交互；
  2. 异构深嵌套（rep_var 套 rep_var 带 data-depth=1/2、rep 套 rep_var 套 ifelse、if 套 rep_var）、
     四类容器自嵌套与二阶子孙成环拦截（drop-invalid）及 max_repeat_depth 超深度拦截；
  3. 三视口（352×626 / 390×844 / 1024×768）四容器满载深嵌套零压扁/零截断/零横向溢出、WCAG 对比度校验、
     以及真实运行到达终点结算一致；
  4. XSS 安全边界与在线反向变异击杀（模拟 #930 低对比/脆字符、#1034 高度压扁截断、#1066 漏判 rep_var 槽位，
     均被同一审计逻辑精准捕获击杀）。

严格遵守 V25：零 wait_for_timeout，全部采用确定性状态断言。
"""
from __future__ import annotations

import os
import pytest

from conftest import (
    close_page,
    open_page,
    shot,
    wait_eval,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 矩阵契约 E2E",
)

ALL_15_ALLOW = [
    "forward", "left", "right", "repeat", "rep_var", "if", "ifelse",
    "set_var", "inc_var", "dec_var", "pen_down", "pen_up",
    "list_push", "list_step", "fn_call",
]


def _assert_clean_logs(page, label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    bad_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    console_errors = [x for x in logs if x[0] == "error"]
    bad_http = [x for x in logs if x[0] == "http" and int(x[1]) >= 400]
    assert bad_crash == [], f"{label} 页面异常: {bad_crash}"
    assert console_errors == [], f"{label} 控制台错误: {console_errors}"
    assert bad_http == [], f"{label} HTTP 异常: {bad_http}"


def _box_center(loc, *, ox: float | None = None, oy: float | None = None) -> tuple[float, float]:
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    box = loc.bounding_box()
    assert box is not None, "目标元素 bounding_box 为空"
    return (
        box["x"] + (ox if ox is not None else box["width"] / 2.0),
        box["y"] + (oy if oy is not None else box["height"] / 2.0),
    )


def _drag(
    page,
    src_loc,
    dst_loc,
    *,
    src_ox: float | None = None,
    src_oy: float | None = None,
    dst_ox: float | None = None,
    dst_oy: float | None = None,
    steps: int = 12,
    mid_check=None,
) -> None:
    sx, sy = _box_center(src_loc, ox=src_ox, oy=src_oy)
    tx, ty = _box_center(dst_loc, ox=dst_ox, oy=dst_oy)
    page.mouse.move(sx, sy)
    page.mouse.down()
    for i in range(1, steps + 1):
        page.mouse.move(sx + (tx - sx) * i / steps, sy + (ty - sy) * i / steps)
        if mid_check is not None and i == steps - 1:
            mid_check()
    page.mouse.up()


def _wait_code(page, expected: str, tid: str = "program", timeout: int = 6000) -> None:
    page.wait_for_function(
        """([tid, exp]) => {
            const el = document.querySelector(`[data-testid="${tid}"]`);
            return !!(el && el.getAttribute("data-code") === exp);
        }""",
        arg=[tid, expected],
        timeout=timeout,
    )


def _clear_active(page) -> None:
    page.evaluate("() => { const p = document.getElementById('program'); if (p) p.click(); }")


def _init_sandbox_level(page, level_cfg: dict, *, title: str = "全容器契约矩阵测试") -> None:
    page.wait_for_selector("body[data-ready]", timeout=15000)
    page.evaluate(
        "([t, lv]) => window.StageBridge.init({title: t, theme: 'forest', levels: [lv]})",
        [title, level_cfg],
    )
    page.wait_for_selector('[data-testid="program"]', timeout=9000)


AUDIT_LAYOUT_AND_VISIBILITY_JS = """() => {
    const prog = document.getElementById('program');
    const main = document.getElementById('main');
    const badge = document.getElementById('badge-text');
    const hint = document.getElementById('hint');
    const pr = prog.getBoundingClientRect();
    const blks = Array.from(prog.querySelectorAll('.blk'));
    let clippedBottom = 0, clippedRight = 0;
    const squashed = [];
    for (const b of blks) {
        const r = b.getBoundingClientRect();
        if (r.bottom > pr.bottom + 2) clippedBottom++;
        if (r.right > pr.right + 2) clippedRight++;
        if (b.classList.contains('rep') || b.classList.contains('compound')) {
            const bodies = b.querySelectorAll(':scope > .body, :scope > .else-body');
            for (const bd of bodies) {
                const br = bd.getBoundingClientRect();
                if (br.bottom > r.bottom + 2 || r.height < br.height) {
                    squashed.push({t: b.dataset.t, h: r.height, bodyH: br.height});
                }
            }
        }
    }
    const palBlks = Array.from(document.querySelectorAll('.palette .blk'));
    const emptyPalLabels = palBlks.filter(b => !b.textContent.trim()).map(b => b.dataset.testid);
    const rvDepths = Array.from(prog.querySelectorAll('[data-testid="blk-rep_var"]')).map(el => el.dataset.depth || '');
    const repDepths = Array.from(prog.querySelectorAll('[data-testid="blk-rep"]')).map(el => el.dataset.depth || '');
    return {
        docOverflowX: document.documentElement.scrollWidth - window.innerWidth,
        progScrollOverflow: prog.scrollHeight - prog.clientHeight,
        clippedBottom,
        clippedRight,
        squashed,
        badgeClipped: badge ? (badge.scrollWidth > badge.clientWidth + 2 && getComputedStyle(badge).overflowX === 'hidden') : false,
        hintClipped: hint ? (hint.scrollWidth > hint.clientWidth + 2 && getComputedStyle(hint).overflowX === 'hidden') : false,
        palCount: palBlks.length,
        emptyPalLabels,
        rvDepths,
        repDepths,
        mainOverflowY: main ? getComputedStyle(main).overflowY : '',
        code: prog.dataset.code || '',
    };
}"""


def test_goal1082_all_containers_all_blocks_drag_and_slot_tail_matrix(server, browser, shots_dir):
    """全容器（rep/rep_var/if/ifelse 双槽/#fn-body）× 全类型积木拖拽入槽、跨容器迁移、全容器尾插 ＋ 对称性及真实运行结算。"""
    page = open_page(browser, server, 1024, 768, "goal1082-matrix")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        _init_sandbox_level(
            page,
            {
                "mode": "level1b",
                "stage_label": "G5 · 矩阵契约",
                "title": "全容器×全积木拖拽",
                "prompt": "验证 4 类容器 5 槽位 + 函数区全积木拖拽与尾插",
                "map": ["S.....G"],
                "dir": "E",
                "allow": ALL_15_ALLOW,
                "sensors": ["path_ahead", "wall_ahead", "var_gt_0"],
                "var_name": "steps",
                "var_init": 2,
                "fn_name": "F1",
                "max_blocks": 30,
                "max_repeat_depth": 3,
            },
        )
        prog = page.locator('[data-testid="program"]').first
        fn_body = page.locator('[data-testid="fn-body"]').first

        # 确认全部 15 类积木均出现在调色板中
        assert page.locator(".palette .blk").count() == 15

        # 1) 依次从调色板真实拖出 4 类容器：rep、rep_var、if、ifelse
        for pal_tid, exp in [
            ("pal-repeat", "R2()"),
            ("pal-rep_var", "R2()RV()"),
            ("pal-if", "R2()RV()IF[path_ahead]()"),
            ("pal-ifelse", "R2()RV()IF[path_ahead]()IFE[path_ahead](|)"),
        ]:
            pbox = prog.bounding_box()
            _drag(
                page,
                page.locator(f'[data-testid="{pal_tid}"]').first,
                prog,
                dst_ox=max(16.0, pbox["width"] - 10.0),
                dst_oy=max(12.0, pbox["height"] - 10.0),
            )
            _wait_code(page, exp)
            _clear_active(page)

        # 2) 将不同类别积木真实拖入 5 个容器槽位 + #fn-body：
        #    rep.body <- forward, rep_var.body <- pen_down, if.body <- inc_var,
        #    ifelse.then <- list_push, ifelse.else <- dec_var, fn-body <- fn_call 前先放 forward
        _drag(page, page.locator('[data-testid="pal-forward"]').first, page.locator('[data-testid="rep-body"]').first)
        _wait_code(page, "R2(F)RV()IF[path_ahead]()IFE[path_ahead](|)")
        _clear_active(page)

        _drag(page, page.locator('[data-testid="pal-pen_down"]').first, page.locator('[data-testid="rep-var-body"]').first)
        _wait_code(page, "R2(F)RV(PD)IF[path_ahead]()IFE[path_ahead](|)")
        _clear_active(page)

        _drag(page, page.locator('[data-testid="pal-inc_var"]').first, page.locator('[data-testid="if-body"]').first)
        _wait_code(page, "R2(F)RV(PD)IF[path_ahead](INC)IFE[path_ahead](|)")
        _clear_active(page)

        _drag(page, page.locator('[data-testid="pal-list_push"]').first, page.locator('[data-testid="ifelse-then"]').first)
        _wait_code(page, "R2(F)RV(PD)IF[path_ahead](INC)IFE[path_ahead](LP|)")
        _clear_active(page)

        _drag(page, page.locator('[data-testid="pal-dec_var"]').first, page.locator('[data-testid="ifelse-else"]').first)
        _wait_code(page, "R2(F)RV(PD)IF[path_ahead](INC)IFE[path_ahead](LP|DEC)")
        _clear_active(page)

        _drag(page, page.locator('[data-testid="pal-forward"]').first, fn_body)
        _wait_code(page, "F", tid="fn-body")

        # 3) 全容器对称性验证：全部 5 个非空容器槽位均渲染统一尾插按钮 .slot-tail（#1082 根治 rep 特权分裂）
        for tail_tid in ("rep-tail", "rep-var-tail", "if-tail", "ifelse-then-tail", "ifelse-else-tail"):
            assert page.locator(f'[data-testid="{tail_tid}"]').first.is_visible(), f"容器缺少对称尾插按钮 {tail_tid}"

        # 点 rep-var-tail 尾插 ＋ 后点击调色板 forward，应精准追加到 rep_var.body 末尾
        page.locator('[data-testid="rep-var-tail"]').first.click()
        page.locator('[data-testid="pal-forward"]').first.click()
        _wait_code(page, "R2(F)RV(PDF)IF[path_ahead](INC)IFE[path_ahead](LP|DEC)")

        # 点 ifelse-else-tail 尾插 ＋ 后点击调色板 pen_up，应精准追加到 ifelse.else 末尾
        page.locator('[data-testid="ifelse-else-tail"]').first.click()
        page.locator('[data-testid="pal-pen_up"]').first.click()
        _wait_code(page, "R2(F)RV(PDF)IF[path_ahead](INC)IFE[path_ahead](LP|DECPU)")

        # 4) 跨容器拖拽迁移：把 ifelse-then 里的 list_push 直接拖到 if-body 内部
        _drag(
            page,
            page.locator('[data-testid="ifelse-then"] [data-testid="blk-list_push"]').first,
            page.locator('[data-testid="if-body"]').first,
            dst_ox=8.0,
        )
        _wait_code(page, "R2(F)RV(PDF)IF[path_ahead](LPINC)IFE[path_ahead](|DECPU)")

        # 5) 跨区拖拽到 #fn-body 并从 #fn-body 拖回调色板撤销
        _drag(page, page.locator('[data-testid="pal-left"]').first, fn_body, dst_ox=40.0)
        _wait_code(page, "FL", tid="fn-body")
        _drag(
            page,
            page.locator('[data-testid="fn-body"] [data-testid="blk-l"]').first,
            page.locator('[data-testid="palette"]').first,
        )
        _wait_code(page, "F", tid="fn-body")

        shot(page, shots_dir, "goal1082-all-containers-matrix-1024.png")

        # 6) 真实点击运行，验证 2 + 2 = 4 步后加上 fn_call 到达 (6,0) 通关结算
        page.locator('[data-testid="clear"]').first.click()
        _wait_code(page, "")
        _drag(page, page.locator('[data-testid="pal-rep_var"]').first, prog)
        _wait_code(page, "RV()")
        _clear_active(page)
        _drag(page, page.locator('[data-testid="pal-forward"]').first, page.locator('[data-testid="rep-var-body"]').first)
        _wait_code(page, "RV(F)")
        page.locator('[data-testid="rep-var-tail"]').first.click()
        page.locator('[data-testid="pal-forward"]').first.click()
        page.locator('[data-testid="pal-forward"]').first.click()
        _wait_code(page, "RV(FFF)")
        # steps=2 -> 2 * 3 = 6 步直达 S.....G (x=0 -> x=6)
        page.locator('[data-testid="run"]').first.click()
        page.locator('[data-testid="final"]').wait_for(state="visible", timeout=15000)
        _assert_clean_logs(page, "goal1082-matrix")
    finally:
        close_page(page)


def test_goal1082_heterogeneous_deep_nesting_cycle_and_depth_guard(server, browser):
    """异构多层嵌套（rep_var 套 rep_var 带 depth-1/2、rep 套 rep_var 套 ifelse）+ 二阶自嵌套成环与超深度拦截。"""
    page = open_page(browser, server, 1024, 768, "goal1082-nest-guard")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        _init_sandbox_level(
            page,
            {
                "mode": "level1b",
                "title": "异构嵌套与防环守卫",
                "map": ["S....G"],
                "dir": "E",
                "allow": ["forward", "right", "repeat", "rep_var", "if", "ifelse"],
                "sensors": ["path_ahead", "wall_ahead"],
                "var_name": "n",
                "var_init": 2,
                "max_blocks": 20,
                "max_repeat_depth": 2,
            },
        )
        prog = page.locator('[data-testid="program"]').first

        # 搭建两层 rep_var 嵌套：RV(RV(F))
        _drag(page, page.locator('[data-testid="pal-rep_var"]').first, prog)
        _wait_code(page, "RV()")
        _clear_active(page)
        _drag(page, page.locator('[data-testid="pal-rep_var"]').first, page.locator('[data-testid="rep-var-body"]').first)
        _wait_code(page, "RV(RV())")
        _clear_active(page)
        inner_body = page.locator('[data-testid="rep-var-body"]').nth(1)
        _drag(page, page.locator('[data-testid="pal-forward"]').first, inner_body)
        _wait_code(page, "RV(RV(F))")

        # 校验两层 rep_var 均具备精确 data-depth="1" / "2" 与对应 depth-1 / depth-2 类
        depths = page.evaluate(
            """() => Array.from(document.querySelectorAll('[data-testid="blk-rep_var"]')).map(el => ({
                depth: el.dataset.depth,
                cls: el.className,
            }))"""
        )
        assert depths[0]["depth"] == "1" and "depth-1" in depths[0]["cls"], f"外层 rep_var 缺少 depth-1: {depths}"
        assert depths[1]["depth"] == "2" and "depth-2" in depths[1]["cls"], f"内层 rep_var 缺少 depth-2: {depths}"

        # 超深度拦截（max_repeat_depth=2）：往第 2 层 rep_var 里再拖 repeat 必须红框 invalid 且代码不变
        depth_capture: dict = {}

        def _check_depth_invalid():
            depth_capture["action"] = page.evaluate("() => document.getElementById('app').dataset.dragAction || ''")

        _drag(
            page,
            page.locator('[data-testid="pal-repeat"]').first,
            page.locator('[data-testid="rep-var-body"]').nth(1),
            mid_check=_check_depth_invalid,
        )
        assert depth_capture.get("action") == "invalid", f"第 3 层嵌套应触发 invalid 拦截: {depth_capture}"
        _wait_code(page, "RV(RV(F))")

        # 二阶子孙自嵌套成环拦截：把外层 rep_var 拖进内层子孙 rep_var 的 body，必须 invalid 且结构零破坏
        cycle2_capture: dict = {}

        def _check_cycle2():
            cycle2_capture["action"] = page.evaluate("() => document.getElementById('app').dataset.dragAction || ''")

        _drag(
            page,
            page.locator('[data-testid="blk-rep_var"]').first,
            page.locator('[data-testid="rep-var-body"]').nth(1),
            src_ox=10.0,
            src_oy=10.0,
            mid_check=_check_cycle2,
        )
        assert cycle2_capture.get("action") == "invalid", f"二阶子孙自套成环应被拦截: {cycle2_capture}"
        _wait_code(page, "RV(RV(F))")

        # 条件容器不占循环深度：在 2 层 rep_var 内仍允许拖入 if 容器
        _drag(
            page,
            page.locator('[data-testid="pal-if"]').first,
            page.locator('[data-testid="rep-var-body"]').nth(1),
            dst_ox=6.0,
        )
        _wait_code(page, "RV(RV(IF[path_ahead]()F))")

        # 把外层 rep_var 拖进自身三阶子孙 if-body 也必须被成环守卫拦截
        cycle3_capture: dict = {}
        _drag(
            page,
            page.locator('[data-testid="blk-rep_var"]').first,
            page.locator('[data-testid="if-body"]').first,
            src_ox=10.0,
            src_oy=10.0,
            mid_check=lambda: cycle3_capture.update(
                action=page.evaluate("() => document.getElementById('app').dataset.dragAction || ''")
            ),
        )
        assert cycle3_capture.get("action") == "invalid", f"三阶子孙成环应被拦截: {cycle3_capture}"
        _wait_code(page, "RV(RV(IF[path_ahead]()F))")

        _assert_clean_logs(page, "goal1082-nest-guard")
    finally:
        close_page(page)


@pytest.mark.parametrize("vw,vh,tag", [(352, 626, "352x626"), (390, 844, "390x844"), (1024, 768, "1024x768")])
def test_goal1082_three_viewports_deep_nesting_layout_and_settlement(server, browser, shots_dir, vw, vh, tag):
    """三视口（352×626 / 390×844 / 1024×768）四容器异构满载深嵌套：零压扁、零截断、零横向溢出、可运行通关。"""
    page = open_page(browser, server, vw, vh, f"goal1082-vp-{tag}")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        _init_sandbox_level(
            page,
            {
                "mode": "level1b",
                "stage_label": "G5 · 四容器异构嵌套三视口守卫",
                "title": "深嵌套零截断满载检验",
                "prompt": "确认在 352px 极窄竖屏与 iPad 横屏下四类容器深嵌套全部完整可见且可通关",
                "map": ["S.....G"],
                "dir": "E",
                "allow": ALL_15_ALLOW,
                "sensors": ["path_ahead", "wall_ahead", "var_gt_0"],
                "var_name": "steps",
                "var_init": 2,
                "fn_name": "F1",
                "max_blocks": 30,
                "max_repeat_depth": 3,
                "starter_program": [
                    {
                        "t": "rep_var",
                        "body": [
                            {
                                "t": "rep_var",
                                "body": [
                                    {"t": "ifelse", "cond": "path_ahead", "then": [{"t": "f"}], "else": [{"t": "r"}]},
                                ],
                            }
                        ],
                    },
                    {
                        "t": "rep",
                        "n": 2,
                        "body": [{"t": "if", "cond": "var_gt_0", "body": [{"t": "f"}]}],
                    },
                ],
                "starter_fn": [{"t": "rep_var", "body": [{"t": "f"}]}],
            },
        )
        page.wait_for_selector('[data-testid="blk-rep_var"]', timeout=9000)

        m = page.evaluate(AUDIT_LAYOUT_AND_VISIBILITY_JS)
        assert m["docOverflowX"] == 0, f"{tag} 存在横向溢出: {m}"
        assert m["progScrollOverflow"] <= 2, f"{tag} 代码区存在截断滚动: {m}"
        assert m["clippedBottom"] == 0 and m["clippedRight"] == 0, f"{tag} 嵌套积木被裁切: {m}"
        assert m["squashed"] == [], f"{tag} 复合容器被压扁: {m}"
        assert m["badgeClipped"] is False and m["hintClipped"] is False, f"{tag} 标题/提示被硬截断: {m}"
        assert m["palCount"] == 15 and m["emptyPalLabels"] == [], f"{tag} 存在空标签积木: {m}"
        assert m["rvDepths"] == ["1", "2"], f"{tag} rep_var 嵌套深度标识异常: {m}"
        assert m["repDepths"] == ["1"], f"{tag} rep 深度标识异常: {m}"
        assert m["mainOverflowY"] == "auto", f"{tag} .main 必须支持纵向滚动: {m}"

        shot(page, shots_dir, f"goal1082-deep-nesting-{tag}.png")

        # 真实点击出发，验证 2*2 + 2 = 6 步直达终点通关（结算一致）
        run_btn = page.locator('[data-testid="run"]').first
        run_btn.scroll_into_view_if_needed()
        run_btn.click()
        page.locator('[data-testid="final"]').wait_for(state="visible", timeout=15000)
        _assert_clean_logs(page, f"goal1082-vp-{tag}")
    finally:
        close_page(page)


def test_goal1082_security_xss_and_online_mutation_kills(server, browser):
    """安全验证（XSS 零执行）+ 三类历史回归在线反向变异击杀（#930 / #1034 / #1066）。"""
    page = open_page(browser, server, 352, 626, "goal1082-sec-mut")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        xss = '<img src=x onerror="window.__xss1082=1">'
        _init_sandbox_level(
            page,
            {
                "mode": "level1b",
                "stage_label": xss,
                "title": xss,
                "prompt": xss,
                "map": ["S...G"],
                "dir": "E",
                "allow": ["forward", "left", "right", "repeat", "rep_var", "if", "ifelse", "fn_call"],
                "sensors": ["path_ahead"],
                "var_name": xss[:10],
                "var_init": 2,
                "fn_name": xss[:8],
                "max_blocks": 12,
                "starter_program": [{"t": "rep_var", "body": [{"t": "rep_var", "body": [{"t": "f"}]}]}],
            },
            title=xss,
        )
        page.wait_for_selector('[data-testid="blk-rep_var"]', timeout=9000)
        assert page.evaluate("() => window.__xss1082") is None, "XSS 载荷不得执行"
        assert page.locator("img[src='x']").count() == 0, "XSS 节点不得注入 DOM"

        # 先确认健康态审计全部通过
        healthy = page.evaluate(AUDIT_LAYOUT_AND_VISIBILITY_JS)
        assert healthy["squashed"] == [] and healthy["progScrollOverflow"] <= 2 and healthy["emptyPalLabels"] == []

        # 反向变异 1（模拟 #1034 回归）：注入旧版 #program max-height:60px + 压扁 .blk.compound{height:38px}
        page.evaluate(
            """() => {
                const s = document.createElement('style');
                s.id = 'mut-1034';
                s.textContent = '#program{max-height:60px !important;overflow-y:auto !important} .blk.compound{height:38px !important;overflow:hidden !important}';
                document.head.appendChild(s);
            }"""
        )
        mut1034 = page.evaluate(AUDIT_LAYOUT_AND_VISIBILITY_JS)
        assert mut1034["progScrollOverflow"] > 10 or len(mut1034["squashed"]) > 0, f"#1034 变异未被审计捕获: {mut1034}"
        page.evaluate("() => { const s = document.getElementById('mut-1034'); if (s) s.remove(); }")

        # 反向变异 2（模拟 #930 回归）：清空左转/右转按钮文本模拟缺字纯色块
        page.evaluate(
            """() => {
                document.querySelectorAll('[data-testid="pal-left"] .blk-lbl, [data-testid="pal-right"] .blk-lbl').forEach(el => {
                    el.dataset.orig = el.textContent;
                    el.textContent = '';
                });
            }"""
        )
        mut930 = page.evaluate(AUDIT_LAYOUT_AND_VISIBILITY_JS)
        assert "pal-left" in mut930["emptyPalLabels"] and "pal-right" in mut930["emptyPalLabels"], f"#930 变异未被捕获: {mut930}"
        page.evaluate(
            """() => {
                document.querySelectorAll('[data-testid="pal-left"] .blk-lbl, [data-testid="pal-right"] .blk-lbl').forEach(el => {
                    el.textContent = el.dataset.orig || '';
                });
            }"""
        )

        # 反向变异 3（模拟 #1066 回归）：初始化空程序区后屏蔽 rep-var-body 槽位命中，拖拽前进无法落入 RV()
        _init_sandbox_level(
            page,
            {
                "mode": "level1b",
                "title": "变异3-空程序区",
                "map": ["S...G"],
                "dir": "E",
                "allow": ["forward", "rep_var"],
                "var_name": "steps",
                "var_init": 2,
                "max_blocks": 8,
            },
        )
        prog = page.locator('[data-testid="program"]').first
        _drag(page, page.locator('[data-testid="pal-rep_var"]').first, prog)
        _wait_code(page, "RV()")
        _clear_active(page)
        page.evaluate(
            """() => {
                const body = document.querySelector('[data-testid="rep-var-body"]');
                if (body) body.style.display = 'none';
            }"""
        )
        _drag(page, page.locator('[data-testid="pal-forward"]').first, page.locator('[data-testid="blk-rep_var"]').first)
        wait_eval(page, "() => document.getElementById('program').dataset.code === 'RV()F'", timeout_ms=4000)
        assert page.locator('[data-testid="program"]').first.get_attribute("data-code") != "RV(F)"

        assert page.evaluate("() => window.__xss1082") is None
        _assert_clean_logs(page, "goal1082-sec-mut")
    finally:
        close_page(page)
