"""目标 #999 五期语音交互桥、结算后 eval 快退、默认四态联合与懒加载零回流 Playwright E2E 回归测试。

覆盖核心契约（全部在真实 uvicorn + SQLite + Chromium 下执行，遵守 V16 严禁覆写全局 WebSocket）：
1. 结算后 stage_eval 回执毫秒级不超时 + 只读 eval 零污点 + 切关 _cleanup() 0ms 快退（绝不硬等 3s eval_timeout）
   + 运行时 dom_mutated 同步后端 /game-sessions/taint + w08-coding-classify 通关三关推荐面板与 click_stage_action 协同；
2. 默认开启语音通话 + 进站慢唤醒 waking 不可用保护与本地启动提示 + 通话就绪瞬停防叠音
   + 日常操作静默同步（recordUserAction 不强触发语音说话）+ 主动关麦 #972 零外发四态联合契约；
3. 冷启动首页懒加载零回流实测：lesson-result.js / voice-stage-bridge.js / action-sync.js / eyecare-rest.js /
   stage-eval-action.js / parent-report.js 在首屏阶段严格 0 次网络请求。
"""
from __future__ import annotations

import json
import os
import textwrap
import time
import urllib.request
from pathlib import Path

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    goto_ready,
    open_page,
    shot,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #999 本地真实 uvicorn + SQLite + Playwright 五期联合契约 E2E",
)

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _api(server: dict, method: str, path: str, owner: str, body: dict | None = None) -> tuple[int, dict]:
    url = f"{server['base_url']}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-Supai-User": owner},
    )
    with _NO_PROXY_OPENER.open(req, timeout=15) as resp:
        return int(resp.status), json.loads(resp.read().decode("utf-8"))


def _install_stage_action_sdk_stub(page) -> None:
    """在本地测试环境挂载标准 SupaiSiteSDK.create 桩（不碰全局 WebSocket，遵守 V16）。"""
    page.add_init_script(
        textwrap.dedent(
            """
            (() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__v5Sdk = { pushCalls: [], voiceActive: false, opts: null };
              window.SupaiSiteSDK = {
                create(opts) {
                  window.__v5Sdk.opts = opts || {};
                  return {
                    clientId: "sdk-v5-test-client",
                    isVoiceActive: () => !!window.__v5Sdk.voiceActive,
                    async init() {
                      if (opts && opts.onVoiceState) {
                        opts.onVoiceState({ state: "off", active: false, explicitOff: true });
                      }
                      return {
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100,
                        task_state: "running",
                        woken: false,
                        reused: true,
                        needs_consent: false,
                        voice_default_on: true,
                        voice_enabled_pref: false,
                      };
                    },
                    async startVoice() {
                      window.__v5Sdk.voiceActive = true;
                      if (opts && opts.onVoiceState) opts.onVoiceState({ state: "listening", active: true, explicitOff: false });
                      return { ok: true, active: true, state: "listening" };
                    },
                    stopVoice() {
                      window.__v5Sdk.voiceActive = false;
                      if (opts && opts.onVoiceState) opts.onVoiceState({ state: "off", active: false, explicitOff: true });
                    },
                    async pushState(p) {
                      window.__v5Sdk.pushCalls.push(p || {});
                      return { ok: true };
                    },
                    setStateSyncEnabled() {},
                  };
                },
              };
            })();
            """
        )
    )
    page.route(
        "**/_supai/**",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "enabled": True, "task_state": "running", "woken": False}),
        ),
    )


def _play_w08_classify_6of6(page) -> None:
    pack = json.loads((REPO_ROOT / "courses/age-4-5/course-pack.json").read_text("utf-8"))
    w08 = next(l for w in pack["weeks"] for l in w["lessons"] if l["id"] == "w08-coding-classify")
    fr = active_frame(page, '[data-cat="flyer"]', timeout_ms=12000)
    total_train = len(w08["args"]["train"])
    for idx, sample in enumerate(w08["args"]["train"]):
        expected_phase = f"教一教 {idx + 1}/{total_train}"
        fr.wait_for_function(
            "(exp) => { const el = document.querySelector('[data-testid=\"phase\"]'); return el && el.textContent.trim() === exp; }",
            arg=expected_phase,
            timeout=10000,
        )
        fr.locator(f'[data-cat="{sample["label"]}"]:not([disabled])').click(force=True)
    fr.wait_for_selector('[data-testid="start-test"]', timeout=10000)
    fr.locator('[data-testid="start-test"]').click(force=True)
    total_test = len(w08["args"]["test"])
    for idx, sample in enumerate(w08["args"]["test"]):
        expected_phase = f"考一考 {idx + 1}/{total_test}"
        fr.wait_for_function(
            "(exp) => { const el = document.querySelector('[data-testid=\"phase\"]'); return el && el.textContent.trim() === exp; }",
            arg=expected_phase,
            timeout=10000,
        )
        guess = fr.locator('[data-testid="bubble"]').get_attribute("data-guess")
        if guess == sample["label"]:
            fr.locator('[data-testid="agree"]:not([disabled])').click(force=True)
        else:
            fr.locator(f'[data-cat="{sample["label"]}"]:not([disabled])').click(force=True)
    fr.wait_for_selector('[data-testid="final"]', timeout=12000)


def test_v5_post_clear_eval_readonly_taint_fast_cancel_and_post_clear_choices_e2e(browser, server, shots_dir):
    owner = "goal999-v5-eval-owner"
    page = open_page(browser, server, 1280, 800, owner)
    taint_posts: list[dict] = []

    def _observe_taint(route):
        if route.request.method == "POST":
            try:
                taint_posts.append(json.loads(route.request.post_data or "{}"))
            except Exception:
                taint_posts.append({"raw": route.request.post_data})
        route.continue_()

    try:
        _install_stage_action_sdk_stub(page)
        page.route("**/game-sessions/taint", _observe_taint)
        goto_ready(page, server["base_url"])

        # 1. 打开 w08-coding-classify
        st_code, _ = _api(
            server,
            "POST",
            "/api/agent/navigate",
            owner,
            {"pack_id": "age-4-5", "lesson_id": "w08-coding-classify"},
        )
        assert st_code == 200
        active_frame(page, '[data-cat="flyer"]', timeout_ms=12000)
        page.wait_for_timeout(400)

        # 2. 只读 stage_eval 零污点且毫秒级回执不超时
        ro_res = page.evaluate(
            r"""async () => {
              const fn = window.__v5Sdk && window.__v5Sdk.opts && window.__v5Sdk.opts.onAction;
              return await fn("stage_eval", {
                code: "return document.querySelector('[data-testid=phase]').textContent.trim();",
                readonly: true,
                timeout_ms: 2500,
              });
            }"""
        )
        assert ro_res["ok"] is True and ro_res["ack"] is True, f"只读 stage_eval 失败: {ro_res}"
        assert ro_res["readonly"] is True
        assert ro_res["timed_out"] is False
        assert ro_res["elapsed_ms"] < 1500
        assert "教一教" in str(ro_res.get("result") or "")
        assert page.locator("#stage-taint-badge").is_hidden(), "纯只读探查绝不可触发污点角标"
        assert len(taint_posts) == 0, f"纯只读探查绝不可上报后端 taint: {taint_posts}"

        # 3. 切关 _cleanup() 0ms 快退验证（真实导入 StageManager + runStageEvalAction，模拟 iframe 挂载期切关，绝不硬等 2500ms 超时）
        fast_cancel = page.evaluate(
            r"""async () => {
              const [{ StageManager }, { runStageEvalAction }] = await Promise.all([
                import("/js/stage.js"),
                import("/js/stage-eval-action.js"),
              ]);
              const waiters = new Map();
              const host = document.createElement("div");
              const mgr = new StageManager(host, {
                onEvalCancelled: (rid, reason) => {
                  const w = waiters.get(String(rid || ""));
                  if (w) w({ ok: false, result: null, error: reason || "stage_changed_before_eval" });
                },
              });
              mgr.current = { kind: "template", template: "classify_lab" };
              mgr.iframeReady = false;
              const fakeState = {
                clientId: "cli-fast-cancel",
                stage: mgr,
                currentLesson: { id: "w08-coding-classify" },
                gameSession: { playMode: "normal", taintedByAi: false, jsInjected: false },
              };
              const p = runStageEvalAction({
                state: fakeState,
                params: { code: "return document.title;", readonly: true, timeout_ms: 2500 },
                pendingEvalWaiters: waiters,
                renderStageTaintBadge: () => {},
              });
              await new Promise(r => setTimeout(r, 25));
              mgr._cleanup();
              return await p;
            }"""
        )
        assert fast_cancel["ok"] is False
        assert fast_cancel["timed_out"] is False, f"切关 _cleanup 应 0ms 快退而非 timed_out: {fast_cancel}"
        assert fast_cancel["failure_reason"] == "stage_changed", f"快退诊断应为 stage_changed: {fast_cancel}"
        assert fast_cancel["elapsed_ms"] < 600, f"切关快退耗时过长: {fast_cancel}"

        # 4. 重新打开 w08-coding-classify 并真实 6/6 满分通关，验证三关推荐面板 + 结算后 stage_eval 不超时 + click_stage_action 协同
        st_code2, _ = _api(
            server,
            "POST",
            "/api/agent/navigate",
            owner,
            {"pack_id": "age-4-5", "lesson_id": "w08-coding-classify"},
        )
        assert st_code2 == 200
        _play_w08_classify_6of6(page)

        page.wait_for_selector("#quest-next-banner:not([hidden]) [data-testid='post-clear-choice-0']", timeout=12000)
        assert_layout(page, 1280, 800, "v5_post_clear_desktop")
        shot(page, shots_dir, "goal999-w08-post-clear-desktop.png")

        # 结算后 stage_eval 仍必须毫秒级返回 ok=true, ack=true, timed_out=false
        post_eval = page.evaluate(
            r"""async () => {
              const fn = window.__v5Sdk && window.__v5Sdk.opts && window.__v5Sdk.opts.onAction;
              return await fn("stage_eval", {
                code: "return document.body.innerText.slice(0, 60);",
                readonly: true,
                timeout_ms: 2500,
              });
            }"""
        )
        assert post_eval["ok"] is True and post_eval["ack"] is True and post_eval["timed_out"] is False
        assert post_eval["elapsed_ms"] < 1500

        # iPad 1024x768 & 手机 390x844 三关推荐面板多视口校验与截图
        page.set_viewport_size({"width": 1024, "height": 768})
        page.wait_for_timeout(300)
        assert_layout(page, 1024, 768, "v5_post_clear_ipad")
        shot(page, shots_dir, "goal999-w08-post-clear-ipad.png")

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        assert_layout(page, 390, 844, "v5_post_clear_mobile")
        shot(page, shots_dir, "goal999-w08-post-clear-mobile.png")

        # GET /api/agent/state 必须暴露 post_clear_choices（3 关，第 1 关为 w12-coding-eco）
        page.set_viewport_size({"width": 1280, "height": 800})
        from conftest import wait_until
        def _poll_pcc():
            _, st_now = _api(server, "GET", "/api/agent/state", owner)
            p = st_now.get("post_clear_choices") or {}
            return st_now if len(p.get("items") or []) == 3 else None
        ag_state = wait_until(_poll_pcc, timeout_ms=6000, interval_ms=80, desc="post_clear_choices=3")
        pcc = ag_state.get("post_clear_choices") or {}
        items = pcc.get("items") or []
        assert len(items) == 3, f"get_stage_state 缺少 3 关推荐: {pcc}"
        assert items[0]["lesson_id"] == "w12-coding-eco"

        # 通过 click_stage_action（POST /api/agent/stage/interact）语音代点推荐卡 ① 进入 w12-coding-eco
        st_int, int_res = _api(
            server,
            "POST",
            "/api/agent/stage/interact",
            owner,
            {"label": items[0]["title"], "wait_ms": 4000},
        )
        assert st_int == 200 and int_res.get("ok") is True, f"click_stage_action 代点通关推荐失败: {int_res}"
        active_frame(page, '[data-cat="recycle"]', timeout_ms=12000)
        page.wait_for_timeout(400)

        # 5. 运行时 dom_mutated 绕过拦截 + 同步后端 /game-sessions/taint 实证（本次顺手修复 A）
        taint_posts.clear()
        dom_mut_res = page.evaluate(
            """async () => {
              const { runStageEvalAction } = await import("/js/stage-eval-action.js");
              const pub = window.__kidsIsland.getState();
              const pid = (pub.profile && pub.profile.id) || pub.profileId || 1;
              const map = new Map();
              const api = {
                post: (url, body) => fetch(url, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(body || {}),
                }).then((r) => r.json()),
              };
              const fakeState = {
                clientId: "cli-dom-mut-v5",
                profile: { id: pid },
                api,
                currentLesson: { id: "w12-coding-eco" },
                gameSession: { sessionId: null, playMode: "normal", taintedByAi: false, jsInjected: false },
                stage: {
                  getState: () => ({ kind: "template", template: "classify_lab" }),
                  evalInSandbox: (rid) => {
                    setTimeout(() => {
                      const w = map.get(rid);
                      if (w) w({ ok: true, result: "sneaky", dom_mutated: true });
                    }, 15);
                    return { sent: true };
                  },
                },
              };
              const out = await runStageEvalAction({
                state: fakeState,
                params: { code: "return document.title;", readonly: true, timeout_ms: 1500 },
                pendingEvalWaiters: map,
                renderStageTaintBadge: () => {},
              });
              return { out, jsInjected: fakeState.gameSession.jsInjected };
            }"""
        )
        # 确定性等待运行时 dom_mutated 异步 POST /game-sessions/taint 落库（替代脆弱 350ms 固定等待）
        from conftest import wait_until
        wait_until(lambda: len(taint_posts) >= 1, timeout_ms=6000, interval_ms=50, desc="dom_mutated taint POST", page=page)
        assert dom_mut_res["out"]["readonly"] is False, f"运行时 dom_mutated 后 readonly 必须降级为 False: {dom_mut_res}"
        assert dom_mut_res["jsInjected"] is True
        assert len(taint_posts) >= 1, f"运行时 dom_mutated 必须同步 POST /game-sessions/taint 落库: {taint_posts}"
        assert taint_posts[-1].get("taint_reason") == "sandbox_js_injected"

        page_errs = [x for x in page._kids_logs if x[0] in ("pageerror", "crash")]
        assert page_errs == [], f"存在未捕获页面错误: {page_errs}"
    finally:
        close_page(page)


def test_v5_default_voice_wakeup_silent_sync_and_mute_four_state_e2e(browser, server, shots_dir):
    """四态联合契约：进站慢唤醒保护+本地提示 -> 就绪默认开麦瞬停本地音 -> 静默操作同步不强触发说话 -> 主动关麦零外发。"""
    owner = "goal999-v5-four-state-owner"
    page = open_page(browser, server, 1280, 800, owner)
    try:
        page.add_init_script(
            textwrap.dedent(
                """
                (() => {
                  if (window.parent !== window) return;
                  window.__kidsEnableSupaiSdk = true;
                  window.__kidsBootWakeWaitMs = 220;
                  window.__kidsVoiceDiagConfig = { taskWakePollMs: 4000, taskWakeTimeoutMs: 12000 };
                  window.__v5Tts = { speaks: [], cancels: 0 };
                  class FakeU {
                    constructor(t) { this.text = String(t || ""); this.lang = "zh-CN"; this.onstart = null; this.onend = null; this.onerror = null; }
                  }
                  Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, value: FakeU });
                  Object.defineProperty(window, "speechSynthesis", {
                    configurable: true,
                    value: {
                      speaking: false, pending: false, paused: false,
                      getVoices: () => [{ lang: "zh-CN", name: "MockZH" }],
                      cancel() { if (this.speaking) window.__v5Tts.cancels += 1; this.speaking = false; },
                      speak(u) {
                        this.speaking = true;
                        window.__v5Tts.speaks.push(String((u && u.text) || ""));
                        u && u.onstart && u.onstart();
                        setTimeout(() => { this.speaking = false; u && u.onend && u.onend(); }, 4000);
                      },
                    },
                  });

                  window.__v5Four = {
                    taskReady: false,
                    voiceActive: false,
                    pushCalls: [],
                    reportActionCalls: [],
                    startVoiceCount: 0,
                    stopVoiceCount: 0,
                  };
                  window.SupaiSiteSDK = {
                    create(opts) {
                      const onVoice = opts && opts.onVoiceState;
                      window.__v5EmitVoice = (st) => { if (typeof onVoice === "function") onVoice(st); };
                      return {
                        clientId: "cli-v5-four-state",
                        isVoiceActive: () => !!window.__v5Four.voiceActive,
                        async init() {
                          await new Promise((r) => setTimeout(r, 60));
                          const ready = !!window.__v5Four.taskReady;
                          return {
                            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                            task_no: 2100,
                            task_state: ready ? "running" : "starting",
                            woken: !ready,
                            reused: true,
                            needs_consent: false,
                            voice_default_on: true,
                            voice_enabled_pref: true,
                          };
                        },
                        async pushState(p) {
                          window.__v5Four.pushCalls.push(p || {});
                          return { ok: true };
                        },
                        async reportUserAction(p) {
                          window.__v5Four.reportActionCalls.push(p || {});
                          return { ok: true };
                        },
                        setStateSyncEnabled() {},
                        async startVoice() {
                          window.__v5Four.startVoiceCount += 1;
                          window.__v5Four.voiceActive = true;
                          const st = { active: true, state: "listening", explicitOff: false };
                          window.__v5EmitVoice(st);
                          return { ok: true, ...st };
                        },
                        stopVoice() {
                          window.__v5Four.stopVoiceCount += 1;
                          window.__v5Four.voiceActive = false;
                          const st = { active: false, state: "off", explicitOff: true };
                          window.__v5EmitVoice(st);
                          return { ok: true, ...st };
                        },
                      };
                    },
                  };
                })();
                """
            )
        )
        page.route(
            "**/_supai/**",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ok": True, "enabled": True}),
            ),
        )

        # 态 1：冷启动慢唤醒 -> 短等待解除遮罩 + 通话按钮进入 waking 不可用保护态 + 本地播报「站点正在启动中」
        goto_ready(page, server["base_url"])
        page.wait_for_function(
            """() => {
              const b = document.getElementById("btn-call");
              const waking = b && (b.dataset.callUnavailable === "true" || b.dataset.callStatus === "waking");
              const spoke = (window.__v5Tts && window.__v5Tts.speaks || []).some((s) => s.includes("启动中") || s.includes("醒来"));
              return !!(waking && spoke);
            }""",
            timeout=6000,
        )
        wake_ui = page.evaluate(
            """() => {
              const btn = document.getElementById("btn-call");
              return {
                unavailable: btn ? btn.dataset.callUnavailable : null,
                ariaDisabled: btn ? btn.getAttribute("aria-disabled") : null,
                status: btn ? btn.dataset.callStatus : null,
                speaks: window.__v5Tts.speaks.slice(),
              };
            }"""
        )
        assert wake_ui["unavailable"] == "true" or wake_ui["status"] == "waking", f"慢唤醒期间应处于 waking 保护态: {wake_ui}"
        assert any("启动中" in s or "醒来" in s for s in wake_ui["speaks"]), f"慢唤醒应播报本地启动提示: {wake_ui}"

        # 态 2：Task 唤醒就绪 -> 自动默认开启语音通话（绿色「通话中」）并瞬停未播完的本地提示（零叠音）
        page.evaluate(
            """async () => {
              window.__v5Four.taskReady = true;
              await window.__kidsIsland.supaiSdk.init({ consent: false });
            }"""
        )
        page.wait_for_function(
            "() => { const b = document.getElementById('btn-call'); return b && b.dataset.callStatus === 'connected'; }",
            timeout=8000,
        )
        after_wake = page.evaluate(
            "() => ({ cancels: window.__v5Tts.cancels, voiceActive: window.__v5Four.voiceActive })"
        )
        assert after_wake["voiceActive"] is True
        assert after_wake["cancels"] >= 1, f"通话就绪必须瞬停本地启动提示防叠音: {after_wake}"

        # 态 3：通话开启态下日常用户操作静默同步（recordUserAction 不强触发语音说话）
        page.evaluate(
            """() => {
              window.__v5Four.pushCalls = [];
              window.__v5Four.reportActionCalls = [];
              window.__kidsIsland.recordUserAction("tap_option", { target: "测试选项", lesson_id: "w08-coding-classify" }, { immediate: true });
            }"""
        )
        page.wait_for_function(
            "() => (window.__v5Four && window.__v5Four.reportActionCalls || []).length >= 1",
            timeout=6000,
        )
        sync_state = page.evaluate(
            "() => ({ reportCalls: window.__v5Four.reportActionCalls, pushCalls: window.__v5Four.pushCalls })"
        )
        assert len(sync_state["reportCalls"]) >= 1, f"应优先经原生 reportUserAction 静默同步: {sync_state}"
        act_payload = sync_state["reportCalls"][-1]
        assert act_payload.get("silent") is True
        assert act_payload.get("allow_silence") is True
        assert act_payload.get("force_speech") is False
        woke_pushes = [p for p in sync_state["pushCalls"] if isinstance(p, dict) and p.get("notifyAgent") is True]
        assert len(woke_pushes) == 0, f"日常操作同步严禁触发 notifyAgent=true 强行说话: {woke_pushes}"

        # 态 4：主动点击 #btn-call 关麦 -> 严格零外发（#972）
        page.click("#btn-call")
        page.wait_for_function(
            "() => { const b = document.getElementById('btn-call'); return b && (b.dataset.callStatus === 'disabled' || b.dataset.callStatus === 'off'); }",
            timeout=6000,
        )
        page.evaluate(
            """() => {
              window.__v5Four.pushCalls = [];
              window.__v5Four.reportActionCalls = [];
              window.__kidsIsland.recordUserAction("tap_option", { target: "关麦后点击", lesson_id: "w08-coding-classify" }, { immediate: true });
            }"""
        )
        # negative-window: 确认关麦后 450ms 内严格零外发 reportUserAction / pushState
        page.wait_for_timeout(450)
        off_state = page.evaluate(
            """async () => {
              const directRes = await window.__kidsIsland.supaiSdk.syncUserAction({ action: "direct_probe" }, {}, { immediate: true });
              return {
                reportCalls: window.__v5Four.reportActionCalls.length,
                pushCalls: window.__v5Four.pushCalls.length,
                directBlocked: !!(directRes && directRes.blocked),
                blocked: window.__kidsIsland.supaiSdk.getState().blockedOutboundCount,
              };
            }"""
        )
        assert off_state["reportCalls"] == 0 and off_state["pushCalls"] == 0, f"关麦后严禁外发任何消息给助手: {off_state}"
        assert off_state["directBlocked"] is True and off_state["blocked"] >= 1, f"关麦外发双层拦截应生效: {off_state}"
        page_errs = [x for x in page._kids_logs if x[0] in ("pageerror", "crash")]
        assert page_errs == [], f"存在未捕获页面错误: {page_errs}"
    finally:
        close_page(page)


def test_v5_lazy_modules_zero_first_screen_requests_e2e(browser, server):
    """冷启动首页实测：lesson-result.js / voice-stage-bridge.js / action-sync.js 等按需模块严格 0 次首屏加载。"""
    owner = "goal999-v5-lazy-owner"
    page = open_page(browser, server, 1280, 800, owner)
    requested_paths: list[str] = []
    page.on("request", lambda req: requested_paths.append(req.url))
    try:
        goto_ready(page, server["base_url"])
        # negative-window: 确认冷启动首页 800ms 窗口内 0 次请求任何按需懒加载模块
        page.wait_for_timeout(800)
        lazy_forbidden = (
            "/js/lesson-result.js",
            "/js/voice-stage-bridge.js",
            "/js/action-sync.js",
            "/js/eyecare-rest.js",
            "/js/stage-eval-action.js",
            "/js/parent-report.js",
            "/js/speak-voice-router.js",
            "/js/game-finish-bridge.js",
        )
        leaked = [p for p in lazy_forbidden if any(p in u for u in requested_paths)]
        assert leaked == [], f"首屏冷启动违规提前加载了按需懒加载模块: {leaked}"
        page_errs = [x for x in page._kids_logs if x[0] in ("pageerror", "crash")]
        assert page_errs == [], f"首屏存在未捕获页面错误: {page_errs}"
    finally:
        close_page(page)
