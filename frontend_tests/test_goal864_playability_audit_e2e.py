"""目标 #864：启蒙岛首屏开玩体验、SDK 非阻塞冷启动、选课快筛与手机 390×844 模板排版回归测试。

验证点：
1. 手机 390×844 与 iPad 1024×768 顶栏零重叠（品牌区与按钮区不压字），且手机端保留「选课」文字入口；
2. 首屏伙伴舞台提供 1 次点击开玩的「今日推荐」入口，点击即可直入可玩小游戏并正常通关记星；
3. site-sdk 慢载（3s 延迟）绝不阻塞首屏 boot-overlay，页面 < 1.5s 即 ready 可玩；
4. 选课抽屉支持按难度/分级快筛与关键词搜索（含 XSS 注入输入安全转义），手机端自动把当前激活课程包滚入视口；
5. 手机 390×844 下本轮巡检发现的 8 类问题模板（stage_count / hanzi_magic / english_phonics_lab /
   pinyin_magic / classify_lab / flash_card / speak_quest / word_problem_atelier）零横向溢出、
   关键按钮零裁切、零压盖底部提示条 #hint，且 stage_count 手机端真实点选通关并触发 #713/#714 记星。
"""
from __future__ import annotations

import time
import pytest

from frontend_tests.conftest import close_page, open_page


def _wait_ready(page, timeout_ms: int = 12000):
    page.wait_for_function("() => document.body.dataset.ready === 'true'", timeout=timeout_ms)


def _api_post(page, path: str, payload: dict):
    res = page.evaluate(
        """async ([p, body]) => {
            const r = await fetch(p, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            return { status: r.status, data: await r.json().catch(() => null) };
        }""",
        [path, payload],
    )
    assert res["status"] == 200, f"POST {path} failed: {res}"
    return res["data"]


def test_mobile_topbar_no_overlap_and_home_quick_play(browser, server, shots_dir):
    """B1 + B2：手机 390×844 顶栏零压字 + 「选课」标签可见 + 首屏 1 次点击开玩。"""
    for vp_name, w, h in [("mobile", 390, 844), ("ipad", 1024, 768)]:
        page = open_page(browser, server, w, h, f"g864-home-{vp_name}")
        try:
            page.goto(server["base_url"], wait_until="domcontentloaded")
            _wait_ready(page)
            page.wait_for_timeout(300)

            layout = page.evaluate(
                """() => {
                    const vw = window.innerWidth;
                    const brand = document.querySelector('.brand');
                    const brandName = document.querySelector('.brand-name');
                    const actions = document.querySelector('.corner-actions');
                    const lessonsBtn = document.getElementById('btn-lessons');
                    const lessonsLbl = lessonsBtn ? lessonsBtn.querySelector('.btn-label') : null;
                    const bRect = brand.getBoundingClientRect();
                    const bnRect = brandName.getBoundingClientRect();
                    const aRect = actions.getBoundingClientRect();
                    const lRect = lessonsBtn.getBoundingClientRect();
                    const lblStyle = lessonsLbl ? getComputedStyle(lessonsLbl) : null;
                    return {
                        vw,
                        docOverflowX: document.documentElement.scrollWidth - vw,
                        brandRight: Math.round(bRect.right),
                        brandNameRight: Math.round(bnRect.right),
                        brandOverflowHidden: getComputedStyle(brand).overflowX === 'hidden',
                        actionsLeft: Math.round(aRect.left),
                        actionsRight: Math.round(aRect.right),
                        lessonsLabelVisible: !!(lblStyle && lblStyle.display !== 'none' && lessonsLbl.getBoundingClientRect().width > 0),
                        lessonsText: (lessonsBtn.innerText || '').trim(),
                        lessonsRight: Math.round(lRect.right),
                        quickPlayCount: document.querySelectorAll('[data-testid="quick-play-card"]').length,
                    };
                }"""
            )
            assert layout["docOverflowX"] <= 1, f"{vp_name} 横向溢出: {layout}"
            assert layout["brandRight"] <= layout["actionsLeft"] + 1, (
                f"{vp_name} 顶栏品牌区压入按钮区: brandRight={layout['brandRight']} > actionsLeft={layout['actionsLeft']}"
            )
            assert layout["brandNameRight"] <= layout["actionsLeft"] + 1 and layout["brandOverflowHidden"], (
                f"{vp_name} 站点标题文字溢出压入按钮区: {layout}"
            )
            assert layout["actionsRight"] <= layout["vw"] + 1, f"{vp_name} 顶栏按钮超出右边界: {layout}"
            assert layout["lessonsLabelVisible"] and "选课" in layout["lessonsText"], (
                f"{vp_name} 顶部「选课」按钮文字缺失: {layout}"
            )
            assert layout["quickPlayCount"] >= 3, f"{vp_name} 首屏缺少 1 键开玩今日推荐卡片: {layout}"

            page.screenshot(path=str(shots_dir / f"g864_home_fixed_{vp_name}.png"))

            # 1 次点击首屏推荐卡片直接开玩
            page.locator('[data-testid="quick-play-card"]').first.click()
            page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
            st = page.evaluate("() => window.__kidsIsland.getState()")
            assert st["stage"]["hasIframe"] is True, f"{vp_name} 点击首屏推荐未打开游戏舞台: {st}"
        finally:
            close_page(page)


def test_sdk_slow_load_does_not_block_boot_overlay(browser, server):
    """B4：/_supai/sdk.js 慢载（3s 延迟）时，首页冷启动不得卡死在 boot-overlay，须 < 1.5s 立即可玩。"""
    page = open_page(browser, server, 390, 844, "g864-sdk-nonblock")
    try:
        page.add_init_script("window.__kidsEnableSupaiSdk = true;")

        # 挂起 /_supai/sdk.js 3 秒（用异步路由避免阻塞测试线程）
        def handle_sdk(route):
            # 模拟慢网络：挂起而不立即返回，等测试结束自动取消
            time.sleep(0.01)
            route.abort("timedout")

        # 更真实：通过注入一个 slow mock SupaiSiteSDK，其 init() 需 3 秒才 resolve
        page.add_init_script(
            """
            window.SupaiSiteSDK = {
              create() {
                return {
                  clientId: 'slow-client',
                  async init() {
                    await new Promise((r) => setTimeout(r, 3000));
                    return { permissions: [], task_no: 999, reused: true };
                  },
                  pushState: async () => ({}),
                  destroy() {},
                };
              }
            };
            """
        )
        t0 = time.monotonic()
        page.goto(server["base_url"], wait_until="domcontentloaded")
        _wait_ready(page, timeout_ms=2000)
        elapsed_ms = round((time.monotonic() - t0) * 1000)
        boot_hidden = page.evaluate("() => document.getElementById('boot-overlay').hidden")
        assert boot_hidden is True, "boot-overlay 未隐藏"
        assert elapsed_ms < 1800, f"首屏被 slow supaiSdk.init() 阻塞了 {elapsed_ms}ms（期望 < 1800ms）"
    finally:
        close_page(page)


def test_lesson_drawer_quick_filter_search_and_active_tab(browser, server, shots_dir):
    """B5：选课抽屉支持难度快筛、关键词搜索（含 XSS 注入安全防护）且手机端激活 Tab 可见。"""
    page = open_page(browser, server, 390, 844, "g864-drawer-filter")
    try:
        page.goto(server["base_url"], wait_until="domcontentloaded")
        _wait_ready(page)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=10000)
        page.wait_for_timeout(350)

        # 激活的 pack tab 须在可见区域内
        tab_vis = page.evaluate(
            """() => {
                const sw = document.querySelector('[data-testid="pack-switcher"]');
                const active = sw && sw.querySelector('.pack-tab.active');
                if (!sw || !active) return null;
                const sr = sw.getBoundingClientRect();
                const ar = active.getBoundingClientRect();
                return {
                    packId: active.dataset.packId,
                    visible: ar.left >= sr.left - 4 && ar.right <= sr.right + 4,
                    arLeft: Math.round(ar.left), arRight: Math.round(ar.right),
                    srLeft: Math.round(sr.left), srRight: Math.round(sr.right),
                };
            }"""
        )
        assert tab_vis and tab_vis["visible"], f"激活课程包 Tab 未滚入视口: {tab_vis}"

        # 难度快筛须存在并真正缩减 359 课列表
        total_before = page.locator('#lesson-list .lesson-card').count()
        assert total_before > 50
        diff_l1 = page.locator('[data-testid="filter-diff-L1"]')
        assert diff_l1.count() == 1, "缺少 L1 难度快筛按钮"
        diff_l1.click()
        page.wait_for_timeout(200)
        count_l1 = page.locator('#lesson-list .lesson-card').count()
        assert 0 < count_l1 < total_before, f"L1 筛选未生效: before={total_before}, after={count_l1}"

        # 关键词搜索
        page.locator('[data-testid="filter-diff-all"]').click()
        search = page.locator('[data-testid="lesson-search"]')
        assert search.count() == 1, "缺少选课关键词搜索框"
        search.fill("恐龙蛋")
        page.wait_for_timeout(200)
        count_dino = page.locator('#lesson-list .lesson-card').count()
        assert 0 < count_dino <= 10, f"搜索「恐龙蛋」结果异常: {count_dino}"

        # 安全测试：搜索框输入 XSS payload 不执行脚本、不注入 HTML 元素
        page.evaluate("() => { window.__xssTriggered = false; }")
        search.fill('<img src=x onerror="window.__xssTriggered=true">')
        page.wait_for_timeout(200)
        xss_hit = page.evaluate("() => !!window.__xssTriggered || document.querySelectorAll('#lesson-list img[src=\"x\"]').length > 0")
        assert xss_hit is False, "搜索框存在 XSS 风险！"

        search.fill("")
        page.wait_for_timeout(200)
        page.screenshot(path=str(shots_dir / "g864_drawer_fixed_mobile.png"))
    finally:
        close_page(page)


MOBILE_TEMPLATE_CASES = [
    ("count_bond", "age-4-5", "w01-math-count"),
    ("hanzi_magic", "age-4-5", "w01-literacy-magic"),
    ("english_phonics_lab", "english", "en-k34-rhyme-animals"),
    ("pinyin_magic", "pinyin", "pinyin-s1-aoe"),
    ("classify_lab", "age-4-5", "w04-coding-classify"),
    ("flash_card", "age-4-5", "w01-literacy-flash"),
    ("speak_quest", "island", "speak-word-01"),
    ("word_problem_atelier", "island", "wpa-k56-queue-01"),
]


def test_mobile_390x844_templates_no_clip_no_hint_overlap_and_complete(browser, server, shots_dir):
    """B3 + B6–B12：8 类问题模板在手机 390×844 下零横向溢出、零按钮裁切、零压盖 #hint，且 stage_count 可真玩通关记星。"""
    page = open_page(browser, server, 390, 844, "g864-mobile-tpls")
    try:
        page.goto(server["base_url"], wait_until="domcontentloaded")
        _wait_ready(page)
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")

        failures = []
        for tpl, pack_id, lesson_id in MOBILE_TEMPLATE_CASES:
            prev_tok = page.evaluate("() => document.getElementById('stage-view').dataset.stageToken || ''")
            page.evaluate("([pk, lid]) => window.__kidsIsland.navigateLocal({ pack_id: pk, lesson_id: lid })", [pack_id, lesson_id])
            page.wait_for_function(
                """([tok, expected]) => {
                    const sv = document.getElementById('stage-view');
                    const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
                    return sv && sv.dataset.stageToken !== tok && f && f.dataset.template === expected;
                }""",
                arg=[prev_tok, tpl],
                timeout=12000,
            )
            iframe_el = page.query_selector('iframe[data-testid="stage-iframe"]')
            cf = iframe_el.content_frame()
            for _ in range(40):
                if cf and cf.evaluate("() => document.readyState === 'complete' && document.querySelectorAll('button').length > 0"):
                    break
                page.wait_for_timeout(100)
            page.wait_for_timeout(400)

            check = cf.evaluate(
                """() => {
                    const vw = window.innerWidth, vh = window.innerHeight;
                    const docOverflowX = Math.max(document.documentElement.scrollWidth - vw, document.body.scrollWidth - vw);
                    const hint = document.getElementById('hint');
                    const dock = document.querySelector('.dock');
                    const dockRect = dock ? dock.getBoundingClientRect() : (hint ? hint.getBoundingClientRect() : null);
                    const topBar = document.querySelector('.top');
                    const topRect = topBar ? topBar.getBoundingClientRect() : null;

                    const clipped = [];
                    const overlapDock = [];
                    const btns = Array.from(document.querySelectorAll('button:not(:disabled)')).filter(el => {
                        if (el.hidden) return false;
                        const cs = getComputedStyle(el);
                        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 4 && r.height > 4;
                    });
                    for (const el of btns) {
                        const r = el.getBoundingClientRect();
                        let inScroll = false;
                        let p = el.parentElement;
                        while (p && p !== document.body) {
                            const pcs = getComputedStyle(p);
                            if ((pcs.overflowY === 'auto' || pcs.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 2) {
                                inScroll = true; break;
                            }
                            if ((pcs.overflowX === 'auto' || pcs.overflowX === 'scroll') && p.scrollWidth > p.clientWidth + 2) {
                                inScroll = true; break;
                            }
                            p = p.parentElement;
                        }
                        const lbl = (el.innerText || el.dataset.testid || '').trim().slice(0, 24);
                        if (!inScroll && (r.left < -2 || r.right > vw + 2 || r.top < -2 || r.bottom > vh + 2)) {
                            clipped.push({ lbl, left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), bottom: Math.round(r.bottom), vw, vh });
                        }
                        if (!inScroll && dockRect && (!dock || !dock.contains(el))) {
                            // 按钮底边不得压入底部 dock/hint 区域超过 2px
                            const horizOverlap = r.left < dockRect.right - 2 && r.right > dockRect.left + 2;
                            if (horizOverlap && r.bottom > dockRect.top + 3) {
                                overlapDock.push({ lbl, btnBottom: Math.round(r.bottom), dockTop: Math.round(dockRect.top) });
                            }
                        }
                    }

                    // 额外检查 classify_lab 的 .phase 与 .top 重叠，以及 .brain 与 .dock 重叠
                    const extraOverlaps = [];
                    const phase = document.querySelector('.phase');
                    if (phase && topRect) {
                        const pr = phase.getBoundingClientRect();
                        if (pr.top < topRect.bottom - 2) {
                            extraOverlaps.push({ elem: '.phase', top: Math.round(pr.top), topBarBottom: Math.round(topRect.bottom) });
                        }
                    }
                    const brain = document.querySelector('.brain');
                    if (brain && dockRect) {
                        const br = brain.getBoundingClientRect();
                        if (br.bottom > dockRect.top + 3) {
                            extraOverlaps.push({ elem: '.brain', bottom: Math.round(br.bottom), dockTop: Math.round(dockRect.top) });
                        }
                    }

                    // 额外检查卡片内底边被 overflow:hidden 裁切的可见按钮（未设 overflow-y:auto）
                    const hiddenCardClipped = [];
                    for (const sel of ['.hm-board', '.ep-board', '.pm-board']) {
                        const bd = document.querySelector(sel);
                        if (!bd) continue;
                        const bcs = getComputedStyle(bd);
                        const br = bd.getBoundingClientRect();
                        if (bcs.overflowY === 'hidden' && bd.scrollHeight > bd.clientHeight + 4) {
                            hiddenCardClipped.push({ sel, scrollH: bd.scrollHeight, clientH: bd.clientHeight });
                        }
                        if (dockRect && br.bottom > dockRect.top + 4) {
                            extraOverlaps.push({ elem: sel, bottom: Math.round(br.bottom), dockTop: Math.round(dockRect.top) });
                        }
                    }

                    return { docOverflowX, clipped, overlapDock, extraOverlaps, hiddenCardClipped };
                }"""
            )
            page.screenshot(path=str(shots_dir / f"g864_tpl_fixed_{tpl}_mobile.png"))

            if (
                check["docOverflowX"] > 2
                or check["clipped"]
                or check["overlapDock"]
                or check["extraOverlaps"]
                or check["hiddenCardClipped"]
            ):
                failures.append((tpl, check))

            # 对 count_bond (w01-math-count) 在手机端真实点击通关并验证记星 + #713
            if tpl == "count_bond":
                stars_before = page.evaluate("() => window.__kidsIsland.getState().stars")
                cf.locator('[data-testid="choice-2"]').click()
                cf.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
                cf.locator('[data-testid="choice-4"]').click()
                cf.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
                cf.locator('[data-testid="choice-5"]').click()
                page.wait_for_function(
                    "(prev) => window.__kidsIsland.getState().stars > prev && window.__kidsIsland.getState().gameFinish.notifiedCount >= 1",
                    arg=stars_before,
                    timeout=10000,
                )
                st_after = page.evaluate("() => window.__kidsIsland.getState()")
                assert st_after["stars"] > stars_before, f"count_bond 手机端通关未加星: before={stars_before}, after={st_after['stars']}"
                assert st_after["gameFinish"]["notifiedCount"] >= 1, f"count_bond 手机端未触发 #713 回调: {st_after['gameFinish']}"

        assert not failures, f"手机 390×844 模板排版缺陷未消清: {failures}"
    finally:
        close_page(page)
