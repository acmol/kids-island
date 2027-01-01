"""目标 #1010 真实浏览器 Playwright E2E 回归测试：
1. 还原 2026-12-29 04:29–04:33 UTC 现场：同账号双端（手机窄屏 Tab A 关语音玩关 + 桌面 Tab B/巡检切关）严格按 client_id 隔离，绝不串台；
2. 关闭语音通话硬门禁：后端 agent 切屏 API 返回 409 target_voice_call_off，前端 SDK actions/onNavigate 全部返回 blocked:voice_call_off，玩家主动选课不受影响；
3. 局中连错 + 闲置 + 越过护眼时长上限：绝不自动换关、绝不自动降难、绝不弹出全屏 rest-screen 打断游玩；玩家主动回首页后才温和弹出护眼提示。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from urllib.parse import quote

from frontend_tests.conftest import (
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_parent_token_via_api,
    get_state,
    goto_ready,
    open_page,
    shot,
)


def wait_eval(page, expr: str, timeout_ms: int = 8000):
    page.wait_for_function(f"() => !!({expr})", timeout=timeout_ms)


def _http_post(base_url: str, path: str, owner: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "X-Supai-User": owner},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except Exception:
            data = {"raw": raw}
        return exc.code, data


def test_goal1010_dual_tab_cross_client_isolation_and_mobile_viewport(server, browser, shots_dir):
    """还原 04:29–04:33 UTC 现场：同账号双端并发，Tab B/巡检切关绝不切走手机端 Tab A 正在游玩的关卡。"""
    owner = "e2e-1010-dual-tab"
    ctx_a = browser.new_context(
        viewport={"width": 390, "height": 844},
        extra_http_headers={"X-Supai-User": owner},
    )
    ctx_b = browser.new_context(
        viewport={"width": 1280, "height": 800},
        extra_http_headers={"X-Supai-User": owner},
    )
    page_a = ctx_a.new_page()
    page_b = ctx_b.new_page()
    errors_a: list[str] = []
    errors_b: list[str] = []
    page_a.on("pageerror", lambda e: errors_a.append(str(e)))
    page_b.on("pageerror", lambda e: errors_b.append(str(e)))
    try:
        # 手机端 Tab A：显式关闭语音通话偏好（模拟属主手机关闭语音，跳过 sandbox iframe）
        page_a.add_init_script("try { if (window === window.top) localStorage.setItem('kids-island:call-enabled', '0'); } catch (e) {}")
        goto_ready(page_a, server["base_url"])
        goto_ready(page_b, server["base_url"])

        st_a0 = get_state(page_a)
        st_b0 = get_state(page_b)
        pid = st_a0["profileId"]
        cid_a = st_a0["clientId"]
        cid_b = st_b0["clientId"]
        assert pid == st_b0["profileId"]
        assert cid_a and cid_b and cid_a != cid_b

        # Tab A（手机端）玩家主动通过课程抽屉进入 island-count
        page_a.click('[data-testid="open-lessons"]')
        page_a.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=8000)
        page_a.click('[data-testid="lesson-arith-add-01"]')
        active_frame(page_a, '[data-testid="count-bond"]', timeout_ms=10000)
        wait_eval(page_a, "window.__kidsIsland.getState().currentLesson?.id === 'arith-add-01'", 8000)
        token_a_before = get_state(page_a)["stage"]["token"]

        # 确认 Tab B 此时仍在首页（未被 Tab A 的选课串台切走！）
        # negative-window: 确认 400ms 内 Tab B 绝未被串台切走
        page_b.wait_for_timeout(400)
        assert get_state(page_b)["stage"]["kind"] == "companion"

        # 模拟 #2963 巡检在 Tab B 调用 POST /api/agent/navigate 切入 w08-coding-classify（先定向 Tab B，再试一次无 client_id）
        sc1, d1 = _http_post(
            server["base_url"],
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "client_id": cid_b, "pack_id": "age-4-5", "lesson_id": "w08-coding-classify"},
        )
        assert sc1 == 200, d1
        wait_eval(page_b, "window.__kidsIsland.getState().currentLesson?.id === 'w08-coding-classify'", 8000)

        # 再模拟巡检端切回首页（注意：巡检端用自己的 agent/navigate 切回首页，而非伪造 /api/stage/navigate）
        sc2, d2 = _http_post(
            server["base_url"],
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "client_id": cid_b, "kind": "companion", "scene": "island"},
        )
        assert sc2 == 200, d2
        wait_eval(page_b, "window.__kidsIsland.getState().stage?.kind === 'companion'", 8000)

        # 再模拟巡检端调用 /api/stage/navigate（无 client_id）以及窃取 Tab A 的 client_id 伪造调用 -> 均绝不能影响 Tab A！
        _http_post(
            server["base_url"],
            "/api/stage/navigate",
            owner,
            {"profile_id": pid, "pack_id": "age-4-5", "lesson_id": "w09-coding-loop"},
        )
        sc_forged_a, d_forged_a = _http_post(
            server["base_url"],
            "/api/stage/navigate",
            owner,
            {"profile_id": pid, "client_id": cid_a, "pack_id": "age-4-5", "lesson_id": "w09-coding-loop"},
        )
        assert sc_forged_a == 409 and d_forged_a["detail"]["error"] == "remote_stage_navigate_blocked", (sc_forged_a, d_forged_a)
        # negative-window: 确认 1200ms 观察窗口内手机端 Tab A 绝不被串台或伪造切走
        page_a.wait_for_timeout(1200)

        # 核心断言：手机端 Tab A 全程丝毫不被切走，token 与当前课程完全不变！
        st_a_after = get_state(page_a)
        assert st_a_after["stage"]["kind"] == "template", st_a_after["stage"]
        assert st_a_after["currentLesson"]["id"] == "arith-add-01", st_a_after["currentLesson"]
        assert st_a_after["stage"]["token"] == token_a_before, "手机端舞台发生非预期切换"
        assert_layout(page_a, 390, 844, "#1010 手机端双端隔离游玩中")
        shot(page_a, shots_dir, "goal1010-01-mobile-tab-a-isolated.png")
        shot(page_b, shots_dir, "goal1010-02-desktop-tab-b-patrol.png")
        assert not errors_a, errors_a
        assert not errors_b, errors_b
    finally:
        ctx_a.close()
        ctx_b.close()


def test_goal1010_voice_off_blocks_remote_sse_and_sdk_stage_switches(server, browser, shots_dir):
    """关闭语音通话硬门禁：后端 409 + 前端 SDK/SSE 全部拦截，仅用户主动点选可切关。"""
    owner = "e2e-1010-voice-off"
    page = open_page(browser, server, 1280, 800, owner=owner)
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(
            """
            window.__kidsEnableSupaiSdk = true;
            window.__sdk1010 = { opts: null, voiceOn: true };
            window.SupaiSiteSDK = {
              create(opts) {
                window.__sdk1010.opts = opts;
                return {
                  clientId: "sdk-1010-tab",
                  async init() {
                    if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                    return { task_no: 1010, reused: true, needs_consent: false, voice_default_on: true, permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"] };
                  },
                  async pushState() { return { ok: true }; },
                  async startVoice() {
                    window.__sdk1010.voiceOn = true;
                    if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                    return { ok: true };
                  },
                  stopVoice() {
                    window.__sdk1010.voiceOn = false;
                    if (opts.onVoiceState) opts.onVoiceState({ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true });
                  },
                  async toggleVoice() { if (window.__sdk1010.voiceOn) { this.stopVoice(); return false; } await this.startVoice(); return true; },
                  destroy() {},
                };
              },
            };
            """
        )
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 玩家点击语音按钮关闭通话
        page.click("#btn-call")
        wait_eval(page, "window.__kidsIsland.getState().voiceCallActive === false", 5000)
        # negative-window: 等待关麦后 400ms 稳定窗口确认状态未回弹
        page.wait_for_timeout(400)

        # 玩家手动进入 island-count（用户主动操作仍 100% 正常）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=6000)
        page.click('[data-testid="lesson-arith-add-01"]')
        active_frame(page, '[data-testid="count-bond"]', timeout_ms=10000)
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === 'arith-add-01'", 8000)

        st0 = get_state(page)
        pid, cid = st0["profileId"], st0["clientId"]
        tok0 = st0["stage"]["token"]

        # 1) 后端 agent 切屏/操控 API 全部返回 409 target_voice_call_off（含 G1 interact/shell:home 与 command(stage.interact)）
        sc_nav, d_nav = _http_post(
            server["base_url"],
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "client_id": cid, "lesson_id": "w08-coding-classify"},
        )
        assert sc_nav == 409 and d_nav["detail"]["error"] == "target_voice_call_off", (sc_nav, d_nav)

        sc_int, d_int = _http_post(
            server["base_url"],
            "/api/agent/stage/interact",
            owner,
            {"profile_id": pid, "client_id": cid, "action_id": "shell:home"},
        )
        assert sc_int == 409 and d_int["detail"]["error"] == "target_voice_call_off", (sc_int, d_int)

        sc_cmd, d_cmd = _http_post(
            server["base_url"],
            "/api/agent/command",
            owner,
            {"profile_id": pid, "target_client_id": cid, "commands": [{"op": "stage.show", "kind": "companion", "scene": "island"}]},
        )
        assert sc_cmd == 409 and d_cmd["detail"]["error"] == "target_voice_call_off", (sc_cmd, d_cmd)

        sc_cmd_int, d_cmd_int = _http_post(
            server["base_url"],
            "/api/agent/command",
            owner,
            {"profile_id": pid, "target_client_id": cid, "commands": [{"op": "stage.interact", "request_id": "act-e2e-1", "action_id": "shell:home"}]},
        )
        assert sc_cmd_int == 409 and d_cmd_int["detail"]["error"] == "target_voice_call_off", (sc_cmd_int, d_cmd_int)

        sc_rmx, d_rmx = _http_post(
            server["base_url"],
            "/api/agent/remix",
            owner,
            {"profile_id": pid, "client_id": cid, "theme": "恐龙"},
        )
        assert sc_rmx == 409 and d_rmx["detail"]["error"] == "target_voice_call_off", (sc_rmx, d_rmx)

        # 2) G2 单端活跃场景：远端/巡检调用 /api/stage/navigate（无 client_id 或窃取 client_id 无密钥）绝不可绕过切走画面！
        sc_untargeted, _ = _http_post(
            server["base_url"],
            "/api/stage/navigate",
            owner,
            {"profile_id": pid, "lesson_id": "w08-coding-classify"},
        )
        assert sc_untargeted == 200
        sc_forged, d_forged = _http_post(
            server["base_url"],
            "/api/stage/navigate",
            owner,
            {"profile_id": pid, "client_id": cid, "lesson_id": "w09-coding-loop"},
        )
        assert sc_forged == 409 and d_forged["detail"]["error"] == "remote_stage_navigate_blocked", (sc_forged, d_forged)

        # 3) 前端 SDK actions / onNavigate 在关语音下全部硬拒（含 G1 click_stage_action / voice_interact / shell:home）
        sdk_res = page.evaluate(
            """async () => {
              const opts = window.__sdk1010.opts;
              const r1 = await opts.actions.navigate_stage({ lesson_id: 'w08-coding-classify' });
              const r2 = await opts.actions.open_lesson({ lesson_id: 'w08-coding-classify' });
              const r3 = await opts.actions.stage_command({ op: 'stage.show', kind: 'companion', scene: 'island' });
              const r4 = await opts.onNavigate('#lesson:w08-coding-classify');
              const r5 = await opts.actions.click_stage_action({ action_id: 'shell:home' });
              const r6 = await opts.actions.voice_interact({ label: '回首页' });
              const r7 = await opts.actions.stage_command({ op: 'stage.interact', request_id: 'sdk-int-1', action_id: 'shell:home' });
              return { r1, r2, r3, r4, r5, r6, r7 };
            }"""
        )
        for k, v in sdk_res.items():
            assert v.get("ok") is False and v.get("blocked") is True and v.get("error") == "voice_call_off", (k, v)

        # 4) G3-1 补齐：关语音态下 /api/stage/command(stage.show) 409、child.speak("下一关") 零切屏、且刷新时 restoreStageState 严禁恢复非 local_nav 远端舞台
        sc_scmd, body_scmd = _http_post(
            server["base_url"],
            "/api/stage/command",
            owner,
            {
                "profile_id": pid,
                "target_client_id": cid,
                "command": {"op": "stage.show", "kind": "companion", "scene": "island"},
            },
        )
        assert sc_scmd == 409 and body_scmd["detail"]["error"] == "target_voice_call_off", (sc_scmd, body_scmd)
        sc_cs, _ = _http_post(
            server["base_url"],
            f"/api/profiles/{pid}/events",
            owner,
            {"event": "child.speak", "transcript": "下一关", "client_id": cid, "voice_active": False},
        )
        assert sc_cs == 200

        # negative-window: 等待 800ms 确认单端无定向 /api/stage/navigate 与 child.speak 绝无任何 SSE/轮询泄漏切走当前关卡
        page.wait_for_timeout(800)
        st1 = get_state(page)
        assert st1["currentLesson"]["id"] == "arith-add-01"
        assert st1["stage"]["token"] == tok0
        assert_layout(page, 1280, 800, "#1010 关语音硬门禁拦截")
        shot(page, shots_dir, "goal1010-03-voice-off-hard-gate.png")

        # 5) G3-1 补齐：验证刷新/重开时 restoreStageState() 绝不以 localUserInitiated:true 绕过关语音门禁恢复远端写入的舞台
        def _fake_remote_stage_state(route):
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    {
                        "stage": {
                            "op": "stage.show",
                            "kind": "template",
                            "template": "classify_lab",
                            "lesson_id": "w08-coding-classify",
                            "lesson_title": "远端注入舞台",
                            "pack_id": "age-4-5",
                            "args": {"title": "劫持测试"},
                        },
                        "stage_source": "agent_nav",
                        "stage_ts": time.time(),
                        "subtitle": None,
                        "last_event_id": 999,
                        "subscribers": 1,
                    }
                ),
            )

        page.route("**/stage/state*", _fake_remote_stage_state)
        goto_ready(page, server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().blockedPassiveStageSwitches >= 1", 6000)
        st_reloaded = get_state(page)
        assert st_reloaded["stage"]["kind"] == "companion", f"关语音态 restoreStageState 严禁恢复远端非 local_nav 舞台: {st_reloaded['stage']}"
        assert not st_reloaded["currentLesson"], f"不应切入被拦截的远端课程: {st_reloaded['currentLesson']}"
        assert st_reloaded["lastBlockedStageSwitch"]["reason"] == "unverified_restore", st_reloaded["lastBlockedStageSwitch"]
        page.unroute("**/stage/state*", _fake_remote_stage_state)
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_goal1010_mid_lesson_eyecare_and_wrong_streak_never_switch_stage(server, browser, shots_dir):
    """游玩中连错/闲置/超护眼上限：绝不自动换关、绝不降难切走、绝不弹全屏遮挡；回首页后温和提示。"""
    owner = "e2e-1010-no-midgame-interrupt"
    page = open_page(browser, server, 1024, 768, owner=owner)
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]
        ptok = get_parent_token_via_api(page)
        assert api_fetch(
            page,
            "PATCH",
            f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok)}",
            {"daily_limit_minutes": 1},
        )["status"] == 200

        # 玩家进入课程游玩
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=6000)
        page.click('[data-testid="lesson-arith-add-01"]')
        active_frame(page, '[data-testid="count-bond"]', timeout_ms=10000)
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === 'arith-add-01'", 8000)
        tok0 = get_state(page)["stage"]["token"]

        # 连续 4 次答错 + 闲置信号 + 越过每日 1 分钟护眼上限
        for idx in range(1, 5):
            r_w = api_fetch(
                page,
                "POST",
                f"/api/profiles/{pid}/events",
                {"event": "stage.wrong", "lesson_id": "arith-add-01", "consecutive_wrong": idx},
            )
            assert r_w["status"] == 200
        r_idle = api_fetch(
            page,
            "POST",
            f"/api/profiles/{pid}/events",
            {"event": "stage.idle", "lesson_id": "arith-add-01", "idle_sec": 300},
        )
        assert r_idle["status"] == 200
        r_pt = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 65})
        assert r_pt["status"] == 200 and r_pt["data"]["just_reached"] is True

        wait_eval(page, "window.__kidsIsland.getState().pendingEyecareReminder === true", 8000)
        # negative-window: 确认护眼越线后 400ms 窗口内局中绝不切走或全屏遮挡
        page.wait_for_timeout(400)
        st_mid = get_state(page)
        assert st_mid["currentLesson"]["id"] == "arith-add-01"
        assert st_mid["stage"]["token"] == tok0
        assert st_mid["restOpen"] is False, "局中绝不允许弹出全屏护眼遮挡"
        assert_layout(page, 1024, 768, "#1010 局中连错与超限不中断")
        shot(page, shots_dir, "goal1010-04-midgame-uninterrupted.png")

        # 玩家主动点击返回首页后，温和弹出护眼提示
        page.click('[data-testid="btn-home"]')
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=8000)
        assert get_state(page)["restOpen"] is True
        shot(page, shots_dir, "goal1010-05-deferred-eyecare-on-home.png")
        assert not page_errors, page_errors
    finally:
        close_page(page)
