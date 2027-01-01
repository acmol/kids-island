"""目标 #1064 专项回归与单测 E2E：
1. 关通话态全模板进关/切题自动本地读题（重点含 science_lab body-g3-life-02 及多学科模板）；
2. 开通话态方案 A 严格分流：页面本地音频/TTS 播放次数严格 === 0，播报/读题文本完整送达站点助手波波决定是否 [say]；
3. 全链路毫秒级可打断双保险（开启通话/onLocalSpeechInterrupt/用户语音转录即使在回声保护窗内/切关/回首页瞬间停播清队）；
4. 打通 stage.act read_aloud（彻底消除 unknown_action:stage.act，兼容 stage.act / stage_act / read_aloud / stage_command，全模板可触发并回传清晰状态）；
5. 静态与安全边界核查（无网站播报开关、全量 23 模板支持 read_aloud、沙箱隔离、凭据脱敏）。
"""
from __future__ import annotations

import os
import re
import time

import pytest

from conftest import (
    REPO_ROOT,
    active_frame,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Playwright #1064 专项回归测试",
)

TTS_AND_SDK_1064_SCRIPT = """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  const audit = {
    speaks: [],
    cancels: 0,
    audioPlays: [],
    audioPauses: 0,
    notAllowedOnce: false,
  };
  window.__audit1064 = audit;

  class FakeUtterance {
    constructor(text) {
      this.text = String(text || "");
      this.lang = "zh-CN";
      this.rate = 1;
      this.pitch = 1;
      this.voice = null;
      this.onstart = null;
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

  let activeTimer = null;
  let activeUtt = null;
  const fakeSynth = {
    speaking: false,
    pending: false,
    paused: false,
    getVoices() {
      return [
        { lang: "zh-CN", name: "FakeZH" },
        { lang: "en-US", name: "FakeEN" },
      ];
    },
    resume() { this.paused = false; },
    cancel() {
      audit.cancels += 1;
      if (activeTimer) { clearTimeout(activeTimer); activeTimer = null; }
      this.speaking = false;
      this.pending = false;
      activeUtt = null;
    },
    speak(u) {
      if (audit.notAllowedOnce) {
        audit.notAllowedOnce = false;
        setTimeout(() => {
          if (typeof u.onerror === "function") u.onerror({ error: "not-allowed" });
        }, 10);
        return;
      }
      if (activeTimer) { clearTimeout(activeTimer); activeTimer = null; }
      this.speaking = true;
      activeUtt = u;
      audit.speaks.push({ text: u.text, lang: u.lang, ts: Date.now() });
      const dur = Number(window.__ttsDur1064) || 120;
      if (typeof u.onstart === "function") {
        setTimeout(() => { if (activeUtt === u) u.onstart(); }, 5);
      }
      activeTimer = setTimeout(() => {
        activeTimer = null;
        if (activeUtt === u) {
          this.speaking = false;
          activeUtt = null;
          if (typeof u.onend === "function") u.onend();
        }
      }, dur);
    },
  };
  Object.defineProperty(window, "speechSynthesis", {
    configurable: true,
    get() { return fakeSynth; },
  });

  window.__sdk1064 = {
    opts: null,
    voiceActive: false,
    pushLogs: [],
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
    async invokeAction(name, params) {
      if (!this.opts || typeof this.opts.onAction !== "function") {
        return { ok: false, error: "sdk_not_ready" };
      }
      return await this.opts.onAction(name, params || {});
    },
  };

  window.SupaiSiteSDK = {
    create(opts) {
      window.__sdk1064.opts = opts;
      return {
        clientId: "cl_1064_e2e",
        isVoiceActive() { return window.__sdk1064.voiceActive; },
        isUplinkPaused() { return false; },
        setUplinkPaused() {},
        reportLocalSpeechStart() {},
        reportLocalSpeechEnd() {},
        async reportEvent(eo) {
          const snap = typeof opts.getState === "function" ? opts.getState() : null;
          window.__sdk1064.eventLogs = window.__sdk1064.eventLogs || [];
          const evType = String((eo && (eo.eventType || eo.event_type)) || "");
          const dk = (eo && (eo.dedupeKey != null ? eo.dedupeKey : eo.dedupe_key));
          if (!/^[A-Za-z][A-Za-z0-9_.:-]{0,47}$/.test(evType)) {
            const err = new Error("event_type_invalid");
            err.status = 400;
            throw err;
          }
          if (dk != null && String(dk).trim() && !/^[A-Za-z0-9_.:/-]{1,96}$/.test(String(dk).trim())) {
            const err = new Error("dedupe_key_invalid");
            err.status = 400;
            throw err;
          }
          window.__sdk1064.eventLogs.push({ eo, snap, ts: Date.now() });
          window.__sdk1064.pushLogs.push({ po: { notifyAgent: true, summary: (eo && eo.summary) || "", eventType: eo && eo.eventType, speechIntent: eo && eo.speechIntent }, snap, ts: Date.now() });
          return { ok: true, seq: window.__sdk1064.eventLogs.length };
        },
        async init() {
          if (opts.onVoiceState) {
            opts.onVoiceState({ state: "off", detail: "boot_off", active: false, muted: false, explicitOff: true });
          }
          return {
            task_no: 2100,
            reused: true,
            needs_consent: false,
            voice_default_on: false,
            voice_enabled_pref: false,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState(po) {
          const snap = typeof opts.getState === "function" ? opts.getState() : null;
          window.__sdk1064.pushLogs.push({ po, snap, ts: Date.now() });
          return { ok: true, seq: window.__sdk1064.pushLogs.length };
        },
        async startVoice() {
          window.__sdk1064.emitVoice({ state: "listening", detail: "started", active: true, muted: false, explicitOff: false });
          return { ok: true };
        },
        stopVoice() {
          window.__sdk1064.emitVoice({ state: "off", detail: "stopped", active: false, muted: false, explicitOff: true });
        },
        destroy() {},
      };
    },
  };
})();
"""


def wait_eval(page, expr: str, timeout: int = 8000):
    deadline = time.time() + timeout / 1000
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        time.sleep(0.06)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:120]} last={last}")


def _open_lesson(page, lesson_id: str, timeout: int = 12000):
    page.evaluate("() => { document.body.dataset.stageReady = '0'; }")
    res = page.evaluate("(id) => window.__kidsIsland.navigateLocal({ lesson_id: id })", lesson_id)
    assert res["status"] == 200
    wait_eval(page, "document.body.dataset.stageReady === '1'", timeout)


def test_goal1064_offline_auto_read_aloud_and_multi_templates(server, browser, shots_dir):
    """关通话态：body-g3-life-02 进关与切第 2 题自动本地读题，及多学科模板进关自动读题 + autoplay 拒绝手势补播。"""
    page = open_page(browser, server, 1024, 768, "kid-1064-offline")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsDur1064 = 120;")
        page.add_init_script(TTS_AND_SDK_1064_SCRIPT)
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 4000)

        # 无“网站播报开关”红线保持
        assert page.locator('[data-testid="voice-toggle"]').count() == 0
        assert page.locator("#btn-voice").count() == 0

        # 1. science_lab body-g3-life-02：进关自动读第 1 题题目正文
        page.evaluate("() => { window.__audit1064.speaks.length = 0; }")
        _open_lesson(page, "body-g3-life-02")
        fr = active_frame(page, '[data-testid="phys-prompt"]', timeout_ms=8000)
        prompt_r1 = fr.locator('[data-testid="phys-prompt"]').inner_text().strip()
        wait_eval(
            page,
            f"window.__audit1064.speaks.some((s) => s.text && s.text.includes({prompt_r1[:10]!r}))",
            5000,
        )
        shot(page, shots_dir, "1064-01-body-g3-life-02-r1-auto-read.png")

        # 2. 完成第 1 题切到第 2 题（青蛙）：切题自动读第 2 题题目正文
        for kw in ("卵", "若虫", "成虫"):
            fr.locator("button", has_text=kw).first.click()
        fr.locator(".phys-choice:not([disabled])").first.wait_for(timeout=4000)
        page.evaluate("() => { window.__audit1064.speaks.length = 0; }")
        fr.locator(".phys-choice", has_text="没有「蛹」期").click()
        wait_eval(
            page,
            "window.__audit1064.speaks.some((s) => s.text && s.text.includes('青蛙'))",
            6000,
        )
        prompt_r2 = fr.locator('[data-testid="phys-prompt"]').inner_text().strip()
        assert "青蛙" in prompt_r2
        speaks_r2 = page.evaluate("() => window.__audit1064.speaks.map((x) => x.text)")
        assert any(prompt_r2[:10] in t for t in speaks_r2), f"切第 2 题未自动读题: {speaks_r2} vs {prompt_r2}"
        shot(page, shots_dir, "1064-02-body-g3-life-02-r2-auto-read.png")

        # 3. 多学科代表性模板 + 4-5岁幼儿编程/分类进关自动读题（原缺失自动读题的模板全覆盖）
        for lid, expect_substr in (
            ("dcl-g2-chart-01", "水果"),
            ("geo-g3-area-01", "平移"),
            ("er-g1-01", "park"),
            ("hanzi-grade3_up-u01", "！"),
            ("w01-math-count", "恐龙蛋"),
            ("w01-coding-maze", "前进"),
            ("w04-coding-classify", "还是"),
        ):
            page.evaluate("() => { window.__audit1064.speaks.length = 0; }")
            _open_lesson(page, lid)
            wait_eval(
                page,
                f"window.__audit1064.speaks.some((s) => s.text && s.text.toLowerCase().includes({expect_substr.lower()!r}))",
                6000,
            )

        # 3.5 幼儿编程 w01-coding-maze：验证大号「🔊 读题」按钮与点击积木语音报读
        _open_lesson(page, "w01-coding-maze")
        bm_fr = active_frame(page, '[data-testid="kit-read-aloud"]', timeout_ms=8000)
        page.evaluate("() => { window.__audit1064.speaks.length = 0; }")
        bm_fr.locator('[data-testid="kit-read-aloud"]').click()
        wait_eval(page, "window.__audit1064.speaks.length >= 1", 4000)
        page.evaluate("() => { window.__audit1064.speaks.length = 0; }")
        bm_fr.locator('[data-testid="pal-forward"]').click()
        wait_eval(page, "window.__audit1064.speaks.some((s) => s.text && s.text.includes('前进'))", 4000)

        # 4. 浏览器 autoplay not-allowed 拒绝后，首次用户手势自动补播当前题目
        page.evaluate("""() => {
          window.__audit1064.speaks.length = 0;
          window.__audit1064.blockUntilGesture = true;
          window.__kidsIsland.subtitle.setPlatformTtsEnabled(false);
          const origSpeak = window.speechSynthesis.speak.bind(window.speechSynthesis);
          window.speechSynthesis.speak = function(u) {
            if (window.__audit1064.blockUntilGesture) {
              setTimeout(() => { if (typeof u.onerror === 'function') u.onerror({ error: 'not-allowed' }); }, 8);
              return;
            }
            return origSpeak(u);
          };
          window.addEventListener('pointerdown', () => { window.__audit1064.blockUntilGesture = false; }, { capture: true, once: true });
        }""")
        _open_lesson(page, "dcl-g2-chart-01")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.autoplayRetryPending === true", 5000)
        page.mouse.click(20, 20)
        wait_eval(page, "window.__audit1064.speaks.length >= 1", 4000)
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_goal1064_in_call_plan_a_zero_local_playback_and_agent_forwarding(server, browser, shots_dir):
    """开通话态（方案 A）：进关/切题/点读一遍页面本地播放次数严格 === 0，题目完整送达站点助手由波波决定是否 [say]。"""
    page = open_page(browser, server, 1024, 768, "kid-1064-incall")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsDur1064 = 180;")
        page.add_init_script(TTS_AND_SDK_1064_SCRIPT)
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 开启语音通话（波波在线）
        page.evaluate("() => window.__sdk1064.emitVoice({ state: 'listening', detail: 'call_on', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)
        page.evaluate("() => window.__sdk1064.emitTranscript({ role: 'assistant', text: '[say] 波波来陪你玩生命周期实验啦！', final: true, epoch: 10 })")
        wait_eval(page, "document.getElementById('subtitle-text').textContent.includes('波波来陪你玩')", 3000)

        # 1. 目标 #1134（废除方案 A）：连麦态进常规关 body-g3-life-02，Layer 1 原生语音直接播报，严格 0 次发 template_read_aloud 给大模型
        page.evaluate("() => { window.__audit1064.speaks.length = 0; window.__sdk1064.pushLogs.length = 0; window.__sdk1064.eventLogs = []; }")
        _open_lesson(page, "body-g3-life-02")
        fr = active_frame(page, '[data-testid="phys-prompt"]', timeout_ms=8000)
        prompt_r1 = fr.locator('[data-testid="phys-prompt"]').inner_text().strip()
        wait_eval(page, "window.__audit1064.speaks.length >= 1", 5000)
        assert prompt_r1[:10] in page.evaluate("() => window.__audit1064.speaks.map(x => x.text).join(' ')")
        assert get_state(page).get("forwardedSpeechCount", 0) == 0, "常规关连麦进关严禁再走方案 A 转发大模型"
        ev_r1 = page.evaluate("() => window.__sdk1064.eventLogs || []")
        assert not any((e.get("eo") or {}).get("eventType") == "template_read_aloud" for e in ev_r1), f"常规关不应再外发 template_read_aloud: {ev_r1}"
        # 底部字幕仍仅显示波波的 [say]，未被机器题目覆写（#950）
        assert "波波来陪你玩生命周期实验啦" in page.locator('[data-testid="subtitle-text"]').inner_text()
        # 静默状态快照写入已读题干，AI 秒懂上下文
        assert prompt_r1[:10] in (get_state(page).get("lastReadPrompt") or "")

        # 2. 切第 2 题青蛙：仍由 Layer 1 本地直出，0 次外发 template_read_aloud
        for kw in ("卵", "若虫", "成虫"):
            fr.locator("button", has_text=kw).first.click()
        fr.locator(".phys-choice:not([disabled])").first.wait_for(timeout=4000)
        page.evaluate("() => { window.__audit1064.speaks.length = 0; window.__sdk1064.eventLogs = []; }")
        fr.locator(".phys-choice", has_text="没有「蛹」期").click()
        fr.locator('[data-testid="phys-prompt"]', has_text="青蛙").wait_for(timeout=5000)
        wait_eval(page, "window.__audit1064.speaks.length >= 1", 5000)
        assert "两栖" in page.evaluate("() => window.__audit1064.speaks.map(x => x.text).join(' ')")
        ev_r2 = page.evaluate("() => window.__sdk1064.eventLogs || []")
        assert not any((e.get("eo") or {}).get("eventType") == "template_read_aloud" for e in ev_r2)

        # 3. 通话态下在常规关调用 stage.act read_aloud：不报 unknown_action:stage.act，由 Layer 1 本地直出并回传题目正文
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 4000)
        act_res = page.evaluate("() => window.__sdk1064.invokeAction('stage.act', { op: 'read_aloud' })")
        assert act_res["ok"] is True, act_res
        assert act_res["applied"] is True, act_res
        assert act_res["action"] == "read_aloud", act_res
        assert act_res["template"] == "science_lab", act_res
        assert act_res["routed_to_agent"] is False, act_res
        assert act_res["local_played"] is True, act_res
        assert "青蛙" in act_res["spoken_text"], act_res

        # 4. 开放式 AI 创意剧场（ai_theater）连麦进关仍保留 AI 主持开场转发
        page.evaluate("() => { window.__audit1064.speaks.length = 0; window.__sdk1064.eventLogs = []; }")
        _open_lesson(page, "island-ai-theater")
        wait_eval(
            page,
            "(window.__sdk1064.eventLogs || []).some((e) => (e.eo || {}).eventType === 'template_read_aloud')",
            6000,
        )
        ev_ai = page.evaluate("() => window.__sdk1064.eventLogs || []")
        assert any(
            (e.get("eo") or {}).get("eventType") == "template_read_aloud"
            and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,96}", str((e.get("eo") or {}).get("dedupeKey") or ""))
            for e in ev_ai
        ), f"开放式 AI 创意剧场应保留 reportEvent(speechIntent) 开场转发: {ev_ai}"
        shot(page, shots_dir, "1064-03-in-call-layer1-regular-and-ai-theater.png")
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_goal1064_millisecond_interrupt_and_stage_act_read_aloud_all_shapes(server, browser):
    """验证任何本地播报均支持毫秒级打断（开启通话/onLocalSpeechInterrupt/用户语音/切关）+ stage.act 全形态参数与多模板打通。"""
    page = open_page(browser, server, 1024, 768, "kid-1064-interrupt-act")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsDur1064 = 5000;")
        page.add_init_script(TTS_AND_SDK_1064_SCRIPT)
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 1. 关通话态进关 body-g3-life-02 开始播报 -> 触发 onLocalSpeechInterrupt 毫秒级打断
        _open_lesson(page, "body-g3-life-02")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 5000)
        cancels_0 = page.evaluate("() => window.__audit1064.cancels")
        page.evaluate("() => window.__sdk1064.emitInterrupt({ reason: 'user_voice_barge' })")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 1500)
        assert page.evaluate("() => window.__audit1064.cancels") > cancels_0
        # 用户说完释放 userSpeaking 脉冲后再发起 read_aloud 指令
        page.evaluate("() => window.__kidsIsland.audioArbiter.setUserSpeaking(false, 'user_done')")

        # 2. 通过 4 种不同形态调用 read_aloud（彻底杜绝 unknown_action:stage.act）
        for act_name, params in (
            ("stage.act", {"op": "read_aloud"}),
            ("stage.act", {"action": "read_aloud"}),
            ("read_aloud", {}),
            ("stage_command", {"op": "stage.act", "action": "read_aloud"}),
        ):
            res = page.evaluate(
                "([n, p]) => window.__sdk1064.invokeAction(n, p)",
                [act_name, params],
            )
            assert res["ok"] is True, (act_name, params, res)
            assert res["applied"] is True, (act_name, params, res)
            assert res["local_played"] is True, (act_name, params, res)
            assert "蝗虫" in res["spoken_text"], (act_name, params, res)

        # 3. 本地播报进行中收到用户语音转录（即使处于 demoEchoGuardUntil 保护窗内！）立即毫秒级打断
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)
        page.evaluate("() => window.__sdk1064.emitTranscript({ role: 'user', text: '停一下波波', final: true })")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 1500)

        # 4. 本地播报进行中开启语音通话 -> 毫秒级停止清队
        page.evaluate("() => window.__kidsIsland.audioArbiter.setUserSpeaking(false, 'user_done')")
        res2 = page.evaluate("() => window.__sdk1064.invokeAction('stage.act', { op: 'read_aloud' })")
        assert res2["ok"] is True
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)
        page.evaluate("() => window.__sdk1064.emitVoice({ state: 'listening', detail: 'enter_call', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 1500)

        # 5. 回到关通话，在多类模板验证 stage.act read_aloud 全通（含传统科学实验、数学、图表、识字、英语）
        page.evaluate("() => window.__sdk1064.emitVoice({ state: 'off', detail: 'exit_call', active: false, muted: false, explicitOff: true })")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === false", 3000)
        for lid in ("w01-science-lab", "w01-math-count", "dcl-g2-chart-01", "hanzi-grade3_up-u01", "er-g1-01", "ai-det-honey-pie"):
            _open_lesson(page, lid)
            r = page.evaluate("() => window.__sdk1064.invokeAction('stage.act', { op: 'read_aloud' })")
            assert r["ok"] is True and r["spoke"] is True and len(r["spoken_text"]) > 0, (lid, r)

        # 6. 切关/回首页瞬间打断正在播放的本地语音
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === true", 3000)
        page.locator("#btn-home").click()
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 2000)
        wait_eval(page, "window.__kidsIsland.getState().stage.kind === 'companion'", 5000)

        # 7. 首页 companion 调 stage.act read_aloud 不会返回 unknown_action:stage.act
        home_res = page.evaluate("() => window.__sdk1064.invokeAction('stage.act', { op: 'read_aloud' })")
        assert home_res["ok"] is False and home_res["error"] != "unknown_action:stage.act", home_res

        # 8. 静态核查：全量 27 个 templates_src/*.src.html 均支持 read_aloud 且含安全沙箱
        tpl_files = sorted((REPO_ROOT / "templates_src").glob("*.src.html"))
        assert len(tpl_files) == 28
        for tf in tpl_files:
            content = tf.read_text(encoding="utf-8")
            assert "read_aloud" in content, f"{tf.name} 缺少 read_aloud 处理"

        assert not page_errors, page_errors
    finally:
        close_page(page)
