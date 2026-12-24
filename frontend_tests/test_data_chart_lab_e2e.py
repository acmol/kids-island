"""目标 #854 全链路 Playwright 真实浏览器 E2E 测试（统计图、概率转盘与组合博弈工坊：4 大教具交互 + 双视口 1024×768 & 390×844 零溢出 + 按需懒加载 + 通关回调记星 + 单一音频仲裁兼容 + XSS 安全实测）。"""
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
      clientId: "cl_test854",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2485,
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


def _click_choice(fr, val: str):
    loc = fr.locator(f'.dcl-choice[data-value="{val}"]').first
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    loc.click()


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
    page.wait_for_timeout(120)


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


def _wait_unlocked(fr):
    fr.wait_for_function("() => !!(window.__dataChartLab && window.__dataChartLab.getState().roundState.unlocked)", timeout=6000)


def test_lazy_loading_no_preload_data_chart_lab_on_home(server, browser):
    """首页首屏绝不预加载 /templates/data_chart_lab.html；点进关卡后才按需请求（#737）。"""
    page = open_page(browser, server, 1024, 768, "lazy-854")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/data_chart_lab.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/data_chart_lab.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "dcl-g4-avg-03", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="dcl-board"]')
        assert any("/templates/data_chart_lab.html" in u for u in req_urls), "进关后应按需加载 data_chart_lab.html"
        _assert_clean_logs(page, "lazy-854")
    finally:
        close_page(page)


def test_data_chart_lab_four_tools_ipad_landscape_notify_stars_and_audio_arbiter(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 4 大统计概率与博弈教具交互 + 通关回调记星 + 单一音频仲裁兼容。"""
    page = open_page(browser, server, 1024, 768, "dcl-ipad-854")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 统计图与移多补少平均数台：dcl-g4-avg-03（3 轮完整通关 + #713 通知 + #714 记星 + #821 音频仲裁） ----------
        open_lesson(page, "dcl-g4-avg-03", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 1024, 768, "dcl-avg-ipad")
        _assert_iframe_no_overflow(fr1, "dcl-avg-ipad")

        # 确认 #821 规范：模板不含独立播报开关，点击读题统一发 stage.demo_speak 委托父窗口 AudioArbiter
        assert fr1.locator('[data-testid="voice-toggle"]').count() == 0
        assert fr1.locator('.dcl-choice[data-value="6"]').is_disabled()
        _click(fr1, "dcl-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1, "主动朗读题目应触发 stage.demo_speak 委托父窗口音频仲裁"

        # 轮 1（[3,7,5,9] -> 平均 6）：先手动移 1 块再一键拉平 -> 截图 -> 选 6 -> 下一题
        _click(fr1, "dcl-level-step-btn")
        _click(fr1, "dcl-level-auto-btn")
        _wait_unlocked(fr1)
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "854_ipad_01_chart_average.png")
        _click_choice(fr1, "6")
        _click(fr1, "dcl-next-btn")

        # 轮 2（平均 7）
        _click(fr1, "dcl-level-auto-btn")
        _wait_unlocked(fr1)
        _click_choice(fr1, "7")
        _click(fr1, "dcl-next-btn")

        # 轮 3（最少移 3 块）完整通关
        _click(fr1, "dcl-level-auto-btn")
        _wait_unlocked(fr1)
        _click_choice(fr1, "3")
        _click(fr1, "dcl-next-btn")

        # 校验 #713 通关通知 + #714 SQLite 记星
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        notifies = page.evaluate("() => window.__sdkNotifyPushes")
        assert any("游戏结束" in n["summary"] or "通关" in n["summary"] for n in notifies), notifies
        st_pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id='dcl-g4-avg-03'", (st_pid,))
        assert len(rows) >= 1 and rows[0]["stars"] >= 1, f"SQLite 未记录通关星星: {rows}"

        # 补充验证复式条形图与折线图子模式
        open_lesson(page, "dcl-g4-gbar-05", '[data-testid="stage-iframe"]')
        fr_gb = active_frame(page, '[data-testid="dcl-board"]')
        _click(fr_gb, "dcl-gbar-diff-btn")
        _wait_unlocked(fr_gb)
        _click_choice(fr_gb, "足球")

        open_lesson(page, "dcl-g4-line-07", '[data-testid="stage-iframe"]')
        fr_ln = active_frame(page, '[data-testid="dcl-board"]')
        _click(fr_ln, "dcl-line-trace-btn")
        _wait_unlocked(fr_ln)
        _click_choice(fr_ln, "周二→周三")

        # ---------- 2) 概率转盘涂色与随机试验模拟器：dcl-g5-spin-03 ----------
        open_lesson(page, "dcl-g5-spin-03", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 1024, 768, "dcl-prob-ipad")
        _assert_iframe_no_overflow(fr2, "dcl-prob-ipad")
        assert fr2.locator('.dcl-choice[data-value="1/2"]').is_disabled()
        # 手动点击两个扇区涂色，再试转 1 次 + 连转 20 次
        _click(fr2, "dcl-sector-0")
        _click(fr2, "dcl-sector-1")
        _click(fr2, "dcl-sim-1-btn")
        _wait_unlocked(fr2)
        _click(fr2, "dcl-sim-20-btn")
        assert "21" in fr2.locator('[data-testid="dcl-prob-readout"]').inner_text()
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "854_ipad_02_prob_spinner.png")
        _click_choice(fr2, "1/2")
        assert "1/2" in fr2.locator('[data-testid="dcl-note"]').inner_text()

        # ---------- 3) 容斥韦恩图与搭配计数树：dcl-g4-venn-01 ----------
        open_lesson(page, "dcl-g4-venn-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 1024, 768, "dcl-venn-ipad")
        _assert_iframe_no_overflow(fr3, "dcl-venn-ipad")
        assert fr3.locator('.dcl-choice[data-value="6"]').is_disabled()
        # 手动放入首张贴纸，再一键归位全部贴纸验证容斥公式
        _click(fr3, "dcl-zone-only_a")
        _click(fr3, "dcl-venn-auto-btn")
        _wait_unlocked(fr3)
        assert "4 + 4 - 2 = 6" in fr3.locator('[data-testid="dcl-venn-readout"]').inner_text()
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "854_ipad_03_venn_combo.png")
        _click_choice(fr3, "6")

        # ---------- 4) 天平三分法找次品与必胜博弈沙盘：dcl-g5-fake-02（9枚2次锁7号，3轮通关 + 语音通话静音门控） ----------
        open_lesson(page, "dcl-g5-fake-02", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 1024, 768, "dcl-bal-ipad")
        _assert_iframe_no_overflow(fr4, "dcl-bal-ipad")
        assert fr4.locator('.dcl-choice[data-value="7号"]').is_disabled()

        # 轮 1（9 枚锁 7号）：称 2 次
        _click(fr4, "dcl-split-opt-btn")
        _click(fr4, "dcl-weigh-btn")
        assert fr4.locator('.dcl-choice[data-value="7号"]').is_disabled(), "仅称 1 次剩 3 枚时不得提前解锁"
        _click(fr4, "dcl-split-opt-btn")
        _click(fr4, "dcl-weigh-btn")
        _wait_unlocked(fr4)
        _clear_overlays(page, fr4)
        shot(page, shots_dir, "854_ipad_04_balance_game.png")

        # 语音通话静音门控兼容（#821/#837/#847）
        fr4.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr4.evaluate("() => !!(window.Kit && window.Kit.voiceCallMuted)") is True
        _click_choice(fr4, "7号")
        _click(fr4, "dcl-next-btn")

        # 轮 2（9 枚锁 5号）
        _click(fr4, "dcl-split-opt-btn")
        _click(fr4, "dcl-weigh-btn")
        _click(fr4, "dcl-split-opt-btn")
        _click(fr4, "dcl-weigh-btn")
        _wait_unlocked(fr4)
        _click_choice(fr4, "5号")
        _click(fr4, "dcl-next-btn")

        # 轮 3（9 枚偏重锁 2号）完整通关
        _click(fr4, "dcl-split-opt-btn")
        _click(fr4, "dcl-weigh-btn")
        _click(fr4, "dcl-split-opt-btn")
        _click(fr4, "dcl-weigh-btn")
        _wait_unlocked(fr4)
        _click_choice(fr4, "2号")
        _click(fr4, "dcl-next-btn")
        page.wait_for_timeout(300)
        assert fr4.evaluate("() => window.__dataChartLab.getState().completed") is True

        _assert_clean_logs(page, "dcl-ipad-854")
    finally:
        close_page(page)


def test_data_chart_lab_mobile_portrait_and_xss_security(server, browser, shots_dir):
    """手机窄屏（390×844）：验证多教具零错位溢出（正字条形图、搭配计数树、报数博弈沙盘）及 XSS 注入 0 执行安全防线。"""
    page = open_page(browser, server, 390, 844, "dcl-mobile-854")
    try:
        goto_ready(page, server["base_url"])

        # 手机窄屏 1：G2 正字与条形统计图录入（dcl-g2-chart-01）
        open_lesson(page, "dcl-g2-chart-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 390, 844, "dcl-tally-mobile")
        _assert_iframe_no_overflow(fr1, "dcl-tally-mobile")
        _click(fr1, "dcl-bar-inc-0")
        _click(fr1, "dcl-tally-fill-btn")
        _wait_unlocked(fr1)
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "854_mobile_01_tally_bar.png")

        # 手机窄屏 2：搭配计数树与乘法原理（dcl-g4-tree-05）
        open_lesson(page, "dcl-g4-tree-05", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 390, 844, "dcl-tree-mobile")
        _assert_iframe_no_overflow(fr2, "dcl-tree-mobile")
        _click(fr2, "dcl-tree-expand-btn")
        _wait_unlocked(fr2)
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "854_mobile_02_combo_tree.png")

        # 手机窄屏 3：报数取石子必胜博弈沙盘（dcl-g5-nim-07）
        open_lesson(page, "dcl-g5-nim-07", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="dcl-board"]')
        assert_layout(page, 390, 844, "dcl-nim-mobile")
        _assert_iframe_no_overflow(fr3, "dcl-nim-mobile")
        _click(fr3, "dcl-nim-group-btn")
        _wait_unlocked(fr3)
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "854_mobile_03_nim_game.png")

        # 安全实测：通过 stage.show 注入含 XSS payload 的模板参数，确认零脚本执行
        xss_payload = '<img src=x onerror="window.__xss854=1"><script>window.__xss854=2</script>'
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "data_chart_lab",
                "args": {
                    "mode": "balance_game",
                    "title": xss_payload,
                    "rounds": [
                        {
                            "subtype": "nim_take",
                            "ask": "first_move",
                            "total_stones": 10,
                            "max_take": 2,
                            "prompt": xss_payload,
                            "answer": "1颗",
                            "choices": ["1颗", "2颗"],
                            "formula": "10 % 3 = 1",
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        assert res["status"] == 200
        fr_xss = active_frame(page, '[data-testid="dcl-board"]')
        page.wait_for_timeout(350)
        xss_hit_frame = fr_xss.evaluate("() => window.__xss854 || null")
        xss_hit_top = page.evaluate("() => window.__xss854 || null")
        assert xss_hit_frame is None and xss_hit_top is None, f"XSS 被执行: frame={xss_hit_frame}, top={xss_hit_top}"
        prompt_text = fr_xss.locator('[data-testid="dcl-prompt"]').inner_text()
        assert "<img" in prompt_text, "XSS 字符串应按纯文本安全展示"

        _assert_clean_logs(page, "dcl-mobile-854")
    finally:
        close_page(page)
