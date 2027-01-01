"""目标 #1074 Playwright 真实浏览器 E2E 测试：《我是小老师 · 教笨笨机器人》（ai_tutor_bot）。

覆盖：
1. 选课抽屉一眼可见「AI 创意玩法 · 我是小老师」4 关，点开 5 岁数学启蒙关；
2. 5 岁完全不识字全语音优先闭环：进关自动播报（父窗口收到 stage.demo_speak + 模板 __kitSpeech）、重听一遍大喇叭、读黑板、点机器人、每张示范卡 44px 独立小喇叭点哪读哪、错卡语音追问；
3. 无 AI 降级完整通关（点错处 + 示范卡）并核验 3 颗悟性灯、黑板动画阶段、金句贴纸、金牌小老师徽章与真实星星落库；
4. 完整 AI stage.act 双向联动（bot_try / bot_note / bot_demo_step / bot_lightbulb / bot_graduated / read_aloud / show_hint）驱动科学沉浮实验台现场演示；
5. 四视口（1024x768、390x844、352x626、844x390）零横向溢出、核心按钮 >=44px、关麦态文案一致、跨语文/英语关渲染与 0 console/network 报错；
6. 安全验证：通过 stage.act 注入 <img src=x onerror=...> 脚本负载时必须纯文本转义零执行。
"""
from __future__ import annotations

import os
import pytest

from conftest import (
    active_frame,
    close_page,
    db_rows,
    goto_ready,
    open_lesson,
    open_page,
    shot,
    wait_until,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)


def _assert_clean_logs(page, label: str):
    logs = getattr(page, "_kids_logs", [])
    expected_supai_404 = sum(
        1 for x in logs if x[0] == "http" and int(x[1]) == 404 and "/_supai/voice-call/info" in str(x[2])
    )
    bad_page_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    console_errors = [x for x in logs if x[0] == "error"]
    non_probe_console_errors = [
        x for x in console_errors
        if not (expected_supai_404 > 0 and "status of 404 (Not Found)" in str(x[1]))
    ]
    bad_http_5xx = [x for x in logs if x[0] == "http" and int(x[1]) >= 500]
    bad_http_4xx = [
        x for x in logs
        if x[0] == "http" and 400 <= int(x[1]) < 500 and "/_supai/voice-call/info" not in str(x[2])
    ]
    assert bad_page_crash == [], f"{label} 页面崩溃: {bad_page_crash}"
    assert non_probe_console_errors == [], f"{label} 控制台错误: {non_probe_console_errors}"
    assert bad_http_5xx == [], f"{label} HTTP 5xx: {bad_http_5xx}"
    assert bad_http_4xx == [], f"{label} HTTP 4xx: {bad_http_4xx}"


def test_drawer_discovery_full_voice_loop_and_offline_clear(browser, server, shots_dir):
    """选课抽屉一眼找到「我是小老师」4 关 + 5 岁零识字全语音闭环 + 无 AI 降级完整通关落库。"""
    page = open_page(browser, server, 1024, 768, owner="u_tutor_math")
    try:
        goto_ready(page, server["base_url"])

        # 1) 打开选课抽屉，确认「我是小老师」4 关一眼可见
        page.locator('[data-testid="open-lessons"]').click()
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        card_math = page.locator('[data-testid="lesson-island-ai-tutor-math-5yo"]')
        card_math.wait_for(state="visible", timeout=8000)
        for lid in (
            "island-ai-tutor-math-5yo",
            "island-ai-tutor-science-float",
            "island-ai-tutor-chinese-words",
            "island-ai-tutor-english-apples",
        ):
            assert page.locator(f'[data-testid="lesson-{lid}"]').count() == 1

        # 点开 5 岁数学启蒙关
        card_math.click()
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        fr = active_frame(page, '[data-testid="ai-tutor-bot"]')

        # 2) 验证进关自动语音播报触发（5岁不识字硬要求：模板 __kitSpeech 与父窗口 stage.demo_speak 均闭环）
        fr.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=6000)
        init_speeches = fr.evaluate("() => window.__kitSpeech.slice()")
        assert any("34" in s and "苹果" in s for s in init_speeches), f"进关自动语音未读出题面与错处: {init_speeches}"
        wait_until(
            lambda: page.evaluate("() => (window.__msgLog || []).some(m => m.stage === 'stage.demo_speak')"),
            desc="parent received stage.demo_speak",
            page=page,
        )

        # 3) 验证顶栏「读题(kit-read-aloud)」「再听一遍」「读黑板」「点机器人」「每张示范卡 44px 小喇叭」全部点哪读哪
        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid="kit-read-aloud"]').click()
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)

        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid="btn-read-aloud"]').click()
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)

        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid="board-read"]').click()
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)

        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid="bot-avatar"]').click()
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)

        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid="card-speak-0"]').click()
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)
        last_card_speech = fr.evaluate("() => window.__kitSpeech[window.__kitSpeech.length - 1]")
        assert "第" in last_card_speech and "教法卡" in last_card_speech

        # 4) 验证错选卡片 → 机器人挠头表情 scratch + 语音追问，且灯泡不误涨
        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-card-id="m1-w1"]').click()
        fr.wait_for_function("() => document.querySelector('[data-testid=\"bot-avatar\"]')?.dataset.mood === 'scratch'", timeout=4000)
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)
        assert fr.locator('[data-testid="lightbulb-0"]').get_attribute("data-lit") == "false"

        # 5) 第 1 步：点黑板错处 mistake-spot → 点亮第 1 颗灯泡、贴第 1 条金句
        fr.locator('[data-testid="mistake-spot"]').click()
        fr.wait_for_function("() => document.querySelector('[data-testid=\"lightbulb-0\"]')?.dataset.lit === 'true'", timeout=4000)
        assert fr.locator('[data-testid="note-chip-0"]').is_visible()

        # 6) 第 2 步：选正确示范卡「合起来一颗颗数」→ 点亮第 2 颗灯泡、黑板 demoStage=2
        fr.locator('[data-card-id="m2-ok"]').click()
        fr.wait_for_function("() => document.querySelector('[data-testid=\"lightbulb-1\"]')?.dataset.lit === 'true'", timeout=4000)
        assert fr.locator('[data-testid="board-canvas"]').get_attribute("data-demo-stage") == "2"

        # 7) 第 3 步：选「一共 7 个！」→ 3 颗灯泡全亮、弹出金牌小老师徽章、语音颁奖、星星落库
        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-card-id="m3-ok"]').click()
        fr.locator('[data-testid="tutor-graduated"]').wait_for(state="visible", timeout=5000)
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)
        assert fr.locator('[data-testid="lightbulb-2"]').get_attribute("data-lit") == "true"
        assert "数学金牌小老师" in fr.locator('[data-testid="teacher-badge"]').inner_text()

        # 验证结果已真实落库
        wait_until(
            lambda: len(db_rows(server["db_path"], "SELECT lesson_id, score, stars FROM results WHERE lesson_id = 'island-ai-tutor-math-5yo'")) >= 1,
            desc="lesson result persisted in SQLite",
            page=page,
        )
        rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars FROM results WHERE lesson_id = 'island-ai-tutor-math-5yo'")
        assert rows[-1]["score"] >= 80 and rows[-1]["stars"] >= 1

        shot(page, shots_dir, "ai_tutor_bot_math_graduated_1024x768.png")
        _assert_clean_logs(page, "math-offline-clear")
    finally:
        close_page(page)


def test_ai_stage_act_full_protocol_and_xss_safety(browser, server, shots_dir):
    """完整验证 AI stage.act 指令驱动科学沉浮实验台现场演示 + XSS 纯文本转义安全。"""
    page = open_page(browser, server, 1024, 768, owner="u_tutor_science")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "island-ai-tutor-science-float", 'iframe[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-tutor-bot"]')

        # 核验 stage.state 暴露完整 AI 上下文
        emitted_states = fr.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.state').map(e => e[1])"
        )
        assert len(emitted_states) >= 1
        st0 = emitted_states[-1]
        assert st0["template"] == "ai_tutor_bot"
        assert st0["scene"] == "science_float"
        assert st0["understanding"] == 0
        assert len(st0["key_points"]) == 3

        # 1) bot_try：孩子只说“你错了”，AI 驱动机器人挠头追问
        fr.evaluate("""() => window.StageBridge.onAct('bot_try', {
            mood: 'scratch',
            say: '咦？哪里错了呀小老师，能教教波比怎么让橡皮泥浮起来吗？'
        })""")
        assert fr.locator('[data-testid="bot-avatar"]').get_attribute("data-mood") == "scratch"
        assert "哪里错了" in fr.locator('[data-testid="bot-speech"]').inner_text()

        # 2) 安全验证：通过 bot_note 传入 XSS 负载，绝不执行脚本且纯文本渲染
        fr.evaluate("""() => {
            window.__xssFired = false;
            window.StageBridge.onAct('bot_note', {
                text: '<img src=x onerror="window.__xssFired=true">捏成小船',
                speak: false
            });
        }""")
        assert fr.evaluate("() => window.__xssFired") is False
        assert fr.locator('[data-testid="notes-strip"] img').count() == 0
        assert "捏成小船" in fr.locator('[data-testid="notes-strip"]').inner_text()

        # 3) bot_demo_step：AI 驱动实验台现场演示捏成空心碗（stage 2）
        fr.evaluate("""() => window.StageBridge.onAct('bot_demo_step', {
            demo_stage: 2,
            say: '看我把橡皮泥压扁捏成空心小碗啦！',
            note: '把橡皮泥压扁捏成空心小船！',
            skip_next_prompt: true
        })""")
        assert fr.locator('[data-testid="board-canvas"]').get_attribute("data-demo-stage") == "2"
        assert fr.locator('[data-testid="lightbulb-1"]').get_attribute("data-lit") == "true"

        # 4) read_aloud + show_hint
        prev_cnt = fr.evaluate("() => window.__kitSpeech.length")
        fr.evaluate("() => window.StageBridge.onAct('read_aloud', { text: '请小老师解释为什么空心小船能浮起来' })")
        fr.wait_for_function("n => window.__kitSpeech.length > n", arg=prev_cnt, timeout=4000)
        fr.evaluate("() => window.StageBridge.onAct('show_hint', {})")
        assert fr.locator('.tb-card.hint-glow').count() == 1

        # 5) bot_graduated：AI 判定孩子讲透原理，驱动小船浮上水面并毕业颁奖
        fr.evaluate("""() => window.StageBridge.onAct('bot_graduated', {
            say: '太厉害了！橡皮泥小船装满空气浮在水面上啦，谢谢科学小老师！',
            badge: '科学实验小老师',
            note: '空心装空气，浮力变大！'
        })""")
        fr.locator('[data-testid="tutor-graduated"]').wait_for(state="visible", timeout=5000)
        assert fr.locator('[data-testid="board-canvas"]').get_attribute("data-demo-stage") == "3"
        assert fr.locator('[data-testid="bot-avatar"]').get_attribute("data-mood") == "graduated"
        assert fr.locator('[data-testid="lightbulb-2"]').get_attribute("data-lit") == "true"

        shot(page, shots_dir, "ai_tutor_bot_science_act_graduated.png")
        _assert_clean_logs(page, "science-stage-act")
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "vw,vh,lesson_id",
    [
        (1024, 768, "island-ai-tutor-math-5yo"),
        (768, 1024, "island-ai-tutor-math-5yo"),
        (390, 844, "island-ai-tutor-chinese-words"),
        (352, 626, "island-ai-tutor-english-apples"),
        (844, 390, "island-ai-tutor-science-float"),
    ],
)
def test_four_viewports_zero_clip_touch_targets_and_voice_off_copy(browser, server, shots_dir, vw: int, vh: int, lesson_id: str):
    """五视口（含 iPad 横竖屏、手机竖横屏、小窗）零横向溢出、核心元素零重叠、按钮 >=44px、关麦文案一致与 4 关跨学科全覆盖。"""
    page = open_page(browser, server, vw, vh, owner=f"u_tutor_vp_{vw}_{vh}")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, lesson_id, 'iframe[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-tutor-bot"]')

        # 1) 零横向溢出 + 全部核心按钮 >=44px + 关键面板元素零重叠
        metrics = fr.evaluate(
            """() => {
                const iw = window.innerWidth;
                const sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
                const btnIds = ['kit-read-aloud', 'btn-voice-teach', 'btn-read-aloud', 'mistake-spot', 'teach-card-0', 'card-speak-0'];
                const boxes = {};
                for (const id of btnIds) {
                    const el = document.querySelector(`[data-testid="${id}"]`);
                    if (el) {
                        const r = el.getBoundingClientRect();
                        boxes[id] = { x: r.x, y: r.y, r: r.right, b: r.bottom, w: Math.round(r.width), h: Math.round(r.height) };
                    }
                }
                const rect = (sel) => {
                    const el = document.querySelector(sel);
                    if (!el) return null;
                    const r = el.getBoundingClientRect();
                    return { x: r.x, y: r.y, r: r.right, b: r.bottom, w: r.width, h: r.height };
                };
                const overlap = (a, b) => {
                    if (!a || !b) return 0;
                    const dx = Math.max(0, Math.min(a.r, b.r) - Math.max(a.x, b.x));
                    const dy = Math.max(0, Math.min(a.b, b.b) - Math.max(a.y, b.y));
                    return Math.round(dx * dy);
                };
                const overlaps = {
                    bot_vs_speech: overlap(rect('[data-testid="bot-avatar"]'), rect('[data-testid="bot-speech"]')),
                    speech_vs_mic: overlap(rect('[data-testid="bot-speech"]'), rect('[data-testid="btn-voice-teach"]')),
                    mic_vs_read: overlap(rect('[data-testid="btn-voice-teach"]'), rect('[data-testid="btn-read-aloud"]')),
                    botCol_vs_board: overlap(rect('.tb-bot-col'), rect('[data-testid="error-board"]')),
                    board_vs_teachBox: overlap(rect('[data-testid="error-board"]'), rect('[data-testid="teach-box"]')),
                };
                return { iw, sw, boxes, overlaps };
            }"""
        )
        assert metrics["sw"] <= metrics["iw"] + 2, f"{vw}x{vh} 横向溢出: {metrics}"
        for bid, box in metrics["boxes"].items():
            assert box["w"] >= 44 and box["h"] >= 44, f"{vw}x{vh} 按钮 {bid} 触控尺寸不足 44px: {box}"
        for pair, area in metrics["overlaps"].items():
            assert area == 0, f"{vw}x{vh} 布局重叠 {pair}={area}px²: {metrics}"

        # 2) AI 通话关闭与本地收音解耦文案一致性（目标 #1153：关闭 AI 通话不等于关麦）
        fr.evaluate("() => window.StageBridge.onAct('voice.call_state', { enabled: false, active: false, micActive: false, localCaptureActive: false, asrActive: false })")
        mic_text = fr.locator('[data-testid="btn-voice-teach"]').inner_text()
        assert "已关麦" not in mic_text and "开口教波比" in mic_text, f"{vw}x{vh} AI通话关闭态不得误显已关麦: {mic_text}"
        fr.evaluate("() => window.StageBridge.onAct('voice.call_state', { enabled: false, active: false, micActive: false, localCaptureActive: true, asrActive: true })")
        mic_text_live = fr.locator('[data-testid="btn-voice-teach"]').inner_text()
        assert "正在听小老师讲" in mic_text_live and "已关麦" not in mic_text_live, f"{vw}x{vh} AI通话关闭但本地收音态异常: {mic_text_live}"

        shot(page, shots_dir, f"ai_tutor_bot_{lesson_id}_{vw}x{vh}.png")
        _assert_clean_logs(page, f"{lesson_id}-{vw}x{vh}")
    finally:
        close_page(page)
