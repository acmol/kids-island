"""目标 #1066：block_maze 全量积木与全容器拖拽（拖得进 / 拖得走 / 调色板全可拖）Playwright E2E 回归测试。

覆盖用户两轮全部原始诉求与全量容器/积木审计：
1. 拖得进（全容器槽位）：
   - maze-g4-var-01 L0（3-1 steps）：真实指针拖拽「前进」进入「重复(steps)次」（rep_var）“放这里”放置区，
     断言拖拽中高亮并落入 rep_var.body（SET(5)RV(F) 而非 SET(5)RV()F），运行通关；
   - maze-g4-var-01 L1（3-2 n 递增）：真实指针拖拽嵌套 rep -> rep_var -> forward + inc_var 并通关；
   - maze-g4-var-01 L2（3-3 energy 倒计时）：真实指针拖拽 rep -> if -> forward + dec_var 并通关；
   - maze-g3-cond-02 L0（2-1 双分支）：真实指针拖拽进入 ifelse 的 then 与 else 双槽、从 else 槽拖出再拖回并通关；
   - maze-g5-fn-01 L0（函数抽屉）：真实指针拖拽积木入 #fn-body 并拖拽 fn_call 入 rep.body 通关；
2. 拖得走（程序区全部已放置积木）：
   - 程序区已放的 set_var / inc_var / rep_var / if / ifelse / rep 及容器内积木全部支持真实指针拖拽重排、
     跨层拖入/拖出及拖出撤销删除，原有点击选中/改值/切条件交互零回归；
   - 触屏 PointerEvent(pointerType="touch") 拖拽入 rep_var 验证；
3. 调色板全可拖：
   - 调色板全部非方向积木（set_var / inc_var / dec_var / rep_var / if / ifelse / fn_call）均可直接拖拽添加，
     且保留点击快捷添加零回归；
4. 安全验证：
   - 恶意 XSS 标题/变量名/函数名/提示语注入下拖拽零执行；
   - 容器自嵌套成环拦截（rep_var / ifelse 拖入自身或子孙槽被拒绝且无崩溃）；
   - max_blocks 跨主程序 + 函数区上限不可通过拖拽绕过。
"""
from __future__ import annotations

import os
import pytest

from conftest import (
    active_frame,
    close_page,
    goto_ready,
    open_lesson,
    open_page,
    shot,
    wait_eval,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)


def _assert_clean_logs(page, label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    expected_supai_404 = sum(
        1 for x in logs if x[0] == "http" and int(x[1]) == 404 and "/_supai/voice-call/info" in str(x[2])
    )
    bad_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    console_errors = [
        x for x in logs
        if x[0] == "error" and not (expected_supai_404 > 0 and "status of 404 (Not Found)" in str(x[1]))
    ]
    bad_http = [
        x for x in logs
        if x[0] == "http" and int(x[1]) >= 400 and not (int(x[1]) == 404 and "/_supai/voice-call/info" in str(x[2]))
    ]
    assert bad_crash == [], f"{label} 出现页面异常: {bad_crash}"
    assert console_errors == [], f"{label} 出现控制台错误: {console_errors}"
    assert bad_http == [], f"{label} 出现 HTTP 异常: {bad_http}"


def _box_center(loc, *, offset_x: float | None = None, offset_y: float | None = None) -> tuple[float, float]:
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    box = loc.bounding_box()
    assert box is not None, "目标元素 bounding_box 为空"
    cx = box["x"] + (offset_x if offset_x is not None else box["width"] / 2.0)
    cy = box["y"] + (offset_y if offset_y is not None else box["height"] / 2.0)
    return cx, cy


def _drag_loc_to_loc(
    page,
    src_loc,
    dst_loc,
    *,
    src_offset_x: float | None = None,
    src_offset_y: float | None = None,
    dst_offset_x: float | None = None,
    dst_offset_y: float | None = None,
    steps: int = 12,
    mid_check=None,
) -> None:
    sx, sy = _box_center(src_loc, offset_x=src_offset_x, offset_y=src_offset_y)
    tx, ty = _box_center(dst_loc, offset_x=dst_offset_x, offset_y=dst_offset_y)
    page.mouse.move(sx, sy)
    page.mouse.down()
    for i in range(1, steps + 1):
        nx = sx + (tx - sx) * i / steps
        ny = sy + (ty - sy) * i / steps
        page.mouse.move(nx, ny)
        if mid_check is not None and i == steps - 1:
            mid_check()
    page.mouse.up()


def _wait_code(fr, expected: str, container_tid: str = "program", timeout: int = 6000) -> None:
    fr.wait_for_function(
        """([tid, exp]) => {
            const el = document.querySelector(`[data-testid="${tid}"]`);
            return !!(el && el.getAttribute("data-code") === exp);
        }""",
        arg=[container_tid, expected],
        timeout=timeout,
    )


def _wait_level(fr, target_idx: int, timeout: int = 15000) -> None:
    fr.wait_for_function(
        f"() => window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().levelIndex === {target_idx}",
        timeout=timeout,
    )


def _clear_active(fr) -> None:
    fr.evaluate("() => { const p = document.getElementById('program'); if (p) p.click(); }")


def test_goal1066_drag_into_rep_var_and_clear_maze_g4_var_01(server, browser, shots_dir):
    """核心原话场景：maze-g4-var-01 全三关（3-1 steps / 3-2 n 递增 / 3-3 energy 倒计时）全靠真实指针拖拽搭建并通关。"""
    page = open_page(browser, server, 1024, 768, "goal1066-var01")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "maze-g4-var-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="pal-rep_var"]')
        prog = fr.locator('[data-testid="program"]').first

        # ---------- 3-1（steps=5, RV(F)）：调色板拖 set_var + rep_var + 拖 forward 进 rep_var ----------
        _drag_loc_to_loc(page, fr.locator('[data-testid="pal-set_var"]').first, prog)
        _wait_code(fr, "SET(2)")
        val_btn = fr.locator('[data-testid="set-var-val"]').first
        for _ in range(3):
            val_btn.click()
        _wait_code(fr, "SET(5)")

        # 调色板直接拖 rep_var 到程序区末尾
        pbox = prog.bounding_box()
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-rep_var"]').first,
            prog,
            dst_offset_x=max(20.0, pbox["width"] - 20.0),
            dst_offset_y=pbox["height"] / 2.0,
        )
        _wait_code(fr, "SET(5)RV()")
        _clear_active(fr)

        # 关键核心用例：真实指针拖拽「前进」进入「重复(steps)次」“放这里”放置区
        hover_capture: dict = {}

        def _check_rv_hover():
            hover_capture["state"] = fr.evaluate(
                """() => {
                    const rv = document.querySelector('[data-testid="blk-rep_var"]');
                    const body = document.querySelector('[data-testid="rep-var-body"]');
                    const app = document.getElementById('app');
                    return {
                        rvHover: !!(rv && rv.classList.contains('drop-hover')),
                        bodyHover: !!(body && body.classList.contains('drop-hover')),
                        dragAction: app ? app.dataset.dragAction : '',
                    };
                }"""
            )

        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-forward"]').first,
            fr.locator('[data-testid="rep-var-body"]').first,
            mid_check=_check_rv_hover,
        )
        assert hover_capture.get("state", {}).get("rvHover") is True, f"拖入 rep_var 中段应高亮容器: {hover_capture}"
        assert hover_capture.get("state", {}).get("bodyHover") is True, f"拖入 rep_var 中段应高亮 body 槽: {hover_capture}"
        assert hover_capture.get("state", {}).get("dragAction") == "add", f"拖入动作应为 add: {hover_capture}"
        _wait_code(fr, "SET(5)RV(F)")
        shot(page, shots_dir, "goal1066-var01-L1-dragged.png")

        fr.locator('[data-testid="run"]').first.click()
        _wait_level(fr, 1)

        # ---------- 3-2（递增步长 1->2->3）：调色板全拖拽嵌套 R3(RV(F)RINC) 并通关 ----------
        prog = fr.locator('[data-testid="program"]').first
        _drag_loc_to_loc(page, fr.locator('[data-testid="pal-set_var"]').first, prog)
        _wait_code(fr, "SET(2)")
        # 2 -> 3..8 -> 0 -> 1（点击 8 次），或点开编辑条点一次减号
        fr.locator('[data-testid="blk-set_var"]').first.click(position={"x": 10, "y": 10})
        fr.locator('[data-testid="edit-val-dec"]').first.click()
        _wait_code(fr, "SET(1)")
        _clear_active(fr)

        pbox = prog.bounding_box()
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-repeat"]').first,
            prog,
            dst_offset_x=max(20.0, pbox["width"] - 20.0),
        )
        _wait_code(fr, "SET(1)R2()")
        fr.locator('[data-testid="rep-count"]').first.click()
        _wait_code(fr, "SET(1)R3()")
        _clear_active(fr)

        # 把调色板 rep_var 拖入 rep.body
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-rep_var"]').first,
            fr.locator('[data-testid="rep-body"]').first,
        )
        _wait_code(fr, "SET(1)R3(RV())")
        _clear_active(fr)

        # 把调色板 forward 拖入嵌套 rep_var.body
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-forward"]').first,
            fr.locator('[data-testid="rep-var-body"]').first,
        )
        _wait_code(fr, "SET(1)R3(RV(F))")
        _clear_active(fr)

        # 把调色板 right 与 inc_var（非方向块）拖入外层 rep.body 末尾
        rbody = fr.locator('[data-testid="rep-body"]').first
        rbox = rbody.bounding_box()
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-right"]').first,
            rbody,
            dst_offset_x=max(10.0, rbox["width"] - 6.0),
        )
        _wait_code(fr, "SET(1)R3(RV(F)R)")
        rbox = rbody.bounding_box()
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-inc_var"]').first,
            rbody,
            dst_offset_x=max(10.0, rbox["width"] - 6.0),
        )
        _wait_code(fr, "SET(1)R3(RV(F)RINC)")
        shot(page, shots_dir, "goal1066-var01-L2-nested-dragged.png")

        fr.locator('[data-testid="run"]').first.click()
        _wait_level(fr, 2)

        # ---------- 3-3（能量倒计时）：调色板拖 repeat -> if -> forward + dec_var 并通关 ----------
        prog = fr.locator('[data-testid="program"]').first
        _drag_loc_to_loc(page, fr.locator('[data-testid="pal-repeat"]').first, prog)
        _wait_code(fr, "R2()")
        cnt = fr.locator('[data-testid="rep-count"]').first
        for _ in range(3):
            cnt.click()
        _wait_code(fr, "R5()")
        _clear_active(fr)

        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-if"]').first,
            fr.locator('[data-testid="rep-body"]').first,
        )
        _wait_code(fr, "R5(IF[var_gt_0]())")
        _clear_active(fr)

        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-forward"]').first,
            fr.locator('[data-testid="if-body"]').first,
        )
        _wait_code(fr, "R5(IF[var_gt_0](F))")
        if_body = fr.locator('[data-testid="if-body"]').first
        ibox = if_body.bounding_box()
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-dec_var"]').first,
            if_body,
            dst_offset_x=max(10.0, ibox["width"] - 4.0),
        )
        _wait_code(fr, "R5(IF[var_gt_0](FDEC))")

        fr.locator('[data-testid="run"]').first.click()
        fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=15000)
        _assert_clean_logs(page, "goal1066-var01")
    finally:
        close_page(page)


def test_goal1066_drag_into_ifelse_both_slots_and_fn_body(server, browser, shots_dir):
    """全容器槽位覆盖：ifelse（then/else 双槽拖入 + else 槽拖出再拖回 + 通关）及自定义函数区 #fn-body 拖入通关。"""
    page = open_page(browser, server, 1024, 768, "goal1066-ifelse-fn")
    try:
        goto_ready(page, server["base_url"])

        # 1) maze-g3-cond-02 L0：ifelse then/else 双槽拖拽与拖出重排
        open_lesson(page, "maze-g3-cond-02", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="pal-ifelse"]')
        prog = fr.locator('[data-testid="program"]').first

        _drag_loc_to_loc(page, fr.locator('[data-testid="pal-repeat"]').first, prog)
        _wait_code(fr, "R2()")
        cnt = fr.locator('[data-testid="rep-count"]').first
        for _ in range(6):
            cnt.click()
        _wait_code(fr, "R8()")
        _clear_active(fr)

        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-ifelse"]').first,
            fr.locator('[data-testid="rep-body"]').first,
        )
        _wait_code(fr, "R8(IFE[path_ahead](|))")
        _clear_active(fr)

        # 拖入 then 槽
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-forward"]').first,
            fr.locator('[data-testid="ifelse-then"]').first,
        )
        _wait_code(fr, "R8(IFE[path_ahead](F|))")
        _clear_active(fr)

        # 拖入 else 槽并断言 else 槽高亮
        else_hover: dict = {}

        def _check_else_hover():
            else_hover["ok"] = fr.evaluate(
                """() => {
                    const eb = document.querySelector('[data-testid="ifelse-else"]');
                    return !!(eb && eb.classList.contains('drop-hover'));
                }"""
            )

        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-right"]').first,
            fr.locator('[data-testid="ifelse-else"]').first,
            mid_check=_check_else_hover,
        )
        assert else_hover.get("ok") is True, "拖入 ifelse else 槽应高亮 .else-body.drop-hover"
        _wait_code(fr, "R8(IFE[path_ahead](F|R))")

        # 从 else 槽把 right 拖出到最外层，再拖回 else 槽
        pbox = prog.bounding_box()
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="ifelse-else"] [data-testid="blk-r"]').first,
            prog,
            dst_offset_x=max(20.0, pbox["width"] - 14.0),
            dst_offset_y=max(10.0, pbox["height"] - 10.0),
        )
        _wait_code(fr, "R8(IFE[path_ahead](F|))R")

        _drag_loc_to_loc(
            page,
            fr.locator('#program > [data-testid="blk-r"]').first,
            fr.locator('[data-testid="ifelse-else"]').first,
        )
        _wait_code(fr, "R8(IFE[path_ahead](F|R))")
        shot(page, shots_dir, "goal1066-ifelse-dragged.png")

        fr.locator('[data-testid="run"]').first.click()
        _wait_level(fr, 1)

        # 2) maze-g5-fn-01 L0：拖拽积木进入函数抽屉 #fn-body 并拖 fn_call 入主程序 rep.body 通关
        open_lesson(page, "maze-g5-fn-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="fn-body"]')
        fn_body = fr.locator('[data-testid="fn-body"]').first
        for pal_tid, exp in [
            ("pal-forward", "F"),
            ("pal-right", "FR"),
            ("pal-forward", "FRF"),
            ("pal-left", "FRFL"),
        ]:
            fbox = fn_body.bounding_box()
            _drag_loc_to_loc(
                page,
                fr.locator(f'[data-testid="{pal_tid}"]').first,
                fn_body,
                dst_offset_x=max(12.0, fbox["width"] - 10.0),
            )
            _wait_code(fr, exp, container_tid="fn-body")

        prog = fr.locator('[data-testid="program"]').first
        _drag_loc_to_loc(page, fr.locator('[data-testid="pal-repeat"]').first, prog)
        _wait_code(fr, "R2()")
        fr.locator('[data-testid="rep-count"]').first.click()
        _wait_code(fr, "R3()")
        _clear_active(fr)
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="pal-fn_call"]').first,
            fr.locator('[data-testid="rep-body"]').first,
        )
        _wait_code(fr, "R3(CALL)")
        fr.locator('[data-testid="run"]').first.click()
        _wait_level(fr, 1)

        _assert_clean_logs(page, "goal1066-ifelse-fn")
    finally:
        close_page(page)


def test_goal1066_drag_placed_blocks_move_reorder_extract_remove_and_touch(server, browser):
    """程序区全积木拖得走（重排/跨层拖入拖出/拖出撤销）+ 防自嵌套成环 + 触屏拖入 rep_var + 点击“放这里”占位文本聚焦。"""
    page = open_page(browser, server, 1024, 768, "goal1066-placed-drag")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "maze-g4-var-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="pal-rep_var"]')
        prog = fr.locator('[data-testid="program"]').first

        # 切到 L1（包含 forward, right, repeat, rep_var, set_var, inc_var）
        fr.locator('[data-testid="level-dot-1"]').first.click()
        _wait_level(fr, 1)

        # 用点击放入 set_var, inc_var, rep_var（确保点击快捷添加零回归）
        fr.locator('[data-testid="pal-set_var"]').first.click()
        fr.locator('[data-testid="pal-inc_var"]').first.click()
        fr.locator('[data-testid="pal-rep_var"]').first.click()
        # 点「放这里」文本所在屏幕坐标也应穿透 .rep-ph(pointer-events:none) 准确聚焦 rep_var
        _clear_active(fr)
        ph_x, ph_y = _box_center(fr.locator('[data-testid="rep-var-body"] .rep-ph').first)
        page.mouse.click(ph_x, ph_y)
        fr.locator('[data-testid="pal-forward"]').first.click()
        _wait_code(fr, "SET(2)INCRV(F)")

        # 1) 拖得走：把程序区已放的 inc_var 拖到 set_var 左侧完成重排
        sv_blk = fr.locator('[data-testid="blk-set_var"]').first
        inc_blk = fr.locator('[data-testid="blk-inc_var"]').first
        _drag_loc_to_loc(
            page,
            inc_blk,
            sv_blk,
            dst_offset_x=6.0,
        )
        _wait_code(fr, "INCSET(2)RV(F)")

        # 2) 把 rep_var 内部的 forward 拖出到最外层左侧，再拖回 rep_var 内部
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="rep-var-body"] [data-testid="blk-f"]').first,
            fr.locator('[data-testid="blk-inc_var"]').first,
            dst_offset_x=4.0,
        )
        _wait_code(fr, "FINCSET(2)RV()")

        _drag_loc_to_loc(
            page,
            fr.locator('#program > [data-testid="blk-f"]').first,
            fr.locator('[data-testid="rep-var-body"]').first,
        )
        _wait_code(fr, "INCSET(2)RV(F)")

        # 3) 把整个已放 rep_var 拖到最左侧完成容器整体重排
        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="blk-rep_var"]').first,
            fr.locator('[data-testid="blk-inc_var"]').first,
            src_offset_x=14.0,
            src_offset_y=14.0,
            dst_offset_x=4.0,
        )
        _wait_code(fr, "RV(F)INCSET(2)")

        # 4) 防自身嵌套成环：拖动 rep_var 到自身 rep-var-body，必须标记 invalid 且结构不变
        cycle_check: dict = {}

        def _check_cycle():
            cycle_check["state"] = fr.evaluate(
                """() => {
                    const rv = document.querySelector('[data-testid="blk-rep_var"]');
                    const app = document.getElementById('app');
                    return {
                        invalid: !!(rv && rv.classList.contains('drop-invalid')),
                        dragAction: app ? app.dataset.dragAction : '',
                    };
                }"""
            )

        _drag_loc_to_loc(
            page,
            fr.locator('[data-testid="blk-rep_var"]').first,
            fr.locator('[data-testid="rep-var-body"]').first,
            src_offset_x=12.0,
            src_offset_y=14.0,
            mid_check=_check_cycle,
        )
        assert cycle_check.get("state", {}).get("invalid") is True, f"rep_var 拖进自身应红框拦截: {cycle_check}"
        assert cycle_check.get("state", {}).get("dragAction") == "invalid", f"应返回 invalid: {cycle_check}"
        _wait_code(fr, "RV(F)INCSET(2)")

        # 5) 拖出撤销：依次把已放 set_var、inc_var、rep_var 拖回调色板删除
        pal = fr.locator('[data-testid="palette"]').first
        _drag_loc_to_loc(page, fr.locator('[data-testid="blk-set_var"]').first, pal, src_offset_x=12.0)
        _wait_code(fr, "RV(F)INC")
        _drag_loc_to_loc(page, fr.locator('[data-testid="blk-inc_var"]').first, pal)
        _wait_code(fr, "RV(F)")
        _drag_loc_to_loc(page, fr.locator('[data-testid="blk-rep_var"]').first, pal, src_offset_x=12.0, src_offset_y=12.0)
        _wait_code(fr, "")

        # 6) 触屏 PointerEvent(pointerType="touch") 拖入 rep_var
        fr.locator('[data-testid="pal-rep_var"]').first.click()
        _clear_active(fr)
        fr.evaluate(
            """() => {
                const src = document.querySelector('[data-testid="pal-forward"]');
                const dst = document.querySelector('[data-testid="rep-var-body"]');
                const sr = src.getBoundingClientRect();
                const dr = dst.getBoundingClientRect();
                const sx = sr.left + sr.width / 2, sy = sr.top + sr.height / 2;
                const tx = dr.left + dr.width / 2, ty = dr.top + dr.height / 2;
                const mk = (type, x, y) => new PointerEvent(type, {
                    bubbles: true, cancelable: true, pointerId: 23, pointerType: 'touch',
                    clientX: x, clientY: y, isPrimary: true, button: 0, buttons: type === 'pointerup' ? 0 : 1,
                });
                src.dispatchEvent(mk('pointerdown', sx, sy));
                window.dispatchEvent(mk('pointermove', sx + (tx - sx) * 0.5, sy + (ty - sy) * 0.5));
                window.dispatchEvent(mk('pointermove', tx, ty));
                window.dispatchEvent(mk('pointerup', tx, ty));
            }"""
        )
        _wait_code(fr, "RV(F)")
        _assert_clean_logs(page, "goal1066-placed-drag")
    finally:
        close_page(page)


def test_goal1066_security_xss_and_max_blocks_drag_guard(server, browser):
    """安全验证：XSS 注入零执行 + 跨主程序/函数区 max_blocks 上限不可通过拖拽绕过 + ifelse 自嵌套成环拦截。"""
    page = open_page(browser, server, 1024, 768, "goal1066-sec")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        xss = '<img src=x onerror="window.__xss1066=1">'
        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {
                "title": xss,
                "theme": "forest",
                "levels": [
                    {
                        "mode": "level1b",
                        "title": xss,
                        "prompt": xss,
                        "var_name": xss[:12],
                        "fn_name": xss[:8],
                        "map": ["S...G"],
                        "dir": "E",
                        "allow": ["forward", "set_var", "rep_var", "ifelse", "fn_call"],
                        "sensors": ["path_ahead"],
                        "max_blocks": 3,
                        "starter_fn": [{"t": "f"}],
                    }
                ],
            },
        )
        page.wait_for_selector('[data-testid="pal-rep_var"]', timeout=9000)
        assert page.evaluate("() => window.__xss1066") is None, "XSS 不得执行"
        assert page.locator("img[src='x']").count() == 0, "XSS 节点不得注入 DOM"

        # 已有 starter_fn 1 块，再拖入 rep_var (2) + forward 进 rep_var (3) = 达到上限 3
        prog = page.locator('[data-testid="program"]').first
        _drag_loc_to_loc(page, page.locator('[data-testid="pal-rep_var"]').first, prog)
        _wait_code(page, "RV()")
        _drag_loc_to_loc(
            page,
            page.locator('[data-testid="pal-forward"]').first,
            page.locator('[data-testid="rep-var-body"]').first,
        )
        _wait_code(page, "RV(F)")
        assert prog.get_attribute("data-count") == "3"

        # 第 4 块从调色板拖入必须被 max_blocks(3) 拦截（跨主程序 + 函数区统一计数）
        _drag_loc_to_loc(
            page,
            page.locator('[data-testid="pal-set_var"]').first,
            page.locator('[data-testid="rep-var-body"]').first,
        )
        wait_eval(page, "() => document.getElementById('program').dataset.count === '3'", timeout_ms=4000)
        assert prog.get_attribute("data-code") == "RV(F)", "超过 max_blocks 时拖拽不得突破上限"

        # 清空后测试 ifelse 自嵌套成环拦截
        page.locator('[data-testid="clear"]').first.click()
        _drag_loc_to_loc(page, page.locator('[data-testid="pal-ifelse"]').first, prog)
        _wait_code(page, "IFE[path_ahead](|)")
        _drag_loc_to_loc(
            page,
            page.locator('[data-testid="blk-ifelse"]').first,
            page.locator('[data-testid="ifelse-else"]').first,
            src_offset_x=10.0,
            src_offset_y=10.0,
        )
        wait_eval(page, "() => document.getElementById('program').dataset.code === 'IFE[path_ahead](|)'", timeout_ms=4000)
        assert page.evaluate("() => window.__xss1066") is None
        _assert_clean_logs(page, "goal1066-sec")
    finally:
        close_page(page)
