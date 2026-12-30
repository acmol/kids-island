"""目标 #1053 Playwright 三视口真浏览器 E2E：
覆盖 1024×768（iPad 横屏）、390×844（手机竖屏）、352×626（极窄矮屏）：
1. F3-1 跨课程包错题中文解析（age-4-5/w02-math-count 在默认 island 包下显示「6～10 点数与按数取物」，点击「一键复练」直达原关）；
2. F3-2 学习档案全量中文能力名展示，无 `skill_tag` / `add_within_10` 裸露，支持中文录入与英文 tag 向后兼容展示中文；
3. F3-3 「各领域学习正确率」标题与实际 5 行领域一致；
4. F3-4 全看板 DOM 扫描零工程黑话（「本站数据库」「冷启动」「AI 导演」「skill_tag」「add_within_」「profile.md」「双池硬限额」「细颗粒度」「审计明细」「审计流水」「keep_score」「JS 注入」「ack 校验」「反水局」「四大领域」）；
5. F5-1 顶部 4 分组 Tab（今日概览 / 错题复习 / 成长与课程 / 护眼与设置）切换流畅、热区 ≥ 48px、首屏不再平铺 6–8 屏、研发向大纲覆盖度默认折叠、「护眼与设置」预留 #1054 多孩档案扩展位；
6. F5-2 周日亲子卡 W1~W12 三视口 100% 完整可见、无右缘硬裁切、无横向溢出、热区 ≥ 48px；
7. 反向变异击杀验证（DOM 注入黑话或破坏周日卡防裁切布局，审计函数必须稳定抓红）。
"""
from __future__ import annotations

import re

import pytest

from frontend_tests.conftest import close_page, goto_ready, open_page, shot

FORBIDDEN_UI_PATTERNS = [
    ("w02-math-count", re.compile(r"w02-math-count")),
    ("skill_tag", re.compile(r"skill_tag")),
    ("add_within_", re.compile(r"add_within_\d+")),
    ("mul_div_intro", re.compile(r"mul_div_intro")),
    ("四大领域", re.compile(r"四大领域")),
    ("本站数据库", re.compile(r"本站数据库")),
    ("冷启动", re.compile(r"冷启动")),
    ("AI 导演", re.compile(r"AI\s*导演")),
    ("profile.md", re.compile(r"profile(?:_\d+)?\.md")),
    ("keep_score", re.compile(r"keep_score")),
    ("JS 注入", re.compile(r"JS\s*注入")),
    ("ack 校验", re.compile(r"ack\s*校验")),
    ("双池硬限额", re.compile(r"双池硬限额")),
    ("细颗粒度", re.compile(r"细颗粒度")),
    ("反水局", re.compile(r"反水局")),
    ("审计明细", re.compile(r"审计明细")),
    ("审计流水", re.compile(r"审计流水")),
]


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
            "() => (document.querySelector('[data-testid=\"parent-question\"]')?.textContent || '').includes('×')",
            timeout=6000,
        )
        q = page.locator('[data-testid="parent-question"]').inner_text()
        a, b = [int(x.strip()) for x in q.split("=")[0].split("×")]
        page.fill('[data-testid="parent-answer"]', str(a * b))
        page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])', timeout=8000)
    page.wait_for_selector('[data-testid="parent-tabs"]', timeout=8000)
    page.wait_for_function(
        "() => { const s = document.querySelector('#parent-layer .sheet'); return !s || !s.getAnimations || s.getAnimations().every(a => a.playState !== 'running'); }",
        timeout=5000,
    )


def audit_parent_dom_jargon(page) -> list[str]:
    text = page.evaluate("""() => {
        const sub = document.getElementById('parent-sub')?.textContent || '';
        const body = document.getElementById('parent-body');
        if (!body) return sub;
        // 扫描全部可见与当前 Tab 内文本 + 所有表单 placeholder（含全部 Tab 面板）
        const parts = [sub];
        for (const panel of body.querySelectorAll('.parent-tab-panel, .parent-tabs')) {
            parts.push(panel.textContent || '');
        }
        for (const inp of body.querySelectorAll('input, textarea')) {
            if (inp.placeholder) parts.push(inp.placeholder);
        }
        return parts.join('\\n');
    }""")
    hits = []
    for name, pat in FORBIDDEN_UI_PATTERNS:
        if pat.search(text):
            hits.append(name)
    return hits


def audit_sunday_nav_no_clip(page) -> dict:
    return page.evaluate("""() => {
        const nav = document.querySelector('#parent-body .sunday-nav');
        if (!nav) return {missing: true, clipped: [], overflow: false, small: [], count: 0};
        const nr = nav.getBoundingClientRect();
        const card = nav.closest('.panel-card');
        const cr = card ? card.getBoundingClientRect() : nr;
        const clipped = [];
        const small = [];
        const btns = Array.from(nav.querySelectorAll('.sunday-wk-btn'));
        for (const b of btns) {
            const r = b.getBoundingClientRect();
            if (r.right > nr.right + 1.5 || r.left < nr.left - 1.5 || r.right > cr.right + 1.5) {
                clipped.push({text: b.textContent.trim(), left: Math.round(r.left), right: Math.round(r.right), navRight: Math.round(nr.right)});
            }
            if (r.width < 47.5 || r.height < 47.5) {
                small.push({text: b.textContent.trim(), w: Math.round(r.width), h: Math.round(r.height)});
            }
        }
        return {
            missing: false,
            count: btns.length,
            overflow: nav.scrollWidth > nav.clientWidth + 2,
            scrollWidth: nav.scrollWidth,
            clientWidth: nav.clientWidth,
            clipped,
            small,
        };
    }""")


@pytest.mark.parametrize(
    "vp_tag,width,height",
    [
        ("1024x768", 1024, 768),
        ("390x844", 390, 844),
        ("352x626", 352, 626),
    ],
)
def test_goal1053_parent_dashboard_f3_f5_three_viewports_e2e(browser, server, shots_dir, vp_tag, width, height):
    if server.get("external"):
        pytest.skip("仅在本地真实服务运行三视口闭环 E2E")

    owner = f"e2e-goal1053-{vp_tag}"
    page = open_page(browser, server, width, height, owner=owner)
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" and "404" not in m.text else None)

    try:
        goto_ready(page, server["base_url"])

        # 1. 通过真实接口写入跨包错题（age-4-5/w02-math-count）与学习档案（add_within_10），首页保持默认 island 包
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")
        res = page.evaluate("""async (pid) => {
            const r = await fetch(`/api/profiles/${pid}/lesson-result`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    pack_id: 'age-4-5', lesson_id: 'w02-math-count', domain: 'math', template: 'count_pick',
                    score: 60, stars: 1, duration_sec: 28, hints_used: 1, wrong_count: 2,
                    wrong_details: [{selected: 5, expected: 7, prompt: '数一数有几颗草莓'}]
                })
            });
            return r.status;
        }""", pid)
        assert res == 200

        # 额外上报一条 tainted_by_ai=True 局，真实触发后端写入含历史工程词的 star_ledger.reason，验证展示层彻底净化
        res_tainted = page.evaluate("""async (pid) => {
            const r = await fetch(`/api/profiles/${pid}/lesson-result`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    pack_id: 'age-4-5', lesson_id: 'w01-math-count', domain: 'math', template: 'count_pick',
                    score: 100, stars: 3, duration_sec: 20, hints_used: 0, wrong_count: 0,
                    tainted_by_ai: true, taint_reason: 'js_inject'
                })
            });
            return r.status;
        }""", pid)
        assert res_tainted == 200

        ch = page.evaluate("""async () => (await fetch('/api/parent/challenge', {method:'POST'})).json()""")
        a, b = [int(x.strip()) for x in ch["question"].split("=")[0].split("×")]
        tok = page.evaluate("""async (arg) => {
            const r = await fetch('/api/parent/unlock', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({challenge: arg.ch, answer: arg.ans, set_cookie: true})
            });
            return (await r.json()).parent_token;
        }""", {"ch": ch["challenge"], "ans": a * b})
        mem_status = page.evaluate("""async (arg) => {
            const r = await fetch(`/api/parent/profiles/${arg.pid}/learning-memory/edit?parent_token=${encodeURIComponent(arg.tok)}`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'X-Parent-Token': arg.tok},
                body: JSON.stringify({
                    ops: [{op: 'upsert_skill', domain: 'math', skill_tag: 'add_within_10', status: 'learning', boundary_note: '会用手指算出 8+2'}],
                    summary: 'E2E 写入'
                })
            });
            return r.status;
        }""", {"pid": pid, "tok": tok})
        assert mem_status == 200

        # 刷新页面确保默认处于 island 课程包（模拟真实跨包场景）
        goto_ready(page, server["base_url"])
        _unlock_parent(page)

        # 2. 验证 Tab 栏热区、无水平溢出、首屏高度大幅收紧（相比改前 8.5~14.9 屏）
        tab_check = page.evaluate("""() => {
            const tabs = Array.from(document.querySelectorAll('button[role="tab"][data-testid^="parent-tab-"]'));
            const body = document.getElementById('parent-body');
            const small = [];
            for (const t of tabs) {
                const r = t.getBoundingClientRect();
                if (r.width < 47.5 || r.height < 47.5) small.push({id: t.dataset.testid, w: Math.round(r.width), h: Math.round(r.height)});
            }
            return {
                tabCount: tabs.length,
                small,
                bodySw: body.scrollWidth,
                bodyCw: body.clientWidth,
                screens: +(body.scrollHeight / Math.max(1, body.clientHeight)).toFixed(2),
                covVisibleOnOverview: !!document.querySelector('[data-testid="knowledge-coverage-card"]')?.offsetParent,
            };
        }""")
        assert tab_check["tabCount"] == 4, tab_check
        assert tab_check["small"] == [], f"[{vp_tag}] Tab 按钮热区不足 48px: {tab_check}"
        assert tab_check["bodySw"] <= tab_check["bodyCw"] + 2, f"[{vp_tag}] 概览 Tab 水平溢出: {tab_check}"
        assert tab_check["covVisibleOnOverview"] is False, "研发向大纲覆盖度不应出现在首屏概览"
        assert tab_check["screens"] < 4.5, f"[{vp_tag}] 首屏概览仍过长: {tab_check['screens']} 屏"

        # 3. 核验「各领域学习正确率」标题与 5 行一致 + 零工程黑话扫描
        dom_heading = page.locator('[data-testid="parent-domain-accuracy-card"] h3').inner_text()
        dom_rows = page.locator('[data-testid="parent-domain-accuracy-card"] [data-testid^="domain-"]').count()
        assert dom_rows == 5, f"实际领域行数应为 5，得到 {dom_rows}"
        assert "四大领域" not in dom_heading and "各领域" in dom_heading and "5" in dom_heading, dom_heading
        jargon_hits = audit_parent_dom_jargon(page)
        assert jargon_hits == [], f"[{vp_tag}] 家长看板仍含工程黑话: {jargon_hits}"
        shot(page, shots_dir, f"1053_after_{vp_tag}_tab1_overview.png")

        # 4. 切换到「错题复习」Tab：核验跨包错题显示中文「6～10 点数与按数取物」& 学习档案显示「10 以内加法运算」
        page.click('[data-testid="parent-tab-review"]')
        page.wait_for_selector('[data-testid="wrong-book-card"]:visible', timeout=5000)
        wrong_text = page.locator('[data-testid="wrong-book-card"]').inner_text()
        assert "6～10 点数与按数取物" in wrong_text, f"错题本未解析跨包中文标题: {wrong_text}"
        assert "w02-math-count" not in wrong_text, f"错题本裸露英文 ID: {wrong_text}"
        shot(page, shots_dir, f"1053_after_{vp_tag}_tab2_review_top.png")

        page.click('[data-testid="mem-tab-math"]')
        page.wait_for_selector('[data-testid="mem-skill-add_within_10"]:visible', timeout=5000)
        skill_text = page.locator('[data-testid="mem-skill-add_within_10"]').inner_text()
        assert "10 以内加法" in skill_text and "add_within_10" not in skill_text, f"学习记忆未显示中文能力名或裸露英文: {skill_text}"
        shot(page, shots_dir, f"1053_after_{vp_tag}_tab2_review.png")

        # 验证支持家长直接输入中文知识点并保存
        page.fill('[data-testid="mem-edit-tag"]', "乘除法启蒙")
        page.fill('[data-testid="mem-edit-note"]', "刚接触平均分")
        page.click('[data-testid="mem-edit-save"]')
        page.wait_for_function(
            "() => (document.querySelector('[data-testid=\"parent-memory-content\"]')?.textContent || '').includes('乘除法启蒙')",
            timeout=6000,
        )
        assert audit_parent_dom_jargon(page) == []

        # 5. 切换到「成长与课程」Tab：核验周日卡 W1~W12 无裁切零溢出 & 大纲覆盖度默认折叠
        page.click('[data-testid="parent-tab-growth"]')
        page.wait_for_selector('[data-testid="sunday-tasks-card"]:visible', timeout=5000)
        sun_audit = audit_sunday_nav_no_clip(page)
        assert sun_audit["missing"] is False and sun_audit["count"] == 12, sun_audit
        assert sun_audit["overflow"] is False, f"[{vp_tag}] 周日卡仍有横向溢出: {sun_audit}"
        assert sun_audit["clipped"] == [], f"[{vp_tag}] 周日卡按钮发生裁切: {sun_audit}"
        assert sun_audit["small"] == [], f"[{vp_tag}] 周日卡按钮热区不足 48px: {sun_audit}"

        cov_details = page.locator('[data-testid="coverage-fold-details"]')
        assert cov_details.count() == 1
        assert cov_details.get_attribute("open") is None, "研发向大纲覆盖度必须默认折叠"
        shot(page, shots_dir, f"1053_after_{vp_tag}_tab3_growth.png")

        # 6. 切换到「护眼与设置」Tab：核验 #1054 预留槽位 & 零黑话
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-settings-card"]:visible', timeout=5000)
        assert page.locator('[data-testid="parent-slot-profiles"][data-parent-slot="profiles"]').count() == 1
        settings_text = page.locator('[data-testid="parent-settings-card"]').inner_text()
        assert "冷启动" not in settings_text and "AI 导演" not in settings_text, settings_text
        shot(page, shots_dir, f"1053_after_{vp_tag}_tab4_settings.png")

        # 7. 反向变异击杀（仅在 1024x768 跑一次证明审计函数真实有效）
        if vp_tag == "1024x768":
            page.evaluate("""() => {
                document.getElementById('parent-sub').textContent = '小探险家 · 来自本站数据库 · AI 导演';
            }""")
            mut_hits = audit_parent_dom_jargon(page)
            assert "本站数据库" in mut_hits and "AI 导演" in mut_hits, f"黑话变异未被捕获: {mut_hits}"

            page.click('[data-testid="parent-tab-growth"]')
            page.wait_for_selector('[data-testid="sunday-tasks-card"]:visible', timeout=5000)
            page.evaluate("""() => {
                const nav = document.querySelector('#parent-body .sunday-nav');
                nav.style.display = 'flex';
                nav.style.flexWrap = 'nowrap';
                nav.style.overflowX = 'auto';
                nav.querySelectorAll('.sunday-wk-btn').forEach(b => { b.style.flex = '0 0 110px'; });
            }""")
            mut_sun = audit_sunday_nav_no_clip(page)
            assert mut_sun["overflow"] is True or len(mut_sun["clipped"]) > 0, f"周日卡裁切变异未被捕获: {mut_sun}"

            # 8. 回到「错题复习」Tab 点击一键复练，验证闭环跳转到 w02-math-count
            page.click('[data-testid="parent-tab-review"]')
            page.wait_for_selector('[data-testid="retry-wrong-w02-math-count"]:visible', timeout=5000)
            page.click('[data-testid="retry-wrong-w02-math-count"]')
            page.wait_for_selector('[data-testid="parent-layer"]', state="hidden", timeout=6000)
            page.wait_for_selector('[data-testid="stage-iframe"]', timeout=8000)
            cur = page.evaluate("() => window.__kidsIsland.getState().currentLesson")
            assert cur and cur["id"] == "w02-math-count", f"跨包错题一键复练跳转失败: {cur}"

        assert not page_errors, f"[{vp_tag}] pageerror: {page_errors}"
        assert not console_errors, f"[{vp_tag}] console error: {console_errors}"
    finally:
        close_page(page)
