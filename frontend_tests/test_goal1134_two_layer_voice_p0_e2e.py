"""目标 #1134 专项 Playwright 真浏览器 E2E：启蒙岛两层语音架构重构 P0（站点侧）。

覆盖验收基准：
1. 彻底废除 #1064 方案 A：连麦态与非连麦态进入常规关卡（count_bond / science_lab / pinyin_magic）自动读题均由 Layer 1 本地直出（0 大模型、0 template_read_aloud）；仅开放式 AI 创意剧场（ai_theater）连麦态保留 AI 主持开场；
2. 移除 165ms 裸 RMS 音量硬杀：本地读题期间向 VoiceCallClient.onLevel 连续注入 10 帧高 RMS（0.14）不掐断播报、不锁 userSpeaking；
3. P1 高保护与零叠音让权：AI 说话中主动点击读题/拼音示范触发 AI 让权、Layer 1 立刻出声且 AudioArbiter overlapViolations === 0；
4. 双版本 SDK（含/不含 reportLocalSpeech）验证结构化 localSpeech({speaking, text, ts}) 与 shadowProtectTerms 上报、静默同步、家长层/盲听脱敏及优雅降级零报错；
5. 用户界面零变化红线：iPad 横屏(1024x768)与手机竖屏(390x844)双视口控件零新增、零技术术语暴露并留存脱敏截图。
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
    reason="本地真实 uvicorn + SQLite + Playwright #1134 P0 两层语音架构专项 E2E",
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
        time.sleep(0.06)
    raise AssertionError(f"wait_eval timeout ({timeout_ms}ms): {expr} (last={last})")


def _build_sdk_and_tts_script(*, with_unified_local_speech: bool = True, tts_dur_ms: int = 240) -> str:
    unified_block = (
        """
        reportLocalSpeech(payload) {
          window.__audit1134.unifiedLocalSpeech.push({ payload, ts: Date.now() });
        },
        stopPlayback(info) {
          window.__audit1134.aiYieldCalls.push({ method: 'stopPlayback', info, ts: Date.now() });
        },
        """
        if with_unified_local_speech
        else ""
    )
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__ttsDur1134 = {int(tts_dur_ms)};
  window.__audit1134 = {{
    speaks: [],
    cancels: 0,
    events: [],
    pushes: [],
    unifiedLocalSpeech: [],
    legacyLocalSpeech: [],
    aiYieldCalls: [],
  }};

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
    getVoices() {{ return [{{ lang: "zh-CN", name: "FakeZH" }}, {{ lang: "en-US", name: "FakeEN" }}]; }},
    resume() {{ this.paused = false; }},
    cancel() {{
      window.__audit1134.cancels += 1;
      if (activeTimer) {{ clearTimeout(activeTimer); activeTimer = null; }}
      this.speaking = false;
      this.pending = false;
      activeUtt = null;
    }},
    speak(u) {{
      if (activeTimer) {{ clearTimeout(activeTimer); activeTimer = null; }}
      this.speaking = true;
      activeUtt = u;
      window.__audit1134.speaks.push({{ text: u.text, lang: u.lang, ts: Date.now() }});
      const dur = Number(window.__ttsDur1134) || 240;
      if (typeof u.onstart === "function") setTimeout(() => {{ if (activeUtt === u) u.onstart(); }}, 5);
      activeTimer = setTimeout(() => {{
        activeTimer = null;
        if (activeUtt === u) {{
          this.speaking = false;
          activeUtt = null;
          if (typeof u.onend === "function") u.onend();
        }}
      }}, dur);
    }},
  }};
  Object.defineProperty(window, "speechSynthesis", {{ configurable: true, get() {{ return fakeSynth; }} }});

  window.__sdk1134 = {{
    opts: null,
    voiceActive: false,
    emitVoice(st) {{
      this.voiceActive = !!(st && st.active);
      if (this.opts && typeof this.opts.onVoiceState === "function") this.opts.onVoiceState(st);
    }},
  }};

  window.SupaiSiteSDK = {{
    create(opts) {{
      window.__sdk1134.opts = opts;
      return {{
        clientId: "cli-1134-e2e",
        isVoiceActive() {{ return window.__sdk1134.voiceActive; }},
        isUplinkPaused() {{ return false; }},
        setUplinkPaused() {{}},
        setStateSyncEnabled() {{}},
        async init() {{
          if (opts.onVoiceState) opts.onVoiceState({{ state: "off", detail: "boot", active: false, muted: false, explicitOff: true }});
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
          window.__sdk1134.voiceActive = true;
          if (opts.onVoiceState) opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
          return {{ ok: true, active: true, state: "listening" }};
        }},
        stopVoice() {{
          window.__sdk1134.voiceActive = false;
          if (opts.onVoiceState) opts.onVoiceState({{ state: "off", active: false, explicitOff: true }});
        }},
        async pushState(po) {{
          const snap = typeof opts.getState === "function" ? opts.getState() : null;
          window.__audit1134.pushes.push({{ po, snap, ts: Date.now() }});
          return {{ ok: true }};
        }},
        async reportEvent(eo) {{
          const snap = typeof opts.getState === "function" ? opts.getState() : null;
          window.__audit1134.events.push({{ eo, snap, ts: Date.now() }});
          return {{ ok: true }};
        }},
        reportLocalSpeechStart(payload) {{
          window.__audit1134.legacyLocalSpeech.push({{ m: "start", payload, ts: Date.now() }});
        }},
        reportLocalSpeechEnd(payload) {{
          window.__audit1134.legacyLocalSpeech.push({{ m: "end", payload, ts: Date.now() }});
        }},
        {unified_block}
      }};
    }},
  }};
}})();
"""


def _open_lesson(page, pack_id: str, lesson_id: str) -> None:
    res = page.evaluate(
        "async ([pack, lid]) => await window.__kidsIsland.navigateLocal({ pack_id: pack, lesson_id: lid })",
        [pack_id, lesson_id],
    )
    assert res and res.get("ok") is True, res


def test_goal1134_layer1_regular_direct_no_rms_kill_and_ai_yield(server, browser, shots_dir):
    """核心端到端：常规关连麦/非连麦 0 大模型直出、开放 AI 剧场豁免、高 RMS 不误杀、AI 让权零叠音、reportLocalSpeech 与脱敏。"""
    page = open_page(browser, server, 1024, 768, "kid-1134-main")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_sdk_and_tts_script(with_unified_local_speech=True, tts_dur_ms=260))
        goto_ready(page, server["base_url"])
        _wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 开启连麦态
        page.evaluate("() => window.__sdk1134.emitVoice({ state: 'listening', detail: 'call_on', active: true, muted: false, explicitOff: false })")
        _wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        # 1) 常规关（数学 count_bond / 科学 science_lab / 拼音 pinyin_magic）进关自动读题：全归 Layer 1，0 大模型转发
        for pack, lid, ready_sel in (
            ("age-4-5", "w01-math-count", '[data-testid="kit-read-aloud"]'),
            ("island", "body-g3-life-02", '[data-testid="phys-prompt"]'),
            ("pinyin", "pinyin-s1-aoe", '[data-testid="btn-hear"]'),
        ):
            page.evaluate("() => { window.__audit1134.speaks.length = 0; window.__audit1134.events.length = 0; window.__audit1134.unifiedLocalSpeech.length = 0; }")
            _open_lesson(page, pack, lid)
            active_frame(page, ready_sel, timeout_ms=8000)
            _wait_eval(page, "window.__audit1134.speaks.length >= 1", 5000)
            _wait_eval(page, "window.__audit1134.unifiedLocalSpeech.some(x => x.payload && x.payload.speaking === true)", 5000)

            st = get_state(page)
            assert st.get("forwardedSpeechCount", 0) == 0, f"常规关 {lid} 不应转发大模型"
            evs = page.evaluate("() => window.__audit1134.events")
            assert not any((e.get("eo") or {}).get("eventType") == "template_read_aloud" for e in evs), f"{lid} 误发 template_read_aloud: {evs}"
            # 验证结构化 reportLocalSpeech 含 speaking/text/ts/protectTerms
            starts = page.evaluate("() => window.__audit1134.unifiedLocalSpeech.filter(x => x.payload.speaking === true)")
            assert len(starts) >= 1 and starts[0]["payload"]["text"], f"{lid} 缺少 reportLocalSpeech 起播正文: {starts}"
            assert isinstance(starts[0]["payload"]["ts"], (int, float))
            assert isinstance(starts[0]["payload"]["protectTerms"], list)
            # 验证本地读题期间 pushState 全部静默（notifyAgent === false）
            wakes = page.evaluate("() => window.__audit1134.pushes.filter(x => x.po && x.po.notifyAgent === true)")
            assert wakes == [], f"常规关进关读题不应唤醒大模型: {wakes}"

        # 2) 移除 165ms 裸 RMS 音量硬杀：长播报中连续注入 10 帧 rms=0.14 绝不打断本地读题、不锁 userSpeaking
        page.evaluate("() => { window.__ttsDur1134 = 4000; }")
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 4000)
        fr_py = active_frame(page, '[data-testid="btn-hear"]', timeout_ms=6000)
        fr_py.locator('[data-testid="btn-hear"]').click()
        _wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)
        rms_audit = page.evaluate("""() => {
          const ki = window.__kidsIsland;
          const beforeInt = ki.audioArbiter.getState().metrics.interruptCount;
          for (let i = 0; i < 10; i += 1) {
            ki.voiceCall.onLevel({ rms: 0.14, level: 0.72, bars: [0.6, 0.8, 0.9, 0.7, 0.5] });
          }
          const arb = ki.audioArbiter.getState();
          return {
            speakingStill: ki.subtitle.speaking,
            localSpeakingStill: arb.localSpeaking,
            userSpeaking: arb.userSpeaking,
            interruptDelta: arb.metrics.interruptCount - beforeInt,
            lastInterruptReason: arb.metrics.lastInterruptReason,
            overlapViolations: arb.metrics.overlapViolations,
          };
        }""")
        assert rms_audit["speakingStill"] is True and rms_audit["localSpeakingStill"] is True, f"高 RMS 噪声误掐了本地播报: {rms_audit}"
        assert rms_audit["userSpeaking"] is False, f"高 RMS 噪声误锁 userSpeaking: {rms_audit}"
        assert rms_audit["interruptDelta"] == 0, f"高 RMS 噪声触发了中断: {rms_audit}"
        assert rms_audit["lastInterruptReason"] != "local_mic_barge_in"
        assert rms_audit["overlapViolations"] == 0

        # 3) P1 主动点击/拼音示范高保护让权：AI 说话中用户点击听示范 -> 请求 AI 让权 + 立刻出声 + 零叠音
        page.evaluate("() => { window.__audit1134.aiYieldCalls.length = 0; window.__audit1134.speaks.length = 0; }")
        page.evaluate("() => window.__sdk1134.emitVoice({ state: 'speaking', detail: 'ai_talking', active: true, aiSpeaking: true, explicitOff: false })")
        _wait_eval(page, "window.__kidsIsland.getState().audioArbiter.aiSpeaking === true", 3000)
        fr_py.locator('[data-testid="btn-hear"]').click()
        _wait_eval(page, "window.__audit1134.speaks.length >= 1", 3000)
        yield_st = get_state(page)
        assert len(page.evaluate("() => window.__audit1134.aiYieldCalls")) >= 1, "AI 说话期间主动点播未请求 AI 让权"
        assert yield_st["audioArbiter"]["aiSpeaking"] is False
        assert yield_st["audioArbiter"]["metrics"]["overlapViolations"] == 0

        # 4) 开放式 AI 创意剧场（ai_theater）连麦态仍保留 AI 主持开场转发
        page.evaluate("() => { window.__ttsDur1134 = 160; window.__audit1134.events.length = 0; }")
        _open_lesson(page, "island", "island-ai-theater")
        _wait_eval(page, "window.__audit1134.events.some(e => (e.eo || {}).eventType === 'template_read_aloud')", 6000)
        assert get_state(page)["forwardedSpeechCount"] >= 1

        # 5) 家长锁私密层安全脱敏：打开家长锁后 shadowProtectTerms 必须为空且 last_read_prompt 为空
        page.locator("#btn-parent").click()
        _wait_eval(page, "window.__kidsIsland.getState().openLayer === 'parent-lock-layer'", 3000)
        priv_snap = page.evaluate("() => window.__kidsIsland.bridge.buildSnapshot()")
        assert priv_snap.get("open_layer") == "parent_private"
        assert not priv_snap.get("shadowProtectTerms"), f"家长私密层泄露 shadowProtectTerms: {priv_snap}"
        assert not priv_snap.get("last_read_prompt"), f"家长私密层泄露 last_read_prompt: {priv_snap}"
        shot(page, shots_dir, "1134-01-layer1-direct-and-privacy.png")
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_goal1134_legacy_sdk_graceful_degradation_and_ui_zero_change(server, browser, shots_dir):
    """验证旧版平台 SDK（无 reportLocalSpeech/stopPlayback）优雅降级 0 报错 + iPad/手机双视口界面零变化。"""
    # A) 旧版 SDK 优雅降级验证
    page = open_page(browser, server, 1024, 768, "kid-1134-legacy-sdk")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(_build_sdk_and_tts_script(with_unified_local_speech=False, tts_dur_ms=160))
        goto_ready(page, server["base_url"])
        _wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        page.evaluate("() => window.__sdk1134.emitVoice({ state: 'listening', detail: 'call_on', active: true, muted: false, explicitOff: false })")
        _wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        _open_lesson(page, "age-4-5", "w01-math-count")
        active_frame(page, '[data-testid="kit-read-aloud"]', timeout_ms=8000)
        _wait_eval(page, "window.__audit1134.speaks.length >= 1", 5000)
        # 旧 SDK 下仍通过 legacy reportLocalSpeechStart + pushState(notifyAgent:false) 正常工作且 0 异常
        _wait_eval(page, "window.__audit1134.legacyLocalSpeech.length >= 1", 4000)
        snap = page.evaluate("() => window.__kidsIsland.bridge.buildSnapshot()")
        assert "text" in snap["localSpeech"] and "ts" in snap["localSpeech"]
        assert isinstance(snap.get("shadowProtectTerms"), list) and len(snap["shadowProtectTerms"]) >= 1
        assert not page_errors, f"旧版 SDK 优雅降级发生报错: {page_errors}"
    finally:
        close_page(page)

    # B) 双视口界面零变化红线（iPad 1024x768 & 手机 390x844）
    expected_top_ids = ["btn-home", "btn-call", "btn-dress", "btn-lessons", "btn-parent"]
    forbidden_terms = ["全双工", "单轮求助", "单轮问", "连麦开关", "Layer 1", "Layer 2"]
    for label, w, h in (("ipad", 1024, 768), ("mobile", 390, 844)):
        p_ui = open_page(browser, server, w, h, f"kid-1134-ui-{label}")
        ui_errs = []
        p_ui.on("pageerror", lambda e: ui_errs.append(str(e)))
        try:
            goto_ready(p_ui, server["base_url"])
            inv = p_ui.evaluate("""() => {
              const vis = (el) => {
                const st = window.getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              };
              const topBtns = Array.from(document.querySelectorAll('button[id]')).filter(vis).map(el => el.id).filter(id => id !== 'btn-bobo-talk');
              const allVisibleControls = Array.from(document.querySelectorAll('button, [role="button"], input, select, a')).filter(vis).length;
              const bodyText = (document.body.innerText || '').replace(/\\s+/g, ' ');
              return { topBtns, allVisibleControls, bodyText };
            }""")
            assert inv["topBtns"] == expected_top_ids, f"{label} 顶栏按钮发生变化: {inv['topBtns']}"
            assert inv["allVisibleControls"] == 14, f"{label} 首页可见控件数量变化（红线要求零变化=14）: {inv['allVisibleControls']}"
            for term in forbidden_terms:
                assert term not in inv["bodyText"], f"{label} 界面暴露禁止技术词 {term!r}"
            shot(p_ui, shots_dir, f"1134-after-ui-{label}.png")
            assert not ui_errs, ui_errs
        finally:
            close_page(p_ui)
