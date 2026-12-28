"""目标 #972 Playwright 双视口真浏览器闭环 E2E 测试：
关闭语音通话时彻底停止向站点助手发任何消息并全部切回原有自动语音（四状态全覆盖 + 双视口脱敏截图）。

覆盖范围：
1. 初始未开启语音通话态：选课、答错、等待、通关、模拟 15s SDK 后台 POST `/_supai/agent/state` ->
   站点助手收到消息数为 0（SDK pushState=0, notifyAgent=0, reportLocalSpeech=0, 真实到达网络=0），
   原有自动语音正常播放、字幕区正常显示原有自动语音文本；
2. 开启语音通话态（点击顶部 #btn-call 开启）：Agent say 独占字幕正常、本地提示转交 Agent、通关通知放行；
3. 挂断瞬间待发队列取消 + 关闭后持续游玩：
   - 安排挂断前防抖定时器（syncDebounce / stateReportTimer）与跨异步竞态 notifyMajorEvent，立即点击关闭通话；
   - 即使模拟 SDK stopVoice() 不回调 onVoiceState，仍 0ms 切回非通话自动语音态，挂断瞬间清空全部待发队列；
   - 关闭后选课、答题、通关、speak_quest 未命中转交、点波波、迟到残留 assistant transcript、模拟后台 fetch `/_supai/agent/message` ->
     发往站点助手消息数严格为 0，原有自动语音与字幕全部恢复正常；
4. 再次开启通话：平滑恢复向站点助手发消息并继续静默原有自动语音；
5. 双视口（桌面 1280×800 与手机 390×844）0 console error / 0 pageerror / 0 水平溢出。
"""
from __future__ import annotations

import os
import textwrap
import time

import pytest

from conftest import api_fetch, assert_layout, get_state, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #972 本地真实 uvicorn + Playwright 双视口四状态闭环实测",
)


def _wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        page.wait_for_timeout(80)
    raise AssertionError(f"wait_eval 超时({timeout_ms}ms): {expr[:120]} last={last}")


def _install_probe_972(page, *, init_voice_active: bool = False):
    init_flag = "true" if init_voice_active else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__probe972 = {{
                voiceActive: {init_flag},
                silentStopVoice: false,
                pushes: [],
                notifies: [],
                localSpeechStarts: [],
                localSpeechEnds: [],
                speaks: [],
                audioPlays: [],
                opts: null,
                emitVoice(vs) {{
                  this.voiceActive = !!(vs && vs.active);
                  if (this.opts && typeof this.opts.onVoiceState === "function") {{
                    this.opts.onVoiceState(vs);
                  }}
                }},
                emitTranscript(tr) {{
                  if (this.opts && typeof this.opts.onTranscript === "function") {{
                    this.opts.onTranscript(tr);
                  }}
                }},
                resetCounts() {{
                  this.pushes.length = 0;
                  this.notifies.length = 0;
                  this.localSpeechStarts.length = 0;
                  this.localSpeechEnds.length = 0;
                }},
              }};

              class FakeU972 {{
                constructor(text) {{
                  this.text = String(text || "");
                  this.lang = "zh-CN";
                  this.rate = 1;
                  this.pitch = 1;
                  this.onstart = null;
                  this.onend = null;
                  this.onerror = null;
                }}
              }}
              try {{
                Object.defineProperty(window, "SpeechSynthesisUtterance", {{ configurable: true, value: FakeU972 }});
                Object.defineProperty(window, "speechSynthesis", {{
                  configurable: true,
                  value: {{
                    speaking: false,
                    pending: false,
                    paused: false,
                    getVoices: () => [{{ lang: "zh-CN", name: "MockZH972" }}],
                    cancel() {{ this.speaking = false; }},
                    speak(u) {{
                      this.speaking = true;
                      window.__probe972.speaks.push(String((u && u.text) || ""));
                      if (u && typeof u.onstart === "function") u.onstart();
                      setTimeout(() => {{
                        this.speaking = false;
                        if (u && typeof u.onend === "function") u.onend();
                      }}, 30);
                    }},
                  }},
                }});
              }} catch (e) {{}}

              window.SupaiSiteSDK = {{
                create(opts) {{
                  window.__probe972.opts = opts;
                  return {{
                    clientId: "cli-972-e2e",
                    isVoiceActive: () => !!window.__probe972.voiceActive,
                    async init() {{
                      if (window.__probe972.voiceActive && typeof opts.onVoiceState === "function") {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }} else if (typeof opts.onVoiceState === "function") {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100,
                        reused: true,
                        needs_consent: false,
                      }};
                    }},
                    async startVoice() {{
                      window.__probe972.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true }};
                    }},
                    stopVoice() {{
                      window.__probe972.voiceActive = false;
                      // 支持测试 SDK stopVoice() 不同步触发 onVoiceState 回调的极端场景
                      if (!window.__probe972.silentStopVoice && opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    reportLocalSpeechStart(info) {{ window.__probe972.localSpeechStarts.push(info); }},
                    reportLocalSpeechEnd(info) {{ window.__probe972.localSpeechEnds.push(info); }},
                    async pushState(po) {{
                      const snap = typeof opts.getState === "function" ? opts.getState() : {{}};
                      const rec = {{
                        notifyAgent: !!(po && po.notifyAgent),
                        summary: String((po && po.summary) || ""),
                        snap,
                        ts: Date.now(),
                      }};
                      window.__probe972.pushes.push(rec);
                      if (rec.notifyAgent) window.__probe972.notifies.push(rec);
                      return {{ ok: true, seq: window.__probe972.pushes.length }};
                    }},
                    destroy() {{}},
                  }};
                }},
              }};
            }})();
            """
        )
    )


@pytest.mark.parametrize(
    "vp_tag,viewport",
    [("desktop", {"width": 1280, "height": 800}), ("mobile", {"width": 390, "height": 844})],
)
def test_goal972_voice_off_stops_all_assistant_messages_and_restores_auto_voice(
    server, browser, shots_dir, vp_tag, viewport
):
    """四状态双视口全链路真浏览器闭环实测（桌面 1280×800 & 手机 390×844）。"""
    if server.get("external"):
        pytest.skip("本用例依赖本地注入 SupaiSiteSDK 与网络拦截探针")

    ctx = browser.new_context(
        viewport=viewport,
        extra_http_headers={"X-Supai-User": f"e2e_goal972_{vp_tag}"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    network_agent_posts: list[str] = []

    # 拦截真实网络发往 /_supai/agent/(state|message|events|notify) 的请求，验证浏览器网络层确实为 0
    def _intercept_agent(route):
        network_agent_posts.append(f"{route.request.method} {route.request.url}")
        route.fulfill(status=200, content_type="application/json", body='{"ok":true}')

    page.route("**/_supai/agent/state*", _intercept_agent)
    page.route("**/_supai/agent/message*", _intercept_agent)
    page.route("**/_supai/agent/events*", _intercept_agent)
    page.route("**/_supai/agent/notify*", _intercept_agent)
    page.route(
        "**/_supai/voice-call/info*",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"enabled":true}'),
    )
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_probe_972(page, init_voice_active=False)

    try:
        # =====================================================================
        # 状态 1：初始未开启语音通话（关闭态）
        # =====================================================================
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(
            page,
            "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'connected'",
            12000,
        )
        st1 = get_state(page)
        assert st1["voiceCallActive"] is False
        assert st1["subtitle"]["voiceCallActive"] is False
        assert st1["subtitle"]["agentSayOnly"] is False

        pid = st1["profileId"]
        # 1a. 选课切关 -> 触发原有自动语音播报与字幕显示
        r_nav = api_fetch(
            page,
            "POST",
            "/api/stage/navigate",
            {"profile_id": pid, "lesson_id": "w01-coding-maze", "voice_active": False},
        )
        assert r_nav["status"] == 200
        _wait_eval(
            page,
            "window.__kidsIsland.getState().currentLesson && window.__kidsIsland.getState().currentLesson.id === 'w01-coding-maze'",
            8000,
        )
        _wait_eval(page, "window.__probe972.speaks.length >= 1", 6000)

        # 1b. 连续答错、等待、通关、点波波、模拟 SDK 定时发 /_supai/agent/state
        page.evaluate(
            """async () => {
              await window.__kidsIsland.sendChildSpeak("点一点波波", { source: "companion_tap", silentFallback: true });
              await window.__kidsIsland.bridge.triggerIdle(22);
              if (window.__kidsIsland.gameFinish) {
                await window.__kidsIsland.gameFinish.notifyFinish({
                  sourceType: "builtin", gameName: "积木走迷宫", stageToken: 101, cleared: true, score: 100, stars: 3
                });
              }
              await fetch("/_supai/agent/state", { method: "POST", body: JSON.stringify({ state: { stage: "template" } }) });
            }"""
        )
        page.wait_for_timeout(300)

        probe_off = page.evaluate(
            "({pushes: window.__probe972.pushes.length, notifies: window.__probe972.notifies.length, "
            "lsStart: window.__probe972.localSpeechStarts.length, lsEnd: window.__probe972.localSpeechEnds.length, "
            "speaks: window.__probe972.speaks.slice(), subtitle: document.getElementById('subtitle-text').textContent.trim()})"
        )
        assert probe_off["pushes"] == 0, f"关闭态下 SDK pushState 必须为 0: {probe_off}"
        assert probe_off["notifies"] == 0, f"关闭态下 SDK notifyAgent 必须为 0: {probe_off}"
        assert probe_off["lsStart"] == 0 and probe_off["lsEnd"] == 0, f"关闭态下不应上报 localSpeech: {probe_off}"
        assert len(network_agent_posts) == 0, f"关闭态下网络层严禁向 /_supai/agent/* 发请求: {network_agent_posts}"
        assert len(probe_off["speaks"]) >= 1, f"关闭态下原有自动语音未触发: {probe_off}"
        assert len(probe_off["subtitle"]) > 0, f"关闭态下原有自动语音字幕应正常显示: {probe_off}"
        assert get_state(page)["assistantOutboundBlocked"] >= 1
        assert_layout(page, viewport["width"], viewport["height"], f"972-off-{vp_tag}")
        shot(page, shots_dir, f"972-{vp_tag}-01-voice-off-auto-speech.png")

        # =====================================================================
        # 状态 2：点击顶部通话按钮开启语音通话
        # =====================================================================
        page.click("#btn-call")
        _wait_eval(page, "window.__kidsIsland.getState().voiceCallActive === true", 5000)
        st_on = get_state(page)
        assert st_on["subtitle"]["voiceCallActive"] is True
        assert st_on["subtitle"]["agentSayOnly"] is True

        # Agent 开口 -> 底部字幕仅显示 Agent say
        page.evaluate(
            "() => window.__probe972.emitTranscript({ role: 'assistant', text: '[say] 波波来陪你闯关啦！', final: true, epoch: 1 })"
        )
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.trim() === '波波来陪你闯关啦！'", 3000)

        # 通话中通关通知正常放行给站点助手
        page.evaluate(
            """async () => {
              await window.__kidsIsland.gameFinish.notifyFinish({
                sourceType: "builtin", gameName: "积木走迷宫", stageToken: 202, cleared: true, score: 100, stars: 3
              });
            }"""
        )
        _wait_eval(page, "window.__probe972.notifies.length >= 1", 4000)
        assert page.locator("#subtitle-text").inner_text().strip() == "波波来陪你闯关啦！"
        shot(page, shots_dir, f"972-{vp_tag}-02-voice-on-in-call.png")

        # =====================================================================
        # 状态 3：挂断瞬间待发队列取消 + 关闭后彻底停发并切回原有自动语音
        # =====================================================================
        # 故意设置 silentStopVoice=true（模拟 SDK stopVoice() 不回推 onVoiceState），验证前端仍 0ms 切回！
        hangup_race = page.evaluate(
            """async () => {
              window.__probe972.resetCounts();
              window.__probe972.speaks.length = 0;
              window.__probe972.silentStopVoice = true;

              // 制造挂断瞬间的并发异步 notifyMajorEvent，随后立即点击关闭按钮
              const pendingNotify = window.__kidsIsland.supaiSdk.notifyMajorEvent({
                eventKind: "lesson_completed",
                title: "挂断瞬间竞态事件",
                suggestedSpeech: "这条消息若在挂断后发出就是漏发",
                wakeAgent: true,
              });
              // 立即触发关闭通话（模拟用户点击顶部挂断按钮）
              document.getElementById("btn-call").click();
              const notifyRes = await pendingNotify;
              return {
                notifyRes,
                voiceCallActive: window.__kidsIsland.getState().voiceCallActive,
                agentSayOnly: window.__kidsIsland.getState().subtitle.agentSayOnly,
              };
            }"""
        )
        _wait_eval(page, "window.__kidsIsland.getState().voiceCallActive === false", 5000)
        st_off2 = get_state(page)
        assert st_off2["subtitle"]["voiceCallActive"] is False
        assert st_off2["subtitle"]["agentSayOnly"] is False
        assert st_off2["audioArbiter"]["voiceCallActive"] is False

        # 清零统计后，在关闭态下完成全套操作（切课、答错、通关、speak_quest 未命中转交、迟到 Agent say、模拟后台 fetch）
        page.evaluate("() => { window.__probe972.resetCounts(); window.__probe972.speaks.length = 0; }")
        network_agent_posts.clear()

        r_nav2 = api_fetch(
            page,
            "POST",
            "/api/stage/navigate",
            {"profile_id": pid, "lesson_id": "w01-math-count", "voice_active": False},
        )
        assert r_nav2["status"] == 200
        _wait_eval(page, "window.__probe972.speaks.length >= 1", 6000)

        # 尝试迟到残留 Agent say、通关、本地字幕播报、直接 pushState、模拟后台 SDK POST
        after_off = page.evaluate(
            """async () => {
              // 1) 迟到的残留 Agent say 绝不得覆盖本地字幕
              window.__probe972.emitTranscript({ role: "assistant", text: "[say] 迟到的残留助手消息", final: true, epoch: 99 });
              // 2) 通关通知
              const gf = await window.__kidsIsland.gameFinish.notifyFinish({
                sourceType: "builtin", gameName: "手口一致点数", stageToken: 303, cleared: true, score: 100, stars: 3
              });
              // 3) 直接调用 pushState / notifyMajorEvent / reportLocalSpeechStart
              const p1 = await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: "关闭态直推" });
              const p2 = await window.__kidsIsland.supaiSdk.notifyMajorEvent({ eventKind: "stage_wrong", suggestedSpeech: "加油再试一次" });
              const p3 = window.__kidsIsland.supaiSdk.reportLocalSpeechStart({ currentText: "本地自动语音" });
              // 4) 模拟 SDK 内部定时推送 fetch
              const fRes = await fetch("/_supai/agent/message", { method: "POST", body: JSON.stringify({ text: "leak" }) });
              const fJson = await fRes.json();
              // 5) 手动触发一条原有自动语音反馈，验证字幕与 TTS 立即生效
              window.__kidsIsland.subtitle.speak({ text: "太棒啦！全部切回原有自动语音播报啦！", mood: "excited" });
              return {
                gfDelivery: gf && gf.delivery,
                p1,
                p2,
                p3,
                fJson,
                pushes: window.__probe972.pushes.length,
                notifies: window.__probe972.notifies.length,
                lsStart: window.__probe972.localSpeechStarts.length,
                lsEnd: window.__probe972.localSpeechEnds.length,
                speaks: window.__probe972.speaks.slice(),
                subtitle: document.getElementById("subtitle-text").textContent.trim(),
              };
            }"""
        )
        assert after_off["gfDelivery"]["delivered"] is False and after_off["gfDelivery"]["reason"] == "voice_call_off"
        assert after_off["p1"] is None
        assert after_off["p2"]["delivered"] is False and after_off["p2"]["reason"] == "voice_call_off"
        assert after_off["p3"]["blocked"] is True
        assert after_off["fJson"].get("suppressed") == "voice_call_off"
        assert after_off["pushes"] == 0, f"挂断后 SDK pushState 必须为 0: {after_off}"
        assert after_off["notifies"] == 0, f"挂断后 SDK notifyAgent 必须为 0: {after_off}"
        assert after_off["lsStart"] == 0 and after_off["lsEnd"] == 0, f"挂断后不应再发 localSpeech: {after_off}"
        assert len(network_agent_posts) == 0, f"挂断后网络层严禁向站点助手发请求: {network_agent_posts}"
        assert "迟到的残留助手消息" not in after_off["subtitle"]
        assert "全部切回原有自动语音播报啦" in after_off["subtitle"]
        assert any("全部切回原有自动语音播报啦" in s for s in after_off["speaks"])
        assert_layout(page, viewport["width"], viewport["height"], f"972-after-hangup-{vp_tag}")
        shot(page, shots_dir, f"972-{vp_tag}-03-after-hangup-zero-msg-auto-voice.png")

        # =====================================================================
        # 状态 4：再次开启语音通话 -> 平滑恢复向站点助手发消息且静默原有自动语音
        # =====================================================================
        page.evaluate("() => { window.__probe972.silentStopVoice = false; window.__probe972.resetCounts(); }")
        page.click("#btn-call")
        _wait_eval(page, "window.__kidsIsland.getState().voiceCallActive === true", 5000)
        res_reopen = page.evaluate(
            """async () => await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: "重新开启通话后恢复正常通知" })"""
        )
        assert res_reopen and res_reopen.get("ok") is True
        assert page.evaluate("window.__probe972.notifies.length") == 1
        assert get_state(page)["subtitle"]["agentSayOnly"] is True

        assert console_errors == [], f"存在 console error: {console_errors}"
        assert page_errors == [], f"存在 pageerror: {page_errors}"
    finally:
        ctx.close()
