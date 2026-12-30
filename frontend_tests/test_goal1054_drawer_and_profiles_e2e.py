"""目标 #1054 端到端 Playwright E2E：
1. F6：三视口（352×626 / 390×844 / 1024×768）选课抽屉窄屏折叠筛选、课卡标题可读宽度、L4/L5 中文名、体验课周次连续性；
2. F2：家长端多孩档案创建、切换、刷新持久化（打破 profiles[0] 硬编码）、二次确认安全删除及唯一档禁删保护。
"""
from __future__ import annotations

import re

from frontend_tests.conftest import (
    api_fetch,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
    wait_eval,
)


def _solve_and_open_parent(page):
    page.click('[data-testid="open-parent"]')
    page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])', timeout=8000)
    wait_eval(
        page,
        "() => { const el = document.querySelector('#parent-question'); return el && /[+\\-×*]/.test(el.textContent || ''); }",
        timeout_ms=8000,
    )
    q = page.locator("#parent-question").inner_text()
    m = re.search(r"(\d+)\s*([+\-×x*])\s*(\d+)", q)
    assert m, f"无法解析家长算术题: {q}"
    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
    ans = a + b if op == "+" else (a - b if op == "-" else a * b)
    page.fill('[data-testid="parent-answer"]', str(ans))
    page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])', timeout=10000)
    page.wait_for_selector('[data-testid="parent-tab-settings"]', timeout=10000)
    page.click('[data-testid="parent-tab-settings"]')
    page.wait_for_selector('[data-testid="parent-profiles-card"]:visible', timeout=10000)


def test_f6_lesson_drawer_narrow_readability_labels_and_continuous_weeks(browser, server, shots_dir):
    owner = "e2e-goal1054-f6"
    for vp_name, w, h in [("352x626", 352, 626), ("390x844", 390, 844), ("1024x768", 1024, 768)]:
        page = open_page(browser, server, w, h, owner)
        try:
            goto_ready(page, server["base_url"])
            page.click('[data-testid="open-lessons"]')
            page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=10000)
            page.wait_for_selector('[data-testid="lesson-list"] .lesson-card', timeout=10000)

            is_compact = (w <= 375 or h <= 700)
            toggle = page.locator('[data-testid="lesson-filter-toggle"]')
            assert toggle.count() == 1, f"{vp_name}: 缺少筛选折叠开关"
            if is_compact:
                assert toggle.get_attribute("aria-expanded") == "false", f"{vp_name}: 紧凑窄屏下筛选区应默认折叠"
                assert page.locator('[data-testid="lesson-filter-panel"]').is_hidden(), f"{vp_name}: 折叠态次级筛选区应隐藏"
            else:
                assert toggle.get_attribute("aria-expanded") == "true", f"{vp_name}: 标准/宽屏下筛选区应默认展开"

            # 采集几何布局与课卡标题宽度指标
            metrics = page.evaluate("""() => {
                const drawer = document.querySelector('#lessons-layer .sheet.drawer');
                const ctrl = document.querySelector('#lesson-controls');
                const list = document.querySelector('#lesson-list');
                const dr = drawer.getBoundingClientRect();
                const cr = ctrl.getBoundingClientRect();
                const lr = list.getBoundingClientRect();
                const cards = Array.from(list.querySelectorAll('.lesson-card'));
                let fullCards = 0;
                let equivCards = 0;
                for (const c of cards) {
                    const r = c.getBoundingClientRect();
                    const ov = Math.min(r.bottom, lr.bottom) - Math.max(r.top, lr.top);
                    if (ov > 0) {
                        equivCards += ov / Math.max(1, r.height);
                        if (ov >= r.height * 0.85) fullCards += 1;
                    }
                }
                const firstCard = cards[0];
                const titleEl = firstCard.querySelector('.lesson-title');
                const bestEl = firstCard.querySelector('.lesson-best');
                const iconEl = firstCard.querySelector('.lesson-icon');
                const tr = titleEl.getBoundingClientRect();
                const br = bestEl.getBoundingClientRect();
                const ir = iconEl.getBoundingClientRect();
                const overlap = (a, b) => !(a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1);
                return {
                    controlsRatio: Number((cr.height / dr.height).toFixed(3)),
                    fullCards,
                    equivCards: Number(equivCards.toFixed(2)),
                    titleWidth: Math.round(tr.width),
                    titleOverlapsBest: overlap(tr, br),
                    titleOverlapsIcon: overlap(tr, ir),
                };
            }""")
            if is_compact:
                assert metrics["controlsRatio"] < 0.35, f"{vp_name}: 筛选区占比仍过高 {metrics}"
                assert metrics["fullCards"] >= 2 and metrics["equivCards"] >= 2.5, (
                    f"{vp_name}: 课卡露出不足 {metrics}"
                )
            assert metrics["titleWidth"] >= 180, f"{vp_name}: 课卡标题宽度仍被过度挤占 {metrics}"
            assert not metrics["titleOverlapsBest"] and not metrics["titleOverlapsIcon"], (
                f"{vp_name}: 课卡标题与图标/星标发生重叠 {metrics}"
            )
            shot(page, shots_dir, f"goal1054_drawer_{vp_name}.png")

            # 展开筛选区检查 L4/L5 中文名与体验课周次连续性
            if is_compact:
                toggle.click()
                wait_eval(
                    page,
                    "() => document.querySelector('[data-testid=\"lesson-filter-toggle\"]').getAttribute('aria-expanded') === 'true'",
                )
                assert page.locator('[data-testid="lesson-filter-panel"]').is_visible()

            diff_texts = page.locator('[data-testid^="filter-diff-"]').all_inner_texts()
            assert "L4 高阶" in diff_texts, f"{vp_name}: 缺少 L4 中文名 {diff_texts}"
            assert "L5 大师" in diff_texts, f"{vp_name}: 缺少 L5 中文名 {diff_texts}"

            # 体验课周次筛选胶囊必须严格连续 1..N，禁止出现第 3 周跳第 11 周
            week_pills = page.locator('[data-testid^="filter-week-"]:not([data-testid="filter-week-all"])')
            wk_count = week_pills.count()
            assert wk_count >= 10, f"{vp_name}: 体验课周次数量异常 {wk_count}"
            week_labels = week_pills.all_inner_texts()
            parsed_nums = []
            for lbl in week_labels:
                m = re.match(r"^第(\d+)周", lbl.strip())
                assert m, f"{vp_name}: 周次胶囊格式异常: {lbl!r}"
                parsed_nums.append(int(m.group(1)))
            assert parsed_nums == list(range(1, wk_count + 1)), (
                f"{vp_name}: 体验课周次不连续: {parsed_nums[:12]}"
            )

            # 点选 L4 高阶筛选，验证课卡难度徽章也展示中文名且支持收起筛选
            page.click('[data-testid="filter-diff-L4"]')
            wait_eval(
                page,
                "() => document.querySelectorAll('#lesson-list .lesson-card').length > 0 && "
                "Array.from(document.querySelectorAll('#lesson-list .lesson-card')).every(c => c.dataset.difficulty === 'L4')",
            )
            first_diff_chip = page.locator('#lesson-list .lesson-card .diff-chip.diff-l4').first.inner_text()
            assert "高阶" in first_diff_chip, f"{vp_name}: 课卡 L4 徽章缺少中文名: {first_diff_chip}"
            # 无论何种视口均支持一键折叠筛选区并显示已选条件摘要
            toggle.click()
            wait_eval(
                page,
                "() => document.querySelector('[data-testid=\"lesson-filter-toggle\"]').getAttribute('aria-expanded') === 'false'",
            )
            assert "L4 高阶" in page.locator('[data-testid="lesson-filter-summary"]').inner_text()
        finally:
            close_page(page)


def test_f2_multi_profile_create_switch_persist_and_safe_delete(browser, server, shots_dir):
    owner = "e2e-goal1054-f2"
    page = open_page(browser, server, 390, 844, owner)
    try:
        goto_ready(page, server["base_url"])
        init_st = get_state(page)
        first_pid = init_st["profileId"]
        assert first_pid is not None

        # 1. 打开家长看板：仅 1 个档案时，唯一档删除按钮禁用
        _solve_and_open_parent(page)
        card = page.locator('[data-testid="parent-profiles-card"]')
        assert card.is_visible(), "家长看板缺少多孩档案管理卡片"
        del_first = page.locator(f'[data-testid="profile-delete-{first_pid}"]')
        assert del_first.is_disabled(), "仅剩唯一档案时删除按钮必须禁用"

        # 2. 新建第二个孩子档案「二宝乐乐」
        page.fill('[data-testid="profile-create-input"]', "二宝乐乐")
        page.click('[data-testid="profile-create-btn"]')
        wait_eval(
            page,
            "() => document.querySelectorAll('[data-testid^=\"profile-row-\"]').length === 2",
            timeout_ms=8000,
        )
        profs = api_fetch(page, "GET", "/api/profiles")["data"]
        second_prof = [p for p in profs if p["id"] != first_pid][0]
        second_pid = second_prof["id"]
        assert second_prof["nickname"] == "二宝乐乐"

        # 3. 切换到「二宝乐乐」并验证头部与家长看板同步更新
        page.click(f'[data-testid="profile-switch-{second_pid}"]')
        wait_eval(
            page,
            f"() => window.__kidsIsland.getState().profileId === {second_pid} && "
            "document.querySelector('#child-name').textContent.includes('二宝乐乐') && "
            f"!!document.querySelector('[data-testid=\"profile-current-{second_pid}\"]')",
            timeout_ms=10000,
        )
        shot(page, shots_dir, "goal1054_parent_profiles_390x844.png")

        # 4. 刷新页面后仍保持「二宝乐乐」（打破 profiles[0] 硬编码）
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"]', timeout=15000)
        st_after_reload = get_state(page)
        assert st_after_reload["profileId"] == second_pid, (
            f"刷新后未保持所选孩子档案: expected={second_pid}, got={st_after_reload}"
        )
        assert st_after_reload["nickname"] == "二宝乐乐"

        # 5. 重新进入家长看板，测试二次确认：先取消（档案保留），再确认删除（自动切回大宝且恢复唯一档保护）
        _solve_and_open_parent(page)
        page.click(f'[data-testid="profile-delete-{second_pid}"]')
        confirm_box = page.locator(f'[data-testid="profile-delete-confirm-{second_pid}"]')
        assert confirm_box.is_visible(), "点击删除后必须展示明确二次确认框"
        page.click(f'[data-testid="profile-delete-cancel-{second_pid}"]')
        assert confirm_box.count() == 0, "点击取消后二次确认框应关闭"
        assert len(api_fetch(page, "GET", "/api/profiles")["data"]) == 2

        # 再次点击删除并确认删除当前活跃档「二宝乐乐」
        page.click(f'[data-testid="profile-delete-{second_pid}"]')
        assert page.locator(f'[data-testid="profile-delete-confirm-{second_pid}"]').is_visible()
        page.click(f'[data-testid="profile-delete-ok-{second_pid}"]')
        wait_eval(
            page,
            f"() => window.__kidsIsland.getState().profileId === {first_pid} && "
            "document.querySelectorAll('[data-testid^=\"profile-row-\"]').length === 1",
            timeout_ms=10000,
        )
        assert len(api_fetch(page, "GET", "/api/profiles")["data"]) == 1
        assert page.locator(f'[data-testid="profile-delete-{first_pid}"]').is_disabled(), (
            "删除至仅剩唯一档后删除按钮必须重新禁用"
        )
    finally:
        close_page(page)
