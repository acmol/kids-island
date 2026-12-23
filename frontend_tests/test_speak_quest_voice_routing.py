"""目标 #722 端到端与安全回归测试：启蒙岛语音答题关（speak_quest）单通道语音分流。

严格对照用户原话与验收标准：
1. 进入 speak_quest 且处于 #699 语音通话时，临时暂停向外部 AI 直发麦克风上行（优先探测 setUplinkPaused /
   setMicPaused / pauseUplink，优雅降级至线上原生 setMuted；保持通话连接与 AI 语音播报不断开）；
   离开关卡或整局通关后自动无感恢复通话上行；
2. 小朋友开口先由父窗口本地 ASR 识别并送入游戏本地判题：
   - 说对答案 / 命中：直接就地过关并触发游戏反馈，向 AI 助手转发次数严格为 0，且 PCM 上行帧严格为 0；
   - 说错 / 未命中 / 求助 / 闲聊：把该段转写文本附当前目标词/题面极简上下文转发给常驻站点助手，
     并验证短时间内重复转写的防抖与去重，以及助手开口教读期间本地 ASR 回声暂避；
3. 两项协同细节：
   - 核查 speak_quest iframe 具备 allow="autoplay; microphone" 且严守 sandbox="allow-scripts"（无 allow-same-origin），
     普通 HTML 沙箱保持 allow="autoplay" 最小权限；本地 ASR 与通话按单一时序协调无麦克风抢占；
   - 点击「听波波示范」播音期间同时暂避本地 ASR 与 AI 上行回采，播完后在 speak_quest 内仍保持 AI 上行暂停、
     仅恢复本地 ASR，离开关卡后再恢复 AI 上行；
4. 安全验证：
   - 伪造跨源/非活跃 iframe 的 stage.voice_judge 被拒绝；
   - 含敏感凭据样式（Bearer / supai_session / parent_token）与控制字符的转写内容在转发给 AI 前被脱敏与限长；
   - 来自 agent_action 的未命中判题绝不回环重发给 AI。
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
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实服务 #722 单通道语音分流测试",
)


MOCK_ENV_INIT_TEMPLATE = """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  const sdkMode = "__SDK_MODE__"; // "setMuted" | "setUplinkPaused" | "setMicPaused"

  // 1. 模拟可观测的 SpeechSynthesis，便于测试「听波波示范」与回声保护窗
  const ttsAudit = { speaks: [], cancels: 0 };
  window.__ttsAudit722 = ttsAudit;
  class FakeUtterance {
    constructor(text) {
      this.text = String(text || "");
      this.lang = "zh-CN";
      this.rate = 1;
      this.pitch = 1;
      this.onend = null;
      this.onerror = null;
    }
  }
  try {
    Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, writable: true, value: FakeUtterance });
  } catch (e) { window.SpeechSynthesisUtterance = FakeUtterance; }
  const fakeSynth = {
    speaking: false,
    pending: false,
    paused: false,
    getVoices() { return [{ lang: "zh-CN", name: "Fake Chinese" }]; },
    speak(u) {
      this.speaking = true;
      ttsAudit.speaks.push(String((u && u.text) || ""));
      ttsAudit.lastUtterance = u;
      setTimeout(() => {
        if (ttsAudit.lastUtterance === u && this.speaking) {
          this.speaking = false;
          if (typeof u.onend === "function") u.onend();
        }
      }, Number(window.__ttsDur722 || 450));
    },
    cancel() { this.speaking = false; ttsAudit.cancels += 1; },
    pause() {},
    resume() {},
  };
  try {
    Object.defineProperty(window, "speechSynthesis", { configurable: true, get() { return fakeSynth; } });
  } catch (e) {}

  // 2. 模拟浏览器原生 SpeechRecognition（记录 start/stop 次数与活跃实例，允许测试精准喂入孩子口语转写）
  const asrLog = { starts: 0, stops: 0, aborts: 0, active: false, instances: [], current: null };
  window.__asrTest = asrLog;
  asrLog.emitResult = (transcript, alternatives = []) => {
    const inst = asrLog.current;
    if (!inst || !asrLog.active || typeof inst.onresult !== "function") return false;
    const alts = [{ transcript: String(transcript), confidence: 0.96 }].concat(
      (alternatives || []).map((t) => ({ transcript: String(t), confidence: 0.8 }))
    );
    alts.isFinal = true;
    inst.onresult({ resultIndex: 0, results: [alts] });
    return true;
  };
  class FakeSpeechRecognition {
    constructor() {
      this.lang = "zh-CN";
      this.continuous = false;
      this.interimResults = false;
      this.maxAlternatives = 1;
      this.onstart = null;
      this.onresult = null;
      this.onerror = null;
      this.onend = null;
      asrLog.instances.push(this);
    }
    start() {
      asrLog.starts += 1;
      asrLog.active = true;
      asrLog.current = this;
      if (typeof this.onstart === "function") this.onstart();
    }
    stop() {
      asrLog.stops += 1;
      const wasActive = asrLog.active && asrLog.current === this;
      asrLog.active = false;
      if (asrLog.current === this) asrLog.current = null;
      if (wasActive && typeof this.onend === "function") this.onend();
    }
    abort() {
      asrLog.aborts += 1;
      this.stop();
    }
  }
  window.SpeechRecognition = FakeSpeechRecognition;
  window.webkitSpeechRecognition = FakeSpeechRecognition;

  // 3. 模拟同路平台 #699 SupaiSiteSDK，按 sdkMode 暴露不同上行暂停方法以验证能力探测与降级
  const sdkLog = {
    opts: null,
    voiceActive: true,
    uplinkPaused: false,
    muted: false,
    pauseCalls: [],
    pushNotifies: [],
    pushSilents: [],
    wsConnected: true,
    downlinkPlayed: 0,
    emitVoice(st) {
      this.voiceActive = !!(st && st.active);
      if (this.opts && typeof this.opts.onVoiceState === "function") this.opts.onVoiceState(st);
    },
    emitAssistantSay(text) {
      this.downlinkPlayed += 1;
      if (this.opts && typeof this.opts.onVoiceState === "function") {
        this.opts.onVoiceState({ state: "speaking", detail: "assistant_tts", active: true, muted: this.muted, explicitOff: false });
      }
      if (this.opts && typeof this.opts.onTranscript === "function") {
        this.opts.onTranscript({ role: "assistant", text: String(text), final: true });
      }
    },
    emitAssistantDone() {
      if (this.opts && typeof this.opts.onVoiceState === "function") {
        this.opts.onVoiceState({ state: this.muted ? "muted" : "listening", detail: "assistant_done", active: true, muted: this.muted, explicitOff: false });
      }
    },
  };
  window.__sdk722 = sdkLog;

  window.SupaiSiteSDK = {
    create(opts) {
      sdkLog.opts = opts;
      const inst = {
        clientId: "cl_722_test",
        isVoiceActive() { return sdkLog.voiceActive; },
        async init() {
          if (opts.onVoiceState) {
            opts.onVoiceState({ state: "listening", detail: "boot_active", active: true, muted: false, explicitOff: false });
          }
          return {
            task_no: 2119,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            voice_enabled_pref: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState(po) {
          const item = {
            notifyAgent: !!(po && po.notifyAgent),
            summary: String((po && po.summary) || ""),
            ts: Date.now(),
            snapshot: typeof opts.getState === "function" ? opts.getState() : null,
          };
          if (item.notifyAgent) sdkLog.pushNotifies.push(item);
          else sdkLog.pushSilents.push(item);
          return { ok: true, seq: sdkLog.pushNotifies.length + sdkLog.pushSilents.length };
        },
        async startVoice() {
          sdkLog.voiceActive = true;
          sdkLog.wsConnected = true;
          sdkLog.emitVoice({ state: "listening", detail: "started", active: true, muted: sdkLog.muted, explicitOff: false });
          return { ok: true };
        },
        stopVoice() {
          sdkLog.voiceActive = false;
          sdkLog.wsConnected = false;
          sdkLog.emitVoice({ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true });
        },
        setMuted(m) {
          sdkLog.muted = !!m;
          sdkLog.uplinkPaused = !!m;
          sdkLog.pauseCalls.push({ method: "setMuted", paused: !!m, ts: Date.now() });
          if (opts.onVoiceState) {
            opts.onVoiceState({
              state: sdkLog.voiceActive ? (m ? "muted" : "listening") : "off",
              detail: m ? "muted" : "unmuted",
              active: sdkLog.voiceActive,
              muted: !!m,
              explicitOff: false,
            });
          }
        },
        async toggleVoice() {
          if (sdkLog.voiceActive) { this.stopVoice(); return false; }
          await this.startVoice(); return true;
        },
        destroy() {},
      };
      if (sdkMode === "setUplinkPaused") {
        inst.setUplinkPaused = function (p) {
          sdkLog.uplinkPaused = !!p;
          sdkLog.pauseCalls.push({ method: "setUplinkPaused", paused: !!p, ts: Date.now() });
        };
      } else if (sdkMode === "setMicPaused") {
        inst.setMicPaused = function (p) {
          sdkLog.uplinkPaused = !!p;
          sdkLog.pauseCalls.push({ method: "setMicPaused", paused: !!p, ts: Date.now() });
        };
      }
      return inst;
    },
  };
})();
"""


@pytest.fixture(scope="module")
def routing_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-722-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="722-e2e-secret",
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
    assert uv.started, "722 uvicorn 未能在 6 秒内启动"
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
        page.wait_for_timeout(100)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:140]} last={last}")


def test_speak_quest_single_channel_routing_full_loop(routing_server, browser, shots_dir):
    """核心端到端验证：
    1. 进入 speak-word-01（日/月/水）自动暂停 AI 语音上行（降级调用线上原生 setMuted(true)），保持通话在线，启动父窗口单路本地 ASR；
    2. 校验 iframe 具备 allow="autoplay; microphone" 且保持 sandbox="allow-scripts"（无 allow-same-origin）；
    3. 说对第 1 题「太阳」（日别名）：本地判题直接过关，向 AI 助手转发次数严格为 0；
    4. 第 2 题「月」说错/求助「波波这个字怎么念呀」：转发给常驻站点助手（附关卡/目标词上下文），短时间重复说同句防抖去重；
    5. 助手播报教读「月」期间，本地 ASR 自动暂避回声（不把波波教读误判成孩子答对）；
    6. 点击「听波波示范」期间，本地 ASR 暂停且 AI 上行保持暂停；示范播完后在 speak_quest 内 AI 上行仍保持暂停，仅恢复本地 ASR；
    7. 说对「月亮」与「水」完成整局通关，或离开关卡回到波波陪伴态后，自动无感恢复 AI 语音上行（setMuted(false)）。
    """
    page = open_page(browser, routing_server, 1024, 768, "kid-722-main")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(MOCK_ENV_INIT_TEMPLATE.replace("__SDK_MODE__", "setMuted"))
        goto_ready(page, routing_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 初始处于波波陪伴态：AI 通话上行正常开启，本地 ASR 未启动
        st0 = get_state(page)
        assert st0["voiceRoute"]["active"] is False
        assert st0["voiceRoute"]["uplinkPaused"] is False
        assert page.evaluate("window.__asrTest.active") is False

        # 1. 进入 speak-word-01（魔法自然字：日·月·水）
        open_lesson(page, "speak-word-01", 'iframe[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)
        fr.locator('[data-testid="target-glyph"]', has_text="日").wait_for(timeout=6000)

        # 验证 AI 上行已自动暂停（且通话连接不断开），父窗口单路本地 ASR 已启动
        wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === true", 4000)
        wait_eval(page, "window.__asrTest.active === true", 4000)
        vr1 = get_state(page)["voiceRoute"]
        assert vr1["active"] is True
        assert vr1["uplinkPauseMethod"] == "setMuted"
        assert "speak_quest" in vr1["pauseReasons"]
        assert page.evaluate("window.__sdk722.wsConnected === true && window.__sdk722.uplinkPaused === true")

        # 验证 iframe allow="autoplay; microphone" 且严格保持 sandbox="allow-scripts"
        iframe_attrs = page.evaluate("""() => {
            const f = document.querySelector('iframe[data-testid="stage-iframe"]');
            return { sandbox: f.getAttribute('sandbox'), allow: f.getAttribute('allow') };
        }""")
        assert iframe_attrs["sandbox"] == "allow-scripts"
        assert "microphone" in (iframe_attrs["allow"] or "") and "autoplay" in (iframe_attrs["allow"] or "")
        assert_layout(page, 1024, 768, "speak_quest 单通道分流横屏")
        shot(page, shots_dir, "722-01-speak-quest-uplink-paused.png")

        # 2. 小朋友说对第 1 题「太阳」（「日」的合法别名）→ 本地过关，0 发 AI！
        page.evaluate("window.__sdk722.pushNotifies.length = 0")
        assert page.evaluate("window.__asrTest.emitResult('太阳')") is True
        fr.locator('[data-testid="target-glyph"]', has_text="月").wait_for(timeout=6000)
        assert page.evaluate("window.__sdk722.pushNotifies.length") == 0, "说对答案绝不能再转发给 AI 助手"
        assert get_state(page)["voiceRoute"]["localMatchedCount"] == 1
        assert get_state(page)["voiceRoute"]["forwardedToAiCount"] == 0
        shot(page, shots_dir, "722-02-local-matched-zero-ai.png")

        # 3. 第 2 题「月」，小朋友说错/求助：「波波这个字怎么念呀」→ 必须转发给常驻 AI 助手（带目标词极简上下文）
        assert page.evaluate("window.__asrTest.emitResult('波波这个字怎么念呀')") is True
        wait_eval(page, "window.__sdk722.pushNotifies.length === 1", 4000)
        notified = page.evaluate("window.__sdk722.pushNotifies[0]")
        assert "月" in notified["summary"], f"转发摘要缺少目标词上下文: {notified}"
        assert "波波这个字怎么念呀" in notified["summary"], f"转发摘要缺少孩子原话: {notified}"
        assert get_state(page)["voiceRoute"]["forwardedToAiCount"] == 1

        # 3b. 防抖去重：紧接着短时间内重复发出同一句未命中转写，绝不重复轰炸 AI（在截图之前立即验证防抖窗口）
        assert page.evaluate("window.__asrTest.emitResult('波波这个字怎么念呀')") is True
        page.wait_for_timeout(300)
        assert page.evaluate("window.__sdk722.pushNotifies.length") == 1, "短时间重复未命中应被防抖去重"
        assert get_state(page)["voiceRoute"]["dedupedCount"] >= 1
        shot(page, shots_dir, "722-03-unmatched-forwarded-to-ai.png")

        # 4. AI 助手通过不断线的下行语音开口教读「月」→ 本地 ASR 暂避，绝不误把助手教读当孩子答对
        page.evaluate("window.__sdk722.emitAssistantSay('这个字念月，弯弯的月亮的月！')")
        wait_eval(page, "window.__asrTest.active === false", 4000)
        assert "弯弯的月亮" in get_state(page)["subtitle"]["text"]
        assert fr.locator('[data-testid="target-glyph"]').inner_text().strip() == "月"
        # 助手播完后经冷却窗自动恢复本地 ASR，且 AI 上行仍保持暂停
        page.evaluate("window.__sdk722.emitAssistantDone()")
        wait_eval(page, "window.__asrTest.active === true", 4000)
        assert page.evaluate("window.__sdk722.uplinkPaused === true")

        # 5. 点击「听波波示范」→ 播音期间本地 ASR 暂停且 AI 上行保持暂停，播完后在 speak_quest 内 AI 上行仍暂停、本地 ASR 恢复
        page.evaluate("window.__ttsAudit722.speaks.length = 0")
        fr.locator('[data-testid="demo-speak"]').click()
        wait_eval(page, "window.__ttsAudit722.speaks.some((s) => s.includes('月'))", 4000)
        assert page.evaluate("window.__asrTest.active === false"), "示范播音期间必须暂停本地 ASR"
        assert page.evaluate("window.__sdk722.uplinkPaused === true"), "示范播音期间 AI 上行必须保持暂停"
        shot(page, shots_dir, "722-04-demo-speak-dual-duck.png")
        # 等待示范播完 + 尾音冷却
        wait_eval(page, "window.__asrTest.active === true", 5000)
        assert page.evaluate("window.__sdk722.uplinkPaused === true"), "在 speak_quest 内示范播完后绝不能误恢复 AI 上行"
        assert fr.locator('[data-testid="target-glyph"]').inner_text().strip() == "月"

        # 6. 离开 speak_quest（切回波波陪伴 / 或切换到其他非语音关）→ 自动停止本地 ASR 并无感恢复 AI 上行
        push_command(page, {"op": "stage.show", "kind": "companion", "scene": "island"})
        wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === false", 4000)
        assert page.evaluate("window.__sdk722.uplinkPaused === false")
        assert page.evaluate("window.__asrTest.active === false")
        assert get_state(page)["voiceRoute"]["resumeTransitions"] >= 1
        shot(page, shots_dir, "722-05-left-stage-uplink-restored.png")

        # 7. 再进入 speak-word-01 并全部说对通关 → 通关后同样自动恢复 AI 上行（方便孩子和波波聊下一关）
        open_lesson(page, "speak-word-01", 'iframe[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)
        wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === true && window.__asrTest.active === true", 5000)
        page.evaluate("window.__sdk722.pushNotifies.length = 0")
        for idx, word in enumerate(["日", "月亮", "水"]):
            assert page.evaluate(f"window.__asrTest.emitResult({word!r})") is True
            if idx < 2:
                page.wait_for_timeout(1750)
        fr2.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)
        wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === false", 5000)
        # 3 题全对期间，没有产生任何【语音答题未命中/求助】转发（仅允许整局结束的【游戏结束】通知）
        notifies_after_clear = page.evaluate("window.__sdk722.pushNotifies.map((x) => x.summary)")
        assert not any("语音答题" in s for s in notifies_after_clear), f"全对通关不应产生语音答题转发: {notifies_after_clear}"
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_sdk_capability_detection_prefers_set_uplink_paused(routing_server, browser):
    """验证能力探测优先级：当同路 SDK 提供 setUplinkPaused 或 setMicPaused 时优先调用，而非降级到 setMuted。"""
    for mode in ("setUplinkPaused", "setMicPaused"):
        page = open_page(browser, routing_server, 1024, 768, f"kid-722-cap-{mode}")
        try:
            page.add_init_script(MOCK_ENV_INIT_TEMPLATE.replace("__SDK_MODE__", mode))
            goto_ready(page, routing_server["base_url"])
            wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
            open_lesson(page, "speak-word-01", 'iframe[data-testid="stage-iframe"]')
            active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)
            wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === true", 4000)
            vr = get_state(page)["voiceRoute"]
            assert vr["uplinkPauseMethod"] == mode, f"期望优先命中 {mode}，实际 {vr}"
            calls = page.evaluate("window.__sdk722.pauseCalls")
            assert any(c["method"] == mode and c["paused"] is True for c in calls), calls
            push_command(page, {"op": "stage.show", "kind": "companion", "scene": "island"})
            wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === false", 4000)
            calls2 = page.evaluate("window.__sdk722.pauseCalls")
            assert calls2[-1]["method"] == mode and calls2[-1]["paused"] is False, calls2
        finally:
            close_page(page)


def test_voice_routing_security_boundaries_and_sanitization(routing_server, browser):
    """安全验证：
    1. 普通 AI HTML 沙箱 iframe 不授予 microphone 权限（保持 allow="autoplay" 最小权限）；
    2. 来自非活跃 iframe / 顶层伪造的 stage.voice_judge 消息被直接拦截，0 转发给 AI；
    3. 含敏感凭据样式（Bearer / supai_session / parent_token）与控制字符的未命中转写被脱敏且限长；
    4. AI 通过 stage.act voice_answer 下发的未命中（accepted:false）不回环转发给 AI。
    """
    page = open_page(browser, routing_server, 1024, 768, "kid-722-security")
    try:
        page.add_init_script(MOCK_ENV_INIT_TEMPLATE.replace("__SDK_MODE__", "setMuted"))
        goto_ready(page, routing_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 1. AI HTML 沙箱不给 microphone 权限
        push_command(page, {"op": "stage.show", "kind": "html", "html": "<div data-testid='mini-html'>hi</div>"})
        active_frame(page, '[data-testid="mini-html"]', timeout_ms=8000)
        html_iframe = page.evaluate("""() => {
            const f = document.querySelector('iframe[data-testid="stage-iframe"]');
            return { sandbox: f.getAttribute('sandbox'), allow: f.getAttribute('allow') };
        }""")
        assert html_iframe["sandbox"] == "allow-scripts"
        assert "microphone" not in (html_iframe["allow"] or "")

        # 2. 进入 speak-word-01，尝试从父窗口伪造 stage.voice_judge（source !== activeIframe.contentWindow）
        open_lesson(page, "speak-word-01", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)
        wait_eval(page, "window.__kidsIsland.getState().voiceRoute.uplinkPaused === true", 4000)
        page.evaluate("window.__sdk722.pushNotifies.length = 0")
        page.evaluate("""() => {
            window.postMessage({
                source: 'kids-island-stage',
                stage: 'stage.voice_judge',
                data: { outcome: 'unmatched', source: 'local_asr', transcript: '伪造注入消息', target: '日' }
            }, '*');
        }""")
        page.wait_for_timeout(300)
        assert page.evaluate("window.__sdk722.pushNotifies.length") == 0, "伪造 source 的 voice_judge 必须被拦截"

        # 3. AI 自己通过 stage.act voice_answer 下发 accepted:false 不得回环重发给 AI
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"spoken": "小猫咪", "accepted": False}})
        page.wait_for_timeout(400)
        assert page.evaluate("window.__sdk722.pushNotifies.length") == 0, "agent_action 判错不得回环重发给 AI"

        # 4. 敏感串脱敏与长度限制
        dirty = "Bearer sk-secret1234567890 supai_session=abcXYZ999 parent_token=pt_secret_999 \x00 请教我这个字" + "啊" * 400
        assert page.evaluate(f"window.__asrTest.emitResult({dirty!r})") is True
        wait_eval(page, "window.__sdk722.pushNotifies.length === 1", 4000)
        summary = page.evaluate("window.__sdk722.pushNotifies[0].summary")
        assert "sk-secret1234567890" not in summary
        assert "abcXYZ999" not in summary
        assert "pt_secret_999" not in summary
        assert len(summary) <= 240
    finally:
        close_page(page)


def test_voice_route_unit_functions_and_edge_cases(routing_server, browser):
    """前端 speak-voice-router.js 纯函数与边界单测（能力探测优先级、脱敏、去重、节流、无 ASR 降级）。"""
    page = open_page(browser, routing_server, 1024, 768, "kid-722-unit")
    try:
        goto_ready(page, routing_server["base_url"])
        res = page.evaluate("""async () => {
            const mod = await import("/js/speak-voice-router.js");
            // 1. 能力探测优先级
            const log = [];
            const c1 = mod.detectUplinkPauseCapability({
                setUplinkPaused: (p) => log.push(["setUplinkPaused", p]),
                setMicPaused: (p) => log.push(["setMicPaused", p]),
                setMuted: (p) => log.push(["setMuted", p]),
            });
            c1.apply(true);
            const c2 = mod.detectUplinkPauseCapability({
                setMicPaused: (p) => log.push(["setMicPaused", p]),
                setMuted: (p) => log.push(["setMuted", p]),
            });
            c2.apply(true);
            const c3 = mod.detectUplinkPauseCapability({
                pauseUplink: (p) => log.push(["pauseUplink", p]),
                resumeUplink: () => log.push(["resumeUplink", false]),
            });
            c3.apply(true); c3.apply(false);
            const c4 = mod.detectUplinkPauseCapability({
                setMuted: (p) => log.push(["setMuted", p]),
            });
            c4.apply(true);
            const c5 = mod.detectUplinkPauseCapability(null);

            // 2. 脱敏与格式化
            const clean = mod.sanitizeSpeechText("Bearer secret_tok_999 cookie=abc\\n你好", 80);
            const sum = mod.formatUnmatchedSummary({
                title: "魔法自然字",
                roundIndex: 0,
                target: "日",
                pinyin: "rì",
                meaning: "太阳",
                transcript: "这个怎么读呀",
            });

            // 3. 状态机速率限制、去重与延迟连接补暂停
            let now = 10000;
            let callOn = false;
            const applied = [];
            const forwards = [];
            const router = new mod.SpeakVoiceRouter({
                isVoiceCallActive: () => callOn,
                applyUplinkPause: (p, r) => { applied.push([p, r]); return { ok: true, method: "setUplinkPaused" }; },
                onForwardToAi: async (payload) => { forwards.push(payload.summary); return { delivered: true, channel: "test" }; },
                nowFn: () => now,
                dedupeWindowMs: 2500,
                minForwardIntervalMs: 1000,
            });
            // 先进关、后连上语音通话 -> syncVoiceCallConnection 必须补暂停
            router.enterSpeakQuest({ lessonId: "speak-word-01", title: "测试", target: "日", roundType: "energy" });
            const beforeCall = router.getState().uplinkPaused;
            callOn = true;
            router.syncVoiceCallConnection("late_connect");
            const afterLateCall = router.getState().uplinkPaused;

            // 说对：0 转发
            const rMatch = await router.handleStageJudge({ outcome: "matched", source: "local_asr", transcript: "日", target: "日" });
            // 未命中 1：正常转发
            const rUn1 = await router.handleStageJudge({ outcome: "unmatched", source: "local_asr", utterance_id: "u1", transcript: "教教我", target: "日" });
            // 同 utterance_id 重复：去重
            const rDupId = await router.handleStageJudge({ outcome: "unmatched", source: "local_asr", utterance_id: "u1", transcript: "教教我", target: "日" });
            // 300ms 后不同文本：触发最小间隔节流
            now += 300;
            const rThrot = await router.handleStageJudge({ outcome: "unmatched", source: "local_asr", utterance_id: "u2", transcript: "这是什么", target: "日" });
            // 1500ms 后同文本（仍在 2500ms 去重窗内）：去重
            now += 1200;
            const rDupWin = await router.handleStageJudge({ outcome: "unmatched", source: "local_asr", utterance_id: "u3", transcript: "教教我！", target: "日" });
            // 再过 2000ms 后不同文本：放行转发
            now += 2000;
            const rUn2 = await router.handleStageJudge({ outcome: "unmatched", source: "local_asr", utterance_id: "u4", transcript: "不会读", target: "日" });
            router.exitSpeakQuest("done");
            const afterExit = router.getState().uplinkPaused;

            return {
                methods: [c1.method, c2.method, c3.method, c4.method, c5.method],
                log, clean, sum,
                beforeCall, afterLateCall, afterExit, applied,
                rMatch, rUn1, rDupId, rThrot, rDupWin, rUn2,
                forwardsCount: forwards.length,
                finalState: router.getState(),
            };
        }""")
        assert res["methods"] == ["setUplinkPaused", "setMicPaused", "pauseUplink", "setMuted", "none"]
        assert "secret_tok_999" not in res["clean"]
        assert "[已脱敏]" in res["clean"]
        assert "日" in res["sum"] and "这个怎么读呀" in res["sum"]
        assert res["beforeCall"] is False
        assert res["afterLateCall"] is True
        assert res["afterExit"] is False
        assert res["rMatch"]["forwarded"] is False
        assert res["rUn1"]["forwarded"] is True
        assert res["rDupId"]["deduped"] is True
        assert res["rThrot"]["throttled"] is True
        assert res["rDupWin"]["deduped"] is True
        assert res["rUn2"]["forwarded"] is True
        assert res["forwardsCount"] == 2
        assert res["finalState"]["localMatchedCount"] == 1
        assert res["finalState"]["forwardedToAiCount"] == 2
        assert res["finalState"]["dedupedCount"] == 2
        assert res["finalState"]["throttledCount"] == 1
    finally:
        close_page(page)


def test_voice_call_client_uplink_frames_frozen_and_energy_works(routing_server, playwright_inst):
    """验证 VoiceCallClient 直连 WS 模式：
    进入 speak_quest（声控能量关 speak-energy-01）后 16kHz PCM16 二进制上行帧严格冻结（0 增长），
    同时本地麦克风电平（voice.level）持续驱动吹泡泡通关，通关/离场后二进制上行帧自动恢复增长！
    """
    import math
    import struct
    import wave

    wav_path = Path(tempfile.gettempdir()) / "kids_island_fake_mic_722.wav"
    if not wav_path.is_file() or wav_path.stat().st_size <= 1000:
        sr = 16000
        frames = bytearray()
        for i in range(sr * 3):
            v = int(22000 * math.sin(2 * math.pi * 440 * i / sr))
            frames += struct.pack("<h", v)
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(frames))

    b = playwright_inst.chromium.launch(
        headless=True,
        args=[
            "--disable-dev-shm-usage",
            "--autoplay-policy=no-user-gesture-required",
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav_path}",
        ],
    )
    ctx = b.new_context(
        viewport={"width": 1024, "height": 768},
        permissions=["microphone"],
        extra_http_headers={"X-Supai-User": "kid-722-ws-freeze"},
    )
    ctx.add_init_script("""
        window.__mockWs722 = { binaryFrames: 0, closed: 0 };
        class MockWS722 {
          constructor(url) {
            this.url = url;
            this.readyState = 0;
            this.bufferedAmount = 0;
            setTimeout(() => { this.readyState = 1; if (this.onopen) this.onopen({}); }, 15);
          }
          send(data) {
            if (typeof data === 'string') {
              const msg = JSON.parse(data);
              if (msg.type === 'hello') {
                setTimeout(() => { if (this.onmessage) this.onmessage({ data: JSON.stringify({ type: 'ready', tts: { rate: 24000 } }) }); }, 15);
              }
            } else {
              window.__mockWs722.binaryFrames += 1;
            }
          }
          close() { this.readyState = 3; window.__mockWs722.closed += 1; if (this.onclose) this.onclose({}); }
        }
        MockWS722.OPEN = 1;
        window.__kidsCallMock = {
          getTicket: async () => ({ ticket: 'tk-722', wsUrl: 'wss://mock.local/vcall' }),
          WebSocket: MockWS722,
        };
    """)
    page = ctx.new_page()
    page._kids_context = ctx
    try:
        goto_ready(page, routing_server["base_url"])
        page.mouse.click(200, 200)
        wait_eval(page, "window.__kidsIsland.getState().voiceCall.status === 'connected'", 6000)
        wait_eval(page, "window.__mockWs722.binaryFrames >= 2", 6000)

        # 进入 speak_quest（声控能量模式）：暂停向 AI 直发二进制 PCM16 帧，但保留 WS 连接与本地电平驱动吹泡泡！
        push_command(page, {
            "op": "stage.show",
            "kind": "template",
            "template": "speak_quest",
            "args": {
                "title": "声控吹泡泡验证",
                "rounds": [{"type": "energy", "scene": "bubble", "threshold": 0.05, "duration_ms": 900, "spell": "呼——"}],
            },
        })
        fr = active_frame(page, '[data-testid="energy-scene"]', timeout_ms=8000)
        wait_eval(page, "window.__kidsIsland.getState().voiceCall.uplinkPaused === true", 4000)
        page.wait_for_timeout(200)
        frames_at_enter = page.evaluate("window.__mockWs722.binaryFrames")
        page.wait_for_timeout(600)
        frames_during = page.evaluate("window.__mockWs722.binaryFrames")
        assert frames_during == frames_at_enter, f"speak_quest 期间不应发送 AI 上行音频帧: {frames_at_enter} -> {frames_during}"
        assert page.evaluate("window.__mockWs722.closed") == 0, "暂停上行不应断开 WS 通话连接"

        # 假 WAV 440Hz 持续本地驱动吹泡泡直至通关，通关后自动恢复 AI 上行帧！
        fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=15000)
        wait_eval(page, "window.__kidsIsland.getState().voiceCall.uplinkPaused === false", 5000)
        wait_eval(page, f"window.__mockWs722.binaryFrames > {frames_during}", 6000)
    finally:
        ctx.close()
        b.close()
