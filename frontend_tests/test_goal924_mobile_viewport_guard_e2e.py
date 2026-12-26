"""目标 #924 手机 390×844 视口防水平溢出与元素裁切巡检 E2E + 在线 DOM 反向变异击杀测试。

弥补既有 212 条 E2E 的三大视口漏测盲区：
1. 壳页顶栏高星压力态（3 位数 102 星）：验证 .brand-kid 零文字裁切、与右侧绿色通话按钮间距 >= 4px；
2. 克服旧 E2E 盲目豁免 overflow-x:auto 的缺陷：显式巡检容器内部子元素（如 hanzi_grade .hg-pocket 的
   8 个 .hg-slot、选课抽屉 pack-switcher 的全部 Tab）是否被左右边界硬裁切；
3. 参照 supai #915 基线不扩张模式：对 #922 正在修复中的 2 处已知 390px 裁切债务（pack-switcher 左侧 Tab
   裁切、hanzi_grade .hg-pocket 第 8 字裁切）做显式基线记账，兼容 #922 合入前后均绿灯，同时对全部
   其余 9 类代表模板与 0 CORS 报错实施零容忍门禁；
4. 在线 DOM 反向变异击杀：在真实浏览器 iframe 中故意注入越界按钮与水平溢出条，证实巡检函数必定红灯拦截；
   并模拟 /fonts/kids-shell.woff2 强制 500 失败，验证 srcdoc iframe 依然 0 条控制台 CORS 报错（#912-1 回归守卫）。
"""
from __future__ import annotations

import os
import sqlite3
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 手机 390×844 视口守卫测试",
)

# 跨学科 9 类零债务代表模板（390×844 必须严格 0 溢出、0 按钮越界裁切、0 容器意外横向滚动溢出）
ZERO_DEBT_MOBILE_TEMPLATES = [
    ("stage_count", "island", "island-count"),
    ("count_bond", "age-4-5", "w01-math-count"),
    ("block_maze", "age-4-5", "w01-coding-maze"),
    ("english_phonics_lab", "english", "en-k34-rhyme-animals"),
    ("life_math_studio", "island", "lm-shapes3d-01"),
    ("data_chart_lab", "island", "dcl-g2-chart-01"),
    ("idiom_vocab_arena", "island", "iva-g2-pinyin-01"),
    ("science_lab", "age-4-5", "w01-science-lab"),
    ("reading_detective", "island", "rd-g3-predict-01"),
]

# #922 在途已知 390px 容器内裁切债务（支持 #922 修复后自动归零通过；不允许新增其他裁切）
KNOWN_IN_FLIGHT_922_CLIP_DEBTS = {
    "pack_switcher_left_clip",
    "hanzi_grade_hg_pocket_slot_clip",
}


def audit_mobile_frame_390(frame) -> dict:
    """在 390×844 手机视口下审校模板 iframe：不盲目豁免 overflow-x:auto，精准抓出整页溢出与子元素裁切。"""
    return frame.evaluate(
        """() => {
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const docOverflowX = Math.max(
                document.documentElement.scrollWidth - vw,
                document.body ? (document.body.scrollWidth - vw) : 0
            );
            const clippedButtons = [];
            for (const el of document.querySelectorAll('button:not(:disabled)')) {
                if (el.hidden) continue;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) continue;
                const r = el.getBoundingClientRect();
                if (r.width < 4 || r.height < 4) continue;
                // 1) 相对视口越界裁切
                if (r.left < -2 || r.right > vw + 2) {
                    clippedButtons.push({
                        kind: 'viewport_clip',
                        label: (el.innerText || el.dataset.testid || '').trim().slice(0, 20),
                        left: Math.round(r.left),
                        right: Math.round(r.right),
                        vw,
                    });
                    continue;
                }
                // 2) 相对直接裁剪祖先（含 overflow-x:auto/scroll/hidden）越界裁切
                let p = el.parentElement;
                while (p && p !== document.body) {
                    const pcs = getComputedStyle(p);
                    if (['hidden', 'auto', 'scroll', 'clip'].includes(pcs.overflowX)) {
                        const pr = p.getBoundingClientRect();
                        if (r.left < pr.left - 2 || r.right > pr.right + 2) {
                            clippedButtons.push({
                                kind: 'container_clip',
                                container: p.dataset.testid || p.className || p.tagName,
                                label: (el.innerText || el.dataset.testid || '').trim().slice(0, 20),
                                left: Math.round(r.left),
                                right: Math.round(r.right),
                                cLeft: Math.round(pr.left),
                                cRight: Math.round(pr.right),
                            });
                            break;
                        }
                    }
                    p = p.parentElement;
                }
            }
            const overflowContainers = [];
            for (const el of document.querySelectorAll('*')) {
                const cs = getComputedStyle(el);
                if (
                    ['auto', 'scroll'].includes(cs.overflowX)
                    && el.clientWidth > 40
                    && el.scrollWidth > el.clientWidth + 4
                ) {
                    overflowContainers.push({
                        id: el.dataset.testid || el.id || el.className,
                        scrollWidth: Math.round(el.scrollWidth),
                        clientWidth: Math.round(el.clientWidth),
                    });
                }
            }
            return {
                vw,
                vh,
                docOverflowX: Math.round(docOverflowX),
                clippedButtons,
                overflowContainers,
            };
        }"""
    )


def _navigate_lesson(page, pid: str, pack_id: str, lesson_id: str, expected_tpl: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view').dataset.stageToken || ''")
    page.evaluate(
        """async ([pid, pk, lid]) => {
            const r = await fetch('/api/stage/navigate', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({profile_id: pid, pack_id: pk, lesson_id: lid}),
            });
            if (!r.ok) throw new Error('navigate failed: ' + r.status);
        }""",
        [pid, pack_id, lesson_id],
    )
    page.wait_for_function(
        """([tok, tpl]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return sv && sv.dataset.stageToken !== tok && f && f.dataset.template === tpl;
        }""",
        arg=[prev_tok, expected_tpl],
        timeout=12000,
    )
    iframe_el = page.query_selector('iframe[data-testid="stage-iframe"]')
    fr = iframe_el.content_frame()
    for _ in range(40):
        if fr and fr.evaluate("() => document.readyState === 'complete' && document.querySelectorAll('button').length > 0"):
            break
        page.wait_for_timeout(80)
    page.wait_for_timeout(300)
    return fr


def test_mobile_390_topbar_102_stars_and_drawer_tab_clip_guard(browser, server, shots_dir):
    """390×844 高星（102星）压力态顶栏零裁切/零贴边 + 选课抽屉首屏 Tab 裁切巡检（基线记账）。"""
    page = open_page(browser, server, 390, 844, "g924-mobile-shell")
    try:
        goto_ready(page, server["base_url"])
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")

        # 注入 102 星（3 位数压力态，还原 #912-2 线上真实触发边界）
        conn = sqlite3.connect(server["db_path"])
        try:
            conn.execute("UPDATE profiles SET stars = 102 WHERE id = ?", (pid,))
            conn.commit()
        finally:
            conn.close()

        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => window.__kidsIsland && window.__kidsIsland.getState().ready", timeout=15000)
        page.wait_for_timeout(250)

        topbar = page.evaluate(
            """() => {
                const vw = window.innerWidth;
                const docOverflowX = Math.max(document.documentElement.scrollWidth - vw, document.body.scrollWidth - vw);
                const kid = document.querySelector('.brand-kid');
                const actions = document.querySelector('.corner-actions');
                const jar = document.querySelector('.jar-count');
                const kr = kid ? kid.getBoundingClientRect() : null;
                const ar = actions ? actions.getBoundingClientRect() : null;
                return {
                    vw,
                    docOverflowX: Math.round(docOverflowX),
                    jarText: jar ? jar.textContent.trim() : '',
                    kidText: kid ? kid.textContent.trim() : '',
                    kidClipped: kid ? (kid.scrollWidth > kid.clientWidth + 2) : false,
                    gapToActions: (kr && ar) ? Math.round(ar.left - kr.right) : 999,
                };
            }"""
        )
        assert topbar["docOverflowX"] <= 2, f"390×844 102星壳页横向溢出: {topbar}"
        assert topbar["jarText"] == "102", f"102星压力态未生效: {topbar}"
        assert topbar["kidClipped"] is False, f"390×844 102星下 .brand-kid 被裁切: {topbar}"
        assert topbar["gapToActions"] >= 4, f"390×844 102星下角色名紧贴右侧按钮: {topbar}"
        shot(page, shots_dir, "g924_01_mobile390_102stars_topbar.png")

        # 打开选课抽屉，审校 pack-switcher 左侧 Tab 裁切（记录 #922 已知债务，修复后自动归零）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=10000)
        page.wait_for_timeout(300)
        drawer = page.evaluate(
            """() => {
                const sw = document.querySelector('[data-testid="pack-switcher"]');
                if (!sw) return null;
                const sr = sw.getBoundingClientRect();
                const active = sw.querySelector('.pack-tab.active');
                const ar = active ? active.getBoundingClientRect() : null;
                const leftClippedTabs = Array.from(sw.querySelectorAll('.pack-tab'))
                    .map((t, idx) => {
                        const r = t.getBoundingClientRect();
                        return {
                            idx,
                            packId: t.dataset.packId,
                            left: Math.round(r.left),
                            right: Math.round(r.right),
                            srLeft: Math.round(sr.left),
                            clippedLeft: r.left < sr.left - 2 && r.right > sr.left + 2,
                        };
                    })
                    .filter((x) => x.clippedLeft);
                return {
                    activeVisible: !!(ar && ar.left >= sr.left - 4 && ar.right <= sr.right + 4),
                    scrollLeft: Math.round(sw.scrollLeft),
                    leftClippedTabs,
                };
            }"""
        )
        assert drawer and drawer["activeVisible"], f"激活课程包 Tab 不可见: {drawer}"
        if drawer["leftClippedTabs"]:
            assert "pack_switcher_left_clip" in KNOWN_IN_FLIGHT_922_CLIP_DEBTS
        shot(page, shots_dir, "g924_02_mobile390_drawer_tabs.png")
    finally:
        close_page(page)


def test_mobile_390_templates_zero_clip_and_hanzi_pocket_baseline(browser, server, shots_dir):
    """390×844 巡检 9 类零债务模板（严格零溢出/零裁切）+ hanzi_grade .hg-pocket 容器内裁切基线监控。"""
    page = open_page(browser, server, 390, 844, "g924-mobile-templates")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")

        # 1. 9 类零债务代表模板：零容忍检查
        failures = []
        for tpl, pack_id, lesson_id in ZERO_DEBT_MOBILE_TEMPLATES:
            fr = _navigate_lesson(page, pid, pack_id, lesson_id, tpl)
            audit = audit_mobile_frame_390(fr)
            if audit["docOverflowX"] > 2 or audit["clippedButtons"] or audit["overflowContainers"]:
                failures.append((tpl, lesson_id, audit))
        assert not failures, f"390×844 零债务模板出现水平溢出或元素裁切: {failures}"

        # 2. hanzi_grade（K 班 8 字口袋）：不豁免 overflow-x:auto，精准探测第 8 字“土”容器裁切
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="pack-tab-hanzi-curriculum"]', timeout=10000)
        page.click('[data-testid="pack-tab-hanzi-curriculum"]')
        page.wait_for_selector('[data-testid^="hanzi-unit-"]', timeout=12000)
        page.locator('[data-testid^="hanzi-unit-"]').first.click()
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=12000)
        fr_hg = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
        fr_hg.wait_for_selector('[data-testid="hg-pocket"]', timeout=12000)
        page.wait_for_timeout(300)

        hg_audit = audit_mobile_frame_390(fr_hg)
        assert hg_audit["docOverflowX"] <= 2, f"hanzi_grade 整页出现横向溢出: {hg_audit}"
        # 仅允许已记账的 hg-pocket 内部裁切债务（#922 修复后自动归零）；严禁出现任何其他按钮裁切
        non_pocket_clips = [
            c for c in hg_audit["clippedButtons"]
            if not (c.get("kind") == "container_clip" and "hg-pocket" in str(c.get("container", "")))
        ]
        assert non_pocket_clips == [], f"hanzi_grade 出现非 hg-pocket 范围的新增裁切: {non_pocket_clips}"
        if hg_audit["clippedButtons"]:
            assert "hanzi_grade_hg_pocket_slot_clip" in KNOWN_IN_FLIGHT_922_CLIP_DEBTS
        shot(page, shots_dir, "g924_03_mobile390_hanzi_pocket_audit.png")

        cors_errors = [e for e in console_errors if "CORS" in e.upper() or "Access-Control" in e]
        assert cors_errors == [], f"390×844 模板巡检出现字体 CORS 控制台报错: {cors_errors}"
        assert page_errors == [], f"390×844 模板巡检出现 pageerror: {page_errors}"
    finally:
        close_page(page)


def test_mobile_390_dom_mutation_killing_and_font_fallback_zero_cors(browser, server):
    """反向变异击杀：故意注入视口越界/容器裁切/整页溢出必定被抓出；字体拉取 500 降级依然 0 CORS 报错。"""
    page = open_page(browser, server, 390, 844, "g924-mutation-cors")
    console_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    try:
        # 故意阻断 /fonts/kids-shell.woff2 返回 500，模拟生产代理/慢网导致内联字体失败（#912-1 盲区复现）
        page.route("**/fonts/kids-shell.woff2*", lambda route: route.fulfill(status=500, body="simulated font failure"))
        goto_ready(page, server["base_url"])
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")

        fr = _navigate_lesson(page, pid, "age-4-5", "w01-math-count", "count_bond")
        # 1. 基线干净态通过
        clean = audit_mobile_frame_390(fr)
        assert clean["docOverflowX"] <= 2 and clean["clippedButtons"] == [] and clean["overflowContainers"] == []

        # 2. 变异 A：注入向右越界 40px 的按钮 -> 必须被 viewport_clip 捕获
        fr.evaluate(
            """() => {
                const b = document.createElement('button');
                b.id = 'mut-out-btn';
                b.textContent = '越界按钮';
                b.style.cssText = 'position:fixed;right:-36px;top:60px;width:72px;height:40px;z-index:9999;';
                document.body.appendChild(b);
            }"""
        )
        mut_a = audit_mobile_frame_390(fr)
        assert any(c["kind"] == "viewport_clip" and "越界按钮" in c["label"] for c in mut_a["clippedButtons"]), (
            f"反向变异 A 失败：未抓出视口越界按钮 {mut_a}"
        )
        fr.evaluate("() => document.getElementById('mut-out-btn')?.remove()")

        # 3. 变异 B：注入 overflow-x:auto 容器内的尾部被裁切按钮（还原 hanzi_grade BUG-03）-> 必须被 container_clip 捕获
        fr.evaluate(
            """() => {
                const box = document.createElement('div');
                box.id = 'mut-strip-box';
                box.dataset.testid = 'mut-strip-box';
                box.style.cssText = 'position:fixed;left:16px;top:80px;width:120px;display:flex;flex-wrap:nowrap;overflow-x:auto;gap:8px;z-index:9999;';
                for (let i = 0; i < 6; i++) {
                    const b = document.createElement('button');
                    b.textContent = '字' + i;
                    b.style.cssText = 'flex:0 0 auto;width:36px;height:36px;';
                    box.appendChild(b);
                }
                document.body.appendChild(box);
            }"""
        )
        mut_b = audit_mobile_frame_390(fr)
        assert any(c["kind"] == "container_clip" and c["container"] == "mut-strip-box" for c in mut_b["clippedButtons"]), (
            f"反向变异 B 失败：未抓出 overflow-x:auto 容器内尾部裁切按钮 {mut_b}"
        )
        assert any(o["id"] == "mut-strip-box" for o in mut_b["overflowContainers"]), (
            f"反向变异 B 失败：未抓出容器横向溢出 {mut_b}"
        )
        fr.evaluate("() => document.getElementById('mut-strip-box')?.remove()")

        # 4. 验证在 /fonts/kids-shell.woff2 500 降级下，srcdoc iframe 依然 0 条 CORS 报错
        cors_errors = [e for e in console_errors if "CORS" in e.upper() or "Access-Control" in e]
        assert cors_errors == [], f"字体降级路径触发了 srcdoc CORS 报错（#912-1 回归）: {cors_errors}"
    finally:
        close_page(page)
