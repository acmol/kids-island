"""目标 #821 专项自动化测试：去掉「网站播报开关」、轻音效保留、单一音频仲裁器（AudioArbiter）与假麦克风正常音量 WAV 双视口 E2E。

覆盖范围：
1. 前端 ES 模块单元测试（真实浏览器引擎加载 /js/audio-arbiter.js、/js/audio.js、/js/supai-sdk-bridge.js）：
   - AudioArbiter 全状态流转（进关本地播报 -> AI 开口毫秒级打断 -> 用户开口毫秒级打断并清空排队）；
   - 严格优先级：user > ai > local，硬不变式 activeSpeakerCount <= 1 / maxConcurrentSpeakers <= 1 / overlapViolations === 0；
   - 轻提示音效（SFX）永不封杀（enabled === true），随场景平滑闪避增益；
   - 看门狗超时兜底：模拟播报挂死不触发 onend/onerror，看门狗自动自愈并释放状态；
   - localSpeech 盲听零泄题脱敏 + 敏感凭证脱敏（Bearer / parent_token / supai_session）；
   - SupaiSdkBridge 向后兼容 onLocalSpeechInterrupt / reportLocalSpeechStart / reportLocalSpeechEnd；
2. Playwright + Chromium 假麦克风正常音量 WAV 双视口 E2E（390×844 手机端 + 1024×768 iPad 横屏）：
   - 使用 --use-fake-device-for-media-stream + --use-file-for-fake-audio-capture=<正常音量 16kHz PCM16 WAV>；
   - 验证页面无「网站播报开关」（#btn-voice / data-testid="voice-toggle" 均不存在）；
   - 真实采集假麦克风 WAV 音频流并确认 RMS > 0.05（非静音正常音量）；
   - 进关有本地非 AI 播报并同步更新 localSpeech（含 pushState 与 reportLocalSpeechStart/End）；
   - 轻音效在语音通话期间始终可用（sfx.plays 递增、sfxMix.enabled === true）；
   - AI speaking / 用户开口（onLocalSpeechInterrupt + 假麦克风真实人声能量）毫秒级停止本地播报，同刻发声源 <= 1；
   - 看门狗与播报结束后收音/监听可靠恢复不锁死（uplinkPaused === false）；
   - 0 console error / 0 pageerror / 0 横向溢出，附双视口脱敏截图；
   - 安全边界验证（sandbox="allow-scripts"、家长锁私密标记、状态无密钥泄露）。
"""
from __future__ import annotations

import math
import os
import shutil
import socket
import struct
import tempfile
import threading
import time
import wave
from pathlib import Path

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实服务 #821 音频仲裁单测与假麦克风 WAV 双视口 E2E 测试",
)


def _generate_normal_volume_wav(dest: Path, duration_sec: float = 3.0, sample_rate: int = 16000) -> Path:
    """生成正常人声音量（RMS ~0.16）的 16kHz 单声道 PCM16 WAV 文件，供 Chromium 假麦克风采集。"""
    n_samples = int(sample_rate * duration_sec)
    frames = bytearray()
    for i in range(n_samples):
        t = i / sample_rate
        # 模拟语音基频与泛音（220Hz + 440Hz + 660Hz），幅度 0.35（非静音、不削波）
        sample = (
            0.18 * math.sin(2.0 * math.pi * 220.0 * t)
            + 0.14 * math.sin(2.0 * math.pi * 440.0 * t)
            + 0.08 * math.sin(2.0 * math.pi * 660.0 * t)
        )
        clamped = max(-0.95, min(0.95, sample))
        frames += struct.pack("<h", int(clamped * 32767))
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return dest


TTS_AUDIT_821_SCRIPT = """
(() => {
  const audit = {
    speaks: [],
    cancels: 0,
    audioPlays: [],
    audioPauses: 0,
    stuckMode: false,
  };
  window.__ttsAudit821 = audit;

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
      if (!audit.stuckMode && u && typeof u.onend === "function") {
        const dur = Number(window.__ttsFakeDurMs || 900);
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
  window.Audio = FakeAudio;
})();
"""

MOCK_SDK_821_SCRIPT = """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__sdk821 = {
    opts: null,
    voiceActive: true,
    uplinkPaused: false,
    uplinkHistory: [],
    pushSnapshots: [],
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
    emitTranscript(tr) {
      if (this.opts && typeof this.opts.onTranscript === "function") {
        this.opts.onTranscript(tr);
      }
    },
  };
  window.SupaiSiteSDK = {
    create(opts) {
      window.__sdk821.opts = opts;
      return {
        clientId: "cl_821_e2e",
        isVoiceActive() { return window.__sdk821.voiceActive; },
        isUplinkPaused() { return window.__sdk821.uplinkPaused; },
        setUplinkPaused(paused, reason) {
          window.__sdk821.uplinkPaused = !!paused;
          window.__sdk821.uplinkHistory.push({ paused: !!paused, reason: String(reason || ""), ts: Date.now() });
        },
        reportLocalSpeechStart(info) {
          window.__sdk821.localSpeechStarts.push({ ...info, ts: Date.now() });
        },
        reportLocalSpeechEnd(info) {
          window.__sdk821.localSpeechEnds.push({ ...info, ts: Date.now() });
        },
        async init() {
          if (opts.onVoiceState) {
            opts.onVoiceState({ state: "listening", detail: "boot_listening", active: true, muted: false, explicitOff: false });
          }
          return {
            task_no: 2390,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            voice_enabled_pref: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState(po) {
          const snap = typeof opts.getState === "function" ? opts.getState() : null;
          window.__sdk821.pushSnapshots.push({ po, snap, ts: Date.now() });
          return { ok: true, seq: window.__sdk821.pushSnapshots.length };
        },
        async startVoice() {
          window.__sdk821.emitVoice({ state: "listening", detail: "started", active: true, muted: false, explicitOff: false });
          return { ok: true };
        },
        stopVoice() {
          window.__sdk821.emitVoice({ state: "off", detail: "user_off", active: false, muted: false, explicitOff: true });
        },
        setMuted(m) {
          this.setUplinkPaused(!!m, "setMuted");
        },
        async toggleVoice() {
          if (window.__sdk821.voiceActive) { this.stopVoice(); return false; }
          await this.startVoice(); return true;
        },
        destroy() {},
      };
    },
  };
})();
"""


@pytest.fixture(scope="module")
def server_821():
    tmp = Path(tempfile.mkdtemp(prefix="kids-821-e2e-"))
    wav_path = _generate_normal_volume_wav(tmp / "normal_voice_16k.wav", duration_sec=3.0, sample_rate=16000)
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="821-e2e-secret",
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
    assert uv.started, "821 uvicorn 未能在 6 秒内启动"
    yield {
        "base_url": f"http://127.0.0.1:{port}",
        "db_path": settings.db_path,
        "wav_path": wav_path,
        "external": False,
        "owner": None,
    }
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
        page.wait_for_timeout(100)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:120]} last={last}")


def test_frontend_unit_audio_arbiter_sfx_and_sdk_bridge(server_821, browser):
    """前端 ES 模块单元测试：覆盖 AudioArbiter 全状态流转、零叠音打断、轻音效保留、看门狗自愈、盲听脱敏与 SDK 兼容接口。"""
    page = open_page(browser, server_821, 1024, 768, "unit-821")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.goto(server_821["base_url"], wait_until="domcontentloaded")
        result = page.evaluate(
            """async () => {
              const { AudioArbiter, BLIND_SAFE_SPEECH_LABEL, sanitizeLocalSpeechText } = await import("/js/audio-arbiter.js");
              const { Sfx, SubtitleTrack } = await import("/js/audio.js");
              const { extractSdkSpeakerFlags } = await import("/js/supai-sdk-bridge.js");

              const events = [];
              let deferredExecuted = 0;
              const stops = [];
              const mixUpdates = [];

              const arbiter = new AudioArbiter({
                defaultWatchdogMs: 260,
                minWatchdogMs: 120,
                deferredDelayMs: 40,
                onStopLocalPlayback: (reason) => stops.push(reason),
                onExecuteDeferred: (payload) => { deferredExecuted += 1; events.push(["deferred_exec", payload.text]); },
                onLocalSpeechChange: (phase, ls, meta) => events.push([phase, ls.speaking, ls.currentText, ls.lastSpokenText, meta.reason]),
                onMixDuckChange: (d) => mixUpdates.push({ ...d }),
              });

              // 1. 进关本地播报在通话待命态下正常放行，并更新 localSpeech
              arbiter.setVoiceCallActive(true, "call_listening");
              const d1 = arbiter.requestLocalSpeech({ text: "欢迎来到数学岛，一起数一数！", source: "narration" });
              if (!d1.allowed || !d1.localSpeech.speaking || d1.localSpeech.currentText !== "欢迎来到数学岛，一起数一数！") {
                throw new Error("T1 进关本地播报应放行并更新 localSpeech");
              }
              if (arbiter.getState().activeChannel !== "local" || arbiter.getState().activeSpeakerCount !== 1) {
                throw new Error("T1 活跃通道应为 local 且发声源数=1");
              }

              // 2. AI 开口说话（speaking）立即毫秒级打断本地播报，零叠音（activeSpeakerCount <= 1）
              arbiter.setAiSpeaking(true, "sdk_ai_speaking");
              const s2 = arbiter.getState();
              if (s2.localSpeaking || s2.localSpeech.speaking || s2.activeChannel !== "ai" || s2.activeSpeakerCount !== 1) {
                throw new Error("T2 AI 开口必须立即打断本地播报: " + JSON.stringify(s2));
              }
              if (s2.localSpeech.lastSpokenText !== "欢迎来到数学岛，一起数一数！" || !s2.localSpeech.endedAt) {
                throw new Error("T2 结束后应保留 lastSpokenText 与 endedAt");
              }

              // 3. AI 正在说话期间：普通自动导语直接让路（不叠音），essentialPrompt 进入单槽错峰队列
              const dAuto = arbiter.requestLocalSpeech({ text: "普通自动导语", source: "narration", essentialPrompt: false });
              if (dAuto.allowed || dAuto.deferred) {
                throw new Error("T3 AI 说话期间普通自动导语应让路不发声");
              }
              const dEss = arbiter.requestLocalSpeech({ text: "听一听哪个是日字", source: "essential_prompt", essentialPrompt: true, keepSubtitle: true });
              if (dEss.allowed || !dEss.deferred) {
                throw new Error("T3 AI 说话期间 essentialPrompt 应错峰排队");
              }

              // 4. 用户开口打断（最高优先级）：立即清空排队队列且阻断新的本地播报
              arbiter.setAiSpeaking(false, "ai_done");
              arbiter.setUserSpeaking(true, "user_barge_in");
              if (arbiter.getState().hasDeferredPrompt) {
                throw new Error("T4 用户开口必须清空等待队列");
              }
              const dUserBlk = arbiter.requestLocalSpeech({ text: "不应打断用户说话", source: "user_demo", userInitiated: true });
              if (dUserBlk.allowed || dUserBlk.reason !== "user_speaking") {
                throw new Error("T4 用户说话期间本地播报必须让路");
              }
              arbiter.setUserSpeaking(false, "user_done");

              // 5. 盲听模式 localSpeech 脱敏（严守 #702 零泄题）与敏感信息脱敏
              const dBlind = arbiter.requestLocalSpeech({ text: "找出汉字：太阳的日", source: "essential_prompt", essentialPrompt: true, keepSubtitle: true });
              if (!dBlind.allowed || dBlind.localSpeech.currentText !== BLIND_SAFE_SPEECH_LABEL || dBlind.localSpeech.currentText.includes("日")) {
                throw new Error("T5 盲听模式 localSpeech 必须脱敏零泄题: " + JSON.stringify(dBlind.localSpeech));
              }
              const cleanCred = sanitizeLocalSpeechText("测试 Bearer secret123456 parent_token=abc supai_session=xyz");
              if (cleanCred.includes("secret123456") || cleanCred.includes("parent_token=abc") || cleanCred.includes("supai_session=xyz")) {
                throw new Error("T5 敏感凭证未被脱敏: " + cleanCred);
              }

              // 6. 看门狗超时兜底：故意不调用 finishLocalSpeech，等待 220ms 后自动自愈解锁
              const rescuesBefore = arbiter.getState().metrics.watchdogRescues;
              arbiter.stopLocalSpeech("prep_watchdog");
              const dStuck = arbiter.requestLocalSpeech({ text: "模拟卡死播报", source: "narration", watchdogMs: 140 });
              if (!dStuck.allowed) throw new Error("T6 应放行看门狗测试播报");
              await new Promise((r) => setTimeout(r, 240));
              const sAfterWatchdog = arbiter.getState();
              if (sAfterWatchdog.localSpeaking || sAfterWatchdog.localSpeech.speaking || sAfterWatchdog.metrics.watchdogRescues !== rescuesBefore + 1) {
                throw new Error("T6 看门狗未按期自愈: " + JSON.stringify(sAfterWatchdog));
              }

              // 7. 轻提示音效（SFX）独立保留：无论通话/AI说话/本地播报，均保持 enabled=true 且按场景柔和闪避
              const sfx = new Sfx();
              sfx.setMixDuck({ voiceCall: true, aiSpeaking: true });
              sfx.play("correct");
              sfx.play("star");
              const sfxState = sfx.getMixState();
              if (!sfxState.enabled || sfxState.plays !== 2 || !(sfxState.mixGain > 0.2 && sfxState.mixGain < 0.6)) {
                throw new Error("T7 轻音效在通话与 AI 说话期间必须保持启用且轻音量闪避: " + JSON.stringify(sfxState));
              }

              // 8. SubtitleTrack 已彻底移除 toggleVoice 播报开关方法
              if (typeof SubtitleTrack.prototype.toggleVoice !== "undefined") {
                throw new Error("T8 SubtitleTrack 不应残留 toggleVoice 播报开关方法");
              }

              // 9. extractSdkSpeakerFlags 正确识别 AI 说话与用户开口
              const fAi = extractSdkSpeakerFlags({ state: "speaking" });
              const fUser1 = extractSdkSpeakerFlags({ state: "user_speaking" });
              const fUser2 = extractSdkSpeakerFlags({ state: "listening", userSpeaking: true });
              if (!fAi.aiSpeaking || fAi.userSpeaking || !fUser1.userSpeaking || !fUser2.userSpeaking) {
                throw new Error("T9 SDK 说话人状态解析失败");
              }

              // 10. 零叠音硬不变式校验
              const finalMetrics = arbiter.getState().metrics;
              if (finalMetrics.overlapViolations !== 0 || finalMetrics.maxConcurrentSpeakers > 1) {
                throw new Error("T10 违反零叠音硬不变式: " + JSON.stringify(finalMetrics));
              }

              arbiter.destroy();
              return {
                ok: true,
                metrics: finalMetrics,
                stopsCount: stops.length,
                sfxState,
                deferredExecuted,
                eventsCount: events.length,
              };
            }"""
        )
        assert result["ok"] is True
        assert result["metrics"]["overlapViolations"] == 0
        assert result["metrics"]["maxConcurrentSpeakers"] <= 1
        assert result["metrics"]["watchdogRescues"] >= 1
        assert result["metrics"]["interruptCount"] >= 1
        assert result["sfxState"]["enabled"] is True
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_e2e_fake_mic_normal_wav_dual_viewport_audio_arbiter(server_821, playwright_inst, shots_dir):
    """Playwright + Chromium 假麦克风正常音量 WAV 双视口 E2E（390×844 手机端 + 1024×768 iPad 横屏）。"""
    wav_path = server_821["wav_path"]
    assert wav_path.exists() and wav_path.stat().st_size > 10000

    fake_mic_browser = playwright_inst.chromium.launch(
        headless=True,
        args=[
            "--disable-dev-shm-usage",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav_path}",
            "--autoplay-policy=no-user-gesture-required",
        ],
    )
    try:
        for vw, vh, tag in ((390, 844, "mobile-390x844"), (1024, 768, "ipad-1024x768")):
            ctx = fake_mic_browser.new_context(
                viewport={"width": vw, "height": vh},
                permissions=["microphone"],
                extra_http_headers={"X-Supai-User": f"kid-821-{tag}"},
            )
            page = ctx.new_page()
            page_errors = []
            console_errors = []
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.on(
                "console",
                lambda m: console_errors.append(m.text)
                if m.type == "error" and "status of 404" not in (m.text or "")
                else None,
            )
            try:
                page.add_init_script("window.__ttsFakeDurMs = 2500;")
                page.add_init_script(TTS_AUDIT_821_SCRIPT)
                page.add_init_script(MOCK_SDK_821_SCRIPT)
                goto_ready(page, server_821["base_url"])
                wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
                wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

                # ① 页面彻底无「网站播报开关」，无横向溢出，布局规范
                assert page.locator('[data-testid="voice-toggle"]').count() == 0, f"{tag} 仍存在 voice-toggle 开关"
                assert page.locator("#btn-voice").count() == 0, f"{tag} 仍存在 #btn-voice 开关"
                assert "网站播报" not in page.locator("#subtitle-rail").inner_text()
                assert page.locator('[data-testid="call-toggle"]').is_visible()
                assert page.locator('[data-testid="bobo-talk-btn"]').is_visible()
                overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                assert overflow <= 0, f"{tag} 存在横向溢出: {overflow}px"
                if vw == 1024:
                    assert_layout(page, vw, vh, f"821-{tag}-home")

                # ② 真实假麦克风采集正常音量 WAV 验证（非静音 RMS > 0.05）
                mic_probe = page.evaluate(
                    """async () => {
                      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                      const track = stream.getAudioTracks()[0];
                      const ac = new (window.AudioContext || window.webkitAudioContext)();
                      if (ac.state === "suspended") await ac.resume();
                      const src = ac.createMediaStreamSource(stream);
                      const an = ac.createAnalyser();
                      an.fftSize = 256;
                      src.connect(an);
                      const buf = new Float32Array(an.fftSize);
                      let maxRms = 0;
                      for (let i = 0; i < 16; i++) {
                        await new Promise((r) => setTimeout(r, 35));
                        an.getFloatTimeDomainData(buf);
                        let sum = 0;
                        for (let k = 0; k < buf.length; k++) sum += buf[k] * buf[k];
                        const rms = Math.sqrt(sum / buf.length);
                        if (rms > maxRms) maxRms = rms;
                      }
                      stream.getTracks().forEach((t) => t.stop());
                      await ac.close();
                      return { label: track ? track.label : "", maxRms: Number(maxRms.toFixed(4)) };
                    }"""
                )
                assert mic_probe["maxRms"] > 0.05, f"{tag} 假麦克风正常音量 WAV 采集 RMS 过低: {mic_probe}"

                pid = get_state(page)["profileId"]

                # ③ 方案 A（#1064）：开启语音通话时进关 story_theater 严禁页面直放本地播报，而是转发给波波决定是否 [say]，轻音效保持可用
                page.evaluate("() => { window.__ttsAudit821.speaks.length = 0; window.__sdk821.localSpeechStarts.length = 0; window.__sdk821.pushSnapshots.length = 0; }")
                fwd_before = get_state(page).get("forwardedSpeechCount", 0)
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
                wait_eval(page, f"window.__kidsIsland.getState().forwardedSpeechCount > {fwd_before}", 6000)

                st_in_call = get_state(page)
                assert page.evaluate("window.__ttsAudit821.speaks.length") == 0, "通话开启态页面严禁直放本地 TTS"
                assert st_in_call["localSpeech"]["speaking"] is False
                assert st_in_call["lastForwardedSpeech"] and len(st_in_call["lastForwardedSpeech"]["text"]) > 0
                assert page.evaluate(
                    "() => window.__sdk821.pushSnapshots.some((x) => x.po && x.po.summary && x.po.summary.includes('读题提示'))"
                ) is True, f"{tag} 通话开启态页面播报未转发给站点助手"

                # 轻音效保留校验：通话中点击仍产生轻提示音效，绝不哑巴
                sfx_before = st_in_call["sfxPlays"]
                page.evaluate("() => { window.__kidsIsland.sfx.play('correct'); window.__kidsIsland.sfx.play('star'); }")
                st_sfx = get_state(page)
                assert st_sfx["sfxPlays"] == sfx_before + 2
                assert st_sfx["sfxMix"]["enabled"] is True
                assert 0.2 < st_sfx["sfxMix"]["mixGain"] < 0.8
                shot(page, shots_dir, f"821-{tag}-01-in-call-routed-no-switch.png")

                # ④ 切换到关通话态：本地播报正常发声并同步 localSpeech，随后 AI/通话打断毫秒级停止，同刻发声源 <= 1
                page.evaluate("window.__sdk821.emitVoice({ state: 'off', detail: 'user_off', active: false, muted: false, explicitOff: true })")
                wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 3000)
                frame.locator('[data-testid="read"]').click()
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 4000)
                st_speaking = get_state(page)
                assert st_speaking["audioArbiter"]["activeChannel"] == "local"
                assert st_speaking["audioArbiter"]["activeSpeakerCount"] == 1
                wait_eval(
                    page,
                    f"fetch('/api/profiles/{pid}/frontend/state').then(r => r.json()).then(d => !!(d && d.state && d.state.localSpeech && d.state.localSpeech.speaking))",
                    3000,
                )
                fe_state = api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/state")
                assert fe_state["status"] == 200
                active_fe = fe_state["data"].get("state") or {}
                assert "localSpeech" in active_fe, f"后端 frontend/state 缺少 localSpeech: {fe_state['data']}"
                assert active_fe["localSpeech"].get("speaking") is True

                cancels_before = page.evaluate("window.__ttsAudit821.cancels")
                page.evaluate("window.__sdk821.emitVoice({ state: 'speaking', detail: 'bobo_speaking', active: true, muted: false, explicitOff: false })")
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 2000)
                st_ai = get_state(page)
                assert st_ai["audioArbiter"]["activeChannel"] == "ai"
                assert st_ai["audioArbiter"]["activeSpeakerCount"] == 1
                assert st_ai["audioArbiter"]["metrics"]["overlapViolations"] == 0
                assert st_ai["audioArbiter"]["metrics"]["maxConcurrentSpeakers"] <= 1
                assert page.evaluate("window.__ttsAudit821.cancels") > cancels_before
                assert len(st_ai["localSpeech"]["lastSpokenText"]) > 0
                assert st_ai["localSpeech"]["endedAt"] is not None
                shot(page, shots_dir, f"821-{tag}-02-ai-interrupt-zero-overlap.png")

                # AI 说话期间下发新的自动导语：必须让路不叠音
                speaks_before_yield = page.evaluate("window.__ttsAudit821.speaks.length")
                api_fetch(
                    page,
                    "POST",
                    "/api/agent/command",
                    {"profile_id": pid, "commands": [{"op": "subtitle.speak", "text": "AI说话期自动导语应让路"}]},
                )
                page.wait_for_timeout(300)
                assert page.evaluate("window.__ttsAudit821.speaks.length") == speaks_before_yield

                # ⑤ 关通话本地播报 -> 模拟用户开口打断（onLocalSpeechInterrupt）瞬间停止且上行监听可靠恢复
                page.evaluate("window.__sdk821.emitVoice({ state: 'off', detail: 'user_off', active: false, muted: false, explicitOff: true })")
                wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 3000)
                frame.locator('[data-testid="read"]').click()
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)

                page.evaluate("window.__sdk821.emitInterrupt({ reason: 'user_voice_wav_barge_in' })")
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 2000)
                wait_eval(page, "window.__kidsIsland.getState().uplinkGate.paused === false", 2000)
                assert page.evaluate("window.__sdk821.uplinkPaused") is False

                # ⑥ 看门狗自愈实测：用户说完回到空闲态，模拟 speechSynthesis 挂死不回调 onend，看门狗自动解锁并恢复收音
                page.evaluate(
                    """() => {
                      window.__sdk821.emitVoice({ state: "off", detail: "user_done", active: false, muted: false, explicitOff: true, userSpeaking: false });
                      window.__ttsAudit821.stuckMode = true;
                      window.__kidsIsland.subtitle.speak({ text: "看门狗防卡死测试播报", watchdogMs: 220 });
                    }"""
                )
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 2000)
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 2500)
                wait_eval(page, "window.__kidsIsland.getState().uplinkGate.paused === false", 2500)
                st_final = get_state(page)
                assert st_final["audioArbiter"]["metrics"]["watchdogRescues"] >= 1
                assert st_final["audioArbiter"]["metrics"]["overlapViolations"] == 0
                assert st_final["audioArbiter"]["metrics"]["maxConcurrentSpeakers"] <= 1

                # ⑦ 安全与无错断言
                assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
                assert page.get_attribute("#parent-lock-layer", "data-supai-private") == "1"
                assert page.get_attribute("#parent-layer", "data-supai-private") == "1"
                dump = str(st_final)
                assert "821-e2e-secret" not in dump and "parent_token" not in dump
                overflow_end = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                assert overflow_end <= 0, f"{tag} 交互后出现横向溢出: {overflow_end}px"
                assert not page_errors, f"{tag} pageerror: {page_errors}"
                assert not console_errors, f"{tag} console.error: {console_errors}"
            finally:
                ctx.close()
    finally:
        fake_mic_browser.close()
