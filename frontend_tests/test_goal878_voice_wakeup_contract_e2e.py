"""目标 #878 前端语音/唤醒防复发契约与双视口（1024×768 & 390×844）Playwright 回归测试。

针对近 14 天 4 次故障（#707/#812/#837/#847）深度复盘后发现的站点侧残留契约盲区建立硬门禁：
1. 冷启动慢唤醒竞态防护：`SupaiSdkBridge.init()` 在途期间用户点击「重新叫醒小助手」必须合并等待同一 Promise，
   绝不提前返回导致 `wakeAssistant()` 绕过 `voiceOwned` 并发起第二路 `VoiceCallClient` 抢麦/双开 WS；
2. SDK 语音状态集合与打断契约：`mapSdkVoiceStateToCallState({ state: "user_speaking" | "user-speaking" })`
   在省略 `active` 时仍必须判为 `connected`（不假掉线回 `standby`），且 `user_speaking` / `onLocalSpeechInterrupt`
   毫秒级打断本地播报保持零叠音（`overlapViolations === 0`, `activeSpeakerCount <= 1`）；
3. 403 / 麦克风拒权失败态与健康定时器回收 + 双视口文字兜底 + 零技术黑话 + XSS/令牌脱敏安全校验；
4. Android WebView / 无平台 TTS 时 `speechSynthesis.onerror("synthesis-failed")` 必须 0 延迟释麦并给出可见提示，绝不静默吞错。
"""
from __future__ import annotations

import json
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from frontend_tests.conftest import (
    REPO_ROOT,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    layout_metrics,
    shot,
)

VIEWPORTS = [
    (1024, 768, "1024x768"),
    (390, 844, "390x844"),
]

FORBIDDEN_VISIBLE_JARGON = [
    "智能语音协调中",
    "协调中",
    "同路平台 SDK",
    "Permissions-Policy",
    "WebSocket",
    "AudioContext",
    "NotAllowedError",
    "待平台 #699",
    "目标 #699",
    "（0帧）",
    "HTTP 403",
    "（403）",
    "（502）",
]


@pytest.fixture(scope="module")
def g878_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-878-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="878-e2e-secret-never-leak",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        tonglu_api_base="",
        bridge_screenshot_cooldown_sec=0,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=uv.run, daemon=True)
    t.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "878 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}"}
    uv.should_exit = True
    t.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_page_878(playwright_inst, width: int, height: int, owner: str):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
    )
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        extra_http_headers={"X-Supai-User": owner},
    )
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page._kids_context = ctx
    page._kids_logs = []
    page.on("console", lambda m: page._kids_logs.append((m.type, m.text[:300])))
    page.on("pageerror", lambda e: page._kids_logs.append(("pageerror", str(e)[:300])))
    return browser, page


def _assert_zero_jargon_and_no_errors(page, *, allow_http_status: tuple[int, ...] = ()):
    body_text = page.evaluate("() => (document.body && document.body.innerText) || ''")
    for bad in FORBIDDEN_VISIBLE_JARGON:
        assert bad not in body_text, f"页面可见文本泄露技术黑话 {bad!r}"
    console_errs = []
    for kind, msg in page._kids_logs:
        if kind != "error":
            continue
        if any(f"status of {code}" in msg for code in allow_http_status):
            continue
        console_errs.append(msg)
    page_errs = [msg for kind, msg in page._kids_logs if kind == "pageerror"]
    assert not console_errs, f"发现 console error: {console_errs}"
    assert not page_errs, f"发现 pageerror: {page_errs}"


def test_878_cold_start_concurrent_wake_coalesces_init_without_dual_connect(playwright_inst, g878_env):
    """慢冷启动期间并发触发 wakeAssistant 必须合并等待同一 sdk.init Promise，严禁绕过 SDK 双开通话。"""
    browser, page = _open_page_878(playwright_inst, 390, 844, owner="owner_878_coalesce")
    ticket_hits: list[str] = []
    try:
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ok": True, "enabled": True, "ws_path": "/_supai/voice-call/ws"}),
            ),
        )
        page.route(
            "**/_supai/voice-call/ticket",
            lambda route: (
                ticket_hits.append(route.request.url),
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ticket": "tk_legacy_should_not_be_called", "ws_path": "/_supai/voice-call/ws"}),
                ),
            ),
        )
        page.add_init_script(
            """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__g878 = { initCalls: 0, startVoiceCalls: 0, opts: null, active: false };
  window.SupaiSiteSDK = {
    create(opts) {
      window.__g878.opts = opts;
      return {
        clientId: "cl_878_slow_init",
        isVoiceActive() { return window.__g878.active; },
        isUplinkPaused() { return false; },
        setUplinkPaused() { return true; },
        async init() {
          window.__g878.initCalls += 1;
          await new Promise((r) => setTimeout(r, 750));
          window.__g878.active = true;
          opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
          return {
            task_no: 2100,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState() { return { ok: true }; },
        async startVoice() {
          window.__g878.startVoiceCalls += 1;
          window.__g878.active = true;
          opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
          return { ok: true, state: "listening", active: true };
        },
        stopVoice() { window.__g878.active = false; },
      };
    },
  };
})();
"""
        )
        goto_ready(page, g878_env["base_url"])

        # 在 sdk.init() 仍处于 loading（750ms 未完成）时立即触发 wakeAssistant
        res = page.evaluate(
            """async () => {
              const beforeStatus = window.__kidsIsland.supaiSdk.getState().status;
              const p1 = window.__kidsIsland.wakeAssistant({ reason: "slow_cold_retry_1", openVoice: true, silent: true });
              const p2 = window.__kidsIsland.wakeAssistant({ reason: "slow_cold_retry_2", openVoice: true, silent: true });
              const [r1, r2] = await Promise.all([p1, p2]);
              return {
                beforeStatus,
                r1Ok: !!(r1 && r1.ok),
                r2Ok: !!(r2 && r2.ok),
                initCalls: window.__g878.initCalls,
                voiceOwned: !!window.__kidsSupaiSdkVoiceOwned,
                callStatus: window.__kidsIsland.getState().voiceCall.status,
                assistantState: window.__kidsIsland.getState().assistantStatus.assistantState,
              };
            }"""
        )
        assert res["initCalls"] == 1, f"并发 wakeAssistant 不得重复或穿透 sdk.init: {res}"
        assert res["voiceOwned"] is True, res
        assert res["callStatus"] == "connected", res
        assert res["assistantState"] == "ready", res
        assert len(ticket_hits) == 0, f"在 SDK 接管冷启动期间绝不能回退直连 /_supai/voice-call/ticket: {ticket_hits}"
        _assert_zero_jargon_and_no_errors(page)
    finally:
        close_page(page)
        browser.close()


def test_878_user_speaking_state_mapping_and_zero_overlap_interrupt(playwright_inst, g878_env):
    """user_speaking / user-speaking（即使省略 active）必须保持 connected 且毫秒级打断本地播报（0 叠音）。"""
    browser, page = _open_page_878(playwright_inst, 1024, 768, owner="owner_878_interrupt")
    try:
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ok": True, "enabled": True, "ws_path": "/_supai/voice-call/ws"}),
            ),
        )
        page.add_init_script(
            """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__g878Int = { opts: null, active: true };
  window.SupaiSiteSDK = {
    create(opts) {
      window.__g878Int.opts = opts;
      return {
        clientId: "cl_878_int",
        isVoiceActive() { return window.__g878Int.active; },
        isUplinkPaused() { return false; },
        setUplinkPaused() { return true; },
        async init() {
          opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
          return {
            task_no: 2100,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState() { return { ok: true }; },
        async startVoice() { return { ok: true, state: "listening", active: true }; },
        stopVoice() { window.__g878Int.active = false; },
      };
    },
  };
})();
"""
        )
        goto_ready(page, g878_env["base_url"])
        page.wait_for_function("() => window.__kidsIsland.getState().voiceCall.status === 'connected'", timeout=5000)

        # 1. 模块级契约：mapSdkVoiceStateToCallState 在无 active 字段下识别 user_speaking / user-speaking
        mapped = page.evaluate(
            """async () => {
              const mod = await import('/js/voice-call-client.js');
              return {
                us1: mod.mapSdkVoiceStateToCallState({ state: 'user_speaking' }),
                us2: mod.mapSdkVoiceStateToCallState({ state: 'user-speaking' }),
              };
            }"""
        )
        assert mapped["us1"]["status"] == "connected", mapped
        assert mapped["us2"]["status"] == "connected", mapped

        # 2. 启动本地播报，再触发 SDK user_speaking + onLocalSpeechInterrupt，验证立即打断、零叠音、按钮不假掉线
        after = page.evaluate(
            """() => {
              const started = window.__kidsIsland.subtitle.speakUserDemo({ text: '这是一段正在播报的示范题目文字。' });
              const speakingBefore = window.__kidsIsland.subtitle.getState().speaking;
              window.__g878Int.opts.onVoiceState({ state: 'user_speaking' });
              window.__g878Int.opts.onLocalSpeechInterrupt({ reason: 'vad_barge_in' });
              const st = window.__kidsIsland.getState();
              return {
                started,
                speakingBefore,
                speakingAfter: st.subtitle.speaking,
                callStatus: st.voiceCall.status,
                callLabel: (document.querySelector('#call-label') || {}).textContent || '',
                arbiter: st.audioArbiter,
              };
            }"""
        )
        assert after["started"] is True
        assert after["speakingAfter"] is False, after
        assert after["callStatus"] == "connected", f"user_speaking 期间按钮不得误掉线: {after}"
        assert after["callLabel"] == "通话中", after
        assert after["arbiter"]["activeSpeakerCount"] <= 1, after
        assert after["arbiter"]["metrics"]["overlapViolations"] == 0, after
        assert after["arbiter"]["metrics"]["interruptCount"] >= 1, after
        _assert_zero_jargon_and_no_errors(page)
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_878_sdk_403_and_mic_denied_stop_timer_no_jargon_and_text_fallback(
    playwright_inst, g878_env, shots_dir, width: int, height: int, vp_tag: str
):
    """双视口验证：403 立即发射错误态 + 拒权后停止健康轮询 + XSS/令牌 0 泄露 + 文字兜底 100% 可用。"""
    browser, page = _open_page_878(playwright_inst, width, height, owner=f"owner_878_{vp_tag}")
    try:
        # 场景 A：sdk.init() 返回 403 且夹带敏感令牌与 XSS 载荷
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=403,
                content_type="application/json",
                body=json.dumps({"error": "permission_not_approved"}),
            ),
        )
        page.add_init_script(
            """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__g878Err = { mode: "init_403", opts: null };
  window.SupaiSiteSDK = {
    create(opts) {
      window.__g878Err.opts = opts;
      return {
        clientId: "cl_878_err",
        isVoiceActive() { return false; },
        isUplinkPaused() { return false; },
        setUplinkPaused() { return true; },
        async init() {
          if (window.__g878Err.mode === "init_403") {
            const err = new Error('HTTP 403 Bearer sk-secret-878-do-not-leak <img src=x onerror="window.__xss878=1">');
            err.status = 403;
            throw err;
          }
          return {
            task_no: 2100,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState() { return { ok: true }; },
        async startVoice() {
          const err = new Error('NotAllowedError x-supai-token=tok_878_secret_leak <svg onload="window.__xss878=2">');
          err.name = "NotAllowedError";
          throw err;
        },
        stopVoice() {},
      };
    },
  };
})();
"""
        )
        goto_ready(page, g878_env["base_url"])
        page.wait_for_function(
            "() => window.__kidsIsland.supaiSdk && window.__kidsIsland.supaiSdk.getState().status === 'not_approved'",
            timeout=5000,
        )
        page.wait_for_timeout(200)

        st_403 = page.evaluate(
            """() => {
              const btn = document.querySelector('#btn-call');
              return {
                sdk: window.__kidsIsland.supaiSdk.getState(),
                vc: window.__kidsIsland.getState().voiceCall,
                as: window.__kidsIsland.getState().assistantStatus,
                ariaPressed: btn ? btn.getAttribute('aria-pressed') : null,
                callLabel: (document.querySelector('#call-label') || {}).textContent || '',
                bodyText: document.body.innerText,
                xssFired: !!window.__xss878,
              };
            }"""
        )
        assert st_403["ariaPressed"] == "false", st_403
        assert st_403["callLabel"] != "通话中", st_403
        assert st_403["as"]["assistantState"] == "disconnected", st_403
        assert st_403["xssFired"] is False
        assert "sk-secret-878-do-not-leak" not in st_403["bodyText"]
        assert "sk-secret-878-do-not-leak" not in json.dumps(st_403["as"], ensure_ascii=False)

        # 验证文字兜底输入发送在双视口下即时可用且有用户回显
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page.fill('[data-testid="talk-input"]', "我想玩数数游戏")
        page.click('[data-testid="talk-send"]')
        page.wait_for_function(
            "() => (window.__kidsIsland.getState().assistantStatus.userEcho || '').includes('我想玩数数游戏')",
            timeout=5000,
        )
        shot(page, shots_dir, f"878_sdk_403_fallback_{vp_tag}.png")
        if page.locator('[data-testid="talk-layer"]').is_visible():
            page.click('[data-testid="close-talk"]')
            page.wait_for_selector('[data-testid="talk-layer"]', state="hidden")

        # 场景 B：权限恢复后 init 成功，但 startVoice 抛 NotAllowedError + 敏感令牌，验证 _healthTimer 立刻归 null
        st_denied = page.evaluate(
            """async () => {
              window.__g878Err.mode = "mic_denied";
              await window.__kidsIsland.supaiSdk.init();
              const res = await window.__kidsIsland.supaiSdk.setVoiceEnabled(true);
              const timerAfterFail = window.__kidsIsland.supaiSdk._healthTimer;
              return {
                res,
                timerIsNull: timerAfterFail === null,
                callStatus: window.__kidsIsland.getState().voiceCall.status,
                callLabel: (document.querySelector('#call-label') || {}).textContent || '',
                ariaPressed: (document.querySelector('#btn-call') || {}).getAttribute('aria-pressed'),
                as: window.__kidsIsland.getState().assistantStatus,
                bodyText: document.body.innerText,
                xssFired: !!window.__xss878,
              };
            }"""
        )
        assert st_denied["res"]["ok"] is False, st_denied
        assert st_denied["res"]["errorCode"] == "denied", st_denied
        assert st_denied["timerIsNull"] is True, "startVoice 失败后必须立即停止 _healthTimer"
        assert st_denied["ariaPressed"] == "false", st_denied
        assert st_denied["callLabel"] == "通话受限", st_denied
        assert st_denied["xssFired"] is False
        assert "tok_878_secret_leak" not in st_denied["bodyText"]
        assert "tok_878_secret_leak" not in json.dumps(st_denied["as"], ensure_ascii=False)

        # 展开人话诊断面板并核查双视口布局零溢出
        page.click('[data-testid="assistant-status-pill"]')
        page.wait_for_selector('[data-testid="assistant-diag-panel"]:not([hidden])')
        shot(page, shots_dir, f"878_mic_denied_diag_{vp_tag}.png")
        page.click('[data-testid="assistant-status-pill"]')
        page.wait_for_selector('[data-testid="assistant-diag-panel"]', state="hidden")

        assert_layout(page, width, height, f"878-{vp_tag}")
        _assert_zero_jargon_and_no_errors(page, allow_http_status=(403,))
    finally:
        close_page(page)
        browser.close()


def test_878_speech_onerror_without_platform_tts_surfaces_unavailable_and_releases_gate(playwright_inst, g878_env):
    """platformTtsEnabled=false 且 speechSynthesis 报错（synthesis-failed）时必须 0 延迟释麦并提示“朗读暂不可用”。"""
    browser, page = _open_page_878(playwright_inst, 390, 844, owner="owner_878_tts_err")
    try:
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ok": True, "enabled": False}),
            ),
        )
        page.add_init_script(
            """
(() => {
  if (window.parent !== window) return;
  class FakeUtterance {
    constructor(text) {
      this.text = text;
      this.lang = "zh-CN";
      this.onstart = null;
      this.onend = null;
      this.onerror = null;
    }
  }
  const fakeSynth = {
    speaking: false,
    pending: false,
    paused: false,
    getVoices() { return [{ name: "FakeZH", lang: "zh-CN" }]; },
    cancel() {},
    resume() {},
    speak(u) {
      setTimeout(() => {
        if (u && typeof u.onerror === "function") {
          u.onerror({ error: "synthesis-failed" });
        }
      }, 30);
    },
  };
  try {
    Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, value: FakeUtterance });
    Object.defineProperty(window, "speechSynthesis", { configurable: true, value: fakeSynth });
  } catch (e) {}
})();
"""
        )
        goto_ready(page, g878_env["base_url"])
        res = page.evaluate(
            """async () => {
              window.__kidsIsland.subtitle.setPlatformTtsEnabled(false);
              window.__kidsIsland.subtitle.speakUserDemo({ text: "试听一下失败提示" });
              await new Promise((r) => setTimeout(r, 180));
              const st = window.__kidsIsland.getState();
              return {
                speaking: st.subtitle.speaking,
                unavailableCount: st.subtitle.ttsUnavailableCount,
                ttsError: st.subtitle.ttsError,
                statusText: (document.querySelector('#audio-status') || {}).textContent || '',
                uplinkPaused: st.uplinkGate ? st.uplinkGate.paused : false,
              };
            }"""
        )
        assert res["speaking"] is False, res
        assert res["uplinkPaused"] is False, res
        assert res["unavailableCount"] >= 1, f"speechSynthesis 报错且无平台 TTS 时必须走 _handleTtsUnavailable: {res}"
        assert "朗读暂不可用" in res["statusText"], res
        _assert_zero_jargon_and_no_errors(page)
    finally:
        close_page(page)
        browser.close()
