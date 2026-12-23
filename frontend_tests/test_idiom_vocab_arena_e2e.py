"""目标 #801 全链路 Playwright 真实浏览器 E2E 测试（查字典小侦探与词语成语擂台：四大玩法 + 双视口 + 懒加载 + 过关通知与记星 + 语音静音门控 + XSS 安全实测）。"""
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
      clientId: "cl_test801",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2348,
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
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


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
    page.wait_for_timeout(150)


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


def test_lazy_loading_no_preload_idiom_vocab_arena_on_home(server, browser):
    """首页首屏绝不预加载 /templates/idiom_vocab_arena.html；点进关卡后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-801")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/idiom_vocab_arena.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/idiom_vocab_arena.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "iva-g2-pinyin-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="idiom-vocab-arena"]')
        assert any("/templates/idiom_vocab_arena.html" in u for u in req_urls), "进关后应按需加载 idiom_vocab_arena.html"
        _assert_clean_logs(page, "lazy-801")
    finally:
        close_page(page)


def test_idiom_vocab_arena_four_modes_ipad_landscape_with_notify_stars_and_voice_gate(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整通关音序查字典、部首查字典工坊、多音字变声剧场与褒贬成语擂台 4 大玩法 + 过关通知/记星/语音门控。"""
    page = open_page(browser, server, 1024, 768, "iva-ipad-801")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 音序查字典小侦探：iva-g2-pinyin-01（4 回合） ----------
        open_lesson(page, "iva-g2-pinyin-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        assert_layout(page, 1024, 768, "iva-pinyin-ipad")
        _assert_iframe_no_overflow(fr1, "iva-pinyin-ipad")

        # 验证主动朗读通道（#707/#722）
        _click(fr1, "iva-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1 and demo_emits[-1][1].get("userInitiated") is True

        pinyin_steps = [
            ("C", "cheng", "m1"),
            ("N", "nuan", "m1"),
            ("L", "lang", "m1"),
            ("W", "wang", "m2"),
        ]
        for idx, (letter, syl, mid) in enumerate(pinyin_steps):
            if idx > 0:
                fr1.wait_for_function(
                    f"() => window.__idiomVocabArena && window.__idiomVocabArena.getState().roundIdx === {idx}",
                    timeout=8000,
                )
            _wait(fr1, f"iva-letter-{letter}")
            if idx == 0:
                _clear_overlays(page, fr1)
                shot(page, shots_dir, "801-01-pinyin-dict-ipad.png")
            _click(fr1, f"iva-letter-{letter}")
            _wait(fr1, f"iva-syl-{syl}")
            _click(fr1, f"iva-syl-{syl}")
            _wait(fr1, f"iva-meaning-{mid}")
            _click(fr1, f"iva-meaning-{mid}")

        fr1.wait_for_function("() => window.__idiomVocabArena && window.__idiomVocabArena.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        assert page.evaluate("() => (window.__sdkNotifyPushes || []).length") == 1

        # ---------- 2) 部首查字典工坊：iva-g2-radical-01（4 回合，含放大镜检字） ----------
        open_lesson(page, "iva-g2-radical-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr2, "iva-radical-ipad")

        radical_steps = [
            ("氵", 10, "溪", "m1"),
            ("木", 4, "枫", "m1"),
            ("亻", 7, "信", "m2"),
            ("讠", 4, "论", "m1"),
        ]
        for idx, (rad, rem, ch, mid) in enumerate(radical_steps):
            if idx > 0:
                fr2.wait_for_function(
                    f"() => window.__idiomVocabArena && window.__idiomVocabArena.getState().roundIdx === {idx}",
                    timeout=8000,
                )
            fr2.locator(f'[data-radical="{rad}"]').first.wait_for(state="visible", timeout=8000)
            fr2.locator(f'[data-radical="{rad}"]').first.click(force=True)
            _wait(fr2, f"iva-stroke-{rem}")
            if idx == 0:
                _clear_overlays(page, fr2)
                shot(page, shots_dir, "801-02-radical-dict-ipad.png")
            _click(fr2, f"iva-stroke-{rem}")
            _wait(fr2, f"iva-index-{ch}")
            _click(fr2, f"iva-index-{ch}")
            _wait(fr2, f"iva-meaning-{mid}")
            _click(fr2, f"iva-meaning-{mid}")

        fr2.wait_for_function("() => window.__idiomVocabArena && window.__idiomVocabArena.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 2", timeout=6000)

        # ---------- 3) 多音字变声剧场：iva-g2-polyphone-01（含通话静音门控静默点击双通） ----------
        open_lesson(page, "iva-g2-polyphone-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr3, "iva-polyphone-ipad")

        # 模拟通话中静音门控（#707/#722），验证静默点击仍可顺畅通关
        fr3.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr3.evaluate("() => !!window.__kidsVoiceCallMuted") is True

        for idx in range(4):
            if idx > 0:
                fr3.wait_for_function(
                    f"() => window.__idiomVocabArena && window.__idiomVocabArena.getState().roundIdx === {idx}",
                    timeout=8000,
                )
            _wait(fr3, "iva-reading-r1")
            if idx == 0:
                _clear_overlays(page, fr3)
                shot(page, shots_dir, "801-03-polyphone-theater-ipad.png")
            _click(fr3, "iva-scene-s1")
            _click(fr3, "iva-reading-r1")
            _click(fr3, "iva-scene-s2")
            _click(fr3, "iva-reading-r2")

        fr3.wait_for_function("() => window.__idiomVocabArena && window.__idiomVocabArena.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 3", timeout=6000)

        # ---------- 4) 词语成语擂台（G5 褒贬感情色彩双步对决）：iva-g5-context-01 ----------
        open_lesson(page, "iva-g5-context-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr4, "iva-arena-ipad")

        tone_steps = [
            ("足智多谋", "positive"),
            ("处心积虑", "negative"),
            ("鞠躬尽瘁", "positive"),
            ("结果", "neutral"),
        ]
        for idx, (word, tone) in enumerate(tone_steps):
            if idx > 0:
                fr4.wait_for_function(
                    f"() => window.__idiomVocabArena && window.__idiomVocabArena.getState().roundIdx === {idx}",
                    timeout=8000,
                )
            fr4.locator(f'[data-word="{word}"]').first.wait_for(state="visible", timeout=8000)
            fr4.locator(f'[data-word="{word}"]').first.click(force=True)
            _wait(fr4, f"iva-tone-{tone}")
            if idx == 0:
                _clear_overlays(page, fr4)
                shot(page, shots_dir, "801-04-vocab-arena-tone-ipad.png")
            _click(fr4, f"iva-tone-{tone}")

        fr4.wait_for_function("() => window.__idiomVocabArena && window.__idiomVocabArena.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 4", timeout=6000)
        assert page.evaluate("() => (window.__sdkNotifyPushes || []).length") == 4

        # 验证 4 关均已落库记星（#714）
        pid = get_state(page)["profileId"]
        done_rows = db_rows(
            server["db_path"],
            "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id IN ('iva-g2-pinyin-01','iva-g2-radical-01','iva-g2-polyphone-01','iva-g5-context-01')",
            (pid,),
        )
        assert {r["lesson_id"] for r in done_rows} == {
            "iva-g2-pinyin-01", "iva-g2-radical-01", "iva-g2-polyphone-01", "iva-g5-context-01"
        }
        assert sum(r["stars"] for r in done_rows) >= 8, f"4 关通关后星星落库异常: {done_rows}"
        _assert_clean_logs(page, "iva-ipad-801")
    finally:
        close_page(page)


def test_idiom_vocab_arena_mobile_narrow_viewport_chain_scale_and_xss_safety(server, browser, shots_dir):
    """手机窄屏（390×844）：通关成语接龙灯笼桥、实测近反义词天平零溢出，并实测 XSS 载荷无执行。"""
    page = open_page(browser, server, 390, 844, "iva-mobile-801")
    try:
        goto_ready(page, server["base_url"])

        # 1. 手机窄屏通关 G3 成语接龙灯笼桥（iva-g3-chain-01）
        open_lesson(page, "iva-g3-chain-01", '[data-testid="stage-iframe"]')
        fr_m1 = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        assert_layout(page, 390, 844, "iva-chain-mobile")
        _assert_iframe_no_overflow(fr_m1, "iva-chain-mobile")

        chain_answers = [
            ["香飘十里", "里应外合"],
            ["意气风发", "发奋图强"],
            ["丽日蓝天", "天高云淡"],
            ["呆若木鸡", "鸡飞狗跳"],
        ]
        for idx, steps in enumerate(chain_answers):
            if idx > 0:
                fr_m1.wait_for_function(
                    f"() => window.__idiomVocabArena && window.__idiomVocabArena.getState().roundIdx === {idx}",
                    timeout=8000,
                )
            for s_idx, idiom in enumerate(steps):
                fr_m1.locator(f'[data-idiom="{idiom}"]').first.wait_for(state="visible", timeout=8000)
                if idx == 0 and s_idx == 0:
                    _clear_overlays(page, fr_m1)
                    shot(page, shots_dir, "801-05-idiom-chain-mobile.png")
                fr_m1.locator(f'[data-idiom="{idiom}"]').first.click(force=True)

        fr_m1.wait_for_function("() => window.__idiomVocabArena && window.__idiomVocabArena.getState().completed === true", timeout=8000)

        # 2. 手机窄屏打开近反义词天平（iva-g2-antonym-01）配对并截图验证零溢出
        open_lesson(page, "iva-g2-antonym-01", '[data-testid="stage-iframe"]')
        fr_m2 = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr_m2, "iva-scale-mobile")
        _click(fr_m2, "iva-left-p1")
        _click(fr_m2, "iva-right-p1")
        shot(page, shots_dir, "801-06-antonym-scale-mobile.png")

        # 3. XSS 安全探针：注入含 <img onerror> 与 <script> 载荷的 args，确认纯文本渲染、零脚本执行
        xss_payload = '<img src=x onerror="window.__xssPwned801=1"><script>window.__xssPwned801=2</script>'
        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "idiom_vocab_arena",
                "lesson_id": "xss-probe-801",
                "lesson_title": "XSS安全探针",
                "domain": "literacy",
                "args": {
                    "title": xss_payload,
                    "mode": "pinyin_dict",
                    "rounds": [
                        {
                            "type": "pinyin_lookup",
                            "prompt": xss_payload,
                            "target_char": "诚",
                            "context_sentence": xss_payload + "诚实守信",
                            "word": "诚实",
                            "pinyin": "chéng",
                            "phonetic_letter": "C",
                            "letter_options": ["C", "S", "Z", "H"],
                            "syllable": "cheng",
                            "syllable_options": [
                                {"syllable": "cheng", "page": 62},
                                {"syllable": "chen", "page": 59},
                                {"syllable": "ceng", "page": 48},
                            ],
                            "target_page": 62,
                            "meanings": [
                                {"id": "m1", "text": xss_payload, "example": xss_payload},
                                {"id": "m2", "text": "的确", "example": "诚然"},
                            ],
                            "correct_meaning_id": "m1",
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        fr_xss = active_frame(page, '[data-testid="idiom-vocab-arena"]')
        xss_check = fr_xss.evaluate(
            """() => ({
                pwned: window.__xssPwned801 || null,
                imgCount: document.querySelectorAll('img').length,
                promptText: (document.querySelector('[data-testid="prompt"]') || {}).textContent || ''
            })"""
        )
        assert xss_check["pwned"] is None, f"XSS 载荷意外执行: {xss_check}"
        assert xss_check["imgCount"] == 0, f"XSS 注入了 img 标签: {xss_check}"
        assert "<img src=x" in xss_check["promptText"], f"文本未按纯文本渲染: {xss_check}"

        _assert_clean_logs(page, "iva-mobile-801")
    finally:
        close_page(page)
