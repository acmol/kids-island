"""目标 #687：启蒙岛编程积木小游戏（block_maze）24 关多阶玩法 Playwright E2E + iPad 横竖屏验收测试。

覆盖：
1. 主舞台选课抽屉在 iPad 横屏（1024×768）与竖屏（768×1024）下展示 4 阶新课并截图；
2. 4 阶代表关（方向、绕障收集、循环思维、趣味机关）在横竖屏双视口下的 100dvh 零滚动条与热区验收并截图；
3. 第 2 阶收集物：直冲终点缺星星提示 + 撞水洼错步高亮 + 收齐通关；
4. 第 3 阶循环积木：真实点击重复积木调节次数，达成 par_blocks 获得“省积木三星达人”正向鼓励；
5. 第 4 阶趣味机关：撞断桥/锁门错步调试、蓝色传送门瞬移、终极机关城堡（开关搭桥+金钥匙开门+传送门+摘星）真实通关；
6. 主舞台内无 AI 完整闯关与 SQLite 真实落库（results、wrong_items、profiles.stars 及选课抽屉最佳星级刷新）。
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
def test_ipad_dual_viewport_catalog_and_all_4_stages(server, browser, shots_dir, viewport):
    """iPad 横屏(1024×768)与竖屏(768×1024)：选课目录 + 4 阶代表关卡满屏零滚动条实测并截图。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"maze-vp-{tag}")
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, w, h, f"home-{tag}")

        # 1. 打开选课抽屉并滚到第 4 周编程积木冒险岛
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        for lid in ("maze-stage-1", "maze-stage-2", "maze-stage-3", "maze-stage-4"):
            page.wait_for_selector(f'[data-testid="lesson-{lid}"]')
        page.locator('[data-testid="lesson-maze-stage-4"]').scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        shot(page, shots_dir, f"maze-catalog-{tag}.png")
        page.click('[data-testid="close-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden")

        # 2. 依次打开 4 阶代表关，在主舞台 iframe 内验证零滚动条、热区友好并截图
        reps = [
            ("maze-stage-1", 3, "stage1-l4"),   # 1-4 之字小弯道
            ("maze-stage-2", 4, "stage2-l5"),   # 2-5 森林三颗星（石头/水洼/树桩+3星）
            ("maze-stage-3", 3, "stage3-l4"),   # 3-4 宝石阶梯（循环+par_blocks+能量晶）
            ("maze-stage-4", 5, "stage4-l6"),   # 4-6 终极机关城堡（开关+桥+钥匙+门+传送门+星星）
        ]
        for lid, lv_idx, slug in reps:
            open_lesson(page, lid, '[data-testid="stage-iframe"]')
            fr = active_frame(page, '[data-testid="grid"]')
            page.wait_for_timeout(450)
            # 通过顶栏进度圆点自由切到代表关
            _click(fr, f"level-dot-{lv_idx}")
            fr.wait_for_function(f"document.getElementById('app').dataset.level === '{lv_idx}'", timeout=6000)
            page.wait_for_timeout(350)
            assert_layout(page, w, h, f"{slug}-{tag}-host")
            _assert_iframe_no_scroll(fr, f"{slug}-{tag}-iframe")
            shot(page, shots_dir, f"maze-{slug}-{tag}.png")
    finally:
        close_page(page)


def test_stage2_collectible_missing_and_bump_debug(server, browser, shots_dir):
    """第 2 阶（2-4 岔路先摘星）：直冲终点缺星提醒 + 撞水洼错步标红 + 收齐通关。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-s2-collect")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l24 = STAGE_LESSONS["maze-stage-2"]["args"]["levels"][3]
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "绕障寻宝家", "theme": "forest", "levels": [l24]})
        _wait(page, "pal-forward")

        # 1) 直冲终点不摘星 -> 应提示还有小星星没捡完，不通关并记录 stage.wrong
        _build_basic(page, "fff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
        hint_txt = page.locator('[data-testid="hint"]').inner_text()
        assert "没捡完" in hint_txt, hint_txt
        page.wait_for_timeout(1450)

        # 2) 故意撞水洼 (2,1) -> 错步积木 .blk.bad + 撞墙格 .bumpcell
        _click(page, "clear")
        _build_basic(page, "ffrf")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.filter(e => e[0] === 'stage.wrong').length === 2", timeout=9000)
        assert page.locator(".blk.bad").count() == 1
        assert page.locator(".cell.bumpcell").count() == 1
        assert "小水洼" in page.locator('[data-testid="hint"]').inner_text()
        shot(page, shots_dir, "maze-stage2-bump-debug.png")
        page.wait_for_timeout(1450)

        # 3) 正确绕下去摘星再回终点通关
        _click(page, "clear")
        _build_basic(page, "frfflfflff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=15000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 2
        assert res["wrong_details"][0]["reason"] == "missing_items"
        assert res["wrong_details"][1]["reason"] == "wall"
    finally:
        close_page(page)


def test_stage3_repeat_loop_and_par_star_encouragement(server, browser, shots_dir):
    """第 3 阶（循环思维）：使用重复积木通关 3-1 与 3-3，达成 par_blocks 获得省积木三星鼓励。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "maze-s3-loop")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l31 = STAGE_LESSONS["maze-stage-3"]["args"]["levels"][0]  # S......G, par=2, R7(F)
        l33 = STAGE_LESSONS["maze-stage-3"]["args"]["levels"][2]  # 锯齿阶梯, par=5, R3(FRFL)
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "循环魔法师", "theme": "ocean", "levels": [l31, l33]})
        _wait(page, "pal-repeat")

        # 关卡 1：R7(F) -> 2 块积木达成 par_blocks=2
        _click(page, "pal-repeat")
        for _ in range(5):  # 2 -> 3 -> 4 -> 5 -> 6 -> 7
            _click(page, "rep-count")
        assert page.locator('[data-testid="rep-count"]').inner_text().strip() == "×7"
        _click(page, "pal-forward")
        assert page.locator('[data-testid="program"]').get_attribute("data-code") == "R7(F)"
        assert page.locator('[data-testid="program"]').get_attribute("data-count") == "2"
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=15000)

        # 关卡 2：R3(FRFL) -> 5 块积木达成 par_blocks=5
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


def test_stage4_mechanics_and_main_stage_db_persistence(server, browser, shots_dir):
    """第 4 阶机关（撞断桥错步调试、传送门瞬移、终极机关城堡）+ 主舞台无 AI 全通落库验收。"""
    assert not server["external"]
    # A. 单模板直测第 4 阶机关：4-3 撞断桥错步提示 + 4-2 传送门 + 4-6 终极机关城堡通关
    page = open_page(browser, server, 1024, 768, "maze-s4-mech")
    try:
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        l43 = STAGE_LESSONS["maze-stage-4"]["args"]["levels"][2]  # 开关搭小桥
        l42 = STAGE_LESSONS["maze-stage-4"]["args"]["levels"][1]  # 蓝色传送门
        l46 = STAGE_LESSONS["maze-stage-4"]["args"]["levels"][5]  # 终极机关城堡
        page.evaluate("(a) => window.StageBridge.init(a)", {"title": "奇幻机关城", "theme": "night", "levels": [l43, l42, l46]})
        _wait(page, "tile-switch")

        # 4-3：先故意直走撞断桥 X
        _build_basic(page, "ff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
        assert page.locator(".blk.bad").count() == 1
        assert "开关" in page.locator('[data-testid="hint"]').inner_text()
        page.wait_for_timeout(1450)
        # 正确踩开关过桥通关
        _click(page, "clear")
        _build_basic(page, "rflflfrfff")
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=15000)

        # 4-2：蓝色传送门瞬移摘星通关
        _wait(page, "portal-a")
        _build_basic(page, "ffflff")
        _click(page, "run")
        page.wait_for_function("document.getElementById('app').dataset.level === '2'", timeout=15000)

        # 4-6：终极机关城堡（开关搭桥 -> 拿钥匙开门 -> 传送门 -> 摘星抵终点）
        _wait(page, "tile-key")
        _wait(page, "tile-door")
        _build_basic(page, "ffrfflffrffff")
        _click(page, "run")
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=20000)
        res = [d for n, d in page.evaluate("window.StageBridge._emitted") if n == "lesson.result"][0]
        assert res["wrong_count"] == 1
        assert res["wrong_details"][0]["reason"] == "bridge"
        shot(page, shots_dir, "maze-stage4-final-clear.png")
    finally:
        close_page(page)

    # B. 在启蒙岛主舞台内选课玩通第 1 阶全 6 关（含 1 次故意撞墙），核实 SQLite 真实记分、星星与错题落库
    page2 = open_page(browser, server, 1024, 768, "maze-s1-db-e2e")
    try:
        goto_ready(page2, server["base_url"])
        open_lesson(page2, "maze-stage-1", '[data-testid="stage-iframe"]')
        fr = active_frame(page2, '[data-testid="pal-forward"]')
        page2.wait_for_timeout(400)

        # 6 关依次闯关，第 2 关故意先撞一次墙以验证错题落库
        solutions = [
            "ffff",
            "ffrff",
            "fflff",
            "ffrfflff",
            "fffrffrfff",
            "ffrffrflfflfff",
        ]
        for idx, sol in enumerate(solutions):
            fr.wait_for_function(f"document.getElementById('app').dataset.level === '{idx}'", timeout=15000)
            if idx == 1:
                _build_basic(fr, "fff")  # 撞 (3,0) 的墙
                _click(fr, "run")
                fr.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
                page2.wait_for_timeout(1450)
                _click(fr, "clear")
            _build_basic(fr, sol)
            _click(fr, "run")

        page2.wait_for_selector("#reward-pop.show", timeout=25000)
        pid = get_state(page2)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, domain, score, stars, wrong_count FROM results WHERE profile_id=?", (pid,))
        assert len(rows) == 1, rows
        assert rows[0]["lesson_id"] == "maze-stage-1"
        assert rows[0]["domain"] == "coding"
        assert rows[0]["wrong_count"] == 1
        assert rows[0]["stars"] >= 2
        wrong_rows = db_rows(server["db_path"], "SELECT lesson_id, detail FROM wrong_items WHERE profile_id=?", (pid,))
        assert len(wrong_rows) == 1 and wrong_rows[0]["lesson_id"] == "maze-stage-1"
        prof_rows = db_rows(server["db_path"], "SELECT stars FROM profiles WHERE id=?", (pid,))
        assert prof_rows[0]["stars"] == rows[0]["stars"]

        # 重新打开选课抽屉确认最佳星级展示更新
        page2.wait_for_timeout(500)
        page2.click('[data-testid="open-lessons"]')
        page2.wait_for_selector('[data-testid="lesson-maze-stage-1"]')
        card_txt = page2.locator('[data-testid="lesson-maze-stage-1"]').inner_text()
        assert f"最佳 {rows[0]['stars']} 星" in card_txt, card_txt
        shot(page2, shots_dir, "maze-stage1-db-reward-catalog.png")
    finally:
        close_page(page2)
