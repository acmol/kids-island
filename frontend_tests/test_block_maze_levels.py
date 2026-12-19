"""目标 #687 & #696：启蒙岛编程积木小游戏（block_maze）自由拖拽 + 实心挡板借力与水洼区分 + 6 阶 35 关 E2E 验收测试。

覆盖：
1. 主舞台选课抽屉在 iPad 横屏（1024×768）与竖屏（768×1024）下展示 6 阶 35 关新课、零溢出与热区验收并截图；
2. 全场景 Pointer Events 自由拖拽：
   - 选中「重复×N」块状态下，从工具栏直接把指令拖到重复块外面的主程序前/后落点（不被默认选中态劫持）；
   - 把重复块里已有指令直接拖到重复块外面；
   - 把主程序指令拖进重复块内部指定位置；
   - 同级重排、跨重复块互拖、拖动整个重复块换序且禁止嵌套重复；
   - 非法区域取消不丢块、满块重排可用、touch PointerEvent 兼容与 touch-action:none、真实拖拽通关 3-2 拿三星；
   - 安全验证：XSS 标题/提示词转义、禁止循环嵌套、max_blocks 上限不可绕过；
3. 实心挡板借力（石头/墙/树桩撞停继续执行）vs 危险水洼（踩入失败标红）真实运行通关与错步调试；
4. 第 2 阶收集物缺星提示、第 3 阶循环省积木、第 5/6 阶机关综合与主舞台 SQLite 真实落库。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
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


def _build_basic(fr, seq: str):
    mapping = {"f": "pal-forward", "l": "pal-left", "r": "pal-right"}
    for ch in seq:
        _click(fr, mapping[ch])


def _drag_points(page, sx: float, sy: float, tx: float, ty: float, steps: int = 12, mid_check=None):
    """用真实鼠标指针事件执行拖拽，支持在拖拽中段执行断言/截图（如验证幽灵块与插入线）。"""
    page.mouse.move(sx, sy)
    page.mouse.down()
    for i in range(1, steps + 1):
        nx = sx + (tx - sx) * i / steps
        ny = sy + (ty - sy) * i / steps
        page.mouse.move(nx, ny)
        if mid_check and i == steps - 1:
            mid_check()
    page.mouse.up()
    page.wait_for_timeout(80)


def _center(box):
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _assert_iframe_no_scroll(fr, label: str):
    m = fr.evaluate(
        """() => {
            const clipped = [];
            for (const el of document.querySelectorAll('.lv-dot, .hud-pill, .palette .blk, .ctrl .btn, .mapwrap')) {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && (r.left < -1 || r.right > innerWidth + 1 || r.top < -1 || r.bottom > innerHeight + 1)) {
                    clipped.push(el.className || el.tagName);
                }
            }
            return {
                sw: document.documentElement.scrollWidth,
                sh: document.documentElement.scrollHeight,
                iw: innerWidth,
                ih: innerHeight,
                clipped,
                minBtn: Math.min(...Array.from(document.querySelectorAll('.palette .blk, .ctrl .btn')).map(e => {
                    const r = e.getBoundingClientRect();
                    return Math.min(r.width, r.height);
                }))
            };
        }"""
    )
    assert m["sw"] <= m["iw"], f"{label} 横向溢出: {m}"
    assert m["sh"] <= m["ih"], f"{label} 纵向溢出: {m}"
    assert m["clipped"] == [], f"{label} 有元素被视口裁切: {m}"
    assert m["minBtn"] >= 44, f"{label} 触控热区小于 44px: {m}"
    return m


@pytest.mark.parametrize("viewport", [(1024, 768, "landscape"), (768, 1024, "portrait")])
def test_ipad_dual_viewport_catalog_and_all_6_stages(server, browser, shots_dir, viewport):
    """iPad 横屏(1024×768)与竖屏(768×1024)：选课目录 + 6 阶代表关卡满屏零滚动条实测并截图。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"maze-vp-{tag}")
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, w, h, f"home-{tag}")

        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        for lid in ("maze-stage-1", "maze-stage-2", "maze-stage-3", "maze-stage-4", "maze-stage-5", "maze-stage-6"):
            page.wait_for_selector(f'[data-testid="lesson-{lid}"]')
        page.locator('[data-testid="lesson-maze-stage-6"]').scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        shot(page, shots_dir, f"maze-catalog-{tag}.png")
        page.click('[data-testid="close-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden")

        reps = [
            ("maze-stage-1", 4, "stage1-l5"),   # 1-5 顺时针小方阵（8 关圆点顶栏零溢出校验）
            ("maze-stage-2", 4, "stage2-l5"),   # 2-5 森林三颗星
            ("maze-stage-3", 1, "stage3-l2"),   # 3-2 长廊尽头拐弯摘星
            ("maze-stage-4", 2, "stage4-l3"),   # 4-3 避水撞石小阶梯（石头借力 vs 水洼）
            ("maze-stage-5", 4, "stage5-l5"),   # 5-5 双桥寻宝河
            ("maze-stage-6", 2, "stage6-l3"),   # 6-3 终极机关城堡
        ]
        for lid, lv_idx, slug in reps:
            open_lesson(page, lid, '[data-testid="stage-iframe"]')
            fr = active_frame(page, '[data-testid="grid"]')
            page.wait_for_timeout(400)
            _click(fr, f"level-dot-{lv_idx}")
            fr.wait_for_function(f"document.getElementById('app').dataset.level === '{lv_idx}'", timeout=6000)
            page.wait_for_timeout(300)
            assert_layout(page, w, h, f"{slug}-{tag}-host")
            _assert_iframe_no_scroll(fr, f"{slug}-{tag}-iframe")
            shot(page, shots_dir, f"maze-{slug}-{tag}.png")
    finally:
        close_page(page)


def test_block_maze_full_drag_and_drop_scenarios(server, browser, shots_dir):
    """目标 #696 R1–R3：Pointer Events 自由拖拽全路径 + 选中重复块拖到重复外 + 触控防误滚 + 安全验证。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-dnd-full")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l32 = STAGE_LESSONS["maze-stage-3"]["args"]["levels"][1]  # 3-2 长廊尽头拐弯摘星
        # 同时测试带尖括号的恶意标题/提示词不被当作 HTML 执行（XSS 安全验证）
        xss_level = dict(l32)
        xss_level["allow"] = ["forward", "left", "right", "repeat"]
        xss_level["title"] = '<img src=x onerror="window.__xss=1">3-2 拖拽实测'
        xss_level["prompt"] = "用拖拽把指令放进重复里，再把转向拖到重复外面！"
        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {"title": "<b>安全标题</b>", "theme": "ocean", "levels": [xss_level]},
        )
        _wait(page, "pal-repeat")
        assert page.evaluate("window.__xss === undefined"), "标题存在 XSS 执行风险"
        assert "<img" in page.locator("#badge-text").inner_text()

        # 0) 校验 iPad 触控防误滚：可拖拽积木 touch-action:none，次数按钮 touch-action:manipulation
        touch_actions = page.evaluate(
            """() => ({
                palF: getComputedStyle(document.querySelector('[data-testid="pal-forward"]')).touchAction,
                palRep: getComputedStyle(document.querySelector('[data-testid="pal-repeat"]')).touchAction,
            })"""
        )
        assert touch_actions["palF"] == "none" and touch_actions["palRep"] == "none", touch_actions

        prog_loc = page.locator('[data-testid="program"]')

        # 1) 核心场景（用户原话 #1）：点击放入「重复」+「前进」，此时重复块处于默认选中态（active=0）
        _click(page, "pal-repeat")
        _click(page, "pal-forward")
        assert prog_loc.get_attribute("data-code") == "R2(F)"
        assert prog_loc.get_attribute("data-active-rep") == "0"
        assert page.locator(".blk.rep.active").count() == 1
        assert page.evaluate("getComputedStyle(document.querySelector('[data-testid=\"rep-count\"]')).touchAction") == "manipulation"
        assert page.evaluate("getComputedStyle(document.querySelector('[data-testid=\"program\"] [data-testid=\"blk-f\"]')).touchAction") == "none"

        # 在“重复块保持选中态”的情况下，直接把工具栏「右转」拖到重复块右侧（重复外面）！
        pal_r_box = page.locator('[data-testid="pal-right"]').bounding_box()
        prog_box = prog_loc.bounding_box()
        rep_box = page.locator('[data-testid="blk-rep"]').first.bounding_box()
        sx, sy = _center(pal_r_box)
        tx_after = min(prog_box["x"] + prog_box["width"] - 20, rep_box["x"] + rep_box["width"] + 45)
        ty_after = rep_box["y"] + rep_box["height"] / 2

        ghost_seen = []

        def _check_mid():
            ghost_seen.append({
                "ghost": page.locator('[data-testid="drag-ghost"]').count(),
                "caret": page.locator('[data-testid="drop-caret"]').is_visible(),
                "hover_main": page.locator('#program.drop-hover').count(),
            })
            shot(page, shots_dir, "maze-dnd-active-rep-drag-outside.png")

        _drag_points(page, sx, sy, tx_after, ty_after, mid_check=_check_mid)
        assert ghost_seen and ghost_seen[0]["ghost"] == 1 and ghost_seen[0]["caret"] is True and ghost_seen[0]["hover_main"] == 1
        assert prog_loc.get_attribute("data-code") == "R2(F)R", f"选中重复时拖到外面失败: {prog_loc.get_attribute('data-code')}"

        # 再次显式选中重复块，然后从工具栏把「左转」直接拖到重复块左侧（重复前面、外面）
        page.locator('[data-testid="rep-body"]').first.click(position={"x": 4, "y": 4})
        assert prog_loc.get_attribute("data-active-rep") == "0"
        pal_l_box = page.locator('[data-testid="pal-left"]').bounding_box()
        rep_box = page.locator('[data-testid="blk-rep"]').first.bounding_box()
        _drag_points(page, *_center(pal_l_box), rep_box["x"] + 6, rep_box["y"] + rep_box["height"] / 2)
        assert prog_loc.get_attribute("data-code") == "LR2(F)R"

        # 2) 从工具栏直接拖入「重复」块内部指定位置（不依赖选中态）
        pal_r_box = page.locator('[data-testid="pal-right"]').bounding_box()
        rep_body_box = page.locator('[data-testid="rep-body"]').first.bounding_box()
        _drag_points(page, *_center(pal_r_box), rep_body_box["x"] + rep_body_box["width"] - 4, rep_body_box["y"] + rep_body_box["height"] / 2)
        assert prog_loc.get_attribute("data-code") == "LR2(FR)R"

        # 3) 程序区内部：把「重复」块里面的 R 直接拖出到「重复」外面的末尾！
        inner_r_box = page.locator('[data-testid="rep-body"] [data-testid="blk-r"]').first.bounding_box()
        prog_box = prog_loc.bounding_box()
        _drag_points(page, *_center(inner_r_box), prog_box["x"] + prog_box["width"] - 16, prog_box["y"] + prog_box["height"] - 12)
        assert prog_loc.get_attribute("data-code") == "LR2(F)RR"

        # 4) 程序区内部：把外面的第一个 L 拖进「重复」块内部前面（index 0）！
        outer_l_box = page.locator('#program > [data-testid="blk-l"]').first.bounding_box()
        inner_f_box = page.locator('[data-testid="rep-body"] [data-testid="blk-f"]').first.bounding_box()
        _drag_points(page, *_center(outer_l_box), inner_f_box["x"] + 6, inner_f_box["y"] + inner_f_box["height"] / 2)
        assert prog_loc.get_attribute("data-code") == "R2(LF)RR"

        # 5) 跨两个「重复」块互拖 + 拖动整个「重复」块换序 + 禁止嵌套重复
        _click(page, "clear")
        _click(page, "pal-repeat")
        _click(page, "pal-forward")
        _click(page, "pal-left")
        # 拖出第二个重复块放到第一个重复块后面
        pal_rep_box = page.locator('[data-testid="pal-repeat"]').bounding_box()
        prog_box = prog_loc.bounding_box()
        _drag_points(page, *_center(pal_rep_box), prog_box["x"] + prog_box["width"] - 20, prog_box["y"] + prog_box["height"] - 12)
        assert prog_loc.get_attribute("data-code") == "R2(FL)R2()"

        # 把第 1 个重复块里的 L 拖进第 2 个重复块里
        inner_l_box = page.locator('[data-testid="blk-rep"]').nth(0).locator('[data-testid="blk-l"]').bounding_box()
        rep2_body_box = page.locator('[data-testid="blk-rep"]').nth(1).locator('[data-testid="rep-body"]').bounding_box()
        _drag_points(page, *_center(inner_l_box), *_center(rep2_body_box))
        assert prog_loc.get_attribute("data-code") == "R2(F)R2(L)"

        # 拖动整个第 2 个重复块放到第 1 个重复块前面（且绝不产生嵌套重复）
        rep2_box = page.locator('[data-testid="blk-rep"]').nth(1).bounding_box()
        rep1_box = page.locator('[data-testid="blk-rep"]').nth(0).bounding_box()
        _drag_points(page, rep2_box["x"] + 16, rep2_box["y"] + rep2_box["height"] / 2, rep1_box["x"] + 6, rep1_box["y"] + rep1_box["height"] / 2)
        assert prog_loc.get_attribute("data-code") == "R2(L)R2(F)"
        assert page.locator('[data-testid="rep-body"] [data-testid="blk-rep"]').count() == 0

        # 尝试把工具栏「重复」直接拖到已有重复块的 body 上 -> 必须落到外层，绝不嵌套
        pal_rep_box = page.locator('[data-testid="pal-repeat"]').bounding_box()
        rep1_body_box = page.locator('[data-testid="blk-rep"]').nth(0).locator('[data-testid="rep-body"]').bounding_box()
        _drag_points(page, *_center(pal_rep_box), *_center(rep1_body_box))
        assert page.locator('[data-testid="rep-body"] [data-testid="blk-rep"]').count() == 0

        # 6) 把已放积木拖出放置区外松手：触发撤销删除；从工具栏拖出到放置区外松手：安全取消不新增不删块（目标 #721）
        before_code = prog_loc.get_attribute("data-code")
        first_inner = page.locator('[data-testid="blk-rep"]').nth(0).locator('[data-testid="blk-l"]').bounding_box()
        _drag_points(page, *_center(first_inner), 40, 40)
        assert prog_loc.get_attribute("data-code") != before_code
        assert prog_loc.get_attribute("data-code") == "R2()R2(F)"
        pal_f_box = page.locator('[data-testid="pal-forward"]').bounding_box()
        _drag_points(page, *_center(pal_f_box), 40, 40)
        assert prog_loc.get_attribute("data-code") == "R2()R2(F)"

        # 7) 满块上限测试：装满 12 块后，程序区内重排仍成功，工具栏再拖新块被友好拦截
        _click(page, "clear")
        _build_basic(page, "fffffffffff")  # 11 个 F
        _click(page, "pal-right")  # 第 12 块 = max_blocks
        assert prog_loc.get_attribute("data-count") == "12"
        last_r_box = page.locator('#program > [data-testid="blk-r"]').first.bounding_box()
        first_f_box = page.locator('#program > [data-testid="blk-f"]').first.bounding_box()
        _drag_points(page, *_center(last_r_box), first_f_box["x"] + 4, first_f_box["y"] + first_f_box["height"] / 2)
        assert prog_loc.get_attribute("data-code") == "RFFFFFFFFFFF"
        assert prog_loc.get_attribute("data-count") == "12"
        # 再从工具栏拖一块进来 -> 不可突破 max_blocks
        pal_l_box = page.locator('[data-testid="pal-left"]').bounding_box()
        _drag_points(page, *_center(pal_l_box), *_center(prog_loc.bounding_box()))
        assert prog_loc.get_attribute("data-count") == "12"

        # 8) Touch PointerEvent 实测（模拟 iPad 触控拖拽，把指令从选中重复块外拖放）
        _click(page, "clear")
        _click(page, "pal-repeat")
        for _ in range(3):  # ×2 -> ×5
            _click(page, "rep-count")
        _click(page, "pal-forward")  # R5(F)，且 active=0
        assert prog_loc.get_attribute("data-code") == "R5(F)" and prog_loc.get_attribute("data-active-rep") == "0"
        page.evaluate(
            """() => {
                const palR = document.querySelector('[data-testid="pal-right"]');
                const prog = document.querySelector('[data-testid="program"]');
                const pr = palR.getBoundingClientRect();
                const br = prog.getBoundingClientRect();
                const sx = pr.left + pr.width / 2, sy = pr.top + pr.height / 2;
                const tx = br.right - 18, ty = br.bottom - 10;
                const mk = (type, x, y) => new PointerEvent(type, {
                    bubbles: true, cancelable: true, pointerId: 9, pointerType: 'touch',
                    clientX: x, clientY: y, isPrimary: true, button: 0, buttons: type === 'pointerup' ? 0 : 1
                });
                palR.dispatchEvent(mk('pointerdown', sx, sy));
                window.dispatchEvent(mk('pointermove', (sx + tx) / 2, (sy + ty) / 2));
                window.dispatchEvent(mk('pointermove', tx, ty));
                window.dispatchEvent(mk('pointerup', tx, ty));
            }"""
        )
        assert prog_loc.get_attribute("data-code") == "R5(F)R", "Touch PointerEvent 拖到重复外面失败"

        # 继续拖拽放完 F、F 到重复外面构成 R5(F)RFF（5 块达成 par_blocks=5）并实际出发通关拿三星！
        for _ in range(2):
            pal_f_box = page.locator('[data-testid="pal-forward"]').bounding_box()
            prog_box = prog_loc.bounding_box()
            _drag_points(page, *_center(pal_f_box), prog_box["x"] + prog_box["width"] - 14, prog_box["y"] + prog_box["height"] - 10)
        assert prog_loc.get_attribute("data-code") == "R5(F)RFF"
        assert prog_loc.get_attribute("data-count") == "5"
        shot(page, shots_dir, "maze-dnd-stage3-l2-ready.png")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=18000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 0 and res["par_cleared"] == 1
    finally:
        close_page(page)


def test_bumper_rock_continue_vs_water_hazard_e2e(server, browser, shots_dir):
    """目标 #696 R6：实心石头撞停轻弹并继续执行拿三星（4-1/4-3）vs 踩蓝色水洼立即中断失败标红。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-bumper-water")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l41 = STAGE_LESSONS["maze-stage-4"]["args"]["levels"][0]  # 4-1 石头借力拐大弯: R3(FFFR) bonks=1
        l43 = STAGE_LESSONS["maze-stage-4"]["args"]["levels"][2]  # 4-3 避水撞石小阶梯: R3(FFRFL) bonks=1
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "挡板借力", "theme": "forest", "levels": [l41, l43]})
        _wait(page, "pal-repeat")

        # 1) 4-1：构建 R3(FFFR) -> 第 2 轮撞石头 R(3,3) 原地轻弹继续右转，5 块积木拿三星通关！
        _click(page, "pal-repeat")
        _click(page, "rep-count")  # ×2 -> ×3
        _build_basic(page, "fffr")
        assert page.locator('[data-testid="program"]').get_attribute("data-code") == "R3(FFFR)"
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=18000)
        # 无错步记录
        wrongs = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "stage.wrong"]
        assert len(wrongs) == 0, f"撞实心石头不应判失败: {wrongs}"

        # 2) 4-3：先故意直走 3 步踩进蓝色水洼 W(3,0) -> 必须中断失败、.blk.bad 标红、提示小水洼！
        _build_basic(page, "fff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
        assert page.locator(".blk.bad").count() == 1
        assert page.locator(".cell.bumpcell").count() == 1
        hint_txt = page.locator('[data-testid="hint"]').inner_text()
        assert "小水洼" in hint_txt, hint_txt
        shot(page, shots_dir, "maze-stage4-water-fail.png")
        page.wait_for_timeout(1450)

        # 3) 4-3：清空并用借力循环 R3(FFRFL)（6 块）撞中间石头 R(4,1) 借力停住、避开全部水洼拿三星通关！
        _click(page, "clear")
        _click(page, "pal-repeat")
        _click(page, "rep-count")  # ×2 -> ×3
        _build_basic(page, "ffrfl")
        assert page.locator('[data-testid="program"]').get_attribute("data-code") == "R3(FFRFL)"
        shot(page, shots_dir, "maze-stage4-bumper-program.png")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=20000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 1
        assert res["wrong_details"][0]["reason"] == "water"
        assert res["par_cleared"] == 2
        shot(page, shots_dir, "maze-stage4-bumper-clear.png")
    finally:
        close_page(page)


def test_stage2_collectible_missing_and_water_debug(server, browser, shots_dir):
    """第 2 阶（2-2 岔路先摘星）：直冲终点缺星提醒 + 踩水洼错步标红 + 收齐通关。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-s2-collect")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l22 = STAGE_LESSONS["maze-stage-2"]["args"]["levels"][1]
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "绕障寻宝家", "theme": "forest", "levels": [l22]})
        _wait(page, "pal-forward")

        # 1) 直冲终点不摘星 -> 提示没捡完
        _build_basic(page, "fff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
        assert "没捡完" in page.locator('[data-testid="hint"]').inner_text()
        page.wait_for_timeout(1450)

        # 2) 踩水洼 (2,1) -> 错步积木 .blk.bad + 撞水洼格 .bumpcell
        _click(page, "clear")
        _build_basic(page, "ffrf")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.filter(e => e[0] === 'stage.wrong').length === 2", timeout=9000)
        assert page.locator(".blk.bad").count() == 1
        assert page.locator(".cell.bumpcell").count() == 1
        assert "小水洼" in page.locator('[data-testid="hint"]').inner_text()
        shot(page, shots_dir, "maze-stage2-water-debug.png")
        page.wait_for_timeout(1450)

        # 3) 正确绕下去摘星再回终点通关
        _click(page, "clear")
        _build_basic(page, "frfflfflff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=15000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 2
        assert res["wrong_details"][0]["reason"] == "missing_items"
        assert res["wrong_details"][1]["reason"] == "water"
    finally:
        close_page(page)


def test_stage3_repeat_loop_and_par_star_encouragement(server, browser, shots_dir):
    """第 3 阶（循环思维）：使用重复积木通关 3-1 与 3-4，达成 par_blocks 获得省积木三星鼓励。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-s3-loop")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l31 = STAGE_LESSONS["maze-stage-3"]["args"]["levels"][0]  # S......G, par=2, R7(F)
        l34 = STAGE_LESSONS["maze-stage-3"]["args"]["levels"][3]  # 锯齿小阶梯, par=5, R3(FRFL)
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "循环魔法师", "theme": "ocean", "levels": [l31, l34]})
        _wait(page, "pal-repeat")

        _click(page, "pal-repeat")
        for _ in range(5):  # 2 -> 7
            _click(page, "rep-count")
        assert page.locator('[data-testid="rep-count"]').inner_text().strip() == "×7"
        _click(page, "pal-forward")
        assert page.locator('[data-testid="program"]').get_attribute("data-code") == "R7(F)"
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=15000)

        _click(page, "pal-repeat")
        _click(page, "rep-count")  # 2 -> 3
        _build_basic(page, "frfl")
        assert page.locator('[data-testid="program"]').get_attribute("data-code") == "R3(FRFL)"
        shot(page, shots_dir, "maze-stage3-repeat-program.png")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=18000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 0
        assert res["par_cleared"] == 2
        assert "2 枚省积木三星徽章" in page.locator('[data-testid="final"]').inner_text()
    finally:
        close_page(page)


def test_stage5_6_mechanics_and_main_stage_db_persistence(server, browser, shots_dir):
    """第 5/6 阶机关（撞断桥错步调试、传送门瞬移、终极机关城堡）+ 主舞台无 AI 全通落库验收。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-s56-mech")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l54 = STAGE_LESSONS["maze-stage-5"]["args"]["levels"][3]  # 5-4 开关搭小桥初体验
        l51 = STAGE_LESSONS["maze-stage-5"]["args"]["levels"][0]  # 5-1 蓝色传送门初体验
        l63 = STAGE_LESSONS["maze-stage-6"]["args"]["levels"][2]  # 6-3 终极机关城堡
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "终极机关城", "theme": "night", "levels": [l54, l51, l63]})
        _wait(page, "tile-switch")

        # 5-4：故意直走撞断桥 X
        _build_basic(page, "ff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
        assert page.locator(".blk.bad").count() == 1
        assert "开关" in page.locator('[data-testid="hint"]').inner_text()
        page.wait_for_timeout(1450)
        _click(page, "clear")
        _build_basic(page, "rflflfrfff")
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=15000)

        # 5-1：蓝色传送门瞬移摘星通关
        _wait(page, "portal-a")
        _build_basic(page, "ffflff")
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '2'", timeout=15000)

        # 6-3：终极机关城堡
        _wait(page, "tile-key")
        _wait(page, "tile-door")
        _build_basic(page, "ffrfflffrffff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=20000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 1
        assert res["wrong_details"][0]["reason"] == "bridge"
        shot(page, shots_dir, "maze-stage6-final-clear.png")
    finally:
        close_page(page)

    # B. 在启蒙岛主舞台内选课玩通第 6 阶全 3 关（含 1 次故意踩水洼/撞锁门），核实 SQLite 真实记分与错题落库
    page2 = open_page(browser, server, 1024, 768, "maze-s6-db-e2e")
    try:
        goto_ready(page2, server["base_url"])
        open_lesson(page2, "maze-stage-6", '[data-testid="stage-iframe"]')
        fr = active_frame(page2, '[data-testid="pal-forward"]')
        page2.wait_for_timeout(400)

        # 6-1: ffffrffrffrf (or shortest 11 steps: ffffrffrff -> wait check solver actions!)
        # 6-1, 6-2, 6-3 用求解器动作直通，第 1 关故意先走不够步触发一次错题落库
        from tools.block_maze_solver import parse_level, solve_shortest_actions

        s6_levels = STAGE_LESSONS["maze-stage-6"]["args"]["levels"]
        for idx, raw in enumerate(s6_levels):
            fr.wait_for_function(f"document.getElementById('app').dataset.level === '{idx}'", timeout=15000)
            if idx == 0:
                _build_basic(fr, "f")  # 步数不足 -> stage.wrong
                _click(fr, "run")
                fr.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
                page2.wait_for_timeout(1450)
                _click(fr, "clear")
            sol = solve_shortest_actions(parse_level(raw))
            assert sol is not None
            if len(sol) <= raw.get("max_blocks", 16):
                _build_basic(fr, sol)
            elif idx == 3:
                # 6-4 双循环大回廊：R3(R6(F)R)
                _click(fr, "pal-repeat")
                fr.locator('[data-testid="rep-count"]').first.click(force=True)  # ×3
                _click(fr, "pal-repeat")
                for _ in range(4):  # ×6
                    fr.locator('[data-testid="rep-body"] [data-testid="rep-count"]').first.click(force=True)
                _click(fr, "pal-forward")
                fr.locator('#program > [data-testid="blk-rep"] > [data-testid="rep-body"]').first.click(position={"x": 4, "y": 4})
                _click(fr, "pal-right")
            else:
                # 6-5 钥匙锁门套娃城：R4(R5(F)R)
                _click(fr, "pal-repeat")
                for _ in range(2):  # ×4
                    fr.locator('[data-testid="rep-count"]').first.click(force=True)
                _click(fr, "pal-repeat")
                for _ in range(3):  # ×5
                    fr.locator('[data-testid="rep-body"] [data-testid="rep-count"]').first.click(force=True)
                _click(fr, "pal-forward")
                fr.locator('#program > [data-testid="blk-rep"] > [data-testid="rep-body"]').first.click(position={"x": 4, "y": 4})
                _click(fr, "pal-right")
            _click(fr, "run")

        page2.wait_for_selector("#reward-pop.show", timeout=35000)
        pid = get_state(page2)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, domain, score, stars, wrong_count FROM results WHERE profile_id=?", (pid,))
        assert len(rows) == 1, rows
        assert rows[0]["lesson_id"] == "maze-stage-6"
        assert rows[0]["domain"] == "coding"
        assert rows[0]["wrong_count"] == 1
        assert rows[0]["stars"] >= 2
        wrong_rows = db_rows(server["db_path"], "SELECT lesson_id, detail FROM wrong_items WHERE profile_id=?", (pid,))
        assert len(wrong_rows) == 1 and wrong_rows[0]["lesson_id"] == "maze-stage-6"
        prof_rows = db_rows(server["db_path"], "SELECT stars FROM profiles WHERE id=?", (pid,))
        assert prof_rows[0]["stars"] == rows[0]["stars"]

        page2.wait_for_timeout(500)
        page2.click('[data-testid="open-lessons"]')
        page2.wait_for_selector('[data-testid="lesson-maze-stage-6"]')
        card_txt = page2.locator('[data-testid="lesson-maze-stage-6"]').inner_text()
        assert f"最佳 {rows[0]['stars']} 星" in card_txt, card_txt
        shot(page2, shots_dir, "maze-stage6-db-reward-catalog.png")
    finally:
        close_page(page2)
