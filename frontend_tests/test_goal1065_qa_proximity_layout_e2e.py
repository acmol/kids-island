"""目标 #1065 Playwright 真浏览器 E2E 回归测试：
science_lab（body-g3-life-02 等）及 4 个同类两步式实验模板（data_chart_lab / geometry_sandbox /
math_lab_g35 / word_problem_atelier）的问题-答案紧邻同框布局、三视口零溢出零遮挡、交互闭环与 XSS 安全验证。

严格遵守 #1018 V25 E2E 等待治理规范：0 处 wait_for_timeout / time.sleep，全量采用确定性状态等待。
"""
from __future__ import annotations

import os
import pytest

from conftest import active_frame, close_page, goto_ready, open_page, push_command, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1065 本地真实 uvicorn + SQLite + Chromium 回归测试",
)

THREE_VIEWPORTS = [
    ("ipad_1024x768", 1024, 768),
    ("mobile_390x844", 390, 844),
    ("webview_352x626", 352, 626),
]

SCIENCE_LAB_CASES = [
    ("body-g3-life-02", "island"),
    ("phys-g4-circuit-01", "island"),
    ("astro-g3-moon-01", "island"),
]

SIBLING_CASES = [
    (
        "data_chart_lab",
        "island",
        "dcl-g2-chart-01",
        '[data-testid="dcl-prompt"]',
        '[data-testid="dcl-arena"]',
        '[data-testid="dcl-answer-box"]',
        '[data-testid="dcl-choices"]',
    ),
    (
        "geometry_sandbox",
        "island",
        "geo-g3-area-01",
        '[data-testid="geo-prompt"]',
        '[data-testid="geo-arena"]',
        '[data-testid="geo-answer-box"]',
        '[data-testid="geo-choices"]',
    ),
    (
        "math_lab_g35",
        "island",
        "mlg-g3-frac-01",
        ".mlg-prompt",
        '[data-testid="mlg-arena"]',
        '[data-testid="mlg-answer-box"]',
        '[data-testid="mlg-choices"]',
    ),
    (
        "word_problem_atelier",
        "island",
        "wpa-k56-queue-01",
        ".wpa-prompt",
        '[data-testid="wpa-arena"]',
        '[data-testid="wpa-answer-box"]',
        '[data-testid="wpa-choices"]',
    ),
]


def _stub_no_sdk(page) -> None:
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    page.route(
        "**/_supai/sdk.js*",
        lambda r: r.fulfill(status=200, content_type="application/javascript", body=""),
    )


def _nav_template(page, pack_id: str, lesson_id: str, expected_tpl: str, ready_selector: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    res = page.evaluate(
        "async ([pk, lid]) => await window.__kidsIsland.navigateLocal({pack_id: pk, lesson_id: lid})",
        [pack_id, lesson_id],
    )
    assert res and res.get("ok"), f"navigateLocal 失败: {pack_id}/{lesson_id} -> {res}"
    page.wait_for_function(
        """([tok, tpl]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return !!(sv && sv.dataset.stageToken !== tok && f && f.dataset.template === tpl);
        }""",
        arg=[prev_tok, expected_tpl],
        timeout=15000,
    )
    fr = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
    assert fr is not None
    fr.wait_for_selector(ready_selector, timeout=12000)
    return fr


def _check_outer_shell(page) -> dict:
    return page.evaluate(
        """() => {
            const f = document.querySelector('iframe[data-testid="stage-iframe"]');
            const rail = document.querySelector('#subtitle-rail');
            const fr = f ? f.getBoundingClientRect() : null;
            const rr = rail ? rail.getBoundingClientRect() : null;
            return {
                outerOverflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                overlapRail: (fr && rr) ? Math.max(0, fr.bottom - rr.top) : 0,
            };
        }"""
    )


@pytest.mark.parametrize("vp_name,width,height", THREE_VIEWPORTS)
def test_goal1065_science_lab_qa_proximity_and_layout(browser, server, shots_dir, vp_name, width, height):
    """science_lab（body-g3-life-02 等三代表关）在三视口下问题与答案同卡紧邻、不被实验舞台隔断、零溢出零遮挡。"""
    page = open_page(browser, server, width, height, f"g1065-sci-{vp_name}")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        for lesson_id, pack_id in SCIENCE_LAB_CASES:
            fr = _nav_template(page, pack_id, lesson_id, "science_lab", '[data-testid="phys-quiz"]')
            outer = _check_outer_shell(page)
            assert outer["outerOverflowX"] <= 2, f"{lesson_id} {vp_name} 外壳横向溢出: {outer}"
            assert outer["overlapRail"] <= 2, f"{lesson_id} {vp_name} 压盖底部字幕轨: {outer}"

            geo = fr.evaluate(
                """() => {
                    const r = (sel) => {
                        const el = document.querySelector(sel);
                        if (!el) return null;
                        const b = el.getBoundingClientRect();
                        const cs = getComputedStyle(el);
                        return {
                            x: Math.round(b.x), y: Math.round(b.y),
                            w: Math.round(b.width), h: Math.round(b.height),
                            bottom: Math.round(b.bottom), right: Math.round(b.right),
                            fontPx: parseFloat(cs.fontSize) || 0,
                        };
                    };
                    const promptEl = document.querySelector('[data-testid="phys-prompt"]');
                    const quizEl = document.querySelector('[data-testid="phys-quiz"]');
                    const qaCard = document.querySelector('[data-testid="phys-qa-card"]');
                    const prompt = r('[data-testid="phys-prompt"]');
                    const stage = r('[data-testid="phys-stage"]');
                    const panel = r('[data-testid="phys-panel"]');
                    const quiz = r('[data-testid="phys-quiz"]');
                    const choice0 = r('[data-testid="phys-choice-0"]');
                    const vw = window.innerWidth;
                    const innerOverflowX = Math.max(
                        document.documentElement.scrollWidth - vw,
                        document.body ? (document.body.scrollWidth - vw) : 0
                    );
                    const stageEl = document.querySelector('[data-testid="phys-stage"]');
                    const stageClipY = stageEl ? Math.max(0, stageEl.scrollHeight - stageEl.clientHeight) : 0;
                    return {
                        vw, vh: window.innerHeight,
                        innerOverflowX: Math.round(innerOverflowX),
                        stageClipY: Math.round(stageClipY),
                        hasQaCard: !!qaCard,
                        sameQaCard: !!(qaCard && promptEl && quizEl && qaCard.contains(promptEl) && qaCard.contains(quizEl)),
                        prompt, stage, panel, quiz, choice0,
                        gapPromptToQuizY: (prompt && quiz) ? (quiz.y - prompt.bottom) : 9999,
                        gapPromptToChoice0Y: (prompt && choice0) ? (choice0.y - prompt.bottom) : 9999,
                        stageBetweenPromptAndQuiz: !!(
                            prompt && stage && quiz &&
                            stage.y >= prompt.bottom - 4 && quiz.y >= stage.bottom - 4
                        ),
                    };
                }"""
            )
            assert geo["innerOverflowX"] <= 2, f"{lesson_id} {vp_name} 模板横向溢出: {geo}"
            assert geo["hasQaCard"] and geo["sameQaCard"], (
                f"{lesson_id} {vp_name} 问题与答案未放在同一问答卡片 phys-qa-card 内: {geo}"
            )
            assert not geo["stageBetweenPromptAndQuiz"], (
                f"{lesson_id} {vp_name} 实验舞台仍横插在问题与答案之间: {geo}"
            )
            assert -2 <= geo["gapPromptToQuizY"] <= 28, (
                f"{lesson_id} {vp_name} 问题底边到答题区顶边间距过大 ({geo['gapPromptToQuizY']}px > 28px): {geo}"
            )
            assert 0 <= geo["gapPromptToChoice0Y"] <= 72, (
                f"{lesson_id} {vp_name} 问题底边到首选项间距过大 ({geo['gapPromptToChoice0Y']}px > 72px): {geo}"
            )
            assert geo["prompt"]["fontPx"] >= 14.0, f"{lesson_id} {vp_name} 题干字号过小: {geo['prompt']}"
            assert geo["choice0"]["fontPx"] >= 13.0, f"{lesson_id} {vp_name} 选项字号过小: {geo['choice0']}"
            assert geo["stageClipY"] <= 2, f"{lesson_id} {vp_name} 实验舞台存在纵向裁切: {geo['stageClipY']}"
            if width >= 900:
                assert geo["stage"]["right"] <= geo["panel"]["x"] + 8, (
                    f"{lesson_id} {vp_name} 横屏未保持左舞台右问答左右分区: stage={geo['stage']} panel={geo['panel']}"
                )
            if lesson_id == "body-g3-life-02":
                shot(page, shots_dir, f"g1065_after_{lesson_id}_{vp_name}.png")
    finally:
        close_page(page)


def test_goal1065_body_lifecycle_interactive_flow_and_xss(browser, server, shots_dir):
    """body-g3-life-02 点亮圆盘 -> 问答卡解锁 -> 选正确答案推进第 2 轮，以及问答卡内 XSS 纯文本转义安全验证。"""
    page = open_page(browser, server, 390, 844, "g1065-life-flow")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])
        fr = _nav_template(page, "island", "body-g3-life-02", "science_lab", '[data-testid="phys-qa-card"]')

        # 初始状态：问答卡未解锁
        assert fr.locator('[data-testid="phys-choice-0"]').is_disabled()

        # 按顺序点亮蝗虫生命周期：卵 -> 若虫 -> 成虫
        for st in ("egg", "nymph", "adult"):
            btn = fr.locator(f'[data-testid="life-stage-{st}"]')
            btn.wait_for(state="visible", timeout=8000)
            btn.click()

        # 问答卡自动解锁高亮，且与问题紧邻
        fr.wait_for_function(
            "() => !document.querySelector('[data-testid=\"phys-choice-0\"]')?.disabled",
            timeout=8000,
        )
        assert fr.locator('[data-testid="phys-qa-card"].unlocked').count() == 1
        shot(page, shots_dir, "g1065_after_body-g3-life-02_unlocked_390x844.png")

        # 点击正确答案，验证推进到第 2 轮（青蛙）
        fr.locator('[data-testid="phys-choice-1"]').click()
        fr.wait_for_function(
            "() => (document.querySelector('[data-testid=\"phys-round-chip\"]')?.textContent || '').includes('2/3')",
            timeout=10000,
        )

        # 安全边界：问答卡内渲染恶意 XSS 题干纯文本不执行不注入节点
        xss_prompt = '<img src=x onerror="window.__xss1065=1">蝗虫测试安全题干'
        prev_tok_xss = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
        resp = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "science_lab",
                "args": {
                    "lab": "body_lifecycle_lab",
                    "title": "安全检验",
                    "rounds": [
                        {
                            "subtype": "animal_lifecycle",
                            "animal": "locust",
                            "expected_stages": ["egg", "nymph", "adult"],
                            "prompt": xss_prompt,
                            "answer": "答案A",
                            "choices": ["答案A", "答案B"],
                            "explanation": "安全解释",
                        }
                    ],
                },
            },
        )
        assert resp["status"] == 200, f"push_command 失败: {resp}"
        page.wait_for_function(
            """(prevTok) => {
                const sv = document.getElementById('stage-view');
                return !!(sv && sv.dataset.stageToken !== prevTok);
            }""",
            arg=prev_tok_xss,
            timeout=12000,
        )
        fr_xss = active_frame(page, '[data-testid="phys-prompt"]')
        fr_xss.wait_for_function(
            "() => (document.querySelector('[data-testid=\"phys-prompt\"]')?.textContent || '').includes('蝗虫测试安全题干')",
            timeout=10000,
        )
        xss_res = fr_xss.evaluate(
            """() => {
                const p = document.querySelector('[data-testid="phys-prompt"]');
                return {
                    fired: window.__xss1065 || 0,
                    badTags: p ? p.querySelectorAll('img,script,svg').length : -1,
                    text: p ? p.textContent : '',
                };
            }"""
        )
        assert xss_res["fired"] == 0
        assert xss_res["badTags"] == 0
        assert "<img" in xss_res["text"]
    finally:
        close_page(page)


@pytest.mark.parametrize("vp_name,width,height", THREE_VIEWPORTS)
def test_goal1065_sibling_two_step_templates_qa_proximity(browser, server, shots_dir, vp_name, width, height):
    """4 个同类两步式模板在三视口下同样消除“顶题-中大白板-底答案”割裂，实现问题与答案同框紧邻。"""
    page = open_page(browser, server, width, height, f"g1065-sib-{vp_name}")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        for tpl, pack_id, lesson_id, psel, asel, qsel, csel in SIBLING_CASES:
            fr = _nav_template(page, pack_id, lesson_id, tpl, qsel)
            outer = _check_outer_shell(page)
            assert outer["outerOverflowX"] <= 2, f"{tpl} {vp_name} 外壳横向溢出: {outer}"
            assert outer["overlapRail"] <= 2, f"{tpl} {vp_name} 压盖底部字幕轨: {outer}"

            geo = fr.evaluate(
                """([ps, as_, qs, cs]) => {
                    const r = (s) => {
                        const e = document.querySelector(s);
                        if (!e) return null;
                        const b = e.getBoundingClientRect();
                        return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height), bottom: Math.round(b.bottom), right: Math.round(b.right)};
                    };
                    const pEl = document.querySelector(ps);
                    const qEl = document.querySelector(qs);
                    const p = r(ps), a = r(as_), q = r(qs), c = r(cs);
                    const vw = window.innerWidth;
                    const innerOverflowX = Math.max(
                        document.documentElement.scrollWidth - vw,
                        document.body ? (document.body.scrollWidth - vw) : 0
                    );
                    return {
                        innerOverflowX: Math.round(innerOverflowX),
                        promptInAnswerBox: !!(pEl && qEl && qEl.contains(pEl)),
                        p, a, q, c,
                        gapPromptToChoicesY: (p && c) ? (c.y - p.bottom) : 9999,
                        arenaBetween: !!(p && a && c && a.y >= p.bottom - 4 && c.y >= a.bottom - 4),
                    };
                }""",
                [psel, asel, qsel, csel],
            )
            assert geo["innerOverflowX"] <= 2, f"{tpl} {vp_name} 横向溢出: {geo}"
            assert geo["promptInAnswerBox"], f"{tpl} {vp_name} 问题未收拢进答题同框卡: {geo}"
            assert not geo["arenaBetween"], f"{tpl} {vp_name} 互动教具区仍隔断在问题与答案之间: {geo}"
            assert 0 <= geo["gapPromptToChoicesY"] <= 72, (
                f"{tpl} {vp_name} 问题到选项距离过大 ({geo['gapPromptToChoicesY']}px > 72px): {geo}"
            )
            if vp_name == "mobile_390x844":
                shot(page, shots_dir, f"g1065_after_{tpl}_{vp_name}.png")
    finally:
        close_page(page)
