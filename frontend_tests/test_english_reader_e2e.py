"""目标 #844 全链路 Playwright 真实浏览器 E2E 测试：
分级英语互动绘本馆（双视口 1024×768 & 390×844 + 懒加载 + 逐句点读高亮 + 低段图词/高段英英词卡与词本
+ 3 类情景微任务 + 通关 #713 通知与 #714 SQLite 记星 + #821/#837 单一音频仲裁兼容 + XSS 安全实测）。
"""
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
      clientId: "cl_test844",
      async init() {
        window.__sdkEmitVoiceState = opts.onVoiceState || null;
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2462,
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


def test_lazy_loading_no_preload_english_reader_on_home(server, browser):
    """首页首屏绝不预加载 /templates/english_reader.html；进关后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-844")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/english_reader.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/english_reader.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "er-g1-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="english-reader"]')
        assert any("/templates/english_reader.html" in u for u in req_urls), "进关后应按需加载 english_reader.html"
        _assert_clean_logs(page, "lazy-844")
    finally:
        close_page(page)


def test_english_reader_g1_and_g5_ipad_landscape_full_flow_stars_and_arbiter(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 G1 低段图词绘本 + G5 高段英英科普绘本、三类互动、#713/#714 通关记星与 #821/#837 音频仲裁兼容。"""
    page = open_page(browser, server, 1024, 768, "er-ipad-844")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) G1 RAZ D《阳光公园野餐》：翻页、逐句点读高亮、低段图词卡与单词本、3 类互动、通关记星 ----------
        open_lesson(page, "er-g1-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="english-reader"]')
        assert_layout(page, 1024, 768, "er-g1-ipad")
        _assert_iframe_no_overflow(fr1, "er-g1-ipad")

        # 确认分级徽章与题材标签
        assert "G1 · RAZ D · 180L" in fr1.locator('[data-testid="er-level-badge"]').text_content()
        assert "原创故事" in fr1.locator('[data-testid="er-genre-badge"]').text_content()

        # 逐句点读触发逐词高亮
        _click(fr1, "er-sent-play-0")
        page.wait_for_timeout(140)
        assert fr1.locator('[data-testid="er-sent-0"].playing').count() >= 1
        shot(page, shots_dir, "er-g1-read-ipad.png")

        # 点击核心词 sunny 打开低段图词对应卡片，收入个人单词本
        _click(fr1, "er-focus-word-sunny")
        _wait(fr1, "er-word-modal")
        assert "低段·图词对应" in fr1.locator('[data-testid="er-word-tier"]').text_content()
        _click(fr1, "er-word-save")
        assert "词本 (1)" in fr1.locator('[data-testid="er-wordbook-btn"]').text_content()
        shot(page, shots_dir, "er-g1-wordcard-ipad.png")
        _click(fr1, "er-word-close")

        # 翻到第 2 页、第 3 页再进入情景闯关
        _click(fr1, "er-next-page")
        assert "2 / 3" in fr1.locator('[data-testid="er-page-indicator"]').text_content()
        _click(fr1, "er-next-page")
        assert "3 / 3" in fr1.locator('[data-testid="er-page-indicator"]').text_content()
        _click(fr1, "er-start-tasks")

        # 任务 1：scene_fill（未填前动效为 false，填对后触发 sun_glow 动效 true）
        _wait(fr1, "er-task-scene_fill")
        assert fr1.locator('[data-testid="er-task-svg"]').get_attribute("data-effect-active") == "false"
        _click(fr1, "er-fill-opt-sunny")
        page.wait_for_timeout(160)
        assert fr1.locator('[data-testid="er-task-svg"]').get_attribute("data-effect-active") == "true"
        shot(page, shots_dir, "er-g1-scene-fill-ipad.png")
        _click(fr1, "er-task-next")

        # 任务 2：story_match（听读找图）
        _wait(fr1, "er-task-story_match")
        _click(fr1, "er-match-opt-m1")
        _click(fr1, "er-task-next")

        # 任务 3：speak_echo（通过 stage.act('voice_answer') 模拟真实语音跟读命中）
        _wait(fr1, "er-task-speak_echo")
        res_va = push_command(page, {
            "op": "stage.act",
            "action": "voice_answer",
            "payload": {"text": "We share sweet apples with our happy puppy"},
        })
        assert res_va["status"] == 200
        page.wait_for_timeout(360)
        _click(fr1, "er-task-next")

        # 断言通关庆祝卡 + #713 通关通知 + #714 SQLite 记星
        _wait(fr1, "er-done-card")
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        st_pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars, score FROM results WHERE profile_id=? AND lesson_id='er-g1-01'", (st_pid,))
        assert len(rows) >= 1 and rows[0]["stars"] == 3 and rows[0]["score"] == 100, f"SQLite 记星异常: {rows}"

        notifies = page.evaluate("() => window.__sdkNotifyPushes || []")
        assert any("游戏结束" in n["summary"] or "阳光公园野餐" in n["summary"] for n in notifies), f"#713 通关通知缺失: {notifies}"
        _clear_overlays(page, fr1)

        # ---------- 2) G5 RAZ R《火星上的太阳能漫游车》：高段英英微释义+词性、story_order 排序、静音兜底通关 ----------
        open_lesson(page, "er-g5-01", '[data-testid="stage-iframe"]')
        fr5 = active_frame(page, '[data-testid="english-reader"]')
        assert_layout(page, 1024, 768, "er-g5-ipad")
        _assert_iframe_no_overflow(fr5, "er-g5-ipad")
        assert "G5 · RAZ R · 740L" in fr5.locator('[data-testid="er-level-badge"]').text_content()
        assert "非虚构科普" in fr5.locator('[data-testid="er-genre-badge"]').text_content()

        # 点击核心词 launch 验证高段英英微释义 + 词性
        _click(fr5, "er-focus-word-launch")
        _wait(fr5, "er-word-modal")
        assert "高段·英英释义" in fr5.locator('[data-testid="er-word-tier"]').text_content()
        assert "English Definition (v.)" in fr5.locator('[data-testid="er-word-modal"]').text_content()
        shot(page, shots_dir, "er-g5-definition-card-ipad.png")
        _click(fr5, "er-word-close")

        # 验证 #821/#837 音频仲裁兼容：通过真实 SDK onVoiceState 切入 AI 说话态，点读绘本句子不得抢声/叠音，且无已废弃的播报开关
        assert page.locator('[data-testid="voice-toggle"], #btn-voice-toggle').count() == 0
        arb_before = page.evaluate(
            """() => {
                if (typeof window.__sdkEmitVoiceState === "function") {
                    window.__sdkEmitVoiceState({ state: "speaking", detail: "ai_speaking", active: true, muted: false, explicitOff: false });
                }
                return window.__kidsIsland.getState().subtitle;
            }"""
        )
        assert arb_before["voiceCallActive"] is True and arb_before["assistantSpeaking"] is True, arb_before
        _click(fr5, "er-sent-play-0")
        page.wait_for_timeout(160)
        arb_during = page.evaluate("() => window.__kidsIsland.getState().subtitle")
        assert arb_during["activeSpeakerCount"] <= 1, f"#821 仲裁违反单一声源约束: {arb_during}"
        # 释放 AI 说话态恢复 listening
        page.evaluate(
            """() => {
                if (typeof window.__sdkEmitVoiceState === "function") {
                    window.__sdkEmitVoiceState({ state: "listening", detail: "ai_done", active: true, muted: false, explicitOff: false });
                }
            }"""
        )
        page.wait_for_timeout(160)

        # 直接切到情景闯关，跑通 scene_fill(rocket_launch) -> story_order -> speak_echo(无麦静音点选兜底)
        _click(fr5, "er-tab-tasks")
        _wait(fr5, "er-task-scene_fill")
        _click(fr5, "er-fill-opt-launch")
        assert fr5.locator('[data-testid="er-task-svg"]').get_attribute("data-effect-active") == "true"
        _click(fr5, "er-task-next")

        _wait(fr5, "er-task-story_order")
        shot(page, shots_dir, "er-g5-story-order-ipad.png")
        _click(fr5, "er-order-card-c1")
        _click(fr5, "er-order-card-c2")
        _click(fr5, "er-order-card-c3")
        _click(fr5, "er-task-next")

        _wait(fr5, "er-task-speak_echo")
        _click(fr5, "er-speak-fallback-f1")
        _click(fr5, "er-task-next")
        _wait(fr5, "er-done-card")
        page.wait_for_timeout(500)
        rows5 = db_rows(server["db_path"], "SELECT lesson_id, stars, score FROM results WHERE profile_id=? AND lesson_id='er-g5-01'", (st_pid,))
        assert len(rows5) >= 1 and rows5[0]["stars"] == 3, f"G5 SQLite 记星异常: {rows5}"

        _assert_clean_logs(page, "er-ipad-844")
    finally:
        close_page(page)


def test_english_reader_mobile_portrait_zero_overflow_and_xss_defense(server, browser, shots_dir):
    """手机竖屏（390×844）：跑通 G3 科普绘本零溢出实测 + XSS 注入零执行安全验证。"""
    page = open_page(browser, server, 390, 844, "er-mobile-844")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "er-g3-03", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="english-reader"]')
        assert_layout(page, 390, 844, "er-g3-mobile-read")
        _assert_iframe_no_overflow(fr, "er-g3-mobile-read")
        shot(page, shots_dir, "er-g3-read-mobile.png")

        # 切到情景闯关，验证手机端三类微任务均零溢出并可流畅通关
        _click(fr, "er-tab-tasks")
        _wait(fr, "er-task-scene_fill")
        assert_layout(page, 390, 844, "er-g3-mobile-fill")
        _assert_iframe_no_overflow(fr, "er-g3-mobile-fill")
        _click(fr, "er-fill-opt-vapor")
        _click(fr, "er-task-next")

        _wait(fr, "er-task-story_order")
        assert_layout(page, 390, 844, "er-g3-mobile-order")
        _assert_iframe_no_overflow(fr, "er-g3-mobile-order")
        _click(fr, "er-order-card-c1")
        _click(fr, "er-order-card-c2")
        _click(fr, "er-order-card-c3")
        _click(fr, "er-task-next")

        _wait(fr, "er-task-speak_echo")
        assert_layout(page, 390, 844, "er-g3-mobile-speak")
        _assert_iframe_no_overflow(fr, "er-g3-mobile-speak")
        shot(page, shots_dir, "er-g3-speak-mobile.png")
        _click(fr, "er-speak-fallback-f1")
        _click(fr, "er-task-next")
        _wait(fr, "er-done-card")
        _clear_overlays(page, fr)

        # XSS 真实浏览器安全验证：通过 stage.show 推送恶意脚本载荷，断言绝不执行
        xss_payload = "<img src=x onerror=window.__xssHit=1>"
        res_xss = push_command(page, {
            "op": "stage.show",
            "kind": "template",
            "template": "english_reader",
            "lesson_id": "xss-probe-844",
            "lesson_title": "安全探针",
            "domain": "english",
            "pack_id": "island",
            "args": {
                "book_id": "xss-probe",
                "title": xss_payload,
                "title_cn": xss_payload,
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G1",
                "raz_level": "D",
                "lexile": "180L",
                "curriculum_level": "课标预备级",
                "vocab_tier": "picture",
                "cover_scene": "park_picnic",
                "pages": [
                    {
                        "id": "p1",
                        "scene": "park_picnic",
                        "caption_cn": xss_payload,
                        "sentences": [{"id": "p1s1", "en": f"Sunny {xss_payload} morning.", "cn": xss_payload, "focus_words": ["sunny"]}],
                    }
                ],
                "vocab": [
                    {"word": "sunny", "ipa": "/s/", "pos": "adj.", "cn": xss_payload, "en_def": xss_payload, "icon": "sun:yellow", "example": xss_payload}
                ],
                "tasks": [
                    {
                        "type": "scene_fill", "id": "t1", "prompt_cn": xss_payload, "scene": "park_picnic", "effect": "sun_glow",
                        "sentence_parts": ["It is ", " today."], "answer": "sunny", "options": ["sunny", "rainy", "cold"],
                        "explanation_cn": xss_payload,
                    }
                ],
            },
        })
        fr_xss = active_frame(page, '[data-testid="english-reader"]')
        page.wait_for_timeout(250)
        assert fr_xss.evaluate("() => Boolean(window.__xssHit)") is False
        assert page.evaluate("() => Boolean(window.__xssHit)") is False
        assert xss_payload in fr_xss.locator('[data-testid="er-page-caption"]').text_content()

        _assert_clean_logs(page, "er-mobile-844")
    finally:
        close_page(page)
