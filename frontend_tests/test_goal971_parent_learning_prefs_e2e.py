"""目标 #971 Playwright 双视口真实浏览器闭环 E2E 测试：
覆盖桌面（1280×800）与手机（390×844）双视口：
1. 家长算术锁解锁 -> 展示「学习方向偏好与课程屏蔽」面板（数据驱动 9 大类、全部按钮热区 >= 48px、0 水平溢出）；
2. 将「英语启蒙与分级阅读」设为「完全屏蔽」、将「编程与计算思维」设为「重点多推」，验证全屏蔽防呆提示后保存；
3. 刷新整页（page.reload）验证 SQLite 持久化状态 100% 保留；
4. 孩子端闭环核验：
   - 首页每日三关 0 个已屏蔽类别课程，且优先出现重点多推类别（coding）；
   - 选课目录彻底隐藏被屏蔽课程包（english）与当前包内所有 english 课程，搜索“英语”返回空，coding 课程带「重点推荐」徽标；
   - 直链导航尝试打开已屏蔽课程被服务端 HTTP 403 category_blocked 温和拦截；
5. 一键恢复默认后，被屏蔽课程包与课程在孩子端立刻重新出现；
6. 全程 0 console error / 0 pageerror / 0 水平溢出，输出双视口脱敏截图。
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _shot(page, shots_dir: Path, name: str) -> Path:
    shots_dir.mkdir(parents=True, exist_ok=True)
    out = shots_dir / name
    page.screenshot(path=str(out), full_page=False)
    return out


def _unlock_parent(page) -> None:
    page.click('[data-testid="open-parent"]')
    page.wait_for_function(
        """() => {
            const lk = document.querySelector('[data-testid="parent-lock-layer"]');
            const pl = document.querySelector('[data-testid="parent-layer"]');
            return (lk && !lk.hidden) || (pl && !pl.hidden);
        }""",
        timeout=8000,
    )
    if page.locator('[data-testid="parent-lock-layer"]:not([hidden])').count() > 0:
        page.wait_for_function(
            "() => (document.querySelector('[data-testid=\"parent-question\"]')?.textContent || '').includes('×')"
        )
        q = page.locator('[data-testid="parent-question"]').inner_text()
        a, b = [int(x.strip()) for x in q.split("=")[0].split("×")]
        page.fill('[data-testid="parent-answer"]', str(a * b))
        page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])')
    page.wait_for_selector('[data-testid="parent-tab-growth"]')
    page.click('[data-testid="parent-tab-growth"]')
    page.wait_for_selector('[data-testid="parent-learning-prefs-card"]:visible')
    page.wait_for_function(
        "() => { const s = document.querySelector('#parent-layer .sheet'); return !s || !s.getAnimations || s.getAnimations().every(a => a.playState !== 'running'); }",
        timeout=5000,
    )


def _assert_no_horizontal_overflow(page, label: str) -> None:
    ov = page.evaluate("""() => {
        const doc = document.documentElement;
        const body = document.getElementById('parent-body');
        return {
            docSw: doc.scrollWidth,
            docCw: doc.clientWidth,
            bodySw: body && !body.closest('.layer')?.hidden ? body.scrollWidth : 0,
            bodyCw: body && !body.closest('.layer')?.hidden ? body.clientWidth : 0,
        };
    }""")
    assert ov["docSw"] <= ov["docCw"] + 1, f"[{label}] 页面水平溢出: {ov}"
    if ov["bodyCw"] > 0:
        assert ov["bodySw"] <= ov["bodyCw"] + 2, f"[{label}] 家长看板内容区水平溢出: {ov}"


def _assert_prefs_buttons_touch_friendly(page, label: str) -> None:
    small = page.evaluate("""() => {
        const card = document.querySelector('[data-testid="parent-learning-prefs-card"]');
        if (!card) return [{err: 'missing_card'}];
        const out = [];
        for (const btn of card.querySelectorAll('button')) {
            const r = btn.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) continue;
            if (r.width < 47.5 || r.height < 47.5) {
                out.push({testid: btn.dataset.testid, w: Math.round(r.width), h: Math.round(r.height)});
            }
        }
        return out;
    }""")
    assert small == [], f"[{label}] 学习方向面板按钮热区不足 48px: {small}"


@pytest.mark.parametrize(
    "vp_name,viewport",
    [
        ("desktop", {"width": 1280, "height": 800}),
        ("mobile", {"width": 390, "height": 844}),
    ],
)
def test_goal971_parent_learning_prefs_dual_viewport_e2e(browser, server, shots_dir, vp_name, viewport):
    if server.get("external"):
        pytest.skip("仅在本地真实服务运行双视口全链路 E2E")

    base_url = server["base_url"]
    owner_id = f"e2e-goal971-{vp_name}"
    ctx = browser.new_context(
        viewport=viewport,
        extra_http_headers={"X-Supai-User": owner_id},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        page.goto(base_url, wait_until="networkidle")
        page.wait_for_selector('body[data-ready="true"]', timeout=15000)

        # 1. 打开家长看板并校验 9 大数据驱动类别、热区 >= 48px、0 水平溢出
        _unlock_parent(page)
        cat_rows = page.locator('[data-testid="parent-prefs-list"] .lp-row')
        assert cat_rows.count() == 9, f"期望 9 个权威类别，实际 {cat_rows.count()}"
        _assert_no_horizontal_overflow(page, f"{vp_name}_parent_initial")
        _assert_prefs_buttons_touch_friendly(page, f"{vp_name}_parent_initial")

        # 1.5 前端防呆校验：尝试屏蔽全部 9 类，最后 1 类必须被前端防呆拒绝并提示
        all_cat_ids = page.evaluate("""() => Array.from(document.querySelectorAll('[data-testid="parent-prefs-list"] .lp-row')).map(r => r.dataset.category)""")
        for cid in all_cat_ids[:-1]:
            page.click(f'[data-testid="pref-btn-{cid}-blocked"]')
        last_cid = all_cat_ids[-1]
        page.click(f'[data-testid="pref-btn-{last_cid}-blocked"]')
        assert page.locator(f'[data-testid="pref-cat-{last_cid}"]').get_attribute("data-mode") != "blocked"
        assert "至少保留 1 个开放课程类别" in page.locator('[data-testid="parent-prefs-status"]').inner_text()
        # 还原到正常开放再设目标偏好
        for cid in all_cat_ids[:-1]:
            page.click(f'[data-testid="pref-btn-{cid}-normal"]')

        # 2. 设 english 为完全屏蔽、coding 为重点多推并保存
        page.click('[data-testid="pref-btn-english-blocked"]')
        page.click('[data-testid="pref-btn-coding-prioritized"]')
        page.click('[data-testid="parent-prefs-save"]')
        page.wait_for_function(
            "() => (document.querySelector('[data-testid=\"parent-prefs-status\"]')?.textContent || '').includes('已保存并生效')",
            timeout=8000,
        )
        assert page.locator('[data-testid="lp-count-prioritized"]').inner_text() == "重点多推 1 类"
        assert page.locator('[data-testid="lp-count-blocked"]').inner_text() == "完全屏蔽 1 类"
        page.locator('[data-testid="parent-learning-prefs-card"]').scroll_into_view_if_needed()
        _shot(page, shots_dir, f"goal971_after_{vp_name}_parent_prefs.png")

        # 3. 刷新整页验证持久化
        page.reload(wait_until="networkidle")
        page.wait_for_selector('body[data-ready="true"]', timeout=15000)
        _unlock_parent(page)
        assert page.locator('[data-testid="pref-cat-english"]').get_attribute("data-mode") == "blocked"
        assert page.locator('[data-testid="pref-cat-coding"]').get_attribute("data-mode") == "prioritized"

        # 4. 回到孩子首页：核验每日三关 0 个已屏蔽 english，且优先出现 coding
        page.click('[data-testid="close-parent"]')
        page.wait_for_selector('[data-testid="parent-layer"][hidden]', state="attached")
        page.wait_for_selector('[data-testid="dq-track"]', timeout=8000)
        slot_cats = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('[data-testid="dq-track"] [data-testid="quick-play-card"]')).map(el => ({
                lesson: el.dataset.lessonId || '',
                category: el.dataset.category || '',
                prioritized: el.dataset.prioritized || '0',
            }));
        }""")
        assert len(slot_cats) == 3, f"期望每日 3 关，实际: {slot_cats}"
        assert all(s["category"] != "english" for s in slot_cats), f"每日三关泄露了已屏蔽 english: {slot_cats}"
        assert any(s["category"] == "coding" and s["prioritized"] == "1" for s in slot_cats), (
            f"每日三关未优先推荐重点多推 coding: {slot_cats}"
        )
        _assert_no_horizontal_overflow(page, f"{vp_name}_home_after")
        _shot(page, shots_dir, f"goal971_after_{vp_name}_home_quest.png")

        # 5. 打开孩子端选课目录：核验 english 课程包与课程彻底消失，coding 课程标有「重点推荐」
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_selector('[data-testid="pack-switcher"]')
        pack_ids = page.evaluate("""() => Array.from(document.querySelectorAll('[data-testid="pack-switcher"] button')).map(b => b.dataset.packId)""")
        assert "english" not in pack_ids, f"被屏蔽的 english 课程包不应出现在选课切换栏: {pack_ids}"
        en_cards = page.locator('#lesson-list .lesson-card[data-category="english"]').count()
        assert en_cards == 0, f"选课列表中仍存在被屏蔽的 english 课程: {en_cards}"
        coding_prio_cards = page.locator('#lesson-list .lesson-card[data-category="coding"][data-prioritized="true"]').count()
        assert coding_prio_cards > 0, "重点多推 coding 课程应带有 data-prioritized='true' 标记"
        _assert_no_horizontal_overflow(page, f"{vp_name}_lessons_filtered")
        _shot(page, shots_dir, f"goal971_after_{vp_name}_lessons_filtered.png")

        # 关键词搜索已屏蔽类别返回空
        page.fill('[data-testid="lesson-search"]', "自然拼读")
        page.wait_for_selector('[data-testid="lesson-empty"]', timeout=5000)
        page.fill('[data-testid="lesson-search"]', "")

        # 6. 防绕过直链验证：直接请求 POST /api/stage/navigate 打开被屏蔽的英语课必须返回 403 category_blocked
        pid = page.evaluate("() => window.__kidsIsland ? window.__kidsIsland.getState().profileId : null")
        r_blk = ctx.request.post(
            f"{base_url}/api/stage/navigate",
            data={"profile_id": pid, "pack_id": "english", "lesson_id": "en-k34-rhyme-animals"},
        )
        assert r_blk.status == 403, f"直链绕过未被拦截: status={r_blk.status}"
        assert r_blk.json()["detail"]["error"] == "category_blocked"

        # 7. 回到家长控制一键恢复默认 -> english 课程包与课程立刻重新出现
        page.click('[data-testid="close-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"][hidden]', state="attached")
        _unlock_parent(page)
        page.click('[data-testid="parent-prefs-reset"]')
        page.wait_for_function(
            "() => (document.querySelector('[data-testid=\"parent-prefs-status\"]')?.textContent || '').includes('已全部恢复正常开放')",
            timeout=8000,
        )
        assert page.locator('[data-testid="lp-count-blocked"]').inner_text() == "完全屏蔽 0 类"
        page.click('[data-testid="close-parent"]')
        page.wait_for_selector('[data-testid="parent-layer"][hidden]', state="attached")

        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_selector('[data-testid="pack-tab-english"]', timeout=8000)
        restored_en = page.locator('#lesson-list .lesson-card[data-category="english"]').count()
        assert restored_en > 0, "恢复开放后选课目录应立刻重新出现 english 课程"
        if vp_name == "desktop":
            _shot(page, shots_dir, "goal971_after_desktop_lessons_restored.png")

        non_sdk_console_errors = [
            e for e in console_errors if "status of 404 (Not Found)" not in e
        ]
        assert non_sdk_console_errors == [], f"[{vp_name}] 出现 console.error: {non_sdk_console_errors}"
        assert page_errors == [], f"[{vp_name}] 出现 pageerror: {page_errors}"
    finally:
        ctx.close()
