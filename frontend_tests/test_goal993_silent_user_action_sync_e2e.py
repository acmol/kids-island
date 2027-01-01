"""目标 #993 Playwright 双视口真浏览器闭环 E2E 测试：
1. 开启语音通话态（voice_active=true）：
   - 孩子连续执行打开/关闭抽屉、进关、在沙箱 iframe 内点击按钮、高频连点合并、回首页等日常操作；
   - recent_actions 有序、精简（{ts, action, target, lesson_id, detail}）并按 18 条上限环形截断，实时反映在状态上报与真实后端 GET /api/agent/state；
   - 日常操作静默同步到 SDK（notifyAgent=false, silent=true, 标注【操作同步·静默可不说】），不强制触发多余语音播报，极简 Push 快照仍 <=200 字符 / <=380 字节且 0 黑名单噪音字段；
   - 兼容平台 #990 原生静默事件通道（挂载 reportUserAction 后自动切原生通道并传递完整结构化 payload）；
   - 点击 hanzi_magic「听提示」求助按钮时，作为高语义求助事件（【听提示求助】+ 提示文本）实时推给通话中的助手，使波波能顺势开口念出；
2. 关闭语音通话态（voice_active=false）：
   - 严格坚守 #972 停推红线：挂断清空待发队列，关麦后操作 0 次推给 SDK、0 次到达 /_supai/agent/*，但本地与后端 get_stage_state 仍完整记录 recent_actions 轨迹；
   - 重新开启通话后自动补发同步；
3. 隐私安全与双视口布局：家长锁脱敏为 parent_private 零算术题泄露，双视口（桌面 1280×800 & 手机 390×844）0 console error / 0 pageerror / 0 水平溢出并产出脱敏截图。
"""
from __future__ import annotations

import json
import os
import textwrap
import time

import pytest

from conftest import api_fetch, assert_layout, get_state, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #993 本地真实 uvicorn + Playwright 双视口闭环实测",
)

FORBIDDEN_PUSH_KEYS = {
    "playtime", "stars", "stage_token", "subtitle_text", "subtitle_mood",
    "video_playing", "recent_actions", "stage_html_summary", "viewport",
    "last_game_finish", "game_progress", "voice_route", "pack_id",
}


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


def _install_probe_993(page, *, init_voice_active: bool = True):
    init_flag = "true" if init_voice_active else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__probe993 = {{
                voiceActive: {init_flag},
                pushes: [],
                notifies: [],
                nativeActions: [],
                speaks: [],
                sdkInstance: null,
                opts: null,
                enableNativeActionChannel() {{
                  if (this.sdkInstance) {{
                    this.sdkInstance.reportUserAction = async (payload) => {{
                      this.nativeActions.push(payload);
                      return {{ ok: true, seq: this.nativeActions.length }};
                    }};
                  }}
                }},
                reset() {{
                  this.pushes.length = 0;
                  this.notifies.length = 0;
                  this.nativeActions.length = 0;
                  this.speaks.length = 0;
                }},
              }};

              class FakeU993 {{
                constructor(text) {{
                  this.text = String(text || "");
                  this.lang = "zh-CN";
                  this.onstart = null;
                  this.onend = null;
                }}
              }}
              try {{
                Object.defineProperty(window, "SpeechSynthesisUtterance", {{ configurable: true, value: FakeU993 }});
                Object.defineProperty(window, "speechSynthesis", {{
                  configurable: true,
                  value: {{
                    speaking: false, pending: false, paused: false,
                    getVoices: () => [{{ lang: "zh-CN", name: "MockZH993" }}],
                    cancel() {{ this.speaking = false; }},
                    speak(u) {{
                      this.speaking = true;
                      window.__probe993.speaks.push(String((u && u.text) || ""));
                      if (u && typeof u.onstart === "function") u.onstart();
                      setTimeout(() => {{ this.speaking = false; if (u && typeof u.onend === "function") u.onend(); }}, 20);
                    }},
                  }},
                }});
              }} catch (e) {{}}

              window.SupaiSiteSDK = {{
                create(opts) {{
                  window.__probe993.opts = opts;
                  const inst = {{
                    clientId: "cli-993-e2e",
                    isVoiceActive: () => !!window.__probe993.voiceActive,
                    async init() {{
                      if (window.__probe993.voiceActive && typeof opts.onVoiceState === "function") {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }} else if (typeof opts.onVoiceState === "function") {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100, reused: true, needs_consent: false,
                      }};
                    }},
                    async startVoice() {{
                      window.__probe993.voiceActive = true;
                      if (opts.onVoiceState) opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      return {{ ok: true }};
                    }},
                    stopVoice() {{
                      window.__probe993.voiceActive = false;
                      if (opts.onVoiceState) opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                    }},
                    reportLocalSpeechStart() {{}},
                    reportLocalSpeechEnd() {{}},
                    async pushState(po) {{
                      const snap = typeof opts.getState === "function" ? opts.getState() : {{}};
                      const rec = {{
                        notifyAgent: !!(po && po.notifyAgent),
                        silent: !!(po && po.silent),
                        eventType: String((po && po.eventType) || ""),
                        summary: String((po && po.summary) || ""),
                        actionEvent: (po && po.actionEvent) || null,
                        snap,
                        ts: Date.now(),
                      }};
                      window.__probe993.pushes.push(rec);
                      if (rec.notifyAgent) window.__probe993.notifies.push(rec);
                      return {{ ok: true, seq: window.__probe993.pushes.length }};
                    }},
                    destroy() {{}},
                  }};
                  window.__probe993.sdkInstance = inst;
                  return inst;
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
def test_goal993_silent_action_sync_help_hint_and_voice_off_guard(
    server, browser, shots_dir, vp_tag, viewport
):
    ctx = browser.new_context(
        viewport=viewport,
        extra_http_headers={"X-Supai-User": f"e2e_goal993_{vp_tag}"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    network_agent_posts: list[str] = []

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
    _install_probe_993(page, init_voice_active=True)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(
            page,
            "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'connected'",
            12000,
        )
        pid = get_state(page)["profileId"]
        assert get_state(page)["voiceCallActive"] is True
        page.evaluate("() => window.__probe993.reset()")

        # ------------------------------------------------------------------
        # 1. 开启通话态：打开/关闭选课抽屉 -> 进关 -> 点击 iframe 选项 -> 回首页
        # ------------------------------------------------------------------
        page.click("#btn-lessons")
        _wait_eval(page, "window.__kidsIsland.getState().openLayer === 'lessons-layer'", 5000)
        page.keyboard.press("Escape")
        _wait_eval(page, "window.__kidsIsland.getState().openLayer === null", 4000)

        # 切入 w01-coding-maze 并在沙箱 iframe 内点击真实积木按钮（避开 voice-cue 主动朗读胶囊）
        assert page.evaluate("() => window.__probe993.speaks.length") == 0
        r_nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'w01-coding-maze' })")
        assert r_nav["status"] == 200
        _wait_eval(page, "window.__kidsIsland.getState().currentLesson && window.__kidsIsland.getState().currentLesson.id === 'w01-coding-maze'", 8000)
        frame = page.frame_locator('iframe[data-testid="stage-iframe"]')
        first_btn = frame.locator('[data-testid^="pal-"]').first
        first_btn.wait_for(state="visible", timeout=8000)
        page.wait_for_timeout(450)
        page.evaluate("() => { window.__probe993.speaks.length = 0; window.__probe993.notifies.length = 0; }")
        first_btn.click()
        page.wait_for_timeout(550)

        # 验证日常操作已静默推给 SDK（notifyAgent=false, silent=true, 标注【操作同步·静默可不说】），且不强制触发播报
        action_pushes = page.evaluate(
            "() => window.__probe993.pushes.filter(p => p.eventType === 'user_action')"
        )
        assert len(action_pushes) >= 1, f"开启通话态日常操作未静默同步给 SDK: {page.evaluate('() => window.__probe993.pushes')}"
        last_ap = action_pushes[-1]
        assert last_ap["notifyAgent"] is False, f"日常操作同步严禁强制 notifyAgent=true 打断播报: {last_ap}"
        assert last_ap["silent"] is True
        assert "操作同步" in last_ap["summary"] and "静默可不说" in last_ap["summary"], last_ap["summary"]
        assert "请回复" not in last_ap["summary"] and "请播报" not in last_ap["summary"]
        assert last_ap["actionEvent"] and last_ap["actionEvent"]["force_speech"] is False
        assert last_ap["actionEvent"]["allow_silence"] is True

        # 极简 Push 快照仍 100% 满足 #917 预算与零黑名单字段
        snap_now = page.evaluate("() => window.__probe993.opts.getState()")
        snap_json = json.dumps(snap_now, ensure_ascii=False, separators=(",", ":"))
        assert len(snap_json) <= 200 and len(snap_json.encode("utf-8")) <= 380, f"极简 Push 超预算: {snap_json}"
        assert FORBIDDEN_PUSH_KEYS.isdisjoint(snap_now.keys()), f"极简 Push 含黑名单字段: {set(snap_now) & FORBIDDEN_PUSH_KEYS}"
        # 目标 #1134 两层架构：常规关积木点击反馈音归 Layer 1 原生直出（0 大模型转发、0 次强制唤醒通知）
        assert page.evaluate("() => window.__kidsIsland.getState().forwardedSpeechCount || 0") == 0
        assert page.evaluate("() => window.__probe993.notifies.length") == 0

        # 回首页并同步到后端，验证 /api/agent/state 完整有序反映 recent_actions
        page.click("#btn-home")
        _wait_eval(page, "window.__kidsIsland.getState().stage.kind === 'companion'", 5000)
        page.evaluate("async () => await window.__kidsIsland.bridge.syncNow('e2e_check', { force: true })")
        r_agent = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
        assert r_agent["status"] == 200
        backend_acts = r_agent["data"]["recent_actions"]
        act_names = [a["action"] for a in backend_acts]
        assert "layer_open" in act_names and "tap_option" in act_names and "go_home" in act_names, f"轨迹不完整: {backend_acts}"
        assert_layout(page, viewport["width"], viewport["height"], f"993-voice-on-{vp_tag}")
        shot(page, shots_dir, f"993-{vp_tag}-01-voice-on-silent-action-sync.png")

        # 验证环形缓冲上限（连发 24 条不同操作 -> 严格截断为 18 条并保序）
        ring_len = page.evaluate(
            """async () => {
              for (let i = 1; i <= 24; i++) {
                window.__kidsIsland.recordUserAction("tap_option", { target: "项" + i, detail: "d" + i }, { syncSdk: false, syncBackend: false });
              }
              await window.__kidsIsland.bridge.syncNow("ring_check", { force: true });
              return window.__kidsIsland.getState().bridge.recentActions.map(a => a.target);
            }"""
        )
        assert len(ring_len) == 18, f"前端 recentActions 应截断为 18 条，实际 {len(ring_len)}"
        assert ring_len[0] == "项7" and ring_len[-1] == "项24", ring_len

        # ------------------------------------------------------------------
        # 2. 兼容平台 #990 原生通道：挂载 reportUserAction 后自动切原生通道
        # ------------------------------------------------------------------
        page.evaluate(
            """() => {
              window.__probe993.enableNativeActionChannel();
              window.__kidsIsland.recordUserAction("tap_option", { target: "原生通道测试", detail: "p990" }, { immediate: true, syncBackend: false });
            }"""
        )
        _wait_eval(page, "window.__probe993.nativeActions.length >= 1", 4000)
        native_ev = page.evaluate("() => window.__probe993.nativeActions[0]")
        assert native_ev["kind"] == "user_action" and native_ev["silent"] is True and native_ev["force_speech"] is False
        assert get_state(page)["supaiSdk"]["sdkActionChannel"] == "reportUserAction"

        # ------------------------------------------------------------------
        # 3. 实玩线索：「听提示」按钮高语义求助直推（hanzi-blocks-radicals）
        # ------------------------------------------------------------------
        page.evaluate("() => window.__probe993.reset()")
        r_hanzi = page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'hanzi-blocks-radicals' })")
        assert r_hanzi["status"] == 200
        _wait_eval(page, "window.__kidsIsland.getState().currentLesson && window.__kidsIsland.getState().currentLesson.id === 'hanzi-blocks-radicals'", 8000)
        hear_btn = page.frame_locator('iframe[data-testid="stage-iframe"]').locator('button[aria-label="听提示"]').first
        hear_btn.wait_for(state="visible", timeout=8000)
        hear_btn.click()
        _wait_eval(
            page,
            "window.__probe993.notifies.some(n => n.summary && n.summary.includes('听提示求助'))",
            6000,
        )
        help_notify = page.evaluate(
            "() => window.__probe993.notifies.find(n => n.summary && n.summary.includes('听提示求助'))"
        )
        assert help_notify["notifyAgent"] is True and "建议话术" in help_notify["summary"], help_notify
        shot(page, shots_dir, f"993-{vp_tag}-02-hanzi-help-hint-pushed.png")

        # ------------------------------------------------------------------
        # 4. 隐私脱敏：打开家长锁 -> parent_private 且零算术题泄露
        # ------------------------------------------------------------------
        page.click("#btn-parent")
        _wait_eval(page, "window.__kidsIsland.getState().openLayer === 'parent-lock-layer'", 5000)
        snap_parent = page.evaluate("() => window.__probe993.opts.getState()")
        assert snap_parent.get("layer") == "parent_private"
        assert "act" not in snap_parent and "q" not in snap_parent and "btns" not in snap_parent
        assert "+" not in json.dumps(snap_parent, ensure_ascii=False)
        page.keyboard.press("Escape")
        _wait_eval(page, "window.__kidsIsland.getState().openLayer === null", 4000)

        # ------------------------------------------------------------------
        # 5. 关闭通话态（voice_active=false）：严格遵守 #972 0 外发红线 + 本地轨迹仍记录
        # ------------------------------------------------------------------
        page.click("#btn-call")
        _wait_eval(page, "window.__kidsIsland.getState().voiceCallActive === false", 5000)
        page.evaluate("() => window.__probe993.reset()")
        network_agent_posts.clear()

        page.click("#btn-lessons")
        _wait_eval(page, "window.__kidsIsland.getState().openLayer === 'lessons-layer'", 5000)
        page.keyboard.press("Escape")
        page.evaluate(
            """async () => {
              window.__kidsIsland.recordUserAction("tap_option", { target: "关麦操作轨迹" }, { immediate: true });
              await window.__kidsIsland.bridge.syncNow("off_check", { force: true });
            }"""
        )
        page.wait_for_timeout(450)
        off_counts = page.evaluate(
            "() => ({ pushes: window.__probe993.pushes.length, notifies: window.__probe993.notifies.length, native: window.__probe993.nativeActions.length })"
        )
        assert off_counts == {"pushes": 0, "notifies": 0, "native": 0}, f"关麦态发生违规外发: {off_counts}"
        assert network_agent_posts == [], f"关麦态网络层存在违规外发: {network_agent_posts}"
        r_agent_off = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
        assert any(a.get("target") == "关麦操作轨迹" for a in r_agent_off["data"]["recent_actions"])
        shot(page, shots_dir, f"993-{vp_tag}-03-voice-off-zero-outbound.png")

        # 重新开启通话 -> 自动触发 voice_call_on 同步，助手立即可见最新上下文
        page.click("#btn-call")
        _wait_eval(page, "window.__kidsIsland.getState().voiceCallActive === true", 5000)
        _wait_eval(page, "window.__probe993.nativeActions.length >= 1 || window.__probe993.pushes.length >= 1", 5000)

        assert console_errors == [], f"存在 console error: {console_errors}"
        assert page_errors == [], f"存在 pageerror: {page_errors}"
    finally:
        ctx.close()
