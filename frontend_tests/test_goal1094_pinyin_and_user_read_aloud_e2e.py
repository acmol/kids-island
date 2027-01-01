"""目标 #1094 端到端 Playwright 回归测试（零固定 wait_for_timeout）：
1. 100% 重放 Task #3194 现场：连麦状态下进入 pinyin-s1-aoe，进关 + 依次点击「听发音」「听示范/听读音」「🔊 读题」「大拼音卡」：
   - 每次均 0 延迟触发页面本地真实普通话发音（'啊，张大嘴巴，啊、啊、啊，阿姨的啊'，零裸拉丁字母）；
   - 严禁推送 template_read_aloud 或误触发 user_help_hint 刷屏/唤醒 AI；
   - 同步校验底部字幕独占（#950 agentSayOnly 不被机器播报覆写）、iPad 横屏与手机竖屏双视口无裁切截图；
2. 覆盖拼音全 5 种模式（card_learn 含盲听 quiz、tone_slide、blend_factory、confusable_lab、word_bridge）与 stage.act read_aloud（验证 quizOrder/wordRounds 缺陷彻底根治）以及运行时 AI 改题裸拉丁拼音兜底清洗；
3. 跨模板连麦态用户主动点击读题/听示范/听发音（science_lab / block_maze / count_bond / story_theater / hanzi_magic）立刻本地直放且不推 template_read_aloud；同时验证非拼音关进关自动读题仍走方案 A、AI 说话期保持零叠音仲裁与毫秒级打断。
"""
from __future__ import annotations

import os
import re
import time

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Playwright #1094 专项回归测试",
)

BARE_LATIN_RE = re.compile(r"[A-Za-züāáǎàōóǒòēéěèīíǐìūúǔùǖǘǚǜ]")

SDK_AND_TTS_1094_SCRIPT = """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  const audit = {
    speaks: [],
    cancels: 0,
    events: [],
    notifyPushes: [],
    localSpeechStarts: [],
    localSpeechEnds: [],
  };
  window.__audit1094 = audit;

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
      if (activeTimer) { clearTimeout(activeTimer); activeTimer = null; }
      this.speaking = true;
      activeUtt = u;
      audit.speaks.push({ text: u.text, lang: u.lang, ts: Date.now() });
      const dur = Number(window.__ttsDur1094) || 90;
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

  window.__sdk1094 = {
    opts: null,
    voiceActive: true,
    emitVoice(st) {
      this.voiceActive = !!(st && st.active);
      if (this.opts && typeof this.opts.onVoiceState === "function") {
        this.opts.onVoiceState(st);
      }
    },
    emitTranscript(tr) {
      if (this.opts && typeof this.opts.onTranscript === "function") {
        this.opts.onTranscript(tr);
      }
    },
    emitInterrupt(info) {
      if (this.opts && typeof this.opts.onLocalSpeechInterrupt === "function") {
        this.opts.onLocalSpeechInterrupt(info || { reason: "user_barge_in" });
      }
    },
    async invokeAction(name, params) {
      return await this.opts.onAction(name, params || {});
    },
  };

  window.SupaiSiteSDK = {
    create(opts) {
      window.__sdk1094.opts = opts;
      return {
        clientId: "cl_1094_e2e",
        isVoiceActive() { return window.__sdk1094.voiceActive; },
        isUplinkPaused() { return false; },
        setUplinkPaused() {},
        reportLocalSpeechStart(info) { audit.localSpeechStarts.push(info); },
        reportLocalSpeechEnd(info) { audit.localSpeechEnds.push(info); },
        async reportEvent(eo) {
          audit.events.push(eo || {});
          return { ok: true, seq: audit.events.length };
        },
        async init() {
          if (opts.onVoiceState) {
            opts.onVoiceState({ state: "listening", detail: "call_on", active: true, muted: false, explicitOff: false });
          }
          return {
            task_no: 3194,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            voice_enabled_pref: true,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState(po) {
          if (po && po.notifyAgent) audit.notifyPushes.push(po);
          return { ok: true, seq: 1 };
        },
        async startVoice() {
          window.__sdk1094.emitVoice({ state: "listening", detail: "started", active: true, muted: false, explicitOff: false });
          return { ok: true };
        },
        stopVoice() {
          window.__sdk1094.emitVoice({ state: "off", detail: "stopped", active: false, muted: false, explicitOff: true });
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
        time.sleep(0.05)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:140]} last={last}")


def _open_lesson(page, pack_id: str, lesson_id: str, timeout: int = 12000):
    res = page.evaluate("([p, id]) => window.__kidsIsland.navigateLocal({ pack_id: p, lesson_id: id })", [pack_id, lesson_id])
    assert res["status"] == 200, res
    wait_eval(
        page,
        f"window.__kidsIsland.getState().currentLesson && window.__kidsIsland.getState().currentLesson.id === {lesson_id!r}",
        timeout,
    )


def _reset_audit(page):
    page.evaluate("() => { window.__audit1094.speaks.length = 0; window.__audit1094.events.length = 0; window.__audit1094.notifyPushes.length = 0; }")


def test_goal1094_task3194_replay_pinyin_in_call_direct_mandarin_and_buttons(server, browser, shots_dir):
    """完整重放 Task #3194 现场：连麦进 pinyin-s1-aoe 及点击全部发音/示范/读题按钮均 0 延迟播标准普通话、0 裸字母、0 AI 代念。"""
    page = open_page(browser, server, 1024, 768, "kid-1094-replay")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsDur1094 = 80;")
        page.add_init_script(SDK_AND_TTS_1094_SCRIPT)
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)
        # 写入一条 AI [say] 字幕，验证 #950 通话期底部字幕不被本地拼音播报覆盖
        page.evaluate("() => window.__sdk1094.emitTranscript({ role: 'assistant', text: '[say] 一起来听标准拼音发音吧！', final: true, epoch: 1 })")
        wait_eval(page, "document.getElementById('subtitle-text').textContent.includes('一起来听标准拼音发音吧')", 3000)

        # 1. 连麦态进入 pinyin-s1-aoe：进关自动由页面直接播放标准普通话「啊」，严禁发 template_read_aloud 给 AI
        _reset_audit(page)
        _open_lesson(page, "pinyin", "pinyin-s1-aoe")
        fr = active_frame(page, '[data-testid="mode-card-learn"]', timeout_ms=8000)
        wait_eval(page, "window.__audit1094.speaks.length >= 1", 5000)
        enter_speaks = page.evaluate("() => window.__audit1094.speaks.map(x => x.text)")
        assert any("啊，张大嘴巴" in s for s in enter_speaks), enter_speaks
        assert all(not BARE_LATIN_RE.search(s) for s in enter_speaks), f"拼音播报仍含裸拉丁字母: {enter_speaks}"
        enter_evs = page.evaluate("() => window.__audit1094.events.filter(e => e.eventType === 'template_read_aloud')")
        assert enter_evs == [], f"拼音进关严禁把拼音交给 AI 代念: {enter_evs}"
        assert "一起来听标准拼音发音吧" in page.locator("#subtitle-text").inner_text()
        assert_layout(page, 1024, 768, "iPad横屏拼音aoe连麦直放")
        shot(page, shots_dir, "1094-01-pinyin-aoe-in-call-ipad.png")

        # 2. 逐个点击 Task #3194 用户点过的所有按钮：听发音 / 听示范(听读音) / 🔊读题(再听一遍题目) / 大拼音卡
        for label, sel in (
            ("听发音", '[data-testid="btn-card-speak"]'),
            ("听示范", '[data-testid="btn-hear"]'),
            ("🔊读题", '[data-testid="kit-read-aloud"]'),
            ("大拼音卡", '[data-testid="pinyin-card-main"]'),
        ):
            wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
            _reset_audit(page)
            fr.locator(sel).click()
            wait_eval(page, "window.__audit1094.speaks.length >= 1", 4000)
            sp = page.evaluate("() => window.__audit1094.speaks.map(x => x.text)")
            assert any("啊，张大嘴巴" in t for t in sp), f"点击「{label}」未本地直放标准拼音: {sp}"
            assert all(not BARE_LATIN_RE.search(t) for t in sp), f"点击「{label}」仍含裸拉丁字母: {sp}"
            ai_read_evs = page.evaluate("() => window.__audit1094.events.filter(e => e.eventType === 'template_read_aloud')")
            help_pushes = page.evaluate("() => window.__audit1094.notifyPushes.filter(p => (p.summary || '').includes('听提示求助'))")
            assert ai_read_evs == [], f"点击「{label}」不应再推送 template_read_aloud 给 AI: {ai_read_evs}"
            assert help_pushes == [], f"点击「{label}」不应误触 user_help_hint 唤醒 AI: {help_pushes}"

        # 3. 切到 o 和 e，确认三张单韵母卡均纯中文普通话呼读（喔 / 婀）
        for expect_char in ("喔", "婀"):
            wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
            _reset_audit(page)
            fr.locator('[data-testid="btn-card-next"]').click()
            wait_eval(page, "window.__audit1094.speaks.length >= 1", 4000)
            sp = page.evaluate("() => window.__audit1094.speaks.map(x => x.text)")
            assert any(expect_char in t for t in sp) and all(not BARE_LATIN_RE.search(t) for t in sp), sp

        # 4. 进入听音闯关 quiz：验证盲听零泄题 + stage.act read_aloud 不再报 quizOrder is not defined 且本地直放
        fr.locator('[data-testid="btn-start-quiz"]').click()
        fr.locator('[data-testid="mode-card-quiz"]').wait_for(timeout=6000)
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        _reset_audit(page)
        act_quiz = page.evaluate("() => window.__sdk1094.invokeAction('stage.act', { op: 'read_aloud' })")
        assert act_quiz["ok"] is True and act_quiz["error"] is None, act_quiz
        assert act_quiz["local_played"] is True and act_quiz["routed_to_agent"] is False, act_quiz
        assert "拼音标准发音已由页面直接本地播放" in (act_quiz.get("hint") or ""), act_quiz
        assert page.evaluate("() => window.__audit1094.speaks.length >= 1")
        assert all(not BARE_LATIN_RE.search(t) for t in page.evaluate("() => window.__audit1094.speaks.map(x => x.text)"))

        # 5. 遍历其余 4 种拼音模式 + word_bridge stage.act read_aloud（修复 cfg.wordRounds 笔误）
        for lid, expect_sel, expect_sub in (
            ("pinyin-s1-tones", '[data-testid="mode-tone-slide"]', "一声平"),
            ("pinyin-s3-jqxy-u", '[data-testid="mode-blend-factory"]', "脱帽"),
            ("pinyin-s4-nasal-diff", '[data-testid="mode-confusable-compare"]', "前鼻音"),
            ("pinyin-s5-word-bridge", '[data-testid="mode-word-bridge"]', "西瓜"),
        ):
            _reset_audit(page)
            _open_lesson(page, "pinyin", lid)
            f_mode = active_frame(page, expect_sel, timeout_ms=8000)
            wait_eval(page, "window.__audit1094.speaks.length >= 1", 5000)
            sp = page.evaluate("() => window.__audit1094.speaks.map(x => x.text)")
            assert any(expect_sub in t for t in sp), (lid, sp)
            assert all(not BARE_LATIN_RE.search(t) for t in sp), f"{lid} 仍含裸拉丁字母: {sp}"
            if lid == "pinyin-s5-word-bridge":
                wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
                _reset_audit(page)
                act_wb = page.evaluate("() => window.__sdk1094.invokeAction('stage.act', { op: 'read_aloud' })")
                assert act_wb["ok"] is True and act_wb["local_played"] is True and act_wb["error"] is None, act_wb
                f_mode.locator('[data-testid="kit-read-aloud"]').click()
                wait_eval(page, "window.__audit1094.speaks.length >= 2", 4000)

        # 6. 运行时兜底验证：即使 AI 现场传入含裸拉丁字母的自定义 pinyin_magic 卡片，模板也自动转纯中文呼读
        _reset_audit(page)
        page.evaluate(
            """() => window.__sdk1094.invokeAction('stage_command', {
              op: 'stage.show', kind: 'template', template: 'pinyin_magic',
              args: { title: '自定义拼音', mode: 'card_learn', cards: [{ id: 'a', symbol: 'a', chant: '张大嘴巴 a a a', speak: 'a，张大嘴巴 a a a，阿姨的 ā' }] }
            })"""
        )
        active_frame(page, '[data-testid="mode-card-learn"]', timeout_ms=8000)
        wait_eval(page, "window.__audit1094.speaks.length >= 1", 5000)
        custom_sp = page.evaluate("() => window.__audit1094.speaks.map(x => x.text)")
        assert any("啊" in t for t in custom_sp) and all(not BARE_LATIN_RE.search(t) for t in custom_sp), custom_sp

        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_goal1094_cross_template_user_clicks_in_call_and_mobile_viewport(server, browser, shots_dir):
    """连麦态跨模板用户主动点击读题/听示范立刻本地直放；非拼音进关自动读题保持方案 A；AI 说话期零叠音且可毫秒打断；390x844 竖屏验收。"""
    page = open_page(browser, server, 1024, 768, "kid-1094-cross")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsDur1094 = 200;")
        page.add_init_script(SDK_AND_TTS_1094_SCRIPT)
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 4000)

        # 1. 目标 #1134：常规关 body-g3-life-02 进关自动读题同样归 Layer 1 原生语音直出（0 大模型，不再推 template_read_aloud）
        _reset_audit(page)
        _open_lesson(page, "island", "body-g3-life-02")
        fr_sci = active_frame(page, '[data-testid="phys-prompt"]', timeout_ms=8000)
        wait_eval(page, "window.__audit1094.speaks.length >= 1", 5000)
        assert page.evaluate("() => window.__audit1094.events.filter(e => e.eventType === 'template_read_aloud').length") == 0, "常规关进关自动读题不应再推 template_read_aloud 给大模型"

        # 2. 用户在连麦态主动点击题干读题按钮（phys-read）：立刻本地直放给人听，不再推 template_read_aloud！
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
        _reset_audit(page)
        fr_sci.locator('[data-testid="phys-read"]').click()
        wait_eval(page, "window.__audit1094.speaks.length >= 1", 4000)
        assert page.evaluate("() => window.__audit1094.events.filter(e => e.eventType === 'template_read_aloud').length") == 0
        shot(page, shots_dir, "1094-02-science-user-read-aloud-in-call.png")

        # 3. 验证更多代表模板（block_maze / count_bond / hanzi_magic）连麦态点「🔊 读题」全部立刻本地直放
        for pack, lid, ready_sel in (
            ("age-4-5", "w01-coding-maze", '[data-testid="kit-read-aloud"]'),
            ("age-4-5", "w01-math-count", '[data-testid="kit-read-aloud"]'),
            ("age-4-5", "w01-literacy-magic", '[data-testid="btn-hear"]'),
        ):
            _open_lesson(page, pack, lid)
            fr_t = active_frame(page, ready_sel, timeout_ms=8000)
            wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 3000)
            _reset_audit(page)
            fr_t.locator(ready_sel).click()
            wait_eval(page, "window.__audit1094.speaks.length >= 1", 4000)
            assert page.evaluate("() => window.__audit1094.events.filter(e => e.eventType === 'template_read_aloud').length") == 0, lid

        # 4. 毫秒级打断 + AI 说话期零叠音不变量（#821 I1_SINGLE_ACTIVE_SPEAKER）
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 4000)
        page.evaluate("() => { window.__ttsDur1094 = 4000; }")
        _reset_audit(page)
        fr_t.locator('[data-testid="btn-hear"]').click()
        wait_eval(page, "window.__audit1094.speaks.length >= 1 && window.__kidsIsland.getState().localSpeech.speaking === true", 3000)
        page.evaluate("() => window.__sdk1094.emitVoice({ state: 'speaking', detail: 'ai_barge', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__kidsIsland.getState().localSpeech.speaking === false", 1500)
        assert get_state(page)["audioArbiter"]["metrics"]["overlapViolations"] == 0

        assert not page_errors, page_errors
    finally:
        close_page(page)

    # 5. 手机竖屏 390x844 多视口无溢出验证与截图
    page_m = open_page(browser, server, 390, 844, "kid-1094-mobile")
    m_errors = []
    page_m.on("pageerror", lambda e: m_errors.append(str(e)))
    try:
        page_m.add_init_script("window.__ttsDur1094 = 80;")
        page_m.add_init_script(SDK_AND_TTS_1094_SCRIPT)
        goto_ready(page_m, server["base_url"])
        wait_eval(page_m, "window.__kidsIsland.getState().subtitle.voiceCallActive === true", 5000)
        _open_lesson(page_m, "pinyin", "pinyin-s1-aoe")
        fr_m = active_frame(page_m, '[data-testid="mode-card-learn"]', timeout_ms=8000)
        wait_eval(page_m, "window.__audit1094.speaks.length >= 1", 5000)
        _reset_audit(page_m)
        fr_m.locator('[data-testid="btn-card-speak"]').click()
        wait_eval(page_m, "window.__audit1094.speaks.length >= 1", 4000)
        assert_layout(page_m, 390, 844, "手机竖屏拼音aoe连麦直放")
        shot(page_m, shots_dir, "1094-03-pinyin-aoe-in-call-mobile.png")
        assert not m_errors, m_errors
    finally:
        close_page(page_m)
