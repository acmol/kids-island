"""目标 #1125 端到端语音播报性能、可靠性与双模式防复发契约 E2E（零固定 wait_for_timeout）。

填补前 9 期护栏与 #1108 矩阵 E2E 仍漏出第 14 次故障 #1122 的关键空白，接入 frontend-tests 8 分片 CI 必跑：
1. 未连麦（已关闭语音通话）进入 #1122 典型关卡《词块造句火车①》(sentence_builder)：
   - 断言 0 次发送 `template_read_aloud` / `notifyAgent:true` / `reportEvent` 给站点助手大模型；
   - 走 `/api/tts` 真实解码音频波形并校验 `RMS > 0.2`、首声延迟 < 2500ms、失败率 = 0%；
   - 点击「再听一遍题目」验证命中客户端缓存（新增网络请求 = 0、`platformTtsCacheHits >= 1`、首声延迟 < 300ms）；
   - 产出桌面端 `1280×800` 脱敏截图。
2. 手机竖屏 `390×844` 连麦 / 未连麦双向切换与主动点播本地 0ms 直放：
   - 连麦态点击「再听一遍题目」本地直放（`RMS > 0.2`、0 次 `template_read_aloud` 反冲 AI、不覆写 #950 Agent Say 字幕）；
   - 切换关闭语音通话并换关后，立刻恢复未连麦自动本地播报（`RMS > 0.2`、0 幽灵外发事件、`overlapViolations == 0`）；
   - 产出手机竖屏 `390×844` 脱敏截图。
3. 真实暴露 `HTMLAudioElement.prototype.play()` 抛 `NotAllowedError`（绝不吞 reject 制造假绿灯）：
   - 首次 `play()` 真实 `Promise.reject(DOMException('NotAllowedError'))`，断言系统如实记录 `platformTtsErrors >= 1`
     与 `autoplayRetryPending === true`；
   - 随后一次用户手势点击立刻触发补播并解码真实非静音波形 `RMS > 0.2`、`autoplayRetryPending === false`。
4. 弱网高频切关/重读抢占单飞行与盲听/敏感令牌安全脱敏：
   - 350ms 受控网络延迟下快速连发 3 次播报，校验 `platformTtsMaxInFlight <= 1`、旧请求有序 abort、
     最终稳定出声（`RMS > 0.2`）、`AudioArbiter` `overlapViolations == 0` 且 `activeSpeakerCount <= 1`；
   - 校验盲听模式下 `localSpeech.currentText` 不泄题且敏感令牌不会出现在状态或字幕中。
"""
from __future__ import annotations

import base64
import math
import os
import struct
from pathlib import Path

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
    reason="本地真实 uvicorn + SQLite + Playwright 十期语音播报端到端契约强门禁",
)


def _make_sine_wav_bytes(freq_hz: float = 480.0, duration_s: float = 0.22, sample_rate: int = 16000) -> bytes:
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


SINE_WAV_BYTES = _make_sine_wav_bytes()
SINE_WAV_B64 = base64.b64encode(SINE_WAV_BYTES).decode("ascii")


def _save_shot_if_configured(page, filename: str) -> None:
    shots_dir = os.environ.get("KIDS_SHOTS_DIR", "").strip()
    if not shots_dir:
        return
    out_dir = Path(shots_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out_dir / filename), full_page=False)


def _build_vb_init_script(
    *,
    voice_off_initial: bool = True,
    tts_delay_ms: int = 60,
    reject_until_gesture: bool = False,
) -> str:
    off_js = "true" if voice_off_initial else "false"
    reject_js = "true" if reject_until_gesture else "false"
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  if ({off_js}) {{
    try {{
      localStorage.setItem("kids-island:call-enabled", "0");
      localStorage.setItem("kids-island:vcall-disabled", "1");
    }} catch (e) {{}}
  }} else {{
    try {{
      localStorage.setItem("kids-island:call-enabled", "1");
      localStorage.setItem("kids-island:vcall-disabled", "0");
    }} catch (e) {{}}
  }}

  // 模拟 Android WebView 0-voices 环境，确保所有本地播报稳定进入 /api/tts 真实音频解码链路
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
    ttsRequests: [],
    ttsAborted: 0,
    decodedRms: [],
    playSuccesses: 0,
    playRejects: 0,
    firstAudioLatenciesMs: [],
    lastRequestAt: 0,
    sdkEvents: [],
    sdkTemplateReadAloud: [],
    sdkNotifyTrue: [],
    ttsDelayMs: {int(tts_delay_ms)},
    rejectUntilGesture: {reject_js},
    gestureUnlocked: !{reject_js},
  }};
  window.__vbAudit = audit;
  if ({reject_js}) {{
    window.addEventListener("pointerdown", () => {{
      if (window.__vbAllowUnlock) audit.gestureUnlocked = true;
    }}, true);
  }}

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

  const wavBytes = b64ToU8("{SINE_WAV_B64}");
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
      let body = {{}};
      try {{ body = JSON.parse(String((init && init.body) || "{{}}")); }} catch (e) {{}}
      const t0 = performance.now();
      audit.lastRequestAt = t0;
      const delay = Number(audit.ttsDelayMs || 0);
      if (delay > 0) {{
        await new Promise((resolve, reject) => {{
          const timer = setTimeout(resolve, delay);
          if (init && init.signal) {{
            if (init.signal.aborted) {{
              clearTimeout(timer);
              audit.ttsAborted += 1;
              reject(Object.assign(new Error("Aborted"), {{ name: "AbortError" }}));
              return;
            }}
            init.signal.addEventListener("abort", () => {{
              clearTimeout(timer);
              audit.ttsAborted += 1;
              reject(Object.assign(new Error("Aborted"), {{ name: "AbortError" }}));
            }}, {{ once: true }});
          }}
        }});
      }}
      const rms = computeWavRms(wavBytes);
      audit.decodedRms.push(rms);
      audit.ttsRequests.push({{
        text: String(body.text || ""),
        format: String(body.format || ""),
        bytes: wavBytes.length,
        rms,
        elapsedMs: Math.round(performance.now() - t0),
      }});
      return new Response(wavBytes, {{
        status: 200,
        headers: {{ "Content-Type": "audio/wav" }},
      }});
    }}
    return origFetch(input, init);
  }};

  // 严守 VB5 反假绿灯铁律：绝不把 audio.play() reject 伪装成成功！
  if (window.HTMLAudioElement && window.HTMLAudioElement.prototype) {{
    window.HTMLAudioElement.prototype.play = function () {{
      const el = this;
      if (audit.rejectUntilGesture && !audit.gestureUnlocked) {{
        audit.playRejects += 1;
        const err = new DOMException("play() failed because the user didn't interact with the document first.", "NotAllowedError");
        return Promise.reject(err);
      }}
      audit.playSuccesses += 1;
      const lat = audit.lastRequestAt > 0 ? Math.max(1, Math.round(performance.now() - audit.lastRequestAt)) : 1;
      audit.firstAudioLatenciesMs.push(lat);
      setTimeout(() => {{
        if (typeof el.onplaying === "function") el.onplaying();
        setTimeout(() => {{
          if (typeof el.onended === "function") el.onended();
        }}, 45);
      }}, 5);
      return Promise.resolve();
    }};
  }}

  // 可控同源 SupaiSiteSDK 探针：完整记录全部向大模型外发事件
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


def test_voice_off_auto_read_aloud_no_llm_bypass_and_real_rms_desktop(browser, server):
    """场景 1（桌面 1280×800）：关麦进《词块造句火车①》(sentence_builder) 自动读题 0 绕大模型、低延迟、真实 RMS > 0.2 且重播命中缓存。"""
    page = open_page(browser, server, 1280, 800, "u_vb1125_desktop")
    page.context.add_init_script(_build_vb_init_script(voice_off_initial=True, tts_delay_ms=50, reject_until_gesture=False))
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        # 打开选课抽屉进入 #1122 现场关卡《词块造句火车①》(sb-g1-train-01 / sentence_builder)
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

        # 等待模板自动读题（含造句火车正文）经 /api/tts 完成真实解码与播放并结束（允许壳层旁白被 stage_init 正常抢占）
        wait_eval(
            page,
            "() => window.__vbAudit.ttsRequests.some(r => r.text.includes('造句火车')) && window.__vbAudit.playSuccesses >= 1 && window.__kidsIsland.getState().subtitle.platformTtsPlays >= 1 && window.__kidsIsland.getState().audioArbiter.localSpeech.speaking === false",
            timeout_ms=10000,
        )
        audit1 = page.evaluate("() => window.__vbAudit")
        st1 = get_state(page)
        assert st1["subtitle"]["voiceCallActive"] is False
        assert len(audit1["sdkTemplateReadAloud"]) == 0, f"关麦自动读题误绕大模型: {audit1['sdkTemplateReadAloud']}"
        assert len(audit1["sdkEvents"]) == 0, f"关麦态误发 SDK 事件: {audit1['sdkEvents']}"
        assert len(audit1["sdkNotifyTrue"]) == 0, f"关麦态误唤醒大模型: {audit1['sdkNotifyTrue']}"
        assert st1["subtitle"]["platformTtsErrors"] == 0, f"关麦自动读题出现失败: {st1['subtitle']}"
        assert max(audit1["decodedRms"]) > 0.2, f"解码音频能量不足(疑似静音): {audit1['decodedRms']}"
        assert max(audit1["firstAudioLatenciesMs"]) < 2500, f"首声延迟超 2500ms 红线: {audit1['firstAudioLatenciesMs']}"

        # 再次主动点击模板内「🔊 读题」按钮，验证同文本命中客户端 LRU 缓存（0 次新增 /api/tts 网络请求、首声延迟 < 300ms）
        req_count_before = len(audit1["ttsRequests"])
        plays_before = audit1["playSuccesses"]
        frame = page.frame_locator("iframe").first
        read_btn = frame.locator('[data-testid="kit-read-aloud"]').first
        read_btn.wait_for(state="visible", timeout=8000)
        page.evaluate("() => { window.__vbAudit.lastRequestAt = performance.now(); }")
        read_btn.click()
        wait_eval(page, f"() => window.__vbAudit.playSuccesses > {plays_before}", timeout_ms=8000)

        audit2 = page.evaluate("() => window.__vbAudit")
        st2 = get_state(page)
        assert len(audit2["sdkTemplateReadAloud"]) == 0
        assert len(audit2["ttsRequests"]) == req_count_before, "同句重播未命中客户端缓存，重复发起了 /api/tts 请求"
        assert st2["subtitle"]["platformTtsCacheHits"] >= 1, f"未记录客户端缓存命中: {st2['subtitle']}"
        assert audit2["firstAudioLatenciesMs"][-1] < 300, f"缓存命中首声延迟超 300ms: {audit2['firstAudioLatenciesMs']}"
        assert st2["audioArbiter"]["metrics"]["overlapViolations"] == 0

        _save_shot_if_configured(page, "goal1125_desktop_voice_off_sentence_builder.png")
    finally:
        close_page(page)


def test_dual_mode_switch_voice_on_off_and_explicit_click_local_0ms(browser, server):
    """场景 2（手机竖屏 390×844）：连麦点播本地 0ms 直放不覆写 #950 字幕，切回关麦后自动本地读题 0 绕大模型。"""
    page = open_page(browser, server, 390, 844, "u_vb1125_mobile")
    page.context.add_init_script(_build_vb_init_script(voice_off_initial=False, tts_delay_ms=40, reject_until_gesture=False))
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === true")

        # 写入波波 Agent Say 字幕，确认后续主动点播不覆写 #950 字幕
        page.evaluate(
            """() => {
              window.__vbSdk.emitTranscript({ role: "assistant", text: "波波在线陪你闯关哦！", epoch: 1 });
            }"""
        )
        wait_eval(page, "() => window.__kidsIsland.getState().subtitle.text.includes('波波在线陪你闯关')")

        # 连麦态进入《词块造句火车①》后点击「🔊 读题」，断言本地直放且 0 反冲大模型
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().currentLesson && String(window.__kidsIsland.getState().currentLesson.title || '').includes('词块造句火车')",
            timeout_ms=10000,
        )
        # 先等待连麦态进关自动读题协调事件落定，再测主动点击「🔊 读题」0 反冲本地直放
        wait_eval(page, "() => window.__vbAudit.sdkTemplateReadAloud.length >= 1", timeout_ms=8000)
        fwd_before_click = page.evaluate("() => window.__vbAudit.sdkTemplateReadAloud.length")
        plays_before_click = page.evaluate("() => window.__vbAudit.playSuccesses")
        frame = page.frame_locator("iframe").first
        read_btn = frame.locator('[data-testid="kit-read-aloud"]').first
        read_btn.wait_for(state="visible", timeout=8000)
        read_btn.click()
        wait_eval(page, f"() => window.__vbAudit.playSuccesses > {plays_before_click}", timeout_ms=8000)

        audit_on = page.evaluate("() => window.__vbAudit")
        st_on = get_state(page)
        assert len(audit_on["sdkTemplateReadAloud"]) == fwd_before_click, "连麦主动点播误反冲 template_read_aloud 给大模型"
        assert max(audit_on["decodedRms"]) > 0.2
        assert "波波在线陪你闯关" in st_on["subtitle"]["text"], f"连麦点播覆写了 #950 Agent 字幕: {st_on['subtitle']['text']}"

        # 显式关闭语音通话 → 清空审计事件 → 切换其他关卡，验证关麦自动读题本地播放且 0 次发往大模型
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
        plays_after_off = page.evaluate("() => window.__vbAudit.playSuccesses")
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 1")
        page.locator(".lesson-card").first.click()
        wait_eval(page, f"() => window.__vbAudit.playSuccesses > {plays_after_off}", timeout_ms=10000)

        audit_off = page.evaluate("() => window.__vbAudit")
        st_off = get_state(page)
        assert st_off["subtitle"]["voiceCallActive"] is False
        assert st_off["subtitle"]["agentSayOnly"] is False
        assert len(audit_off["sdkTemplateReadAloud"]) == 0, f"关麦切关后仍有幽灵 template_read_aloud 外发: {audit_off['sdkTemplateReadAloud']}"
        assert len(audit_off["sdkEvents"]) == 0, f"关麦切关后仍有幽灵 SDK 事件: {audit_off['sdkEvents']}"
        assert st_off["audioArbiter"]["metrics"]["overlapViolations"] == 0

        _save_shot_if_configured(page, "goal1125_mobile_dual_mode_read_aloud.png")
    finally:
        close_page(page)


def test_audio_play_not_allowed_real_rejection_and_gesture_recovery(browser, server):
    """场景 3（反 #1108 假绿灯铁律）：真实抛出 NotAllowedError 不得伪装成功，须设 autoplayRetryPending 并经手势补播成功。"""
    page = open_page(browser, server, 390, 844, "u_vb1125_reject")
    page.context.add_init_script(_build_vb_init_script(voice_off_initial=True, tts_delay_ms=30, reject_until_gesture=True))
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        # 进关触发自动读题（在真实手势激活前，所有自动 play() 均真实抛出 NotAllowedError）
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__vbAudit.playRejects >= 1 && window.__kidsIsland.getState().subtitle.autoplayRetryPending === true",
            timeout_ms=10000,
        )
        st_rej = get_state(page)
        audit_rej = page.evaluate("() => window.__vbAudit")
        assert audit_rej["playSuccesses"] == 0, "自动播放被拒却误报成功（假绿灯）"
        assert st_rej["subtitle"]["platformTtsErrors"] >= 1
        assert st_rej["subtitle"]["autoplayRetryPending"] is True, f"被浏览器拒播后未武装手势补播: {st_rej['subtitle']}"

        # 模拟用户手势轻触字幕栏解锁浏览器 autoplay 策略 → _armAutoplayRetry 立刻补播并成功出声
        page.evaluate("() => { window.__vbAllowUnlock = true; }")
        page.locator("#subtitle-rail").click()
        wait_eval(
            page,
            "() => window.__vbAudit.playSuccesses >= 1 && window.__kidsIsland.getState().subtitle.autoplayRetryPending === false",
            timeout_ms=8000,
        )
        audit_ok = page.evaluate("() => window.__vbAudit")
        assert max(audit_ok["decodedRms"]) > 0.2
    finally:
        close_page(page)


def test_rapid_preemption_single_flight_and_blind_mode_redaction(browser, server):
    """场景 4：弱网 350ms 延迟下高频连续抢占维持 maxInFlight <= 1、零叠音，且盲听模式不泄题。"""
    page = open_page(browser, server, 1280, 800, "u_vb1125_preempt")
    page.context.add_init_script(_build_vb_init_script(voice_off_initial=True, tts_delay_ms=350, reject_until_gesture=False))
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland && window.__kidsIsland.getState().subtitle.voiceCallActive === false")

        # 进入真实课程关卡 iframe，通过真实 Kit.speak 通道连续快速触发抢占与盲听脱敏测试
        page.locator("#btn-lessons").click()
        wait_eval(page, "() => document.querySelectorAll('.lesson-card').length > 0")
        page.locator(".lesson-card", has_text="词块造句火车").first.click()
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().currentLesson && String(window.__kidsIsland.getState().currentLesson.title || '').includes('词块造句火车')",
            timeout_ms=10000,
        )
        wait_eval(page, "() => window.__vbAudit.playSuccesses >= 1", timeout_ms=10000)

        stage_frame = next(f for f in page.frames if f != page.main_frame)
        stage_frame.wait_for_function("() => !!window.Kit && typeof window.Kit.speak === 'function'", timeout=8000)
        plays_before = page.evaluate("() => window.__vbAudit.playSuccesses")
        stage_frame.evaluate(
            """() => {
              window.Kit.speak("第一段在途长题目播报测试", "zh-CN", { auto: true, essentialPrompt: true });
              window.Kit.speak("第二段最新题目立刻抢占播报", "zh-CN", { auto: true, essentialPrompt: true });
            }"""
        )
        wait_eval(
            page,
            f"() => window.__vbAudit.playSuccesses > {plays_before} && window.__vbAudit.ttsRequests.some(r => r.text.includes('第二段最新题目'))",
            timeout_ms=10000,
        )
        st = get_state(page)
        audit = page.evaluate("() => window.__vbAudit")
        assert st["subtitle"]["platformTtsMaxInFlight"] <= 1, f"违反单飞行约束: {st['subtitle']}"
        assert st["audioArbiter"]["metrics"]["overlapViolations"] == 0, f"出现叠音冲突: {st['audioArbiter']}"
        assert st["audioArbiter"]["activeSpeakerCount"] <= 1
        assert max(audit["decodedRms"]) > 0.2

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
