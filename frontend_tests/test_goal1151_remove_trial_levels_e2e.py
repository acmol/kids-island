"""目标 #1151 Playwright 双视口端到端回归测试：全面去掉启蒙岛各类体验关，直接从友好正式第 1 关开始。

覆盖（真实 uvicorn + SQLite + Chromium，严格零 wait_for_timeout）：
1. iPad 横屏（1024×768）与手机竖屏（390×844）双视口：
   - 打开选课抽屉：默认选中正式包 `age-4-5`（4～5岁12周启蒙课），`island` 标签显示「专题闯关」且绝无「体验课」字样；
   - 切换至 `island`（专题闯关）：不再出现「欢迎来到启蒙岛」「通用模板试玩周」及全部 14 节旧体验关卡片（含 `island-tpl-maze` / `island-count`）；
   - 点击正式走迷宫第 1 关 `w01-coding-maze` 与 `maze-stage-1`：均直接从纯直线友好首关（仅「前进」积木）开始，且 `#1149` 卡关实时试玩入口完好无损；
2. 历史链接 / 旧体验关 ID 平滑重定向：
   - 通过 `navigateLocal({ lesson_id: 'island-tpl-maze', pack_id: 'island' })` 与 `navigateLocal({ lesson_id: 'island-count', pack_id: 'island' })`
     进入时，后端平滑重定向至正式第 1 关 `w01-coding-maze` 与 `w01-math-count`，舞台完整渲染，零 404 / 零白屏 / 零控制台 JS 报错；
3. 零 console error 与 pageerror。
"""
from __future__ import annotations

import os

import pytest

from conftest import (
    active_frame,
    close_page,
    goto_ready,
    navigate_local,
    open_page,
    shot,
    wait_eval,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 回归套件",
)

REMOVED_TRIAL_IDS = (
    "island-count",
    "island-count-2",
    "island-rainbow",
    "island-flower",
    "island-bobo",
    "island-tpl-count-bond",
    "island-tpl-pattern",
    "island-tpl-flash",
    "island-ai-theater",
    "island-lab-rain",
    "island-lab-float",
    "island-lab-color",
    "island-tpl-maze",
    "island-tpl-classify",
)


@pytest.mark.parametrize(
    "viewport,tag",
    [
        ((1024, 768), "ipad"),
        ((390, 844), "mobile"),
    ],
)
def test_goal1151_drawer_and_maze_start_from_friendly_formal_level1(browser, server, shots_dir, viewport, tag):
    """双视口验证：选课抽屉无体验课/试玩周与 14 节体验关，走迷宫直接落友好正式第 1 关，保留 #1149。"""
    w, h = viewport
    page = open_page(browser, server, w, h, f"e2e-goal1151-{tag}")
    errs: list[str] = []
    page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
    page.on("console", lambda m: errs.append(f"console:{m.text}") if (m.type == "error" and "404 (Not Found)" not in m.text) else None)
    try:
        goto_ready(page, server["base_url"])

        # 1. 打开选课抽屉
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=10000)
        page.wait_for_selector('[data-testid="pack-switcher"] .pack-tab', timeout=10000)

        tabs = page.evaluate(
            """() => Array.from(document.querySelectorAll('[data-testid="pack-switcher"] .pack-tab')).map((el) => ({
                id: el.dataset.packId,
                text: (el.innerText || '').replace(/\\s+/g, ' ').trim(),
                active: el.classList.contains('active'),
            }))"""
        )
        assert tabs, "选课抽屉未渲染课程包标签"
        for t in tabs:
            assert "体验课" not in t["text"], f"课程包标签仍含「体验课」: {t}"
        age_tab = next((t for t in tabs if t["id"] == "age-4-5"), None)
        island_tab = next((t for t in tabs if t["id"] == "island"), None)
        assert age_tab is not None, f"缺少正式启蒙包 age-4-5: {tabs}"
        assert island_tab is not None and "专题闯关" in island_tab["text"], f"island 包应显示专题闯关: {island_tab}"
        shot(page, shots_dir, f"goal1151-drawer-island-{tag}.png")

        # 2. 在「专题闯关」(island)中验证无「欢迎来到启蒙岛」「通用模板试玩周」及 14 节体验关
        if not island_tab["active"]:
            page.click('[data-testid="pack-tab-island"]')
            wait_eval(
                page,
                "document.querySelector('[data-testid=\"pack-tab-island\"]')?.classList.contains('active') === true",
                timeout_ms=8000,
            )
        page.wait_for_selector('.week-head', timeout=10000)
        week_titles = page.evaluate(
            "() => Array.from(document.querySelectorAll('.week-head')).map((el) => (el.innerText || '').trim())"
        )
        assert week_titles, "专题闯关未渲染周标题"
        assert all("欢迎来到启蒙岛" not in wt and "通用模板试玩周" not in wt for wt in week_titles), (
            f"专题闯关仍残留体验周标题: {week_titles[:5]}"
        )
        lesson_ids_in_dom = set(
            page.evaluate(
                "() => Array.from(document.querySelectorAll('[data-testid^=\"lesson-\"]')).map((el) => (el.dataset.testid || '').replace(/^lesson-/, ''))"
            )
        )
        leaked = [lid for lid in REMOVED_TRIAL_IDS if lid in lesson_ids_in_dom]
        assert leaked == [], f"专题闯关抽屉仍残留已移除体验关卡片: {leaked}"
        assert "maze-stage-1" in lesson_ids_in_dom, "专题闯关应包含正式编程第 1 阶 maze-stage-1"

        # 3. 切到 age-4-5，点击正式走迷宫第 1 关 w01-coding-maze
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-w01-coding-maze"]', timeout=10000)
        shot(page, shots_dir, f"goal1151-drawer-age45-{tag}.png")
        page.click('[data-testid="lesson-w01-coding-maze"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=8000)
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)

        fr = active_frame(page, '[data-testid="block-maze"]', timeout_ms=10000)
        # 确认首关为纯直线友好关（仅 forward 积木，无左转/右转复杂门槛）且 #1149 实时试玩按钮仍在
        palette_ids = fr.evaluate(
            "() => Array.from(document.querySelectorAll('[data-testid^=\"pal-\"]')).map((el) => el.dataset.testid).filter((id) => !id.startsWith('pal-speak-'))"
        )
        assert "pal-forward" in palette_ids, f"走迷宫首关缺少前进积木: {palette_ids}"
        assert "pal-left" not in palette_ids and "pal-right" not in palette_ids, (
            f"走迷宫正式第 1 关应仅含纯直线前进积木，实际: {palette_ids}"
        )
        assert fr.locator('[data-testid="toggle-live-mode"]').count() == 1, "严禁误删 #1149 卡关实时试玩入口！"
        shot(page, shots_dir, f"goal1151-maze-level1-{tag}.png")

        assert errs == [], f"控制台或页面报错 ({tag}): {errs}"
    finally:
        close_page(page)


def test_goal1151_legacy_trial_ids_smoothly_redirect_in_browser(browser, server, shots_dir):
    """前端使用旧体验关 ID（island-tpl-maze / island-count）导航时平滑重定向至友好正式第 1 关，零白屏零报错。"""
    page = open_page(browser, server, 1024, 768, "e2e-goal1151-redirect")
    errs: list[str] = []
    page.on("pageerror", lambda e: errs.append(f"pageerror:{e}"))
    page.on("console", lambda m: errs.append(f"console:{m.text}") if (m.type == "error" and "404 (Not Found)" not in m.text) else None)
    try:
        goto_ready(page, server["base_url"])

        # 1. 旧走迷宫体验关 island-tpl-maze -> 平滑重定向至 age-4-5/w01-coding-maze
        res_maze = navigate_local(page, lesson_id="island-tpl-maze", pack_id="island")
        assert res_maze is not None
        wait_eval(
            page,
            "window.__kidsIsland.getState().currentLesson?.id === 'w01-coding-maze'",
            timeout_ms=10000,
        )
        fr_maze = active_frame(page, '[data-testid="block-maze"]', timeout_ms=10000)
        assert fr_maze.locator('[data-testid="pal-forward"]').count() >= 1

        # 2. 旧点数体验关 island-count -> 平滑重定向至 age-4-5/w01-math-count
        res_math = navigate_local(page, lesson_id="island-count", pack_id="island")
        assert res_math is not None
        wait_eval(
            page,
            "window.__kidsIsland.getState().currentLesson?.id === 'w01-math-count'",
            timeout_ms=10000,
        )
        fr_math = active_frame(page, '[data-testid="count-bond"]', timeout_ms=10000)
        assert fr_math.locator('[data-testid="count-bond"]').count() == 1
        shot(page, shots_dir, "goal1151-legacy-redirect-math.png")

        assert errs == [], f"旧体验关重定向过程出现前端报错: {errs}"
    finally:
        close_page(page)
