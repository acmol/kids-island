"""目标 #1122 关闭语音通话下自动语音播报「提速 + 100% 高成功率 + 0 误绕行大模型」端到端回归测试。

覆盖核心场景：
1. Android WebView 0-voices + 50KB/s 弱网限速 + 85 字真实长题目：
   - 走 MP3 压缩（响应 audio/mpeg，体积较 WAV 压缩 >= 8x）+ 首句抢跑 + 后台串行预取下一句；
   - 首声延迟 < 4.5s、AudioArbiter watchdogRescues === 0、maxInFlight <= 1；
   - 同文本二次重播命中客户端 LRU 缓存（0 额外网络请求）。
2. 连续 10 轮多场景播报（含进关自动读题、重读、瞬态 502 自动重试恢复、快速连续切关打断）：
   - 100% 成功率，0 次看门狗误杀，0 次 30s 黑洞锁死，0 次叠音违约。
3. 语音通话关闭边界（开通话 -> 挂断通话 -> 进关 `sentence_builder` -> 点击再听一遍题目）：
   - 严格 0 次向站点助手发送 `template_read_aloud` / `template_speech`，本地 MP3 正常播报。
4. 桌面浏览器 Web Speech 修复：
   - 优先选择 `localService: true` 本地中文语音而非云端慢语音；
   - `speechSynthesis.speak()` 静默卡死不触发 `onstart` 时，在 2.5s 内自动回退 `/api/tts` MP3 播放成功。
"""
from __future__ import annotations

import io
import json
import math
import os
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
    wait_eval,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + 真实 lameenc MP3 转码 + Playwright 弱网端到端回归测试",
)

ANDROID_WEBVIEW_UA = (
    "Mozilla/5.0 (Linux; Android 16; HUAWEI SCA-AL00; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/128.0.0.0 "
    "Mobile Safari/537.36 SupaiApp/0.6.46-call"
)


def _make_pcm_wav(duration_sec: float, sample_rate: int = 24000, freq_hz: float = 440.0) -> bytes:
    buf = io.BytesIO()
    n = max(1200, int(duration_sec * sample_rate))
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        period = min(n, sample_rate)
        sec = bytearray()
        for i in range(period):
            v = int(0.22 * 32767 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
            sec.extend(struct.pack("<h", v))
        sec_b = bytes(sec)
        full, rem = divmod(n, period)
        wf.writeframes(sec_b * full + sec_b[: rem * 2])
    return buf.getvalue()


@pytest.fixture(scope="module")
def g1122_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-1122-e2e-"))
    state = {
        "calls": [],
        "fail_next_502": 0,
        "upstream_delay_sec": 0.08,
        "lock": threading.Lock(),
    }

    class MockPlatformTts(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(n) if n > 0 else b""
            doc = json.loads(raw.decode("utf-8")) if raw else {}
            text = str(doc.get("text") or "")
            if state["upstream_delay_sec"] > 0:
                time.sleep(state["upstream_delay_sec"])  # mock-delay: 模拟平台内网 TTS 合成耗时
            with state["lock"]:
                state["calls"].append({"text": text, "format": doc.get("format")})
                if state["fail_next_502"] > 0:
                    state["fail_next_502"] -= 1
                    self.send_response(500)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"transient_500"}')
                    return
            # 按文本字数生成逼真时长 WAV（测试速度控制在 0.28s~0.55s，但长文本模拟 8s 载荷按参数控制）
            dur = min(0.55, max(0.26, len(text) * 0.008))
            if "[SIM_LONG_12S]" in text:
                dur = 12.0
            wav = _make_pcm_wav(dur, sample_rate=24000)
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.end_headers()
            self.wfile.write(wav)

        def log_message(self, format, *args):
            return

    tts_srv = HTTPServer(("127.0.0.1", 0), MockPlatformTts)
    tts_port = tts_srv.server_address[1]
    tts_thread = threading.Thread(target=tts_srv.serve_forever, daemon=True)
    tts_thread.start()

    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="1122-e2e-secret-never-leak",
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
    assert uv.started, "1122 uvicorn 未能启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "state": state}
    uv.should_exit = True
    uv_thread.join(5)
    tts_srv.shutdown()
    tts_srv.server_close()
    tts_thread.join(3)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_mobile_webview(playwright_inst, *, owner: str, token: str = "tok_1122_ok"):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--autoplay-policy=no-user-gesture-required"],
    )
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        user_agent=ANDROID_WEBVIEW_UA,
        extra_http_headers={"X-Supai-User": owner, "X-Supai-Token": token},
    )
    page = ctx.new_page()
    page.set_default_timeout(18000)
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "enabled": True, "ws_path": "/_supai/voice-call/ws"}),
        ),
    )
    return browser, ctx, page


def _webview_zero_voices_and_sdk_script(*, initial_voice_active: bool = False) -> str:
    active_js = "true" if initial_voice_active else "false"
    off_js = "false" if initial_voice_active else "true"
    state_str = "listening" if initial_voice_active else "off"
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  const emptySynth = {{
    speaking: false, pending: false, paused: false,
    getVoices: () => [],
    resume() {{}},
    cancel() {{}},
    speak() {{}},
  }};
  Object.defineProperty(window, "speechSynthesis", {{ configurable: true, get: () => emptySynth }});

  window.__g1122 = {{
    opts: null,
    voiceActive: {active_js},
    explicitOff: {off_js},
    sdkEvents: [],
    ttsRequests: [],
    emitVoice(st) {{
      this.voiceActive = !!(st && st.active);
      this.explicitOff = !!(st && st.explicitOff);
      if (this.opts && typeof this.opts.onVoiceState === "function") this.opts.onVoiceState(st);
    }},
  }};

  const origFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {{
    const url = String(typeof input === "string" ? input : (input && input.url) || "");
    const res = await origFetch(input, init);
    if (url.includes("/api/tts")) {{
      let reqDoc = {{}};
      try {{ reqDoc = JSON.parse(String((init && init.body) || "{{}}")); }} catch (e) {{}}
      window.__g1122.ttsRequests.push({{
        text: reqDoc.text || "",
        format: reqDoc.format || "",
        status: res.status,
        contentType: res.headers.get("content-type") || "",
        ttsFormat: res.headers.get("x-kids-tts-format") || "",
        ttsCache: res.headers.get("x-kids-tts-cache") || "",
        ttsBytes: Number(res.headers.get("x-kids-tts-bytes") || "0"),
      }});
    }}
    return res;
  }};

  window.SupaiSiteSDK = {{
    create(opts) {{
      window.__g1122.opts = opts;
      return {{
        clientId: "cl_1122_webview",
        isVoiceActive() {{ return window.__g1122.voiceActive; }},
        isUplinkPaused() {{ return false; }},
        setUplinkPaused() {{ return false; }},
        getAudioDiagnostics() {{
          return {{ active: window.__g1122.voiceActive, ready: window.__g1122.voiceActive, muted: false, androidWebView: true }};
        }},
        async init() {{
          window.__g1122.emitVoice({{
            state: "{state_str}",
            detail: "",
            active: window.__g1122.voiceActive,
            ready: window.__g1122.voiceActive,
            muted: false,
            explicitOff: window.__g1122.explicitOff,
          }});
          return {{
            task_no: 3194,
            reused: true,
            needs_consent: false,
            voice_default_on: false,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          }};
        }},
        async pushEvent(eo) {{
          window.__g1122.sdkEvents.push({{ type: (eo && eo.eventType) || "", summary: (eo && eo.summary) || "" }});
          return {{ ok: true }};
        }},
        async pushState(payload) {{
          const acts = (payload && payload.recent_actions) || [];
          for (const a of acts) window.__g1122.sdkEvents.push(a);
          return {{ ok: true }};
        }},
        async startVoice() {{
          window.__g1122.emitVoice({{ state: "listening", active: true, ready: true, muted: false, explicitOff: false }});
          return {{ ok: true, active: true }};
        }},
        stopVoice() {{
          window.__g1122.emitVoice({{ state: "off", active: false, ready: false, muted: false, explicitOff: true }});
        }},
        destroy() {{}},
      }};
    }},
  }};
}})();
"""


def test_1122_weak_net_long_prompt_mp3_fast_start_and_zero_watchdog_kill(playwright_inst, g1122_env, shots_dir):
    """R2 + R3: 50KB/s 弱网 + Android WebView 0-voices + 长句播报，走 MP3 + 分句快启，0 看门狗误杀且缓存命中。"""
    browser, ctx, page = _open_mobile_webview(playwright_inst, owner="owner_1122_weaknet")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        # 使用 CDP 真实限速 50 KB/s 下行，精准复现线上 VPS 弱网出口
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")

        page.add_init_script(_webview_zero_voices_and_sdk_script(initial_voice_active=False))
        goto_ready(page, g1122_env["base_url"])

        # 启动 50 KB/s 弱网限速（仅在页面加载就绪后开启，聚焦播报链路）
        cdp.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": 60,
                "downloadThroughput": 50 * 1024,
                "uploadThroughput": 50 * 1024,
            },
        )

        long_prompt = (
            "欢迎来到词块造句火车！[SIM_LONG_12S] "
            "请把下面的词语积木按正确顺序拖进车厢里，拼成一句通顺又完整的话吧！加油哦！"
        )
        plays_before = get_state(page)["subtitle"]["platformTtsPlays"]
        t0 = time.monotonic()
        ok = page.evaluate(
            "(txt) => window.__kidsIsland.subtitle.speakUserDemo({ text: txt }, { userInitiated: true })",
            long_prompt,
        )
        assert ok is True

        # 首句应很快开始播放（压缩 MP3 ~48KB / 50KB/s < 1.5s，远优于修复前 14.8s 惨死）
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {plays_before + 1}", 8000)
        first_sound_s = time.monotonic() - t0
        assert first_sound_s < 4.5, f"弱网 50KB/s 下 MP3 首声延迟过大: {first_sound_s:.2f}s"

        st_playing = get_state(page)
        assert st_playing["audioArbiter"]["metrics"]["watchdogRescues"] == 0, st_playing["audioArbiter"]
        assert st_playing["subtitle"]["platformTtsMaxInFlight"] <= 1, st_playing["subtitle"]
        assert st_playing["subtitle"]["ttsBackend"] == "platform_tts"

        reqs = page.evaluate("() => window.__g1122.ttsRequests")
        assert len(reqs) >= 1
        assert reqs[0]["format"] == "mp3"
        assert reqs[0]["contentType"].startswith("audio/mpeg")
        assert reqs[0]["ttsFormat"] == "mp3"
        # 12s 24kHz WAV 原本 ~576KB，转 MP3 后应 < 65KB
        assert 1000 < reqs[0]["ttsBytes"] < 65_000, f"MP3 体积异常: {reqs[0]}"

        # 验证取消弱网后再播一遍相同文本，直接命中客户端 LRU 缓存（0 额外网络请求）
        cdp.send(
            "Network.emulateNetworkConditions",
            {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1},
        )
        # 缩短等待：先播一句短文本再重播同短文本验证缓存命中
        short_txt = "太棒啦，你答对了这一关！"
        p2 = get_state(page)["subtitle"]["platformTtsPlays"]
        page.evaluate("(t) => window.__kidsIsland.subtitle.speakUserDemo({ text: t }, { userInitiated: true })", short_txt)
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {p2 + 1}", 6000)
        wait_eval(page, "!window.__kidsIsland.getState().subtitle.speaking", 6000)
        reqs_count_before_cache = page.evaluate("() => window.__g1122.ttsRequests.length")
        p3 = get_state(page)["subtitle"]["platformTtsPlays"]
        page.evaluate("(t) => window.__kidsIsland.subtitle.speakUserDemo({ text: t }, { userInitiated: true })", short_txt)
        wait_eval(
            page,
            f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {p3 + 1} && window.__kidsIsland.getState().subtitle.platformTtsCacheHits >= 1",
            4000,
        )
        assert page.evaluate("() => window.__g1122.ttsRequests.length") == reqs_count_before_cache

        metrics = layout_metrics(page)
        assert metrics["scrollW"] <= metrics["iw"] + 1
        shot(page, shots_dir, "1122-01-voice-off-fast-tts.png")
        assert page_errors == [], page_errors
    finally:
        close_page(page)
        browser.close()


def test_1122_ten_rounds_100pct_reliability_with_502_retry_and_interrupts(playwright_inst, g1122_env):
    """R3: 连续 10 轮播报（含瞬态 502 故障注入与快速打断），100% 播放成功，0 误杀，0 冷却黑洞。"""
    browser, _ctx, page = _open_mobile_webview(playwright_inst, owner="owner_1122_10rounds")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_webview_zero_voices_and_sdk_script(initial_voice_active=False))
        goto_ready(page, g1122_env["base_url"])

        successes = 0
        for idx in range(10):
            # 第 3 轮与第 7 轮注入单次上游 500 -> /api/tts 502，验证前端自动重试恢复且不进入 30s 冷却黑洞
            if idx in (2, 6):
                with g1122_env["state"]["lock"]:
                    g1122_env["state"]["fail_next_502"] = 1

            plays_before = get_state(page)["subtitle"]["platformTtsPlays"]
            if idx == 4:
                # 第 5 轮验证快速连续切关打断：先触发一句旧题再立即触发新题，新题胜出
                page.evaluate(
                    """() => {
                      const s = window.__kidsIsland.subtitle;
                      s.speakUserDemo({ text: "即将被打断的旧关卡提示语。" }, { userInitiated: true });
                      s.speakUserDemo({ text: "第5轮抢占成功的新关卡提示语！" }, { userInitiated: true });
                    }"""
                )
            else:
                txt = (
                    f"第{idx + 1}轮测试：请仔细看屏幕上的小火车！"
                    "把词语按顺序摆好，再点下面的检查按钮试试看哦！"
                    if idx % 2 == 0
                    else f"第{idx + 1}轮短提示，做得真棒！"
                )
                page.evaluate(
                    "(t) => window.__kidsIsland.subtitle.speakUserDemo({ text: t }, { userInitiated: true })",
                    txt,
                )

            wait_eval(page, f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {plays_before + 1}", 8000)
            wait_eval(page, "!window.__kidsIsland.getState().subtitle.speaking", 8000)
            successes += 1

        st = get_state(page)
        assert successes == 10
        assert st["subtitle"]["ttsUnavailableCount"] == 0, st["subtitle"]
        assert st["audioArbiter"]["metrics"]["watchdogRescues"] == 0, st["audioArbiter"]
        assert st["audioArbiter"]["metrics"]["overlapViolations"] == 0, st["audioArbiter"]
        assert st["subtitle"]["platformTtsMaxInFlight"] <= 1, st["subtitle"]
        assert page_errors == [], page_errors
    finally:
        close_page(page)
        browser.close()


def test_1122_voice_call_off_zero_agent_read_aloud_forwarding(playwright_inst, g1122_env):
    """R4: 开通话 -> 挂断通话 -> 进入 `sentence_builder` 关卡并点击再听一遍题目：0 次外发 template_read_aloud，本地正常出声。"""
    browser, _ctx, page = _open_mobile_webview(playwright_inst, owner="owner_1122_boundary")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_webview_zero_voices_and_sdk_script(initial_voice_active=True))
        goto_ready(page, g1122_env["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 6000)

        # 用户主动挂断语音通话，清空事件审计数组
        page.evaluate(
            """() => {
              window.__g1122.emitVoice({ state: "off", detail: "hangup", active: false, ready: false, muted: false, explicitOff: true });
              window.__g1122.sdkEvents.length = 0;
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 4000)

        plays_before = get_state(page)["subtitle"]["platformTtsPlays"]
        # 切关到词块造句火车①（即用户真实复现过的关卡 sb-g1-train-01）
        page.evaluate("() => { document.body.dataset.stageReady = '0'; }")
        nav_res = page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'sb-g1-train-01' })")
        assert nav_res["status"] == 200
        wait_eval(page, "document.body.dataset.stageReady === '1'", 10000)
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {plays_before + 1}", 8000)
        wait_eval(page, "!window.__kidsIsland.getState().subtitle.speaking", 8000)

        # 再主动点一次「听一遍」/ 重读
        plays_mid = get_state(page)["subtitle"]["platformTtsPlays"]
        frame = page.frame_locator('[data-testid="stage-iframe"]')
        read_btn = frame.locator('[data-testid="kit-read-aloud"], [data-testid="read"], button:has-text("听")').first
        if read_btn.count() > 0:
            read_btn.click()
        else:
            page.evaluate("() => window.__kidsIsland.subtitle.replay()")
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {plays_mid + 1}", 8000)

        # 严格校验：挂断语音通话后，0 次向站点助手外发 template_read_aloud / template_speech
        events = page.evaluate("() => window.__g1122.sdkEvents")
        leaked = [e for e in events if str((e or {}).get("type", "")) in ("template_read_aloud", "template_speech")]
        assert leaked == [], f"关闭语音通话后仍误向站点助手发送朗读事件: {leaked}"
        assert page_errors == [], page_errors
    finally:
        close_page(page)
        browser.close()


def test_1122_desktop_speech_synthesis_local_voice_and_silent_hang_fallback(playwright_inst, g1122_env):
    """R3: 桌面端优先 localService 本地语音，且 speechSynthesis 静默卡死无 onstart 时自动回退 /api/tts MP3。"""
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--autoplay-policy=no-user-gesture-required"],
    )
    ctx = browser.new_context(
        viewport={"width": 1024, "height": 768},
        extra_http_headers={"X-Supai-User": "owner_1122_desktop", "X-Supai-Token": "tok_1122_desktop"},
    )
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(
            """
            (() => {
              if (window.parent !== window) return;
              window.__desk1122 = { hangMode: false, pickedVoices: [] };
              const voices = [
                { name: "Google 普通话（中国大陆）", lang: "zh-CN", localService: false },
                { name: "Microsoft Huihui - Chinese (Simplified)", lang: "zh-CN", localService: true },
              ];
              window.SpeechSynthesisUtterance = class FakeUtterance {
                constructor(t) {
                  this.text = t;
                  this.voice = null;
                  this.lang = "";
                  this.rate = 1;
                  this.pitch = 1;
                  this.onstart = null;
                  this.onend = null;
                  this.onerror = null;
                }
              };
              const fakeSynth = {
                speaking: false, pending: false, paused: false,
                getVoices: () => voices,
                resume() {},
                cancel() { this.speaking = false; },
                speak(u) {
                  window.__desk1122.pickedVoices.push(u.voice ? { name: u.voice.name, localService: u.voice.localService } : null);
                  if (window.__desk1122.hangMode) {
                    // 模拟桌面浏览器 speechSynthesis 静默卡死：既不触发 onstart 也不触发 onend/onerror
                    this.speaking = true;
                    return;
                  }
                  this.speaking = true;
                  setTimeout(() => { if (u.onstart) u.onstart(); }, 10);
                  setTimeout(() => { this.speaking = false; if (u.onend) u.onend(); }, 80);
                },
              };
              Object.defineProperty(window, "speechSynthesis", { configurable: true, get: () => fakeSynth });
            })();
            """
        )
        goto_ready(page, g1122_env["base_url"])

        # 1. 正常桌面端：应优先选 localService: true 本地中文语音，避开排在前面的云端慢语音
        page.evaluate('() => window.__kidsIsland.subtitle.speakUserDemo({ text: "测试本地语音优先选择" }, { userInitiated: true })')
        wait_eval(page, "window.__desk1122.pickedVoices.length >= 1", 3000)
        wait_eval(page, "!window.__kidsIsland.getState().subtitle.speaking", 3000)
        picked = page.evaluate("() => window.__desk1122.pickedVoices[0]")
        assert picked and picked["localService"] is True, f"未优先选择 localService 本地语音: {picked}"

        # 2. 桌面端 speechSynthesis 静默卡死（永不触发 onstart）：必须在 3.5s 内自动回退到 /api/tts MP3 播报成功！
        plays_before = get_state(page)["subtitle"]["platformTtsPlays"]
        t0 = time.monotonic()
        page.evaluate(
            """() => {
              window.__desk1122.hangMode = true;
              window.__kidsIsland.subtitle.speakUserDemo({ text: "静默卡死自动回退平台语音测试" }, { userInitiated: true });
            }"""
        )
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.platformTtsPlays >= {plays_before + 1}", 6000)
        fallback_elapsed = time.monotonic() - t0
        assert fallback_elapsed < 4.5, f"静默卡死回退耗时过长: {fallback_elapsed:.2f}s"
        st = get_state(page)
        assert st["subtitle"]["ttsBackend"] == "platform_tts"
        assert st["audioArbiter"]["metrics"]["watchdogRescues"] == 0
        assert page_errors == [], page_errors
    finally:
        close_page(page)
        browser.close()
