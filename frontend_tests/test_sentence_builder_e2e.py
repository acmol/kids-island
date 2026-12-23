"""目标 #800 全链路 Playwright 真实浏览器 E2E 测试（句型语法医院与词块造句火车：四大玩法 + 双视口 + 懒加载 + 过关通知与记星 + 语音静音门控 + XSS 安全实测）。"""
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
      clientId: "cl_test800",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2342,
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
    """清除上一关残留的星星庆祝弹窗、toast 与 iframe 内短暂反馈浮层，保证截图清晰无遮挡。"""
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


def test_lazy_loading_no_preload_sentence_builder_on_home(server, browser):
    """首页首屏绝不预加载 /templates/sentence_builder.html；点进句型关后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-800")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/sentence_builder.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/sentence_builder.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "sb-g1-train-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="sentence-builder"]')
        assert any("/templates/sentence_builder.html" in u for u in req_urls), "进关后应按需加载 sentence_builder.html"
        _assert_clean_logs(page, "lazy-800")
    finally:
        close_page(page)


def test_sentence_builder_four_modes_ipad_landscape_with_notify_stars_and_voice_gate(server, browser, shots_dir):
    """iPad 横屏（1024×768）：真实跑通词块造句火车、标点信号灯、关联词变轨器、病句小医院全部 4 大玩法通关 + 通知/记星/语音门控。"""
    page = open_page(browser, server, 1024, 768, "sb-ipad-800")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 词块造句火车：sb-g1-train-01（4 回合，含干扰词拦截测试） ----------
        open_lesson(page, "sb-g1-train-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="train-compose"]')
        assert_layout(page, 1024, 768, "sb-train-ipad")
        _assert_iframe_no_overflow(fr1, "sb-train-ipad")

        # 验证主动朗读走 #707/#722 委托父窗口通道
        _click(fr1, "sb-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1 and demo_emits[-1][1].get("userInitiated") is True

        # 回合 1：先故意挂干扰车厢 d1 验证错因提示，再卸车挂 c1/c2/c3 发车
        for cid in ("c1", "c2", "d1"):
            _click(fr1, f"train-car-{cid}")
        _click(fr1, "sb-check-btn")
        assert "草地上" in fr1.locator('[data-testid="train-feedback"]').inner_text()
        _click(fr1, "sb-reset-btn")
        for cid in ("c1", "c2", "c3"):
            _click(fr1, f"train-car-{cid}")
        _clear_overlays(page, fr1)
        shot(page, shots_dir, "800-01-train-compose-ipad.png")
        _click(fr1, "sb-check-btn")

        for r_idx in (1, 2, 3):
            fr1.wait_for_function(f"() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === {r_idx}", timeout=8000)
            for cid in ("c1", "c2", "c3"):
                _click(fr1, f"train-car-{cid}")
            _click(fr1, "sb-check-btn")

        fr1.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        assert page.evaluate("() => (window.__sdkNotifyPushes || []).length") == 1

        # ---------- 2) 标点信号灯工坊：sb-g1-punc-01（4 回合，含错标点语气提示） ----------
        open_lesson(page, "sb-g1-punc-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="punctuation-signal"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr2, "sb-punc-ipad")

        # 回合 1：先错挂问号，验证语气纠偏，再改挂句号
        fr2.locator('[data-sym="？"]').first.click(force=True)
        _click(fr2, "sb-check-btn")
        assert "句号" in fr2.locator('[data-testid="punc-feedback"]').inner_text()
        _click(fr2, "sb-reset-btn")
        fr2.locator('[data-sym="。"]').first.click(force=True)
        _clear_overlays(page, fr2)
        shot(page, shots_dir, "800-02-punctuation-signal-ipad.png")
        _click(fr2, "sb-check-btn")

        # 回合 2：问号
        fr2.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === 1", timeout=8000)
        fr2.locator('[data-sym="？"]').first.click(force=True)
        _click(fr2, "sb-check-btn")
        # 回合 3：感叹号
        fr2.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === 2", timeout=8000)
        fr2.locator('[data-sym="！"]').first.click(force=True)
        _click(fr2, "sb-check-btn")
        # 回合 4：？ + ！
        fr2.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === 3", timeout=8000)
        fr2.locator('[data-sym="？"]').first.click(force=True)
        fr2.locator('[data-sym="！"]').first.click(force=True)
        _click(fr2, "sb-check-btn")

        fr2.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 2", timeout=6000)

        # ---------- 3) 关联词变轨器：sb-g4-track-01（验证“虽然…所以…”跨家族混搭拦截并通关） ----------
        open_lesson(page, "sb-g4-track-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="conjunction-bridge"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr3, "sb-conj-ipad")

        # 验证通话静音门控（#707）
        fr3.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr3.evaluate("() => !!window.__kidsVoiceCallMuted") is True

        # 回合 1：故意混用「虽然 + 所以」，验证精准错因拦截！
        fr3.locator('[data-testid="cb-opts-first"] [data-val="虽然"]').first.click(force=True)
        fr3.locator('[data-testid="cb-opts-second"] [data-val="所以"]').first.click(force=True)
        _click(fr3, "sb-check-btn")
        fb_mix = fr3.locator('[data-testid="cb-feedback"]').inner_text()
        assert "因果家族" in fb_mix and "不能混用" in fb_mix, f"未拦截跨家族混用: {fb_mix}"

        fr3.locator('[data-testid="cb-opts-second"] [data-val="但是"]').first.click(force=True)
        _clear_overlays(page, fr3)
        shot(page, shots_dir, "800-03-conjunction-bridge-ipad.png")
        _click(fr3, "sb-check-btn")

        for r_idx, (w1, w2) in enumerate([("因为", "所以"), ("不仅", "而且"), ("尽管", "可是")], start=1):
            fr3.wait_for_function(f"() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === {r_idx}", timeout=8000)
            fr3.locator(f'[data-testid="cb-opts-first"] [data-val="{w1}"]').first.click(force=True)
            fr3.locator(f'[data-testid="cb-opts-second"] [data-val="{w2}"]').first.click(force=True)
            _click(fr3, "sb-check-btn")

        fr3.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 3", timeout=6000)

        # ---------- 4) 病句小医院：sb-g4-clinic-01（四器械全实测：删 / 增 / 换 / 调） ----------
        open_lesson(page, "sb-g4-clinic-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="sentence-clinic"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr4, "sb-clinic-ipad")

        # 回合 1（删）：先故意错选“增”器械验证纠偏，再选“删”剪掉“左右”(idx 4)
        _click(fr4, "clinic-tool-insert")
        assert "重复" in fr4.locator('[data-testid="clinic-feedback"]').inner_text()
        _click(fr4, "clinic-tool-delete")
        _clear_overlays(page, fr4)
        shot(page, shots_dir, "800-04-sentence-clinic-ipad.png")
        _click(fr4, "clinic-tok-4")

        # 回合 2（增）：选“增”器械 -> 点 gap 2 -> 选“我们”
        fr4.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === 1", timeout=8000)
        _click(fr4, "clinic-tool-insert")
        _click(fr4, "clinic-gap-2")
        fr4.locator('[data-testid="clinic-medbox"] [data-val="我们"]').first.click(force=True)

        # 回合 3（换）：选“换”器械 -> 点 tok 2（克服） -> 选“改正”
        fr4.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === 2", timeout=8000)
        _click(fr4, "clinic-tool-replace")
        _click(fr4, "clinic-tok-2")
        fr4.locator('[data-testid="clinic-medbox"] [data-val="改正"]').first.click(force=True)

        # 回合 4（调）：选“调”器械 -> 依次点 tok 3（解决）与 tok 5（发现）
        fr4.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === 3", timeout=8000)
        _click(fr4, "clinic-tool-swap")
        _click(fr4, "clinic-tok-3")
        _click(fr4, "clinic-tok-5")

        fr4.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 4", timeout=6000)
        assert page.evaluate("() => (window.__sdkNotifyPushes || []).length") == 4

        # 验证四关均已落库记星（#714）
        pid = get_state(page)["profileId"]
        done_rows = db_rows(
            server["db_path"],
            "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id IN ('sb-g1-train-01','sb-g1-punc-01','sb-g4-track-01','sb-g4-clinic-01')",
            (pid,),
        )
        assert {r["lesson_id"] for r in done_rows} == {"sb-g1-train-01", "sb-g1-punc-01", "sb-g4-track-01", "sb-g4-clinic-01"}
        assert sum(r["stars"] for r in done_rows) >= 8, f"4 关通关后星星落库异常: {done_rows}"
        _assert_clean_logs(page, "sb-ipad-800")
    finally:
        close_page(page)


def test_sentence_builder_mobile_narrow_viewport_track_transform_and_xss_safety(server, browser, shots_dir):
    """手机窄屏（390×844）：通关把/被字句变轨器与病句小医院、验证零溢出，并实测 XSS 载荷无执行。"""
    page = open_page(browser, server, 390, 844, "sb-mobile-800")
    try:
        goto_ready(page, server["base_url"])

        # 1. 手机窄屏通关 G2 把/被字句变轨器（sb-g2-track-01）
        open_lesson(page, "sb-g2-track-01", '[data-testid="stage-iframe"]')
        fr_m1 = active_frame(page, '[data-testid="track-transform"]')
        assert_layout(page, 390, 844, "sb-track-mobile")
        _assert_iframe_no_overflow(fr_m1, "sb-track-mobile")

        # 回合 1：拨“把”字轨 -> 挂 c1/c2/c3/c4 -> 截图 -> 发车
        _click(fr_m1, "switch-ba")
        for cid in ("c1", "c2", "c3", "c4"):
            _click(fr_m1, f"train-car-{cid}")
        shot(page, shots_dir, "800-05-track-transform-mobile.png")
        _click(fr_m1, "sb-check-btn")

        for r_idx, sw_id in [(1, "bei"), (2, "ba"), (3, "bei")]:
            fr_m1.wait_for_function(f"() => window.__sentenceBuilder && window.__sentenceBuilder.getState().roundIdx === {r_idx}", timeout=8000)
            _click(fr_m1, f"switch-{sw_id}")
            for cid in ("c1", "c2", "c3", "c4"):
                _click(fr_m1, f"train-car-{cid}")
            _click(fr_m1, "sb-check-btn")

        fr_m1.wait_for_function("() => window.__sentenceBuilder && window.__sentenceBuilder.getState().completed === true", timeout=8000)

        # 2. 手机窄屏打开 G5 病句小医院专家号截图验证零溢出
        open_lesson(page, "sb-g5-clinic-01", '[data-testid="stage-iframe"]')
        fr_m2 = active_frame(page, '[data-testid="sentence-clinic"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr_m2, "sb-clinic-mobile")
        _click(fr_m2, "clinic-tool-delete")
        shot(page, shots_dir, "800-06-sentence-clinic-mobile.png")

        # 3. XSS 安全探针：注入含 <img onerror> 与 <script> 载荷的 args，确认纯文本渲染、零脚本执行
        xss_payload = '<img src=x onerror="window.__xssPwned800=1"><script>window.__xssPwned800=2</script>'
        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "sentence_builder",
                "lesson_id": "xss-probe-800",
                "lesson_title": "XSS安全探针",
                "domain": "literacy",
                "args": {
                    "title": xss_payload,
                    "mode": "train_compose",
                    "rounds": [
                        {
                            "type": "four_elements",
                            "prompt": xss_payload,
                            "scene": "sunlit_station",
                            "rhetoric_tag": xss_payload,
                            "chunks": [
                                {"id": "c1", "text": xss_payload, "role": "who"},
                                {"id": "c2", "text": "在花园里", "role": "where"},
                            ],
                            "end_punct": "。",
                            "target_sentence": xss_payload + "在花园里。",
                            "explanation": xss_payload,
                        }
                    ],
                },
            },
        )
        fr_xss = active_frame(page, '[data-testid="train-compose"]')
        xss_check = fr_xss.evaluate(
            """() => ({
                pwned: window.__xssPwned800 || null,
                imgCount: document.querySelectorAll('img').length,
                promptText: (document.querySelector('[data-testid="prompt"]') || {}).textContent || ''
            })"""
        )
        assert xss_check["pwned"] is None, f"XSS 载荷意外执行: {xss_check}"
        assert xss_check["imgCount"] == 0, f"XSS 注入了 img 标签: {xss_check}"
        assert "<img src=x" in xss_check["promptText"], f"文本未按纯文本渲染: {xss_check}"

        _assert_clean_logs(page, "sb-mobile-800")
    finally:
        close_page(page)
