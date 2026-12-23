"""目标 #802 全链路 Playwright 真实浏览器 E2E 测试（数学逻辑思维游乐场：6 种物理建模教具 + 双视口 + 懒加载 + 过关通知与记星 + 语音静音门控 + XSS 安全实测）。"""
from __future__ import annotations

import os
import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)

SDK_CAPTURE_INIT_SCRIPT = """
window.__kidsEnableSupaiSdk = true;
window.__sdkPushes = [];
window.__sdkNotifyPushes = [];
window.SupaiSiteSDK = {
  create(opts) {
    return {
      clientId: "cl_test802",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2351,
          reused: true,
          needs_consent: false,
          voice_default_on: true,
          voice_enabled_pref: true,
          permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
        };
      },
      async pushState(po) {
        const snap = typeof opts.getState === "function" ? opts.getState() : {};
        const rec = {
          notifyAgent: !!(po && po.notifyAgent),
          summary: String((po && po.summary) || ""),
          stateBytes: new TextEncoder().encode(JSON.stringify(snap)).length,
          ts: Date.now(),
        };
        window.__sdkPushes.push(rec);
        if (rec.notifyAgent) window.__sdkNotifyPushes.push(rec);
        return { ok: true, seq: window.__sdkPushes.length };
      },
      async startVoice() { return { ok: true }; },
      stopVoice() {},
      async toggleVoice() { return true; },
      destroy() {},
    };
  },
};
"""


def _click(fr, tid: str):
    loc = fr.locator(f'[data-testid="{tid}"]').first
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    loc.click()


def _wait(fr, tid: str, timeout: int = 9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def _clear_overlays(page, fr=None):
    page.evaluate(
        """() => {
            document.querySelectorAll('#reward-pop, .reward-pop, #toast, .toast').forEach(el => {
                el.classList.remove('show', 'open', 'visible');
                el.hidden = true;
            });
        }"""
    )
    if fr is not None:
        fr.evaluate("() => { const f = document.getElementById('feedback'); if (f) f.classList.remove('show'); }")
    page.wait_for_timeout(140)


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
    assert bad_page_crash == [], f"{label} 出现未捕获页面异常/崩溃: {bad_page_crash}"
    assert non_probe_console_errors == [], f"{label} 出现控制台错误: {non_probe_console_errors}"
    assert bad_http_5xx == [], f"{label} 出现 HTTP 5xx: {bad_http_5xx}"
    assert bad_http_4xx == [], f"{label} 出现非预期 HTTP 4xx: {bad_http_4xx}"


def _assert_iframe_no_overflow(fr, label: str):
    m = fr.evaluate(
        """() => ({
            iw: window.innerWidth, ih: window.innerHeight,
            sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
            sh: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),
        })"""
    )
    assert m["sw"] <= m["iw"] + 2, f"{label} iframe 横向溢出: {m}"
    assert m["sh"] <= m["ih"] + 2, f"{label} iframe 纵向溢出: {m}"


def test_lazy_loading_no_preload_word_problem_atelier_on_home(server, browser):
    """首页首屏绝不预加载 /templates/word_problem_atelier.html；点进关卡后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-802")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/word_problem_atelier.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/word_problem_atelier.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "wpa-k56-queue-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="word-problem-atelier"]')
        assert any("/templates/word_problem_atelier.html" in u for u in req_urls), "进关后应按需加载 word_problem_atelier.html"
        _assert_clean_logs(page, "lazy-802")
    finally:
        close_page(page)


def test_word_problem_atelier_six_tools_ipad_landscape_notify_stars_and_voice_gate(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 6 种物理建模教具动手操作 + 完整通关回调与记星 + 语音静音门控。"""
    page = open_page(browser, server, 1024, 768, "wpa-ipad-802")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 排队小队列：wpa-k56-queue-01（完整通关 3 轮 + 过关通知 + SQLite 记星） ----------
        open_lesson(page, "wpa-k56-queue-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 1024, 768, "wpa-queue-ipad")
        _assert_iframe_no_overflow(fr1, "wpa-queue-ipad")

        # 确认未建模前答题按钮处于锁定态（拒绝枯燥纯文字选择题）
        assert fr1.locator('[data-testid="wpa-choice-6"]').is_disabled()

        # 验证主动朗读通道（#707/#722）
        _click(fr1, "wpa-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1, "主动朗读题目应触发 stage.demo_speak"

        queue_steps = [(2, 3, 6), (4, 2, 7), (3, 5, 9)]
        for r_i, (front_n, back_n, ans) in enumerate(queue_steps):
            for _ in range(front_n):
                _click(fr1, "wpa-q-front-inc")
            for _ in range(back_n):
                _click(fr1, "wpa-q-back-inc")
            if r_i == 0:
                _clear_overlays(page, fr1)
                shot(page, shots_dir, "802_ipad_01_queue_line.png")
            assert not fr1.locator(f'[data-testid="wpa-choice-{ans}"]').is_disabled()
            _click(fr1, f"wpa-choice-{ans}")
            page.wait_for_timeout(950)

        # 验证 #713 过关通知 + #714 SQLite 记星
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        notifies = page.evaluate("() => window.__sdkNotifyPushes")
        assert any("游戏结束" in n["summary"] or "通关" in n["summary"] for n in notifies), notifies
        st_pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id='wpa-k56-queue-01'", (st_pid,))
        assert len(rows) >= 1 and rows[0]["stars"] >= 1, f"SQLite 未记录通关星星: {rows}"

        # ---------- 2) 天平等量代换：wpa-k56-balance-01（第 1 轮配平截图） ----------
        open_lesson(page, "wpa-k56-balance-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 1024, 768, "wpa-balance-ipad")
        _assert_iframe_no_overflow(fr2, "wpa-balance-ipad")
        for _ in range(3):
            _click(fr2, "wpa-bal-add-group")
        assert not fr2.locator('[data-testid="wpa-choice-6"]').is_disabled()
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "802_ipad_02_balance_scale.png")
        _click(fr2, "wpa-choice-6")
        page.wait_for_timeout(900)

        # ---------- 3) 动态线段图：wpa-g3-bar-01（切分 3 份 → 算 1 份 → 解锁答题） ----------
        open_lesson(page, "wpa-g3-bar-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 1024, 768, "wpa-bar-ipad")
        _assert_iframe_no_overflow(fr3, "wpa-bar-ipad")
        _click(fr3, "wpa-bar-slice")
        _click(fr3, "wpa-bar-slice")
        _click(fr3, "wpa-bar-unit")
        assert not fr3.locator('[data-testid="wpa-choice-9"]').is_disabled()
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "802_ipad_03_bar_model.png")
        _click(fr3, "wpa-choice-9")
        page.wait_for_timeout(900)

        # ---------- 4) 鸡兔抬脚动画：wpa-g3-cr-01（吹哨抬脚 → 变 2 只小兔 → 解锁答题） ----------
        open_lesson(page, "wpa-g3-cr-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 1024, 768, "wpa-cr-ipad")
        _assert_iframe_no_overflow(fr4, "wpa-cr-ipad")
        _click(fr4, "wpa-cr-whistle")
        _click(fr4, "wpa-cr-more-big")
        _click(fr4, "wpa-cr-more-big")
        assert not fr4.locator('[data-testid="wpa-choice-2"]').is_disabled()
        _clear_overlays(page, fr4)
        shot(page, shots_dir, "802_ipad_04_chicken_rabbit.png")
        _click(fr4, "wpa-choice-2")
        page.wait_for_timeout(900)

        # ---------- 5) 双车相遇时间轴：wpa-g4-motion-01（步进时间轴至 t=5 相遇 → 解锁答题） ----------
        open_lesson(page, "wpa-g4-motion-01", '[data-testid="stage-iframe"]')
        fr5 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 1024, 768, "wpa-motion-ipad")
        _assert_iframe_no_overflow(fr5, "wpa-motion-ipad")
        for _ in range(5):
            _click(fr5, "wpa-mt-step")
        assert not fr5.locator('[data-testid="wpa-choice-5"]').is_disabled()
        _clear_overlays(page, fr5)
        shot(page, shots_dir, "802_ipad_05_motion_timeline.png")
        _click(fr5, "wpa-choice-5")
        page.wait_for_timeout(900)

        # ---------- 6) 植树间隔模型：wpa-g3-tree-02（第 2 轮封闭环形 / 第 1 轮两端不栽完整交互） ----------
        open_lesson(page, "wpa-g3-tree-02", '[data-testid="stage-iframe"]')
        fr6 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 1024, 768, "wpa-tree-ipad")
        _assert_iframe_no_overflow(fr6, "wpa-tree-ipad")
        _click(fr6, "wpa-tree-rule-no_ends")
        _click(fr6, "wpa-tree-auto")
        assert not fr6.locator('[data-testid="wpa-choice-6"]').is_disabled()
        _click(fr6, "wpa-choice-6")
        page.wait_for_timeout(950)
        # 进入第 2 轮：封闭环形花坛
        _click(fr6, "wpa-tree-rule-closed_ring")
        _click(fr6, "wpa-tree-auto")
        assert not fr6.locator('[data-testid="wpa-choice-8"]').is_disabled()
        _clear_overlays(page, fr6)
        shot(page, shots_dir, "802_ipad_06_tree_interval_ring.png")

        # 验证语音通话静音门控下静默点击双通（#707/#722）
        fr6.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        muted_ok = fr6.evaluate("() => !!(window.Kit && window.Kit.voiceCallMuted)")
        assert muted_ok is True
        _click(fr6, "wpa-choice-8")
        page.wait_for_timeout(950)
        # 第 3 轮通关
        _click(fr6, "wpa-tree-rule-closed_ring")
        _click(fr6, "wpa-tree-auto")
        _click(fr6, "wpa-choice-9")
        page.wait_for_timeout(500)
        assert fr6.evaluate("() => window.__wordProblemAtelier.getState().completed") is True

        _assert_clean_logs(page, "wpa-ipad-802")
    finally:
        close_page(page)


def test_word_problem_atelier_mobile_portrait_and_xss_security(server, browser, shots_dir):
    """手机窄屏（390×844）：验证多教具零错位溢出、完整动手交互及 XSS 注入 0 执行安全防线。"""
    page = open_page(browser, server, 390, 844, "wpa-mobile-802")
    try:
        goto_ready(page, server["base_url"])

        # 手机窄屏实测 1：鸡兔抬脚动画（wpa-g4-cr-01 租船变式）
        open_lesson(page, "wpa-g4-cr-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 390, 844, "wpa-cr-mobile")
        _assert_iframe_no_overflow(fr1, "wpa-cr-mobile")
        _click(fr1, "wpa-cr-whistle")
        for _ in range(3):
            _click(fr1, "wpa-cr-more-big")
        assert not fr1.locator('[data-testid="wpa-choice-3"]').is_disabled()
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "802_mobile_01_chicken_rabbit_boat.png")

        # 手机窄屏实测 2：五年级火车过桥时间轴（wpa-g5-motion-01）
        open_lesson(page, "wpa-g5-motion-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="word-problem-atelier"]')
        assert_layout(page, 390, 844, "wpa-motion-mobile")
        _assert_iframe_no_overflow(fr2, "wpa-motion-mobile")
        fr2.locator('[data-testid="wpa-mt-slider"]').fill("16")
        fr2.locator('[data-testid="wpa-mt-slider"]').dispatch_event("input")
        assert not fr2.locator('[data-testid="wpa-choice-16"]').is_disabled()
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "802_mobile_02_train_bridge.png")

        # 安全实测：通过 stage.command 注入含 XSS payload 的模板参数，确认零脚本执行
        xss_payload = '<img src=x onerror="window.__xss802=1"><script>window.__xss802=2</script>'
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "word_problem_atelier",
                "args": {
                    "mode": "bar_model",
                    "title": xss_payload,
                    "rounds": [
                        {
                            "subtype": "sum_diff",
                            "prompt": xss_payload,
                            "label_large": xss_payload,
                            "label_small": xss_payload,
                            "total": 20,
                            "diff": 4,
                            "query_target": "large",
                            "answer": 12,
                            "unit": "个",
                            "choices": [8, 12, 16],
                            "formula": "(20 + 4) ÷ 2 = 12",
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        assert res["status"] == 200
        fr_xss = active_frame(page, '[data-testid="word-problem-atelier"]')
        page.wait_for_timeout(350)
        xss_hit_frame = fr_xss.evaluate("() => window.__xss802 || null")
        xss_hit_top = page.evaluate("() => window.__xss802 || null")
        assert xss_hit_frame is None and xss_hit_top is None, f"XSS 被执行: frame={xss_hit_frame}, top={xss_hit_top}"
        prompt_text = fr_xss.locator('[data-testid="prompt"]').inner_text()
        assert "<img" in prompt_text, "XSS 字符串应按纯文本安全展示"

        _assert_clean_logs(page, "wpa-mobile-802")
    finally:
        close_page(page)
