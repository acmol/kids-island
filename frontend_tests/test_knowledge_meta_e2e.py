"""目标 #735 Playwright E2E：多知识点 Meta 展示、家长看板覆盖度与弱网首屏懒加载守卫。"""
from __future__ import annotations

import time

from frontend_tests.conftest import assert_layout, close_page, goto_ready, open_page, shot


def _wait_eval(page, expr: str, timeout_sec: float = 12.0):
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if page.evaluate(expr):
            return
        page.wait_for_timeout(120)
    raise AssertionError(f"等待条件超时: {expr}")


def test_knowledge_meta_lazy_load_and_parent_coverage_e2e(browser, server, shots_dir):
    page = open_page(browser, server, 1024, 768, owner="e2e-knowledge-735")
    knowledge_requests: list[str] = []

    def _on_req(req):
        if "/api/knowledge/" in req.url:
            knowledge_requests.append(req.url)

    page.on("request", _on_req)
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 1024, 768, label="home-after-735")

        # 1. 弱网按需加载铁律：首页首屏初始化期间零请求 /api/knowledge/*
        assert knowledge_requests == [], f"首屏禁止拉取知识点大清单/字库，却发出请求: {knowledge_requests}"

        # 2. 打开选课抽屉，核验多知识点 Meta 标签（难度 + 知识点数）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_selector('[data-testid="lesson-island-tpl-count-bond"]')

        card = page.locator('[data-testid="lesson-island-tpl-count-bond"]')
        assert card.get_attribute("data-category") == "math"
        assert card.get_attribute("data-difficulty") == "L1"
        assert int(card.get_attribute("data-kp-count") or "0") >= 2
        kp_badge = page.locator('[data-testid="lesson-kp-island-tpl-count-bond"]')
        assert "个知识点" in kp_badge.inner_text()
        shot(page, shots_dir, "735-lesson-drawer-meta.png")

        # 关闭选课抽屉后仍然零请求 /api/knowledge/*
        page.click('#lessons-layer button[data-close="lessons-layer"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden")
        assert knowledge_requests == [], f"选课抽屉不应触发 /api/knowledge/*: {knowledge_requests}"

        # 3. 通过真实家长算术锁解锁家长看板
        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])')
        _wait_eval(page, "() => { const q = document.querySelector('#parent-question'); return !!(q && q.textContent.includes('×')); }")
        q_text = page.locator("#parent-question").inner_text()
        a, b = [int(x.strip()) for x in q_text.split("=")[0].split("×")]
        for digit in str(a * b):
            page.click(f'[data-testid="keypad-{digit}"]')
        page.click('[data-testid="keypad-ok"]')

        # 4. 家长看板打开后才按需请求 1 次 /api/knowledge/coverage（收纳在「成长与课程」Tab 默认折叠区）
        page.wait_for_selector('[data-testid="parent-tab-growth"]', timeout=15000)
        page.click('[data-testid="parent-tab-growth"]')
        page.wait_for_selector('[data-testid="coverage-fold-summary"]:visible', timeout=10000)
        page.click('[data-testid="coverage-fold-summary"]')
        page.wait_for_selector('[data-testid="knowledge-coverage-card"]:visible', timeout=10000)
        assert any("/api/knowledge/coverage" in u for u in knowledge_requests)
        assert not any("/api/knowledge/hanzi" in u for u in knowledge_requests), "未点击看缺字前不应提前拉取分年级字表"

        summary_txt = page.locator('[data-testid="coverage-summary-text"]').inner_text()
        assert "多知识点" in summary_txt and "%" in summary_txt
        assert page.locator('[data-testid="cov-cat-pinyin"]').get_attribute("data-coverage-pct") in ("100", "100.0")

        # 5. 点击一年级上册「看缺字」，验证按需懒加载 /api/knowledge/hanzi?stage=grade1_up
        btn_missing = page.locator('[data-testid="btn-load-missing-grade1_up"]')
        btn_missing.scroll_into_view_if_needed()
        btn_missing.click()
        missing_box = page.locator('[data-testid="cov-missing-chars-grade1_up"]')
        _wait_eval(
            page,
            "() => { const el = document.querySelector('[data-testid=\"cov-missing-chars-grade1_up\"]'); return !!(el && !el.hidden && el.dataset.loaded === '1'); }",
        )
        assert any("/api/knowledge/hanzi" in u and "stage=grade1_up" in u for u in knowledge_requests)
        box_txt = missing_box.inner_text()
        assert ("待补识字" in box_txt) or ("已全覆盖大纲字" in box_txt), box_txt

        # 展开缺口清单（#857 补齐全部 173/173 知识点达 100% 后缺口清零，此时核验全覆盖状态）并截图
        gap_details = page.locator('[data-testid="cov-gap-details"]')
        if gap_details.count() > 0:
            gap_details.locator("summary").click()
        else:
            assert "100%" in summary_txt or "100.0%" in summary_txt, summary_txt
            assert page.locator('[data-testid="cov-cat-science"]').get_attribute("data-coverage-pct") in ("100", "100.0")
        page.locator('[data-testid="knowledge-coverage-card"]').scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        shot(page, shots_dir, "735-parent-coverage.png")

        bad_logs = [
            x for x in page._kids_logs
            if x[0] in ("pageerror", "crash")
            or (x[0] == "console" and "error" in x[1].lower() and "404" not in x[1])
        ]
        assert not bad_logs, f"页面出现未预期错误: {bad_logs}"
    finally:
        close_page(page)
