"""目标 #992 Playwright 双视口回归测试：
恢复启蒙岛首页语音通话默认开启 + 进站默认唤醒常驻 Task（短等待直达、慢唤醒提示与通话不可用保护、
本地语音播报「站点正在启动中」、浏览器手势拦截无感续连、主动关麦 #972 红线及安全/反向变异验证）。
"""
from __future__ import annotations

import os
import textwrap
import time

import pytest

from conftest import assert_layout, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #992 本地真实 uvicorn + SQLite + Playwright 双视口回归实测",
)

VIEWPORTS = [
    ("desktop", {"width": 1280, "height": 800}),
    ("mobile", {"width": 390, "height": 844}),
]


def _wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as exc:
            last = exc
        page.wait_for_timeout(60)
    raise AssertionError(f"wait_eval 超时({timeout_ms}ms): {expr[:140]} last={last}")


def _install_tts_probe(page, *, block_first_not_allowed: bool = False):
    block_js = "true" if block_first_not_allowed else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              window.__tts992 = {{ speaks: [], cancels: 0, blockedCount: 0, blockNext: {block_js} }};
              class FakeU992 {{
                constructor(text) {{
                  this.text = String(text || "");
                  this.lang = "zh-CN";
                  this.onstart = null;
                  this.onend = null;
                  this.onerror = null;
                }}
              }}
              Object.defineProperty(window, "SpeechSynthesisUtterance", {{ configurable: true, value: FakeU992 }});
              Object.defineProperty(window, "speechSynthesis", {{
                configurable: true,
                value: {{
                  speaking: false,
                  pending: false,
                  paused: false,
                  getVoices: () => [{{ lang: "zh-CN", name: "MockZH992" }}],
                  cancel() {{
                    if (this.speaking) window.__tts992.cancels += 1;
                    this.speaking = false;
                  }},
                  speak(u) {{
                    if (window.__tts992.blockNext) {{
                      window.__tts992.blockNext = false;
                      window.__tts992.blockedCount += 1;
                      setTimeout(() => {{ u && u.onerror && u.onerror({{ error: "not-allowed" }}); }}, 15);
                      return;
                    }}
                    this.speaking = true;
                    window.__tts992.speaks.push(String((u && u.text) || ""));
                    u && u.onstart && u.onstart();
                    setTimeout(() => {{
                      this.speaking = false;
                      u && u.onend && u.onend();
                    }}, 350);
                  }},
                }},
              }});
            }})();
            """
        )
    )


def _install_sdk_probe_992(
    page,
    *,
    init_delay_ms: int = 180,
    first_task_state: str = "running",
    second_task_state: str = "running",
    voice_enabled_pref: bool = True,
    emit_user_disabled_on_init: bool = False,
    auto_start_behavior: str = "connect",  # connect | gesture_block | no_device
    fail_first_status: int | None = None,
    fail_detail: str = "",
    boot_wake_wait_ms: int = 950,
    task_wake_poll_ms: int = 260,
):
    fail_js = "null" if fail_first_status is None else str(int(fail_first_status))
    pref_js = "true" if voice_enabled_pref else "false"
    emit_off_js = "true" if emit_user_disabled_on_init else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__kidsBootWakeWaitMs = {int(boot_wake_wait_ms)};
              window.__kidsVoiceDiagConfig = {{ taskWakePollMs: {int(task_wake_poll_ms)}, taskWakeTimeoutMs: 6000 }};
              window.__p992 = {{
                initCalls: 0,
                startCalls: [],
                stopCalls: 0,
                pushes: [],
                voiceActive: false,
                opts: null,
                failFirstStatus: {fail_js},
                autoStartBehavior: {auto_start_behavior!r},
              }};
              window.SupaiSiteSDK = {{
                create(opts) {{
                  window.__p992.opts = opts;
                  return {{
                    clientId: "cli-992-e2e",
                    isVoiceActive: () => !!window.__p992.voiceActive,
                    async init() {{
                      window.__p992.initCalls += 1;
                      const callNo = window.__p992.initCalls;
                      await new Promise((r) => setTimeout(r, callNo === 1 ? {int(init_delay_ms)} : 80));
                      if (callNo === 1 && window.__p992.failFirstStatus !== null) {{
                        const err = new Error({fail_detail!r} || ("mock_init_err_" + window.__p992.failFirstStatus));
                        err.status = window.__p992.failFirstStatus;
                        throw err;
                      }}
                      const tState = callNo === 1 ? {first_task_state!r} : {second_task_state!r};
                      if (callNo === 1 && {emit_off_js} && opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true }});
                      }}
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100,
                        task_state: tState,
                        woken: tState !== "running",
                        reused: true,
                        needs_consent: false,
                        voice_default_on: true,
                        voice_enabled_pref: {pref_js},
                      }};
                    }},
                    async startVoice(startOpts) {{
                      const explicit = !!(startOpts && startOpts.explicit);
                      window.__p992.startCalls.push({{ explicit, ts: Date.now() }});
                      if (!explicit && window.__p992.autoStartBehavior === "gesture_block") {{
                        const err = new Error("AudioContext blocked without user gesture");
                        err.name = "AutoplayError";
                        if (opts.onVoiceState) {{
                          opts.onVoiceState({{ state: "needs_gesture", detail: "需要轻触页面开启语音通话", active: false, explicitOff: false }});
                        }}
                        throw err;
                      }}
                      if (window.__p992.autoStartBehavior === "no_device") {{
                        const err = new Error("Requested device not found");
                        err.name = "NotFoundError";
                        if (opts.onVoiceState) {{
                          opts.onVoiceState({{ state: "error", name: "NotFoundError", micError: true, detail: "未检测到麦克风", active: false, explicitOff: false }});
                        }}
                        throw err;
                      }}
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "connecting", active: false, muted: false, explicitOff: false }});
                      }}
                      await new Promise((r) => setTimeout(r, 60));
                      window.__p992.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true, state: "listening", active: true }};
                    }},
                    stopVoice() {{
                      window.__p992.stopCalls += 1;
                      window.__p992.voiceActive = false;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    async pushState(po) {{
                      window.__p992.pushes.push(po || {{}});
                      return {{ ok: true }};
                    }},
                    destroy() {{}},
                  }};
                }},
              }};
            }})();
            """
        )
    )


def _check_waking_contract(snap: dict) -> list[str]:
    errs: list[str] = []
    if snap.get("btnStatus") != "waking":
        errs.append(f"waking 态 btnStatus 应为 waking，实际={snap.get('btnStatus')}")
    if snap.get("btnAriaDisabled") != "true" or snap.get("btnUnavailable") != "true":
        errs.append(f"waking 态 #btn-call 必须置不可用保护，实际={snap}")
    if snap.get("btnLabel") != "唤醒中":
        errs.append(f"waking 态按钮文案应为 唤醒中，实际={snap.get('btnLabel')}")
    speaks = snap.get("speaks") or []
    if not any("站点正在启动中" in s for s in speaks):
        errs.append(f"慢唤醒未就绪必须触发本地语音播报『站点正在启动中』，实际={speaks}")
    return errs


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal992_default_voice_on_fast_wake_and_972_hangup(server, browser, shots_dir, vp_tag, viewport):
    """R1 + R2(快启短等待直达) + R5(#972主动关麦)：
    1. 默认进站即使服务端曾残留 voice_enabled_pref=false，也自动在短等待内就绪并开启语音通话，0 多余启动语音；
    2. 主动点击 #btn-call 挂断后彻底停止外发并切回本地自动语音。
    """
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_992_fast_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    agent_posts: list[str] = []
    voice_pref_posts: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.route("**/_supai/agent/voice-pref*", lambda r: (voice_pref_posts.append(r.request.post_data or ""), r.fulfill(status=200, content_type="application/json", body='{"ok":true}')))
    for pat in ("**/_supai/agent/state*", "**/_supai/agent/message*", "**/_supai/agent/events*", "**/_supai/agent/notify*"):
        page.route(pat, lambda r: (agent_posts.append(r.request.url), r.fulfill(status=200, content_type="application/json", body='{"ok":true}')))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_tts_probe(page)
    _install_sdk_probe_992(
        page,
        init_delay_ms=160,
        first_task_state="running",
        voice_enabled_pref=False,
        emit_user_disabled_on_init=True,
        auto_start_behavior="connect",
    )

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 8000)
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)

        snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              pressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
              ariaDisabled: document.getElementById('btn-call')?.getAttribute('aria-disabled'),
              pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
              startCalls: window.__p992.startCalls,
              speaks: window.__tts992.speaks,
              bootWakeSpoken: !!window.__kidsIsland.getState().bootWakeSpoken,
              voiceCallActive: !!window.__kidsIsland.getState().voiceCallActive,
            })"""
        )
        assert snap["btnStatus"] == "connected" and snap["btnLabel"] == "通话中" and snap["pressed"] == "true", snap
        assert snap["ariaDisabled"] == "false", snap
        assert snap["pillLabel"] == "小助手在线", snap
        assert len(snap["startCalls"]) == 1 and snap["startCalls"][0]["explicit"] is False, snap
        assert snap["speaks"] == [] and snap["bootWakeSpoken"] is False, f"热态快启不应播报多余启动语音: {snap}"
        assert snap["voiceCallActive"] is True, snap
        assert len(voice_pref_posts) >= 1, "服务端残留 voice_enabled_pref=false 时应同步回写 voice_enabled=true"

        shot(page, shots_dir, f"992-{vp_tag}-01-default-voice-connected.png")
        assert_layout(page, viewport["width"], viewport["height"], f"992-fast-{vp_tag}")

        # 主动点击 #btn-call 挂断：必须彻底遵守 #972 零外发并切回本地自动语音
        page.evaluate("() => { window.__p992.pushes.length = 0; }")
        agent_posts.clear()
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 4000)
        off_snap = page.evaluate(
            """async () => {
              await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: '挂断后不得外发' });
              await fetch('/_supai/agent/state', { method: 'POST', body: JSON.stringify({ probe: 1 }) });
              window.__kidsIsland.subtitle.speak({ text: '关麦后本地自动语音恢复啦', mood: 'happy' }, { local: true });
              return {
                btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
                btnLabel: document.getElementById('call-label')?.textContent?.trim(),
                pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
                pushes: window.__p992.pushes.length,
                voiceCallActive: !!window.__kidsIsland.getState().voiceCallActive,
                localSpeaks: window.__tts992.speaks.slice(),
              };
            }"""
        )
        assert off_snap["btnStatus"] == "disabled" and off_snap["btnLabel"] == "通话已关", off_snap
        assert off_snap["pillLabel"] == "自动语音播报", off_snap
        assert off_snap["pushes"] == 0 and agent_posts == [], (off_snap, agent_posts)
        assert off_snap["voiceCallActive"] is False
        assert any("本地自动语音恢复啦" in s for s in off_snap["localSpeaks"]), off_snap
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal992_gesture_blocked_seamless_resume_and_no_device_degrade(server, browser, shots_dir, vp_tag, viewport):
    """R1(浏览器无手势策略兜底 + 无麦设备优雅降级)：
    1. 冷启动自动建连被手势策略拦截时进入 awaiting_gesture（「轻触开麦」），轻触页面任意处立即无感续连直达通话中；
    2. 无麦设备下优雅降级为可读错误态且不卡死选课主舞台。
    """
    # 1) 手势拦截 -> 首次轻触无感续连
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_992_gest_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_tts_probe(page)
    _install_sdk_probe_992(page, init_delay_ms=140, auto_start_behavior="gesture_block")

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'awaiting_gesture'", 6000)

        gest_snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              pressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
              pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
              startCalls: window.__p992.startCalls.length,
            })"""
        )
        assert gest_snap["btnStatus"] == "awaiting_gesture" and gest_snap["btnLabel"] == "点开通话", gest_snap
        assert gest_snap["pressed"] == "false", gest_snap
        assert "轻触" in gest_snap["pillLabel"], gest_snap
        assert gest_snap["startCalls"] == 1, gest_snap

        shot(page, shots_dir, f"992-{vp_tag}-02-awaiting-gesture.png")
        assert_layout(page, viewport["width"], viewport["height"], f"992-gest-{vp_tag}")

        # 轻触主舞台任意空白位置（不点 #btn-call）即可自动无感续连
        page.mouse.click(viewport["width"] // 2, viewport["height"] // 2)
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)
        after_snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              pressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
              startCalls: window.__p992.startCalls,
            })"""
        )
        assert after_snap["btnStatus"] == "connected" and after_snap["btnLabel"] == "通话中" and after_snap["pressed"] == "true", after_snap
        assert len(after_snap["startCalls"]) == 2 and after_snap["startCalls"][1]["explicit"] is True, after_snap
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()

    # 2) 无麦设备优雅降级：不伪装绿灯、不卡死选课
    ctx2 = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_992_nomic_{vp_tag}"})
    page2 = ctx2.new_page()
    page2.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    _install_tts_probe(page2)
    _install_sdk_probe_992(page2, init_delay_ms=100, auto_start_behavior="no_device")
    try:
        page2.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page2, "document.getElementById('btn-call')?.dataset.callStatus === 'error'", 6000)
        page2.click('[data-testid="open-lessons"]')
        page2.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=5000)
        assert page2.locator("#btn-call").get_attribute("aria-pressed") == "false"
    finally:
        ctx2.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal992_slow_wake_unavailable_speech_and_auto_unlock(server, browser, shots_dir, vp_tag, viewport):
    """R2 + R3 + 反向变异：
    1. 慢唤醒（init 1400ms 返回 task_state='starting'，再轮询转 'running'）：
       - 短等待窗（650ms）内 boot-overlay 显示「站点正在启动中」，超窗自动解除不死卡；
       - 解除后 #btn-call 处于 waking 不可用保护（aria-disabled=true、label='唤醒中'），点击不误触发 startVoice；
       - 本地语音立即播报 1 次「站点正在启动中」（不依赖未就绪 Agent）；
       - Task 就绪后自动解锁 #btn-call、自动开启语音通话并立刻中止本地语音（零叠音）。
    2. 反向变异验证 _check_waking_contract 必红拦截。
    """
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_992_slow_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_tts_probe(page, block_first_not_allowed=False)
    _install_sdk_probe_992(
        page,
        init_delay_ms=1400,
        first_task_state="starting",
        second_task_state="running",
        boot_wake_wait_ms=550,
        task_wake_poll_ms=1100,
    )

    try:
        t0 = time.monotonic()
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 5000)
        ready_ms = round((time.monotonic() - t0) * 1000)
        assert ready_ms >= 450, f"慢唤醒应先经历短等待窗口而非 0ms 跳过: {ready_ms}ms"
        assert ready_ms < 1800, f"慢唤醒不得死卡首屏: {ready_ms}ms"

        _wait_eval(page, "window.__tts992.speaks.length >= 1", 3000)
        waking_snap = page.evaluate(
            """() => {
              const btn = document.getElementById('btn-call');
              return {
                btnStatus: btn?.dataset.callStatus,
                btnLabel: document.getElementById('call-label')?.textContent?.trim(),
                btnAriaDisabled: btn?.getAttribute('aria-disabled'),
                btnUnavailable: btn?.dataset.callUnavailable,
                pillState: document.getElementById('assistant-status-pill')?.dataset.state,
                pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
                speaks: window.__tts992.speaks.slice(),
                startCalls: window.__p992.startCalls.length,
              };
            }"""
        )
        assert _check_waking_contract(waking_snap) == [], waking_snap
        assert waking_snap["pillState"] == "waking" and "叫醒" in waking_snap["pillLabel"], waking_snap
        assert waking_snap["startCalls"] == 0, waking_snap
        assert sum(1 for s in waking_snap["speaks"] if "站点正在启动中" in s) == 1, waking_snap

        # 唤醒期间确认 Playwright 识别 #btn-call 处于不可用状态，且真实点击坐标（force=True）不得触发 startVoice
        assert page.locator("#btn-call").is_disabled() is True, "waking 态 #btn-call 应被识别为不可用"
        page.locator("#btn-call").click(force=True)
        page.wait_for_timeout(120)
        assert page.evaluate("() => window.__p992.startCalls.length") == 0

        # 反向变异自检：破坏 aria-disabled 或删除「站点正在启动中」语音，契约函数必须判红
        assert _check_waking_contract({**waking_snap, "btnAriaDisabled": "false"}) != []
        assert _check_waking_contract({**waking_snap, "speaks": []}) != []

        shot(page, shots_dir, f"992-{vp_tag}-03-waking-unavailable.png")
        assert_layout(page, viewport["width"], viewport["height"], f"992-waking-{vp_tag}")

        # 等待 Task 轮询转 running -> 自动解锁 #btn-call 并自动开启语音通话
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 8000)
        done_snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              ariaDisabled: document.getElementById('btn-call')?.getAttribute('aria-disabled'),
              startCalls: window.__p992.startCalls.length,
              speaksCount: window.__tts992.speaks.filter(s => s.includes('站点正在启动中')).length,
              arbiterOverlaps: window.__kidsIsland.getState().audioArbiter?.overlapViolations || 0,
            })"""
        )
        assert done_snap["btnStatus"] == "connected" and done_snap["btnLabel"] == "通话中", done_snap
        assert done_snap["ariaDisabled"] == "false" and done_snap["startCalls"] == 1, done_snap
        assert done_snap["speaksCount"] == 1, f"同一次冷启最多播报 1 次启动语音: {done_snap}"
        assert done_snap["arbiterOverlaps"] == 0, done_snap
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal992_speech_gesture_retry_and_wake_failure_xss_security(server, browser):
    """R3(无手势拦截本地语音时点击置灰 #btn-call 立即补播) + 唤醒失败降级与 XSS/凭据脱敏安全验证。"""
    # 1) 本地语音首次被浏览器 not-allowed 拦截 -> 点置灰 #btn-call 立即补播「站点正在启动中」
    ctx1 = browser.new_context(viewport={"width": 390, "height": 844}, extra_http_headers={"X-Supai-User": "e2e_992_tts_retry"})
    page1 = ctx1.new_page()
    page1.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    _install_tts_probe(page1, block_first_not_allowed=True)
    _install_sdk_probe_992(page1, init_delay_ms=2800, first_task_state="running", boot_wake_wait_ms=450)
    try:
        page1.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page1, "document.body.dataset.ready === 'true'", 5000)
        _wait_eval(page1, "window.__tts992.blockedCount >= 1", 3000)
        page1.wait_for_timeout(180)
        assert page1.evaluate("() => window.__tts992.speaks.length") == 0
        assert page1.evaluate("() => document.getElementById('btn-call')?.dataset.callStatus") == "waking"

        # 确认置灰 #btn-call 处于不可用状态，真实轻触点击（force=True）不触发误连且立刻补播一次「站点正在启动中」
        assert page1.locator("#btn-call").is_disabled() is True
        page1.locator("#btn-call").click(force=True)
        _wait_eval(page1, "window.__tts992.speaks.some(s => s.includes('站点正在启动中'))", 3000)
        assert page1.evaluate("() => window.__p992.startCalls.length") == 0
        # 随后 init 完成 -> 自动建连直达 connected
        _wait_eval(page1, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 7000)
    finally:
        ctx1.close()

    # 2) 唤醒失败（504 + XSS + Bearer 敏感词）-> 不卡死在 waking、0 XSS、0 令牌泄露、可一键重试恢复
    ctx2 = browser.new_context(viewport={"width": 1280, "height": 800}, extra_http_headers={"X-Supai-User": "e2e_992_fail_sec"})
    page2 = ctx2.new_page()
    page2.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    _install_tts_probe(page2)
    _install_sdk_probe_992(
        page2,
        init_delay_ms=700,
        fail_first_status=504,
        fail_detail='Bearer sk-992-secret-token <img src=x onerror="window.__xss992=1"> wake_failed',
        boot_wake_wait_ms=300,
    )
    try:
        page2.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page2, "document.getElementById('btn-call')?.dataset.callStatus === 'error'", 6000)
        sec = page2.evaluate(
            """() => ({
              btnAriaDisabled: document.getElementById('btn-call')?.getAttribute('aria-disabled'),
              bodyText: document.body.innerText || '',
              xssRan: window.__xss992 !== undefined,
              injectedImgs: document.querySelectorAll('img[src="x"]').length,
            })"""
        )
        assert sec["btnAriaDisabled"] == "false", f"唤醒失败后按钮必须解除不可用态允许重试: {sec}"
        assert sec["xssRan"] is False and sec["injectedImgs"] == 0, sec
        assert "sk-992-secret-token" not in sec["bodyText"], "严禁泄露敏感凭据"

        # 点击重试 -> 成功恢复连接
        page2.click("#btn-call")
        _wait_eval(page2, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 6000)
    finally:
        ctx2.close()
