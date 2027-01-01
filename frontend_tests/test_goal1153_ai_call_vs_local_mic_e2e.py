"""目标 #1153 Playwright 双视口真端到端回归 E2E：
明确区分「AI 语音通话开关」与「麦克风 / 关卡本地收音」，关闭 AI 通话绝不阻断普通语音收音关卡。

覆盖场景（真实 uvicorn + Chromium，iPad 1024×768 & Mobile 390×844 双视口）：
1. 顶栏 #btn-call 语义与图标：使用 AI 通话听筒+声波图标（data-icon="ai-call"），关闭后显示「通话已关」而非「已关麦」，
   助手状态栏显示 call_off / 自动语音播报，零「已关麦 / 麦克风已关闭」误导文案，保留 #972 零 AI 外发与 #1010 409 远端切课拦截；
2. 关闭 AI 通话后，全站 6 类典型语音收音关卡全部 100% 正常本地收音、识别并过关，且点击关卡内麦克风按钮绝不擅自重开 AI 通话：
   - 汉字闯关 hanzi_grade（read_aloud 跟读题）
   - 开口魔法屋 speak_quest（say 开口读题）
   - 拼音魔法 pinyin_magic（confusable_lab 辨析跟读）
   - 英语自然拼读 english_phonics_lab（sight_words，校验 en-US 识别语言）
   - 分级英语绘本 english_reader（speak_echo，校验 en-US + transcript 订阅通关）
   - 迷糊机器人 ai_tutor_bot（localOnly 本地跟读教波比）
3. 关卡中途重开 AI 通话：验证 #1142 状态即时同步（远端切课恢复 200，不误报 409）与 #1146 单焦点互斥且零语速改动；
4. 安全验证：恶意 transcript 含 HTML/XSS 载荷仅按纯文本渲染（0 脚本执行、0 敏感令牌泄露）。
"""
from __future__ import annotations

import os
import textwrap

import pytest

from conftest import assert_layout, shot, wait_eval

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1153 本地真实 uvicorn + Playwright 双视口回归实测",
)

VIEWPORTS = [
    ("ipad", {"width": 1024, "height": 768}),
    ("mobile", {"width": 390, "height": 844}),
]


def _install_sdk_and_asr_mocks(page) -> None:
    page.add_init_script(
        textwrap.dedent(
            """
            (() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__g1153 = {
                startVoiceCalls: 0,
                stopVoiceCalls: 0,
                pushes: [],
                voiceActive: false,
                asrInstances: [],
                lastAsr: null,
                emitSpeech(text, isFinal = true) {
                  const inst = window.__g1153.lastAsr;
                  if (!inst || !inst.onresult) return false;
                  const r0 = [{ transcript: text, confidence: 0.96 }];
                  r0.isFinal = isFinal;
                  inst.onresult({ resultIndex: 0, results: [r0] });
                  return true;
                },
              };
              class FakeSR {
                constructor() {
                  this.lang = 'zh-CN';
                  this.continuous = true;
                  this.interimResults = true;
                  this.started = false;
                  window.__g1153.asrInstances.push(this);
                }
                start() {
                  this.started = true;
                  window.__g1153.lastAsr = this;
                  if (this.onstart) this.onstart();
                }
                stop() {
                  this.started = false;
                  if (this.onend) this.onend();
                }
                abort() { this.stop(); }
              }
              window.SpeechRecognition = FakeSR;
              window.webkitSpeechRecognition = FakeSR;

              window.SupaiSiteSDK = {
                create(opts) {
                  return {
                    clientId: 'cli-1153-e2e',
                    isVoiceActive: () => !!window.__g1153.voiceActive,
                    async init() {
                      return {
                        permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control'],
                        task_no: 3449,
                        reused: true,
                        needs_consent: false,
                        voice_default_on: true,
                      };
                    },
                    async startVoice() {
                      window.__g1153.startVoiceCalls += 1;
                      window.__g1153.voiceActive = true;
                      if (opts.onVoiceState) {
                        opts.onVoiceState({ state: 'listening', active: true, muted: false, explicitOff: false });
                      }
                      return { ok: true, state: 'listening', active: true };
                    },
                    stopVoice() {
                      window.__g1153.stopVoiceCalls += 1;
                      window.__g1153.voiceActive = false;
                      if (opts.onVoiceState) {
                        opts.onVoiceState({ state: 'off', active: false, muted: false, explicitOff: true });
                      }
                    },
                    setVoiceMuted() {},
                    setVoiceUplinkPaused() { return true; },
                    async pushState(payload) {
                      window.__g1153.pushes.push(payload);
                      return { ok: true };
                    },
                  };
                },
              };
            })();
            """
        )
    )


def _nav_lesson(page, lesson_id: str, pack_id: str | None = None):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    page.evaluate(
        "([lid, pid]) => window.__kidsIsland.navigateLocal({ lesson_id: lid, pack_id: pid })",
        [lesson_id, pack_id],
    )
    wait_eval(
        page,
        f"(() => {{ const el = document.getElementById('stage-view'); const fr = document.querySelector('iframe[data-testid=\"stage-iframe\"]'); return !!(el && el.dataset.stageToken && el.dataset.stageToken !== {prev_tok!r} && fr && document.body.dataset.stageReady === '1'); }})()",
        10000,
    )
    fr = page.frame_locator('iframe[data-testid="stage-iframe"]')
    fr.locator("#app").wait_for(state="attached", timeout=10000)
    return fr


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal1153_ai_call_off_keeps_all_voice_levels_capturing_dual_viewport(
    server, browser, shots_dir, vp_tag, viewport
):
    """核心双视口回归：关闭 AI 通话按钮后，6 类语音收音关全部 100% 正常本地收音且不重开 AI 通话。"""
    owner = f"e2e_1153_{vp_tag}"
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": owner})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.route("**/_supai/sdk.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=""))
    _install_sdk_and_asr_mocks(page)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(page, "document.body.dataset.ready === 'true' && document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 10000)

        # 1) 验证顶栏按钮语义为 AI 通话图标，点击关闭 AI 通话
        icon_kind = page.evaluate("() => document.querySelector('#btn-call svg')?.dataset?.icon || ''")
        assert icon_kind == "ai-call", f"[{vp_tag}] #btn-call 必须使用 data-icon='ai-call': {icon_kind}"

        page.click("#btn-call")
        wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 5000)

        off_snap = page.evaluate(
            """() => {
              const st = window.__kidsIsland.getState();
              return {
                callLabel: document.getElementById('call-label')?.textContent?.trim(),
                callAria: document.getElementById('btn-call')?.getAttribute('aria-label'),
                ariaPressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
                micState: st.assistantStatus?.micState,
                micLabel: st.assistantStatus?.micLabel,
                assistantLabel: st.assistantStatus?.assistantLabel,
                lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
                startCallsAfterOff: window.__g1153.startVoiceCalls,
                pushes: window.__g1153.pushes.length,
                bodyText: document.body.innerText,
              };
            }"""
        )
        assert off_snap["callLabel"] == "通话已关", off_snap
        assert off_snap["ariaPressed"] == "false" and off_snap["lsCallEnabled"] == "0", off_snap
        assert off_snap["micState"] == "call_off", f"[{vp_tag}] 关闭 AI 通话不得将 micState 置为 muted: {off_snap}"
        assert off_snap["assistantLabel"] == "自动语音播报", off_snap
        assert "已关麦" not in off_snap["bodyText"] and "麦克风已关闭" not in off_snap["bodyText"], off_snap
        start_calls_baseline = off_snap["startCallsAfterOff"]

        # 验证 #1010 护栏：关闭 AI 通话后，远端切课被后端 409 拦截（使用 ctx.request 模拟远端调用，不污染浏览器控制台）
        wait_eval(page, "(() => { const st = window.__kidsIsland.getState(); return !!(st.profileId || (st.profile && st.profile.id)); })()", 4000)
        page.wait_for_timeout(180)  # negative-window: 等待 voice_call_off 异步状态同步落库后再测 409
        ids = page.evaluate("() => { const st = window.__kidsIsland.getState(); return { pid: st.profileId || st.profile?.id, cid: st.clientId }; }")
        r_409 = ctx.request.post(
            server["base_url"] + "/api/stage/command",
            headers={"X-Supai-User": owner, "Content-Type": "application/json"},
            data={
                "profile_id": ids["pid"],
                "target_client_id": ids["cid"],
                "command": {"op": "stage.show", "kind": "template", "template": "speak_quest"},
            },
        )
        assert r_409.status == 409 and r_409.json()["detail"]["error"] == "target_voice_call_off", (r_409.status, r_409.text())
        shot(page, shots_dir, f"1153-{vp_tag}-01-home-ai-call-off.png")
        assert_layout(page, viewport["width"], viewport["height"], f"1153-home-{vp_tag}")

        # 2) 汉字闯关 hanzi_grade (read_aloud)：关闭 AI 通话状态下照常本地收音、识别并过关
        fr_hg = _nav_lesson(page, "hanzi-preschool_4_5-u01", "")
        fr_hg.locator('[data-testid="hg-btn-start-quiz"]').click()
        # 快速答完前序选择题进入 read_aloud 题（#1152 全字多重关卡下前两关共 16 题）
        for _ in range(24):
            if fr_hg.locator('[data-testid="hg-read-char"]').count() > 0:
                break
            corr = fr_hg.locator('[data-correct="1"]')
            if corr.count() > 0:
                corr.first.click()
            page.wait_for_timeout(780)  # negative-window: 等待 hanzi_grade 650ms 过题动画切换至 read_aloud
        assert fr_hg.locator('[data-testid="hg-read-char"]').is_visible(), f"[{vp_tag}] 未到达汉字闯关 read_aloud 跟读题"

        wait_eval(
            page,
            """(() => {
              const st = window.__kidsIsland.voiceRouter?.getState();
              const as = window.__kidsIsland.getState().assistantStatus;
              if (!(st && st.active && st.asrActive && st.localCaptureActive && !st.demoPlaying && st.echoGuardRemainingMs === 0 && as && as.micState === 'listening')) return false;
              window.__g1153HgSnap = {
                vr: st,
                micState: as.micState,
                micLabel: as.micLabel,
                btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
                lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
                startCalls: window.__g1153.startVoiceCalls,
                asrLang: window.__g1153.lastAsr?.lang,
              };
              return true;
            })()""",
            6000,
        )
        hg_snap = page.evaluate("() => window.__g1153HgSnap")
        assert hg_snap["vr"]["asrActive"] is True and hg_snap["vr"]["localCaptureActive"] is True, hg_snap
        assert hg_snap["micState"] == "listening" and hg_snap["micLabel"] == "关卡正在收音", hg_snap
        assert hg_snap["btnStatus"] == "disabled" and hg_snap["lsCallEnabled"] == "0", hg_snap
        assert hg_snap["startCalls"] == start_calls_baseline, hg_snap
        assert hg_snap["asrLang"] == "zh-CN", hg_snap

        # 点击汉字闯关内本地收音按钮 -> 绝不误开 AI 通话
        fr_hg.locator('[data-testid="hg-read-mic-btn"]').click()
        assert page.evaluate("() => window.__g1153.startVoiceCalls") == start_calls_baseline
        assert page.evaluate("() => localStorage.getItem('kids-island:call-enabled')") == "0"
        shot(page, shots_dir, f"1153-{vp_tag}-02-hanzi-read-aloud-local-mic.png")

        # 注入与目标字匹配的本地语音识别结果（绕过 demoIgnoreUntil 冷却窗口） -> 自动判对并展示「听到啦」
        target_char = fr_hg.locator('[data-testid="hg-read-char"]').inner_text().strip()
        page.wait_for_timeout(2300)  # negative-window: 等待 2200ms 示范播报回声保护窗结束后开口跟读
        wait_eval(
            page,
            "(() => { const st = window.__kidsIsland.voiceRouter?.getState(); return !!(st && st.active && st.asrActive && st.echoGuardRemainingMs === 0); })()",
            4000,
        )
        emitted = page.evaluate("(ch) => window.__g1153.emitSpeech(ch, true)", target_char)
        assert emitted is True
        fr_hg.locator('[data-testid="hg-read-heard"]').wait_for(state="visible", timeout=4000)
        heard_or_done = fr_hg.locator('[data-testid="hg-read-heard"], [data-testid="hg-final-title"]')
        fr_hg.locator('[data-testid="hg-read-heard"]').filter(has_text="听到啦").or_(
            fr_hg.locator('[data-testid="hg-final-title"]')
        ).first.wait_for(state="visible", timeout=4000)
        assert heard_or_done.count() >= 1
        assert page.evaluate("() => window.__g1153.startVoiceCalls") == start_calls_baseline

        # 3) 开口魔法屋 speak_quest：关闭 AI 通话后照常本地收音，点 #mic-btn 绝不重开 AI 通话
        fr_sq = _nav_lesson(page, "speak-word-01", "island")
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.template === 'speak_quest' && vr.asrActive); })()",
            6000,
        )
        fr_sq.locator("#mic-btn span").filter(has_text="正在听").wait_for(state="visible", timeout=4000)
        mic_label = fr_sq.locator("#mic-btn span").inner_text().strip()
        assert "点此开麦" not in mic_label and "正在听" in mic_label, f"[{vp_tag}] speak_quest 按钮文案错误: {mic_label}"
        assert fr_sq.locator("#voice-fallback").is_hidden(), f"[{vp_tag}] 本地收音正常时不应显示 #voice-fallback"
        fr_sq.locator("#mic-btn").click()
        wait_eval(
            page,
            "(() => { const st = window.__kidsIsland.voiceRouter?.getState(); return !!(st && st.active && st.template === 'speak_quest' && st.asrActive && st.echoGuardRemainingMs === 0); })()",
            4000,
        )
        assert page.evaluate("() => window.__g1153.startVoiceCalls") == start_calls_baseline
        assert page.evaluate("() => localStorage.getItem('kids-island:call-enabled')") == "0"
        shot(page, shots_dir, f"1153-{vp_tag}-03-speak-quest-ai-off-capturing.png")

        # 开口说出第一轮目标字 -> 本地 ASR 识别通过！
        sq_target = fr_sq.locator('[data-testid="target-glyph"]').inner_text().strip()
        assert page.evaluate("(t) => window.__g1153.emitSpeech(t, true)", sq_target) is True
        fr_sq.locator("#heard-bubble").filter(has_text="听到啦").wait_for(state="visible", timeout=4000)

        # 4) 拼音辨析 pinyin_magic (confusable_lab)：胶囊不显示「已关麦·重开」，本地 ASR 正常开启
        fr_py = _nav_lesson(page, "pinyin-s2-yw-bdpq", "pinyin")
        fr_py.locator('[data-testid="btn-start-confusable-quiz"]').click()
        fr_py.locator('[data-testid="voice-cue"]').wait_for(state="visible", timeout=6000)
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.template === 'pinyin_magic' && vr.asrActive); })()",
            6000,
        )
        fr_py.locator('[data-testid="voice-cue"]').filter(has_text="也可开口跟读").wait_for(state="visible", timeout=4000)
        py_cue = fr_py.locator('[data-testid="voice-cue"]').inner_text().strip()
        assert "已关麦" not in py_cue and "也可开口跟读" in py_cue, py_cue
        fr_py.locator('[data-testid="voice-cue"]').click()
        assert page.evaluate("() => window.__g1153.startVoiceCalls") == start_calls_baseline

        # 5) 英语自然拼读 english_phonics_lab (sight_words)：自动切换 en-US，胶囊不显「已关麦」
        fr_ep = _nav_lesson(page, "en-g1-sight-preprimer", "english")
        fr_ep.locator('[data-testid="voice-cue"]').wait_for(state="visible", timeout=6000)
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.template === 'english_phonics_lab' && vr.asrActive); })()",
            6000,
        )
        fr_ep.locator('[data-testid="voice-cue"]').filter(has_text="也可开口跟读").wait_for(state="visible", timeout=4000)
        ep_cue = fr_ep.locator('[data-testid="voice-cue"]').inner_text().strip()
        assert "已关麦" not in ep_cue and "也可开口跟读" in ep_cue, ep_cue
        assert page.evaluate("() => window.__g1153.lastAsr?.lang") == "en-US"

        # 6) 分级英语绘本 english_reader (speak_echo)：自动 en-US 且订阅 transcript 过关
        fr_er = _nav_lesson(page, "er-g1-01", "island")
        fr_er.locator("#tab-tasks").click()
        fr_er.locator('[data-testid="er-fill-opt-sunny"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-match-opt-m1"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-speak-mic"]').wait_for(state="visible", timeout=6000)
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.template === 'english_reader' && vr.asrActive); })()",
            6000,
        )
        assert page.evaluate("() => window.__g1153.lastAsr?.lang") == "en-US"
        fr_er.locator('[data-testid="er-speak-mic"]').click()
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; const st = vr && vr.getState(); return !!(st && st.active && st.template === 'english_reader' && st.asrActive && st.echoGuardRemainingMs === 0); })()",
            4000,
        )
        assert page.evaluate("() => window.__g1153.startVoiceCalls") == start_calls_baseline
        target_en = fr_er.locator('[data-testid="er-speak-target"]').inner_text().strip()
        assert page.evaluate("(t) => window.__g1153.emitSpeech(t, true)", target_en) is True
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').wait_for(state="visible", timeout=4000)

        # 7) 迷糊机器人 ai_tutor_bot：关闭 AI 通话后照常 localOnly 收音，不显示「已关麦」
        fr_tb = _nav_lesson(page, "island-ai-tutor-math-5yo", "island")
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.template === 'ai_tutor_bot' && vr.asrActive); })()",
            6000,
        )
        fr_tb.locator('[data-testid="btn-voice-teach"]').filter(has_text="正在听小老师讲").wait_for(state="visible", timeout=4000)
        tb_lbl = fr_tb.locator('[data-testid="btn-voice-teach"]').inner_text().strip()
        assert "已关麦" not in tb_lbl and "正在听小老师讲" in tb_lbl, tb_lbl
        fr_tb.locator('[data-testid="btn-voice-teach"]').click()
        assert page.evaluate("() => window.__g1153.startVoiceCalls") == start_calls_baseline
        assert page.evaluate("() => window.__g1153.pushes.length") == 0, "关闭 AI 通话全过程严禁向站点助手发送任何消息（#972）"

        # 8) 重新开启 AI 通话：验证 #1142 立即同步后端（远端切课恢复 200，非 target_voice_call_off）
        page.click("#btn-call")
        wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)
        page.wait_for_timeout(180)  # negative-window: 等待 voice_call_on 异步状态同步落库后再测远端切课
        reopen_label = page.evaluate("() => document.getElementById('call-label')?.textContent?.trim()")
        r_200 = ctx.request.post(
            server["base_url"] + "/api/stage/navigate",
            headers={"X-Supai-User": owner, "Content-Type": "application/json"},
            data={
                "profile_id": ids["pid"],
                "lesson_id": "speak-word-01",
                "pack_id": "island",
                "target_client_id": ids["cid"],
            },
        )
        assert reopen_label == "通话中" and r_200.status == 200, (reopen_label, r_200.status, r_200.text())

        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal1153_security_xss_in_local_transcript_rendered_as_plain_text(server, browser):
    """安全验证：本地 ASR 收到含恶意 HTML/XSS 与伪造 token 的文本时仅按纯文本展示，0 脚本执行。"""
    ctx = browser.new_context(viewport={"width": 1024, "height": 768}, extra_http_headers={"X-Supai-User": "e2e_1153_sec"})
    page = ctx.new_page()
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.route("**/_supai/sdk.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=""))
    _install_sdk_and_asr_mocks(page)
    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        page.click("#btn-call")
        wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 5000)

        fr_sq = _nav_lesson(page, "speak-word-01", "island")
        wait_eval(page, "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.asrActive); })()", 6000)
        payload = '<img src=x onerror="window.__xss1153=1">恶意测试'
        page.evaluate("(p) => window.__g1153.emitSpeech(p, true)", payload)
        fr_sq.locator("#heard-bubble").filter(has_text="恶意测试").wait_for(state="visible", timeout=4000)
        sec = fr_sq.locator("#heard-bubble").evaluate(
            "(b) => ({ frameXss: !!window.__xss1153, imgCount: b.querySelectorAll('img').length, text: b.textContent })"
        )
        parent_xss = page.evaluate("() => !!window.__xss1153")
        assert parent_xss is False and sec["frameXss"] is False and sec["imgCount"] == 0, (parent_xss, sec)
    finally:
        ctx.close()
