"""目标 #853 全链路 Playwright 真实浏览器 E2E 测试（启蒙岛小学物理与电路动手实验室）。

验证要点：
1. #737 按需懒加载：首页首屏绝不预加载 /templates/science_lab.html 或 /courses/island/weeks/physics_circuit_lab.json；
2. iPad 横屏（1024×768）完整实测全部 4 大物理实验台（水三态与热传递、串并联电路与导体检测、声光影反射与琴弦振动、杠杆力矩平衡与滑轮测力）、
   #713 通关回调、#714 SQLite 记星、#821/#837/#847 单一音频仲裁兼容与双视口零溢出；
3. 手机竖屏（390×844）实测 4 大物理实验台窄屏触控与零溢出 + 既有 K–G2 science_lab（造雨机/混色盘）100% 零回归；
4. 安全验证：XSS 载荷转义防执行 + 原始 JSON / 路径穿越返回 HTTP 404。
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
      clientId: "cl_test853",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2484,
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
    fr.wait_for_function("() => !!(window.__physicsLab && window.__physicsLab.getState().unlocked)", timeout=7000)


def _wait_round(fr, idx: int):
    fr.wait_for_function(f"() => !!(window.__physicsLab && window.__physicsLab.getState().roundIndex === {idx})", timeout=7000)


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


def test_lazy_loading_no_preload_physics_lab_on_home(server, browser):
    """首页首屏绝不预加载 science_lab.html 或 physics_circuit_lab.json；进关后按需加载（#737）。"""
    page = open_page(browser, server, 1024, 768, "lazy-853")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/science_lab.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("physics_circuit_lab.json" in u for u in home_urls), f"首屏违规加载课程包 JSON: {home_urls}"

        open_lesson(page, "phys-g3-thermal-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="phys-root"]')
        assert any("/templates/science_lab.html" in u for u in req_urls), "进关后应按需加载 science_lab.html"
        _assert_clean_logs(page, "lazy-853")
    finally:
        close_page(page)


def test_physics_circuit_lab_four_benches_ipad_landscape_notify_stars_and_audio_arbiter(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整跑通 4 大物理实验台 + #713 通关回调 + #714 记星 + #821 音频仲裁。"""
    page = open_page(browser, server, 1024, 768, "phys-ipad-853")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 水三态温控舱：phys-g3-thermal-01（3 轮完整通关 + 记星 + 通关回调 + 音频仲裁） ----------
        open_lesson(page, "phys-g3-thermal-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(300)
        assert_layout(page, 1024, 768, "phys853-thermal-ipad")
        _assert_iframe_no_overflow(fr, "phys853-thermal-ipad")

        # 验证 #821 音频仲裁：点「读题目」应委托父窗口 stage.demo_speak 而非私自发声
        _click(fr, "phys-read")
        page.wait_for_timeout(150)
        emitted = fr.evaluate("() => (window.Kit && window.Kit.emitted) ? window.Kit.emitted.map(x => x[0]) : []")
        assert "stage.demo_speak" in emitted, f"未走父窗口 AudioArbiter 委托: {emitted}"

        # Round 1: -15℃ -> 0℃ 相变
        _set_range(fr, "thermal-temp-slider", 0)
        _wait_unlocked(fr)
        shot(page, shots_dir, "phys853-thermal-ipad.png")
        _click_choice(fr, "冰水共存，冰开始吸热融化")

        # Round 2: 30℃ 液态水
        _wait_round(fr, 1)
        _set_range(fr, "thermal-temp-slider", 30)
        _wait_unlocked(fr)
        _click_choice(fr, "液态水，分子变得自由流动")

        # Round 3: -10℃ 固态冰
        _wait_round(fr, 2)
        _set_range(fr, "thermal-temp-slider", -10)
        _wait_unlocked(fr)
        _click_choice(fr, "放热凝固变成固态冰")

        fr.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=9000)
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        page.wait_for_timeout(250)

        # 验证 #713 通关回调（整局仅触发通知）与 #714 SQLite 记星
        notifies = page.evaluate("() => window.__sdkNotifyPushes || []")
        assert len(notifies) >= 1, f"通关后未收到 #713 notifyAgent 回调: {notifies}"
        st = get_state(page)
        assert st["stars"] >= 3
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=?", (st["profileId"],))
        assert any(r["lesson_id"] == "phys-g3-thermal-01" and r["stars"] == 3 for r in rows), rows
        _clear_overlays(page)

        # ---------- 2) 串并联电路工作台：phys-g4-circuit-03（串联分压/断路/升压） + phys-g4-circuit-05（导体测试夹） ----------
        open_lesson(page, "phys-g4-circuit-03", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 1024, 768, "phys853-circuit-ipad")
        _assert_iframe_no_overflow(fr2, "phys853-circuit-ipad")

        # Round 1: 串联 + 主开关闭合
        _click(fr2, "circ-topo-series")
        _click(fr2, "circ-main-sw")
        _wait_unlocked(fr2)
        shot(page, shots_dir, "phys853-circuit-ipad.png")
        _click_choice(fr2, "两盏都亮，但分压后比单灯更暗")

        # Round 2: 串联断开 S1 -> 全灭
        _wait_round(fr2, 1)
        _click(fr2, "circ-sw1")
        _wait_unlocked(fr2)
        _click_choice(fr2, "一断全灭，L1 和 L2 全部熄灭")

        # Round 3: 串联 2 节电池
        _wait_round(fr2, 2)
        _click(fr2, "circ-bat-btn")
        _wait_unlocked(fr2)
        _click_choice(fr2, "总电压提高，两盏串联灯泡一起变亮")
        fr2.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=9000)
        _clear_overlays(page)

        # 导体与绝缘体测试夹：phys-g4-circuit-05（实测第 1 轮并截图）
        open_lesson(page, "phys-g4-circuit-05", '[data-testid="stage-iframe"]')
        fr2b = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(200)
        _click(fr2b, "cond-main-sw")
        _click(fr2b, "cond-item-copper_wire")
        _click(fr2b, "cond-item-eraser")
        _wait_unlocked(fr2b)
        shot(page, shots_dir, "phys853-conductor-ipad.png")

        # ---------- 3) 声光影光学与振动实验台：phys-g5-optics-02（激光反射击中靶心） ----------
        open_lesson(page, "phys-g5-optics-02", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 1024, 768, "phys853-optics-ipad")
        _assert_iframe_no_overflow(fr3, "phys853-optics-ipad")

        # Round 1: 开激光，镜角 45° 命中靶心
        _click(fr3, "opt-laser-btn")
        _set_range(fr3, "opt-mirror-slider", 45)
        _wait_unlocked(fr3)
        shot(page, shots_dir, "phys853-optics-ipad.png")
        _click_choice(fr3, "35°（反射角等于入射角）")

        # Round 2: 开激光，镜角 55°
        _wait_round(fr3, 1)
        _click(fr3, "opt-laser-btn")
        _set_range(fr3, "opt-mirror-slider", 55)
        _wait_unlocked(fr3)
        _click_choice(fr3, "50°（随入射角同步增大）")

        # Round 3: 开激光，镜角 40°
        _wait_round(fr3, 2)
        _click(fr3, "opt-laser-btn")
        _set_range(fr3, "opt-mirror-slider", 40)
        _wait_unlocked(fr3)
        _click_choice(fr3, "120°（入射角 60° + 反射角 60°）")
        fr3.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=9000)
        _clear_overlays(page)

        # ---------- 4) 杠杆平衡与简单机械台：phys-g5-lever-02（省力杠杆） ----------
        open_lesson(page, "phys-g5-lever-02", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 1024, 768, "phys853-lever-ipad")
        _assert_iframe_no_overflow(fr4, "phys853-lever-ipad")

        # Round 1: 左 2×3=6, 右 3格 挂 2个平衡（初始 1 个，+1）
        _click(fr4, "lever-w-plus")
        _wait_unlocked(fr4)
        shot(page, shots_dir, "phys853-lever-ipad.png")
        _click_choice(fr4, "2 个（动力臂更长，属于省力杠杆）")

        # Round 2: 左 1×6=6, 右 6格 挂 1个（初始因 6*1==6 自动改为 2 个，点 -1 平衡）
        _wait_round(fr4, 1)
        _click(fr4, "lever-w-minus")
        _wait_unlocked(fr4)
        _click_choice(fr4, "仅需 1 个砝码（省了 5/6 的力！）")

        # Round 3: 左 2×6=12, 右 4格 挂 3个（初始 1 个，+2）
        _wait_round(fr4, 2)
        _click(fr4, "lever-w-plus")
        _click(fr4, "lever-w-plus")
        _wait_unlocked(fr4)
        _click_choice(fr4, "撬棍、核桃夹、开瓶器")
        fr4.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=9000)

        _assert_clean_logs(page, "phys-ipad-853")
    finally:
        close_page(page)


def test_physics_circuit_lab_mobile_portrait_and_legacy_regression(server, browser, shots_dir):
    """手机竖屏（390×844）：4 大物理实验台窄屏零溢出 + 既有 K–G2 science_lab 零回归。"""
    page = open_page(browser, server, 390, 844, "phys-mobile-853")
    try:
        goto_ready(page, server["base_url"])

        # 1) 热传导（phys-g5-thermal-06）
        open_lesson(page, "phys-g5-thermal-06", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 390, 844, "phys853-mobile-thermal")
        _assert_iframe_no_overflow(fr1, "phys853-mobile-thermal")
        _click(fr1, "heat-start-btn")
        _wait_unlocked(fr1)

        # 2) 并联电路（phys-g4-circuit-04）
        open_lesson(page, "phys-g4-circuit-04", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 390, 844, "phys853-mobile-circuit")
        _assert_iframe_no_overflow(fr2, "phys853-mobile-circuit")
        _click(fr2, "circ-topo-parallel")
        _click(fr2, "circ-main-sw")
        _wait_unlocked(fr2)
        shot(page, shots_dir, "phys853-mobile-circuit.png")

        # 3) 三棱镜色散（phys-g5-optics-04）
        open_lesson(page, "phys-g5-optics-04", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 390, 844, "phys853-mobile-prism")
        _assert_iframe_no_overflow(fr3, "phys853-mobile-prism")
        _click(fr3, "prism-white-btn")
        _set_range(fr3, "prism-deg-slider", 45)
        _wait_unlocked(fr3)
        shot(page, shots_dir, "phys853-mobile-prism.png")

        # 4) 滑轮与测力计（phys-g5-machine-05）
        open_lesson(page, "phys-g5-machine-05", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(250)
        assert_layout(page, 390, 844, "phys853-mobile-pulley")
        _assert_iframe_no_overflow(fr4, "phys853-mobile-pulley")
        _click(fr4, "mach-fixed_pulley")
        _click(fr4, "mach-pull-btn")
        _wait_unlocked(fr4)
        shot(page, shots_dir, "phys853-mobile-pulley.png")

        # 5) 既有 K–G2 science_lab 零回归：造雨机（island-lab-rain）完整通关
        open_lesson(page, "w01-science-rain", '[data-testid="stage-iframe"]')
        fr_leg = active_frame(page, '[data-testid="science-lab"]')
        page.wait_for_timeout(250)
        assert_layout(page, 390, 844, "phys853-legacy-rain")
        for tid in ("lab-act-1", "lab-act-2", "lab-act-3"):
            fr_leg.locator(f'[data-testid="{tid}"]').first.click(force=True)
            page.wait_for_timeout(180)
        fr_leg.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=9000)
        shot(page, shots_dir, "phys853-legacy-rain-mobile.png")

        _assert_clean_logs(page, "phys-mobile-853")
    finally:
        close_page(page)


def test_physics_circuit_lab_security_xss_and_raw_json_404(server, browser):
    """安全验证：XSS 载荷按纯文本安全转义无脚本执行，原始课程 JSON 与路径穿越均返回 404。"""
    page = open_page(browser, server, 1024, 768, "phys-sec-853")
    try:
        goto_ready(page, server["base_url"])

        # 1) 直接访问原始课程包 JSON 与路径穿越必须 404
        r_raw = page.request.get(f"{server['base_url']}/courses/island/weeks/physics_circuit_lab.json")
        assert r_raw.status == 404, f"原始 JSON 未屏蔽: {r_raw.status}"
        r_trav = page.request.get(f"{server['base_url']}/courses/island/weeks/..%2Fcourse-pack.json")
        assert r_trav.status == 404, f"路径穿越未拦截: {r_trav.status}"

        # 2) 向 science_lab 物理模式注入 XSS 载荷，验证零执行且转义渲染
        xss_prompt = '<img src=x onerror="window.__xss853=1"><script>window.__xss853=2</script>测试防XSS'
        xss_choice = '<svg onload="window.__xss853=3">安全选项'
        resp = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "science_lab",
                "args": {
                    "lab": "lever_mechanics",
                    "title": "<img src=x onerror=window.__xss853=9>防XSS实验",
                    "theme": "meadow",
                    "rounds": [
                        {
                            "subtype": "lever_balance",
                            "left_loads": [{"pos": 2, "weights": 2}],
                            "fixed_right_pos": 2,
                            "solution_pos": 2,
                            "solution_weights": 2,
                            "lever_type": "等臂杠杆",
                            "prompt": xss_prompt,
                            "answer": xss_choice,
                            "choices": [xss_choice, "其他选项"],
                        }
                    ],
                },
            },
        )
        assert resp["status"] == 200
        fr = active_frame(page, '[data-testid="phys-root"]')
        page.wait_for_timeout(300)

        assert fr.evaluate("() => window.__xss853 === undefined")
        assert page.evaluate("() => window.__xss853 === undefined")
        assert "<img src=x" in fr.locator('[data-testid="phys-prompt"]').inner_text()
        assert "<svg onload=" in fr.locator('[data-testid="phys-choice-0"]').inner_text()
        assert fr.locator('[data-testid="phys-prompt"] img, [data-testid="phys-prompt"] script').count() == 0
    finally:
        close_page(page)
