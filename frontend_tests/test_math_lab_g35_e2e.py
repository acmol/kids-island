"""目标 #809 全链路 Playwright 真实浏览器 E2E 测试（高阶计算与数论实验台：5 种教具 + 等式天平多路径合法变换 + 双视口 + 懒加载 + 过关通知与记星 + 语音静音门控 + XSS 安全实测）。"""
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
      clientId: "cl_test809",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2360,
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


def test_lazy_loading_no_preload_math_lab_g35_on_home(server, browser):
    """首页首屏绝不预加载 /templates/math_lab_g35.html；点进关卡后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-809")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/math_lab_g35.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/math_lab_g35.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "mlg-g5-eq-02", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="math-lab-g35"]')
        assert any("/templates/math_lab_g35.html" in u for u in req_urls), "进关后应按需加载 math_lab_g35.html"
        _assert_clean_logs(page, "lazy-809")
    finally:
        close_page(page)


def test_math_lab_g35_five_tools_ipad_landscape_multipath_equation_notify_stars_and_voice_gate(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 5 种教具交互 + 等式天平多路径合法变换与单边失衡反馈 + 通关回调记星 + 语音静音门控。"""
    page = open_page(browser, server, 1024, 768, "mlg-ipad-809")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 等式代数天平：mlg-g5-eq-02（3 轮采用 3 条不同合法变换路径完整通关 + 过关通知 + SQLite 记星） ----------
        open_lesson(page, "mlg-g5-eq-02", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 1024, 768, "mlg-eq-ipad")
        _assert_iframe_no_overflow(fr1, "mlg-eq-ipad")

        # 未完成等式化简前答案按钮锁定
        assert fr1.locator('[data-testid="mlg-choice-4"]').is_disabled()

        # 主动朗读触发 stage.demo_speak（#707/#722）
        _click(fr1, "mlg-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1, "主动朗读题目应触发 stage.demo_speak"

        # 轮 1（2x + 6 = 14）：先试单边失衡反例，确认被拦截并提示平衡性质
        _click(fr1, "mlg-eq-bad-one-side")
        fb_bad = fr1.locator('[data-testid="mlg-eq-feedback"]').inner_text()
        assert "倾斜" in fb_bad or "平衡" in fb_bad
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "2x + 6 = 14"

        # 轮 1 走非套路「路径 B：先两边 ÷2 -> x + 3 = 7 -> 再两边 -3 -> x = 4」
        _click(fr1, "mlg-eq-num-2")
        _click(fr1, "mlg-eq-op-div_both")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x + 3 = 7"
        _click(fr1, "mlg-eq-num-3")
        _click(fr1, "mlg-eq-op-sub_const")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x = 4"
        assert not fr1.locator('[data-testid="mlg-choice-4"]').is_disabled()
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "809_ipad_01_equation_balance_multipath.png")
        _click(fr1, "mlg-choice-4")
        fr1.wait_for_function("() => window.__mathLabG35 && window.__mathLabG35.getState().roundIdx >= 1", timeout=8000)
        fr1.locator('[data-testid="mlg-eq-expr"]').wait_for(state="visible", timeout=5000)

        # 轮 2（3x + 6 = 21）：走「路径 A：先两边 -6 -> 3x = 15 -> 再两边 ÷3 -> x = 5」
        _click(fr1, "mlg-eq-num-6")
        _click(fr1, "mlg-eq-op-sub_const")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "3x = 15"
        _click(fr1, "mlg-eq-num-3")
        _click(fr1, "mlg-eq-op-div_both")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x = 5"
        _click(fr1, "mlg-choice-5")
        fr1.wait_for_function("() => window.__mathLabG35 && window.__mathLabG35.getState().roundIdx >= 2", timeout=8000)
        fr1.locator('[data-testid="mlg-eq-expr"]').wait_for(state="visible", timeout=5000)

        # 轮 3（4x + 8 = 24）：走「路径 C：分步先 -2 -> 再 -6 -> 再 ÷4 -> x = 4」完整通关
        _click(fr1, "mlg-eq-num-2")
        _click(fr1, "mlg-eq-op-sub_const")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "4x + 6 = 22"
        _click(fr1, "mlg-eq-num-6")
        _click(fr1, "mlg-eq-op-sub_const")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "4x = 16"
        _click(fr1, "mlg-eq-num-4")
        _click(fr1, "mlg-eq-op-div_both")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x = 4"
        _click(fr1, "mlg-choice-4")

        # 验证 #713 过关通知 + #714 SQLite 记星
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        notifies = page.evaluate("() => window.__sdkNotifyPushes")
        assert any("游戏结束" in n["summary"] or "通关" in n["summary"] for n in notifies), notifies
        st_pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id='mlg-g5-eq-02'", (st_pid,))
        assert len(rows) >= 1 and rows[0]["stars"] >= 1, f"SQLite 未记录通关星星: {rows}"

        # ---------- 2) 分数切分通分器：mlg-g5-frac-02（1/2 + 1/3 通分切 6 份 → 合并 → 5/6） ----------
        open_lesson(page, "mlg-g5-frac-02", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 1024, 768, "mlg-frac-ipad")
        _assert_iframe_no_overflow(fr2, "mlg-frac-ipad")
        _click(fr2, "mlg-frac-common-btn")
        _click(fr2, "mlg-frac-combine-btn")
        assert not fr2.locator('[data-testid="mlg-choice-5/6"]').is_disabled()
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "809_ipad_02_fraction_lab.png")
        _click(fr2, "mlg-choice-5/6")
        fr2.wait_for_function("() => window.__mathLabG35 && (window.__mathLabG35.getState().roundIdx >= 1 || window.__mathLabG35.getState().completed)", timeout=8000)

        # ---------- 3) 小数点滑轨：mlg-g4-dec-01（2.4 × 10 右移 1 位 → 24） ----------
        open_lesson(page, "mlg-g4-dec-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 1024, 768, "mlg-dec-ipad")
        _assert_iframe_no_overflow(fr3, "mlg-dec-ipad")
        _click(fr3, "mlg-dec-right")
        assert fr3.locator('[data-testid="mlg-dec-value"]').inner_text().strip() == "24"
        assert not fr3.locator('[data-testid="mlg-choice-24"]').is_disabled()
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "809_ipad_03_decimal_rail.png")
        _click(fr3, "mlg-choice-24")
        fr3.wait_for_function("() => window.__mathLabG35 && (window.__mathLabG35.getState().roundIdx >= 1 || window.__mathLabG35.getState().completed)", timeout=8000)

        # ---------- 4) 乘法分配律矩形拼合：mlg-g4-area-01（8×(10+2) 拆拼点亮两块 → 96） ----------
        open_lesson(page, "mlg-g4-area-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 1024, 768, "mlg-area-ipad")
        _assert_iframe_no_overflow(fr4, "mlg-area-ipad")
        _click(fr4, "mlg-area-split")
        _click(fr4, "mlg-area-calc-left")
        _click(fr4, "mlg-area-calc-right")
        assert not fr4.locator('[data-testid="mlg-choice-96"]').is_disabled()
        _clear_overlays(page, fr4)
        shot(page, shots_dir, "809_ipad_04_area_distributive.png")
        _click(fr4, "mlg-choice-96")
        fr4.wait_for_function("() => window.__mathLabG35 && (window.__mathLabG35.getState().roundIdx >= 1 || window.__mathLabG35.getState().completed)", timeout=8000)

        # ---------- 5) 埃拉托斯特尼质数筛网：mlg-g5-prime-01（1~20 点 1, 2, 3 筛质数 + 语音通话静音门控双通） ----------
        open_lesson(page, "mlg-g5-prime-01", '[data-testid="stage-iframe"]')
        fr5 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 1024, 768, "mlg-prime-ipad")
        _assert_iframe_no_overflow(fr5, "mlg-prime-ipad")
        _click(fr5, "mlg-cell-1")
        _click(fr5, "mlg-cell-2")
        _click(fr5, "mlg-cell-3")
        assert not fr5.locator('[data-testid="mlg-choice-8"]').is_disabled()
        _clear_overlays(page, fr5)
        shot(page, shots_dir, "809_ipad_05_prime_sieve.png")

        # 语音通话静音门控下静默点击双通（#707/#722）
        fr5.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr5.evaluate("() => !!(window.Kit && window.Kit.voiceCallMuted)") is True
        _click(fr5, "mlg-choice-8")
        fr5.wait_for_function("() => window.__mathLabG35 && window.__mathLabG35.getState().roundIdx >= 1", timeout=8000)
        fr5.locator('[data-testid="mlg-cell-5"]').wait_for(state="visible", timeout=5000)

        # 轮 2（1~30）：点 1, 2, 3, 5 -> 10 个质数
        for cid in ("mlg-cell-1", "mlg-cell-2", "mlg-cell-3", "mlg-cell-5"):
            _click(fr5, cid)
        _click(fr5, "mlg-choice-10")
        fr5.wait_for_function("() => window.__mathLabG35 && window.__mathLabG35.getState().roundIdx >= 2", timeout=8000)
        fr5.locator('[data-testid="mlg-cell-7"]').wait_for(state="visible", timeout=5000)

        # 轮 3（1~50）：点 1, 2, 3, 5, 7 -> 最大质数 47
        for cid in ("mlg-cell-1", "mlg-cell-2", "mlg-cell-3", "mlg-cell-5", "mlg-cell-7"):
            _click(fr5, cid)
        _click(fr5, "mlg-choice-47")
        fr5.wait_for_function("() => window.__mathLabG35 && window.__mathLabG35.getState().completed === true", timeout=8000)
        assert fr5.evaluate("() => window.__mathLabG35.getState().completed") is True

        _assert_clean_logs(page, "mlg-ipad-809")
    finally:
        close_page(page)


def test_math_lab_g35_mobile_portrait_and_xss_security(server, browser, shots_dir):
    """手机窄屏（390×844）：验证多教具零错位溢出（含大网格与双侧方程天平）及 XSS 注入 0 执行安全防线。"""
    page = open_page(browser, server, 390, 844, "mlg-mobile-809")
    try:
        goto_ready(page, server["base_url"])

        # 手机窄屏实测 1：双侧未知数等式天平（mlg-g5-eq-03: 3x + 4 = x + 14）
        open_lesson(page, "mlg-g5-eq-03", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 390, 844, "mlg-eq-mobile")
        _assert_iframe_no_overflow(fr1, "mlg-eq-mobile")
        _click(fr1, "mlg-eq-num-1")
        _click(fr1, "mlg-eq-op-sub_x")
        _click(fr1, "mlg-eq-num-4")
        _click(fr1, "mlg-eq-op-sub_const")
        _click(fr1, "mlg-eq-num-2")
        _click(fr1, "mlg-eq-op-div_both")
        assert fr1.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x = 5"
        assert not fr1.locator('[data-testid="mlg-choice-5"]').is_disabled()
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "809_mobile_01_equation_both_sides.png")

        # 手机窄屏实测 2：双色因数网 GCD（mlg-g5-prime-03）
        open_lesson(page, "mlg-g5-prime-03", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 390, 844, "mlg-gcd-mobile")
        _assert_iframe_no_overflow(fr2, "mlg-gcd-mobile")
        _click(fr2, "mlg-gcd-mark-a")
        _click(fr2, "mlg-gcd-mark-b")
        assert not fr2.locator('[data-testid="mlg-choice-6"]').is_disabled()
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "809_mobile_02_gcd_grid.png")

        # 安全实测：通过 stage.command 注入含 XSS payload 的模板参数，确认零脚本执行
        xss_payload = '<img src=x onerror="window.__xss809=1"><script>window.__xss809=2</script>'
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "math_lab_g35",
                "args": {
                    "mode": "area_distributive",
                    "title": xss_payload,
                    "rounds": [
                        {
                            "subtype": "merge_factor",
                            "prompt": xss_payload,
                            "a": 6,
                            "b": 7,
                            "c": 3,
                            "sign": "+",
                            "answer": 60,
                            "choices": [54, 60, 66],
                            "formula": "6×(7+3) = 60",
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        assert res["status"] == 200
        fr_xss = active_frame(page, '[data-testid="math-lab-g35"]')
        # negative-window: 确认恶意 XSS payload 350ms 内 0 执行
        page.wait_for_timeout(350)
        xss_hit_frame = fr_xss.evaluate("() => window.__xss809 || null")
        xss_hit_top = page.evaluate("() => window.__xss809 || null")
        assert xss_hit_frame is None and xss_hit_top is None, f"XSS 被执行: frame={xss_hit_frame}, top={xss_hit_top}"
        prompt_text = fr_xss.locator('[data-testid="prompt"]').inner_text()
        assert "<img" in prompt_text, "XSS 字符串应按纯文本安全展示"

        _assert_clean_logs(page, "mlg-mobile-809")
    finally:
        close_page(page)


def test_math_lab_g35_equation_tilt_reset_preserves_dom_and_clicks(server, browser, shots_dir):
    """目标 #1039 回归：等式天平非法操作 420ms 复平定时回调不得销毁重建按钮 DOM 或吞掉后续点击。"""
    import time as _time

    page = open_page(browser, server, 1024, 768, "mlg-tilt-race-1039")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "mlg-g5-eq-02", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="math-lab-g35"]')
        assert_layout(page, 1024, 768, "mlg-tilt-race-1039")

        # 场景 1：仅触发单边失衡，天平先倾斜 (-9°) 并在 ~420ms 后自动归平 (0°)，归平过程不得销毁重建数字芯片 DOM
        _click(fr, "mlg-eq-bad-one-side")
        tilted = fr.evaluate(
            """() => {
                const g = document.querySelector('.mlg-svg-wrap svg g');
                window.__btn3Scene1 = document.querySelector('[data-testid="mlg-eq-num-3"]');
                return {
                    transform: g ? g.getAttribute('transform') : null,
                    hasBtn: !!(window.__btn3Scene1 && window.__btn3Scene1.isConnected),
                };
            }"""
        )
        assert tilted["hasBtn"] is True
        assert tilted["transform"] and "rotate(-9" in tilted["transform"], f"单边失衡应触发天平左倾: {tilted}"

        fr.wait_for_function(
            """() => {
                const g = document.querySelector('.mlg-svg-wrap svg g');
                return !!(g && g.getAttribute('transform') === 'rotate(0 280 82)');
            }""",
            timeout=3000,
        )
        after_auto_reset = fr.evaluate(
            """() => {
                const cur = document.querySelector('[data-testid="mlg-eq-num-3"]');
                return {
                    stillConnected: !!(window.__btn3Scene1 && window.__btn3Scene1.isConnected),
                    sameNode: cur === window.__btn3Scene1,
                };
            }"""
        )
        assert after_auto_reset["stillConnected"] and after_auto_reset["sameNode"], (
            f"420ms 天平自动复平不应销毁重建数字按钮 DOM: {after_auto_reset}"
        )

        # 场景 2：420ms 窗口内执行合法操作（÷2 -> x + 3 = 7），旧复平定时器必须被取消；
        # 跨 420ms 边界的真实按压点击按钮 5 必须生效且既有按钮 DOM 不被销毁
        _click(fr, "mlg-reset-tool")
        fr.locator('[data-testid="mlg-eq-expr"]').wait_for(state="visible", timeout=5000)

        _click(fr, "mlg-eq-bad-one-side")
        t_bad = _time.monotonic()
        _click(fr, "mlg-eq-num-2")
        _click(fr, "mlg-eq-op-div_both")
        assert fr.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x + 3 = 7"

        fr.evaluate(
            """() => {
                window.__btn3Scene2 = document.querySelector('[data-testid="mlg-eq-num-3"]');
                window.__btn5Scene2 = document.querySelector('[data-testid="mlg-eq-num-5"]');
            }"""
        )
        elapsed_ms = (_time.monotonic() - t_bad) * 1000.0
        # 尽量在 420ms 复平边界前按下，按住跨过 420ms 后抬起，模拟真实用户点击跨越定时器窗口
        pre_down_ms = max(0, int(350 - elapsed_ms))
        if pre_down_ms > 0:
            # negative-window: 定位到 420ms 旧定时器边界前，以验证边界内按压点击不被销毁或吞掉
            page.wait_for_timeout(pre_down_ms)
        box = fr.locator('[data-testid="mlg-eq-num-5"]').bounding_box()
        assert box is not None
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(cx, cy)
        page.mouse.down()
        # negative-window: 持续按压 140ms 跨越 420ms 旧定时器到期点，验证按钮 DOM 稳定且不吞点击
        page.wait_for_timeout(140)
        page.mouse.up()

        post_click = fr.evaluate(
            """() => {
                const active = document.querySelector('.eq-num-chip.active');
                return {
                    activeText: active ? active.textContent.trim() : null,
                };
            }"""
        )
        assert post_click["activeText"] == "5", f"跨 420ms 边界点击数字 5 被吞掉: {post_click}"
        # 再做一次不触发点击的纯观察：单边失衡 -> ÷2 -> 等待超过 420ms -> mlg-eq-num-3 节点不得被旧定时器销毁
        _click(fr, "mlg-reset-tool")
        fr.locator('[data-testid="mlg-eq-expr"]').wait_for(state="visible", timeout=5000)
        _click(fr, "mlg-eq-bad-one-side")
        _click(fr, "mlg-eq-num-2")
        _click(fr, "mlg-eq-op-div_both")
        assert fr.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x + 3 = 7"
        fr.evaluate("() => { window.__btn3Scene3 = document.querySelector('[data-testid=\"mlg-eq-num-3\"]'); }")
        # negative-window: 等待 520ms 覆盖完整 420ms 过期定时器窗口，验证无后台 DOM 重建
        page.wait_for_timeout(520)
        post_wait = fr.evaluate(
            """() => {
                const cur3 = document.querySelector('[data-testid="mlg-eq-num-3"]');
                return {
                    stillConnected: !!(window.__btn3Scene3 && window.__btn3Scene3.isConnected),
                    sameNode: cur3 === window.__btn3Scene3,
                };
            }"""
        )
        assert post_wait["stillConnected"] and post_wait["sameNode"], (
            f"合法操作后 420ms 残留定时器仍销毁重建了数字按钮 DOM: {post_wait}"
        )

        # 继续完成本轮化简验证交互闭环完好
        _click(fr, "mlg-eq-num-3")
        _click(fr, "mlg-eq-op-sub_const")
        assert fr.locator('[data-testid="mlg-eq-expr"]').inner_text().strip() == "x = 4"
        assert not fr.locator('[data-testid="mlg-choice-4"]').is_disabled()
        _clear_overlays(page, fr)
        shot(page, shots_dir, "1039_ipad_equation_tilt_stable.png")
        _assert_clean_logs(page, "mlg-tilt-race-1039")
    finally:
        close_page(page)
