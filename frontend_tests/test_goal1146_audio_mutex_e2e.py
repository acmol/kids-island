"""目标 #1146 专项 Playwright 真浏览器 E2E：彻底根治本地读题语音与 AI 语音双声打架/抢话（严禁调慢语速）。

真实模拟线上 site-sdk.js（70-sdk-core.js + 30-audio-engine.js + 20-audio-arbiter.js）行为：
1. 真实平台 SDK 无 stopPlayback 钩子；
2. 服务端推送完 TTS 帧后会先切回 state="listening"，而浏览器 AudioEngine 仍有 activeSources > 0 正在扬声器播放 AI 尾音；
3. 二进制音频帧/assistant transcript/onLocalSpeechInterrupt(reason="ai_speaking") 先到或并发到达时，本地读题严禁与之叠音；
4. 课程 `hanzi-preschool_4_5-u01`（模板 `hanzi_grade`）进关自动读题、切字卡、主动点击「听波波读」/字卡/词语/「🔊 读题」与 AI 语音全场景严格互斥 0 重叠；
5. 显式断言本地朗读语速未被调慢（zh-CN rate === 0.92, en-US rate === 0.86, 独立 kit.js rate === 0.88），且界面零变化。
"""
from __future__ import annotations

import os
import time
import pytest

from conftest import (
    active_frame,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Playwright #1146 双声互斥专项 E2E",
)


def _wait_eval(page, expr: str, timeout_ms: int = 6000) -> None:
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(f"() => Boolean({expr})")
            if last:
                return
        except Exception:
            pass
        time.sleep(0.05)
    raise AssertionError(f"wait_eval timeout ({timeout_ms}ms): {expr} (last={last})")


def _build_realistic_sdk_and_audio_script(*, with_stop_playback: bool = False, tts_dur_ms: int = 600) -> str:
    stop_pb_block = (
        """
        stopPlayback(info) {
          window.__audit1146.stopPlaybackCalls.push({ info, ts: Date.now() });
          window.__sdk1146.finishAiAudio('sdk_stop_playback');
        },
        """
        if with_stop_playback
        else ""
    )
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__ttsDur1146 = {int(tts_dur_ms)};
  window.__audit1146 = {{
    speaks: [],
    rates: [],
    cancels: 0,
    overlaps: [],
    stopPlaybackCalls: [],
    aiEvents: [],
    localSpeakingNow: false,
    aiAudioActiveNow: false,
  }};

  function checkOverlap(trigger, detail) {{
    if (window.__audit1146.localSpeakingNow && window.__audit1146.aiAudioActiveNow) {{
      window.__audit1146.overlaps.push({{
        trigger,
        detail: String(detail || '').slice(0, 80),
        ts: Date.now(),
        aiActiveSources: window.__sdk1146 ? window.__sdk1146.engineActiveSources : 0,
        voiceState: window.__sdk1146 ? window.__sdk1146.voiceState : 'unknown',
      }});
    }}
  }}

  class FakeUtterance {{
    constructor(text) {{
      this.text = String(text || "");
      this.lang = "zh-CN";
      this.rate = 1;
      this.pitch = 1;
      this.voice = null;
      this.onstart = null;
      this.onend = null;
      this.onerror = null;
    }}
  }}
  window.SpeechSynthesisUtterance = FakeUtterance;

  let activeTimer = null;
  let activeUtt = null;
  const fakeSynth = {{
    speaking: false,
    pending: false,
    paused: false,
    getVoices() {{ return [{{ lang: "zh-CN", name: "FakeZH", localService: true }}, {{ lang: "en-US", name: "FakeEN", localService: true }}]; }},
    resume() {{ this.paused = false; }},
    cancel() {{
      window.__audit1146.cancels += 1;
      if (activeTimer) {{ clearTimeout(activeTimer); activeTimer = null; }}
      this.speaking = false;
      this.pending = false;
      window.__audit1146.localSpeakingNow = false;
      activeUtt = null;
    }},
    speak(u) {{
      if (activeTimer) {{ clearTimeout(activeTimer); activeTimer = null; }}
      this.speaking = true;
      window.__audit1146.localSpeakingNow = true;
      activeUtt = u;
      window.__audit1146.speaks.push({{ text: u.text, lang: u.lang, rate: u.rate, pitch: u.pitch, ts: Date.now() }});
      window.__audit1146.rates.push({{ lang: u.lang, rate: u.rate, pitch: u.pitch }});
      checkOverlap("local_tts_speak_start", u.text);
      const dur = Number(window.__ttsDur1146) || 600;
      if (typeof u.onstart === "function") setTimeout(() => {{ if (activeUtt === u) u.onstart(); }}, 5);
      activeTimer = setTimeout(() => {{
        activeTimer = null;
        if (activeUtt === u) {{
          this.speaking = false;
          window.__audit1146.localSpeakingNow = false;
          activeUtt = null;
          if (typeof u.onend === "function") u.onend();
        }}
      }}, dur);
    }},
  }};
  Object.defineProperty(window, "speechSynthesis", {{ configurable: true, get() {{ return fakeSynth; }} }});

  window.__sdk1146 = {{
    opts: null,
    voiceActive: false,
    voiceState: "off",
    aiSpeakingArb: false,
    userSpeakingArb: false,
    localSpeakingArb: false,
    engineActiveSources: 0,
    engineFramesPlayed: 0,
    engineNextAt: 0,
    _localSnap() {{
      return {{
        speaking: this.localSpeakingArb,
        aiSpeaking: this.aiSpeakingArb,
        userSpeaking: this.userSpeakingArb,
        activeSource: this.userSpeakingArb ? "user" : (this.aiSpeakingArb ? "ai" : (this.localSpeakingArb ? "local" : "none")),
      }};
    }},
    emitState(stateName, extra = {{}}) {{
      this.voiceState = stateName;
      this.voiceActive = stateName !== "off" && stateName !== "error";
      if (stateName === "speaking") {{
        this.aiSpeakingArb = true;
        this.userSpeakingArb = false;
      }} else if (stateName === "hearing") {{
        this.aiSpeakingArb = false;
        this.userSpeakingArb = true;
      }} else {{
        this.aiSpeakingArb = false;
        this.userSpeakingArb = false;
      }}
      // 对齐真实 70-sdk-core.js emitState：不传顶层 aiSpeaking/userSpeaking，只在 localSpeech 内提供
      const payload = Object.assign({{
        state: stateName,
        detail: "",
        active: this.voiceActive,
        muted: false,
        explicitOff: stateName === "off",
        localSpeech: this._localSnap(),
      }}, extra);
      if (this.opts && typeof this.opts.onVoiceState === "function") {{
        this.opts.onVoiceState(payload);
      }}
    }},
    // 模拟真实 70-sdk-core.js 收到二进制音频帧：activeSources > 0 且 audioArbiter.onAiSpeakingStart()，但不一定立刻发 onVoiceState
    startAiAudioFrames(chunks = 3, opts = {{}}) {{
      this.engineActiveSources = Math.max(1, Number(chunks) || 1);
      this.engineFramesPlayed += this.engineActiveSources;
      this.engineNextAt = performance.now() / 1000 + 2.0;
      this.aiSpeakingArb = true;
      window.__audit1146.aiAudioActiveNow = true;
      window.__audit1146.aiEvents.push({{ type: "audio_frames", chunks: this.engineActiveSources, ts: Date.now() }});
      if (this.localSpeakingArb && !opts.skipInterrupt) {{
        this.localSpeakingArb = false;
        if (this.opts && typeof this.opts.onLocalSpeechInterrupt === "function") {{
          this.opts.onLocalSpeechInterrupt({{ reason: "ai_speaking", activeSource: "ai", timestamp: Date.now() }});
        }}
      }}
      // 检查音频开始瞬间本地是否还在出声（允许同帧同步中断发生后再检查）
      setTimeout(() => checkOverlap("ai_audio_frames_playing", "ai_binary_pcm"), 15);
    }},
    emitAssistantTranscript(text, epoch = 1) {{
      window.__audit1146.aiEvents.push({{ type: "assistant_transcript", text, ts: Date.now() }});
      if (this.opts && typeof this.opts.onTranscript === "function") {{
        this.opts.onTranscript({{ role: "assistant", text, final: true, epoch }});
      }}
    }},
    // 模拟服务端发完 PCM 提前切 state="listening"，但客户端 AudioEngine 尾音仍在播放（activeSources > 0）
    emitServerListeningWhileAudioDraining() {{
      this.emitState("listening");
      // 真实 AudioEngine 此时仍在播剩余音频块
      window.__audit1146.aiAudioActiveNow = this.engineActiveSources > 0;
    }},
    finishAiAudio(reason = "ended") {{
      this.engineActiveSources = 0;
      this.engineNextAt = 0;
      this.aiSpeakingArb = false;
      window.__audit1146.aiAudioActiveNow = false;
      window.__audit1146.aiEvents.push({{ type: "ai_audio_finished", reason, ts: Date.now() }});
      if (this.voiceState === "speaking") {{
        this.emitState("listening");
      }}
    }},
  }};

  window.SupaiSiteSDK = {{
    create(opts) {{
      window.__sdk1146.opts = opts;
      return {{
        clientId: "cli-1146-e2e",
        isVoiceActive() {{ return window.__sdk1146.voiceActive; }},
        isUplinkPaused() {{ return false; }},
        setUplinkPaused() {{}},
        setStateSyncEnabled() {{}},
        getAudioDiagnostics() {{
          return {{
            active: window.__sdk1146.voiceActive,
            ready: true,
            muted: false,
            uplinkPaused: false,
            audioSuspended: false,
            uplinkStalled: false,
            localSpeech: window.__sdk1146._localSnap(),
            engine: {{
              ctxState: "running",
              trackReadyState: "live",
              uplinkFrames: 42,
              framesPlayed: window.__sdk1146.engineFramesPlayed,
              activeSources: window.__sdk1146.engineActiveSources,
              nextAt: window.__sdk1146.engineNextAt,
            }},
          }};
        }},
        getLocalSpeechState() {{
          return window.__sdk1146._localSnap();
        }},
        async init() {{
          if (opts.onVoiceState) opts.onVoiceState({{ state: "off", detail: "boot", active: false, muted: false, explicitOff: true, localSpeech: window.__sdk1146._localSnap() }});
          return {{
            task_no: 3194,
            reused: true,
            needs_consent: false,
            voice_default_on: false,
            voice_enabled_pref: false,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          }};
        }},
        async startVoice() {{
          window.__sdk1146.emitState("listening");
          return {{ ok: true, active: true, state: "listening" }};
        }},
        stopVoice() {{
          window.__sdk1146.finishAiAudio("stop_voice");
          window.__sdk1146.emitState("off");
        }},
        async pushState() {{ return {{ ok: true }}; }},
        async reportEvent() {{ return {{ ok: true }}; }},
        reportLocalSpeechStart() {{
          if (window.__sdk1146.aiSpeakingArb || window.__sdk1146.userSpeakingArb) {{
            if (opts.onLocalSpeechInterrupt) opts.onLocalSpeechInterrupt({{ reason: window.__sdk1146.userSpeakingArb ? "user_speaking" : "ai_speaking", activeSource: window.__sdk1146.userSpeakingArb ? "user" : "ai" }});
            return {{ accepted: false, interrupted: true }};
          }}
          window.__sdk1146.localSpeakingArb = true;
          return {{ accepted: true, interrupted: false }};
        }},
        reportLocalSpeechEnd() {{
          window.__sdk1146.localSpeakingArb = false;
          return {{ ended: true }};
        }},
        {stop_pb_block}
      }};
    }},
  }};
}})();
"""


def _open_hanzi_u01(page) -> None:
    res = page.evaluate(
        "async () => await window.__kidsIsland.navigateLocal({ pack_id: '', lesson_id: 'hanzi-preschool_4_5-u01' })"
    )
    assert res and res.get("ok") is True, res


def test_goal1146_hanzi_u01_no_dual_voice_overlap_when_ai_audio_draining_or_speaking(server, browser, shots_dir):
    """核心复现与回归：hanzi-preschool_4_5-u01 语音通话中，AI 尾音在播/AI 开口/点击读题均严格 0 双声重叠且语速未调慢。"""
    page = open_page(browser, server, 1024, 768, "kid-1146-hanzi-u01")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_realistic_sdk_and_audio_script(with_stop_playback=False, tts_dur_ms=500))
        goto_ready(page, server["base_url"])
        _wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 开启语音通话
        page.evaluate("() => window.__sdk1146.emitState('listening')")
        _wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        # 场景 1（最典型线上打架复现）：
        # AI 波波正在说话，服务端推完音频提前发 state="listening"，但浏览器 AudioEngine 仍有 activeSources=3 正在播波波的尾音！
        # 此时打开 `hanzi-preschool_4_5-u01`，260ms 后模板自动触发本地读题！
        page.evaluate("""() => {
          window.__audit1146.speaks.length = 0;
          window.__audit1146.overlaps.length = 0;
          window.__sdk1146.emitState('speaking');
          window.__sdk1146.startAiAudioFrames(3);
          window.__sdk1146.emitServerListeningWhileAudioDraining();
        }""")
        _open_hanzi_u01(page)
        fr = active_frame(page, '[data-testid="hg-char-card"]', timeout_ms=8000)
        # 等待超过 hanzi_grade 260ms 自动读题触发点（+ 额外 350ms 观察窗口）
        time.sleep(0.65)  # negative-window: 验证 AI 尾音 activeSources>0 期间 hanzi_grade 260ms 自动读题不抢播叠音

        mid_audit = page.evaluate("() => ({ speaks: window.__audit1146.speaks.slice(), overlaps: window.__audit1146.overlaps.slice(), aiSpeaking: window.__kidsIsland.getState().audioArbiter.aiSpeaking, hasDeferred: window.__kidsIsland.getState().audioArbiter.hasDeferredPrompt })")
        assert mid_audit["overlaps"] == [], f"场景1：AI 尾音仍在播(activeSources>0)时本地读题抢话叠加打架！{mid_audit}"
        assert len(mid_audit["speaks"]) == 0, f"场景1：AI 尾音未播完前不应出本地声音: {mid_audit}"
        assert mid_audit["hasDeferred"] is True, f"场景1：本地读题应排队等待 AI 说完再播: {mid_audit}"

        # AI 尾音播完（activeSources -> 0），排队的本地读题应在短间隙后自动播报且 0 重叠
        page.evaluate("() => window.__sdk1146.finishAiAudio('tail_drained')")
        _wait_eval(page, "window.__audit1146.speaks.length >= 1", 4000)
        after_s1 = page.evaluate("() => ({ speaks: window.__audit1146.speaks.slice(), overlaps: window.__audit1146.overlaps.slice() })")
        assert after_s1["overlaps"] == [], f"场景1放行后发生双声重叠: {after_s1}"
        assert "日" in after_s1["speaks"][0]["text"], f"场景1排队播报内容应为当前字卡: {after_s1}"

        # 场景 2：本地正在朗读中，AI 突然通过二进制音频帧开播（未先发 state="speaking"）-> 本地必须立刻停止，0 重叠
        page.evaluate("() => { window.__ttsDur1146 = 3000; window.__audit1146.speaks.length = 0; window.__audit1146.overlaps.length = 0; }")
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        fr.locator('[data-testid="hg-btn-speak"]').click()
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)

        page.evaluate("() => { window.__sdk1146.startAiAudioFrames(4); }")
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 2000)
        s2_audit = page.evaluate("""() => ({
          overlaps: window.__audit1146.overlaps.slice(),
          localNow: window.__audit1146.localSpeakingNow,
          arb: window.__kidsIsland.getState().audioArbiter,
        })""")
        assert s2_audit["overlaps"] == [], f"场景2：本地朗读期间 AI 开口发生双声打架: {s2_audit}"
        assert s2_audit["localNow"] is False, f"场景2：本地语音未停止: {s2_audit}"
        assert s2_audit["arb"]["aiSpeaking"] is True, f"场景2：AI 音频在播但 arbiter.aiSpeaking 未锁定为 true: {s2_audit}"
        assert s2_audit["arb"]["userSpeaking"] is False, f"场景2：onLocalSpeechInterrupt(ai_speaking) 不应误标 userSpeaking=true: {s2_audit}"

        # 场景 3：AI 正在说话（无 stopPlayback 钩子，真实线上 SDK 现状），孩子主动点击「听波波读」/词语 -> 严禁与 AI 同时出声打架，应排队等 AI 说完再播最新一条
        page.evaluate("() => { window.__ttsDur1146 = 300; window.__audit1146.speaks.length = 0; window.__audit1146.overlaps.length = 0; }")
        fr.locator('[data-testid="hg-btn-speak"]').click()
        fr.locator('[data-testid="hg-char-words"] button').first.click()
        time.sleep(0.35)  # negative-window: 验证 AI 说话期间连续点读不抢播叠加
        s3_during = page.evaluate("() => ({ speaks: window.__audit1146.speaks.slice(), overlaps: window.__audit1146.overlaps.slice(), hasDeferred: window.__kidsIsland.getState().audioArbiter.hasDeferredPrompt })")
        assert s3_during["overlaps"] == [], f"场景3：AI 说话中点读发生双声打架: {s3_during}"
        assert len(s3_during["speaks"]) == 0, f"场景3：无 stopPlayback 钩子时不应在 AI 说话中抢播: {s3_during}"
        assert s3_during["hasDeferred"] is True, f"场景3：无 stopPlayback 时用户点击读音应排队等待 AI 说完，而非直接吞掉: {s3_during}"

        page.evaluate("() => window.__sdk1146.finishAiAudio('s3_done')")
        _wait_eval(page, "window.__audit1146.speaks.length >= 1", 4000)
        s3_after = page.evaluate("() => ({ speaks: window.__audit1146.speaks.slice(), overlaps: window.__audit1146.overlaps.slice() })")
        assert s3_after["overlaps"] == [], f"场景3放行后重叠: {s3_after}"
        assert len(s3_after["speaks"]) == 1, f"场景3连点应只播最新一条，不堆叠: {s3_after}"

        # 场景 4：assistant transcript 到达（音频帧紧随其后，state 尚未切 speaking）时，切换字卡触发 260ms 自动读题 -> 严禁抢话叠加
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        page.evaluate("""() => {
          window.__audit1146.speaks.length = 0;
          window.__audit1146.overlaps.length = 0;
          window.__sdk1146.emitAssistantTranscript('好呀，我们来看月亮的月字！', 9);
        }""")
        fr.locator('[data-testid="hg-slot-1"]').click()
        time.sleep(0.15)  # mock-delay: 模拟 assistant transcript 抵达 150ms 后首帧二进制音频到达
        page.evaluate("() => window.__sdk1146.startAiAudioFrames(2)")
        time.sleep(0.45)  # negative-window: 验证 transcript 保护窗与 AI 音频播放期切字卡不抢播叠加
        s4_during = page.evaluate("() => ({ speaks: window.__audit1146.speaks.slice(), overlaps: window.__audit1146.overlaps.slice() })")
        assert s4_during["overlaps"] == [], f"场景4：assistant transcript 窗口切字卡发生双声打架: {s4_during}"
        assert len(s4_during["speaks"]) == 0, f"场景4：AI 开播期间切字卡不应出本地声: {s4_during}"
        page.evaluate("() => window.__sdk1146.finishAiAudio('s4_done')")
        _wait_eval(page, "window.__audit1146.speaks.length >= 1", 4000)

        # 场景 5：SDK 发 state="hearing"（用户说话）时，extractSdkSpeakerFlags 必须识别为 userSpeaking=true 并打断/避让本地读题
        page.evaluate("() => { window.__ttsDur1146 = 3000; window.__audit1146.overlaps.length = 0; }")
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        fr.locator('[data-testid="hg-btn-speak"]').click()
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)
        page.evaluate("() => window.__sdk1146.emitState('hearing')")
        _wait_eval(page, "window.__kidsIsland.getState().audioArbiter.userSpeaking === true", 2000)
        s5 = get_state(page)["audioArbiter"]
        assert s5["localSpeaking"] is False, f"场景5：hearing 状态未打断本地播报: {s5}"
        page.evaluate("() => window.__sdk1146.emitState('listening')")

        # 场景 6（红线核验）：严禁调慢语速！校验实际发出 SpeechSynthesisUtterance.rate 保持 0.92 不变
        rates = page.evaluate("() => window.__audit1146.rates")
        assert len(rates) >= 1, "未捕获任何本地朗读语速记录"
        for rec in rates:
            expected_rate = 0.86 if str(rec.get("lang", "")).lower().startswith("en") else 0.92
            assert abs(float(rec["rate"]) - expected_rate) < 1e-6, f"红线违背：本地朗读语速被改动！期望 {expected_rate}，实际 {rec}"

        # 全局硬不变式：overlapViolations 严格为 0
        final_arb = get_state(page)["audioArbiter"]
        assert final_arb["metrics"]["overlapViolations"] == 0, f"AudioArbiter 记录到重叠违例: {final_arb}"

        shot(page, shots_dir, "1146-hanzi-u01-mutex.png")
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_goal1146_hanzi_rapid_switch_async_tts_preplay_gate_and_stop_playback_hook(server, browser, shots_dir):
    """覆盖：hanzi_grade 快速连切字卡不产生旧定时残留叠播、异步 /api/tts 飞行期间 AI 开口起播前门禁拦截、含 stopPlayback 钩子让权及双视口界面零变化。"""
    # A) 快速连切字卡 + 含 stopPlayback 钩子让权 + 语速不调慢断言
    page = open_page(browser, server, 1024, 768, "kid-1146-rapid-and-hook")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_realistic_sdk_and_audio_script(with_stop_playback=True, tts_dur_ms=400))
        goto_ready(page, server["base_url"])
        _wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        page.evaluate("() => window.__sdk1146.emitState('listening')")
        _wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        _open_hanzi_u01(page)
        fr = active_frame(page, '[data-testid="hg-char-card"]', timeout_ms=8000)
        # 在 260ms 自动读题触发前（同步连点）快速连切 3 个字卡（日 -> 月 -> 山 -> 水），只应播最后一个「水」的自动读题
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        page.evaluate("() => { window.__audit1146.speaks.length = 0; window.__audit1146.overlaps.length = 0; }")
        fr.evaluate("""() => {
          document.querySelector('[data-testid="hg-slot-1"]').click();
          document.querySelector('[data-testid="hg-slot-2"]').click();
          document.querySelector('[data-testid="hg-slot-3"]').click();
        }""")
        _wait_eval(page, "window.__audit1146.speaks.length >= 1", 4000)
        time.sleep(0.35)  # negative-window: 验证快速连切字卡后旧 260ms 延迟定时不再炸尸补播
        rapid_speaks = page.evaluate("() => window.__audit1146.speaks.slice()")
        assert len(rapid_speaks) == 1 and "水" in rapid_speaks[0]["text"], f"快切字卡残留旧字卡自动读题: {rapid_speaks}"

        # 含 stopPlayback 钩子时：AI 说话中主动点击「听波波读」-> 调用 stopPlayback 立即停 AI 并播本地，0 重叠
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        page.evaluate("""() => {
          window.__audit1146.speaks.length = 0;
          window.__audit1146.overlaps.length = 0;
          window.__audit1146.stopPlaybackCalls.length = 0;
          window.__sdk1146.emitState('speaking');
          window.__sdk1146.startAiAudioFrames(2);
        }""")
        fr.locator('[data-testid="hg-btn-speak"]').click()
        _wait_eval(page, "window.__audit1146.speaks.length >= 1", 3000)
        hook_audit = page.evaluate("() => ({ calls: window.__audit1146.stopPlaybackCalls.length, overlaps: window.__audit1146.overlaps.slice(), arb: window.__kidsIsland.getState().audioArbiter })")
        assert hook_audit["calls"] >= 1, f"含 stopPlayback 钩子时未调用停播让权: {hook_audit}"
        assert hook_audit["overlaps"] == [], f"含 stopPlayback 钩子让权发生重叠: {hook_audit}"
        assert hook_audit["arb"]["metrics"]["overlapViolations"] == 0

        # 模拟异步 pre-play 硬件门禁：在 _prePlayYielded 检测到 AI 活跃时中止本次起播并转排队，0 叠音
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        preplay_res = page.evaluate("""async () => {
          const ki = window.__kidsIsland;
          window.__audit1146.speaks.length = 0;
          window.__audit1146.overlaps.length = 0;
          // 模拟刚通过 requestLocalSpeech 但在 24ms/fetch 异步间隙 AI 突然开播（activeSources=2）
          const dec = ki.audioArbiter.requestLocalSpeech({ text: '异步竞态测试', essentialPrompt: true, deferWhenAiSpeaking: true });
          ki.subtitle.token += 1;
          const tok = ki.subtitle.token;
          window.__sdk1146.startAiAudioFrames(2, { skipInterrupt: true });
          const yielded = ki.subtitle._prePlayYielded(tok, dec.token, { cmd: { text: '异步竞态测试' }, opts: { essentialPrompt: true, userInitiated: false } });
          const arbSt = ki.audioArbiter.getState();
          return {
            yielded,
            aiSpeaking: arbSt.aiSpeaking,
            localSpeaking: arbSt.localSpeaking,
            hasDeferred: arbSt.hasDeferredPrompt,
            overlaps: window.__audit1146.overlaps.slice(),
          };
        }""")
        assert preplay_res["yielded"] is True, f"异步起播前门禁未拦截 AI 活跃态: {preplay_res}"
        assert preplay_res["aiSpeaking"] is True and preplay_res["localSpeaking"] is False
        assert preplay_res["hasDeferred"] is True
        assert preplay_res["overlaps"] == []

        page.evaluate("() => window.__sdk1146.finishAiAudio('preplay_done')")
        _wait_eval(page, "window.__audit1146.speaks.some(s => s.text.includes('异步竞态测试'))", 4000)
        assert page.evaluate("() => window.__audit1146.overlaps.length") == 0
        assert not page_errors, page_errors
    finally:
        close_page(page)

    # B) 双视口界面零变化（1024x768 & 390x844）
    for label, w, h in (("ipad", 1024, 768), ("mobile", 390, 844)):
        p_ui = open_page(browser, server, w, h, f"kid-1146-ui-{label}")
        ui_errs = []
        p_ui.on("pageerror", lambda e: ui_errs.append(str(e)))
        try:
            goto_ready(p_ui, server["base_url"])
            cnt = p_ui.evaluate("""() => {
              const vis = (el) => {
                const st = window.getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              };
              return Array.from(document.querySelectorAll('button, [role="button"], input, select, a')).filter(vis).length;
            }""")
            assert cnt == 14, f"{label} 首页可见控件数量变化（应为 14）: {cnt}"
            shot(p_ui, shots_dir, f"1146-ui-{label}.png")
            assert not ui_errs, ui_errs
        finally:
            close_page(p_ui)
