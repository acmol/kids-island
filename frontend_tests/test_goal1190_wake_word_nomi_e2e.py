"""目标 #1190 Playwright 双视口真端到端实测：
启蒙岛接入默认唤醒词模式（「波波」唤醒引导提示 + NOMI 四态视觉反馈 + 显式切换免唤醒模式 + 旧版 SDK 优雅降级 + XSS 安全验证）。

覆盖视口：iPad (1024×768) & Mobile (390×844)（真实 uvicorn + SQLite + Chromium）。
"""
from __future__ import annotations

import os
import textwrap

import pytest

from conftest import assert_layout, shot, wait_eval

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1190 本地真实 uvicorn + Playwright 双视口实测",
)

VIEWPORTS = [
    ("ipad", {"width": 1024, "height": 768}),
    ("mobile", {"width": 390, "height": 844}),
]

FORBIDDEN_JARGON = ("ASR", "VAD", "WebSocket", "全双工", "SDK")


def _install_sdk_mock(page, *, legacy: bool = False) -> None:
    legacy_flag = "true" if legacy else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              const LEGACY = {legacy_flag};
              window.__g1190 = {{
                legacy: LEGACY,
                createOpts: null,
                voiceActive: false,
                modeCalls: [],
                interactionListeners: [],
                mode: 'wake_word',
                state: 'standby',
                emitInteraction(patch) {{
                  const next = Object.freeze({{
                    mode: patch.mode || window.__g1190.mode,
                    state: patch.state || window.__g1190.state,
                    wakeWord: patch.wakeWord || '波波',
                    wakeWords: patch.wakeWords || ['波波', '宝宝', '伯伯', '播播'],
                    replyWindowMs: patch.replyWindowMs != null ? patch.replyWindowMs : 6000,
                    expiresInMs: patch.expiresInMs != null ? patch.expiresInMs : 0,
                    hint: patch.hint || '',
                    reason: patch.reason || 'mock_push',
                  }});
                  window.__g1190.mode = next.mode;
                  window.__g1190.state = next.state;
                  window.dispatchEvent(new CustomEvent('supai:voice-interaction-state', {{ detail: next }}));
                  for (const cb of window.__g1190.interactionListeners) {{
                    try {{ cb(next); }} catch (e) {{}}
                  }}
                  return next;
                }},
                emitVoiceState(vs) {{
                  if (window.__g1190._onVoiceState) window.__g1190._onVoiceState(vs);
                }},
              }};
              window.SupaiSiteSDK = {{
                create(opts) {{
                  window.__g1190.createOpts = {{
                    wakeWords: opts.wakeWords,
                    voiceTriggerMode: opts.voiceTriggerMode,
                    replyWindowMs: opts.replyWindowMs,
                    voicePromptBar: opts.voicePromptBar,
                  }};
                  window.__g1190._onVoiceState = opts.onVoiceState || null;
                  if (typeof opts.voiceTriggerMode === 'string') window.__g1190.mode = opts.voiceTriggerMode;
                  window.__g1190.state = window.__g1190.mode === 'wake_word' ? 'standby' : 'awake';
                  const inst = {{
                    clientId: 'cli-1190-e2e',
                    isVoiceActive: () => !!window.__g1190.voiceActive,
                    async init() {{
                      const base = {{
                        permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control'],
                        task_no: 3596,
                        reused: true,
                        needs_consent: false,
                        voice_default_on: true,
                      }};
                      if (!LEGACY) {{
                        base.wake_words = ['波波', '宝宝', '伯伯', '播播'];
                        base.primary_wake_word = '波波';
                        base.voice_trigger_mode = 'wake_word';
                        base.reply_window_ms = 6000;
                      }}
                      return base;
                    }},
                    async startVoice() {{
                      window.__g1190.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: 'listening', active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true, state: 'listening', active: true }};
                    }},
                    stopVoice() {{
                      window.__g1190.voiceActive = false;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: 'off', active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    async pushState() {{ return {{ ok: true }}; }},
                  }};
                  if (!LEGACY) {{
                    inst.getVoiceTriggerMode = () => window.__g1190.mode;
                    inst.getVoiceInteractionState = () => ({{
                      mode: window.__g1190.mode,
                      state: window.__g1190.state,
                      wakeWord: '波波',
                      wakeWords: ['波波', '宝宝', '伯伯', '播播'],
                      replyWindowMs: 6000,
                      expiresInMs: 0,
                      hint: '',
                      reason: 'sdk_sync',
                    }});
                    inst.onVoiceInteractionState = (cb) => {{
                      if (typeof cb === 'function') window.__g1190.interactionListeners.push(cb);
                      return () => {{}};
                    }};
                    inst.setVoiceTriggerMode = (m) => {{
                      window.__g1190.modeCalls.push(m);
                      window.__g1190.mode = m;
                      window.__g1190.state = m === 'wake_word' ? 'standby' : 'awake';
                      return {{ ok: true, mode: m, state: window.__g1190.state, wakeWord: '波波', reason: 'switch' }};
                    }};
                  }}
                  return inst;
                }},
              }};
            }})();
            """
        )
    )


def _boot_to_connected(page, server, *, viewport, legacy: bool = False):
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.set_viewport_size(viewport)
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body='{"enabled":true,"voice_default_on":true,"voice_enabled_pref":true}',
        ),
    )
    _install_sdk_mock(page, legacy=legacy)
    page.goto(server["base_url"], wait_until="domcontentloaded")
    wait_eval(
        page,
        "() => window.__kidsIsland && window.__kidsIsland.getState().voiceCall && window.__kidsIsland.getState().voiceCall.status === 'connected' && !!window.__kidsIsland.getState().voiceTrigger",
        timeout_ms=12000,
    )
    return console_errors, page_errors


@pytest.mark.parametrize("vp_name,viewport", VIEWPORTS)
def test_default_wake_word_nomi_four_states_and_explicit_free_talk_switch(browser, server, shots_dir, vp_name, viewport):
    """双视口验证：默认波波唤醒词提示、NOMI 四态视觉+轻叮音+短回复窗自动归位、显式切免唤醒含风险提示与刷新持久化、XSS 安全防护。"""
    ctx = browser.new_context(viewport=viewport)
    page = ctx.new_page()
    try:
        console_errors, page_errors = _boot_to_connected(page, server, viewport=viewport, legacy=False)

        # 1. 验证 SDK create 入参与默认 wake_word 态
        create_opts = page.evaluate("() => window.__g1190.createOpts")
        assert create_opts["voiceTriggerMode"] == "wake_word"
        assert create_opts["wakeWords"][0] == "波波"
        assert create_opts["replyWindowMs"] == 6000
        assert create_opts["voicePromptBar"] is False

        wait_eval(
            page,
            "() => !document.getElementById('voice-wake-pill').hidden && document.getElementById('voice-wake-label').textContent.includes('波波')",
        )
        hint_text = page.locator('[data-testid="companion-hint"]').inner_text()
        pill_text = page.locator('[data-testid="voice-wake-pill"]').inner_text()
        assert "波波" in hint_text
        assert "波波" in pill_text
        for bad in FORBIDDEN_JARGON:
            assert bad not in hint_text
            assert bad not in pill_text

        assert_layout(page, viewport["width"], viewport["height"], f"goal1190-{vp_name}-standby")
        shot(page, shots_dir, f"goal1190_{vp_name}_01_standby_guide.png")

        # 2. 唤醒态 (awake)：波波亮起转向 + 0ms 轻“叮”音
        page.evaluate("() => window.__g1190.emitInteraction({ state: 'awake', reason: 'wake_hit' })")
        wait_eval(page, "() => document.querySelector('#stage-view svg.bobo')?.dataset.nomiState === 'awake'")
        st_awake = page.evaluate("() => window.__kidsIsland.getState()")
        assert st_awake["voiceTrigger"]["state"] == "awake"
        assert "wake" in st_awake["sfxLog"], f"唤醒瞬间应触发 wake 轻叮音，实际 sfxLog={st_awake['sfxLog']}"
        assert "听见" in page.locator('[data-testid="companion-hint"]').inner_text()
        assert page.locator('[data-testid="voice-wake-pill"]').get_attribute("data-nomi-state") == "awake"
        assert_layout(page, viewport["width"], viewport["height"], f"goal1190-{vp_name}-awake")
        if vp_name == "ipad":
            shot(page, shots_dir, f"goal1190_{vp_name}_02_awake.png")

        # 3. 忙碌态 (busy) + 提问短回复窗 (reply_window) 超时自动归位
        page.evaluate("() => window.__g1190.emitInteraction({ state: 'busy', reason: 'thinking' })")
        wait_eval(page, "() => document.querySelector('#stage-view svg.bobo')?.dataset.nomiState === 'busy'")
        assert "忙" in page.locator('[data-testid="companion-hint"]').inner_text()
        if vp_name == "ipad":
            shot(page, shots_dir, f"goal1190_{vp_name}_03_busy.png")

        page.evaluate("() => window.__g1190.emitInteraction({ state: 'reply_window', expiresInMs: 420, reason: 'ai_question' })")
        wait_eval(page, "() => document.querySelector('#stage-view svg.bobo')?.dataset.nomiState === 'reply_window'")
        assert "直接回答" in page.locator('[data-testid="companion-hint"]').inner_text()
        assert "直接回答" in page.locator('[data-testid="voice-wake-pill"]').inner_text()
        if vp_name == "ipad":
            shot(page, shots_dir, f"goal1190_{vp_name}_04_reply_window.png")

        # 短回复窗到期后应自动熄灭归位 standby
        wait_eval(
            page,
            "() => window.__kidsIsland.getState().voiceTrigger.state === 'standby' && document.querySelector('#stage-view svg.bobo')?.dataset.nomiState === 'standby'",
            timeout_ms=3000,
        )

        # 4. 进入真实做题关卡，验证底栏四态胶囊清晰可见且不遮挡主舞台 iframe
        page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'w01-math-count', pack_id: 'age-4-5' })")
        wait_eval(
            page,
            "() => document.getElementById('stage-view').dataset.stageKind === 'template' && !!document.querySelector('[data-testid=\"stage-iframe\"]')",
            timeout_ms=10000,
        )
        page.evaluate("() => window.__g1190.emitInteraction({ state: 'busy', reason: 'stage_busy' })")
        wait_eval(page, "() => document.getElementById('voice-wake-pill').dataset.nomiState === 'busy'")
        assert_layout(page, viewport["width"], viewport["height"], f"goal1190-{vp_name}-stage-busy")
        # 校验底部胶囊与主舞台 iframe 无垂直重叠遮挡
        no_overlap = page.evaluate(
            """() => {
              const pill = document.getElementById('voice-wake-pill').getBoundingClientRect();
              const frame = document.querySelector('[data-testid="stage-iframe"]').getBoundingClientRect();
              return pill.top >= frame.bottom - 1;
            }"""
        )
        assert no_overlap, "唤醒状态胶囊不得遮挡主舞台题目区域"
        if vp_name == "ipad":
            shot(page, shots_dir, f"goal1190_{vp_name}_05_stage_busy_no_overlap.png")

        # 5. 显式开启「免唤醒模式」+ 直白风险说明 + 刷新持久化 + 切回唤醒词
        page.locator('[data-testid="voice-wake-pill"]').click()
        wait_eval(page, "() => !document.getElementById('talk-layer').hidden")
        talk_desc_wake = page.locator('[data-testid="talk-trigger-desc"]').inner_text()
        assert "波波" in talk_desc_wake and "打断" in talk_desc_wake
        for bad in FORBIDDEN_JARGON:
            assert bad not in talk_desc_wake

        page.locator('[data-testid="voice-trigger-toggle"]').click()
        wait_eval(page, "() => window.__kidsIsland.getState().voiceTrigger.mode === 'free_talk'")
        assert "free_talk" in page.evaluate("() => window.__g1190.modeCalls")
        talk_desc_ft = page.locator('[data-testid="talk-trigger-desc"]').inner_text()
        assert "免唤醒" in talk_desc_ft and ("环境声" in talk_desc_ft or "打断" in talk_desc_ft)
        assert "波波" in page.locator('[data-testid="voice-trigger-toggle"]').inner_text()
        shot(page, shots_dir, f"goal1190_{vp_name}_06_free_talk_switch.png")

        # 刷新页面验证持久化仍保持 free_talk
        page.reload(wait_until="domcontentloaded")
        wait_eval(
            page,
            "() => window.__kidsIsland && window.__kidsIsland.getState().voiceCall && window.__kidsIsland.getState().voiceCall.status === 'connected' && !!window.__kidsIsland.getState().voiceTrigger",
            timeout_ms=12000,
        )
        assert page.evaluate("() => window.__g1190.createOpts.voiceTriggerMode") == "free_talk"
        assert page.evaluate("() => window.__kidsIsland.getState().voiceTrigger.mode") == "free_talk"

        # 在小助手诊断卡片切回「喊“波波”唤醒」
        page.locator('[data-testid="assistant-status-pill"]').click()
        wait_eval(page, "() => !document.getElementById('assistant-diag-panel').hidden")
        page.locator('[data-testid="diag-trigger-toggle"]').click()
        wait_eval(page, "() => window.__kidsIsland.getState().voiceTrigger.mode === 'wake_word'")
        page.locator('[data-testid="diag-close"]').click()

        # 6. XSS 与敏感令牌脱敏安全验证
        page.evaluate(
            """() => window.__g1190.emitInteraction({
              state: 'awake',
              wakeWord: '<img src=x onerror="window.__xss1190=1">波波',
              hint: 'Bearer secret_tok_999999 <script>window.__xss1190=2</script> WebSocket ASR',
              reason: 'xss_probe',
            })"""
        )
        wait_eval(page, "() => document.getElementById('voice-wake-pill').dataset.nomiState === 'awake'")
        assert page.evaluate("() => window.__xss1190 === undefined")
        pill_html = page.locator('[data-testid="voice-wake-pill"]').inner_html()
        assert "<script" not in pill_html.lower() and "<img" not in pill_html.lower()
        assert "secret_tok_999999" not in page.locator("body").inner_text()

        # 7. #1153 语义解耦：关闭 AI 通话后隐藏唤醒胶囊，避免与「通话已关」矛盾
        page.locator('[data-testid="call-toggle"]').click()
        wait_eval(page, "() => document.getElementById('btn-call').dataset.callStatus === 'disabled'")
        assert page.locator('[data-testid="voice-wake-pill"]').is_hidden()

        assert console_errors == [], f"console.error 不为空: {console_errors}"
        assert page_errors == [], f"pageerror 不为空: {page_errors}"
    finally:
        ctx.close()


def test_legacy_platform_sdk_graceful_degradation_zero_errors(browser, server, shots_dir):
    """模拟旧版线上尚未部署 #1189 的 site-sdk（无新 API），验证 0 报错优雅降级、UI 正常展示与本地切换持久化。"""
    vp = {"width": 1024, "height": 768}
    ctx = browser.new_context(viewport=vp)
    page = ctx.new_page()
    try:
        console_errors, page_errors = _boot_to_connected(page, server, viewport=vp, legacy=True)
        vt = page.evaluate("() => window.__kidsIsland.getState().voiceTrigger")
        assert vt["sdkSupported"] is False
        assert vt["mode"] == "wake_word"
        assert vt["state"] == "standby"
        assert "波波" in page.locator('[data-testid="voice-wake-pill"]').inner_text()

        # 旧版 SDK 仅推送 speaking 状态时，应安全联动 busy 态且 0 报错
        page.evaluate("() => window.__g1190.emitVoiceState({ state: 'speaking', active: true, aiSpeaking: true })")
        wait_eval(page, "() => window.__kidsIsland.getState().voiceTrigger.state === 'busy'")
        assert page.locator('[data-testid="voice-wake-pill"]').get_attribute("data-nomi-state") == "busy"

        # 旧版 SDK 下显式切换免唤醒模式不报错且持久化
        page.locator('[data-testid="voice-wake-pill"]').click()
        wait_eval(page, "() => !document.getElementById('talk-layer').hidden")
        page.locator('[data-testid="voice-trigger-toggle"]').click()
        wait_eval(page, "() => window.__kidsIsland.getState().voiceTrigger.mode === 'free_talk'")
        shot(page, shots_dir, "goal1190_legacy_sdk_degraded_ok.png")

        assert console_errors == [], f"旧版 SDK 优雅降级出现 console.error: {console_errors}"
        assert page_errors == [], f"旧版 SDK 优雅降级出现 pageerror: {page_errors}"
    finally:
        ctx.close()
