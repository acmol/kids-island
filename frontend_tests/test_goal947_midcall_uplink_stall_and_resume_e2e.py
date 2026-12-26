"""目标 #947 移动端 390×844 Playwright 真实端到端回归测试：
复现 2026-12-26T22:04:21Z 线上事故（第 1 轮已送帧 uplinkFrames > 0 后，Android WebView 切后台触发
activity_pause 导致原生采音轨 trackReadyState="ended" 且帧数停滞 67.3s，旧前端因只判 uplinkFrames===0
继续亮绿灯），并验证：
1. trackReadyState === "ended" 时顶栏 #btn-call 绝不假绿灯，立刻切入无收音告警（diagReason="track_ended"），
   点击重连并在帧恢复增长后回到绿灯 connected；
2. trackReadyState 仍为 "live" 但 uplinkFrames 中途停滞超过 uplinkStallWarnMs 时触发
   diagReason="uplink_stalled_midcall"，帧恢复增长后自动自愈；
3. 页面处于 document.visibilityState === "hidden" 期间不会误报断流，切回 visible 后正常监测；
4. AudioArbiter 长旁白（86 字，对齐 22:04:48Z 线上真实播报）看门狗阈值 >= 20000ms，不再在 12s 提前截断；
5. 安全验证：错误详情中 XSS/Bearer 令牌严格转义与脱敏。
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
from frontend_tests.conftest import REPO_ROOT, close_page, get_state, goto_ready

ANDROID_WEBVIEW_UA = (
    "Mozilla/5.0 (Linux; Android 15; SCA-AL00 Build/HUAWEISCA-AL00; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 "
    "Mobile Safari/537.36 SupaiApp/0.6.40-call"
)


@pytest.fixture(scope="module")
def g947_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-947-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="947-e2e-secret-never-leak",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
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
    assert uv.started, "947 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}"}
    uv.should_exit = True
    uv_thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_webview_page(playwright_inst, *, owner: str):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--autoplay-policy=no-user-gesture-required"],
    )
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        user_agent=ANDROID_WEBVIEW_UA,
        extra_http_headers={"X-Supai-User": owner},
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


def _init_midcall_mock_script(*, stall_warn_ms: int = 450) -> str:
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__kidsVoiceDiagConfig = {{
    connectWarnMs: 500,
    uplinkZeroWarnMs: 450,
    uplinkStallWarnMs: {int(stall_warn_ms)},
    pollMs: 80,
  }};
  let fakeVis = "visible";
  try {{
    Object.defineProperty(document, "visibilityState", {{ configurable: true, get: () => fakeVis }});
  }} catch (e) {{}}
  window.__g947 = {{
    opts: null,
    voiceState: "listening",
    voiceActive: true,
    ready: true,
    muted: false,
    uplinkPaused: false,
    audioSuspended: false,
    uplinkStalled: false,
    ctxState: "running",
    trackReadyState: "live",
    lastStopReason: "",
    nativeResumeCount: 0,
    framesPlayed: 18,
    uplinkFrames: 140,
    startCalls: 0,
    setVis(v) {{ fakeVis = v; document.dispatchEvent(new Event("visibilitychange")); }},
    emit(st) {{
      this.voiceState = st.state || this.voiceState;
      this.voiceActive = !!st.active;
      if (this.opts && typeof this.opts.onVoiceState === "function") this.opts.onVoiceState(st);
    }},
  }};
  window.SupaiSiteSDK = {{
    create(opts) {{
      window.__g947.opts = opts;
      return {{
        clientId: "cl_947_e2e",
        async init() {{
          window.__g947.emit({{ state: "listening", active: true, muted: false, detail: "" }});
          return {{ ok: true, task_no: 2100, reused: true, needs_consent: false, permissions: ["microphone", "voice:call", "site_agent:task"] }};
        }},
        isVoiceActive() {{ return !!window.__g947.voiceActive; }},
        isUplinkPaused() {{ return !!window.__g947.uplinkPaused; }},
        setUplinkPaused(p) {{ window.__g947.uplinkPaused = !!p; }},
        getAudioDiagnostics() {{
          const g = window.__g947;
          return {{
            active: g.voiceActive,
            ready: g.ready,
            muted: g.muted,
            uplinkPaused: g.uplinkPaused,
            audioSuspended: g.audioSuspended,
            uplinkStalled: g.uplinkStalled,
            engine: {{
              ctxState: g.ctxState,
              uplinkFrames: g.uplinkFrames,
              trackReadyState: g.trackReadyState,
              lastStopReason: g.lastStopReason,
              nativeResumeCount: g.nativeResumeCount,
              framesPlayed: g.framesPlayed,
            }},
          }};
        }},
        async startVoice() {{
          const g = window.__g947;
          g.startCalls += 1;
          g.trackReadyState = "live";
          g.uplinkStalled = false;
          g.nativeResumeCount += 1;
          g.uplinkFrames += 25;
          g.emit({{ state: "listening", active: true, muted: false, detail: "" }});
          return {{ ok: true }};
        }},
        stopVoice() {{
          window.__g947.voiceActive = false;
          window.__g947.emit({{ state: "off", active: false, explicitOff: true, detail: "" }});
        }},
        async pushState() {{ return {{ ok: true }}; }},
        destroy() {{}},
      }};
    }},
  }};
}})();
"""


def test_goal947_midcall_track_ended_and_frame_freeze_never_fake_green(playwright_inst, g947_env) -> None:
    browser, page = _open_webview_page(playwright_inst, owner="goal947-midcall")
    console_warns: list[str] = []
    page.on("console", lambda m: console_warns.append(m.text) if m.type in ("warning", "error") else None)
    try:
        page.add_init_script(_init_midcall_mock_script(stall_warn_ms=420))
        goto_ready(page, g947_env["base_url"])

        # 先确保第 1 轮正常绿灯、有帧在增长
        page.evaluate("""() => {
            window.__g947.uplinkFrames = 148;
        }""")
        page.wait_for_function("() => document.querySelector('#btn-call').classList.contains('on')", timeout=5000)
        st_ok = get_state(page)
        assert st_ok["voiceDiag"]["uplinkStalled"] is False
        assert st_ok["voiceDiag"]["trackReadyState"] == "live"
        assert st_ok["voiceDiag"]["framesPlayed"] == 18

        # 场景 1：切后台期间不误报；切回前台后 trackReadyState 仍为 ended（复现 22:04:21Z 事故）
        page.evaluate("""() => {
            window.__g947.setVis("hidden");
            window.__g947.trackReadyState = "ended";
            window.__g947.lastStopReason = "activity_pause";
        }""")
        page.wait_for_timeout(520)
        st_hidden = get_state(page)
        assert st_hidden["voiceDiag"]["uplinkStalled"] is False, "页面 hidden 期间不应误报断流"

        # 切回前台 visible：未恢复采音必须在 ~0.5s 内离开绿灯、进入 no_audio + track_ended
        page.evaluate('() => window.__g947.setVis("visible")')
        page.wait_for_function(
            "() => !document.querySelector('#btn-call').classList.contains('on') && window.__kidsIsland.getState().voiceDiag.uplinkStalled === true",
            timeout=5000,
        )
        st_ended = get_state(page)
        assert st_ended["voiceDiag"]["diagReason"] == "track_ended"
        assert st_ended["voiceDiag"]["trackReadyState"] == "ended"
        assert st_ended["voiceDiag"]["lastStopReason"] == "activity_pause"
        assert st_ended["voiceCall"]["status"] == "no_audio"
        assert any("voice_uplink_track_ended" in w for w in console_warns)

        # 点击顶栏橘色按钮重连后应恢复绿灯
        page.locator("#btn-call").click()
        page.wait_for_function(
            "() => document.querySelector('#btn-call').classList.contains('on') && window.__kidsIsland.getState().voiceDiag.uplinkStalled === false && window.__kidsIsland.getState().voiceDiag.trackReadyState === 'live'",
            timeout=5000,
        )
        st_rec = get_state(page)
        assert st_rec["voiceDiag"]["trackReadyState"] == "live"
        assert st_rec["voiceDiag"]["nativeResumeCount"] >= 1

        # 场景 2：trackReadyState 仍是 live，但 uplinkFrames 中途停滞不增长 -> 触发 uplink_stalled_midcall
        page.wait_for_function(
            "() => window.__kidsIsland.getState().voiceDiag.diagReason === 'uplink_stalled_midcall'",
            timeout=5000,
        )
        st_frozen = get_state(page)
        assert st_frozen["voiceDiag"]["uplinkStalled"] is True
        assert not page.locator("#btn-call").evaluate("el => el.classList.contains('on')")
        assert any("voice_uplink_stalled_midcall" in w for w in console_warns)

        # 帧恢复增长后自动解除断流并回到绿灯
        page.evaluate("() => { window.__g947.uplinkFrames += 10; }")
        page.wait_for_function(
            "() => document.querySelector('#btn-call').classList.contains('on') && window.__kidsIsland.getState().voiceDiag.uplinkStalled === false",
            timeout=5000,
        )
    finally:
        close_page(page)
        browser.close()


def test_goal947_long_narration_watchdog_and_xss_token_sanitization(playwright_inst, g947_env) -> None:
    browser, page = _open_webview_page(playwright_inst, owner="goal947-arbiter-sec")
    try:
        page.add_init_script(_init_midcall_mock_script(stall_warn_ms=6000))
        goto_ready(page, g947_env["base_url"])

        # 验证 86 字长旁白（对齐 22:04:48Z 线上真实播报）watchdog >= 20000ms，不再 12s 截断
        res = page.evaluate("""async () => {
            const { AudioArbiter } = await import("/js/audio-arbiter.js");
            const { classifySdkVoiceError } = await import("/js/supai-sdk-bridge.js");
            const arbiter = new AudioArbiter();
            const longText = "欢迎来到启蒙岛探险营地，今天波波准备了算术小怪兽、热空气实验和海底寻宝小潜艇三个精彩关卡，你想先和波波一起挑战哪一个呢，直接大声说出来就可以开始啦！";
            const d = arbiter.requestLocalSpeech({ text: longText, source: "narration" });
            arbiter.finishLocalSpeech(d.token, "ended");
            arbiter.destroy();

            window.__xss947 = 0;
            const err = classifySdkVoiceError({
                detail: '<img src=x onerror="window.__xss947=1"> Bearer secret_tok_947 x-supai-token=leak_947',
            });
            return {
                watchdogMs: d.watchdogMs,
                allowed: d.allowed,
                xssFlag: window.__xss947,
                rawDetail: err.rawDetail,
                detail: err.detail,
            };
        }""")
        assert res["allowed"] is True
        assert res["watchdogMs"] >= 20000, f"86 字长旁白看门狗不应在 12s 截断: {res}"
        assert res["xssFlag"] == 0
        assert "secret_tok_947" not in res["rawDetail"]
        assert "leak_947" not in res["rawDetail"]
        assert "secret_tok_947" not in res["detail"]
    finally:
        close_page(page)
        browser.close()
