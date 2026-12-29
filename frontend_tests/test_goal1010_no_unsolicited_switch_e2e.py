"""目标 #1010 真实浏览器 Playwright E2E 回归测试：
1. 还原 2026-12-29 04:29–04:33 UTC 现场：同账号双端（手机窄屏 Tab A 关语音玩关 + 桌面 Tab B/巡检切关）严格按 client_id 隔离，绝不串台；
2. 关闭语音通话硬门禁：后端 agent 切屏 API 返回 409 target_voice_call_off，前端 SDK actions/onNavigate 全部返回 blocked:voice_call_off，玩家主动选课不受影响；
3. 局中连错 + 闲置 + 越过护眼时长上限：绝不自动换关、绝不自动降难、绝不弹出全屏 rest-screen 打断游玩；玩家主动回首页后才温和弹出护眼提示。
"""
from __future__ import annotations

import json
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
        page_a.click('[data-testid="lesson-island-count"]')
        active_frame(page_a, '[data-testid="choice-5"]', timeout_ms=10000)
        wait_eval(page_a, "window.__kidsIsland.getState().currentLesson?.id === 'island-count'", 8000)
        token_a_before = get_state(page_a)["stage"]["token"]

        # 确认 Tab B 此时仍在首页（未被 Tab A 的选课串台切走！）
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

        # 再模拟巡检端切回首页
        sc2, d2 = _http_post(
            server["base_url"],
            "/api/stage/navigate",
            owner,
            {"profile_id": pid, "client_id": cid_b, "scene": "island"},
        )
        assert sc2 == 200, d2
        wait_eval(page_b, "window.__kidsIsland.getState().stage?.kind === 'companion'", 8000)

        # 再模拟巡检端未传 client_id 调用 /api/agent/navigate（多端并存时后端仍定向非静音活跃端或拦截，绝不广播给 Tab A）
        _http_post(
            server["base_url"],
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "pack_id": "age-4-5", "lesson_id": "w09-coding-loop"},
        )
        page_a.wait_for_timeout(1200)

        # 核心断言：手机端 Tab A 全程丝毫不被切走，token 与当前课程完全不变！
        st_a_after = get_state(page_a)
        assert st_a_after["stage"]["kind"] == "template", st_a_after["stage"]
        assert st_a_after["currentLesson"]["id"] == "island-count", st_a_after["currentLesson"]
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
        page.wait_for_timeout(400)

        # 玩家手动进入 island-count（用户主动操作仍 100% 正常）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=6000)
        page.click('[data-testid="lesson-island-count"]')
        active_frame(page, '[data-testid="choice-5"]', timeout_ms=10000)
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === 'island-count'", 8000)

        st0 = get_state(page)
        pid, cid = st0["profileId"], st0["clientId"]
        tok0 = st0["stage"]["token"]

        # 1) 后端 agent 切屏 API 全部返回 409 target_voice_call_off
        sc_nav, d_nav = _http_post(
            server["base_url"],
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "client_id": cid, "lesson_id": "w08-coding-classify"},
        )
        assert sc_nav == 409 and d_nav["detail"]["error"] == "target_voice_call_off", (sc_nav, d_nav)

        sc_cmd, d_cmd = _http_post(
            server["base_url"],
            "/api/agent/command",
            owner,
            {"profile_id": pid, "client_id": cid, "commands": [{"op": "stage.show", "kind": "companion", "scene": "island"}]},
        )
        assert sc_cmd == 409 and d_cmd["detail"]["error"] == "target_voice_call_off", (sc_cmd, d_cmd)

        sc_rmx, d_rmx = _http_post(
            server["base_url"],
            "/api/agent/remix",
            owner,
            {"profile_id": pid, "client_id": cid, "theme": "恐龙"},
        )
        assert sc_rmx == 409 and d_rmx["detail"]["error"] == "target_voice_call_off", (sc_rmx, d_rmx)

        # 2) 前端 SDK actions / onNavigate 在关语音下全部硬拒
        sdk_res = page.evaluate(
            """async () => {
              const opts = window.__sdk1010.opts;
              const r1 = await opts.actions.navigate_stage({ lesson_id: 'w08-coding-classify' });
              const r2 = await opts.actions.open_lesson({ lesson_id: 'w08-coding-classify' });
              const r3 = await opts.actions.stage_command({ op: 'stage.show', kind: 'companion', scene: 'island' });
              const r4 = await opts.onNavigate('#lesson:w08-coding-classify');
              return { r1, r2, r3, r4 };
            }"""
        )
        for k, v in sdk_res.items():
            assert v.get("ok") is False and v.get("blocked") is True and v.get("error") == "voice_call_off", (k, v)

        # 断言舞台丝毫未变
        st1 = get_state(page)
        assert st1["currentLesson"]["id"] == "island-count"
        assert st1["stage"]["token"] == tok0
        assert_layout(page, 1280, 800, "#1010 关语音硬门禁拦截")
        shot(page, shots_dir, "goal1010-03-voice-off-hard-gate.png")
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
        page.click('[data-testid="lesson-island-count"]')
        active_frame(page, '[data-testid="choice-5"]', timeout_ms=10000)
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === 'island-count'", 8000)
        tok0 = get_state(page)["stage"]["token"]

        # 连续 4 次答错 + 闲置信号 + 越过每日 1 分钟护眼上限
        for idx in range(1, 5):
            r_w = api_fetch(
                page,
                "POST",
                f"/api/profiles/{pid}/events",
                {"event": "stage.wrong", "lesson_id": "island-count", "consecutive_wrong": idx},
            )
            assert r_w["status"] == 200
        r_idle = api_fetch(
            page,
            "POST",
            f"/api/profiles/{pid}/events",
            {"event": "stage.idle", "lesson_id": "island-count", "idle_sec": 300},
        )
        assert r_idle["status"] == 200
        r_pt = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 65})
        assert r_pt["status"] == 200 and r_pt["data"]["just_reached"] is True

        wait_eval(page, "window.__kidsIsland.getState().pendingEyecareReminder === true", 8000)
        page.wait_for_timeout(400)
        st_mid = get_state(page)
        assert st_mid["currentLesson"]["id"] == "island-count"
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
