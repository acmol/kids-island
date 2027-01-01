"""目标 #1125 端到端语音播报性能、可靠性与双模式防复发契约 E2E（完全去桩版 · 零固定 wait_for_timeout）。

彻底去除任何音频播放桩与输入夹具自算 RMS：
- 后端：启动真实 FastAPI + SQLite + 真实本地上游平台 TTS HTTP 服务（`SUPAI_PLATFORM_URL`），
  前端 **不拦截 `window.fetch("/api/tts")`**，仅由 Playwright `page.route("**/api/tts")` 透传注入
  `x-supai-token` 模拟同路反代，确保 100% 真实走过 FastAPI `/api/tts` 路由、服务端缓存与 HTTP 传输；
- 播放：除场景 3 显式模拟浏览器策略拒播 `NotAllowedError` 外，**完全不伪造 `onplaying`/`onended`**，
  100% 执行浏览器原生 `HTMLAudioElement.prototype.play()`；
- 能量与首声采集：在原生 `playing` 事件真实触发后，通过只读观测管线同时采集：
  1) 浏览器原生 `AudioContext.decodeAudioData()` 解码 `<audio src="blob:...">` 得到的 `AudioBuffer` RMS；
  2) `AudioContext.createMediaElementSource(audio)` → `AnalyserNode.getFloatTimeDomainData()`
     在真实播放输出窗口实时采样的输出峰值 RMS（`maxOutputRms`）与原生 `ended` 时 `audio.currentTime`；
  3) 以原生 `playing` 事件时间戳减去 `fetch("/api/tts")` 发起时间戳作为真实首声延迟。

覆盖 5 大门禁场景（自动纳入 frontend-tests 8 分片 CI 必跑）：
1. 桌面 `1280×800`：关麦进《词块造句火车①》(sentence_builder) 走真实 `/api/tts` 自动读题，0 绕大模型、
   原生 `playing`/`ended`、真实 `decodeAudioData` RMS > 0.2、真实 `AnalyserNode` 输出 `maxOutputRms > 0.2`、
   首声延迟 < 2500ms、二次点击「🔊 读题」命中客户端 LRU 缓存（新增 `/api/tts` = 0、`platformTtsCacheHits >= 1`）；
2. 手机竖屏 `390×844`：连麦点播本地 0ms 直放（真实输出 RMS > 0.2、不反冲 `template_read_aloud`、不覆写 #950 字幕），
   切回关麦换关后恢复本地自动读题且 0 幽灵外发、`overlapViolations == 0`；
3. 反 #1108 假绿灯陷阱：手势前真实返回 `NotAllowedError` reject（绝不吞 reject），断言 `autoplayRetryPending === true`，
   手势解锁后经原生 `audio.play()` 真实补播并采集 `maxOutputRms > 0.2`；
4. 受控弱网延迟高频抢占单飞行（`platformTtsMaxInFlight <= 1`、`overlapViolations == 0`）+ 盲听/敏感令牌脱敏；
5. 反假桩负向自证：真实上游返回全 0 静音 WAV 走同一条无桩采集链路，断言 `decodedRms == 0.0` 且 `maxOutputRms == 0.0`
   （证明若输出静音必被拦截，绝无假阳性）。
"""
from __future__ import annotations

import json
import math
import os
import socket
import struct
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import uvicorn
from conftest import (
    close_page,
    get_state,
    goto_ready,
    open_page,
    wait_eval,
)

from backend.app.config import Settings
from backend.app.main import create_app

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + 真实上游 HTTP TTS + 无桩 Chromium WebAudio 实时采集契约强门禁",
)


def _make_pcm16_wav_bytes(*, amplitude: int = 16000, freq_hz: float = 480.0, duration_s: float = 0.42, sample_rate: int = 16000) -> bytes:
    """生成真实 PCM16 单声道 WAV（amplitude=16000 理论 RMS≈0.35；amplitude=0 为严格全 0 静音）。"""
    n_samples = int(sample_rate * duration_s)
    pcm = bytearray()
    for i in range(n_samples):
        val = int(amplitude * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)) if amplitude > 0 else 0
        pcm += struct.pack("<h", val)
    data_size = len(pcm)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return header + bytes(pcm)


TONE_WAV_BYTES = _make_pcm16_wav_bytes(amplitude=16000, duration_s=0.42)
SILENT_WAV_BYTES = _make_pcm16_wav_bytes(amplitude=0, duration_s=0.42)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _save_shot_if_configured(page, filename: str) -> None:
    shots_dir = os.environ.get("KIDS_SHOTS_DIR", "").strip()
    if not shots_dir:
        return
    out_dir = Path(shots_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out_dir / filename), full_page=False)


@pytest.fixture(scope="module")
def real_tts_stack():
    """真实本地上游 HTTP TTS + 真实 FastAPI uvicorn 后端（不拦截前端 /api/tts fetch）。"""
    state = {"mode": "tone", "delay_s": 0.03, "requests": []}

    class _UpstreamTtsHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}
            delay_s = float(state.get("delay_s") or 0.0)
            if delay_s > 0:
                threading.Event().wait(delay_s)
            audio = SILENT_WAV_BYTES if state.get("mode") == "silent" else TONE_WAV_BYTES
            state["requests"].append(
                {
                    "path": self.path,
                    "text": str(payload.get("text") or ""),
                    "format": str(payload.get("format") or ""),
                    "mode": state.get("mode"),
                    "bytes": len(audio),
                }
            )
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(audio)))
            self.end_headers()
            self.wfile.write(audio)

        def log_message(self, *args):
            return

    up_port = _free_port()
    up_srv = HTTPServer(("127.0.0.1", up_port), _UpstreamTtsHandler)
    up_thread = threading.Thread(target=up_srv.serve_forever, daemon=True)
    up_thread.start()

    tmp_dir = Path(tempfile.mkdtemp(prefix="kids-vb1125-"))
    db_path = tmp_dir / "kids.db"
    app = create_app(
        Settings(
            db_path=db_path,
            allow_local_owner=True,
            supai_platform_url=f"http://127.0.0.1:{up_port}",
            tts_timeout_sec=5.0,
        )
    )
    app_port = _free_port()
    cfg = uvicorn.Config(app, host="127.0.0.1", port=app_port, log_level="warning")
    srv = uvicorn.Server(cfg)
    srv_thread = threading.Thread(target=srv.run, daemon=True)
    srv_thread.start()

    base_url = f"http://127.0.0.1:{app_port}"
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/healthz", timeout=1) as resp:
                if resp.status == 200:
                    break
        except Exception:
            threading.Event().wait(0.05)

    try:
        yield {"base_url": base_url, "db_path": db_path, "upstream": state, "external": False, "owner": None}
    finally:
        srv.should_exit = True
        srv_thread.join(timeout=5)
        up_srv.shutdown()
        up_srv.server_close()


def _attach_proxy_tts_token_route(page) -> None:
    """模拟同路托管站点反代仅注入 x-supai-token 头，完整透传到真实 FastAPI /api/tts。"""
    def _inject_token(route):
        headers = dict(route.request.headers)
        headers["x-supai-token"] = "vb1125_local_proxy_tok"
        route.continue_(headers=headers)

    page.route("**/api/tts", _inject_token)


def _build_passive_audio_observer_init_script(
    *,
    voice_off_initial: bool = True,
    reject_until_gesture: bool = False,
) -> str:
    """纯观测探针（零播放伪造）：
    - 不拦截 /api/tts 网络返回（只记录原生 fetch 发起与响应元数据）；
    - 不伪造 onplaying/onended，调用真实 origPlay.call(this)；
    - 在真实 playing 期间通过 WebAudio decodeAudioData + createMediaElementSource/AnalyserNode 采集真实输出 RMS。
    """
    off_js = "true" if voice_off_initial else "false"
    reject_js = "true" if reject_until_gesture else "false"
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  try {{
    localStorage.setItem("kids-island:call-enabled", {off_js} ? "0" : "1");
    localStorage.setItem("kids-island:vcall-disabled", {off_js} ? "1" : "0");
  }} catch (e) {{}}

  // 模拟 Android WebView 0-voices 环境，使确定性本地播报稳定走真实 /api/tts 链路
  try {{
    Object.defineProperty(navigator, "userAgent", {{
      configurable: true,
      get: () => "Mozilla/5.0 (Linux; Android 16; HUAWEI; wv) AppleWebKit/537.36 SupaiApp/0.6.46-call",
    }});
  }} catch (e) {{}}
  Object.defineProperty(window, "speechSynthesis", {{
    configurable: true,
    get: () => ({{
      speaking: false, pending: false, paused: false,
      getVoices: () => [],
      resume() {{}},
      cancel() {{}},
      speak() {{}},
    }}),
  }});

  const audit = {{
    ttsNetworkRequests: [],
    realPlayEvents: [],
    realEndEvents: [],
    decodedAudioBufferRms: [],
    liveAnalyserMaxOutputRms: [],
    realFirstAudioLatenciesMs: [],
    playRejects: 0,
    lastTriggerAt: 0,
    sdkEvents: [],
    sdkTemplateReadAloud: [],
    sdkNotifyTrue: [],
    rejectUntilGesture: {reject_js},
    gestureUnlocked: !{reject_js},
  }};
  window.__vbAudit = audit;

  let sharedCtx = null;
  const ensureCtx = () => {{
    if (!sharedCtx) {{
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) sharedCtx = new AC();
    }}
    if (sharedCtx && sharedCtx.state === "suspended") {{
      sharedCtx.resume().catch(() => {{}});
    }}
    return sharedCtx;
  }};

  window.addEventListener("pointerdown", () => {{
    ensureCtx();
    if (window.__vbAllowUnlock) audit.gestureUnlocked = true;
  }}, true);
  window.addEventListener("click", () => {{ ensureCtx(); }}, true);

  // 仅透传观测原生 fetch("/api/tts")（不伪造任何响应体）
  const origFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {{
    const url = String(typeof input === "string" ? input : (input && input.url) || "");
    if (!url.includes("/api/tts")) return origFetch(input, init);
    let body = {{}};
    try {{ body = JSON.parse(String((init && init.body) || "{{}}")); }} catch (e) {{}}
    const t0 = performance.now();
    audit.lastTriggerAt = t0;
    const res = await origFetch(input, init);
    audit.ttsNetworkRequests.push({{
      text: String(body.text || ""),
      format: String(body.format || ""),
      status: res.status,
      cacheHeader: res.headers.get("x-kids-tts-cache") || "",
      httpMs: Math.round(performance.now() - t0),
    }});
    return res;
  }};

  // 非侵入观测原生 HTMLAudioElement.prototype.play()：绝不伪造 playing/ended，绝不吞 reject
  const wiredAudios = new WeakSet();
  const origPlay = window.HTMLAudioElement && window.HTMLAudioElement.prototype.play;
  if (origPlay) {{
    window.HTMLAudioElement.prototype.play = function () {{
      const audioEl = this;
      if (audit.rejectUntilGesture && !audit.gestureUnlocked) {{
        audit.playRejects += 1;
        return Promise.reject(new DOMException("play() blocked before user gesture", "NotAllowedError"));
      }}
      if (!wiredAudios.has(audioEl)) {{
        wiredAudios.add(audioEl);
        const ctx = ensureCtx();
        let analyser = null;
        if (ctx) {{
          try {{
            const mediaSrc = ctx.createMediaElementSource(audioEl);
            analyser = ctx.createAnalyser();
            analyser.fftSize = 1024;
            mediaSrc.connect(analyser);
            analyser.connect(ctx.destination);
          }} catch (e) {{ /* single source binding */ }}
        }}

        let peakOutRms = 0;
        let sampledFrames = 0;
        let sampling = false;
        let rafId = 0;
        const sampleOut = () => {{
          if (!sampling || !analyser) return;
          const buf = new Float32Array(analyser.fftSize);
          analyser.getFloatTimeDomainData(buf);
          let sq = 0;
          for (let i = 0; i < buf.length; i++) sq += buf[i] * buf[i];
          const rms = Math.sqrt(sq / buf.length);
          if (rms > peakOutRms) peakOutRms = rms;
          sampledFrames += 1;
          rafId = requestAnimationFrame(sampleOut);
        }};

        audioEl.addEventListener("playing", () => {{
          const now = performance.now();
          const lat = audit.lastTriggerAt > 0 ? Math.max(1, Math.round(now - audit.lastTriggerAt)) : 1;
          audit.realFirstAudioLatenciesMs.push(lat);
          audit.realPlayEvents.push({{ src: String(audioEl.src || "").slice(0, 48), latMs: lat, readyState: audioEl.readyState }});
          peakOutRms = 0;
          sampledFrames = 0;
          if (rafId) cancelAnimationFrame(rafId);
          sampling = true;
          sampleOut();
          // 同步走浏览器原生 AudioContext.decodeAudioData 解码真实 blob 响应计算 AudioBuffer RMS
          if (ctx && audioEl.src) {{
            origFetch(audioEl.src)
              .then((r) => r.arrayBuffer())
              .then((ab) => ctx.decodeAudioData(ab.slice(0)))
              .then((decoded) => {{
                const ch = decoded.getChannelData(0);
                let sq = 0;
                for (let i = 0; i < ch.length; i++) sq += ch[i] * ch[i];
                const rms = Number(Math.sqrt(sq / Math.max(1, ch.length)).toFixed(4));
                audit.decodedAudioBufferRms.push({{
                  rms,
                  duration: Number(decoded.duration.toFixed(3)),
                  sampleRate: decoded.sampleRate,
                }});
              }})
              .catch(() => {{}});
          }}
        }});

        audioEl.addEventListener("pause", () => {{
          sampling = false;
          if (rafId) {{ cancelAnimationFrame(rafId); rafId = 0; }}
        }});

        audioEl.addEventListener("ended", () => {{
          sampling = false;
          if (rafId) {{ cancelAnimationFrame(rafId); rafId = 0; }}
          const outRms = Number(peakOutRms.toFixed(4));
          audit.liveAnalyserMaxOutputRms.push(outRms);
          audit.realEndEvents.push({{
            currentTime: Number((audioEl.currentTime || 0).toFixed(3)),
            sampledFrames,
            maxOutputRms: outRms,
          }});
        }});
      }}
      return origPlay.call(audioEl);
    }};
  }}

  // 可控同源 SupaiSiteSDK 探针：记录全部向大模型外发事件
  const sdkCtl = {{
    opts: null,
    voiceActive: !{off_js},
    explicitOff: {off_js},
    emitVoice(st) {{
      this.voiceActive = !!(st && st.active);
      this.explicitOff = !!(st && st.explicitOff);
      if (this.opts && typeof this.opts.onVoiceState === "function") {{
        this.opts.onVoiceState(st);
      }}
    }},
    emitTranscript(tr) {{
      if (this.opts && typeof this.opts.onTranscript === "function") {{
        this.opts.onTranscript(tr);
      }}
    }},
  }};
  window.__vbSdk = sdkCtl;

  window.SupaiSiteSDK = {{
    create(opts) {{
      sdkCtl.opts = opts;
      return {{
        clientId: "cl_vb_1125",
        isVoiceActive: () => sdkCtl.voiceActive,
        isUplinkPaused: () => false,
        setUplinkPaused() {{}},
        setStateSyncEnabled() {{}},
        reportLocalSpeechStart() {{}},
        reportLocalSpeechEnd() {{}},
        async reportEvent(eo) {{
          audit.sdkEvents.push(eo || {{}});
          if (eo && eo.eventType === "template_read_aloud") {{
            audit.sdkTemplateReadAloud.push(eo);
          }}
          return {{ ok: true }};
        }},
        async pushState(po) {{
          if (po && po.notifyAgent) audit.sdkNotifyTrue.push(po);
          return {{ ok: true }};
        }},
        async init() {{
          sdkCtl.emitVoice({{
            state: sdkCtl.voiceActive ? "listening" : "off",
            detail: sdkCtl.voiceActive ? "ready" : "user_disabled",
            active: sdkCtl.voiceActive,
            muted: false,
            explicitOff: sdkCtl.explicitOff,
          }});
          return {{
            task_no: 3194,
            reused: true,
            needs_consent: false,
            voice_default_on: !sdkCtl.explicitOff,
            permissions: ["microphone", "voice:call", "site_agent:control", "site_agent:task"],
          }};
        }},
        async startVoice() {{
          sdkCtl.emitVoice({{ state: "listening", detail: "started", active: true, muted: false, explicitOff: false }});
          return {{ ok: true }};
        }},
        stopVoice() {{
          sdkCtl.emitVoice({{ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true }});
        }},
      }};
    }},
  }};
}})();
"""


def test_voice_off_auto_read_aloud_no_llm_bypass_and_real_rms_desktop(browser, real_tts_stack):
    """场景 1（桌面 1280×800）：关麦进《词块造句火车①》(sentence_builder) 走真实 /api/tts + 原生 audio.play() + 真实 WebAudio 解码与实时输出采样。"""
    real_tts_stack["upstream"]["mode"] = "tone"
    real_tts_stack["upstream"]["delay_s"] = 0.04
    page = open_page(browser, real_tts_stack, 1280, 800, "u_vb1125_desktop")
    _attach_proxy_tts_token_route(page)
    page.context.add_init_script(_build_passive_audio_observer_init_script(voice_off_initial=True, reject_until_gesture=False))
    try:
        goto_ready(page, real_tts_stack["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        # 真实用户点击打开选课抽屉进入《词块造句火车①》(sentence_builder)
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        sb_card = page.locator(".lesson-card", has_text="词块造句火车").first
        assert sb_card.count() > 0, "未找到 sentence_builder 词块造句火车课程卡"
        sb_card.click()
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().currentLesson && String(window.__kidsIsland.getState().currentLesson.title || '').includes('词块造句火车')",
            timeout_ms=10000,
        )

        # 等待模板自动读题走真实 /api/tts → 原生 playing → 原生 ended → 真实 decodeAudioData & AnalyserNode 输出采集完成
        wait_eval(
            page,
            "() => window.__vbAudit.ttsNetworkRequests.some(r => r.text.includes('造句火车') && r.status === 200) "
            "&& window.__vbAudit.realEndEvents.length >= 1 "
            "&& window.__vbAudit.decodedAudioBufferRms.length >= 1 "
            "&& window.__kidsIsland.getState().audioArbiter.localSpeech.speaking === false",
            timeout_ms=12000,
        )
        audit1 = page.evaluate("() => window.__vbAudit")
        st1 = get_state(page)
        assert st1["subtitle"]["voiceCallActive"] is False
        assert len(audit1["sdkTemplateReadAloud"]) == 0, f"关麦自动读题误绕大模型: {audit1['sdkTemplateReadAloud']}"
        assert len(audit1["sdkEvents"]) == 0, f"关麦态误发 SDK 事件: {audit1['sdkEvents']}"
        assert len(audit1["sdkNotifyTrue"]) == 0, f"关麦态误唤醒大模型: {audit1['sdkNotifyTrue']}"
        assert st1["subtitle"]["platformTtsErrors"] == 0, f"关麦自动读题出现失败: {st1['subtitle']}"
        assert max(x["rms"] for x in audit1["decodedAudioBufferRms"]) > 0.2, f"真实 decodeAudioData 解码能量过低: {audit1['decodedAudioBufferRms']}"
        assert max(audit1["liveAnalyserMaxOutputRms"]) > 0.2, f"真实 AnalyserNode 播放输出能量过低: {audit1['liveAnalyserMaxOutputRms']}"
        assert max(e["currentTime"] for e in audit1["realEndEvents"]) >= 0.35, f"原生 audio.ended 时长异常: {audit1['realEndEvents']}"
        assert max(audit1["realFirstAudioLatenciesMs"]) < 2500, f"真实首声延迟超 2500ms 红线: {audit1['realFirstAudioLatenciesMs']}"

        # 再次点击模板内「🔊 读题」，验证命中客户端 LRU 缓存（0 次新增网络请求、原生播放真实输出 RMS > 0.2、首声延迟 < 300ms）
        net_before = len(audit1["ttsNetworkRequests"])
        ends_before = len(audit1["realEndEvents"])
        frame = page.frame_locator("iframe").first
        read_btn = frame.locator('[data-testid="kit-read-aloud"]').first
        read_btn.wait_for(state="visible", timeout=8000)
        page.evaluate("() => { window.__vbAudit.lastTriggerAt = performance.now(); }")
        read_btn.click()
        wait_eval(page, f"() => window.__vbAudit.realEndEvents.length > {ends_before}", timeout_ms=10000)

        audit2 = page.evaluate("() => window.__vbAudit")
        st2 = get_state(page)
        assert len(audit2["sdkTemplateReadAloud"]) == 0
        assert len(audit2["ttsNetworkRequests"]) == net_before, "同句重播未命中客户端缓存，重复发起了 /api/tts 请求"
        assert st2["subtitle"]["platformTtsCacheHits"] >= 1, f"未记录客户端缓存命中: {st2['subtitle']}"
        assert audit2["realFirstAudioLatenciesMs"][-1] < 300, f"缓存命中真实首声延迟超 300ms: {audit2['realFirstAudioLatenciesMs']}"
        assert audit2["liveAnalyserMaxOutputRms"][-1] > 0.2, f"缓存重播真实输出能量过低: {audit2['liveAnalyserMaxOutputRms']}"
        assert st2["audioArbiter"]["metrics"]["overlapViolations"] == 0
        print("REAL_AUDIO_E2E_DESKTOP:", json.dumps({
            "ttsNetworkRequests": audit2["ttsNetworkRequests"],
            "decodedAudioBufferRms": audit2["decodedAudioBufferRms"],
            "liveAnalyserMaxOutputRms": audit2["liveAnalyserMaxOutputRms"],
            "realFirstAudioLatenciesMs": audit2["realFirstAudioLatenciesMs"],
            "realEndEvents": audit2["realEndEvents"],
            "platformTtsCacheHits": st2["subtitle"]["platformTtsCacheHits"],
        }, ensure_ascii=False))

        _save_shot_if_configured(page, "desktop_voice_off.png")
    finally:
        close_page(page)


def test_dual_mode_switch_voice_on_off_and_explicit_click_local_0ms(browser, real_tts_stack):
    """场景 2（手机竖屏 390×844）：连麦点播原生本地直放不覆写 #950 字幕，切回关麦后自动本地读题 0 绕大模型且真实输出 RMS > 0.2。"""
    real_tts_stack["upstream"]["mode"] = "tone"
    real_tts_stack["upstream"]["delay_s"] = 0.03
    page = open_page(browser, real_tts_stack, 390, 844, "u_vb1125_mobile")
    _attach_proxy_tts_token_route(page)
    page.context.add_init_script(_build_passive_audio_observer_init_script(voice_off_initial=False, reject_until_gesture=False))
    try:
        goto_ready(page, real_tts_stack["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === true")

        page.evaluate(
            """() => {
              window.__vbSdk.emitTranscript({ role: "assistant", text: "波波在线陪你闯关哦！", epoch: 1 });
            }"""
        )
        wait_eval(page, "() => window.__kidsIsland.getState().subtitle.text.includes('波波在线陪你闯关')")

        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().currentLesson && String(window.__kidsIsland.getState().currentLesson.title || '').includes('词块造句火车')",
            timeout_ms=10000,
        )
        # 目标 #1134 两层架构：常规关（sentence_builder）连麦进关同样由 Layer 1 本地自动播报，严格 0 次发 template_read_aloud
        wait_eval(page, "() => window.__vbAudit.realEndEvents.length >= 1", timeout_ms=10000)
        assert page.evaluate("() => window.__vbAudit.sdkTemplateReadAloud.length") == 0, "常规关连麦进关自动读题不应再发 template_read_aloud 给大模型"
        fwd_before_click = page.evaluate("() => window.__vbAudit.sdkTemplateReadAloud.length")
        ends_before_click = page.evaluate("() => window.__vbAudit.realEndEvents.length")
        frame = page.frame_locator("iframe").first
        read_btn = frame.locator('[data-testid="kit-read-aloud"]').first
        read_btn.wait_for(state="visible", timeout=8000)
        read_btn.click()
        wait_eval(page, f"() => window.__vbAudit.realEndEvents.length > {ends_before_click}", timeout_ms=10000)

        audit_on = page.evaluate("() => window.__vbAudit")
        st_on = get_state(page)
        assert len(audit_on["sdkTemplateReadAloud"]) == fwd_before_click, "连麦主动点播误反冲 template_read_aloud 给大模型"
        assert audit_on["liveAnalyserMaxOutputRms"][-1] > 0.2
        assert "波波在线陪你闯关" in st_on["subtitle"]["text"], f"连麦点播覆写了 #950 Agent 字幕: {st_on['subtitle']['text']}"

        # 显式关闭语音通话 → 清空审计事件 → 切换其他关卡，验证关麦自动读题走原生本地播放且 0 次发往大模型
        page.evaluate(
            """() => {
              localStorage.setItem("kids-island:call-enabled", "0");
              localStorage.setItem("kids-island:vcall-disabled", "1");
              window.__vbSdk.emitVoice({ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true });
            }"""
        )
        wait_eval(page, "() => window.__kidsIsland.getState().subtitle.voiceCallActive === false")
        page.evaluate(
            """() => {
              window.__vbAudit.sdkEvents = [];
              window.__vbAudit.sdkTemplateReadAloud = [];
              window.__vbAudit.sdkNotifyTrue = [];
            }"""
        )
        ends_after_off = page.evaluate("() => window.__vbAudit.realEndEvents.length")
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 1")
        page.locator(".lesson-card").first.click()
        wait_eval(page, f"() => window.__vbAudit.realEndEvents.length > {ends_after_off}", timeout_ms=12000)

        audit_off = page.evaluate("() => window.__vbAudit")
        st_off = get_state(page)
        assert st_off["subtitle"]["voiceCallActive"] is False
        assert st_off["subtitle"]["agentSayOnly"] is False
        assert len(audit_off["sdkTemplateReadAloud"]) == 0, f"关麦切关后仍有幽灵 template_read_aloud 外发: {audit_off['sdkTemplateReadAloud']}"
        assert len(audit_off["sdkEvents"]) == 0, f"关麦切关后仍有幽灵 SDK 事件: {audit_off['sdkEvents']}"
        assert audit_off["liveAnalyserMaxOutputRms"][-1] > 0.2
        assert st_off["audioArbiter"]["metrics"]["overlapViolations"] == 0

        _save_shot_if_configured(page, "mobile_dual_mode.png")
    finally:
        close_page(page)


def test_audio_play_not_allowed_real_rejection_and_gesture_recovery(browser, real_tts_stack):
    """场景 3（反 #1108 假绿灯铁律）：手势前真实抛出 NotAllowedError 不得伪装成功，手势解锁后经原生 audio.play() 真实补播成功。"""
    real_tts_stack["upstream"]["mode"] = "tone"
    real_tts_stack["upstream"]["delay_s"] = 0.02
    page = open_page(browser, real_tts_stack, 390, 844, "u_vb1125_reject")
    _attach_proxy_tts_token_route(page)
    page.context.add_init_script(_build_passive_audio_observer_init_script(voice_off_initial=True, reject_until_gesture=True))
    try:
        goto_ready(page, real_tts_stack["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__vbAudit.ttsNetworkRequests.some(r => r.text.includes('造句火车')) "
            "&& window.__vbAudit.playRejects >= 1 "
            "&& window.__kidsIsland.getState().subtitle.autoplayRetryPending === true "
            "&& window.__kidsIsland.getState().audioArbiter.localSpeech.speaking === false",
            timeout_ms=10000,
        )
        st_rej = get_state(page)
        audit_rej = page.evaluate("() => window.__vbAudit")
        assert len(audit_rej["realPlayEvents"]) == 0, "自动播放被拒却误触发 playing（假绿灯）"
        assert st_rej["subtitle"]["platformTtsErrors"] >= 1
        assert st_rej["subtitle"]["autoplayRetryPending"] is True, f"被浏览器拒播后未武装手势补播: {st_rej['subtitle']}"

        # 模拟用户手势轻触字幕栏解锁 autoplay → _armAutoplayRetry 立刻走原生 audio.play() 补播并真实输出 RMS > 0.2
        page.evaluate("() => { window.__vbAllowUnlock = true; }")
        page.locator("#subtitle-rail").click()
        wait_eval(
            page,
            "() => window.__vbAudit.realEndEvents.length >= 1 && window.__kidsIsland.getState().subtitle.autoplayRetryPending === false",
            timeout_ms=10000,
        )
        audit_ok = page.evaluate("() => window.__vbAudit")
        assert max(audit_ok["liveAnalyserMaxOutputRms"]) > 0.2
        print("REAL_AUDIO_E2E_REJECT_RECOVERY:", json.dumps({
            "playRejectsBeforeGesture": audit_rej["playRejects"],
            "realPlayEventsBeforeGesture": len(audit_rej["realPlayEvents"]),
            "autoplayRetryPendingBeforeGesture": st_rej["subtitle"]["autoplayRetryPending"],
            "recoveredMaxOutputRms": max(audit_ok["liveAnalyserMaxOutputRms"]),
            "recoveredRealEndEvents": audit_ok["realEndEvents"],
        }, ensure_ascii=False))
    finally:
        close_page(page)


def test_rapid_preemption_single_flight_and_blind_mode_redaction(browser, real_tts_stack):
    """场景 4：受控 250ms 弱网延迟下高频连续抢占维持 maxInFlight <= 1、零叠音、真实输出 RMS > 0.2，且盲听模式不泄题。"""
    real_tts_stack["upstream"]["mode"] = "tone"
    real_tts_stack["upstream"]["delay_s"] = 0.25
    page = open_page(browser, real_tts_stack, 1280, 800, "u_vb1125_preempt")
    _attach_proxy_tts_token_route(page)
    page.context.add_init_script(_build_passive_audio_observer_init_script(voice_off_initial=True, reject_until_gesture=False))
    try:
        goto_ready(page, real_tts_stack["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().currentLesson && String(window.__kidsIsland.getState().currentLesson.title || '').includes('词块造句火车')",
            timeout_ms=10000,
        )
        wait_eval(page, "() => window.__vbAudit.realEndEvents.length >= 1", timeout_ms=12000)
        page.locator("iframe").first.wait_for(state="attached", timeout=10000)
        stage_frame = next(f for f in page.frames if f != page.main_frame)
        stage_frame.wait_for_function("() => !!window.Kit && typeof window.Kit.speak === 'function'", timeout=8000)
        ends_before = page.evaluate("() => window.__vbAudit.realEndEvents.length")
        stage_frame.evaluate(
            """() => {
              window.Kit.speak("第一段在途长题目播报测试", "zh-CN", { auto: true, essentialPrompt: true });
              window.Kit.speak("第二段最新题目立刻抢占播报", "zh-CN", { auto: true, essentialPrompt: true });
            }"""
        )
        wait_eval(
            page,
            f"() => window.__vbAudit.realEndEvents.length > {ends_before} && window.__vbAudit.ttsNetworkRequests.some(r => r.text.includes('第二段最新题目'))",
            timeout_ms=12000,
        )
        st = get_state(page)
        audit = page.evaluate("() => window.__vbAudit")
        assert st["subtitle"]["platformTtsMaxInFlight"] <= 1, f"违反单飞行约束: {st['subtitle']}"
        assert st["audioArbiter"]["metrics"]["overlapViolations"] == 0, f"出现叠音冲突: {st['audioArbiter']}"
        assert st["audioArbiter"]["activeSpeakerCount"] <= 1
        assert audit["liveAnalyserMaxOutputRms"][-1] > 0.2

        # 安全边界：盲听模式（keepSubtitle: true）+ 疑似令牌文本测试脱敏
        stage_frame.evaluate(
            """() => {
              window.Kit.speak("秘密盲听答案 Bearer secret_token_123456", "zh-CN", {
                userInitiated: true,
                keepSubtitle: true
              });
            }"""
        )
        wait_eval(
            page,
            "() => (window.__kidsIsland.getState().audioArbiter.localSpeech.lastSpokenText || '').includes('盲听题目播报中') || (window.__kidsIsland.getState().audioArbiter.localSpeech.currentText || '').includes('盲听题目播报中')",
            timeout_ms=8000,
        )
        st_sec = get_state(page)
        serialized = str(st_sec["audioArbiter"]["localSpeech"]) + str(st_sec["subtitle"]["text"])
        assert "秘密盲听答案" not in serialized, f"盲听题目正文泄漏: {serialized}"
        assert "secret_token_123456" not in serialized, f"敏感令牌泄漏: {serialized}"
    finally:
        close_page(page)


def test_anti_false_positive_silent_wav_yields_zero_output_rms(browser, real_tts_stack):
    """场景 5（反假桩负向自证）：真实上游返回全 0 静音 WAV 走同一无桩采集链路，实测 decodedRms == 0 且 maxOutputRms == 0，杜绝假阳性。"""
    real_tts_stack["upstream"]["mode"] = "silent"
    real_tts_stack["upstream"]["delay_s"] = 0.02
    page = open_page(browser, real_tts_stack, 1280, 800, "u_vb1125_silent_neg")
    _attach_proxy_tts_token_route(page)
    page.context.add_init_script(_build_passive_audio_observer_init_script(voice_off_initial=True, reject_until_gesture=False))
    try:
        goto_ready(page, real_tts_stack["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        # 触发首页点波波走真实 /api/tts（带独特句子避开服务端缓存命中前几条 tone 音频）
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().currentLesson && String(window.__kidsIsland.getState().currentLesson.title || '').includes('词块造句火车')",
            timeout_ms=10000,
        )
        page.locator("iframe").first.wait_for(state="attached", timeout=10000)
        wait_eval(page, "() => document.querySelectorAll('iframe').length > 0", timeout_ms=8000)
        stage_frame = next(f for f in page.frames if f != page.main_frame)
        stage_frame.wait_for_function("() => !!window.Kit && typeof window.Kit.speak === 'function'", timeout=8000)
        ends_before = page.evaluate("() => window.__vbAudit.realEndEvents.length")
        dec_before = page.evaluate("() => window.__vbAudit.decodedAudioBufferRms.length")
        stage_frame.evaluate(
            """() => {
              window.Kit.speak("静音反假阳性独立校验样本九九八一", "zh-CN", { userInitiated: true });
            }"""
        )
        wait_eval(
            page,
            f"() => window.__vbAudit.realEndEvents.length > {ends_before} && window.__vbAudit.decodedAudioBufferRms.length > {dec_before}",
            timeout_ms=10000,
        )
        audit = page.evaluate("() => window.__vbAudit")
        assert audit["decodedAudioBufferRms"][-1]["rms"] == 0.0, f"静音 WAV 解码 RMS 应为 0: {audit['decodedAudioBufferRms'][-1]}"
        assert audit["liveAnalyserMaxOutputRms"][-1] == 0.0, f"静音 WAV 实时输出 RMS 应为 0: {audit['liveAnalyserMaxOutputRms'][-1]}"
        assert audit["realEndEvents"][-1]["sampledFrames"] >= 5, f"实时 AnalyserNode 未采样足够帧: {audit['realEndEvents'][-1]}"
        print("REAL_AUDIO_E2E_SILENT_NEG:", json.dumps({
            "decoded": audit["decodedAudioBufferRms"][-1],
            "maxOutputRms": audit["liveAnalyserMaxOutputRms"][-1],
            "endEvent": audit["realEndEvents"][-1],
        }, ensure_ascii=False))
    finally:
        real_tts_stack["upstream"]["mode"] = "tone"
        close_page(page)
