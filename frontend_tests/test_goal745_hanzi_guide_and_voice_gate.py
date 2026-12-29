"""目标 #745 全面 Playwright 端到端回归测试：
1. 「活画魔法剧场」w01-literacy-magic 视觉步骤引导重构（唯一情景文案 + 图画剪影 + 序号角标 + 活跃框高亮 + 手势指引 + 拖拽/点击双模式）；
2. 语音播报与通话防回声治本协调器：
   - 去掉 20s 循环催促噪声（idle_nag 严格 0 发声）；
   - 通话期间主动点击「听读音」「听提示」「点我再播一遍」与盲听自动出题均真实经顶层父窗口发声；
   - 发声前触发 site-sdk.js 上行麦门控 setUplinkPaused(true)，播完延迟恢复 setUplinkPaused(false)；
   - AI 助手说话期间核心自动读题进入单槽错峰队列不叠音，AI 说完后自动播报；
   - 盲听阶段严守父子双层零泄题红线（keepSubtitle=true 不覆写父窗口安全字幕）；
3. 全站另一盲听模板 flash_card 同样修复；
4. speak-word-05（「童谣小咒语：跟波波念短句」）单通道分流与延迟 SDK 校准（弯弯月亮/小小水滴本地命中 0 发 AI、念错转发 AI、通关自动恢复上行）；
5. iPad 竖屏 768×1024、移动端 390×844 与纯静音态独立可玩验证。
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
    open_page,
    shot,
)
from test_voice_call_mute_regular_tts import TTS_AUDIT_INIT_SCRIPT

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实服务 #745 专项端到端测试",
)


SDK_745_INIT_TEMPLATE = """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  const delayMs = Number(__INIT_DELAY_MS__);
  const initActive = __INIT_ACTIVE__;
  window.__sdk745 = {
    opts: null,
    voiceState: initActive ? "listening" : "off",
    voiceActive: initActive,
    uplinkPaused: false,
    setUplinkCalls: [],
    pcmFramesSent: 0,
    pushNotifies: [],
    emitVoice(st) {
      this.voiceActive = !!(st && st.active);
      if (st && st.state) this.voiceState = String(st.state);
      if (this.opts && typeof this.opts.onVoiceState === "function") {
        this.opts.onVoiceState(Object.assign({ uplinkPaused: this.uplinkPaused }, st || {}));
      }
    },
    simulateUserPcmFrame() {
      if (!this.voiceActive || this.uplinkPaused) return false;
      this.pcmFramesSent += 1;
      return true;
    },
  };
  window.SupaiSiteSDK = {
    create(opts) {
      window.__sdk745.opts = opts;
      const api = {
        clientId: "cl_745_e2e",
        isVoiceActive() { return !!window.__sdk745.voiceActive; },
        isUplinkPaused() { return !!window.__sdk745.uplinkPaused; },
        setUplinkPaused(p) {
          const next = !!p;
          window.__sdk745.uplinkPaused = next;
          window.__sdk745.setUplinkCalls.push(next);
          if (window.__sdk745.voiceActive && opts.onVoiceState) {
            opts.onVoiceState({
              state: window.__sdk745.voiceState === "off" ? "listening" : window.__sdk745.voiceState,
              detail: next ? "uplink_paused" : "uplink_resumed",
              active: true,
              muted: false,
              uplinkPaused: next,
              explicitOff: false,
            });
          }
          return next;
        },
        setMuted(m) {
          window.__sdk745.muted = !!m;
        },
        async init() {
          if (delayMs > 0) await new Promise((r) => setTimeout(r, delayMs));
          if (initActive && opts.onVoiceState) {
            window.__sdk745.voiceActive = true;
            opts.onVoiceState({
              state: "listening",
              detail: "boot_active",
              active: true,
              muted: false,
              uplinkPaused: window.__sdk745.uplinkPaused,
              explicitOff: false,
            });
          }
          return {
            task_no: 2202,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            voice_enabled_pref: initActive,
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          };
        },
        async pushState(po) {
          if (po && po.notifyAgent) window.__sdk745.pushNotifies.push(String(po.summary || ""));
          return { ok: true, seq: window.__sdk745.pushNotifies.length + 1 };
        },
        destroy() {},
      };
      window.supai = window.supai || {};
      window.supai.setUplinkPaused = api.setUplinkPaused;
      return api;
    },
  };
})();
"""

FAKE_ASR_INIT = """
(() => {
  if (window.parent !== window) return;
  const log = { starts: 0, aborts: 0, active: false, current: null };
  window.__asr745 = log;
  log.emitResult = (transcript, alternatives = []) => {
    const inst = log.current;
    if (!inst || !log.active || typeof inst.onresult !== "function") return false;
    const alts = [{ transcript: String(transcript), confidence: 0.96 }].concat(
      (alternatives || []).map((t) => ({ transcript: String(t), confidence: 0.85 }))
    );
    alts.isFinal = true;
    inst.onresult({ resultIndex: 0, results: [alts] });
    return true;
  };
  class FakeAsr {
    constructor() { this.lang = "zh-CN"; this.continuous = false; this.interimResults = false; }
    start() {
      log.starts += 1;
      log.active = true;
      log.current = this;
      if (typeof this.onstart === "function") setTimeout(() => this.onstart(), 10);
    }
    abort() {
      log.aborts += 1;
      log.active = false;
      if (log.current === this) log.current = null;
    }
    stop() { this.abort(); }
  }
  window.__kidsLocalAsrFactory = () => new FakeAsr();
})();
"""


@pytest.fixture(scope="module")
def server_745():
    tmp = Path(tempfile.mkdtemp(prefix="kids-745-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="745-e2e-secret",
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
    th = threading.Thread(target=uv.run, daemon=True)
    th.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    th.join(5)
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


def test_w01_literacy_magic_visual_guide_and_voice_call_echo_gate_full_flow(server_745, browser, shots_dir):
    """核心全链路：w01-literacy-magic 在常开语音通话态下的视觉步骤引导、上行麦防回声门控、AI错峰排队、零泄题与通关。"""
    page = open_page(browser, server_745, 1024, 768, "kid-745-w01")
    page_errors = []
    bad_http = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("response", lambda r: bad_http.append((r.status, r.url)) if r.status >= 400 and "/_supai/" not in r.url else None)
    try:
        page.add_init_script("window.__ttsFakeDurMs = 300;")
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(
            SDK_745_INIT_TEMPLATE.replace("__INIT_DELAY_MS__", "0").replace("__INIT_ACTIVE__", "true")
        )
        goto_ready(page, server_745["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 6000)
        pid = get_state(page)["profileId"]

        # 清零统计，进入 w01-literacy-magic
        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'age-4-5', lesson_id: 'w01-literacy-magic' })")
        assert nav["status"] == 200
        fr = active_frame(page, '[data-testid="theater-learn"]', timeout_ms=8000)

        # 1) 阶段① 活画教学：顶部引导卡 + 脉冲徽标 + 进入自动播报 + 上行麦暂停与自动恢复 + 点击「听读音」走顶层发声 + 门控暂停/恢复
        assert fr.locator('[data-testid="learn-guide"]').is_visible()
        assert fr.locator('[data-testid="tap-morph-badge"]').is_visible()
        wait_eval(page, "window.__ttsAudit.speaks.some(t => t.includes('日'))", 5000)
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls"), "进场核心读音播报期必须暂停上行麦"
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)
        assert_layout(page, 1024, 768, "w01 活画教学横屏")

        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        fr.locator('[data-testid="btn-hear"]').click()
        wait_eval(page, "window.__ttsAudit.speaks.some(t => t.includes('太阳'))", 4000)
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls"), "点「听读音」播报期间必须暂停上行麦防回声"
        # 播完 + 350ms 尾音窗后自动恢复上行麦
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)
        shot(page, shots_dir, "745-01-after-learn.png")

        # 2) 验证 20s 催促噪声已彻底根除（不再自动循环触发，且手动触发 idle_nag 也严格 0 发声）
        speaks_before_idle = page.evaluate("() => window.__ttsAudit.speaks.length")
        page.evaluate("() => { window.__kidsIsland.bridge.lastActivityAt = Date.now() - 35000; window.__kidsIsland.bridge.lastIdleSentAt = 0; }")
        page.wait_for_timeout(1200)
        assert get_state(page)["bridge"]["idleTriggerCount"] == 0, "自动 20s 循环催促定时器应已彻底移除"
        suppressed_before_idle = get_state(page)["subtitle"]["suppressedCalls"]
        page.evaluate("() => window.__kidsIsland.bridge.triggerIdle(25)")
        wait_eval(page, f"window.__kidsIsland.getState().subtitle.suppressedCalls >= {suppressed_before_idle + 1}", 5000)
        page.wait_for_timeout(250)
        assert page.evaluate("() => window.__ttsAudit.speaks.length") == speaks_before_idle, "idle_nag 严禁发声"
        assert "认真思考" not in page.locator('[data-testid="subtitle-text"]').inner_text(), "通话开启态 idle_nag 不得覆写底部字幕（#950）"

        # 3) 阶段② 用字施魔法：验证 4 个机关框彻底消除相同占位词、具备唯一图画剪影 + 序号角标 + 当前活跃高亮 + 手势指引
        for _ in range(6):
            fr.locator('[data-testid="btn-next-char"]').click()
            page.wait_for_timeout(100)
        fr.locator('[data-testid="theater-world"]').wait_for(timeout=6000)
        page.wait_for_timeout(400)

        assert fr.locator('[data-testid="world-guide"]').is_visible()
        assert fr.locator('[data-testid="drag-hint-cue"]').is_visible()
        zones = fr.evaluate(
            """() => Array.from(document.querySelectorAll('.wd-zone')).map(z => ({
                testid: z.getAttribute('data-testid'),
                order: z.getAttribute('data-order'),
                active: z.getAttribute('data-active'),
                text: z.textContent.replace(/\\s+/g, ' ').trim(),
                innerSvgCount: z.querySelectorAll('svg').length,
            }))"""
        )
        assert len(zones) == 4, zones
        assert [z["order"] for z in zones] == ["1", "2", "3", "4"], zones
        assert zones[0]["active"] == "true" and all(z["active"] == "false" for z in zones[1:]), zones
        assert all(z["innerSvgCount"] >= 1 for z in zones), f"每个机关框必须内置低饱和度图画剪影: {zones}"
        texts = [z["text"] for z in zones]
        assert len(set(texts)) == 4, f"4 个机关框提示必须互不相同: {texts}"
        assert all("施展魔法唤醒宝贝" not in t for t in texts), f"不得残留占位词: {texts}"
        assert "照亮黑夜变白天" in texts[0] and "挂起弯弯夜明灯" in texts[1]
        shot(page, shots_dir, "745-02-after-world-guide.png")

        # 点击阶段②「听提示」按钮，验证顶层发声 + 上行麦门控（先等进场播报 350ms 防回声尾音释放）
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)
        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        fr.locator('[data-testid="btn-world-hear"]').click()
        wait_eval(page, "window.__ttsAudit.speaks.some(t => t.includes('照亮黑夜变白天'))", 4000)
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls")
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)

        # Pointer Events 真实拖拽「日」进 1 号框，然后点击放入其余 3 字
        spell_ri = fr.locator('[data-testid="spell-ri"]').bounding_box()
        zone_ri = fr.locator('[data-testid="zone-ri"]').bounding_box()
        assert spell_ri and zone_ri
        page.mouse.move(spell_ri["x"] + spell_ri["width"] / 2, spell_ri["y"] + spell_ri["height"] / 2)
        page.mouse.down()
        page.mouse.move(zone_ri["x"] + zone_ri["width"] / 2, zone_ri["y"] + zone_ri["height"] / 2, steps=10)
        page.mouse.up()
        page.wait_for_timeout(300)
        # 1 号框完成后，2 号框应自动切换为活跃脉冲目标
        assert fr.locator('[data-testid="zone-yue"]').get_attribute("data-active") == "true"

        for cid in ("yue", "shan", "shui"):
            fr.locator(f'[data-testid="spell-{cid}"]').click()
            page.wait_for_timeout(100)
            fr.locator(f'[data-testid="zone-{cid}"]').click()
            page.wait_for_timeout(200)

        # 4) 阶段③ 语音辨字闯关：测试 AI 正在说话时自动错峰不叠音 + 说完自动播题 + 门控防回声 + 双层零泄题 + 再播一遍
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)
        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        page.evaluate("() => window.__sdk745.emitVoice({ state: 'speaking', detail: 'ai_talking', active: true, muted: false, explicitOff: false })")
        fr.locator('[data-testid="btn-go-quiz"]').click()
        fr.locator('[data-testid="blind-quiz"]').wait_for(timeout=6000)
        page.wait_for_timeout(600)
        # AI 说话期间不得叠音，必须进入错峰排队
        assert page.evaluate("() => window.__ttsAudit.speaks.length") == 0, "AI 正在说话时核心读题应排队错峰，不得叠音"
        assert get_state(page)["subtitle"]["deferredCalls"] >= 1

        # AI 切回 listening：自动错峰播报盲听题 + 暂停上行麦防回声 + 底部字幕绝不泄题
        page.evaluate("() => window.__sdk745.emitVoice({ state: 'listening', detail: 'ai_done', active: true, muted: false, explicitOff: false })")
        wait_eval(page, "window.__ttsAudit.speaks.length >= 1", 4000)
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls"), "盲听自动出题播报期必须暂停上行麦防回声"
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)

        spoken_q0 = page.evaluate("() => window.__ttsAudit.speaks[window.__ttsAudit.speaks.length - 1]")
        tile_glyphs = fr.evaluate("() => Array.from(document.querySelectorAll('.qz-tile')).map(b => b.getAttribute('data-glyph'))")
        target_g = next((g for g in tile_glyphs if g and g in spoken_q0), None)
        assert target_g is not None, f"盲听题播报内容未匹配候选字: {spoken_q0!r} vs {tile_glyphs}"

        # 双层零泄题严格校验：父窗口底部字幕与 iframe 非选项卡文本均严禁含目标字！
        parent_sub = page.locator('[data-testid="subtitle-text"]').inner_text()
        assert target_g not in parent_sub, f"盲听播报泄漏目标字到父字幕: {parent_sub!r}"
        iframe_non_tile = fr.evaluate(
            """() => {
                const cl = document.body.cloneNode(true);
                cl.querySelectorAll('script,style,.qz-tiles').forEach(n => n.remove());
                return cl.textContent;
            }"""
        )
        assert target_g not in iframe_non_tile, f"盲听 iframe 非选项卡泄题({target_g}): {iframe_non_tile!r}"

        # 主动点击「点我再播一遍」大喇叭按钮：必须立刻经顶层发声 + 门控防回声 + 依然零泄题！
        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        fr.locator('[data-testid="replay-voice"]').click()
        wait_eval(page, "window.__ttsAudit.speaks.length >= 1", 4000)
        assert target_g in page.evaluate("() => window.__ttsAudit.speaks[0]")
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls")
        assert target_g not in page.locator('[data-testid="subtitle-text"]').inner_text()
        shot(page, shots_dir, "745-03-after-blind-quiz.png")

        # 连续答完 4 题通关
        for r_idx in range(4):
            if r_idx > 0:
                fr.locator('[data-testid="blind-quiz"]').wait_for(timeout=6000)
                wait_eval(page, "window.__ttsAudit.speaks.some(s => s.includes('竖起小耳朵') || s.includes('听'))", 5000)
                spoken = page.evaluate("() => window.__ttsAudit.speaks[window.__ttsAudit.speaks.length - 1]")
                tg_list = fr.evaluate("() => Array.from(document.querySelectorAll('.qz-tile')).map(b => b.getAttribute('data-glyph'))")
                target_g = next((g for g in tg_list if g and g in spoken), None)
                assert target_g is not None, (spoken, tg_list)
            page.evaluate("() => { window.__ttsAudit.speaks.length = 0; }")
            fr.locator(f'[data-testid="qtile-{target_g}"]').click()
            fr.locator('[data-testid="quiz-reveal"].show').wait_for(timeout=4000)
            page.wait_for_timeout(1950)
            page.evaluate("() => { window.__ttsAudit.speaks.length = 0; }")

        fr.locator('[data-testid="final"]').wait_for(timeout=6000)
        assert not page_errors, page_errors
        assert not bad_http, bad_http
    finally:
        close_page(page)


def test_flash_card_blind_quiz_and_replay_work_in_voice_call(server_745, browser):
    """全站巡检回归：flash_card 在语音通话期间「听一听」「再听一遍」与盲听自动出题均真实发声、门控防回声且零泄题。"""
    page = open_page(browser, server_745, 1024, 768, "kid-745-flash")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script("window.__ttsFakeDurMs = 260;")
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(
            SDK_745_INIT_TEMPLATE.replace("__INIT_DELAY_MS__", "0").replace("__INIT_ACTIVE__", "true")
        )
        goto_ready(page, server_745["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().subtitle.voiceCallMuted === true", 6000)
        pid = get_state(page)["profileId"]

        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'age-4-5', lesson_id: 'w01-literacy-flash' })")
        assert nav["status"] == 200
        fr = active_frame(page, '[data-testid="flash-card"]', timeout_ms=8000)

        # 学习阶段点击「听一听」
        fr.locator('[data-testid="hear"]').click()
        wait_eval(page, "window.__ttsAudit.speaks.length >= 1", 4000)
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls")
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)

        # 推进到听音挑战阶段
        for _ in range(12):
            if fr.locator('[data-testid="replay"]').count() > 0:
                break
            fr.locator('[data-testid="next-card"]').click()
            page.wait_for_timeout(120)
        fr.locator('[data-testid="replay"]').wait_for(timeout=6000)
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 4000)

        page.evaluate("() => { window.__ttsAudit.speaks.length = 0; window.__sdk745.setUplinkCalls.length = 0; }")
        fr.locator('[data-testid="replay"]').click()
        wait_eval(page, "window.__ttsAudit.speaks.length >= 1", 4000)
        spoken = page.evaluate("() => window.__ttsAudit.speaks[0]")
        assert True in page.evaluate("() => window.__sdk745.setUplinkCalls")
        # 零泄题校验
        tiles = fr.evaluate("() => Array.from(document.querySelectorAll('.tile')).map(b => b.getAttribute('data-glyph'))")
        target_g = next((g for g in tiles if g and g in spoken), None)
        assert target_g is not None, (spoken, tiles)
        assert target_g not in page.locator('[data-testid="subtitle-text"]').inner_text()
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_speak_word_05_single_channel_routing_and_late_sdk_reconcile(server_745, browser, shots_dir):
    """复现并彻底回归属主 11:17 实测 speak-word-05：
    1. 即使冷启动先恢复 speak-word-05、SDK 延迟 350ms 才连上语音，UplinkGate 仍自动校准并确保 sdk.isUplinkPaused()===true；
    2. 念对「弯弯月亮」「小小水滴」本地直接命中过关，向 AI 转发次数严格为 0，上行 PCM 帧严格为 0；
    3. 第 3 题念错「小恐龙」精准转发 1 条给 AI，再念对「闪闪星星」通关后自动恢复 sdk.isUplinkPaused()===false！
    """
    # 先用普通页面把后端档案当前舞台置为 speak-word-05（模拟重入/冷启动竞态）
    p0 = open_page(browser, server_745, 1024, 768, "kid-745-sq05")
    try:
        goto_ready(p0, server_745["base_url"])
        p0_cid = p0.evaluate("() => sessionStorage.getItem('kids-island:client-id')")
        p0_sec = p0.evaluate("() => sessionStorage.getItem('kids-island:client-sec')")
        r = p0.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'island', lesson_id: 'speak-word-05' })")
        assert r["status"] == 200
    finally:
        close_page(p0)

    page = open_page(browser, server_745, 1024, 768, "kid-745-sq05")
    page.add_init_script(f"try {{ if (window === window.top) {{ sessionStorage.setItem('kids-island:client-id', {p0_cid!r}); sessionStorage.setItem('kids-island:client-sec', {p0_sec!r}); }} }} catch (e) {{}}")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
        page.add_init_script(FAKE_ASR_INIT)
        page.add_init_script(
            SDK_745_INIT_TEMPLATE.replace("__INIT_DELAY_MS__", "350").replace("__INIT_ACTIVE__", "true")
        )
        goto_ready(page, server_745["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 8000)
        fr = active_frame(page, '[data-testid="speak-quest"]', timeout_ms=8000)
        wait_eval(page, "window.__sdk745.uplinkPaused === true && window.__asr745.active === true", 6000)

        st = get_state(page)
        assert st["uplinkGate"]["paused"] is True
        assert st["uplinkGate"]["sdkApplied"] is True
        assert st["uplinkGate"]["sdkActuallyPaused"] is True
        assert "speak_quest" in st["uplinkGate"]["reasons"]

        # 模拟孩子开口：上行 PCM 必须被 gate 拦住（0 帧发出）
        assert page.evaluate("() => window.__sdk745.simulateUserPcmFrame()") is False
        assert page.evaluate("() => window.__sdk745.pcmFramesSent") == 0

        # 第 1 题：念对「弯弯月亮」 -> 本地直接命中，0 次发给 AI
        fr.locator('[data-testid="target-glyph"]', has_text="弯弯月亮").wait_for(timeout=6000)
        shot(page, shots_dir, "745-04-speak-word-05.png")
        assert page.evaluate("() => window.__asr745.emitResult('弯弯月亮')") is True
        fr.locator('[data-testid="target-glyph"]', has_text="小小水滴").wait_for(timeout=6000)
        assert page.evaluate("() => window.__sdk745.pushNotifies.length") == 0

        # 第 2 题：念对「小小水滴」 -> 本地直接命中，依然 0 次发给 AI
        assert page.evaluate("() => window.__asr745.emitResult('小小水滴')") is True
        fr.locator('[data-testid="target-glyph"]', has_text="闪闪星星").wait_for(timeout=6000)
        assert page.evaluate("() => window.__sdk745.pushNotifies.length") == 0
        assert get_state(page)["voiceRoute"]["localMatchedCount"] == 2
        assert get_state(page)["voiceRoute"]["forwardedToAiCount"] == 0

        # 第 3 题：先念错「小恐龙」 -> 仅此刻转发 1 条给 AI
        assert page.evaluate("() => window.__asr745.emitResult('小恐龙')") is True
        wait_eval(page, "window.__sdk745.pushNotifies.length === 1", 4000)
        notified = page.evaluate("() => window.__sdk745.pushNotifies[0]")
        assert "闪闪星星" in notified and "小恐龙" in notified, notified

        # 第 3 题念对「闪闪星星」 -> 整局通关，自动无感恢复上行麦！
        assert page.evaluate("() => window.__asr745.emitResult('闪闪星星')") is True
        fr.locator('[data-testid="final"]').wait_for(timeout=6000)
        wait_eval(page, "window.__sdk745.uplinkPaused === false", 5000)
        assert page.evaluate("() => window.__sdk745.simulateUserPcmFrame()") is True
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_w01_literacy_magic_mobile_portrait_and_silent_mode_playable(server_745, browser, shots_dir):
    """验证 iPad 竖屏 (768×1024)、手机端 (390×844) 下无冗余播报开关且视觉引导清晰独立可玩。"""
    for vw, vh, tag in ((768, 1024, "ipad-portrait"), (390, 844, "mobile")):
        page = open_page(browser, server_745, vw, vh, f"kid-745-{tag}")
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        try:
            page.add_init_script(TTS_AUDIT_INIT_SCRIPT)
            goto_ready(page, server_745["base_url"])
            pid = get_state(page)["profileId"]
            # 目标 #821：已彻底移除手动「网站播报开关」
            assert page.locator('[data-testid="voice-toggle"]').count() == 0
            assert page.locator('#btn-voice').count() == 0

            nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'age-4-5', lesson_id: 'w01-literacy-magic' })")
            assert nav["status"] == 200
            fr = active_frame(page, '[data-testid="theater-learn"]', timeout_ms=8000)
            page.wait_for_timeout(250)
            assert fr.locator('[data-testid="learn-guide"]').is_visible()

            for _ in range(6):
                fr.locator('[data-testid="btn-next-char"]').click()
                page.wait_for_timeout(80)
            fr.locator('[data-testid="theater-world"]').wait_for(timeout=6000)
            page.wait_for_timeout(250)
            assert fr.locator('[data-testid="world-guide"]').is_visible()
            # 确认无水平溢出
            overflow = fr.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert overflow <= 2, f"{tag} 阶段②存在水平溢出: {overflow}px"
            if tag == "mobile":
                shot(page, shots_dir, "745-05-mobile-world-guide.png")
            else:
                shot(page, shots_dir, "745-06-ipad-portrait-world-guide.png")

            # 纯静音态下凭视觉剪影与引导即可顺利完成全部 4 框进入盲听
            for cid in ("ri", "yue", "shan", "shui"):
                fr.locator(f'[data-testid="spell-{cid}"]').click()
                page.wait_for_timeout(80)
                fr.locator(f'[data-testid="zone-{cid}"]').click()
                page.wait_for_timeout(120)
            fr.locator('[data-testid="btn-go-quiz"]').click()
            fr.locator('[data-testid="blind-quiz"]').wait_for(timeout=6000)
            assert fr.locator('[data-testid="replay-voice"]').is_visible()
            assert not page_errors, page_errors
        finally:
            close_page(page)
