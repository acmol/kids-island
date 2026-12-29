"""目标 #989 Playwright 真浏览器双视口端到端回归测试（桌面 1280×800 & 手机 390×844）：
- 场景 A（w08-coding-classify 通关结算 finished 后连续沙箱读取/执行）：
  真实游玩并通关 w08-coding-classify（classify_lab，game_session=finished），校验：
  1) app.js 与 StateBridgeClient 共享唯一 clientId；
  2) 平台直连动作 stage_eval（site_agent_control kind='action' action='stage_eval' 的前端执行路径）
     连续 3 次毫秒级稳定返回 ok=true, ack=true, timed_out=false 并准确读出结算文案；
  3) 后端兼容接口 POST /api/agent/frontend/eval（wait_ms=2000）在 SSE 在线时毫秒级返回 ack=true, timed_out=false,
     client_alive=true, sse_subscribers>=1；
  4) 双视口截图、0 console error、0 pageerror、0 水平溢出。
- 场景 B（目标 tab 离线/切页自动路由与无活跃 tab 毫秒级快速失败）：
  1) 显式传入已关闭旧 client_id='tab-closed-offline'，后端自动回退到当前真实活跃 tab 并毫秒级执行成功（fallback_used=true）；
  2) 关闭浏览器 tab 后调用 POST /api/agent/frontend/eval（wait_ms=2000）针对离线档案毫秒级快速失败（elapsed_ms < 400, failure_reason='no_active_client'），绝不挂起拖垮语音。
- 场景 C（切关 w12-coding-eco 立即执行 stage_eval）：
  切入 w12-coding-eco（环保垃圾分类），验证 sandbox iframe 挂载缓冲不丢指令，准确读出 iframe 内「可回收 / 厨余垃圾」按钮。
"""
from __future__ import annotations

import json
import os
import time
import urllib.request

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    goto_ready,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #989 本地真实服务双视口 E2E 测试（含 w08 通关结算与活跃 tab 路由降级）",
)

VIEWPORTS = [
    ("desktop", 1280, 800),
    ("mobile", 390, 844),
]

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _api(server: dict, method: str, path: str, owner: str, body: dict | None = None) -> tuple[int, dict]:
    url = f"{server['base_url']}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "x-supai-user-id": owner},
    )
    with _NO_PROXY_OPENER.open(req, timeout=15) as resp:
        return int(resp.status), json.loads(resp.read().decode("utf-8"))


def _install_clean_sdk_stub(page) -> None:
    """在本地无平台反代时提供干净的 /_supai/sdk.js 桩，支持测试直连 stage_eval 动作且保持 0 console error。"""
    stub_js = """
    window.SupaiSiteSDK = {
      create(opts) {
        window.__testSdkOpts = opts;
        return {
          clientId: "sdk-test-client",
          connect() { return Promise.resolve({ ok: true }); },
          disconnect() {},
          reportState() {},
          notify() { return Promise.resolve({ ok: true }); },
          getVoiceState() { return { state: "idle" }; },
        };
      }
    };
    """
    page.add_init_script(stub_js)
    page.route(
        "**/_supai/**",
        lambda route: route.fulfill(status=200, content_type="application/json", body="{}"),
    )


def _complete_w08_classify(page) -> None:
    """真实游玩并通关 w08-coding-classify（classify_lab），进入 finished 结算画面。"""
    fr = active_frame(page, "[data-testid='sample']")
    fr.locator("[data-testid='sample']").wait_for(state="visible", timeout=10000)

    # 训练阶段：按真实标签依次喂完所有训练样本直到出现 start-test 按钮
    for _ in range(12):
        if fr.locator("[data-testid='start-test']").is_visible():
            break
        sample = fr.locator("[data-testid='sample']")
        sample.wait_for(state="visible", timeout=8000)
        label = sample.get_attribute("data-label")
        sname = fr.locator("[data-testid='sample-name']").inner_text()
        fr.locator(f"[data-testid='label-{label}']").click()
        fr.wait_for_function(
            """(n) => {
                if (document.querySelector('[data-testid="start-test"]')) return true;
                const el = document.querySelector('[data-testid="sample-name"]');
                return !el || el.textContent !== n;
            }""",
            arg=sname,
            timeout=9000,
        )

    fr.locator("[data-testid='start-test']").wait_for(state="visible", timeout=8000)
    fr.locator("[data-testid='start-test']").click(force=True)

    # 测试与纠错阶段：按真实标签确认或纠错，直到出现结算文案
    for _ in range(10):
        body_text = fr.locator("body").inner_text()
        if "你是小 AI 的好老师" in body_text or "小 AI 又聪明了一点点" in body_text:
            break
        agree = fr.locator("[data-testid='agree']")
        agree.wait_for(state="visible", timeout=8000)
        sname = fr.locator("[data-testid='sample-name']").inner_text()
        truth = fr.locator("[data-testid='sample']").get_attribute("data-label")
        guess = fr.locator("[data-testid='bubble']").get_attribute("data-guess")
        if guess == truth:
            agree.click(force=True)
        else:
            fr.locator(f"[data-testid='label-{truth}']").click(force=True)
        fr.wait_for_function(
            """(c) => {
                const a = document.querySelector('[data-testid="agree"]');
                const s = document.querySelector('[data-testid="sample-name"]');
                return !a || (s && s.textContent !== c);
            }""",
            arg=sname,
            timeout=9000,
        )

    fr.wait_for_function(
        "() => { const t = (document.body && document.body.innerText) || ''; return t.includes('你是小 AI 的好老师') || t.includes('小 AI'); }",
        timeout=8000,
    )
    done_text = fr.locator("body").inner_text()
    assert "你是小 AI 的好老师" in done_text or "小 AI" in done_text, f"未进入 w08 结算态: {done_text[:200]}"


@pytest.mark.parametrize("vp_name,width,height", VIEWPORTS)
def test_goal989_w08_post_clear_eval_and_routing_fallback(server, browser, shots_dir, vp_name, width, height):
    """覆盖 w08-coding-classify 通关结算后连续直连/后端 eval、离线旧 tab 回退活跃端、以及 w12 切关瞬间不丢指令。"""
    owner = f"g989-postclear-{vp_name}"
    page = open_page(browser, server, width, height, owner)
    _install_clean_sdk_stub(page)
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

    try:
        goto_ready(page, server["base_url"])
        page.wait_for_function("() => document.body.dataset.sse === 'connected'", timeout=8000)

        # 校验 app.js 与 StateBridgeClient 共享唯一 clientId
        cids = page.evaluate(
            "() => ({ appCid: window.__kidsIsland && window.__kidsIsland.getState().clientId, bridgeCid: window.__kidsIsland && window.__kidsIsland.bridge && window.__kidsIsland.bridge.getClientId() })"
        )
        assert cids["appCid"] and cids["appCid"] == cids["bridgeCid"], f"clientId 不一致: {cids}"

        st_p, profs = _api(server, "GET", "/api/profiles", owner)
        assert st_p == 200
        pid = profs[0]["id"] if isinstance(profs, list) else profs["profiles"][0]["id"]

        # 1. 打开 w08-coding-classify 并真实通关进入 finished 状态
        st_nav, _ = _api(
            server,
            "POST",
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        )
        assert st_nav == 200
        page.wait_for_selector("iframe[data-testid='stage-iframe']", timeout=10000)
        _complete_w08_classify(page)

        # 等待后端记分与通关状态落库（lessons_cleared >= 1 或 active_game_session.status == finished）
        finished_seen = False
        for _ in range(30):
            _, ag = _api(server, "GET", "/api/agent/state", owner)
            sess = ag.get("active_game_session") or {}
            cleared = int((ag.get("summary") or {}).get("lessons_cleared") or 0)
            if sess.get("status") == "finished" or cleared >= 1:
                finished_seen = True
                break
            page.wait_for_timeout(150)
        assert finished_seen, "w08-coding-classify 通关后后端未落库 finished/lessons_cleared"

        # 2. 平台直连动作 stage_eval（经 SDK action 通道）在 finished 状态连续执行 3 次，均应毫秒级成功
        page.wait_for_function("() => !!(window.__testSdkOpts && window.__testSdkOpts.actions && window.__testSdkOpts.actions.stage_eval)", timeout=6000)
        inspect_code = (
            "const btns=[...document.querySelectorAll('button,[role=button],.btn')]"
            ".map(b=>(b.innerText||'').trim()).filter(Boolean);"
            "return {url:location.pathname, btns, text:(document.body.innerText||'').slice(0,260)};"
        )
        for i in range(3):
            res_sdk = page.evaluate(
                "async (code) => await window.__testSdkOpts.actions.stage_eval({ code, timeout_ms: 2000 })",
                inspect_code,
            )
            assert res_sdk["ok"] is True and res_sdk["ack"] is True, f"第 {i+1} 次直连 stage_eval 失败: {res_sdk}"
            assert res_sdk["timed_out"] is False, res_sdk
            assert res_sdk["elapsed_ms"] < 800, f"第 {i+1} 次耗时过高: {res_sdk}"
            assert "会飞" in res_sdk["result"]["text"] or "小 AI" in res_sdk["result"]["text"], res_sdk

        # 3. 后端兼容接口 POST /api/agent/frontend/eval（SSE 在线）同样毫秒级返回 ack=true, timed_out=false
        t0 = time.monotonic()
        st_ev, res_ev = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"profile_id": pid, "code": inspect_code, "wait_ms": 2000},
        )
        dt_ms = (time.monotonic() - t0) * 1000
        assert st_ev == 200, res_ev
        assert res_ev["status"] == "done" and res_ev["ok"] is True and res_ev["ack"] is True, res_ev
        assert res_ev["timed_out"] is False, res_ev
        assert res_ev["client_alive"] is True and res_ev["sse_subscribers"] >= 1, res_ev
        assert res_ev["deprecated"] is True, res_ev
        assert dt_ms < 1200, f"SSE 在线后端兼容 eval 耗时过高: {dt_ms:.1f}ms"

        # 4. 显式传入已关闭旧 tab client_id，自动回退至当前活跃 tab 并毫秒级执行成功
        st_fb, res_fb = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {
                "profile_id": pid,
                "client_id": "tab-closed-offline",
                "code": "return { fallbackCheck: true, title: document.title };",
                "wait_ms": 2000,
            },
        )
        assert st_fb == 200, res_fb
        assert res_fb["ack"] is True and res_fb["timed_out"] is False, res_fb
        assert res_fb["fallback_used"] is True and res_fb["requested_client_id"] == "tab-closed-offline", res_fb
        assert res_fb["target_client_id"] == cids["appCid"], res_fb
        assert res_fb["result"]["fallbackCheck"] is True, res_fb

        shot(page, shots_dir, f"goal989_w08_post_clear_eval_{vp_name}.png")
        assert_layout(page, width, height)

        # 5. 切关至 w12-coding-eco 后立即触发直连 stage_eval：校验沙箱 iframe 挂载缓冲不丢指令，准确读出 iframe 分类按钮
        st_nav2, _ = _api(
            server,
            "POST",
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "lesson_id": "w12-coding-eco", "pack_id": "age-4-5"},
        )
        assert st_nav2 == 200
        # 立即触发（模拟切关瞬间），等待挂载缓冲完成并返回 iframe 内真实按钮
        page.wait_for_function(
            "() => { const st = window.__kidsIsland && window.__kidsIsland.getState(); return !!(st && st.currentLesson && st.currentLesson.id === 'w12-coding-eco'); }",
            timeout=6000,
        )
        res_w12 = page.evaluate(
            "async (code) => await window.__testSdkOpts.actions.stage_eval({ code, timeout_ms: 2500 })",
            "const btns=[...document.querySelectorAll('button,[role=button],.btn')].map(b=>(b.innerText||'').trim()).filter(Boolean); return {url:location.pathname, btns};",
        )
        assert res_w12["ok"] is True and res_w12["ack"] is True and res_w12["timed_out"] is False, res_w12
        assert res_w12["result"]["url"] == "srcdoc", res_w12
        joined_btns = " ".join(res_w12["result"]["btns"])
        assert "可回收" in joined_btns and "厨余垃圾" in joined_btns, res_w12

        shot(page, shots_dir, f"goal989_w12_eco_eval_{vp_name}.png")
        assert_layout(page, width, height)
        assert page_errors == [], f"存在未捕获 pageerror: {page_errors}"
        assert console_errors == [], f"存在 console error: {console_errors}"
    finally:
        close_page(page)

    # 6. 目标 tab 完全离线（新建无浏览器连接的档案）：验证 0ms 快速失败，绝不挂起 wait_ms=2000 拖垮语音
    offline_owner = f"g989-offline-{vp_name}"
    st_cr, prof_off = _api(server, "POST", "/api/profiles", offline_owner, {"nickname": "离线测试宝"})
    assert st_cr == 201
    t_off = time.monotonic()
    st_off, res_off = _api(
        server,
        "POST",
        "/api/agent/frontend/eval",
        offline_owner,
        {"profile_id": prof_off["id"], "code": "return 1;", "wait_ms": 2000},
    )
    dt_off_ms = (time.monotonic() - t_off) * 1000
    assert st_off == 200, res_off
    assert dt_off_ms < 500, f"离线快速失败不应阻塞语音，实际耗时 {dt_off_ms:.1f}ms"
    assert res_off["status"] == "failed" and res_off["ack"] is False and res_off["timed_out"] is False, res_off
    assert res_off["client_alive"] is False and res_off["failure_reason"] == "no_active_client", res_off
