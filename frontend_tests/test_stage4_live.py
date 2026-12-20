"""目标 #622 线上正式站（https://kids-island.tonglu.ai/）非破坏性 E2E 实测。

用法：
  KIDS_E2E_BASE_URL=https://kids-island.tonglu.ai KIDS_E2E_LOGIN_FILE=/tmp/live-login.json \
  KIDS_E2E_LOGIN_ORIGIN=https://tonglu.ai KIDS_E2E_TIMEOUT_SCALE=5 \
  KIDS_SHOTS_DIR=/workspace/artifacts/live-stage4 \
  python -m pytest frontend_tests/test_stage4_live.py -v
"""
from __future__ import annotations

import json
import os
import time

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(not os.environ.get("KIDS_E2E_BASE_URL"), reason="未设置 KIDS_E2E_BASE_URL，跳过线上实测")


def _login_live(page):
    path = os.environ.get("KIDS_E2E_LOGIN_FILE")
    if not path:
        return
    with open(path, "r", encoding="utf-8") as fh:
        creds = json.load(fh)
    ctx = getattr(page, "_kids_context", None)
    req = ctx.request if ctx else page.request
    origin = os.environ.get("KIDS_E2E_LOGIN_ORIGIN", "https://tonglu.ai").rstrip("/")
    if creds.get("ticket"):
        resp = req.get(origin + "/web/auth/ticket", params={"t": creds["ticket"]}, max_redirects=0)
        assert resp.status == 302 and "supai_session" in (resp.headers.get("set-cookie") or ""), f"ticket login failed: {resp.status}"


def _wait_eval(page, expr: str, timeout: int = 15000):
    deadline = time.time() + timeout / 1000
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        page.wait_for_timeout(250)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:80]} last={last}")


@pytest.mark.parametrize("viewport", [(1024, 768, "landscape"), (768, 1024, "portrait")])
def test_live_site_stage4_age_4_5_and_backward_compat(server, browser, shots_dir, viewport):
    """线上正式站实测：验证 age-4-5 12 周 63 课、向后兼容 island（算术28关+编程24关）、安全边界与横竖屏截图。"""
    assert server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, None)
    try:
        _login_live(page)
        goto_ready(page, server["base_url"])
        assert_layout(page, w, h, f"live-home-{tag}")

        # 验证线上 /healthz 与静态安全边界（course-pack.json 404）
        if tag == "landscape":
            health = page.evaluate("() => fetch('/healthz').then(r => r.json())")
            assert health["status"] == "ok" and "age-4-5" in health["packs"] and not health["invalid_packs"], health
            json_status = page.evaluate("() => fetch('/courses/age-4-5/course-pack.json').then(r => r.status)")
            assert json_status == 404, f"course-pack.json 必须返回 404，实际={json_status}"

        # 打开选课抽屉，验证原有算术与编程关均保留
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=15000)
        assert page.locator('[data-testid="lesson-arith-add-01"]').count() == 1
        assert page.locator('[data-testid="lesson-maze-stage-1"]').count() == 1

        # 切换到 age-4-5 12 周课程包
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="pack-tab-age-4-5"].active', timeout=20000)
        page.wait_for_selector('[data-testid="lesson-w12-science-lab"]', timeout=20000)
        _wait_eval(page, "window.__kidsIsland.getState().packId === 'age-4-5'")
        assert page.locator(".lesson-card").count() == 74
        page.locator('[data-testid="parent-tips-w1"] summary').click()
        page.wait_for_timeout(300)
        shot(page, shots_dir, f"live-stage4-catalog-{tag}.png")

        # 筛选第 1 周并打开象形识字课
        page.click('[data-testid="filter-week-1"]')
        page.wait_for_timeout(200)
        page.click('[data-testid="lesson-w01-literacy-flash"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=20000)
        fr = active_frame(page, '[data-testid="bigcard"]', timeout=20000)
        page.wait_for_timeout(600)
        assert "日" in fr.locator('[data-testid="meta"]').inner_text()
        assert_layout(page, w, h, f"live-flash-{tag}")
        shot(page, shots_dir, f"live-stage4-flash-{tag}.png")

        # 横屏额外验证科普 SVG 图卡与 L3 循环迷宫
        if tag == "landscape":
            page.click('[data-testid="open-lessons"]')
            page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=15000)
            page.click('[data-testid="lesson-w01-science-lab"]')
            page.wait_for_selector('[data-testid="stage-iframe"]', timeout=20000)
            active_frame(page, '[data-testid="science-lab"]', timeout=20000)
            page.wait_for_timeout(500)
            shot(page, shots_dir, "live-stage4-science-lab-landscape.png")

            page.click('[data-testid="open-lessons"]')
            page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=15000)
            page.click('[data-testid="filter-week-9"]')
            page.wait_for_timeout(200)
            page.click('[data-testid="lesson-w09-coding-loop"]')
            page.wait_for_selector('[data-testid="stage-iframe"]', timeout=20000)
            active_frame(page, '[data-testid="grid"]', timeout=20000)
            page.wait_for_timeout(600)
            shot(page, shots_dir, "live-stage4-maze-landscape.png")
    finally:
        close_page(page)
