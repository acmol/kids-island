"""目标 #847 移动端 390×844 Playwright 真实端到端回归测试（Android WebView 无 speechSynthesis + 慢连接 + 0 帧收音诊断）。

忠实复现 2026-12-24 15:20–15:27 UTC 线上真实故障（同路 Android App 0.6.29-call WebView）：
1. Android WebView 缺失 window.speechSynthesis：
   - 当平台 /api/tts 可用时，自动无缝兜底播放真实 WAV（audioPlays>=1, platformTtsPlays>=1, ttsBackend="platform_tts"），播完释放麦门控；
   - 当平台 /api/tts 不可用（503）时，绝不伪装“正在播报题目”或锁死 uplinkGate（speaking=false, uplinkGate.paused=false），立即显示可见诊断提示。
2. 语音通话慢连接（15:21 16.2s 卡死）与已连上但 0 帧上行（15:26/15:27 connected + bytes_in=0）与音频上下文暂停：
   - 顶部语音按钮绝不再伪装绿灯「通话中」，如实切到告警态「连接慢」/「无收音」/「点此恢复」（.warn、aria-pressed="false"）并弹出可见提示；
   - 点击顶部按钮可一键重连并在上行帧恢复后回到「通话中」。
3. 安全验证：错误详情注入 XSS 负载 0 执行，Bearer/X-Supai-Token 令牌在 voiceDiag 与 DOM 中 0 泄露。
"""
from __future__ import annotations

import io
import json
import math
import shutil
import socket
import struct
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from frontend_tests.conftest import (
    REPO_ROOT,
    close_page,
    get_state,
    goto_ready,
    layout_metrics,
    shot,
)

ANDROID_WEBVIEW_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/UQ1A.240205.004; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/128.0.0.0 "
    "Mobile Safari/537.36 SupaiApp/0.6.29-call"
)


def _build_wav_bytes(duration_sec: float = 0.28, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        raw = bytearray()
        for i in range(n):
            val = int(0.24 * 32767 * math.sin(2 * math.pi * 440 * i / sample_rate))
            raw.extend(struct.pack("<h", val))
        wf.writeframes(bytes(raw))
    return buf.getvalue()


@pytest.fixture(scope="module")
def g847_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-847-e2e-"))
    wav_bytes = _build_wav_bytes()
    tts_calls: list[dict] = []

    class PlatformTtsHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(n) if n > 0 else b""
            doc = json.loads(raw.decode("utf-8")) if raw else {}
            tts_calls.append({"path": self.path, "has_auth": bool(self.headers.get("Authorization")), "text": doc.get("text")})
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("X-Supai-Chars", str(len(str(doc.get("text") or ""))))
            self.end_headers()
            self.wfile.write(wav_bytes)

        def log_message(self, format, *args):
            return

    tts_srv = HTTPServer(("127.0.0.1", 0), PlatformTtsHandler)
    tts_port = tts_srv.server_address[1]
    tts_thread = threading.Thread(target=tts_srv.serve_forever, daemon=True)
    tts_thread.start()

    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="847-e2e-secret-never-leak",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        supai_platform_url=f"http://127.0.0.1:{tts_port}",
        bridge_screenshot_cooldown_sec=0,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    uv_thread = threading.Thread(target=uv.run, daemon=True)
    uv_thread.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "847 uvicorn 未能在 6 秒内启动"
    yield {
        "base_url": f"http://127.0.0.1:{port}",
        "tts_calls": tts_calls,
    }
    uv.should_exit = True
    uv_thread.join(5)
    tts_srv.shutdown()
    tts_srv.server_close()
    tts_thread.join(3)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_android_webview_page(playwright_inst, *, owner: str, token: str | None = None):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--autoplay-policy=no-user-gesture-required"],
    )
    headers = {"X-Supai-User": owner}
    if token:
        headers["X-Supai-Token"] = token
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        user_agent=ANDROID_WEBVIEW_UA,
        extra_http_headers=headers,
    )
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "enabled": True, "ws_path": "/_supai/voice-call/ws"}),
        ),
    )
    return browser, page


def _build_webview_sdk_init_script(
    *,
    remove_speech_synthesis: bool = True,
    initial_voice_state: str = "listening",
    initial_uplink_frames: int = 12,
    connect_warn_ms: int = 350,
    uplink_zero_warn_ms: int = 450,
) -> str:
    return f"""
(() => {{
  if (window.parent !== window) return;
  if ({str(remove_speech_synthesis).lower()}) {{
    try {{
      Object.defineProperty(window, "speechSynthesis", {{ configurable: true, value: undefined }});
    }} catch (e) {{}}
  }}
  window.__kidsEnableSupaiSdk = true;
  window.__kidsVoiceDiagConfig = {{
    connectWarnMs: {int(connect_warn_ms)},
    uplinkZeroWarnMs: {int(uplink_zero_warn_ms)},
    pollMs: 100,
  }};
  window.__g847 = {{
    opts: null,
    voiceState: {initial_voice_state!r},
    voiceActive: {str(initial_voice_state == "listening").lower()},
    ready: {str(initial_voice_state == "listening").lower()},
    muted: false,
    uplinkPaused: false,
    audioSuspended: false,
    ctxState: "running",
    uplinkFrames: {int(initial_uplink_frames)},
    startCalls: 0,
    stopCalls: 0,
    pauseLog: [],
    emit(st) {{
      this.voiceState = st.state || this.voiceState;
      this.voiceActive = !!st.active;
      if (typeof st.ready === "boolean") this.ready = st.ready;
      if (typeof st.audioSuspended === "boolean") this.audioSuspended = st.audioSuspended;
      if (this.opts && typeof this.opts.onVoiceState === "function") {{
        this.opts.onVoiceState(st);
      }}
    }},
  }};
  window.SupaiSiteSDK = {{
    create(opts) {{
      window.__g847.opts = opts;
      return {{
        clientId: "cl_847_webview",
        isVoiceActive() {{ return window.__g847.voiceActive; }},
        isUplinkPaused() {{ return window.__g847.uplinkPaused; }},
        setUplinkPaused(p, reason) {{
          window.__g847.uplinkPaused = !!p;
          window.__g847.pauseLog.push({{ paused: !!p, reason: String(reason || "") }});
          return !!p;
        }},
        getAudioDiagnostics() {{
          return {{
            active: window.__g847.voiceActive,
            ready: window.__g847.ready,
            muted: window.__g847.muted,
            uplinkPaused: window.__g847.uplinkPaused,
            audioSuspended: window.__g847.audioSuspended,
            androidWebView: true,
            engine: {{
              ctxState: window.__g847.ctxState,
              uplinkFrames: window.__g847.uplinkFrames,
              sampleRate: 48000,
              framesPlayed: 0,
            }},
          }};
        }},
        async init() {{
          const active = window.__g847.voiceActive;
          window.__g847.emit({{
            state: window.__g847.voiceState,
            detail: "",
            active,
            muted: false,
            explicitOff: false,
          }});
          return {{
            task_no: 2100,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          }};
        }},
        async pushState() {{ return {{ ok: true }}; }},
        async startVoice() {{
          window.__g847.startCalls += 1;
          window.__g847.voiceState = "listening";
          window.__g847.voiceActive = true;
          window.__g847.ready = true;
          window.__g847.audioSuspended = false;
          window.__g847.ctxState = "running";
          window.__g847.uplinkFrames = 24;
          window.__g847.emit({{
            state: "listening",
            detail: "reconnected",
            active: true,
            ready: true,
            muted: false,
            explicitOff: false,
            audioSuspended: false,
          }});
          return {{ ok: true, state: "listening", active: true }};
        }},
        stopVoice() {{
          window.__g847.stopCalls += 1;
          window.__g847.voiceState = "off";
          window.__g847.voiceActive = false;
          window.__g847.ready = false;
        }},
      }};
    }},
  }};
}})();
"""


def test_847_webview_no_speech_synthesis_falls_back_to_platform_tts(playwright_inst, g847_env, shots_dir):
    browser, page = _open_android_webview_page(
        playwright_inst,
        owner="owner_847_tts_ok",
        token="tok_847_proxy_secret_ok",
    )
    console_logs: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: (console_logs.append(m.text), console_errors.append(m.text) if m.type == "error" else None))
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_webview_sdk_init_script(remove_speech_synthesis=True))
        goto_ready(page, g847_env["base_url"])
        calls_before = len(g847_env["tts_calls"])

        ok = page.evaluate('() => window.__kidsIsland.subtitle.speakUserDemo({ text: "你好，我是波波，一起来玩吧！" })')
        assert ok is True

        # 平台 /api/tts 自动兜底并真正触发 <audio> 播放
        page.wait_for_function(
            "() => window.__kidsIsland.getState().subtitle.platformTtsPlays >= 1",
            timeout=5000,
        )
        # 等短 WAV 播完并释放上行麦门控
        page.wait_for_function(
            "() => !window.__kidsIsland.getState().subtitle.speaking && !window.__kidsIsland.getState().uplinkGate.paused",
            timeout=5000,
        )
        st = get_state(page)
        assert st["subtitle"]["ttsSupported"] is False
        assert st["subtitle"]["ttsBackend"] == "platform_tts"
        assert st["subtitle"]["platformTtsPlays"] >= 1
        assert st["subtitle"]["audioPlays"] >= 1
        assert st["voiceDiag"]["ttsBackend"] == "platform_tts"
        assert st["voiceDiag"]["androidWebView"] is True
        assert st["uplinkGate"]["paused"] is False
        assert len(g847_env["tts_calls"]) >= calls_before + 1
        assert any("[kids-island][voice-diag] platform_tts_playing" in line for line in console_logs)

        metrics = layout_metrics(page)
        assert metrics["scrollW"] <= metrics["iw"] + 1 and not metrics["outside"], f"移动端出现横向溢出或越界: {metrics}"
        shot(page, shots_dir, "847-01-webview-platform-tts-ok.png")
        assert page_errors == [], f"pageerror: {page_errors}"
        assert console_errors == [], f"console errors: {console_errors}"
    finally:
        close_page(page)
        browser.close()


def test_847_webview_tts_unavailable_never_fakes_speaking_or_locks_mic(playwright_inst, g847_env, shots_dir):
    # 不传 X-Supai-Token -> /api/tts 返回 503 tts_missing_token，复现双路朗读全不可用场景
    browser, page = _open_android_webview_page(
        playwright_inst,
        owner="owner_847_tts_fail",
        token=None,
    )
    console_logs: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_logs.append(m.text))
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_webview_sdk_init_script(remove_speech_synthesis=True))
        goto_ready(page, g847_env["base_url"])

        t0 = time.monotonic()
        page.evaluate('() => window.__kidsIsland.subtitle.speakUserDemo({ text: "无朗读能力时严禁假播报锁麦" })')
        page.wait_for_function(
            "() => window.__kidsIsland.getState().subtitle.ttsUnavailableCount >= 1",
            timeout=3000,
        )
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        st = get_state(page)
        assert elapsed_ms < 1500, f"不可用时竟拖延 {elapsed_ms:.0f}ms（疑似退化为 1.8~9s 假定时器锁麦）"
        assert st["subtitle"]["ttsSupported"] is False
        assert st["subtitle"]["ttsBackend"] == "none"
        assert st["subtitle"]["ttsError"] == "tts_missing_token"
        assert st["subtitle"]["speaking"] is False
        assert st["uplinkGate"]["paused"] is False
        assert st["localSpeech"]["speaking"] is False
        assert "朗读暂不可用" in page.locator("#audio-status").inner_text()
        assert any("[kids-island][voice-diag] tts_unavailable" in line for line in console_logs)

        shot(page, shots_dir, "847-02-webview-tts-unavailable-no-lock.png")
        assert page_errors == [], f"pageerror: {page_errors}"
    finally:
        close_page(page)
        browser.close()


def test_847_voice_slow_connect_and_zero_uplink_diag_and_recovery(playwright_inst, g847_env, shots_dir):
    browser, page = _open_android_webview_page(
        playwright_inst,
        owner="owner_847_voice_diag",
        token="tok_847_voice_diag",
    )
    console_logs: list[str] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: (console_logs.append(m.text), console_errors.append(m.text) if m.type == "error" else None))
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        # Phase A：复现 15:21 16.2s 建连慢（初始停留在 connecting）
        page.add_init_script(
            _build_webview_sdk_init_script(
                remove_speech_synthesis=True,
                initial_voice_state="connecting",
                initial_uplink_frames=0,
                connect_warn_ms=300,
                uplink_zero_warn_ms=400,
            )
        )
        goto_ready(page, g847_env["base_url"])

        page.wait_for_function(
            "() => window.__kidsIsland.getState().voiceDiag.slowConnect === true",
            timeout=4000,
        )
        btn = page.locator("#btn-call")
        assert btn.get_attribute("data-call-status") == "slow_connect"
        assert btn.get_attribute("aria-pressed") == "false"
        assert "warn" in (btn.get_attribute("class") or "")
        assert "live" not in (btn.get_attribute("class") or "")
        assert page.locator("#call-label").inner_text().strip() == "连接慢"
        assert any("[kids-island][voice-diag] voice_connect_slow" in line for line in console_logs)

        # Phase B：复现 15:26:59 / 15:27:08 已连上但 bytes_in=0（uplinkFrames=0）
        page.evaluate(
            """() => {
              window.__g847.uplinkFrames = 0;
              window.__g847.emit({ state: "listening", detail: "", active: true, ready: true, muted: false, explicitOff: false });
            }"""
        )
        page.wait_for_function(
            "() => window.__kidsIsland.getState().voiceDiag.uplinkStalled === true",
            timeout=4000,
        )
        st_zero = get_state(page)
        assert st_zero["voiceCall"]["status"] == "no_audio"
        assert st_zero["voiceDiag"]["uplinkStalled"] is True
        assert st_zero["voiceDiag"]["uplinkFrames"] == 0
        assert btn.get_attribute("data-call-status") == "no_audio"
        assert btn.get_attribute("aria-pressed") == "false"
        assert "warn" in (btn.get_attribute("class") or "")
        assert "live" not in (btn.get_attribute("class") or "")
        assert page.locator("#call-label").inner_text().strip() == "无收音"
        assert any("[kids-island][voice-diag] voice_uplink_zero" in line for line in console_logs)

        metrics = layout_metrics(page)
        assert metrics["scrollW"] <= metrics["iw"] + 1 and not metrics["outside"], f"告警态出现横向溢出或越界: {metrics}"
        shot(page, shots_dir, "847-03-zero-uplink-warning.png")

        # Phase C：用户点击顶部「无收音」按钮，用新手势重连并收到上行帧 -> 恢复绿灯「通话中」
        btn.click()
        page.wait_for_function(
            "() => window.__kidsIsland.getState().voiceCall.status === 'connected' && window.__kidsIsland.getState().voiceDiag.uplinkStalled === false",
            timeout=4000,
        )
        assert btn.get_attribute("data-call-status") == "connected"
        assert btn.get_attribute("aria-pressed") == "true"
        assert "live" in (btn.get_attribute("class") or "")
        assert "warn" not in (btn.get_attribute("class") or "")
        assert page.locator("#call-label").inner_text().strip() == "通话中"
        shot(page, shots_dir, "847-04-recovered-live.png")

        # Phase D：模拟 Android WebView AudioContext 被挂起（audioSuspended=true）
        page.evaluate(
            """() => {
              window.__g847.audioSuspended = true;
              window.__g847.ctxState = "suspended";
              window.__g847.emit({ state: "listening", detail: "声音已暂停，点击恢复播报", active: true, ready: true, muted: false, explicitOff: false, audioSuspended: true });
            }"""
        )
        page.wait_for_function(
            "() => window.__kidsIsland.getState().voiceCall.status === 'audio_suspended'",
            timeout=3000,
        )
        assert btn.get_attribute("data-call-status") == "audio_suspended"
        assert page.locator("#call-label").inner_text().strip() == "点此恢复"
        assert "warn" in (btn.get_attribute("class") or "")

        assert page_errors == [], f"pageerror: {page_errors}"
        assert console_errors == [], f"console errors: {console_errors}"
    finally:
        close_page(page)
        browser.close()


def test_847_xss_and_secret_redaction_in_voice_diag(playwright_inst, g847_env):
    browser, page = _open_android_webview_page(
        playwright_inst,
        owner="owner_847_sec",
        token="tok_847_sec_never_in_dom",
    )
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_webview_sdk_init_script(remove_speech_synthesis=True))
        goto_ready(page, g847_env["base_url"])

        page.evaluate(
            """() => {
              window.__g847.emit({
                state: "error",
                active: false,
                micError: true,
                detail: '<img src=x onerror="window.__xss847=1"> Bearer secret_tok_847_do_not_leak x-supai-token=leak_me_847',
              });
            }"""
        )
        page.wait_for_function(
            "() => window.__kidsIsland.getState().voiceCall.status === 'denied' || window.__kidsIsland.getState().voiceCall.status === 'error'",
            timeout=3000,
        )
        assert page.evaluate("() => window.__xss847 === undefined") is True
        st_json = json.dumps(get_state(page), ensure_ascii=False)
        dom_text = page.locator("body").inner_text()
        for secret in ("secret_tok_847_do_not_leak", "leak_me_847", "tok_847_sec_never_in_dom", "847-e2e-secret-never-leak"):
            assert secret not in st_json, f"voiceDiag/state 泄露敏感信息: {secret}"
            assert secret not in dom_text, f"DOM 泄露敏感信息: {secret}"
        assert page_errors == []
    finally:
        close_page(page)
        browser.close()
