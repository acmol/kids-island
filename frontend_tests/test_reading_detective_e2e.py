"""目标 #845 全链路 Playwright 真实浏览器 E2E 测试（阅读策略小侦探：4 大策略模式 + 双视口 + 懒加载 + 过关通知与记星 + #821 音频仲裁兼容 + XSS 安全实测）。"""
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
      clientId: "cl_test845",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2464,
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


def test_lazy_loading_no_preload_reading_detective_on_home(server, browser):
    """首页首屏绝不预加载 /templates/reading_detective.html；点进关卡后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-845")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/reading_detective.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/reading_detective.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "rd-g3-predict-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="reading-detective"]')
        assert any("/templates/reading_detective.html" in u for u in req_urls), "进关后应按需加载 reading_detective.html"
        _assert_clean_logs(page, "lazy-845")
    finally:
        close_page(page)


def test_reading_detective_four_modes_ipad_landscape_notify_stars_and_audio_arbiter(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 4 大阅读策略模式互动 + #713 通关回调 + #714 SQLite 记星 + #821 音频仲裁兼容。"""
    page = open_page(browser, server, 1024, 768, "rd-ipad-845")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 预测小侦探（G3）：rd-g3-predict-01（完整通关 2 轮 + #713 通知 + #714 记星 + #821 音频仲裁） ----------
        open_lesson(page, "rd-g3-predict-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="reading-detective"]')
        assert_layout(page, 1024, 768, "rd-predict-ipad")
        _assert_iframe_no_overflow(fr1, "rd-predict-ipad")

        # 未圈齐线索前预测选项必须锁定
        assert fr1.locator('[data-testid="rd-opt-a"]').is_disabled()

        # 验证 #821 音频仲裁委托通道（朗读触发 stage.demo_speak）
        _click(fr1, "rd-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1, "主动朗读应经 #821 音频仲裁通道发送 stage.demo_speak"

        # 第 1 轮：分段展开 -> 放大镜圈出 0, 1 线索 -> 截图 -> 预测 a -> 揭晓后续
        _click(fr1, "rd-predict-unlock")
        _click(fr1, "rd-sent-0")
        _click(fr1, "rd-sent-1")
        assert not fr1.locator('[data-testid="rd-opt-a"]').is_disabled()
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "845_ipad_01_predict_clue.png")
        _click(fr1, "rd-opt-a")
        fr1.locator('[data-testid="rd-reveal-box"]').wait_for(state="visible", timeout=4000)
        page.wait_for_timeout(1050)

        # 第 2 轮：风筝纸条（线索 1, 2 -> 预测 a 通关）
        _click(fr1, "rd-predict-unlock")
        _click(fr1, "rd-sent-1")
        _click(fr1, "rd-sent-2")
        _click(fr1, "rd-opt-a")

        # 验证 #713 通关通知 + #714 SQLite 记星
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        notifies = page.evaluate("() => window.__sdkNotifyPushes")
        assert any("游戏结束" in n["summary"] or "通关" in n["summary"] for n in notifies), notifies
        st_pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id='rd-g3-predict-01'", (st_pid,))
        assert len(rows) >= 1 and rows[0]["stars"] >= 1, f"SQLite 未记录通关星星: {rows}"

        # ---------- 2) 提问批注本（G4）：rd-g4-question-01 ----------
        open_lesson(page, "rd-g4-question-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="reading-detective"]')
        assert_layout(page, 1024, 768, "rd-question-ipad")
        _assert_iframe_no_overflow(fr2, "rd-question-ipad")
        assert fr2.locator('[data-testid="rd-best-q1"]').is_disabled()

        # 贴便签 1（写法提问 -> 句 0），贴便签 2（内容提问 -> 句 2）
        _click(fr2, "rd-cat-craft")
        _click(fr2, "rd-sent-0")
        _click(fr2, "rd-cat-content")
        _click(fr2, "rd-sent-2")
        assert not fr2.locator('[data-testid="rd-best-q1"]').is_disabled()
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "845_ipad_02_question_note.png")
        _click(fr2, "rd-best-q1")
        page.wait_for_timeout(1000)

        # ---------- 3) 速读追光灯（G5）：rd-g5-speed-01 ----------
        open_lesson(page, "rd-g5-speed-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="reading-detective"]')
        assert_layout(page, 1024, 768, "rd-speed-ipad")
        _assert_iframe_no_overflow(fr3, "rd-speed-ipad")
        assert fr3.locator('[data-testid="rd-sq-q1-opt-a"]').is_disabled()

        _click(fr3, "rd-speed-start")
        _click(fr3, "rd-speed-next")
        _click(fr3, "rd-speed-next")
        _click(fr3, "rd-speed-next")
        _click(fr3, "rd-speed-done")
        assert not fr3.locator('[data-testid="rd-sq-q1-opt-a"]').is_disabled()
        _click(fr3, "rd-sq-q1-opt-a")
        _click(fr3, "rd-sq-q2-opt-b")
        fr3.locator('[data-testid="rd-speed-metrics"]').wait_for(state="visible", timeout=4000)
        fr3.locator('[data-testid="rd-speed-metrics"]').scroll_into_view_if_needed()
        metrics_txt = fr3.locator('[data-testid="rd-speed-metrics"]').inner_text()
        assert "字/分" in metrics_txt and "100%" in metrics_txt, metrics_txt
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "845_ipad_03_speed_spotlight.png")
        page.wait_for_timeout(950)

        # ---------- 4) 说明方法解剖台（G3–G5）：rd-g3-expo-01（点贴徽章 + 中心句 + #821 静音门控双通） ----------
        open_lesson(page, "rd-g3-expo-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="reading-detective"]')
        assert_layout(page, 1024, 768, "rd-expo-ipad")
        _assert_iframe_no_overflow(fr4, "rd-expo-ipad")

        _click(fr4, "rd-badge-list_numbers")
        _click(fr4, "rd-expo-sent-1")
        _click(fr4, "rd-badge-compare")
        _click(fr4, "rd-expo-sent-2")
        _click(fr4, "rd-badge-metaphor")
        _click(fr4, "rd-expo-sent-3")
        fr4.locator('[data-testid="rd-center-banner"]').wait_for(state="visible", timeout=4000)
        _clear_overlays(page, fr4)
        shot(page, shots_dir, "845_ipad_04_expository_lab.png")

        # 验证语音通话静音门控下静默点击依然顺畅通关（#821/#837 兼容）
        fr4.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr4.evaluate("() => !!(window.Kit && window.Kit.voiceCallMuted)") is True
        _click(fr4, "rd-center-sent-0")
        page.wait_for_timeout(1050)

        # 第 2 轮（变色龙）通关确认 completed === true
        _click(fr4, "rd-badge-list_numbers")
        _click(fr4, "rd-expo-sent-1")
        _click(fr4, "rd-badge-compare")
        _click(fr4, "rd-expo-sent-2")
        _click(fr4, "rd-badge-metaphor")
        _click(fr4, "rd-expo-sent-3")
        _click(fr4, "rd-center-sent-0")
        page.wait_for_timeout(500)
        assert fr4.evaluate("() => window.__readingDetective.getState().completed") is True

        _assert_clean_logs(page, "rd-ipad-845")
    finally:
        close_page(page)


def test_reading_detective_mobile_portrait_and_xss_security(server, browser, shots_dir):
    """手机窄屏（390×844）：验证多模式零错位溢出、完整动手交互及 XSS 注入 0 执行安全防线。"""
    page = open_page(browser, server, 390, 844, "rd-mobile-845")
    try:
        goto_ready(page, server["base_url"])

        # 手机窄屏实测 1：五年级四大名著思辨速读（rd-g5-speed-04）
        open_lesson(page, "rd-g5-speed-04", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="reading-detective"]')
        assert_layout(page, 390, 844, "rd-speed-mobile")
        _assert_iframe_no_overflow(fr1, "rd-speed-mobile")
        _click(fr1, "rd-speed-start")
        _click(fr1, "rd-speed-next")
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "845_mobile_01_speed_classics.png")

        # 手机窄屏实测 2：四年级段尾中心句说明解剖台（rd-g4-expo-04）
        open_lesson(page, "rd-g4-expo-04", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="reading-detective"]')
        assert_layout(page, 390, 844, "rd-expo-mobile")
        _assert_iframe_no_overflow(fr2, "rd-expo-mobile")
        _click(fr2, "rd-badge-metaphor")
        _click(fr2, "rd-expo-sent-0")
        _click(fr2, "rd-badge-list_numbers")
        _click(fr2, "rd-expo-sent-1")
        _click(fr2, "rd-badge-give_example")
        _click(fr2, "rd-expo-sent-2")
        fr2.locator('[data-testid="rd-center-banner"]').wait_for(state="visible", timeout=4000)
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "845_mobile_02_expository_lab.png")

        # 安全实测：通过 stage.show 注入含 XSS payload 的模板参数，确认零脚本执行
        xss_payload = '<img src=x onerror="window.__xss845=1"><script>window.__xss845=2</script>'
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "reading_detective",
                "args": {
                    "mode": "predict_clue",
                    "title": xss_payload,
                    "rounds": [
                        {
                            "prompt": xss_payload,
                            "story_title": xss_payload,
                            "paragraphs": [xss_payload, "第二段普通文本。"],
                            "clue_indices": [0],
                            "clue_note": xss_payload,
                            "question": xss_payload,
                            "options": [
                                {"id": "a", "text": xss_payload},
                                {"id": "b", "text": "选项二"},
                                {"id": "c", "text": "选项三"},
                            ],
                            "answer_id": "a",
                            "reveal_text": xss_payload,
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        assert res["status"] == 200
        fr_xss = active_frame(page, '[data-testid="reading-detective"]')
        page.wait_for_timeout(350)
        xss_hit_frame = fr_xss.evaluate("() => window.__xss845 || null")
        xss_hit_top = page.evaluate("() => window.__xss845 || null")
        assert xss_hit_frame is None and xss_hit_top is None, f"XSS 被执行: frame={xss_hit_frame}, top={xss_hit_top}"
        prompt_text = fr_xss.locator('[data-testid="prompt"]').inner_text()
        assert "<img" in prompt_text, "XSS 字符串应按纯文本安全展示"

        _assert_clean_logs(page, "rd-mobile-845")
    finally:
        close_page(page)
