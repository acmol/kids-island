"""目标 #939 回归与端到端测试：
1. P1-1（慢网 /_supai/sdk.js 超时回退旧 WS 握手致 1008 bad_frame 哑火）：
   - 放宽默认 SDK 脚本加载超时 >= 20000ms，支持超时后脚本晚加载 onload 自动恢复接管；
   - 托管站严禁在 SDK 慢加载/未接管时绕过 SDK 发送缺失 audio/tts 的旧版 hello 帧触发 WS 1008 bad_frame；
   - buildVoiceCallHelloFrame 严格对齐主平台 /_supai/voice-call/ws 协议（audio.format=pcm_s16le, audio.rate=16000, tts.formats）；
   - WS 收到 {"type":"error","code":"bad_frame"} + closeCode 1008 时显式切入 error 态并记诊断日志，绝不静默卡死 mic_only。
2. P2-1：手机 390x844 语音报错态底部 #subtitle-rail 核心提示（如「未找到麦克风」）完整可见、零截断、零横向溢出。
3. P2-3：手机与桌面端 #talk-layer 弹窗内仅保留 1 个「重新叫醒小助手」按钮（移除快捷区重复胶囊）。
4. P2-4：顶栏 #btn-call 在 standby 未连上 WS 前绝不呈绿色「通话开」（aria-pressed="false"，浅琥珀中性态），仅真实连上 connected 才亮绿灯「通话中」。
5. 安全校验：WS 1008 / SDK 晚加载错误详情含 XSS 载荷与敏感令牌时 0 执行、0 凭据泄露、0 黑话外露。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import pytest

from frontend_tests.conftest import (
    REPO_ROOT,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    layout_metrics,
    open_page,
    shot,
)

VIEWPORTS = [
    (1280, 800, "desktop-1280x800"),
    (390, 844, "mobile-390x844"),
]

FORBIDDEN_JARGON = (
    "智能语音协调中",
    "协调中",
    "bad_frame",
    "WebSocket",
    "1008",
    "Permissions-Policy",
    "AudioContext",
    "getUserMedia",
    "sdk_not_present",
)


def _assert_zero_jargon(page, label: str) -> None:
    body_text = page.evaluate("() => document.body ? document.body.innerText : ''")
    for word in FORBIDDEN_JARGON:
        assert word not in body_text, f"[{label}] 页面出现禁止技术黑话 {word!r}: {body_text[:400]}"


def _open_mic_context(playwright_inst, width: int, height: int, owner: str):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=[
            "--disable-dev-shm-usage",
            "--autoplay-policy=no-user-gesture-required",
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
        ],
    )
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        permissions=["microphone"],
        extra_http_headers={"X-Supai-User": owner},
    )
    page = ctx.new_page()
    page._kids_context = ctx
    page._kids_logs = []
    console_logs: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: (console_logs.append(m.text), console_errors.append(m.text) if m.type == "error" else None))
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    return browser, page, console_logs, console_errors, page_errors


def test_939_static_contract_sdk_timeout_and_hello_frame_and_sw_version():
    """静态契约检查：默认 SDK 加载超时 >= 20s、静态 HTML 初载不为绿灯通话开、#talk-quick 无重复唤醒按钮。"""
    bridge_src = (REPO_ROOT / "frontend" / "js" / "supai-sdk-bridge.js").read_text("utf-8")
    index_html = (REPO_ROOT / "frontend" / "index.html").read_text("utf-8")
    vcc_src = (REPO_ROOT / "frontend" / "js" / "voice-call-client.js").read_text("utf-8")
    voice_src = (REPO_ROOT / "frontend" / "js" / "voice.js").read_text("utf-8")

    # 1. supai-sdk-bridge.js 不得再使用 8000ms 硬超时
    assert "8000)" not in bridge_src, "supai-sdk-bridge.js 仍残留 8000ms 硬超时"
    m_timeout = re.search(r"DEFAULT_SDK_SCRIPT_TIMEOUT_MS\s*=\s*(\d+)", bridge_src)
    assert m_timeout and int(m_timeout.group(1)) >= 20000, f"默认 SDK 脚本超时应 >= 20000ms，实际: {m_timeout}"

    # 2. voice-call-client.js 与 voice.js 必须使用带 audio + tts 字段的标准 hello 握手帧
    assert "buildVoiceCallHelloFrame" in vcc_src, "voice-call-client.js 应导出标准 buildVoiceCallHelloFrame"
    assert '"pcm_s16le"' in vcc_src and "formats" in vcc_src, "voice-call-client.js 握手帧缺少 pcm_s16le/tts.formats"
    assert "formats" in voice_src, "voice.js 握手帧缺少 tts.formats"

    # 3. P2-3：index.html 中 #talk-layer 仅允许存在 1 个「重新叫醒小助手」按钮
    talk_block = index_html[index_html.index('id="talk-layer"'):index_html.index('id="rest-layer"')]
    assert talk_block.count("重新叫醒小助手") == 1, f"#talk-layer 出现重复「重新叫醒小助手」按钮，数量={talk_block.count('重新叫醒小助手')}"
    assert 'data-testid="quick-wake-assistant"' not in talk_block, "#talk-quick 仍残留重复的 quick-wake-assistant"

    # 4. P2-4：静态 HTML 中 #btn-call 初载不得自带绿色 class on 与 通话开
    btn_m = re.search(r'<button[^>]*id="btn-call"[^>]*>.*?</button>', index_html, flags=re.S)
    assert btn_m, "未找到 #btn-call"
    btn_html = btn_m.group(0)
    assert 'aria-pressed="false"' in btn_html, f"#btn-call 初载 aria-pressed 必须为 false: {btn_html}"
    assert ">通话开<" not in btn_html, f"#btn-call 初载标签不得写死「通话开」: {btn_html}"
    assert "call-btn on" not in btn_html, f"#btn-call 初载不得带绿色 .on 类: {btn_html}"


def test_939_p1_sdk_slow_load_late_recovery_and_zero_bad_frame_1008(playwright_inst, server, shots_dir):
    """P1-1 真实浏览器回归：/_supai/sdk.js 超过超时后延迟返回 200，绝不撞 WS 1008 bad_frame，并自动恢复 SDK 接管。"""
    if server["external"]:
        pytest.skip("仅本地真实服务验证可控慢网与严格协议 WS 探针")

    browser, page, console_logs, console_errors, page_errors = _open_mic_context(
        playwright_inst, 1280, 800, "owner-939-p1-late-sdk"
    )
    try:
        # 延迟 650ms 返回 /_supai/sdk.js（超过注入的 250ms 超时窗口），模拟真实慢网晚加载场景
        sdk_js_body = """
        window.__sdk939 = { createCount: 0, initCount: 0, startVoiceCount: 0, opts: null, voiceActive: false };
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk939.createCount += 1;
            window.__sdk939.opts = opts;
            return {
              clientId: "cl_939_late_recovered",
              isVoiceActive() { return window.__sdk939.voiceActive; },
              isUplinkPaused() { return false; },
              setUplinkPaused() { return true; },
              async init() {
                window.__sdk939.initCount += 1;
                window.__sdk939.voiceActive = true;
                if (opts && typeof opts.onVoiceState === "function") {
                  opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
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
                window.__sdk939.startVoiceCount += 1;
                window.__sdk939.voiceActive = true;
                if (opts && typeof opts.onVoiceState === "function") {
                  opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
                }
                return { ok: true, state: "listening", active: true };
              },
              stopVoice() { window.__sdk939.voiceActive = false; },
            };
          },
        };
        """

        def _slow_sdk_route(route):
            time.sleep(0.65)
            route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=sdk_js_body)

        page.route("**/_supai/sdk.js", _slow_sdk_route)
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"enabled": True, "ws_path": "/_supai/voice-call/ws", "ticket_url": "/_supai/voice-call/ticket"}),
            ),
        )
        page.route(
            "**/_supai/voice-call/ticket",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ticket": "tk_939_strict", "ws_path": "/_supai/voice-call/ws"}),
            ),
        )

        # 注入严格复刻主平台 voice_call_routes.py:423-429 的 WS 探针
        page.add_init_script(
            """
            (() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__kidsVoiceDiagConfig = { sdkLoadTimeoutMs: 250 };
              window.__ws939 = { opened: 0, hellos: [], badFrames: 0, close1008: 0 };
              const NativeWS = window.WebSocket;
              class StrictPlatformWS {
                constructor(url) {
                  this.url = String(url || "");
                  if (!this.url.includes("/_supai/voice-call/ws")) {
                    return new NativeWS(url);
                  }
                  this.readyState = 0;
                  this.bufferedAmount = 0;
                  this.binaryType = "arraybuffer";
                  window.__ws939.opened += 1;
                  setTimeout(() => {
                    this.readyState = 1;
                    if (this.onopen) this.onopen({});
                  }, 15);
                }
                send(data) {
                  if (typeof data !== "string") return;
                  let msg = null;
                  try { msg = JSON.parse(data); } catch (e) { return; }
                  if (msg && msg.type === "hello") {
                    window.__ws939.hellos.push(msg);
                    const audio = msg.audio || {};
                    const tts = msg.tts || {};
                    const hasValidAudio = audio.format === "pcm_s16le" && audio.rate === 16000;
                    const hasValidTts = Array.isArray(tts.formats) && tts.formats.includes("pcm_s16le");
                    if (!hasValidAudio || !hasValidTts) {
                      window.__ws939.badFrames += 1;
                      window.__ws939.close1008 += 1;
                      setTimeout(() => {
                        if (this.onmessage) {
                          this.onmessage({ data: JSON.stringify({ type: "error", code: "bad_frame" }) });
                        }
                        this.readyState = 3;
                        if (this.onclose) this.onclose({ code: 1008, reason: "bad_frame" });
                      }, 15);
                      return;
                    }
                    setTimeout(() => {
                      if (this.onmessage) {
                        this.onmessage({ data: JSON.stringify({ type: "ready", tts: { rate: 24000, format: "pcm_s16le" } }) });
                      }
                    }, 15);
                  }
                }
                close(code = 1000) {
                  this.readyState = 3;
                  if (this.onclose) this.onclose({ code });
                }
              }
              StrictPlatformWS.OPEN = 1;
              window.WebSocket = StrictPlatformWS;
            })();
            """
        )

        goto_ready(page, server["base_url"])

        # 等待晚加载的 /_supai/sdk.js 到达并自动恢复接管
        page.wait_for_function(
            "() => window.__kidsSupaiSdkVoiceOwned === true && window.__kidsIsland.getState().voiceCall.status === 'connected'",
            timeout=6000,
        )
        page.wait_for_timeout(150)

        snap = page.evaluate(
            """() => ({
              ws: window.__ws939,
              sdk939: window.__sdk939,
              voiceOwned: window.__kidsSupaiSdkVoiceOwned,
              state: window.__kidsIsland.getState(),
              callClass: document.getElementById("btn-call")?.className || "",
              callStatus: document.getElementById("btn-call")?.dataset.callStatus || "",
              callLabel: document.getElementById("call-label")?.textContent?.trim() || "",
              callPressed: document.getElementById("btn-call")?.getAttribute("aria-pressed"),
            })"""
        )

        assert snap["ws"]["badFrames"] == 0, f"仍向服务端发送了不兼容旧版 hello 帧触发 bad_frame: {snap['ws']}"
        assert snap["ws"]["close1008"] == 0, f"仍触发了 WS closeCode 1008: {snap['ws']}"
        assert snap["ws"]["opened"] == 0, f"托管站慢网期不应绕过 SDK 私自直连旧 WS: {snap['ws']}"
        assert snap["voiceOwned"] is True, f"晚加载后未恢复 SDK 接管: {snap}"
        assert snap["state"]["supaiSdk"]["status"] == "connected", snap["state"]["supaiSdk"]
        assert snap["state"]["supaiSdk"]["sdkLateRecovered"] is True, snap["state"]["supaiSdk"]
        assert snap["state"]["voiceCall"]["status"] == "connected", snap["state"]["voiceCall"]
        assert snap["callStatus"] == "connected" and snap["callLabel"] == "通话中" and snap["callPressed"] == "true"
        assert any("[kids-island][voice-diag] sdk_script_timeout" in l for l in console_logs), console_logs
        assert any("[kids-island][voice-diag] sdk_late_recovered" in l for l in console_logs), console_logs

        # 额外模块级验证：buildVoiceCallHelloFrame 严格产出带 audio + tts 的标准帧，且收到 error+1008 绝不静默退回 mic_only
        mod_check = page.evaluate(
            """async () => {
              const mod = await import("/js/voice-call-client.js");
              const stdFrame = mod.buildVoiceCallHelloFrame({ ticket: "tk-1", clientId: "c1", profileId: 1, isMock: false });
              const mockFrame = mod.buildVoiceCallHelloFrame({ ticket: "tk-2", clientId: "c2", profileId: 2, isMock: true });
              return { stdFrame, mockFrame };
            }"""
        )
        assert mod_check["stdFrame"]["type"] == "hello"
        assert mod_check["stdFrame"]["audio"] == {"format": "pcm_s16le", "rate": 16000}
        assert "pcm_s16le" in (mod_check["stdFrame"].get("tts") or {}).get("formats", [])
        assert mod_check["mockFrame"]["audio"] == {"format": "pcm_s16le", "rate": 16000}
        assert "frontend_state" in mod_check["mockFrame"]["caps"]

        shot(page, shots_dir, "939-p1-sdk-late-recovered-desktop.png")
        _assert_zero_jargon(page, "p1-late-recovered")
        assert page_errors == [] and console_errors == [], f"errors: page={page_errors}, console={console_errors}"
    finally:
        close_page(page)
        browser.close()


def test_939_p1_ws_1008_bad_frame_and_xss_security(playwright_inst, server):
    """P1-1 + 安全回归：当 WS 返回 error(bad_frame)+closeCode 1008 且携带 XSS/敏感令牌时，进入 error 态（非 mic_only）、0 XSS、0 凭据泄露。"""
    if server["external"]:
        pytest.skip("仅本地真实服务运行")

    browser, page, console_logs, console_errors, page_errors = _open_mic_context(
        playwright_inst, 390, 844, "owner-939-p1-ws1008-sec"
    )
    try:
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"enabled": False}),
            ),
        )
        page.add_init_script(
            """
            (() => {
              if (window.parent !== window) return;
              window.__ws1008Sec = { hellos: [] };
              class Reject1008WS {
                constructor(url) {
                  this.url = url;
                  this.readyState = 0;
                  setTimeout(() => {
                    this.readyState = 1;
                    if (this.onopen) this.onopen({});
                  }, 15);
                }
                send(data) {
                  if (typeof data === "string") {
                    const msg = JSON.parse(data);
                    if (msg.type === "hello") {
                      window.__ws1008Sec.hellos.push(msg);
                      setTimeout(() => {
                        if (this.onmessage) {
                          this.onmessage({
                            data: JSON.stringify({
                              type: "error",
                              code: "bad_frame",
                              detail: 'Bearer sk-939-secret-do-not-leak <img src=x onerror="window.__xss939=1">',
                            }),
                          });
                        }
                        this.readyState = 3;
                        if (this.onclose) this.onclose({ code: 1008, reason: "bad_frame" });
                      }, 15);
                    }
                  }
                }
                close() { this.readyState = 3; }
              }
              Reject1008WS.OPEN = 1;
              window.__kidsCallMock = {
                getTicket: async () => ({ ticket: "tk-sec-939", wsUrl: "wss://mock.local/_supai/voice-call/ws" }),
                WebSocket: Reject1008WS,
              };
            })();
            """
        )

        goto_ready(page, server["base_url"])
        page.wait_for_function(
            "() => window.__ws1008Sec && window.__ws1008Sec.hellos.length >= 1 && window.__kidsIsland.getState().voiceCall.status === 'error'",
            timeout=6000,
        )
        page.wait_for_timeout(150)

        res = page.evaluate(
            """() => ({
              hellos: window.__ws1008Sec.hellos,
              st: window.__kidsIsland.getState(),
              callStatus: document.getElementById("btn-call")?.dataset.callStatus || "",
              callPressed: document.getElementById("btn-call")?.getAttribute("aria-pressed"),
              bodyText: document.body.innerText,
              xss: window.__xss939 === undefined ? null : window.__xss939,
            })"""
        )

        # 1. 发送的 hello 帧本身必须是标准格式（带 audio + tts）
        hello0 = res["hellos"][0]
        assert hello0.get("audio") == {"format": "pcm_s16le", "rate": 16000}, hello0
        assert "pcm_s16le" in (hello0.get("tts") or {}).get("formats", []), hello0

        # 2. 收到服务端 error + closeCode 1008 时必须切为 error 态，严禁伪装成 mic_only 或绿灯
        assert res["st"]["voiceCall"]["status"] == "error", res["st"]["voiceCall"]
        assert res["st"]["voiceCall"]["status"] != "mic_only"
        assert res["callStatus"] == "error"
        assert res["callPressed"] == "false"

        # 3. 安全校验：0 XSS、0 凭据泄露、0 黑话外露
        assert res["xss"] is None, f"发生 XSS 执行: {res['xss']}"
        assert "sk-939-secret-do-not-leak" not in res["bodyText"]
        assert "sk-939-secret-do-not-leak" not in json.dumps(res["st"]["assistantStatus"], ensure_ascii=False)
        _assert_zero_jargon(page, "ws1008-security")
        assert any("[kids-island][voice-diag] voice_ws_error" in l for l in console_logs), console_logs
        assert page_errors == [] and console_errors == []
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_939_p2_1_subtitle_rail_error_pill_no_truncation(playwright_inst, server, shots_dir, width: int, height: int, vp_tag: str):
    """P2-1 双视口验证：语音报错态（「未找到麦克风」）下底部 #subtitle-rail 核心状态文案零截断、零横向溢出。"""
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
    )
    page = open_page(browser, server, width, height, f"owner-939-p2-1-{vp_tag}")
    try:
        page.add_init_script(
            """
            (() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.SupaiSiteSDK = {
                create(opts) {
                  return {
                    clientId: "cl_939_nomic",
                    isVoiceActive() { return false; },
                    isUplinkPaused() { return false; },
                    setUplinkPaused() { return true; },
                    async init() {
                      if (opts && typeof opts.onVoiceState === "function") {
                        opts.onVoiceState({
                          state: "error",
                          name: "NotFoundError",
                          errorCode: "no-device",
                          micError: true,
                          detail: "未检测到麦克风",
                          active: false,
                          explicitOff: false,
                        });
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
                    async startVoice() { return { ok: false, name: "NotFoundError", micError: true, detail: "未检测到麦克风" }; },
                    stopVoice() {},
                  };
                },
              };
            })();
            """
        )

        goto_ready(page, server["base_url"])
        page.wait_for_function(
            "() => (document.getElementById('assistant-status-label')?.textContent || '').includes('未找到麦克风')",
            timeout=6000,
        )
        page.wait_for_timeout(150)

        metrics = page.evaluate(
            """() => {
              const label = document.getElementById("assistant-status-label");
              const pill = document.getElementById("assistant-status-pill");
              const retry = document.getElementById("btn-quick-wake");
              const mood = document.getElementById("subtitle-mood");
              const meter = document.getElementById("mic-level-meter");
              const rail = document.getElementById("subtitle-rail");
              const lr = label ? label.getBoundingClientRect() : null;
              const pr = pill ? pill.getBoundingClientRect() : null;
              const rr = retry ? retry.getBoundingClientRect() : null;
              return {
                labelText: label ? label.textContent.trim() : "",
                labelScrollW: label ? label.scrollWidth : 0,
                labelClientW: label ? label.clientWidth : 0,
                labelWidth: lr ? lr.width : 0,
                pillWidth: pr ? pr.width : 0,
                retryHidden: retry ? retry.hidden : true,
                retryWidth: rr ? rr.width : 0,
                moodDisplay: mood ? getComputedStyle(mood).display : "",
                meterDisplay: meter ? getComputedStyle(meter).display : "",
                railClass: rail ? rail.className : "",
              };
            }"""
        )

        shot(page, shots_dir, f"939-p2-1-error-rail-{vp_tag}.png")

        assert metrics["labelText"] == "未找到麦克风", metrics
        assert metrics["labelScrollW"] <= metrics["labelClientW"] + 1, (
            f"[{vp_tag}] #assistant-status-label 被截断: scrollW={metrics['labelScrollW']}, clientW={metrics['labelClientW']}, metrics={metrics}"
        )
        assert metrics["pillWidth"] >= 80, f"[{vp_tag}] #assistant-status-pill 宽度过窄: {metrics}"
        assert metrics["retryHidden"] is False and metrics["retryWidth"] > 30, metrics
        if width <= 640:
            assert metrics["moodDisplay"] == "none" and metrics["meterDisplay"] == "none", (
                f"手机窄屏报错态应隐藏次要胶囊（mood/meter）以保正文完整显示: {metrics}"
            )
        assert_layout(page, width, height, f"939-p2-1-{vp_tag}")
        _assert_zero_jargon(page, f"939-p2-1-{vp_tag}")
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_939_p2_3_talk_layer_single_wake_button(playwright_inst, server, shots_dir, width: int, height: int, vp_tag: str):
    """P2-3 双视口验证：#talk-layer 弹窗内仅渲染 1 个「重新叫醒小助手」按钮，无重复胶囊且点击可唤醒。"""
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
    )
    page = open_page(browser, server, width, height, f"owner-939-p2-3-{vp_tag}")
    try:
        goto_ready(page, server["base_url"])
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page.wait_for_timeout(150)

        info = page.evaluate(
            """() => {
              const layer = document.getElementById("talk-layer");
              const btns = Array.from(layer.querySelectorAll("button")).filter((b) => {
                const st = getComputedStyle(b);
                const r = b.getBoundingClientRect();
                return !b.hidden && st.display !== "none" && st.visibility !== "hidden" && r.width > 0 && r.height > 0;
              });
              const wakeBtns = btns.filter((b) => (b.textContent || "").includes("重新叫醒小助手")).map((b) => ({
                id: b.id,
                testid: b.dataset.testid || "",
                text: b.textContent.trim(),
              }));
              return {
                wakeCount: wakeBtns.length,
                wakeBtns,
                quickWakeExists: !!document.querySelector('[data-testid="quick-wake-assistant"]'),
                talkWakeVisible: !!document.querySelector('[data-testid="talk-wake-btn"]'),
              };
            }"""
        )

        shot(page, shots_dir, f"939-p2-3-talk-layer-{vp_tag}.png")

        assert info["wakeCount"] == 1, f"[{vp_tag}] #talk-layer 出现重复「重新叫醒小助手」按钮: {info}"
        assert info["wakeBtns"][0]["testid"] == "talk-wake-btn", info
        assert info["quickWakeExists"] is False, info
        assert info["talkWakeVisible"] is True, info

        # 点击保留的顶部 #btn-talk-wake 可正常触发唤醒计数
        attempts_before = get_state(page)["assistantStatus"]["wakeAttempts"]
        page.click('[data-testid="talk-wake-btn"]')
        page.wait_for_timeout(200)
        attempts_after = get_state(page)["assistantStatus"]["wakeAttempts"]
        assert attempts_after >= attempts_before + 1, f"点击 #btn-talk-wake 未触发唤醒: {attempts_before} -> {attempts_after}"

        m = layout_metrics(page)
        assert m["scrollW"] <= width, f"[{vp_tag}] 横向溢出: {m}"
        _assert_zero_jargon(page, f"939-p2-3-{vp_tag}")
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_939_p2_4_btn_call_standby_not_green_until_connected(playwright_inst, server, shots_dir, width: int, height: int, vp_tag: str):
    """P2-4 双视口验证：#btn-call 在 standby 未连上 WS 前呈中性浅琥珀非绿灯（非「通话开」），仅连上 connected 后亮绿灯「通话中」。"""
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
    )
    page = open_page(browser, server, width, height, f"owner-939-p2-4-{vp_tag}")
    try:
        page.add_init_script(
            """
            (() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__p24 = { opts: null };
              window.SupaiSiteSDK = {
                create(opts) {
                  window.__p24.opts = opts;
                  return {
                    clientId: "cl_939_p24",
                    isVoiceActive() { return false; },
                    isUplinkPaused() { return false; },
                    setUplinkPaused() { return true; },
                    async init() {
                      if (opts && typeof opts.onVoiceState === "function") {
                        opts.onVoiceState({ state: "off", active: false, muted: false, explicitOff: false });
                      }
                      return {
                        task_no: 2100,
                        reused: true,
                        needs_consent: false,
                        // #992 默认开启通话后，本用例专为验证 standby 未连上 WS 前的中性非绿视觉，显式置 voice_default_on: false 保持在 standby
                        voice_default_on: false,
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                      };
                    },
                    async pushState() { return { ok: true }; },
                    async startVoice() { return { ok: true, state: "listening", active: true }; },
                    stopVoice() {},
                  };
                },
              };
            })();
            """
        )

        goto_ready(page, server["base_url"])
        page.wait_for_function("() => window.__kidsSupaiSdkVoiceOwned === true", timeout=6000)
        page.wait_for_timeout(150)

        standby = page.evaluate(
            """() => {
              const btn = document.getElementById("btn-call");
              const lbl = document.getElementById("call-label");
              const cs = btn ? getComputedStyle(btn) : null;
              return {
                status: btn ? btn.dataset.callStatus : "",
                classes: btn ? btn.className.split(/\\s+/).filter(Boolean) : [],
                pressed: btn ? btn.getAttribute("aria-pressed") : "",
                label: lbl ? lbl.textContent.trim() : "",
                bgImage: cs ? cs.backgroundImage : "",
                color: cs ? cs.color : "",
              };
            }"""
        )

        shot(page, shots_dir, f"939-p2-4-standby-{vp_tag}.png")

        assert standby["status"] == "standby", standby
        assert "on" not in standby["classes"], f"[{vp_tag}] standby 态不得带绿色 .on 类: {standby}"
        assert "live" not in standby["classes"], f"[{vp_tag}] standby 态不得带 .live 类: {standby}"
        assert "standby" in standby["classes"], f"[{vp_tag}] standby 态应带中性 .standby 类: {standby}"
        assert standby["pressed"] == "false", f"[{vp_tag}] standby 态 aria-pressed 必须为 false: {standby}"
        assert standby["label"] not in ("通话开", "通话中"), f"[{vp_tag}] standby 态不得显示绿色「通话开/通话中」: {standby}"
        assert standby["label"] == "准备中", standby

        # 切换到真实已连上活跃态（listening / active: true）→ 必须亮绿灯「通话中」
        page.evaluate(
            """() => {
              window.__p24.opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
            }"""
        )
        page.wait_for_function(
            "() => document.getElementById('btn-call')?.dataset.callStatus === 'connected'",
            timeout=4000,
        )
        page.wait_for_timeout(120)

        connected = page.evaluate(
            """() => {
              const btn = document.getElementById("btn-call");
              const lbl = document.getElementById("call-label");
              const cs = btn ? getComputedStyle(btn) : null;
              return {
                status: btn ? btn.dataset.callStatus : "",
                classes: btn ? btn.className.split(/\\s+/).filter(Boolean) : [],
                pressed: btn ? btn.getAttribute("aria-pressed") : "",
                label: lbl ? lbl.textContent.trim() : "",
                bgImage: cs ? cs.backgroundImage : "",
                color: cs ? cs.color : "",
              };
            }"""
        )

        shot(page, shots_dir, f"939-p2-4-connected-{vp_tag}.png")

        assert connected["status"] == "connected", connected
        assert "on" in connected["classes"] and "live" in connected["classes"], connected
        assert "standby" not in connected["classes"], connected
        assert connected["pressed"] == "true", connected
        assert connected["label"] == "通话中", connected
        assert connected["bgImage"] != standby["bgImage"], f"standby 与 connected 背景色必须肉眼可区分: {standby} vs {connected}"
        assert_layout(page, width, height, f"939-p2-4-{vp_tag}")
        _assert_zero_jargon(page, f"939-p2-4-{vp_tag}")
    finally:
        close_page(page)
        browser.close()
