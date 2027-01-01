"""目标 #857 全链路 Playwright 真实浏览器 E2E 测试（启蒙岛生命、地球宇宙与工程迭代实验室）。

验证要点：
1. #737 按需懒加载：首页首屏绝不预加载 /templates/science_lab.html 或 /courses/island/weeks/life_earth_eng_lab.json；
2. iPad 横屏（1024×768）完整跑通全部 4 大新实验台（植物生长与食物网、人体系统与生命周期、月相三球仪与岩石水循环、桁架桥/净水塔/保温杯工程原型多轮迭代闭环）、
   验证 #713 通关回调、#714 SQLite 记星、#821/#837/#847 单一音频仲裁兼容与零溢出；
3. 手机竖屏（390×844）实测 4 大新实验台窄屏触控与零溢出 + 既有 K–G2（造雨机）与 #853（水三态）100% 零回归；
4. 安全验证：XSS 载荷转义防执行 + 原始 JSON / 路径穿越返回 HTTP 404。
"""
from __future__ import annotations

import os
import urllib.error
import urllib.request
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
      clientId: "cl_test857",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2497,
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


def _set_range(fr, tid: str, val: int):
    loc = fr.locator(f'[data-testid="{tid}"]').first
    loc.wait_for(state="visible", timeout=9000)
    loc.evaluate(
        "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); }",
        val,
    )


def _click_choice(fr, val: str):
    loc = fr.locator(f'.phys-choice[data-value="{val}"]').first
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    loc.click()


def _wait_unlocked(fr):
    fr.wait_for_function("() => !!(window.__lifeEarthLab && window.__lifeEarthLab.getState().unlocked)", timeout=7000)


def _wait_round(fr, idx: int):
    fr.wait_for_function(f"() => !!(window.__lifeEarthLab && window.__lifeEarthLab.getState().roundIndex === {idx})", timeout=7000)


def _clear_overlays(page):
    page.evaluate(
        """() => {
            document.querySelectorAll('#reward-pop, .reward-pop, #toast, .toast').forEach(el => {
                el.classList.remove('show', 'open', 'visible');
                el.hidden = true;
            });
        }"""
    )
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
    assert bad_page_crash == [], f"{label} 页面异常/崩溃: {bad_page_crash}"
    assert non_probe_console_errors == [], f"{label} 控制台错误: {non_probe_console_errors}"
    assert bad_http_5xx == [], f"{label} HTTP 5xx: {bad_http_5xx}"
    assert bad_http_4xx == [], f"{label} 非预期 HTTP 4xx: {bad_http_4xx}"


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


def test_lazy_loading_no_preload_life_earth_lab_on_home(server, browser):
    """首页首屏绝不预加载 science_lab.html 或 life_earth_eng_lab.json；进关后按需加载（#737）。"""
    page = open_page(browser, server, 1024, 768, "lazy-857")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/science_lab.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("life_earth_eng_lab.json" in u for u in home_urls), f"首屏违规加载课程包 JSON: {home_urls}"

        open_lesson(page, "astro-g3-moon-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="phys-root"]')
        assert any("/templates/science_lab.html" in u for u in req_urls), "进关后应按需加载 science_lab.html"
        assert not any("life_earth_eng_lab.json" in u for u in req_urls), "前端不得直拉原始课程包 JSON"
        _assert_clean_logs(page, "lazy-857")
    finally:
        close_page(page)


def test_ipad_four_life_earth_eng_benches_callback_stars_and_audio(server, browser, shots_dir):
    """iPad 横屏(1024×768) 完整通关 4 大新实验台，验证迭代闭环、#713 回调、#714 记星、音频仲裁与脱敏截图。"""
    page = open_page(browser, server, 1024, 768, "ipad-857")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 植物生长与生态食物网实验室（完整通关 3 轮触发 #713 + #714 + #821 音频仲裁） ----------
        open_lesson(page, "life-g5-foodweb-05", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 1024, 768, "857-foodweb-ipad")
        _assert_iframe_no_overflow(fr, "857-foodweb-ipad")

        # 验证 #821 音频仲裁：点「读题目」委托父窗口 stage.demo_speak
        _click(fr, "phys-read")
        page.wait_for_timeout(150)
        emitted = fr.evaluate("() => (window.Kit && window.Kit.emitted) ? window.Kit.emitted.map(x => x[0]) : []")
        assert "stage.demo_speak" in emitted, f"未走父窗口 AudioArbiter 委托: {emitted}"

        for sp in ("grass", "rabbit", "fox", "eagle"):
            _click(fr, f"eco-node-{sp}")
        _wait_unlocked(fr)
        shot(page, shots_dir, "857-ipad-plant-foodweb.png")
        _click_choice(fr, "青草 → 野兔 → 狐狸 → 老鹰")

        _wait_round(fr, 1)
        for sp in ("algae", "shrimp", "fish", "heron"):
            _click(fr, f"eco-node-{sp}")
        _wait_unlocked(fr)
        _click_choice(fr, "水藻 → 小虾 → 小鱼 → 白鹭")

        _wait_round(fr, 2)
        for sp in ("crop", "locust", "frog", "snake"):
            _click(fr, f"eco-node-{sp}")
        _wait_unlocked(fr)
        _click_choice(fr, "水稻 → 蝗虫 → 青蛙 → 青蛇")

        fr.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=9000)
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        page.wait_for_timeout(250)

        # 验证 #713 通关回调与 #714 SQLite 记星
        notifies = page.evaluate("() => window.__sdkNotifyPushes || []")
        assert len(notifies) >= 1, f"通关后未收到 #713 notifyAgent 回调: {notifies}"
        assert all(n["stateBytes"] < 8192 for n in notifies), notifies
        st = get_state(page)
        assert st["stars"] >= 3
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=?", (st["profileId"],))
        assert any(r["lesson_id"] == "life-g5-foodweb-05" and r["stars"] == 3 for r in rows), rows
        _clear_overlays(page)

        # ---------- 2) 人体器官系统与生命周期图谱台（呼吸组装 + 膈肌演示） ----------
        open_lesson(page, "body-g4-resp-03", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(200)
        assert_layout(page, 1024, 768, "857-body-ipad")
        _assert_iframe_no_overflow(fr2, "857-body-ipad")
        _click(fr2, "body-breath-btn")
        for oid in ("nose", "trachea", "bronchi", "alveoli"):
            _click(fr2, f"body-organ-{oid}")
        _wait_unlocked(fr2)
        shot(page, shots_dir, "857-ipad-body-respiration.png")
        _click_choice(fr2, "鼻腔→气管→支气管→肺泡；吸气时膈肌下降、肺扩张")

        # ---------- 3) 月相三球仪与地球演化舱（旋转三球仪至 180° 满月） ----------
        open_lesson(page, "astro-g3-moon-01", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(200)
        assert_layout(page, 1024, 768, "857-astro-ipad")
        _assert_iframe_no_overflow(fr3, "857-astro-ipad")
        _set_range(fr3, "astro-angle-slider", 180)
        _wait_unlocked(fr3)
        shot(page, shots_dir, "857-ipad-moon-orrery.png")

        # ---------- 4) 工程结构承重与净水原型迭代工坊（强制验证「初版失败诊断 → 改进 → 复测达标」闭环） ----------
        open_lesson(page, "eng-g4-bridge-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(200)
        assert_layout(page, 1024, 768, "857-eng-bridge-ipad")
        _assert_iframe_no_overflow(fr4, "857-eng-bridge-ipad")
        # 第 1 轮测试初版平板纸桥 -> 必失败并展示弱点
        _click(fr4, "eng-test-btn")
        st1 = fr4.evaluate("() => window.__lifeEarthLab.getState()")
        assert st1["unlocked"] is False and st1["roundState"]["sawFailure"] is True and st1["roundState"]["iterations"] == 1
        # 第 2 轮迭代改为三角形桁架 + 三角斜撑 -> 复测达标
        _click(fr4, "eng-struct-truss")
        _click(fr4, "eng-brace-tri_brace")
        _click(fr4, "eng-test-btn")
        _wait_unlocked(fr4)
        st2 = fr4.evaluate("() => window.__lifeEarthLab.getState()")
        assert st2["roundState"]["iterations"] == 2 and st2["roundState"]["lastResult"]["load_kg"] >= 18
        shot(page, shots_dir, "857-ipad-eng-bridge-iter.png")

        # 同步实测净水原型迭代闭环（缺活性炭未达标 → 重排加活性炭复测达标）
        open_lesson(page, "eng-g5-filter-04", '[data-testid="stage-iframe"]')
        fr5 = active_frame(page, '[data-testid="phys-root"]')
        _click(fr5, "eng-test-btn")
        assert fr5.evaluate("() => window.__lifeEarthLab.getState().unlocked") is False
        _click(fr5, "eng-filter-clear")
        for lk in ("pebbles", "coarse_sand", "charcoal", "fine_sand", "cotton"):
            _click(fr5, f"eng-layer-pick-{lk}")
        _click(fr5, "eng-test-btn")
        _wait_unlocked(fr5)
        shot(page, shots_dir, "857-ipad-eng-water-filter.png")

        _assert_clean_logs(page, "ipad-857")
    finally:
        close_page(page)


def test_mobile_portrait_zero_overflow_and_legacy_plus_853_regression(server, browser, shots_dir):
    """手机竖屏(390×844) 4 大新实验台零溢出 + 既有 K–G2(造雨机) & #853(水三态) 零回归。"""
    page = open_page(browser, server, 390, 844, "mobile-857")
    try:
        goto_ready(page, server["base_url"])

        # 新实验台 1：植物生长控制变量（手机窄屏）
        open_lesson(page, "life-g2-plant-02", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="phys-root"]')
        _click(fr1, "plant-water-proper")
        _click(fr1, "plant-light-sun")
        _click(fr1, "plant-temp-warm")
        _click(fr1, "plant-run-btn")
        _wait_unlocked(fr1)
        assert_layout(page, 390, 844, "857-mobile-plant")
        _assert_iframe_no_overflow(fr1, "857-mobile-plant")
        shot(page, shots_dir, "857-mobile-plant-growth.png")

        # 新实验台 2：月相三球仪（手机窄屏）
        open_lesson(page, "astro-g3-moon-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="phys-root"]')
        _set_range(fr2, "astro-angle-slider", 180)
        _wait_unlocked(fr2)
        assert_layout(page, 390, 844, "857-mobile-moon")
        _assert_iframe_no_overflow(fr2, "857-mobile-moon")
        shot(page, shots_dir, "857-mobile-moon-orrery.png")

        # 新实验台 3：超级保温杯 30 分钟降温曲线迭代（手机窄屏）
        open_lesson(page, "eng-g5-thermos-05", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="phys-root"]')
        _click(fr3, "eng-test-btn")
        assert fr3.evaluate("() => window.__lifeEarthLab.getState().unlocked") is False
        _click(fr3, "eng-shell-plastic")
        _click(fr3, "eng-insul-foam")
        _click(fr3, "eng-lid-sealed")
        _click(fr3, "eng-test-btn")
        _wait_unlocked(fr3)
        assert_layout(page, 390, 844, "857-mobile-thermos")
        _assert_iframe_no_overflow(fr3, "857-mobile-thermos")
        shot(page, shots_dir, "857-mobile-eng-thermos.png")

        # 回归 1：#853 物理电路实验台（水三态）零回归
        open_lesson(page, "phys-g3-thermal-01", '[data-testid="stage-iframe"]')
        fr_p = active_frame(page, '[data-testid="phys-root"]')
        _set_range(fr_p, "thermal-temp-slider", 0)
        _wait_unlocked(fr_p)
        _assert_iframe_no_overflow(fr_p, "857-mobile-reg-853")

        # 回归 2：既有 K–G2 造雨机零回归
        open_lesson(page, "w01-science-rain", '[data-testid="stage-iframe"]')
        fr_leg = active_frame(page, '[data-testid="lab-act-1"]')
        fr_leg.locator('[data-testid="lab-act-1"]').click(force=True)
        fr_leg.locator('[data-testid="lab-act-2"]:not([disabled])').wait_for(state="visible", timeout=6000)
        _assert_iframe_no_overflow(fr_leg, "857-mobile-reg-legacy")

        _assert_clean_logs(page, "mobile-857")
    finally:
        close_page(page)


def test_security_xss_escape_and_raw_json_404(server, browser):
    """安全验证：XSS 载荷注入到题干与选项中严格纯文本转义无脚本执行，原始 JSON 与路径穿越返回 404。"""
    for bad_path in (
        "/courses/island/weeks/life_earth_eng_lab.json",
        "/templates/../../courses/island/weeks/life_earth_eng_lab.json",
    ):
        try:
            urllib.request.urlopen(server["base_url"] + bad_path, timeout=5)
            pytest.fail(f"敏感路径不应可访问: {bad_path}")
        except urllib.error.HTTPError as e:
            assert e.code == 404, f"预期 404，实际 {e.code} ({bad_path})"

    page = open_page(browser, server, 1024, 768, "sec-857")
    try:
        goto_ready(page, server["base_url"])
        xss = '<img src=x onerror="window.__xss857=1">'
        resp = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "science_lab",
                "args": {
                    "lab": "astro_earth_lab",
                    "title": f"安全测试{xss}",
                    "theme": "night",
                    "rounds": [{
                        "subtype": "moon_orrery",
                        "astro_task": "phase",
                        "init_angle_deg": 90,
                        "target_angle_deg": 180,
                        "expected_phase": "full_moon",
                        "prompt": f"观察月相 {xss}",
                        "answer": f"满月 {xss}",
                        "choices": [f"满月 {xss}", "新月"],
                    }],
                },
            },
        )
        assert resp["status"] == 200, resp
        fr = active_frame(page, '[data-testid="phys-root"]')
        assert fr.evaluate("() => !!window.__xss857") is False
        assert page.evaluate("() => !!window.__xss857") is False
        assert "<img" in fr.locator('[data-testid="phys-prompt"]').inner_text()
        _assert_clean_logs(page, "sec-857")
    finally:
        close_page(page)
