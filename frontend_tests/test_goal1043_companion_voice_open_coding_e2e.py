"""目标 #1043 Playwright 浏览器端到端回归测试：
验证在首页（stage=companion）下：
1. site_agent_get_state（SDK getCompactSnapshot）与 GET /api/agent/state 均清晰暴露首页可点入口与快捷导航提示，不再是空洞的 {"stage":"companion"} / ACTIONS null；
2. 语音/助手通过 SDK 桥接 navigate_stage(query="帮我打开编程游戏") 快速、确定地从 stage=companion 跳转到 block_maze 编程游戏并真实加载沙箱 iframe；
3. 切回首页后经历 200 秒停留并经 /stage/events 保活，助手直调后端 POST /api/agent/navigate(query="编程游戏") 经事件流准确跳转至 block_maze；
4. click_stage_action(label="编程游戏") 在首页未命中具体卡片时返回 navigate_stage 纠偏指引；关麦态下 SDK navigate_stage 严守 #1010 红线返回 ok:false, blocked:true 绝不谎报 ok:true。
"""
from __future__ import annotations

import shutil
import socket
import tempfile
import threading
import time
from datetime import datetime, timezone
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
    wait_eval,
)


class _Clock:
    def __init__(self, ts: float = 1_800_120_000.0):
        self._ts = ts

    def advance(self, seconds: float = 0.0) -> None:
        self._ts += seconds

    def __call__(self):
        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


@pytest.fixture(scope="module")
def server_1043():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-1043-"))
    clk = _Clock()
    settings = Settings(
        db_path=tmp / "kids1043.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-1043-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings, clock=clk)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=uv.run, daemon=True)
    th.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)  # wait-ok: uvicorn 线程启动轮询
    assert uv.started, "uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "clock": clk}
    uv.should_exit = True
    th.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def test_goal1043_companion_voice_open_coding_e2e(server_1043, browser, shots_dir):
    clk: _Clock = server_1043["clock"]
    page = open_page(browser, server_1043, 1024, 768, owner="e2e-user-1043")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        """
        window.__kidsEnableSupaiSdk = true;
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk1043Opts = opts;
            let voiceOn = true;
            return {
              clientId: "sdk-1043-tab",
              async init() {
                if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                return { permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"], task_no: 1043, reused: true, voice_default_on: true, voice_enabled_pref: true };
              },
              async pushState() { return { ok: true }; },
              async startVoice() {
                voiceOn = true;
                if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                return { ok: true };
              },
              async stopVoice() {
                voiceOn = false;
                if (opts.onVoiceState) opts.onVoiceState({ state: "off", detail: "user_off", active: false, muted: true, explicitOff: true });
                return { ok: true };
              },
              startVoiceCall() { return this.startVoice(); },
              stopVoiceCall() { return this.stopVoice(); },
              isVoiceActive() { return voiceOn; },
              destroy() {},
            };
          }
        };
        """
    )

    try:
        goto_ready(page, server_1043["base_url"])
        page.wait_for_selector('[data-testid="quick-play-card"]', timeout=10000)

        # 1. 首页 stage=companion：SDK getCompactSnapshot 与 /api/agent/state 均应返回丰富入口而非空壳
        wait_eval(
            page,
            "() => !!(window.__sdk1043Opts && typeof window.__sdk1043Opts.getState === 'function')",
            timeout_ms=8000,
        )
        sdk_snap = page.evaluate("() => window.__sdk1043Opts.getState()")
        assert sdk_snap.get("stage") == "companion", f"预期首页 stage=companion: {sdk_snap}"
        assert isinstance(sdk_snap.get("btns"), list) and len(sdk_snap["btns"]) >= 1, (
            f"首页 site_agent_get_state(getCompactSnapshot) 应包含首页推荐/入口 btns，而非光秃秃 companion: {sdk_snap}"
        )
        snap_json = page.evaluate("() => JSON.stringify(window.__sdk1043Opts.getState())")
        assert len(snap_json) <= 200, f"SDK Push 快照超 200 字符预算: {snap_json}"

        # 等前端把首页状态上报到后端后核查 /api/agent/state
        wait_eval(
            page,
            """async () => {
                const r = await fetch('/api/agent/state');
                const j = await r.json();
                return Array.isArray(j.interactive_actions) && j.interactive_actions.some(a => String(a.action_id || '').startsWith('shell:lesson:'));
            }""",
            timeout_ms=8000,
        )
        st_resp = api_fetch(page, "GET", "/api/agent/state")
        assert st_resp["status"] == 200
        st_body = st_resp["data"]
        aids = [a.get("action_id") for a in st_body.get("interactive_actions") or []]
        assert any(str(x).startswith("shell:lesson:") for x in aids), f"首页 interactive_actions 缺失今日探险卡: {aids}"
        assert (st_body.get("stage_context") or {}).get("stage") == "companion"
        assert "navigate_stage" in str((st_body.get("stage_context") or {}).get("quick_nav_hint") or "")

        assert_layout(page, 1024, 768, "#1043 首页 companion 状态布局")
        shot(page, shots_dir, "goal1043_01_companion_home_ipad.png")

        # 2. 首页 click_stage_action(label="编程游戏") 若今日 3 关未含编程，应返回清晰 navigate_stage 纠偏指引
        click_miss = page.evaluate(
            "async () => await window.__sdk1043Opts.actions.click_stage_action({ label: '编程游戏' })"
        )
        if not click_miss.get("matched"):
            assert "navigate_stage" in str(click_miss.get("correction_hint") or ""), (
                f"首页未命中品类名应返回 navigate_stage 纠偏提示: {click_miss}"
            )

        # 3. 首页通过 SDK 桥接 navigate_stage(query="帮我打开编程游戏") 立即跳转至 block_maze
        nav_res = page.evaluate(
            "async () => await window.__sdk1043Opts.actions.navigate_stage({ query: '帮我打开编程游戏' })"
        )
        assert nav_res.get("ok") is True, f"SDK navigate_stage 应成功: {nav_res}"
        assert nav_res.get("applied") is True, f"SDK navigate_stage 应返回 applied=True: {nav_res}"
        assert (nav_res.get("lesson") or {}).get("template") == "block_maze", f"应跳转到 block_maze: {nav_res}"

        wait_eval(
            page,
            "() => { const s = window.__kidsIsland.getState().stage; return !!(s && s.kind === 'template' && s.template === 'block_maze' && s.hasIframe); }",
            timeout_ms=10000,
        )
        frame = active_frame(page, '[data-testid="run"]', timeout_ms=10000)
        assert frame is not None, "block_maze 沙箱 iframe 未加载"
        assert_layout(page, 1024, 768, "#1043 语音打开编程游戏跳转后布局")
        shot(page, shots_dir, "goal1043_02_opened_block_maze_via_sdk_ipad.png")

        # 4. 回到首页并模拟停留 200 秒（>180s TTL）期间有 /stage/events 保活，直调后端 POST /api/agent/navigate 仍可靠跳转
        page.click('[data-testid="btn-home"]')
        wait_eval(
            page,
            "() => { const s = window.__kidsIsland.getState().stage; return !!(s && s.kind === 'companion'); }",
            timeout_ms=8000,
        )
        st_now = get_state(page)
        cid = st_now["bridge"]["clientId"]
        pid = st_now["profileId"]
        clk.advance(100.0)
        ev1 = api_fetch(page, "GET", f"/api/profiles/{pid}/stage/events?after=0&client_id={cid}")
        assert ev1["status"] == 200
        clk.advance(100.0)
        ev2 = api_fetch(page, "GET", f"/api/profiles/{pid}/stage/events?after=0&client_id={cid}")
        assert ev2["status"] == 200

        backend_nav = api_fetch(
            page,
            "POST",
            "/api/agent/navigate",
            body={"profile_id": pid, "query": "编程游戏"},
        )
        assert backend_nav["status"] == 200, f"后端 navigate 失败: {backend_nav}"
        assert backend_nav["data"].get("target_client_id") == cid, f"200s 保活后 target_client_id 漂移或丢失: {backend_nav}"
        assert (backend_nav["data"].get("lesson") or {}).get("template") == "block_maze"

        wait_eval(
            page,
            "() => { const s = window.__kidsIsland.getState().stage; return !!(s && s.kind === 'template' && s.template === 'block_maze' && s.hasIframe); }",
            timeout_ms=10000,
        )
        active_frame(page, '[data-testid="run"]', timeout_ms=10000)
        shot(page, shots_dir, "goal1043_03_opened_block_maze_via_backend_sse_ipad.png")

        # 5. 安全红线（#1010）：关麦态下 SDK navigate_stage 必须拦截并返回 ok:false, blocked:true，绝不谎报 ok:true
        page.click('[data-testid="btn-home"]')
        wait_eval(
            page,
            "() => { const s = window.__kidsIsland.getState().stage; return !!(s && s.kind === 'companion'); }",
            timeout_ms=8000,
        )
        page.click("#btn-call")
        wait_eval(
            page,
            "() => { const vc = window.__kidsIsland.getState().voiceCall; return !!(vc && vc.status === 'disabled'); }",
            timeout_ms=6000,
        )
        blocked_res = page.evaluate(
            "async () => await window.__sdk1043Opts.actions.navigate_stage({ query: '编程游戏' })"
        )
        assert blocked_res.get("ok") is False and blocked_res.get("blocked") is True, (
            f"关麦态下严禁放行或谎报 ok:true: {blocked_res}"
        )
        assert get_state(page)["stage"]["kind"] == "companion", "关麦态被拦截后页面必须仍停留在首页"

        assert not page_errors, f"页面存在未捕获异常: {page_errors}"
    finally:
        close_page(page)
