"""目标 #1145 端到端 E2E：count_bond / w05-math-bond 凑数题交互修复、算式同步与通关无减法推荐。"""
from __future__ import annotations

import os
import pytest

from conftest import (
    active_frame,
    close_page,
    goto_ready,
    open_page,
    push_command,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)


def _assert_no_overflow(fr, label: str) -> None:
    ov = fr.evaluate(
        "() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, "
        "sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight })"
    )
    assert ov["sw"] <= ov["cw"] + 2, f"{label} 横向溢出: {ov}"
    assert ov["sh"] <= ov["ch"] + 2, f"{label} 纵向溢出: {ov}"


def test_goal1145_w05_math_bond_clear_ux_voice_sync_and_post_clear_no_sub(browser, server, shots_dir):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "goal1145-owner")
    try:
        goto_ready(page, server["base_url"])

        # 通过正常前端接口打开真实事故现场关卡 w05-math-bond（《5 以内实物分与合》）
        nav_ok = page.evaluate(
            "() => window.__kidsIsland.navigateLocal({ lesson_id: 'w05-math-bond', pack_id: 'age-4-5' })"
        )
        assert nav_ok, f"无法打开 w05-math-bond: {nav_ok}"
        fr = active_frame(page, '[data-testid="count-bond"][data-round="0"]')
        _assert_no_overflow(fr, "w05-r0-land")

        # 1. 复现 Task #3194 核心缺陷：voice_answer 传入 4（1+4=5 超出目标 4）后，算式必须实时刷新不能停在 ?
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"value": 4, "transcript": "4"}})
        fr.wait_for_function(
            "() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === 4",
            timeout=5000,
        )
        eq_txt = fr.locator('[data-testid="eq"]').inner_text()
        assert "?" not in eq_txt and "4" in eq_txt and "5" in eq_txt, f"voice_answer 后算式未刷新，仍显示: {eq_txt}"
        assert fr.locator('[data-testid="plate-right"] .item').count() == 4

        # 2. 左盘已有物品使用语义标签“已有第 1 个”（不以误导性的“第 1 个”出现），点击给出温和引导且不移动物品
        left_items = fr.locator('[data-testid="plate-left"] .item')
        assert left_items.count() == 1
        left_label = left_items.first.get_attribute("aria-label") or ""
        assert left_label == "已有第 1 个", f"左盘固定物 aria-label 应为语义标签已有第 1 个，实际: {left_label}"
        left_items.first.click()
        assert fr.locator('[data-testid="plate-left"] .item').count() == 1
        assert fr.locator('[data-testid="plate-right"] .item').count() == 4

        # 3. 备选篮子必须有清晰分区标签，右盘与进度胶囊必须可见
        basket_cap = fr.locator('[data-testid="basket-cap"]')
        assert basket_cap.count() == 1 and "篮子" in (basket_cap.inner_text() or ""), "备选篮子缺少清晰中文标题"
        status_el = fr.locator('[data-testid="bond-status"]')
        assert status_el.count() == 1
        st_txt = status_el.inner_text()
        assert "多" in st_txt or "超出" in st_txt, f"超量后进度胶囊未提示拿回多余物品: {st_txt}"
        shot(page, shots_dir, "goal1145-01-w05-bond-overfill-feedback.png")

        # 4. 点击右盘中多余的 1 个拿回篮子 -> 右盘剩 3 个，提示正好凑够，点击“凑好啦”通过第 1 题
        fr.locator('[data-testid="plate-right"] .item').last.click()
        fr.wait_for_function(
            "() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === 3",
            timeout=5000,
        )
        assert fr.locator('[data-testid="plate-right"] .item').count() == 3
        assert "正好" in (status_el.inner_text() or "") or "凑够" in (status_el.inner_text() or "")
        shot(page, shots_dir, "goal1145-02-w05-bond-ready-land.png")
        fr.locator('[data-testid="bond-check"]').click()
        fr.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)

        # 5. 第 2 题（恐龙蛋：已有 2 凑够 5，需放 3 个）在竖屏 768x1024 下真点击验证无溢出
        page.set_viewport_size({"width": 768, "height": 1024})
        fr.wait_for_function("() => document.documentElement.clientWidth <= 768", timeout=5000)
        _assert_no_overflow(fr, "w05-r1-portrait")
        for step in range(1, 4):
            fr.locator('[data-testid="basket"] .item').first.click()
            fr.wait_for_function(
                f"() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === {step}",
                timeout=5000,
            )
        assert fr.locator('[data-testid="plate-right"] .item').count() == 3
        shot(page, shots_dir, "goal1145-03-w05-bond-r1-portrait.png")
        fr.locator('[data-testid="bond-check"]').click()
        fr.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)

        # 6. 第 3 题（黄星星：已有 3 凑够 5，需放 2 个）真点击通关
        page.set_viewport_size({"width": 1024, "height": 768})
        for step in range(1, 3):
            fr.locator('[data-testid="basket"] .item').first.click()
            fr.wait_for_function(
                f"() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === {step}",
                timeout=5000,
            )
        fr.locator('[data-testid="bond-check"]').click()
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 1", timeout=20000)

        # 7. 验证通关后 3 选 1 推荐中不包含任何减法/反向凑数关
        choices_loc = page.locator('[data-testid="next-choices-list"], [data-testid="post-clear-choices"]')
        choices_text = choices_loc.first.inner_text() if choices_loc.count() else ""
        for bad_kw in ("减法", "凑数", "分与合", "拿走啦", "退位减"):
            assert bad_kw not in choices_text, f"通关 3 选 1 仍出现减法/凑数推荐: {choices_text}"
        shot(page, shots_dir, "goal1145-04-w05-post-clear-no-sub.png")
    finally:
        close_page(page)
