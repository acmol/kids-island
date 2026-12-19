"""目标 #707 回归测试：语音通话期间自动打断并全面抑制站点常规语音/TTS（父页面 + 沙箱模板 iframe + 20s 卡壳提示）。

严格对照 Task 2100 真实故障现场（2026-12-19T10:14:42Z & 10:15:24Z）：
1. 开启 #699 语音通话（SupaiSiteSDK active/listening/speaking 或 VoiceCallClient connected）后立即取消正在播报的常规 TTS 与 <audio> 配音；
2. 通话期间在 story_theater 场景下（自动朗读、点读关键词、听故事按钮、切换新幕）与 20s 卡壳触发节点下：
   - 父窗口 speechSynthesis.speak / <audio>.play 次数严格为 0；
   - 沙箱 iframe 内 Kit.speak -> speechSynthesis.speak 次数严格为 0；
   - 20s 自动 idleTimer 不在通话期间刷屏触发 stage.idle；
   - 即使后端下发 subtitle.speak（如 Task 2100 原文“小探险家，是不是在认真思考呀？波波给你一个小提示，我们一起试试吧！”），也仅静默更新字幕文字，绝不发声；
3. 通话界面现有状态区清晰标识“通话中 · 已静音常规播报”，通话中误点语音开关不会泄漏常规播报；
4. 退出通话后，按通话前原样恢复用户原本的站点语音开关状态（原开→恢复开；原关→保持关），并恢复 iframe 朗读能力；
5. 覆盖 SupaiSiteSDK.init() 内同步发出 onVoiceState({active:true}) 的竞态边界与 <audio> 课程配音打断。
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
    reason="本地真实服务 #707 语音通话静音回归测试",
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
    emitVoice(st) {
      this.voiceActive = !!(st && st.active);
      if (this.opts && typeof this.opts.onVoiceState === "function") {
        this.opts.onVoiceState(st);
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
            opts.onVoiceState({ state: "off", detail: "initial_off", active: false, muted: false, explicitOff: true });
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
        async startVoice() {
          window.__sdkTest.emitVoice({ state: "listening", detail: "started", active: true, muted: false, explicitOff: false });
          return { ok: true };
        },
        stopVoice() {
          window.__sdkTest.emitVoice({ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true });
        },
        setMuted(m) {
          window.__sdkTest.muteHistory = window.__sdkTest.muteHistory || [];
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
    """完整复现 Task 2100 现场：进入通话立即打断、通话期间 story_theater 与 20s 卡壳常规 TTS=0、退出平滑恢复。"""
    page = open_page(browser, voice_mute_server, 1024, 768, "kid-707-main")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(MOCK_SDK_SCRIPT_TEMPLATE.replace("__INIT_ACTIVE__", "false"))
        goto_ready(page, voice_mute_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        pid = get_state(page)["profileId"]

        # 1. 通话未开启前：进入 story_theater 场景，验证常规 TTS 原本正常工作
        nav = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "stage.show", "kind": "template", "template": "story_theater", "args": {}},
                    {"op": "subtitle.speak", "text": "故事马上开始啦！", "mood": "happy"},
                ],
            },
        )
        assert nav["status"] == 200
        frame = active_frame(page, '[data-testid="story-theater"]', timeout_ms=8000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.speaking === true", 6000)
        assert page.evaluate("window.__ttsAudit.speaks.length") >= 1
        # 等待 story_theater 300ms 自动朗读触发
        page.wait_for_timeout(450)
        assert frame.evaluate("window.__ttsAudit.speaks.length") >= 1

        # 2. 开启语音通话（模拟 #699 SupaiSiteSDK 进入 listening / speaking）
        cancels_before = page.evaluate("window.__ttsAudit.cancels")
        iframe_cancels_before = frame.evaluate("window.__ttsAudit.cancels")
        page.evaluate("window.__sdkTest.emitVoice({ state: 'listening', detail: 'in_call', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 4000)

        # 立即打断正在播报的父页面与 iframe 常规语音
        st_in_call = get_state(page)
        assert st_in_call["subtitle"]["speaking"] is False
        assert st_in_call["subtitle"]["voiceCallMuted"] is True
        assert page.evaluate("window.__ttsAudit.cancels") > cancels_before
        assert frame.evaluate("window.__ttsAudit.cancels") > iframe_cancels_before
        assert frame.evaluate("window.Kit && window.Kit.voiceCallMuted === true")

        # UI 清晰标识“通话中 · 已静音常规播报”
        audio_status_text = page.locator('[data-testid="audio-status"]').inner_text()
        assert "通话中" in audio_status_text and "静音" in audio_status_text, f"audio-status 未清晰标识: {audio_status_text}"
        assert page.get_attribute('[data-testid="voice-toggle"]', "aria-pressed") == "false"
        assert page.get_attribute('[data-testid="voice-toggle"]', "data-voice-call-muted") == "true"
        shot(page, shots_dir, "707-01-in-call-muted-story-theater.png")

        # 3. 通话期间清零计数器，逐一触发 Task 2100 全部常规发声场景 -> 常规 TTS 必须严格为 0！
        page.evaluate("window.__ttsAudit.speaks.length = 0; window.__ttsAudit.audioPlays.length = 0;")
        frame.evaluate("window.__ttsAudit.speaks.length = 0;")
        tts_calls_before = get_state(page)["subtitle"]["ttsCalls"]
        audio_plays_before = get_state(page)["subtitle"]["audioPlays"]
        suppressed_before = get_state(page)["subtitle"]["suppressedCalls"]

        # 3a. 模拟常驻 Agent 正在说话
        page.evaluate("window.__sdkTest.emitVoice({ state: 'speaking', detail: 'agent_talking', active: true, muted: false, explicitOff: false })")
        page.evaluate("window.__sdkTest.emitAssistantTranscript('你好呀小探险家，波波正在和你实时通话！')")

        # 3b. story_theater 内点击“听故事”、点读关键词、切换“下一幕”（会触发 Kit.later(readScene, 300)）
        frame.locator('[data-testid="read"]').click()
        frame.locator('[data-testid="kw-牛奶"]').click()
        frame.locator('[data-testid="next-scene"]').click()
        page.wait_for_timeout(500)

        # 3c. 验证 20s 自动 idleTimer 在通话期间不自动触发 stage.idle
        idle_before = get_state(page)["bridge"]["idleTriggerCount"]
        page.evaluate("window.__kidsIsland.bridge.lastActivityAt = Date.now() - 25000; window.__kidsIsland.bridge.lastIdleSentAt = 0;")
        page.wait_for_timeout(1400)
        assert get_state(page)["bridge"]["idleTriggerCount"] == idle_before, "通话期间 20s 自动 idleTimer 不应自动触发 stage.idle"

        # 3d. 手动触发黄金节点 20s 卡壳上报（模拟后端下发 Task 2100 真实提示语）
        page.evaluate("window.__kidsIsland.bridge.triggerIdle(22)")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('认真思考')", 6000)

        # 3e. 后端直接下发带 audio_url 的课程配音 subtitle.speak
        cmd_audio = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "subtitle.speak", "text": "配音测试字幕应静默更新", "audio_url": "/media/fake-narration.mp3", "mood": "gentle"},
                ],
            },
        )
        assert cmd_audio["status"] == 200
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('配音测试字幕应静默更新')", 6000)

        # 3f. 重新加载一个全新的 story_theater iframe（验证初始化阶段无 300ms 抢跑发声）
        cmd_reload = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "stage.show", "kind": "template", "template": "story_theater", "args": {"title": "通话中重开绘本"}},
                ],
            },
        )
        assert cmd_reload["status"] == 200
        frame2 = active_frame(page, '[data-testid="story-theater"]', timeout_ms=8000)
        page.wait_for_timeout(600)

        # 3g. 通话中点击语音按钮也不应泄漏常规播报
        page.click('[data-testid="voice-toggle"]')
        page.wait_for_timeout(200)

        # 核心断言：全通道常规 TTS 与 <audio> 播报严格为 0！
        st_after_call_events = get_state(page)
        assert page.evaluate("window.__ttsAudit.speaks.length") == 0, f"通话期间父窗口泄漏 TTS: {page.evaluate('window.__ttsAudit.speaks')}"
        assert page.evaluate("window.__ttsAudit.audioPlays.length") == 0, f"通话期间父窗口泄漏 <audio>: {page.evaluate('window.__ttsAudit.audioPlays')}"
        assert frame.evaluate("window.__ttsAudit.speaks.length") == 0 if not frame.is_detached() else True
        assert frame2.evaluate("window.__ttsAudit.speaks.length") == 0, f"通话期间重开 story_theater 泄漏 TTS: {frame2.evaluate('window.__ttsAudit.speaks')}"
        assert st_after_call_events["subtitle"]["ttsCalls"] == tts_calls_before
        assert st_after_call_events["subtitle"]["audioPlays"] == audio_plays_before
        assert st_after_call_events["subtitle"]["suppressedCalls"] >= suppressed_before + 2
        assert st_after_call_events["subtitle"]["speaking"] is False
        # 安全边界验证：iframe 严格沙箱隔离 + 家长私密层标记 + 公共状态无凭据泄露
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        assert page.get_attribute("#parent-lock-layer", "data-supai-private") == "1"
        assert page.get_attribute("#parent-layer", "data-supai-private") == "1"
        state_dump = str(st_after_call_events)
        assert "parent_token" not in state_dump and "707-e2e-secret" not in state_dump
        shot(page, shots_dir, "707-02-in-call-after-idle-and-story-zero-tts.png")

        # 4. 退出语音通话 -> 自动恢复通话前（开启态）的站点常规语音与 iframe 朗读
        page.evaluate("window.__sdkTest.emitVoice({ state: 'off', detail: 'user_hangup', active: false, muted: false, explicitOff: true })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === false", 4000)
        st_restored = get_state(page)
        assert st_restored["subtitle"]["userMuted"] is False
        assert page.get_attribute('[data-testid="voice-toggle"]', "aria-pressed") == "true"
        assert page.get_attribute('[data-testid="voice-toggle"]', "data-voice-call-muted") == "false"
        assert page.locator('[data-testid="audio-status"]').inner_text() == "准备就绪"

        # 退出后常规播报与 story_theater 朗读均恢复正常
        cmd_after = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {"profile_id": pid, "commands": [{"op": "subtitle.speak", "text": "挂断通话后常规播报恢复啦！", "mood": "happy"}]},
        )
        assert cmd_after["status"] == 200
        wait_eval(page, "window.__ttsAudit.speaks.length >= 1", 6000)
        frame2.locator('[data-testid="read"]').click()
        page.wait_for_timeout(200)
        assert frame2.evaluate("window.__ttsAudit.speaks.length") >= 1
        shot(page, shots_dir, "707-03-after-call-restored.png")

        # 5. 通话前用户已手动静音 -> 进入再退出通话后应保持手动静音
        page.click('[data-testid="voice-toggle"]')
        assert get_state(page)["subtitle"]["userMuted"] is True
        assert page.get_attribute('[data-testid="voice-toggle"]', "aria-pressed") == "false"
        page.evaluate("window.__sdkTest.emitVoice({ state: 'listening', detail: 'rejoin', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 4000)
        page.evaluate("window.__sdkTest.emitVoice({ state: 'off', detail: 'hangup2', active: false, muted: false, explicitOff: true })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === false", 4000)
        assert get_state(page)["subtitle"]["userMuted"] is True
        assert page.get_attribute('[data-testid="voice-toggle"]', "aria-pressed") == "false"
        assert page.locator('[data-testid="audio-status"]').inner_text() == "语音已关闭"

        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_voice_call_boot_active_sdk_race_and_audio_element_interrupt(voice_mute_server, browser):
    """验证冷启动时 SupaiSiteSDK.init() 同步回调 active:true 的竞态修复，以及 <audio> 配音被实时打断。"""
    page = open_page(browser, voice_mute_server, 1024, 768, "kid-707-boot-active")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(MOCK_SDK_SCRIPT_TEMPLATE.replace("__INIT_ACTIVE__", "true"))
        goto_ready(page, voice_mute_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 4000)

        pid = get_state(page)["profileId"]
        # 启动即处于通话态：直接打开 story_theater，全程常规 TTS 必须为 0
        page.evaluate("window.__ttsAudit.speaks.length = 0; window.__ttsAudit.audioPlays.length = 0;")
        nav = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {"op": "stage.show", "kind": "template", "template": "story_theater", "args": {}},
                    {"op": "subtitle.speak", "text": "冷启动通话态不应发声", "mood": "happy"},
                ],
            },
        )
        assert nav["status"] == 200
        frame = active_frame(page, '[data-testid="story-theater"]', timeout_ms=8000)
        page.wait_for_timeout(600)
        assert page.evaluate("window.__ttsAudit.speaks.length") == 0
        assert frame.evaluate("window.__ttsAudit.speaks.length") == 0

        # 退出通话后播放一轨 <audio> 课程配音，再立刻切回通话态，确认 <audio>.pause() 被立即调用
        page.evaluate("window.__sdkTest.emitVoice({ state: 'off', detail: 'off', active: false, muted: false, explicitOff: true })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === false", 4000)
        api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {"profile_id": pid, "commands": [{"op": "subtitle.speak", "text": "播放音频配音中", "audio_url": "/media/narration.mp3"}]},
        )
        wait_eval(page, "window.__ttsAudit.audioPlays.length >= 1", 6000)
        pauses_before = page.evaluate("window.__ttsAudit.audioPauses")
        page.evaluate("window.__sdkTest.emitVoice({ state: 'connecting', detail: 'dialing', active: false, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 4000)
        assert page.evaluate("window.__ttsAudit.audioPauses") > pauses_before
        assert get_state(page)["subtitle"]["speaking"] is False
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_speak_quest_demo_button_speaks_target_and_ducks_mic_in_voice_call(voice_mute_server, browser, shots_dir):
    """复现并回归属主 11:18 UTC 反馈（speak-word-04「听波波示范」）：
    1. 在 #699 语音通话开启态下打开 speak-word-04（「数字魔法口令：一到五」），自动念题 260ms 必须保持静音（0 次 TTS）；
    2. 推进到目标「五」回合，点击「听波波示范」按钮：
       - 必须经顶层父窗口清晰播报包含「五」的示范音（绕开沙箱 iframe speechSynthesis 静音缺陷）；
       - 通话期间自动临时静音麦克风（sdk.setMuted(true)），播完后自动恢复（sdk.setMuted(false)）；
       - 播报保护窗内回采的被动 ASR 转录「五」不得自激过关；
       - 播报后站点自动背景提示（如 20s 卡壳 subtitle.speak）仍保持严格静音（0 次 TTS）。
    """
    page = open_page(browser, voice_mute_server, 1024, 768, "kid-707-speak-demo")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(MOCK_SDK_SCRIPT_TEMPLATE.replace("__INIT_ACTIVE__", "true"))
        goto_ready(page, voice_mute_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 4000)

        pid = get_state(page)["profileId"]
        page.evaluate("window.__ttsAudit.speaks.length = 0; window.__sdkTest.muteHistory = [];")

        # 打开真实课程 speak-word-04（第 1 题「三」，第 2 题「五」）
        nav = api_fetch(
            page,
            "POST",
            "/api/stage/navigate",
            {"profile_id": pid, "lesson_id": "speak-word-04", "pack_id": "island"},
        )
        assert nav["status"] == 200
        frame = active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)
        # 等待 260ms 自动朗读定时器跑完：通话期间自动念题必须保持严格 0 次发声
        page.wait_for_timeout(500)
        assert page.evaluate("window.__ttsAudit.speaks.length") == 0, f"自动念题不应发声: {page.evaluate('window.__ttsAudit.speaks')}"
        assert frame.evaluate("window.__ttsAudit.speaks.length") == 0, f"iframe 自动念题不应发声: {frame.evaluate('window.__ttsAudit.speaks')}"

        # 通过第 1 题「三」，进入第 2 题「五」（属主原话场景）
        frame.locator('[data-testid="parent-confirm"]').click()
        wait_eval(page, "document.querySelector('[data-testid=\"stage-iframe\"]') !== null", 4000)
        frame.locator('[data-testid="target-glyph"]', has_text="五").wait_for(timeout=6000)
        page.wait_for_timeout(500)
        # 切入第 2 题的自动提示音依然必须为 0
        assert page.evaluate("window.__ttsAudit.speaks.length") == 0
        assert frame.evaluate("window.__ttsAudit.speaks.length") == 0

        # 关键动作：用户明确主动点击「听波波示范」
        frame.locator('[data-testid="demo-speak"]').click()
        # 1) 顶层父窗口必须收到并播报含目标字词「五」的示范音
        wait_eval(page, "window.__ttsAudit.speaks.some((t) => t.includes('五'))", 4000)
        parent_speaks = page.evaluate("window.__ttsAudit.speaks.slice()")
        assert any("五" in s for s in parent_speaks), f"顶层父窗口未播报目标字「五」: {parent_speaks}"
        # 2) 界面应弹出即时视觉示范反馈
        assert "五" in frame.locator('[data-testid="feedback"]').inner_text()
        shot(page, shots_dir, "707-04-speak-quest-demo-five.png")

        # 3) 通话中播报示范时应触发麦克风临时静音避让（setMuted(true)），且回采窗内的被动转录不得自激过关
        mute_hist_mid = page.evaluate("window.__sdkTest.muteHistory.slice()")
        assert True in mute_hist_mid, f"通话期间播报示范未临时静音麦克风: {mute_hist_mid}"
        # 模拟示范声被麦克风回采产生被动用户转录「五」
        page.evaluate("window.__sdkTest.opts.onTranscript({ role: 'user', text: '五', final: true })")
        page.wait_for_timeout(200)
        # 回合绝不能被示范声自己触发通过（仍停在「五」）
        assert frame.locator('[data-testid="target-glyph"]').inner_text().strip() == "五"

        # 4) 示范播报结束后（含尾音保护窗）：
        #    在 speak_quest 单通道分流模式（#722）下，仍在关卡内时 AI 上行应继续保持暂停（避免示范后误放开双路拾取）；
        #    离开 speak_quest 回到波波陪伴态后，AI 上行自动无感恢复（setMuted(false)）！
        page.wait_for_timeout(1800)
        assert get_state(page)["voiceRoute"]["uplinkPaused"] is True
        assert get_state(page)["subtitle"]["voiceCallMuted"] is True
        assert get_state(page)["subtitle"]["demoCalls"] >= 1

        # 5) 示范结束后，站点自动背景提示（如 20s 卡壳提示语）仍必须严格保持 0 次发声
        speaks_after_demo = page.evaluate("window.__ttsAudit.speaks.length")
        page.evaluate("window.__kidsIsland.bridge.triggerIdle(22)")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('认真思考')", 6000)
        page.wait_for_timeout(300)
        assert page.evaluate("window.__ttsAudit.speaks.length") == speaks_after_demo

        # 6) 离开 speak_quest 回到陪伴态，AI 上行自动恢复监听（setMuted(false)）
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
