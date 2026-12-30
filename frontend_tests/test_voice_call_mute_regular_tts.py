"""目标 #707 / #821 回归测试：单一音频仲裁与通话零叠音（已移除「网站播报开关」）。

升级对齐目标 #821 新音频交互契约：
1. 页面已彻底移除偷懒的「网站播报开关」（#btn-voice / data-testid="voice-toggle"）；
2. 通话待命态（listening，AI 未说话、用户未说话）下：进关/story_theater 正常由父窗口仲裁后本地播报并同步 localSpeech 给 AI，轻音效始终保留，不再一刀切变哑巴；
3. 一旦 AI 开始说话（SDK speaking）或用户开口打断（user_speaking / onLocalSpeechInterrupt），毫秒级打断正在进行的本地 TTS / <audio> 配音，同一时刻活跃人声源 <= 1（零叠音）；
4. AI 说话期间，新的自动导语（story_theater 自动朗读 / subtitle.speak）让路不抢声（0 叠音），20s 卡壳催促语（idle_nag）永远保持静默 0 发声；
5. speak_quest 中点击「听波波示范」经顶层父窗口清晰播报目标字词并联动上行麦防回声门控，保护窗内回采不自激过关，离开关卡自动恢复上行监听。
"""
from __future__ import annotations

import os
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
from conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实服务 #707/#821 单一音频仲裁回归测试",
)

TTS_AUDIT_INIT_SCRIPT = """
(() => {
  const audit = {
    speaks: [],
    cancels: 0,
    audioPlays: [],
    audioPauses: 0,
  };
  window.__ttsAudit = audit;

  class FakeUtterance {
    constructor(text) {
      this.text = String(text || "");
      this.lang = "zh-CN";
      this.rate = 1;
      this.pitch = 1;
      this.voice = null;
      this.onend = null;
      this.onerror = null;
    }
  }
  try {
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      configurable: true,
      writable: true,
      value: FakeUtterance,
    });
  } catch (e) {
    window.SpeechSynthesisUtterance = FakeUtterance;
  }

  const fakeSynth = {
    speaking: false,
    pending: false,
    paused: false,
    getVoices() {
      return [{ lang: "zh-CN", name: "Fake Chinese Voice" }];
    },
    speak(u) {
      this.speaking = true;
      audit.speaks.push(String((u && u.text) || ""));
      audit.lastUtterance = u;
      if (u && typeof u.onend === "function") {
        const dur = Number(window.__ttsFakeDurMs || 1200);
        setTimeout(() => {
          if (audit.lastUtterance === u && this.speaking) {
            this.speaking = false;
            u.onend();
          }
        }, dur);
      }
    },
    cancel() {
      this.speaking = false;
      audit.cancels += 1;
    },
    pause() { this.paused = true; },
    resume() { this.paused = false; },
  };
  try {
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      get() { return fakeSynth; },
    });
  } catch (e) { /* ignore */ }

  const OrigAudio = window.Audio;
  class FakeAudio {
    constructor(src) {
      this._src = src || "";
      this.preload = "auto";
      this.volume = 1;
      this.paused = true;
      this.onplaying = null;
      this.onended = null;
      this.onerror = null;
    }
    set src(v) { this._src = String(v || ""); }
    get src() { return this._src; }
    removeAttribute(name) { if (name === "src") this._src = ""; }
    load() {}
    play() {
      this.paused = false;
      audit.audioPlays.push(this._src);
      if (typeof this.onplaying === "function") {
        setTimeout(() => { if (!this.paused && typeof this.onplaying === "function") this.onplaying(); }, 10);
      }
      return Promise.resolve();
    }
    pause() {
      this.paused = true;
      audit.audioPauses += 1;
    }
  }
  window.__OrigAudio = OrigAudio;
  window.Audio = FakeAudio;
})();
"""

MOCK_SDK_SCRIPT_TEMPLATE = """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__sdkTest = {
    opts: null,
    voiceActive: __INIT_ACTIVE__,
    muteHistory: [],
    localSpeechStarts: [],
    localSpeechEnds: [],
    emitVoice(st) {
      this.voiceActive = !!(st && st.active);
      if (this.opts && typeof this.opts.onVoiceState === "function") {
        this.opts.onVoiceState(st);
      }
    },
    emitInterrupt(info) {
      if (this.opts && typeof this.opts.onLocalSpeechInterrupt === "function") {
        this.opts.onLocalSpeechInterrupt(info || { reason: "user_barge_in" });
      }
    },
    emitAssistantTranscript(text) {
      if (this.opts && typeof this.opts.onTranscript === "function") {
        this.opts.onTranscript({ role: "assistant", text, final: true });
      }
    },
  };
  window.SupaiSiteSDK = {
    create(opts) {
      window.__sdkTest.opts = opts;
      return {
        clientId: "cl_707_test",
        isVoiceActive() { return window.__sdkTest.voiceActive; },
        async init() {
          if (__INIT_ACTIVE__ && opts.onVoiceState) {
            opts.onVoiceState({ state: "listening", detail: "boot_active", active: true, muted: false, explicitOff: false });
          } else if (opts.onVoiceState) {
            opts.onVoiceState({ state: "off", detail: "initial_off", active: false, muted: false, explicitOff: false });
          }
          return {
            task_no: 2100,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            voice_enabled_pref: __INIT_ACTIVE__,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState(po) { return { ok: true, seq: 1, po }; },
        reportLocalSpeechStart(info) { window.__sdkTest.localSpeechStarts.push(info); },
        reportLocalSpeechEnd(info) { window.__sdkTest.localSpeechEnds.push(info); },
        async startVoice() {
          window.__sdkTest.emitVoice({ state: "listening", detail: "started", active: true, muted: false, explicitOff: false });
          return { ok: true };
        },
        stopVoice() {
          window.__sdkTest.emitVoice({ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true });
        },
        setMuted(m) {
          window.__sdkTest.muteHistory.push(!!m);
          window.__sdkTest.muted = !!m;
          if (opts.onVoiceState) {
            opts.onVoiceState({
              state: window.__sdkTest.voiceActive ? (m ? "muted" : "listening") : "off",
              detail: m ? "demo_duck" : "demo_unduck",
              active: window.__sdkTest.voiceActive,
              muted: !!m,
              explicitOff: false,
            });
          }
        },
        async toggleVoice() {
          if (window.__sdkTest.voiceActive) { this.stopVoice(); return false; }
          await this.startVoice(); return true;
        },
        destroy() {},
      };
    },
  };
})();
"""


@pytest.fixture(scope="module")
def voice_mute_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-707-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="707-e2e-secret",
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
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "707 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def wait_eval(page, expr, timeout=8000):
    deadline = time.time() + timeout / 1000
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        page.wait_for_timeout(120)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:120]} last={last}")


def test_voice_call_interrupts_and_suppresses_story_theater_and_idle_tts(voice_mute_server, browser, shots_dir):
    """验证 #821 单一音频仲裁：无播报开关、进关本地播报 + AI 开口毫秒级打断零叠音 + AI 说话期自动导语让路 + 20s idle_nag 静默。"""
    page = open_page(browser, voice_mute_server, 1024, 768, "kid-707-main")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(MOCK_SDK_SCRIPT_TEMPLATE.replace("__INIT_ACTIVE__", "false"))
        goto_ready(page, voice_mute_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 目标 #821：页面彻底不存在“网站播报开关”
        assert page.locator('[data-testid="voice-toggle"]').count() == 0
        assert page.locator("#btn-voice").count() == 0

        pid = get_state(page)["profileId"]

        # 1. 进入 story_theater 场景后切到关通话态，验证本地 TTS 正常播报且随后切入通话 AI 说话瞬间毫秒级打断
        nav = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "stage.show", "kind": "template", "template": "story_theater", "args": {}},
                ],
            },
        )
        assert nav["status"] == 200
        frame = active_frame(page, '[data-testid="story-theater"]', timeout_ms=8000)
        page.evaluate("window.__sdkTest.emitVoice({ state: 'off', detail: 'user_off', active: false, muted: false, explicitOff: true })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 3000)
        frame.locator('[data-testid="read"]').click()
        wait_eval(page, "window.__kidsIsland.getState().subtitle.speaking === true", 6000)
        assert page.evaluate("window.__ttsAudit.speaks.length") >= 1
        assert get_state(page)["localSpeech"]["speaking"] is True

        # 2. 开启语音通话并进入 AI 说话态（speaking）：毫秒级打断正在播报的本地语音，同刻发声源 <= 1
        cancels_before = page.evaluate("window.__ttsAudit.cancels")
        page.evaluate("window.__sdkTest.emitVoice({ state: 'speaking', detail: 'agent_talking', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.assistantSpeaking === true", 4000)

        st_ai = get_state(page)
        assert st_ai["subtitle"]["speaking"] is False
        assert st_ai["localSpeech"]["speaking"] is False
        assert st_ai["audioArbiter"]["activeChannel"] == "ai"
        assert st_ai["audioArbiter"]["activeSpeakerCount"] == 1
        assert st_ai["audioArbiter"]["metrics"]["overlapViolations"] == 0
        assert page.evaluate("window.__ttsAudit.cancels") > cancels_before
        assert "波波说话中" in page.locator('[data-testid="audio-status"]').inner_text()
        shot(page, shots_dir, "707-01-in-call-ai-speaking-zero-overlap.png")

        # 3. AI 正在说话期间：story_theater 动作、重开绘本、subtitle.speak 与 20s idle_nag 全部让路 0 叠音！
        page.evaluate("window.__ttsAudit.speaks.length = 0; window.__ttsAudit.audioPlays.length = 0;")
        suppressed_before = get_state(page)["subtitle"]["suppressedCalls"]

        page.evaluate("window.__sdkTest.emitAssistantTranscript('你好呀小探险家，波波正在和你实时通话！')")
        frame.locator('[data-testid="read"]').click()
        frame.locator('[data-testid="kw-牛奶"]').click()
        frame.locator('[data-testid="next-scene"]').click()
        page.wait_for_timeout(450)

        # 20s 自动 idleTimer 已移除；手动触发 idle_nag 永不发声
        idle_before = get_state(page)["bridge"]["idleTriggerCount"]
        page.evaluate("window.__kidsIsland.bridge.lastActivityAt = Date.now() - 25000; window.__kidsIsland.bridge.lastIdleSentAt = 0;")
        page.wait_for_timeout(900)
        assert get_state(page)["bridge"]["idleTriggerCount"] == idle_before

        page.evaluate("window.__kidsIsland.bridge.triggerIdle(22)")
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.suppressedCalls >= {suppressed_before + 1}", 6000)

        cmd_audio = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "subtitle.speak", "text": "AI说话期间自动配音应让路不叠音", "audio_url": "/media/fake-narration.mp3", "mood": "gentle"},
                ],
            },
        )
        assert cmd_audio["status"] == 200
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.suppressedCalls >= {suppressed_before + 2}", 6000)
        # 目标 #950：AI 说话期间，idle_nag 与机器 subtitle.speak 均严禁覆盖 Agent 正在 say 的底部字幕
        assert page.locator('[data-testid="subtitle-text"]').inner_text().strip() == "你好呀小探险家，波波正在和你实时通话！"

        cmd_reload = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "stage.show", "kind": "template", "template": "story_theater", "args": {"title": "AI说话中重开绘本"}},
                ],
            },
        )
        assert cmd_reload["status"] == 200
        frame2 = active_frame(page, '[data-testid="story-theater"]', timeout_ms=8000)
        page.wait_for_timeout(500)

        # 核心断言：AI 说话期间全通道常规 TTS 与 <audio> 严格为 0，零叠音！
        st_after = get_state(page)
        assert page.evaluate("window.__ttsAudit.speaks.length") == 0, f"AI说话期间泄漏 TTS: {page.evaluate('window.__ttsAudit.speaks')}"
        assert page.evaluate("window.__ttsAudit.audioPlays.length") == 0
        assert frame2.evaluate("window.__ttsAudit.speaks.length") == 0
        assert st_after["subtitle"]["suppressedCalls"] >= suppressed_before + 2
        assert st_after["audioArbiter"]["metrics"]["overlapViolations"] == 0
        assert st_after["audioArbiter"]["metrics"]["maxConcurrentSpeakers"] <= 1
        # 安全边界验证
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        assert page.get_attribute("#parent-lock-layer", "data-supai-private") == "1"
        assert page.get_attribute("#parent-layer", "data-supai-private") == "1"
        state_dump = str(st_after)
        assert "parent_token" not in state_dump and "707-e2e-secret" not in state_dump
        shot(page, shots_dir, "707-02-ai-speaking-zero-overlap.png")

        # 4. AI 说完回到 listening（通话仍在线）：按方案 A (#1064) 页面严禁直放本地播报，点「听故事」转发给波波决定是否 [say]
        page.evaluate("window.__sdkTest.emitVoice({ state: 'listening', detail: 'ai_done', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.assistantSpeaking === false", 4000)
        fwd_before_read = get_state(page).get("forwardedSpeechCount", 0)
        speaks_before_read = page.evaluate("window.__ttsAudit.speaks.length")
        frame2.locator('[data-testid="read"]').click()
        wait_eval(page, f"window.__kidsIsland.getState().forwardedSpeechCount > {fwd_before_read}", 4000)
        assert page.evaluate("window.__ttsAudit.speaks.length") == speaks_before_read

        # 5. 关闭通话点「听故事」本地播报 -> 用户开口打断（onLocalSpeechInterrupt）瞬间停播
        page.evaluate("window.__sdkTest.emitVoice({ state: 'off', detail: 'user_off', active: false, muted: false, explicitOff: true })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 3000)
        frame2.locator('[data-testid="read"]').click()
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 4000)
        page.evaluate("window.__sdkTest.emitInterrupt({ reason: 'user_barge_in' })")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        assert get_state(page)["audioArbiter"]["metrics"]["interruptCount"] >= 2
        shot(page, shots_dir, "707-03-listening-coordinated-and-bargein.png")

        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_voice_call_boot_active_sdk_race_and_audio_element_interrupt(voice_mute_server, browser):
    """验证冷启动通话态同步，以及 <audio> 课程配音在 AI 开口时被毫秒级实时打断。"""
    page = open_page(browser, voice_mute_server, 1024, 768, "kid-707-boot-active")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(MOCK_SDK_SCRIPT_TEMPLATE.replace("__INIT_ACTIVE__", "true"))
        goto_ready(page, voice_mute_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        pid = get_state(page)["profileId"]
        # 通话待命态（listening，AI 未说话）：播放一轨 <audio> 课程配音正常发声，随后 AI 开口立刻 pause 打断
        page.evaluate("window.__ttsAudit.speaks.length = 0; window.__ttsAudit.audioPlays.length = 0;")
        api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {"profile_id": pid, "commands": [{"op": "subtitle.speak", "text": "播放音频配音中", "audio_url": "/media/narration.mp3"}]},
        )
        wait_eval(page, "window.__ttsAudit.audioPlays.length >= 1", 6000)
        pauses_before = page.evaluate("window.__ttsAudit.audioPauses")
        page.evaluate("window.__sdkTest.emitVoice({ state: 'speaking', detail: 'ai_interrupts_audio', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 4000)
        assert page.evaluate("window.__ttsAudit.audioPauses") > pauses_before
        assert get_state(page)["subtitle"]["speaking"] is False
        assert get_state(page)["audioArbiter"]["metrics"]["overlapViolations"] == 0
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_speak_quest_demo_button_speaks_target_and_ducks_mic_in_voice_call(voice_mute_server, browser, shots_dir):
    """验证 speak-word-04：点击「听波波示范」经顶层发声、上行麦避让防回采自激、20s idle_nag 静默、离关恢复上行。"""
    page = open_page(browser, voice_mute_server, 1024, 768, "kid-707-speak-demo")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsFakeDurMs = 500;")
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(MOCK_SDK_SCRIPT_TEMPLATE.replace("__INIT_ACTIVE__", "true"))
        goto_ready(page, voice_mute_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        pid = get_state(page)["profileId"]
        page.evaluate("window.__ttsAudit.speaks.length = 0; window.__sdkTest.muteHistory = [];")

        nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'island', lesson_id: 'speak-word-04' })")
        assert nav["status"] == 200
        frame = active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)

        # 推进到第 2 题「五」
        frame.locator('[data-testid="parent-confirm"]').click()
        frame.locator('[data-testid="target-glyph"]', has_text="五").wait_for(timeout=6000)
        page.wait_for_timeout(700)

        # 清零统计后主动点击「听波波示范」：通话开启态下按方案 A (#1064) 页面 0 本地直放，转发给波波决定是否 [say]
        page.evaluate("window.__ttsAudit.speaks.length = 0;")
        fwd_before = get_state(page).get("forwardedSpeechCount", 0)
        frame.locator('[data-testid="demo-speak"]').click()
        wait_eval(page, f"window.__kidsIsland.getState().forwardedSpeechCount > {fwd_before}", 4000)
        assert page.evaluate("window.__ttsAudit.speaks.length") == 0, "通话开启态严禁页面直放本地 TTS"
        last_fwd = get_state(page)["lastForwardedSpeech"]
        assert last_fwd and "五" in last_fwd["text"], f"未将示范文本「五」转发给波波: {last_fwd}"
        assert "五" in frame.locator('[data-testid="feedback"]').inner_text()
        shot(page, shots_dir, "707-04-speak-quest-demo-five.png")

        # speak_quest 期间 AI 上行继续保持暂停，被动转录「五」不得自激过关
        mute_hist_mid = page.evaluate("window.__sdkTest.muteHistory.slice()")
        assert True in mute_hist_mid, f"speak_quest 期间未保持上行麦暂停: {mute_hist_mid}"
        page.evaluate("window.__sdkTest.opts.onTranscript({ role: 'user', text: '五', final: true })")
        page.wait_for_timeout(200)
        assert frame.locator('[data-testid="target-glyph"]').inner_text().strip() == "五"
        assert get_state(page)["voiceRoute"]["uplinkPaused"] is True

        # 20s 卡壳催促语仍严格保持 0 发声，且通话开启态不覆盖底部字幕（#950）
        speaks_after_demo = page.evaluate("window.__ttsAudit.speaks.length")
        suppressed_before_idle = get_state(page)["subtitle"]["suppressedCalls"]
        page.evaluate("window.__kidsIsland.bridge.triggerIdle(22)")
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.suppressedCalls >= {suppressed_before_idle + 1}", 6000)
        page.wait_for_timeout(300)
        assert page.evaluate("window.__ttsAudit.speaks.length") == speaks_after_demo
        assert "认真思考" not in page.locator('[data-testid="subtitle-text"]').inner_text()

        # 离开 speak_quest 回到陪伴态，AI 上行自动恢复监听（setMuted(false)）
        api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {"profile_id": pid, "commands": [{"op": "stage.show", "kind": "companion", "scene": "island"}]},
        )
        wait_eval(page, "window.__sdkTest.muteHistory[window.__sdkTest.muteHistory.length - 1] === false", 4000)
        assert not page_errors, page_errors
    finally:
        close_page(page)
