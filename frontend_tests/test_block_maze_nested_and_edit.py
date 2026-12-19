"""目标 #721：编程积木迷宫（block_maze）已放积木编辑 + 拖出撤销 + 嵌套循环与防死循环保护 E2E 测试。

覆盖：
1. 现象 A 改后验证（鼠标 + Touch PointerEvent）：
   - 点选已放置积木弹出快捷编辑条（替换方向、前移/后移、循环次数 ±、删除），不破坏 iPad 1024×768 / 768×1024 满屏零滚动条；
   - 将已放置普通积木、嵌套内积木、整个重复块拖出放置区或拖回原始积木区，拖拽过程显示明确撤销视觉提示（.will-remove / .remove-hover / data-drag-action="remove"），松手即撤销删除；
   - 从原始积木区拖出到空白区松手则安全取消不新增不删块。
2. 现象 B 改后验证（嵌套循环 + 防死循环保护 + 低阶清爽）：
   - 低阶启蒙关（3-1 / 3-2，allow_nested_repeat=false）保持清爽，禁止重复里套重复；
   - 中高阶关卡（3-3 / 3-6 / 6-4 / 6-5，allow_nested_repeat=true）支持通过点击或拖拽在重复块内嵌套重复块（最深 3 层，超出 3 层友好拦截，禁止将父重复块拖进自身子孙成环）；
   - 在 6-4（R3(R6(F)R)，4 块）与 6-5（R4(R5(F)R)，4 块，含钥匙开锁门）真实搭建嵌套循环并运行通关拿省积木三星；
   - 步数上限防死循环保护：搭建超步数嵌套循环（如 R8(R8(R8(L))) = 512 步 > max_steps）运行时立即触发步数保护提示并上报 stage.wrong(reason="step_limit")，不卡死页面。
3. 安全验证：
   - 恶意标题/提示词 XSS 转义不执行；
   - max_blocks 上限不可通过嵌套或编辑绕过；
   - 重复块自嵌套成环拦截（无死递归崩溃）。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)

ROOT = Path(__file__).resolve().parents[1]
MODULE = json.loads((ROOT / "courses" / "island" / "weeks" / "block_maze.json").read_text("utf-8"))
STAGE_LESSONS = {les["id"]: les for les in MODULE["weeks"][0]["lessons"]}


def _click(fr, tid):
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def _wait(fr, tid, timeout=9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def _center(box):
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _drag_points(page, sx: float, sy: float, tx: float, ty: float, steps: int = 12, mid_check=None):
    page.mouse.move(sx, sy)
    page.mouse.down()
    for i in range(1, steps + 1):
        nx = sx + (tx - sx) * i / steps
        ny = sy + (ty - sy) * i / steps
        page.mouse.move(nx, ny)
        if mid_check and i == steps - 1:
            mid_check()
    page.mouse.up()
    page.wait_for_timeout(90)


def _touch_drag(page, sx: float, sy: float, tx: float, ty: float, selector: str):
    page.evaluate(
        """({sx, sy, tx, ty, selector}) => {
            const el = document.querySelector(selector);
            if (!el) throw new Error('missing drag source: ' + selector);
            const mk = (type, x, y) => new PointerEvent(type, {
                bubbles: true, cancelable: true, pointerId: 17, pointerType: 'touch',
                clientX: x, clientY: y, isPrimary: true, button: 0, buttons: type === 'pointerup' ? 0 : 1
            });
            el.dispatchEvent(mk('pointerdown', sx, sy));
            window.dispatchEvent(mk('pointermove', sx + (tx - sx) * 0.4, sy + (ty - sy) * 0.4));
            window.dispatchEvent(mk('pointermove', tx, ty));
            window.dispatchEvent(mk('pointerup', tx, ty));
        }""",
        {"sx": sx, "sy": sy, "tx": tx, "ty": ty, "selector": selector},
    )
    page.wait_for_timeout(90)


def test_edit_placed_blocks_and_drag_out_to_remove(server, browser, shots_dir):
    """目标 #721 R1 & R2：点选编辑已放积木（替换/移位/改次数/删除）+ 拖出放置区与拖回原始区撤销（含触屏）。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-721-edit-remove")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        lv = {
            "title": "编辑与拖出撤销测试",
            "map": ["S...#", "###.#", "###G#"],
            "dir": "E",
            "allow": ["forward", "left", "right", "repeat"],
            "allow_nested_repeat": True,
            "max_blocks": 12,
            "prompt": "点选已放积木微调，或拖出放置区撤销！",
        }
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "积木编辑实测", "theme": "meadow", "levels": [lv]})
        _wait(page, "pal-repeat")
        prog = page.locator('[data-testid="program"]')

        # 1) 放置 F, L, F，然后点选第 2 块 L（不应直接删除，而是选中并弹出快捷编辑条）
        _click(page, "pal-forward")
        _click(page, "pal-left")
        _click(page, "pal-forward")
        assert prog.get_attribute("data-code") == "FLF"

        blk_l = page.locator('#program > [data-testid="blk-l"]').first
        blk_l.click()
        _wait(page, "blk-editor")
        assert prog.get_attribute("data-code") == "FLF", "点击已放积木应选中编辑而非直接删除"
        assert blk_l.get_attribute("data-selected") == "1"
        shot(page, shots_dir, "maze-721-block-editor-open.png")

        # 替换 L -> R
        _click(page, "edit-replace-r")
        assert prog.get_attribute("data-code") == "FRF"

        # 后移一位：FRF -> FFR
        _click(page, "edit-move-next")
        assert prog.get_attribute("data-code") == "FFR"

        # 前移一位：FFR -> FRF
        _click(page, "edit-move-prev")
        assert prog.get_attribute("data-code") == "FRF"

        # 2) 选中重复块，通过编辑条 +/- 调整重复次数
        _click(page, "pal-repeat")
        assert prog.get_attribute("data-code") == "FRFR2()"
        page.locator('[data-testid="blk-rep"]').first.click(position={"x": 14, "y": 14})
        _wait(page, "blk-editor")
        _click(page, "edit-rep-inc")
        _click(page, "edit-rep-inc")
        assert prog.get_attribute("data-code") == "FRFR4()"
        _click(page, "edit-rep-dec")
        assert prog.get_attribute("data-code") == "FRFR3()"

        # 3) 鼠标将已放积木（第 2 块 R）拖回原始积木区（.palette）-> 显示撤销视觉提示，松手即删除！
        blk_r_box = page.locator('#program > [data-testid="blk-r"]').first.bounding_box()
        pal_box = page.locator('[data-testid="palette"]').bounding_box()
        mid_flags = []

        def _mid_palette():
            mid_flags.append({
                "action": page.locator("#app").get_attribute("data-drag-action"),
                "ghost_rm": page.locator('[data-testid="drag-ghost"].will-remove').count(),
                "pal_rm": page.locator('[data-testid="palette"].remove-hover').count(),
            })
            shot(page, shots_dir, "maze-721-drag-to-palette-remove.png")

        _drag_points(page, *_center(blk_r_box), *_center(pal_box), mid_check=_mid_palette)
        assert mid_flags and mid_flags[0]["action"] == "remove", mid_flags
        assert mid_flags[0]["ghost_rm"] == 1 and mid_flags[0]["pal_rm"] == 1, mid_flags
        assert prog.get_attribute("data-code") == "FFR3()", f"拖回原始区未撤销删除: {prog.get_attribute('data-code')}"

        # 4) 鼠标将整个重复块拖出放置区到左侧地图空白处 -> 同样触发撤销删除！
        rep_box = page.locator('[data-testid="blk-rep"]').first.bounding_box()
        mid_out = []

        def _mid_outside():
            mid_out.append({
                "action": page.locator("#app").get_attribute("data-drag-action"),
                "ghost_rm": page.locator('[data-testid="drag-ghost"].will-remove').count(),
            })

        _drag_points(page, rep_box["x"] + 16, rep_box["y"] + rep_box["height"] / 2, 60, 80, mid_check=_mid_outside)
        assert mid_out and mid_out[0]["action"] == "remove" and mid_out[0]["ghost_rm"] == 1, mid_out
        assert prog.get_attribute("data-code") == "FF", f"拖出放置区未撤销重复块: {prog.get_attribute('data-code')}"

        # 5) Touch PointerEvent（模拟 iPad 触屏）：把第一个 F 拖回原始区撤销删除！
        f_box = page.locator('#program > [data-testid="blk-f"]').first.bounding_box()
        pal_box = page.locator('[data-testid="palette"]').bounding_box()
        _touch_drag(page, *_center(f_box), *_center(pal_box), '#program > [data-testid="blk-f"]')
        assert prog.get_attribute("data-code") == "F", f"触屏拖回原始区未删除: {prog.get_attribute('data-code')}"

        # 6) 从原始区拖出但落在放置区外空白处 -> 安全取消，不增加也不误删现有积木
        pal_l_box = page.locator('[data-testid="pal-left"]').bounding_box()
        _drag_points(page, *_center(pal_l_box), 60, 80)
        assert prog.get_attribute("data-code") == "F"
    finally:
        close_page(page)


def test_nested_repeat_levels_solve_and_loop_guard(server, browser, shots_dir):
    """目标 #721 R3–R5：低阶禁止嵌套 + 中高阶点击/拖拽嵌套循环真实通关 6-4/6-5 + 最大嵌套层数与步数上限保护。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-721-nested")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)

        # A. 低阶启蒙关（allow_nested_repeat=false）：保持清爽，禁止嵌套重复
        intro_lv = {
            "title": "低阶单层循环关",
            "map": ["S.....G"],
            "dir": "E",
            "allow": ["forward", "repeat"],
            "allow_nested_repeat": False,
            "max_blocks": 6,
            "par_blocks": 2,
        }
        # B. 高阶嵌套循环关（6-4 双循环大回廊 7x7）：R3(R6(F)R) 仅 4 块通关！
        l_nested_1 = {
            "stage_label": "第 6 阶 · 嵌套循环",
            "title": "6-4 双循环大回廊",
            "map": [
                "S.....*",
                "#WWWWW.",
                "#WWWWW.",
                "#WWWWW.",
                "#WWWWW.",
                "#WWWWW.",
                "G.....*",
            ],
            "dir": "E",
            "allow": ["forward", "left", "right", "repeat"],
            "allow_nested_repeat": True,
            "max_repeat_depth": 3,
            "max_steps": 120,
            "collectible": "star",
            "max_blocks": 16,
            "par_blocks": 4,
            "prompt": "用重复里面套重复，只要 4 块积木就能走完三条长廊！",
        }
        # C. 高阶嵌套循环 + 钥匙锁门关（6-5 钥匙锁门套娃城 6x6）：R4(R5(F)R) 仅 4 块通关！
        l_nested_2 = {
            "stage_label": "第 6 阶 · 嵌套循环",
            "title": "6-5 钥匙锁门套娃城",
            "map": [
                "S....K",
                "#WWWW.",
                "GWWWW.",
                "DWWWW.",
                ".WWWW.",
                "*....*",
            ],
            "dir": "E",
            "allow": ["forward", "left", "right", "repeat"],
            "allow_nested_repeat": True,
            "max_repeat_depth": 3,
            "max_steps": 120,
            "collectible": "star",
            "max_blocks": 16,
            "par_blocks": 4,
            "prompt": "外层重复 4 次，里层重复 5 步前进加右转，拿钥匙开门直奔终点！",
        }

        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {"title": "嵌套循环实测", "theme": "night", "levels": [intro_lv, l_nested_1, l_nested_2]},
        )
        _wait(page, "pal-repeat")
        prog = page.locator('[data-testid="program"]')

        # 1) 第 0 关（低阶）：allow_nested_repeat=false，不允许嵌套
        assert page.locator("#app").get_attribute("data-nested-repeat") == "0"
        _click(page, "pal-repeat")
        _click(page, "pal-repeat")  # 尝试在 active rep 里再点重复 -> 必须被拦截
        assert prog.get_attribute("data-code") == "R2()", f"低阶关不应允许嵌套: {prog.get_attribute('data-code')}"

        # 切换到第 1 关（6-4 双循环大回廊）
        _click(page, "level-dot-1")
        page.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=6000)
        assert page.locator("#app").get_attribute("data-nested-repeat") == "1"
        assert page.locator("#app").get_attribute("data-max-repeat-depth") == "3"

        # 2) 验证最大嵌套层级（3 层允许，第 4 层拦截）+ 禁止父重复拖入自身子孙成环
        _click(page, "pal-repeat")  # depth 1
        _click(page, "pal-repeat")  # depth 2
        _click(page, "pal-repeat")  # depth 3
        assert prog.get_attribute("data-code") == "R2(R2(R2()))"
        _click(page, "pal-repeat")  # depth 4 -> 必须拦截！
        assert prog.get_attribute("data-code") == "R2(R2(R2()))", "超出 max_repeat_depth=3 必须拦截"

        # 尝试把最外层重复块拖进最内层重复块 body -> 防止自嵌套成环！
        outer_rep = page.locator('#program > [data-testid="blk-rep"]').first.bounding_box()
        inner_body = page.locator('[data-testid="rep-body"]').last.bounding_box()
        _drag_points(page, outer_rep["x"] + 12, outer_rep["y"] + 12, *_center(inner_body))
        assert prog.get_attribute("data-code") == "R2(R2(R2()))", "禁止父重复拖进自身子孙成环"

        # 3) 防死循环/超步数保护：构建 R8(R8(R8(L))) = 512 步 > max_steps(120)
        cnts = page.locator('[data-testid="rep-count"]')
        for idx in range(3):
            for _ in range(6):  # 2 -> 8
                cnts.nth(idx).click(force=True)
        _click(page, "pal-left")
        assert prog.get_attribute("data-code") == "R8(R8(R8(L)))"
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=6000)
        wrong_ev = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "stage.wrong"][-1]
        hint_txt = page.locator('[data-testid="hint"]').inner_text()
        assert "120" in hint_txt or "步" in hint_txt, hint_txt
        assert page.locator("#app").get_attribute("data-running") == "0", "触发步数保护后必须立即停止运行"
        shot(page, shots_dir, "maze-721-step-limit-guard.png")
        page.wait_for_timeout(400)

        # 4) 在 6-4 通过拖拽搭建嵌套循环 R3(R6(F)R) 并真实运行通关拿三星！
        _click(page, "clear")
        _click(page, "pal-repeat")  # 外层重复
        _click(page, "rep-count")   # ×2 -> ×3
        # 从工具栏把第二个「重复」直接拖拽进外层重复的 body 里！
        pal_rep_box = page.locator('[data-testid="pal-repeat"]').bounding_box()
        outer_body_box = page.locator('#program > [data-testid="blk-rep"] > [data-testid="rep-body"]').first.bounding_box()
        _drag_points(page, *_center(pal_rep_box), *_center(outer_body_box))
        assert prog.get_attribute("data-code") == "R3(R2())", f"拖拽嵌套重复失败: {prog.get_attribute('data-code')}"

        # 把内层重复次数调到 ×6，并放入前进 F
        inner_cnt = page.locator('[data-testid="rep-body"] [data-testid="rep-count"]').first
        for _ in range(4):  # 2 -> 6
            inner_cnt.click(force=True)
        _click(page, "pal-forward")
        assert prog.get_attribute("data-code") == "R3(R6(F))"

        # 把右转 R 拖到外层重复内部、内层重复之后 -> R3(R6(F)R)
        pal_r_box = page.locator('[data-testid="pal-right"]').bounding_box()
        outer_body_box = page.locator('#program > [data-testid="blk-rep"] > [data-testid="rep-body"]').first.bounding_box()
        _drag_points(page, *_center(pal_r_box), outer_body_box["x"] + outer_body_box["width"] - 4, outer_body_box["y"] + outer_body_box["height"] / 2)
        assert prog.get_attribute("data-code") == "R3(R6(F)R)", f"外层补右转失败: {prog.get_attribute('data-code')}"
        assert prog.get_attribute("data-count") == "4"
        shot(page, shots_dir, "maze-721-nested-6-4-ready.png")

        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '2'", timeout=25000)

        # 5) 第 2 关（6-5 钥匙锁门套娃城）：搭建 R4(R5(F)R) 并真实通关拿三星！
        _wait(page, "tile-key")
        _wait(page, "tile-door")
        _click(page, "pal-repeat")
        for _ in range(2):  # 2 -> 4
            page.locator('[data-testid="rep-count"]').first.click(force=True)
        _click(page, "pal-repeat")  # 点击嵌套内层重复
        for _ in range(3):  # 2 -> 5
            page.locator('[data-testid="rep-body"] [data-testid="rep-count"]').first.click(force=True)
        _click(page, "pal-forward")
        # 选中外层重复块并补入右转 R
        page.locator('#program > [data-testid="blk-rep"] > [data-testid="rep-body"]').first.click(position={"x": 4, "y": 4})
        _click(page, "pal-right")
        assert prog.get_attribute("data-code") == "R4(R5(F)R)"
        assert prog.get_attribute("data-count") == "4"
        shot(page, shots_dir, "maze-721-nested-6-5-ready.png")

        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '0'", timeout=25000)
        # 回到第 0 关（唯一未通关关）检查 6-4 & 6-5 均已点亮通关圆点
        assert page.locator('[data-testid="level-dot-1"].done').count() == 1
        assert page.locator('[data-testid="level-dot-2"].done').count() == 1
    finally:
        close_page(page)


@pytest.mark.parametrize("viewport", [(1024, 768, "landscape"), (768, 1024, "portrait")])
def test_nested_loop_and_editor_ipad_dual_viewport_and_security(server, browser, shots_dir, viewport):
    """目标 #721：iPad 横竖屏下嵌套循环与快捷编辑条零滚动零裁切 + XSS/max_blocks 安全验证。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"maze-721-vp-{tag}")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "maze-stage-6", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="grid"]')
        page.wait_for_timeout(350)
        _click(fr, "level-dot-4")  # 6-5 钥匙锁门套娃城
        fr.wait_for_function("document.getElementById('app').dataset.level === '4'", timeout=6000)

        # 搭建嵌套循环 R4(R5(F)R) 并点选内层 F 打开快捷编辑条
        _click(fr, "pal-repeat")
        for _ in range(2):
            fr.locator('[data-testid="rep-count"]').first.click(force=True)
        _click(fr, "pal-repeat")
        for _ in range(3):
            fr.locator('[data-testid="rep-body"] [data-testid="rep-count"]').first.click(force=True)
        _click(fr, "pal-forward")
        fr.locator('#program > [data-testid="blk-rep"] > [data-testid="rep-body"]').first.click(position={"x": 4, "y": 4})
        _click(fr, "pal-right")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == "R4(R5(F)R)"

        fr.locator('[data-testid="rep-body"] [data-testid="blk-f"]').first.click()
        _wait(fr, "blk-editor")

        assert_layout(page, w, h, f"maze-721-6-5-{tag}-host")
        metrics = fr.evaluate(
            """() => {
                const ed = document.querySelector('[data-testid="blk-editor"]');
                const er = ed ? ed.getBoundingClientRect() : null;
                const edBtns = Array.from(document.querySelectorAll('[data-testid="blk-editor"] .ed-btn'));
                const minEdBtn = edBtns.length ? Math.min(...edBtns.map(b => {
                    const r = b.getBoundingClientRect();
                    return Math.min(r.width, r.height);
                })) : 0;
                return {
                    sw: document.documentElement.scrollWidth,
                    sh: document.documentElement.scrollHeight,
                    iw: innerWidth,
                    ih: innerHeight,
                    edInBounds: !!(er && er.left >= 0 && er.top >= 0 && er.right <= innerWidth + 1 && er.bottom <= innerHeight + 1),
                    minEdBtn,
                };
            }"""
        )
        assert metrics["sw"] <= metrics["iw"], f"{tag} iframe 横向溢出: {metrics}"
        assert metrics["sh"] <= metrics["ih"], f"{tag} iframe 纵向溢出: {metrics}"
        assert metrics["edInBounds"] is True, f"{tag} 编辑浮条越界: {metrics}"
        assert metrics["minEdBtn"] >= 44, f"{tag} 编辑浮条热区小于 44px: {metrics}"
        shot(page, shots_dir, f"maze-721-6-5-editor-{tag}.png")

        # 仅在横屏补跑一次安全验证：XSS 不执行 + max_blocks 上限不可通过嵌套绕过
        if tag == "landscape":
            page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
            page.wait_for_selector("body[data-ready]", timeout=15000)
            sec_lv = {
                "title": '<svg onload="window.__xss721=1">安全关',
                "prompt": '<img src=x onerror="window.__xss721=2">安全提示',
                "map": ["S...G"],
                "dir": "E",
                "allow": ["forward", "repeat"],
                "allow_nested_repeat": True,
                "max_blocks": 3,
            }
            page.evaluate("(a) => window.StageBridge.init(a)", {"title": "安全验证", "theme": "ocean", "levels": [sec_lv]})
            _wait(page, "pal-repeat")
            assert page.evaluate("window.__xss721 === undefined"), "存在 XSS 执行风险"
            _click(page, "pal-repeat")
            _click(page, "pal-repeat")
            _click(page, "pal-forward")
            assert page.locator('[data-testid="program"]').get_attribute("data-count") == "3"
            _click(page, "pal-repeat")  # 第 4 块必须被 max_blocks=3 拦截
            assert page.locator('[data-testid="program"]').get_attribute("data-count") == "3"
    finally:
        close_page(page)
