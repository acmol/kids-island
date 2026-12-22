"""目标 #796 全链路 Playwright 真实浏览器 E2E 测试（古诗词花园/成语寓言剧场/小古文竹简断句 + 双视口 + 懒加载 + 过关通知与星星落库 + XSS 安全实测）。"""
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
      clientId: "cl_test796",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2334,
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


def _clear_overlays(page):
    """清除上一关残留的星星庆祝弹窗与 toast，保证本关截图清晰无遮挡。"""
    page.evaluate(
        """() => {
            document.querySelectorAll('#reward-pop, .reward-pop, #toast, .toast').forEach(el => {
                el.classList.remove('show', 'open', 'visible');
                el.hidden = true;
            });
        }"""
    )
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


def test_lazy_loading_no_preload_poetry_garden_on_home(server, browser):
    """首页首屏绝不预加载 /templates/poetry_garden.html；点进古诗词关后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-796")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/poetry_garden.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/poetry_garden.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "pg-g1-poem-02", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="poetry-garden"]')
        assert any("/templates/poetry_garden.html" in u for u in req_urls), "进关后应按需加载 poetry_garden.html"
        _assert_clean_logs(page, "lazy-796")
    finally:
        close_page(page)


def test_poetry_garden_three_modes_ipad_landscape_with_notify_stars_and_voice_gate(server, browser, shots_dir):
    """iPad 横屏（1024×768）：真实跑通诗画飞花令、成语寓言剧场、小古文竹简断句三大玩法通关 + 通知/记星/语音门控。"""
    page = open_page(browser, server, 1024, 768, "pg-ipad-796")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 诗画飞花令：pg-g1-poem-02（《静夜思·春晓·悯农》） ----------
        open_lesson(page, "pg-g1-poem-02", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="poem-canvas"]')
        assert_layout(page, 1024, 768, "pg-poem-ipad")
        _assert_iframe_no_overflow(fr1, "pg-poem-explore-ipad")

        # 触发主动朗读并验证 #707/#722 委托父窗口通道
        _click(fr1, "pg-read-btn")
        demo_emits = fr1.evaluate(
            "() => (window.Kit && window.Kit.emitted || []).filter(e => e[0] === 'stage.demo_speak')"
        )
        assert len(demo_emits) >= 1 and demo_emits[-1][1].get("userInitiated") is True

        # 解锁两处意象热区
        _click(fr1, "hotspot-moon")
        _click(fr1, "hotspot-frost")
        shot(page, shots_dir, "796-01-poem-explore-ipad.png")
        _click(fr1, "pg-next-btn")

        # 回合 2：意境拼句（春眠 / 不觉 / 晓）
        _wait(fr1, "poem-puzzle")
        for chunk in ("春眠", "不觉", "晓"):
            fr1.locator(f'[data-chunk="{chunk}"]').first.click(force=True)
        shot(page, shots_dir, "796-06-poem-puzzle-ipad.png")
        _click(fr1, "pg-check-btn")

        # 回合 3：飞花令补诗眼（粒粒皆辛苦 -> 苦）
        _wait(fr1, "poem-feihua")
        fr1.locator('[data-val="苦"]').first.click(force=True)
        fr1.wait_for_function("() => window.__poetryGarden && window.__poetryGarden.getState().completed === true", timeout=8000)

        # 验证 #713 通关通知仅触发 1 次，且 #714 SQLite 星星已落库
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=6000)
        notify_cnt_after_1 = page.evaluate("() => (window.__sdkNotifyPushes || []).length")
        assert notify_cnt_after_1 == 1, f"整局应仅推 1 次通关通知，实际: {notify_cnt_after_1}"
        pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars FROM results WHERE profile_id=? AND lesson_id='pg-g1-poem-02'", (pid,))
        assert len(rows) >= 1 and rows[0]["score"] >= 80 and rows[0]["stars"] >= 1

        # ---------- 2) 成语寓言小剧场：pg-g2-idiom-01 ----------
        open_lesson(page, "pg-g2-idiom-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="idiom-fable-story"]')
        _assert_iframe_no_overflow(fr2, "pg-idiom-ipad")

        # 回合 1：翻看分镜并选出「坐井观天」
        _clear_overlays(page)
        _click(fr2, "fable-next-btn")
        _click(fr2, "fable-next-btn")
        shot(page, shots_dir, "796-02-idiom-theater-ipad.png")
        fr2.locator('[data-val="坐井观天"]').first.click(force=True)

        # 回合 2：《亡羊补牢》（等待切到 roundIdx=1 再点击，避免命中上一回合已禁用的干扰选项）
        fr2.wait_for_function("() => window.__poetryGarden && window.__poetryGarden.getState().roundIdx === 1", timeout=8000)
        fr2.locator('[data-val="亡羊补牢"]:not([disabled])').first.click(force=True)

        # 回合 3：《揠苗助长》
        fr2.wait_for_function("() => window.__poetryGarden && window.__poetryGarden.getState().roundIdx === 2", timeout=8000)
        fr2.locator('[data-val="揠苗助长"]:not([disabled])').first.click(force=True)

        # 回合 4：古今词义探秘 4 对连线
        _wait(fr2, "pair-match-grid")
        for pair_id in ("w1", "w2", "w3", "w4"):
            _click(fr2, f"match-left-{pair_id}")
            _click(fr2, f"match-right-{pair_id}")
        fr2.wait_for_function("() => window.__poetryGarden && window.__poetryGarden.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 2", timeout=6000)

        # ---------- 3) 小古文竹简断句工坊：pg-g3-classical-01（《司马光》） ----------
        open_lesson(page, "pg-g3-classical-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="bamboo-scroll"]')
        _assert_iframe_no_overflow(fr3, "pg-bamboo-ipad")

        # 语音通话静音门控校验（#707）
        fr3.evaluate("() => window.StageBridge.onAct('voice.tts_mute', { muted: true, cancel: true })")
        assert fr3.evaluate("() => !!window.__kidsVoiceCallMuted") is True

        # 先点错 1 处测试纠错反馈，再清空并正确标出第 5、9 字缝隙
        _click(fr3, "bamboo-gap-2")
        _click(fr3, "pg-check-btn")
        assert fr3.locator('[data-testid="bamboo-gap-2"].extra').count() == 1
        _click(fr3, "pg-reset-btn")
        _click(fr3, "bamboo-gap-5")
        _click(fr3, "bamboo-gap-9")
        _clear_overlays(page)
        shot(page, shots_dir, "796-03-bamboo-scroll-ipad.png")
        _click(fr3, "pg-check-btn")
        _wait(fr3, "bamboo-result")

        # 回合 2：文言重点词连线（庭/瓮/皆/迸）
        _wait(fr3, "gloss-excerpt")
        for gid in ("sm1", "sm2", "sm3", "sm4"):
            _click(fr3, f"gloss-left-{gid}")
            _click(fr3, f"gloss-right-{gid}")

        # 回合 3：通译思辨
        _wait(fr3, "bamboo-meaning")
        fr3.locator('[data-val="沉着冷静，拿石头砸破大缸让水涌出来"]').first.click(force=True)
        fr3.wait_for_function("() => window.__poetryGarden && window.__poetryGarden.getState().completed === true", timeout=8000)
        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 3", timeout=6000)
        assert page.evaluate("() => (window.__sdkNotifyPushes || []).length") == 3

        # 验证三关均已落库记星
        done_rows = db_rows(
            server["db_path"],
            "SELECT lesson_id, stars FROM results WHERE profile_id=? AND lesson_id IN ('pg-g1-poem-02','pg-g2-idiom-01','pg-g3-classical-01')",
            (pid,),
        )
        assert {r["lesson_id"] for r in done_rows} == {"pg-g1-poem-02", "pg-g2-idiom-01", "pg-g3-classical-01"}
        assert sum(r["stars"] for r in done_rows) >= 6, f"3 关通关后星星落库异常: {done_rows}"
        _assert_clean_logs(page, "pg-ipad-796")
    finally:
        close_page(page)


def test_poetry_garden_mobile_narrow_viewport_and_xss_safety(server, browser, shots_dir):
    """手机窄屏（390×844）：验证五年级《自相矛盾》竹简与四年级边塞诗零溢出通关，并实测 XSS 载荷无执行。"""
    page = open_page(browser, server, 390, 844, "pg-mobile-796")
    try:
        goto_ready(page, server["base_url"])

        # 1. 手机窄屏通关 G5《自相矛盾》竹简
        open_lesson(page, "pg-g5-classical-01", '[data-testid="stage-iframe"]')
        fr_m1 = active_frame(page, '[data-testid="bamboo-scroll"]')
        assert_layout(page, 390, 844, "pg-bamboo-mobile")
        _assert_iframe_no_overflow(fr_m1, "pg-bamboo-mobile")

        for pos in (4, 8, 10):
            _click(fr_m1, f"bamboo-gap-{pos}")
        shot(page, shots_dir, "796-04-bamboo-mobile.png")
        _click(fr_m1, "pg-check-btn")
        _wait(fr_m1, "bamboo-result")

        _wait(fr_m1, "gloss-excerpt")
        for gid in ("md1", "md2", "md3", "md4"):
            _click(fr_m1, f"gloss-left-{gid}")
            _click(fr_m1, f"gloss-right-{gid}")

        _wait(fr_m1, "bamboo-meaning")
        fr_m1.locator('[data-val="说刺破则盾不坚，说刺不破则矛不利，两句吹牛互相抵触"]').first.click(force=True)
        fr_m1.wait_for_function("() => window.__poetryGarden && window.__poetryGarden.getState().completed === true", timeout=8000)

        # 2. 手机窄屏打开 G4 边塞诗词《出塞》截图验证布局零溢出（先清掉上一关庆祝弹层）
        open_lesson(page, "pg-g4-poem-01", '[data-testid="stage-iframe"]')
        fr_m2 = active_frame(page, '[data-testid="poem-canvas"]')
        _clear_overlays(page)
        _assert_iframe_no_overflow(fr_m2, "pg-poem-mobile")
        _click(fr_m2, "hotspot-pass")
        shot(page, shots_dir, "796-05-poem-mobile.png")

        # 3. XSS 安全探针：注入含 <img onerror> 与 <script> 载荷的 args，确认纯文本渲染、零脚本执行
        xss_payload = '<img src=x onerror="window.__xssPwned=1"><script>window.__xssPwned=2</script>'
        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "poetry_garden",
                "lesson_id": "xss-probe-796",
                "lesson_title": "XSS安全探针",
                "domain": "literacy",
                "args": {
                    "title": xss_payload,
                    "mode": "poem_canvas",
                    "rounds": [
                        {
                            "type": "feihua_eye",
                            "prompt": xss_payload,
                            "scene": "moonlight",
                            "token_word": "月",
                            "poem_title": xss_payload,
                            "author": "安全测试",
                            "before_blank": "举头望明",
                            "after_blank": xss_payload,
                            "answer": "月",
                            "options": ["月", "日", "云"],
                            "appreciation": xss_payload,
                        }
                    ],
                },
            },
        )
        fr_xss = active_frame(page, '[data-testid="poem-feihua"]')
        xss_check = fr_xss.evaluate(
            """() => ({
                pwned: window.__xssPwned || null,
                imgCount: document.querySelectorAll('img').length,
                promptText: (document.querySelector('[data-testid="prompt"]') || {}).textContent || ''
            })"""
        )
        assert xss_check["pwned"] is None, f"XSS 载荷意外执行: {xss_check}"
        assert xss_check["imgCount"] == 0, f"XSS 注入了 img 标签: {xss_check}"
        assert "<img src=x" in xss_check["promptText"], f"文本未按纯文本渲染: {xss_check}"

        _assert_clean_logs(page, "pg-mobile-796")
    finally:
        close_page(page)
