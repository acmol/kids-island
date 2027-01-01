"""目标 #1142 Playwright 端到端回归测试（真实 uvicorn + SQLite + Chromium）：
1. 完整复现 2027-01-01 09:48~10:01 生产事故：
   - 档案 1 关通话 → 进家长区新建并切换到档案 2 → 重开语音通话 → 家长区打开态返回 409 target_parent_private_open →
   - 关闭家长区 → 不传 profile_id 调用 /api/agent/navigate(w09-math-add) 返回 200 且浏览器页面真实进入 w09-math-add；
2. 选课抽屉 lessons-layer 打开时，调用 /api/agent/navigate(hanzi-blocks-huiyi) 返回 200，前端自动收起选课抽屉并稳定进入 hanzi-blocks-huiyi；
3. 并发在途测试：前序 voice_call_off 的 bridge/sync 仍在网络飞行中（_syncInFlight=true）时点击重开语音，
   StateBridgeClient 不静默丢弃，在途结束后自动补发最新 voice_active=true & voice_explicit_off=false，切课立即 200；
4. 安全红线（#1010）：用户真正关闭语音通话未重开时，/api/agent/navigate 仍严格返回 409 target_voice_call_off 且页面不切屏。
"""
from __future__ import annotations

import re

from frontend_tests.conftest import (
    api_fetch,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
    wait_eval,
)


def _solve_and_open_parent_settings(page):
    page.click('[data-testid="open-parent"]')
    page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])', timeout=8000)
    wait_eval(
        page,
        "() => { const el = document.querySelector('#parent-question'); return el && /[+\\-×*]/.test(el.textContent || ''); }",
        timeout_ms=8000,
    )
    q = page.locator("#parent-question").inner_text()
    m = re.search(r"(\d+)\s*([+\-×x*])\s*(\d+)", q)
    assert m, f"无法解析家长算术题: {q}"
    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
    ans = a + b if op == "+" else (a - b if op == "-" else a * b)
    page.fill('[data-testid="parent-answer"]', str(ans))
    page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])', timeout=10000)
    page.wait_for_selector('[data-testid="parent-tab-settings"]', timeout=10000)
    page.click('[data-testid="parent-tab-settings"]')
    page.wait_for_selector('[data-testid="parent-profiles-card"]:visible', timeout=10000)


def _install_mock_voice_sdk(page):
    page.add_init_script(
        """(() => {
        if (window.parent !== window) return;
        window.__kidsEnableSupaiSdk = true;
        window.SupaiSiteSDK = {
          create(opts) {
            let active = false;
            return {
              clientId: "sdk-e2e-1142",
              async init() {
                return {
                  permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  task_no: 3194,
                  task_state: "idle",
                  needs_consent: false,
                  voice_default_on: true,
                  task_ready: true,
                };
              },
              isVoiceActive() { return active; },
              async startVoice() {
                active = true;
                if (opts && opts.onVoiceState) opts.onVoiceState({ state: "listening", active: true, explicitOff: false });
                return { ok: true, state: "listening", active: true };
              },
              stopVoice() {
                active = false;
                if (opts && opts.onVoiceState) opts.onVoiceState({ state: "off", active: false, explicitOff: true });
              },
              setStateSyncEnabled() {},
              async pushState() { return { ok: true }; },
              destroy() {},
            };
          },
        };
      })();"""
    )


def test_goal1142_voice_toggle_profile_switch_and_lessons_drawer_navigate_e2e(browser, server, shots_dir):
    owner = "e2e-goal1142-main"
    page = open_page(browser, server, 390, 844, owner)
    _install_mock_voice_sdk(page)
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland.getState().voiceCallActive === true", timeout_ms=10000)
        p1_id = get_state(page)["profileId"]

        # 1) 在档案 1 上点击顶部「波波语音通话开关」关闭通话 -> 后端严格 409 target_voice_call_off
        page.click("#btn-call")
        wait_eval(page, "() => window.__kidsIsland.getState().voiceCallActive === false", timeout_ms=8000)
        wait_eval(
            page,
            """async () => {
                const r = await fetch('/api/agent/state', { credentials: 'same-origin' });
                const j = await r.json();
                return j.clients && j.clients[0] && j.clients[0].voice_explicit_off === true;
            }""",
            timeout_ms=8000,
        )
        blocked = api_fetch(page, "POST", "/api/agent/navigate", body={"lesson_id": "w09-math-add"})
        assert blocked["status"] == 409, f"真正关语音时应严格 409: {blocked}"
        assert blocked["data"]["detail"]["error"] == "target_voice_call_off"
        assert get_state(page)["stage"]["kind"] == "companion"

        # 2) 打开家长看板，新建并切换新档案「七喜」，此时仍停留在家长区
        _solve_and_open_parent_settings(page)
        page.fill('[data-testid="profile-create-input"]', "七喜")
        page.click('[data-testid="profile-create-btn"]')
        wait_eval(
            page,
            "() => document.querySelectorAll('[data-testid^=\"profile-row-\"]').length === 2",
            timeout_ms=8000,
        )
        profs = api_fetch(page, "GET", "/api/profiles")["data"]
        p2_id = [p for p in profs if p["id"] != p1_id][0]["id"]
        page.click(f'[data-testid="profile-switch-{p2_id}"]')
        wait_eval(page, f"() => window.__kidsIsland.getState().profileId === {p2_id}", timeout_ms=10000)
        assert p2_id != p1_id

        # 3) 停留在家长区时重开语音通话（验证 parent_private 不阻塞 voice_call_on 上报，且后端自动命中新档案 p2）
        page.evaluate("() => window.__kidsSupaiSdk.setVoiceEnabled(true)")
        wait_eval(page, "() => window.__kidsIsland.getState().voiceCallActive === true", timeout_ms=8000)
        wait_eval(
            page,
            f"""async () => {{
                const r = await fetch('/api/agent/state', {{ credentials: 'same-origin' }});
                const j = await r.json();
                return j.profile && j.profile.id === {p2_id}
                  && j.clients && j.clients[0]
                  && j.clients[0].voice_explicit_off === false
                  && j.clients[0].voice_active === true;
            }}""",
            timeout_ms=8000,
        )
        # 此时停在家长区，调用 navigate_stage 应返回清晰 409 target_parent_private_open（而非误报 target_voice_call_off）
        priv_nav = api_fetch(page, "POST", "/api/agent/navigate", body={"lesson_id": "w09-math-add"})
        assert priv_nav["status"] == 409, f"家长区打开时应返回 409 target_parent_private_open: {priv_nav}"
        assert priv_nav["data"]["detail"]["error"] == "target_parent_private_open"

        # 4) 关闭家长区 -> 立即调用 navigate_stage(w09-math-add)（不传 profile_id）必须 200 且页面切到 w09-math-add
        page.click('#parent-layer button[data-close="parent-layer"]')
        wait_eval(page, "() => !window.__kidsIsland.getState().openLayer", timeout_ms=8000)
        wait_eval(
            page,
            """async () => {
                const r = await fetch('/api/agent/state', { credentials: 'same-origin' });
                const j = await r.json();
                return j.stage_context && j.stage_context.open_layer !== 'parent_private';
            }""",
            timeout_ms=8000,
        )
        nav_add = api_fetch(page, "POST", "/api/agent/navigate", body={"lesson_id": "w09-math-add"})
        assert nav_add["status"] == 200, f"关家长区重开语音后切课失败: {nav_add}"
        assert nav_add["data"]["profile_id"] == p2_id
        wait_eval(
            page,
            "() => { const s = window.__kidsIsland.getState(); return s.currentLesson && s.currentLesson.id === 'w09-math-add' && s.stage && s.stage.kind === 'template'; }",
            timeout_ms=10000,
        )
        shot(page, shots_dir, "goal1142_nav_w09_math_add.png")

        # 5) 10:01 场景：回到首页并打开选课抽屉 lessons-layer，再调用 navigate_stage(hanzi-blocks-huiyi)
        #    必须返回 200、自动收起选课抽屉并稳定进入 hanzi-blocks-huiyi 关卡
        page.click('[data-testid="btn-home"]')
        wait_eval(page, "() => window.__kidsIsland.getState().stage.kind === 'companion'", timeout_ms=8000)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=8000)
        wait_eval(page, "() => window.__kidsIsland.getState().openLayer === 'lessons-layer'", timeout_ms=8000)

        nav_hz = api_fetch(page, "POST", "/api/agent/navigate", body={"lesson_id": "hanzi-blocks-huiyi", "query": "汉字"})
        assert nav_hz["status"] == 200, f"选课抽屉打开时切汉字关失败: {nav_hz}"
        assert nav_hz["data"]["profile_id"] == p2_id
        wait_eval(
            page,
            """() => {
                const s = window.__kidsIsland.getState();
                const drawer = document.querySelector('#lessons-layer');
                return s.currentLesson && s.currentLesson.id === 'hanzi-blocks-huiyi'
                  && s.stage && s.stage.kind === 'template'
                  && !s.openLayer
                  && drawer && drawer.hidden === true;
            }""",
            timeout_ms=10000,
        )
        shot(page, shots_dir, "goal1142_nav_hanzi_blocks_huiyi.png")
    finally:
        close_page(page)


def test_goal1142_inflight_bridge_sync_does_not_drop_voice_call_on_e2e(browser, server):
    """验证前序 voice_call_off 的 bridge/sync 仍在网络飞行中（_syncInFlight=true）时点击重开语音，
    StateBridgeClient 绝不静默丢弃，待在途结束后自动补发最新 voice_active=true & voice_explicit_off=false，
    且后端乱序防护不被晚到的 voice_call_off 回写。"""
    owner = "e2e-goal1142-inflight"
    page = open_page(browser, server, 1024, 768, owner)
    _install_mock_voice_sdk(page)
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, "() => window.__kidsIsland.getState().voiceCallActive === true", timeout_ms=10000)

        # 在页面内确定性挂起第 1 次 voice_call_off 的 bridge/sync 请求（同时拦截 /frontend/state 模拟慢通道），
        # 制造 100% 确定的 _syncInFlight === true 竞态窗口（零 sleep）
        page.evaluate(
            """() => {
                window.__kids1142HeldOff = null;
                window.__kids1142SyncReasons = [];
                const origFetch = window.fetch.bind(window);
                window.fetch = async (input, init) => {
                  const url = typeof input === 'string' ? input : (input && input.url) || '';
                  const body = init && typeof init.body === 'string' ? init.body : '';
                  if (url.includes('/bridge/sync') && body.includes('"voice_call_off"') && !window.__kids1142HeldOff) {
                    window.__kids1142SyncReasons.push('held:voice_call_off');
                    let release;
                    const gate = new Promise((r) => { release = r; });
                    window.__kids1142HeldOff = { release };
                    await gate;
                  } else if (url.includes('/bridge/sync')) {
                    try { window.__kids1142SyncReasons.push(JSON.parse(body).reason || 'sync'); } catch (e) {}
                  }
                  return origFetch(input, init);
                };
            }"""
        )

        # 1) 点击关闭语音 -> 第 1 个 voice_call_off 的 bridge/sync 处于在途挂起状态
        page.click("#btn-call")
        wait_eval(page, "() => Boolean(window.__kids1142HeldOff)", timeout_ms=8000)

        # 2) 在途期间立即再次点击重开语音（必然撞上 _syncInFlight === true）
        page.click("#btn-call")
        wait_eval(page, "() => window.__kidsIsland.getState().voiceCallActive === true", timeout_ms=8000)

        # 3) 放行挂起的 voice_call_off，检验 StateBridgeClient 自动补发排队中的 voice_call_on
        page.evaluate("() => { if (window.__kids1142HeldOff) window.__kids1142HeldOff.release(); }")
        wait_eval(
            page,
            """async () => {
                const r = await fetch('/api/agent/state', { credentials: 'same-origin' });
                const j = await r.json();
                const hasOn = (window.__kids1142SyncReasons || []).includes('voice_call_on');
                return hasOn && j.clients && j.clients[0]
                  && j.clients[0].voice_active === true
                  && j.clients[0].voice_explicit_off === false;
            }""",
            timeout_ms=8000,
        )
        nav = api_fetch(page, "POST", "/api/agent/navigate", body={"lesson_id": "w09-math-add"})
        assert nav["status"] == 200, f"并发在途重开语音后切课仍被 409 拦截: {nav}"
    finally:
        close_page(page)
