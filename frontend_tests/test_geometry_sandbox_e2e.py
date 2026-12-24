"""目标 #846 全链路 Playwright 真实浏览器 E2E 测试（几何空间沙盒：4 大几何教具交互 + 双视口 1024×768 & 390×844 零溢出 + 按需懒加载 + 通关回调记星 + 单一音频仲裁兼容 + XSS 安全实测）。"""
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
      clientId: "cl_test846",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2467,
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
    loc = fr.locator(f'.geo-choice[data-value="{val}"]').first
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
    fr.wait_for_function("() => !!(window.__geometrySandbox && window.__geometrySandbox.getState().roundState.unlocked)", timeout=6000)


def test_lazy_loading_no_preload_geometry_sandbox_on_home(server, browser):
    """首页首屏绝不预加载 /templates/geometry_sandbox.html；点进关卡后才按需请求（#737）。"""
    page = open_page(browser, server, 1024, 768, "lazy-846")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/geometry_sandbox.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/geometry_sandbox.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "geo-g4-angle-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="geo-board"]')
        assert any("/templates/geometry_sandbox.html" in u for u in req_urls), "进关后应按需加载 geometry_sandbox.html"
        _assert_clean_logs(page, "lazy-846")
    finally:
        close_page(page)


def test_geometry_sandbox_four_tools_ipad_landscape_notify_stars_and_audio_arbiter(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 4 大几何教具交互 + 通关回调记星 + 单一音频仲裁兼容。"""
    page = open_page(browser, server, 1024, 768, "geo-ipad-846")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 透明量角器与角分类仪：geo-g4-angle-01（3 轮完整通关 + #713 通知 + #714 记星 + #821 音频仲裁） ----------
        open_lesson(page, "geo-g4-angle-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 1024, 768, "geo-prot-ipad")
        _assert_iframe_no_overflow(fr1, "geo-prot-ipad")

        # 确认 #821 规范：模板不含独立播报开关，点击读题统一发 stage.demo_speak 委托父窗口 AudioArbiter
        assert fr1.locator('[data-testid="voice-toggle"]').count() == 0
        assert fr1.locator('.geo-choice[data-value="45°"]').is_disabled()
        _click(fr1, "geo-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1, "主动朗读题目应触发 stage.demo_speak 委托父窗口音频仲裁"

        # 轮 1（45°）：一键对齐透明量角器 -> 解锁 -> 截图 -> 选 45° -> 下一题
        _click(fr1, "geo-align-btn")
        _wait_unlocked(fr1)
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "846_ipad_01_protractor_measure.png")
        _click_choice(fr1, "45°")
        _click(fr1, "geo-next-btn")

        # 轮 2（60°）
        _click(fr1, "geo-align-btn")
        _wait_unlocked(fr1)
        _click_choice(fr1, "60°")
        _click(fr1, "geo-next-btn")

        # 轮 3（90°）完整通关
        _click(fr1, "geo-align-btn")
        _wait_unlocked(fr1)
        _click_choice(fr1, "90°")
        _click(fr1, "geo-next-btn")

        # 校验 #713 通关通知 + #714 SQLite 记星
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        notifies = page.evaluate("() => window.__sdkNotifyPushes")
        assert any("游戏结束" in n["summary"] or "通关" in n["summary"] for n in notifies), notifies
        st_pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id='geo-g4-angle-01'", (st_pid,))
        assert len(rows) >= 1 and rows[0]["stars"] >= 1, f"SQLite 未记录通关星星: {rows}"

        # 补充验证画角子模式（geo-g4-angle-04: 目标 45°，初始 15°）
        open_lesson(page, "geo-g4-angle-04", '[data-testid="stage-iframe"]')
        fr_draw = active_frame(page, '[data-testid="geo-board"]')
        _click(fr_draw, "geo-lock-angle-btn")
        assert fr_draw.locator('.geo-choice[data-value="45°"]').is_disabled(), "偏离容差时不得解锁答案"
        fr_draw.locator('[data-testid="geo-draw-slider"]').fill("45")
        fr_draw.locator('[data-testid="geo-draw-slider"]').dispatch_event("input")
        _click(fr_draw, "geo-lock-angle-btn")
        _wait_unlocked(fr_draw)
        assert not fr_draw.locator('.geo-choice[data-value="45°"]').is_disabled()

        # ---------- 2) 多边形面积割补拼合台：geo-g5-area-04（平行四边形沿高剪切 + 平移拼成长方形） ----------
        open_lesson(page, "geo-g5-area-04", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 1024, 768, "geo-area-ipad")
        _assert_iframe_no_overflow(fr2, "geo-area-ipad")
        assert fr2.locator('[data-testid="geo-slide-btn"]').is_disabled()
        _click(fr2, "geo-cut-btn")
        assert not fr2.locator('[data-testid="geo-slide-btn"]').is_disabled()
        _click(fr2, "geo-slide-btn")
        _wait_unlocked(fr2)
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "846_ipad_02_area_cut_fill.png")
        _click_choice(fr2, "24")
        assert "24" in fr2.locator('[data-testid="geo-note"]').inner_text()

        # ---------- 3) 3D 展开图折叠器：geo-g5-net-01（合法 1-4-1 折叠 + 非法田字格重叠检测） + 三视图 ----------
        open_lesson(page, "geo-g5-net-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 1024, 768, "geo-net3d-ipad")
        _assert_iframe_no_overflow(fr3, "geo-net3d-ipad")
        _click(fr3, "geo-fold-btn")
        _wait_unlocked(fr3)
        _click(fr3, "geo-rot-right")
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "846_ipad_03_net_3d_valid.png")
        _click_choice(fr3, "可以折成正方体")
        _click(fr3, "geo-next-btn")

        # 轮 2：田字格非法展开图 -> 折叠后检测重叠警报
        _click(fr3, "geo-fold-btn")
        _wait_unlocked(fr3)
        assert "重叠" in fr3.locator('[data-testid="geo-3d-readout"]').inner_text()
        _click_choice(fr3, "不能（面会重叠）")

        # 三视图投影灯实测（geo-g4-net-07）
        open_lesson(page, "geo-g4-net-07", '[data-testid="stage-iframe"]')
        fr_tv = active_frame(page, '[data-testid="geo-board"]')
        _click(fr_tv, "geo-view-front")
        _wait_unlocked(fr_tv)
        _click_choice(fr_tv, "4")

        # ---------- 4) 阿基米德排水体积量筒：geo-g5-vol-03（3 轮完整通关 + 语音通话静音门控） ----------
        open_lesson(page, "geo-g5-vol-03", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 1024, 768, "geo-vol-ipad")
        _assert_iframe_no_overflow(fr4, "geo-vol-ipad")
        assert fr4.locator('.geo-choice[data-value="80"]').is_disabled()
        _click(fr4, "geo-drop-btn")
        _wait_unlocked(fr4)
        assert "280" in fr4.locator('[data-testid="geo-vol-readout"]').inner_text()
        _clear_overlays(page, fr4)
        shot(page, shots_dir, "846_ipad_04_volume_water.png")

        # 语音通话静音门控兼容（#821/#837）
        fr4.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr4.evaluate("() => !!(window.Kit && window.Kit.voiceCallMuted)") is True
        _click_choice(fr4, "80")
        _click(fr4, "geo-next-btn")

        # 轮 2（120）
        _click(fr4, "geo-drop-btn")
        _wait_unlocked(fr4)
        _click_choice(fr4, "120")
        _click(fr4, "geo-next-btn")

        # 轮 3（240）完整通关
        _click(fr4, "geo-drop-btn")
        _wait_unlocked(fr4)
        _click_choice(fr4, "240")
        _click(fr4, "geo-next-btn")
        page.wait_for_timeout(300)
        assert fr4.evaluate("() => window.__geometrySandbox.getState().completed") is True

        _assert_clean_logs(page, "geo-ipad-846")
    finally:
        close_page(page)


def test_geometry_sandbox_mobile_portrait_and_xss_security(server, browser, shots_dir):
    """手机窄屏（390×844）：验证多教具零错位溢出（撕角拼平角、3D展开找对面、叠层体积）及 XSS 注入 0 执行安全防线。"""
    page = open_page(browser, server, 390, 844, "geo-mobile-846")
    try:
        goto_ready(page, server["base_url"])

        # 手机窄屏 1：三角形撕角拼平角（geo-g4-angle-06）
        open_lesson(page, "geo-g4-angle-06", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 390, 844, "geo-tri-mobile")
        _assert_iframe_no_overflow(fr1, "geo-tri-mobile")
        _click(fr1, "geo-tear-btn")
        _wait_unlocked(fr1)
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "846_mobile_01_triangle_sum.png")

        # 手机窄屏 2：3D 展开图找对面（geo-g5-net-03）
        open_lesson(page, "geo-g5-net-03", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 390, 844, "geo-net-mobile")
        _assert_iframe_no_overflow(fr2, "geo-net-mobile")
        _click(fr2, "geo-fold-btn")
        _wait_unlocked(fr2)
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "846_mobile_02_net_3d_mobile.png")

        # 手机窄屏 3：单位正方体叠层求体积（geo-g5-vol-01）
        open_lesson(page, "geo-g5-vol-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="geo-board"]')
        assert_layout(page, 390, 844, "geo-vol-mobile")
        _assert_iframe_no_overflow(fr3, "geo-vol-mobile")
        _click(fr3, "geo-fill-cubes-btn")
        _wait_unlocked(fr3)
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "846_mobile_03_volume_mobile.png")

        # 安全实测：通过 stage.command 注入含 XSS payload 的模板参数，确认零脚本执行
        xss_payload = '<img src=x onerror="window.__xss846=1"><script>window.__xss846=2</script>'
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "geometry_sandbox",
                "args": {
                    "mode": "volume_water_lab",
                    "title": xss_payload,
                    "rounds": [
                        {
                            "subtype": "water_displacement",
                            "prompt": xss_payload,
                            "capacity_ml": 500,
                            "initial_ml": 200,
                            "object_name": xss_payload,
                            "object_kind": "gem",
                            "object_volume_ml": 80,
                            "object_count": 1,
                            "ask": "object_volume",
                            "answer": "80",
                            "choices": ["60", "80", "280"],
                            "formula": "V = 280 - 200 = 80 cm3",
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        assert res["status"] == 200
        fr_xss = active_frame(page, '[data-testid="geo-board"]')
        page.wait_for_timeout(350)
        xss_hit_frame = fr_xss.evaluate("() => window.__xss846 || null")
        xss_hit_top = page.evaluate("() => window.__xss846 || null")
        assert xss_hit_frame is None and xss_hit_top is None, f"XSS 被执行: frame={xss_hit_frame}, top={xss_hit_top}"
        prompt_text = fr_xss.locator('[data-testid="geo-prompt"]').inner_text()
        assert "<img" in prompt_text, "XSS 字符串应按纯文本安全展示"

        _assert_clean_logs(page, "geo-mobile-846")
    finally:
        close_page(page)
