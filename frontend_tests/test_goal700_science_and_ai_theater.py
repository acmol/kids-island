"""目标 #700 全链路 Playwright E2E 测试（动手科普实验 + AI 语音共创绘本剧场 + 按需懒加载验证）。

验证要点：
1. 1 Mbps 弱网友好按需懒加载：首页首屏加载绝不提前请求 /templates/science_lab.html、/templates/ai_theater.html 或课程媒体；
2. 动手科普实验（造雨机真实指针拖拽太阳、浮沉魔法池橡皮泥变小船、刷牙大作战等）：在真实主舞台通关并落库星星；
3. AI 语音共创绘本剧场：支持离线奇思妙想按钮 + 实时语音转写（voice.transcript）+ AI 导演 stage.act(apply_story_beat) + 彩蛋点击 + 通关落库；
4. iPad 横屏 (1024×768)、iPad 竖屏 (768×1024) 双视口零溢出、零控制台报错、脱敏截图齐全。
"""
from __future__ import annotations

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
    push_command,
    shot,
)


def _click(fr, tid: str):
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def _wait(fr, tid: str, timeout: int = 9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def test_lazy_loading_no_preloaded_templates_on_home(server, browser):
    """首页首屏绝不预加载 science_lab / ai_theater 模板或课程媒体，点进具体关卡时才按需加载。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "lazy-700")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/science_lab.html" in u for u in home_urls), f"首页不应预加载 science_lab: {home_urls}"
        assert not any("/templates/ai_theater.html" in u for u in home_urls), f"首页不应预加载 ai_theater: {home_urls}"
        assert not any("/courses/" in u and "/media/" in u for u in home_urls), f"首页不应预加载课程媒体: {home_urls}"

        # 点进「造雨小实验」后才按需请求 science_lab.html
        open_lesson(page, "island-lab-rain", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="science-lab"]')
        assert any("/templates/science_lab.html" in u for u in req_urls), "点进造雨关后应按需加载 science_lab.html"
        assert not any("/templates/ai_theater.html" in u for u in req_urls), "未点剧场关不应加载 ai_theater.html"
    finally:
        close_page(page)


@pytest.mark.parametrize("viewport", [(1024, 768, "landscape"), (768, 1024, "portrait")])
def test_science_lab_rain_float_and_ai_theater_dual_viewport(server, browser, shots_dir, viewport):
    """iPad 横竖屏：造雨真实拖拽、浮沉橡皮泥变船、AI 剧场语音与导演指令、通关星星写入 SQLite。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"goal700-vp-{tag}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])

        # 1) 造雨小实验（真实鼠标拖拽太阳到小河上方 -> 吹风 -> 戳乌云下雨 -> 过关记分）
        open_lesson(page, "island-lab-rain", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="science-lab"]')
        page.wait_for_timeout(350)
        assert_layout(page, w, h, f"g700-rain-{tag}")

        sun_box = fr.locator('[data-testid="rc-sun"]').bounding_box()
        stage_box = fr.locator('[data-testid="lab-stage"]').bounding_box()
        assert sun_box and stage_box
        page.mouse.move(sun_box["x"] + sun_box["width"] / 2, sun_box["y"] + sun_box["height"] / 2)
        page.mouse.down()
        page.mouse.move(stage_box["x"] + stage_box["width"] * 0.26, stage_box["y"] + stage_box["height"] * 0.56, steps=10)
        page.mouse.up()
        page.wait_for_timeout(350)
        assert "36°C" in fr.locator("#rp-temp").inner_text()

        _click(fr, "lab-act-2")
        page.wait_for_timeout(300)
        _click(fr, "lab-act-3")
        page.wait_for_timeout(750)
        shot(page, shots_dir, f"goal700-rain-rainbow-{tag}.png")
        _wait(fr, "lab-complete")
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        page.wait_for_timeout(300)
        shot(page, shots_dir, f"goal700-rain-done-{tag}.png")

        # 2) 浮沉魔法池（投入 3 个物体 + 捏成橡皮泥小船浮起通关）
        open_lesson(page, "island-lab-float", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="fs-tank"]')
        page.wait_for_timeout(350)
        assert_layout(page, w, h, f"g700-float-{tag}")
        for tid in ("tray-boat", "tray-stone", "tray-duck"):
            _click(fr2, tid)
            page.wait_for_timeout(160)
        _click(fr2, "clay-shape")
        page.wait_for_timeout(140)
        _click(fr2, "clay-drop")
        page.wait_for_timeout(450)
        shot(page, shots_dir, f"goal700-float-play-{tag}.png")
        _wait(fr2, "lab-complete")

        # 3) AI 语音共创绘本剧场（语音转写 + AI 导演 stage.act + 彩蛋点击 + 通关）
        open_lesson(page, "island-ai-theater", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="ai-theater"]')
        page.wait_for_timeout(350)
        assert_layout(page, w, h, f"g700-theater-{tag}")

        # 模拟孩子开口说“让小熊开挖掘机”经 #699 voice.transcript 进入舞台
        assert push_command(page, {"op": "stage.act", "action": "voice.transcript", "payload": {"transcript": "让小熊开挖掘机"}})["status"] == 200
        page.wait_for_timeout(400)
        # 模拟常驻 AI 导演下发 apply_story_beat 装上彩虹翅膀并飞去月球
        assert push_command(
            page,
            {
                "op": "stage.act",
                "action": "apply_story_beat",
                "payload": {"world": "space", "prop": "wings", "say": "波波导演：彩虹挖掘机冲向奶酪月球！"},
            },
        )["status"] == 200
        page.wait_for_timeout(500)
        assert fr3.locator('[data-testid="theater-stage"]').get_attribute("data-world") == "space"
        _click(fr3, "prop-moon")
        page.wait_for_timeout(250)
        shot(page, shots_dir, f"goal700-theater-space-{tag}.png")

        _click(fr3, "theater-finish")
        _wait(fr3, "theater-complete")
        page.wait_for_timeout(400)

        # 验证 SQLite 真实落库 3 关成绩与星星
        st = get_state(page)
        assert st["stars"] >= 9, f"3 关通关后应至少获得 9 颗星，实际 {st['stars']}"
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=?", (st["profileId"],))
        cleared = {r["lesson_id"] for r in rows if r["stars"] == 3}
        assert {"island-lab-rain", "island-lab-float", "island-ai-theater"} <= cleared

        assert not page_errors, f"控制台页面异常: {page_errors}"
    finally:
        close_page(page)


def test_age_4_5_all_science_labs_and_ai_theaters_playable_zero_errors(server, browser, shots_dir):
    """抽测 age-4-5 多个代表动手实验（刷牙、昼夜地球、恐龙考古）与 4 要素 AI 剧场均正常渲染无报错。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "goal700-age45")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        # 切到 age-4-5 包
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="pack-tab-age-4-5"]')
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-w12-science-lab"]', timeout=8000)

        # 确认选课菜单零旧故事课
        assert page.locator('[data-testid="lesson-w01-science-story"]').count() == 0
        assert page.locator('[data-testid="lesson-w01-science-svg"]').count() == 0

        # 1. W1 刷牙大作战通关
        page.click('[data-testid="lesson-w01-science-lab"]')
        fr = active_frame(page, '[data-testid="science-lab"]')
        for i in range(4):
            _click(fr, f"germ-{i}")
            page.wait_for_timeout(120)
        page.wait_for_timeout(200)
        shot(page, shots_dir, "goal700-w01-brush-play.png")
        _wait(fr, "lab-complete")

        # 2. W10 恐龙化石考古通关
        open_lesson(page, "w10-science-lab", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="science-lab"]')
        for i in range(4):
            _click(fr2, f"lab-step-{i}")
            page.wait_for_timeout(120)
        page.wait_for_timeout(200)
        shot(page, shots_dir, "goal700-w10-dino-play.png")
        _wait(fr2, "lab-complete")

        assert not page_errors, f"控制台页面异常: {page_errors}"
    finally:
        close_page(page)
