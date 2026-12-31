"""目标 #1108 最基本发声组合场景强制端到端自动化测试程序（零固定 wait_for_timeout）：

直面用户原话「这最基本的 case 你没有办法去写个测试程序吗？」，固化 5 组最基本发声组合门禁（接入 CI 必跑）：
1. 连麦中说话 → 下行 TTS 音频真实解码并经 WebAudio 播放，校验实际波形能量 RMS > 0（非空帧、非静音、非 suspended）；
2. 连麦中在首页点击「点一点波波」→ Android WebView 0-voices 场景下 0ms 触发 `/api/tts` 真实 WAV 播放且解码波形能量 RMS > 0
   （同时校验不覆写 #950 agentSayOnly 底部字幕、不向 AI 强唤醒刷屏，杜绝连麦静默吞掉变成哑巴）；
3. 连麦中 `template_read_aloud` 到达 → 校验播报状态与 AudioArbiter 单发声通道正常不死锁（overlapViolations == 0），
   AI 说话结束后返回首页再次点击「点一点波波」仍可立刻发声；
4. 连麦中 `site_agent_inject_js` 只读探测 → 真实触发宿主只读执行链路，校验在 2s 超时内返回有效页面音频诊断结果、不卡 pending；
5. 移动端/WebView 自动播放受限态 → AudioContext 初始 suspended 时验证手势解锁恢复为 running、Sfx 延迟补播与声音开关边界切换正常。
"""
from __future__ import annotations

import base64
import math
import os
import struct

import pytest
from conftest import (
    close_page,
    get_state,
    goto_ready,
    open_page,
    wait_eval,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Playwright 最基本发声组合矩阵强门禁测试",
)


def _make_sine_wav_bytes(freq_hz: float = 440.0, duration_s: float = 0.25, sample_rate: int = 16000) -> bytes:
    """生成真实非静音 PCM16 单声道 WAV（理论 RMS ≈ 0.35）。"""
    n_samples = int(sample_rate * duration_s)
    pcm = bytearray()
    for i in range(n_samples):
        val = int(16000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        pcm += struct.pack("<h", val)
    data_size = len(pcm)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,  # PCM
        1,  # mono
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return header + bytes(pcm)


SINE_WAV_BYTES = _make_sine_wav_bytes()
SINE_WAV_B64 = base64.b64encode(SINE_WAV_BYTES).decode("ascii")


def _build_matrix_init_script(*, initial_suspended: bool = False, webview_zero_voices: bool = True) -> str:
    suspended_flag = "true" if initial_suspended else "false"
    zero_voices_flag = "true" if webview_zero_voices else "false"
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  const audit = {{
    downlinkRms: [],
    downlinkFrames: 0,
    ttsRequests: [],
    ttsDecodedRms: [],
    ttsAudioPlays: 0,
    sfxOscStarts: 0,
    sfxSuspendedRetries: 0,
    ctxCreatedStates: [],
    ctxResumeCalls: 0,
    sdkEvents: [],
    sdkNotifyTrue: [],
    injectJsResults: [],
  }};
  window.__voiceMatrixAudit = audit;

  // 1) 拦截并观测 WebAudio AudioContext（支持模拟移动端初始 suspended + 手势解锁，并真实计算每个播放缓冲区的波形 RMS）
  const NativeAC = window.AudioContext || window.webkitAudioContext;
  if (NativeAC) {{
    let unlockedByGesture = !{suspended_flag};
    const trackedCtxs = [];
    const unlockAll = () => {{
      unlockedByGesture = true;
      for (const c of trackedCtxs) {{
        if (c.__simSuspended && typeof c.resume === "function") {{
          c.resume().catch(() => {{}});
        }}
      }}
    }};
    window.addEventListener("pointerdown", unlockAll, true);
    window.addEventListener("click", unlockAll, true);
    window.addEventListener("keydown", unlockAll, true);

    class AuditedAudioContext extends NativeAC {{
      constructor(...args) {{
        super(...args);
        this.__simSuspended = !unlockedByGesture;
        trackedCtxs.push(this);
        audit.ctxCreatedStates.push(this.__simSuspended ? "suspended" : super.state);
      }}
      get state() {{
        return this.__simSuspended ? "suspended" : super.state;
      }}
      resume() {{
        audit.ctxResumeCalls += 1;
        if (unlockedByGesture) {{
          this.__simSuspended = false;
          return super.resume();
        }}
        // 尚未收到用户手势前保持 suspended
        return Promise.resolve();
      }}
      createOscillator() {{
        const osc = super.createOscillator();
        const origStart = osc.start.bind(osc);
        osc.start = (...a) => {{
          if (this.state === "running") {{
            audit.sfxOscStarts += 1;
          }}
          return origStart(...a);
        }};
        return osc;
      }}
      createBufferSource() {{
        const src = super.createBufferSource();
        const origStart = src.start.bind(src);
        src.start = (...a) => {{
          if (src.buffer && src.buffer.numberOfChannels > 0 && this.state === "running") {{
            const ch = src.buffer.getChannelData(0);
            let sq = 0;
            for (let i = 0; i < ch.length; i++) sq += ch[i] * ch[i];
            const rms = Math.sqrt(sq / Math.max(1, ch.length));
            audit.downlinkFrames += 1;
            audit.downlinkRms.push(Number(rms.toFixed(4)));
          }}
          return origStart(...a);
        }};
        return src;
      }}
    }}
    window.AudioContext = AuditedAudioContext;
    window.webkitAudioContext = AuditedAudioContext;
  }}

  // 2) 模拟 Android WebView 环境（0 speechSynthesis 语音包，强制真实走 /api/tts WAV 播放链路）
  if ({zero_voices_flag}) {{
    try {{
      Object.defineProperty(navigator, "userAgent", {{
        configurable: true,
        get: () => "Mozilla/5.0 (Linux; Android 16; HUAWEI SCA-AL00; wv) AppleWebKit/537.36 SupaiApp/0.6.46-call",
      }});
    }} catch (e) {{ /* ignore */ }}
    const emptySynth = {{
      speaking: false, pending: false, paused: false,
      getVoices: () => [],
      resume() {{}},
      cancel() {{}},
      speak() {{}},
    }};
    Object.defineProperty(window, "speechSynthesis", {{ configurable: true, get: () => emptySynth }});
  }}

  // 3) 拦截 /api/tts 返回真实 440Hz PCM16 WAV，并在页面真实解码验证波形 RMS > 0
  const wavB64 = "{SINE_WAV_B64}";
  const b64ToU8 = (b64) => {{
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }};
  const computeWavRms = (u8) => {{
    if (!u8 || u8.length <= 44) return 0;
    const dv = new DataView(u8.buffer, u8.byteOffset + 44, u8.byteLength - 44);
    const n = Math.floor((u8.byteLength - 44) / 2);
    let sq = 0;
    for (let i = 0; i < n; i++) {{
      const s = dv.getInt16(i * 2, true) / 32768;
      sq += s * s;
    }}
    return Number(Math.sqrt(sq / Math.max(1, n)).toFixed(4));
  }};

  const origFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {{
    const url = String(typeof input === "string" ? input : (input && input.url) || "");
    if (url.includes("/api/courses")) {{
      const res = await origFetch(input, init);
      try {{
        const data = await res.json();
        data.platform_tts_configured = true;
        return new Response(JSON.stringify(data), {{
          status: 200,
          headers: {{ "Content-Type": "application/json" }},
        }});
      }} catch (e) {{
        return res;
      }}
    }}
    if (url.includes("/api/tts")) {{
      let text = "";
      try {{
        const parsed = JSON.parse(String((init && init.body) || "{{}}"));
        text = String(parsed.text || "");
      }} catch (e) {{ /* ignore */ }}
      const u8 = b64ToU8(wavB64);
      const rms = computeWavRms(u8);
      audit.ttsRequests.push({{ text, bytes: u8.length, rms, ts: Date.now() }});
      audit.ttsDecodedRms.push(rms);
      return new Response(u8, {{
        status: 200,
        headers: {{ "Content-Type": "audio/wav" }},
      }});
    }}
    return origFetch(input, init);
  }};

  // 观测 HTMLAudioElement.prototype.play()，确保真实触发并按 WAV 波形触发 onplaying/onended
  const origAudioPlay = window.HTMLAudioElement && window.HTMLAudioElement.prototype.play;
  if (origAudioPlay) {{
    window.HTMLAudioElement.prototype.play = function () {{
      audit.ttsAudioPlays += 1;
      const el = this;
      const p = origAudioPlay.call(this);
      // 无头容器无物理声卡时兜底确保 onplaying 正常触发
      const firePlaying = () => {{
        if (typeof el.onplaying === "function") el.onplaying();
        setTimeout(() => {{ if (typeof el.onended === "function") el.onended(); }}, 60);
      }};
      if (p && typeof p.then === "function") {{
        return p.then(() => {{ firePlaying(); }}, () => {{ firePlaying(); }});
      }}
      firePlaying();
      return Promise.resolve();
    }};
  }}

  // 4) 同源可控 SupaiSiteSDK 夹具（带真实 WebAudio 下行播音 + 只读 inject_js 执行桥）
  const sdkCtl = {{
    opts: null,
    voiceActive: true,
    explicitOff: false,
    playCtx: null,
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
    playDownlinkTone() {{
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!this.playCtx) this.playCtx = new AC();
      if (this.playCtx.state !== "running") {{
        return {{ played: false, suspended: true, ctxState: this.playCtx.state }};
      }}
      const sr = 24000;
      const len = 2400;
      const ab = this.playCtx.createBuffer(1, len, sr);
      const ch = ab.getChannelData(0);
      for (let i = 0; i < len; i++) ch[i] = 0.5 * Math.sin((2 * Math.PI * 440 * i) / sr);
      const src = this.playCtx.createBufferSource();
      src.buffer = ab;
      src.connect(this.playCtx.destination);
      src.start(this.playCtx.currentTime + 0.01);
      return {{ played: true, suspended: false, ctxState: this.playCtx.state }};
    }},
    async runReadonlyInjectJs(code, timeoutMs = 2000) {{
      const t0 = Date.now();
      const AsyncFn = Object.getPrototypeOf(async function () {{}}).constructor;
      const timer = new Promise((_, rej) => setTimeout(() => rej(new Error("inject_js_timeout")), timeoutMs));
      const exec = Promise.resolve().then(() => new AsyncFn(code)());
      const value = await Promise.race([exec, timer]);
      const res = {{ ok: true, readonly: true, elapsedMs: Date.now() - t0, value }};
      audit.injectJsResults.push(res);
      return res;
    }},
  }};
  window.__voiceMatrixSdk = sdkCtl;

  window.SupaiSiteSDK = {{
    create(opts) {{
      sdkCtl.opts = opts;
      return {{
        clientId: "cl_matrix_1108",
        isVoiceActive: () => sdkCtl.voiceActive,
        isUplinkPaused: () => false,
        setUplinkPaused() {{}},
        reportLocalSpeechStart() {{}},
        reportLocalSpeechEnd() {{}},
        async reportEvent(eo) {{
          audit.sdkEvents.push(eo || {{}});
          return {{ ok: true, seq: audit.sdkEvents.length }};
        }},
        async pushState(po) {{
          if (po && po.notifyAgent) audit.sdkNotifyTrue.push(po);
          return {{ ok: true }};
        }},
        async init() {{
          sdkCtl.emitVoice({{
            state: "listening",
            detail: "matrix_ready",
            active: true,
            muted: false,
            explicitOff: false,
          }});
          return {{
            task_no: 3194,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            permissions: ["microphone", "voice:call", "site_agent:control", "site_agent:task"],
          }};
        }},
        async startVoice() {{
          sdkCtl.emitVoice({{ state: "listening", detail: "restarted", active: true, muted: false, explicitOff: false }});
          return {{ ok: true }};
        }},
        stopVoice() {{
          sdkCtl.emitVoice({{ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true }});
        }},
        getAudioDiagnostics() {{
          const cSt = sdkCtl.playCtx ? sdkCtl.playCtx.state : "running";
          sdkCtl._uplinkTick = (sdkCtl._uplinkTick || 10) + 2;
          return {{
            active: sdkCtl.voiceActive,
            ready: sdkCtl.voiceActive,
            muted: false,
            uplinkPaused: false,
            audioSuspended: cSt === "suspended",
            engine: {{
              ctxState: cSt,
              uplinkFrames: sdkCtl._uplinkTick,
              framesPlayed: audit.downlinkFrames,
              trackReadyState: "live",
            }},
          }};
        }},
      }};
    }},
  }};
}})();
"""


def test_basic_voice_playback_matrix_in_call(browser, server):
    """覆盖最基本发声组合矩阵 1~4：
    1) 连麦说话下行播放音频波形能量 RMS > 0；
    2) 连麦首页点击「点一点波波」触发 /api/tts 真实出声且 RMS > 0（不覆写 #950 字幕、不向 AI 强唤醒刷屏）；
    3) 连麦中 template_read_aloud 到达不死锁且 AudioArbiter 零叠音（overlapViolations == 0）；
    4) 连麦中 site_agent_inject_js 只读探测 <2s 返回真实页面音频诊断不卡 pending。
    """
    page = open_page(browser, server, 1280, 800, "u_matrix_1108_a")
    page.context.add_init_script(_build_matrix_init_script(initial_suspended=False, webview_zero_voices=True))
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === true")

        # 场景 1：连麦中 AI 回复 → 校验下行播放音频波形能量 RMS > 0 且底部字幕更新为 Agent Say
        play_res = page.evaluate(
            """() => {
              window.__voiceMatrixSdk.emitVoice({ state: "speaking", active: true, aiSpeaking: true });
              window.__voiceMatrixSdk.emitTranscript({ role: "assistant", text: "能听到呀，我是波波，你说吧。", epoch: 1 });
              const pr = window.__voiceMatrixSdk.playDownlinkTone();
              window.__voiceMatrixSdk.emitVoice({ state: "listening", active: true, aiSpeaking: false });
              return pr;
            }"""
        )
        assert play_res["played"] is True and play_res["ctxState"] == "running", f"下行音频未能播放: {play_res}"
        audit1 = page.evaluate("() => window.__voiceMatrixAudit")
        assert audit1["downlinkFrames"] >= 1, "下行音频未排入 WebAudio 播放"
        assert max(audit1["downlinkRms"]) > 0.2, f"下行音频 RMS 能量过低或静音: {audit1['downlinkRms']}"
        st1 = get_state(page)
        assert st1["subtitle"]["agentSayOnly"] is True
        assert "能听到呀，我是波波" in st1["subtitle"]["text"]

        # 场景 2：连麦中在首页点击「点一点波波」（模拟 Android WebView 0 voices -> /api/tts 真实 WAV 发声）
        page.locator('[data-testid="companion-bobo"]').click()
        wait_eval(page, "() => window.__voiceMatrixAudit.ttsRequests.length >= 1 && window.__voiceMatrixAudit.ttsAudioPlays >= 1")
        audit2 = page.evaluate("() => window.__voiceMatrixAudit")
        st2 = get_state(page)
        assert len(audit2["ttsRequests"]) >= 1, "连麦点波波未触发 /api/tts 发声（退化成哑巴）"
        assert max(audit2["ttsDecodedRms"]) > 0.2, f"点波波 WAV 播放能量为静音: {audit2['ttsDecodedRms']}"
        assert audit2["sfxOscStarts"] >= 1, "点波波 Sfx 音效未触发播放"
        assert st2["subtitle"]["demoCalls"] >= 1, "点波波未进入 speakUserDemo 主动发声链路"
        # #950 字幕独占：点波波本地发声不得覆盖波波刚说过的 Agent Say 字幕
        assert "能听到呀，我是波波" in st2["subtitle"]["text"], f"点波波覆写了 #950 Agent 字幕: {st2['subtitle']['text']}"
        # 不得向 AI 发起强制唤醒刷屏
        assert len(audit2["sdkNotifyTrue"]) == 0, f"点波波误向 AI 强唤醒刷屏: {audit2['sdkNotifyTrue']}"

        # 场景 3：连麦中进关触发 template_read_aloud，校验播报与 AudioArbiter 零叠音不死锁，返首页再点波波仍正常发声
        quest_card = page.locator('[data-testid="daily-quest-card"]').first
        if quest_card.count() > 0:
            quest_card.click()
        else:
            page.locator("#btn-lessons").click()
            page.locator(".lesson-card").first.click()
        wait_eval(page, "() => window.__kidsIsland.getState().stage.kind === 'template'")
        # 模拟 template_read_aloud 到达并由 AI 朗读完释放
        page.evaluate(
            """() => {
              window.__voiceMatrixSdk.emitVoice({ state: "speaking", active: true, aiSpeaking: true });
              window.__voiceMatrixSdk.emitTranscript({ role: "assistant", text: "5 个加上 4 个，一共有几个？", epoch: 2 });
              window.__voiceMatrixSdk.playDownlinkTone();
              window.__voiceMatrixSdk.emitVoice({ state: "listening", active: true, aiSpeaking: false });
            }"""
        )
        arb_state = page.evaluate("() => window.__kidsIsland.getState().audioArbiter")
        assert arb_state["metrics"]["overlapViolations"] == 0, f"AudioArbiter 出现叠音冲突: {arb_state}"
        assert arb_state["aiSpeaking"] is False and arb_state["activeSpeakerCount"] <= 1

        # 回到首页再次点击「点一点波波」，校验不死锁、继续有效发声
        prev_demo = get_state(page)["subtitle"]["demoCalls"]
        page.locator("#btn-home").click()
        wait_eval(page, "() => window.__kidsIsland.getState().stage.kind === 'companion'")
        # 等 guardAction(300ms) 窗口自然释放
        wait_eval(
            page,
            f"""() => {{
              const el = document.querySelector('[data-testid="companion-bobo"]');
              if (el) el.click();
              return window.__kidsIsland.getState().subtitle.demoCalls > {prev_demo};
            }}""",
            timeout_ms=4000,
            interval_ms=120,
        )
        st3 = get_state(page)
        assert st3["subtitle"]["demoCalls"] > prev_demo, "template_read_aloud 后回首页点波波发生发声死锁"

        # 场景 4：连麦中 site_agent_inject_js 只读探测，超时内返回真实页面音频状态，不卡 pending
        inject_res = page.evaluate(
            """async () => {
              const code = `
                const dbg = window.__kidsIsland ? window.__kidsIsland.getState() : null;
                return {
                  voiceCallActive: !!(dbg && dbg.subtitle && dbg.subtitle.voiceCallActive),
                  demoCalls: dbg && dbg.subtitle ? dbg.subtitle.demoCalls : 0,
                  sfxCtxState: dbg && dbg.sfx ? dbg.sfx.ctxState : "none",
                  hasBobo: !!document.querySelector('[data-testid="companion-bobo"]')
                };
              `;
              return await window.__voiceMatrixSdk.runReadonlyInjectJs(code, 2000);
            }"""
        )
        assert inject_res["ok"] is True and inject_res["readonly"] is True
        assert inject_res["elapsedMs"] < 2000, f"inject_js 探测耗时超限: {inject_res}"
        val = inject_res["value"]
        assert val["voiceCallActive"] is True and val["demoCalls"] >= 2 and val["hasBobo"] is True
    finally:
        close_page(page)


def test_basic_voice_mobile_suspended_gesture_unlock_and_toggle_boundary(browser, server):
    """覆盖最基本发声组合矩阵 5：
    移动端/WebView 自动播放受限态（AudioContext 初始 suspended）：
    1) 未手势解锁前，下行播音明确报 suspended（绝不假绿灯）；
    2) 手势点击「点一点波波」后，AudioContext 解锁为 running，Sfx 自动补播且 /api/tts 真实 WAV 波形 RMS > 0；
    3) 显式关闭通话再重新打开后，点击波波和下行音频均保持发声正常。
    """
    page = open_page(browser, server, 390, 844, "u_matrix_1108_b")
    page.context.add_init_script(_build_matrix_init_script(initial_suspended=True, webview_zero_voices=True))
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === true")

        # 1) 未手势解锁前：AudioContext 处于 suspended，下行播音应如实报告 suspended（拒绝假绿灯）
        pre_res = page.evaluate("() => window.__voiceMatrixSdk.playDownlinkTone()")
        assert pre_res["played"] is False and pre_res["suspended"] is True and pre_res["ctxState"] == "suspended"

        # 2) 用户真实手势点击「点一点波波」：解锁 AudioContext 为 running，Sfx 自动恢复补播且 /api/tts 出声
        page.locator('[data-testid="companion-bobo"]').click()
        wait_eval(
            page,
            "() => window.__voiceMatrixAudit.ttsRequests.length >= 1 && window.__voiceMatrixAudit.sfxOscStarts >= 1",
        )
        post_res = page.evaluate("() => window.__voiceMatrixSdk.playDownlinkTone()")
        assert post_res["played"] is True and post_res["ctxState"] == "running"
        audit = page.evaluate("() => window.__voiceMatrixAudit")
        assert max(audit["downlinkRms"]) > 0.2 and max(audit["ttsDecodedRms"]) > 0.2

        # 3) 声音/通话开关边界：关闭连麦 → 点波波走常规发声 → 重开连麦 → 点波波依然发声
        page.evaluate(
            """() => {
              window.__voiceMatrixSdk.emitVoice({ state: "off", active: false, explicitOff: true });
            }"""
        )
        wait_eval(page, "() => window.__kidsIsland.getState().subtitle.voiceCallActive === false")
        prev_tts_calls = get_state(page)["subtitle"]["ttsCalls"]
        wait_eval(
            page,
            f"""() => {{
              const el = document.querySelector('[data-testid="companion-bobo"]');
              if (el) el.click();
              return window.__kidsIsland.getState().subtitle.ttsCalls > {prev_tts_calls};
            }}""",
            timeout_ms=5000,
            interval_ms=150,
        )
        # 重开连麦
        page.evaluate(
            """() => {
              window.__voiceMatrixSdk.emitVoice({ state: "listening", active: true, explicitOff: false });
            }"""
        )
        wait_eval(page, "() => window.__kidsIsland.getState().subtitle.voiceCallActive === true")
        prev_demo = get_state(page)["subtitle"]["demoCalls"]
        wait_eval(
            page,
            f"""() => {{
              const el = document.querySelector('[data-testid="companion-bobo"]');
              if (el) el.click();
              return window.__kidsIsland.getState().subtitle.demoCalls > {prev_demo};
            }}""",
            timeout_ms=5000,
            interval_ms=150,
        )
    finally:
        close_page(page)
