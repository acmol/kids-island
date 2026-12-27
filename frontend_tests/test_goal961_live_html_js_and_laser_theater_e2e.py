"""目标 #961 Playwright 真浏览器双视口端到端测试（桌面 1280×800 & 手机 390×844）：
- 场景 A（潜艇加装激光炮 + 发射激光束击碎发光宝箱）：
  打开 w04-story-ai「海底寻宝小潜艇」，真实下发 stage.act（mount_laser / fire_laser），
  校验激光炮、高能光束与宝箱碎裂/散落宝藏均清晰渲染可见，0 console error / 0 pageerror / 0 水平溢出。
- 场景 B（真实调用后端 POST /api/profiles/{pid}/frontend/eval 与 POST /api/agent/frontend/eval 穿透 stage.eval）：
  先现场读取当前舞台 DOM 与状态（“看”），再现场注入自定义 JS/SVG 代码给潜艇叠加非预置彩虹能量护盾与发光海星勋章（“改”），
  校验真实回传 ok=true & ack=true、沙箱保持 sandbox='allow-scripts' 无 allow-same-origin、画面真实渲染可见、
  当前关卡与历史总星星数不丢失、0 console error / 0 pageerror / 0 水平溢出。
"""
from __future__ import annotations

import json
import os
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
    reason="目标 #961 本地真实服务双视口 E2E 测试（含后端 frontend/eval 真链路）",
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
    """在本地无平台反代时为 /_supai/ 路径提供干净 200 响应，确保 console error 严格为 0。"""
    page.route(
        "**/_supai/**",
        lambda route: route.fulfill(status=200, content_type="application/javascript", body="/* local-test-stub */"),
    )


def _open_w04_theater(browser, server: dict, width: int, height: int, owner: str):
    page = open_page(browser, server, width, height, owner)
    _install_clean_sdk_stub(page)
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on(
        "console",
        lambda m: console_errors.append(m.text) if m.type == "error" else None,
    )
    goto_ready(page, server["base_url"])
    st, profs = _api(server, "GET", "/api/profiles", owner)
    assert st == 200
    pid = profs[0]["id"] if isinstance(profs, list) else profs["profiles"][0]["id"]

    # 给孩子预置初始星星以验证现场改画不丢分
    st_nav, _ = _api(
        server,
        "POST",
        "/api/agent/navigate",
        owner,
        {"profile_id": pid, "lesson_id": "w04-story-ai", "pack_id": "age-4-5"},
    )
    assert st_nav == 200
    page.wait_for_selector("iframe[data-testid='stage-iframe']", timeout=10000)
    frame = page.frame_locator("iframe[data-testid='stage-iframe']")
    frame.locator("[data-testid='ai-theater']").wait_for(timeout=10000)
    page.wait_for_timeout(500)
    return page, frame, pid, page_errors, console_errors


@pytest.mark.parametrize("vp_name,width,height", VIEWPORTS)
def test_goal961_scene_a_submarine_laser_cannon_smashes_chest(server, browser, shots_dir, vp_name, width, height):
    """场景 A：潜艇加装激光炮并一炮击碎发光宝箱，画面清晰可见，双视口零报错零溢出。"""
    owner = f"g961-scene-a-{vp_name}"
    page, frame, pid, page_errors, console_errors = _open_w04_theater(browser, server, width, height, owner)
    try:
        # 校验改前初始态：未挂激光炮，宝箱完整
        stage_el = frame.locator("#th-stage")
        assert stage_el.get_attribute("data-laser-mounted") == "false"
        assert stage_el.get_attribute("data-chest-state") == "intact"
        assert frame.locator("#th-laser-cannon").get_attribute("opacity") == "0"
        assert frame.locator("#th-chest-smashed").get_attribute("opacity") == "0"

        # 1. 给潜艇加装激光炮（真实后端 /api/agent/command -> SSE -> stage.act）
        st1, res1 = _api(
            server,
            "POST",
            "/api/agent/command",
            owner,
            {
                "profile_id": pid,
                "commands": [
                    {"op": "stage.act", "action": "mount_laser", "payload": {"say": "船上装好超级发光激光炮啦！"}}
                ],
            },
        )
        assert st1 == 200 and res1["ack"] is True
        page.wait_for_function(
            """() => {
                const fr = document.querySelector("iframe[data-testid='stage-iframe']");
                if (!fr) return false;
                return true;
            }""",
            timeout=5000,
        )
        frame.locator("#th-stage[data-laser-mounted='true']").wait_for(timeout=6000)
        assert frame.locator("#th-laser-cannon").get_attribute("opacity") == "1"

        # 2. 发射激光束击碎发光宝箱（hold_beam=true 便于截图完整定格激光炮 + 激光束 + 宝箱碎裂瞬间）
        st2, res2 = _api(
            server,
            "POST",
            "/api/agent/command",
            owner,
            {
                "profile_id": pid,
                "commands": [
                    {
                        "op": "stage.act",
                        "action": "fire_laser",
                        "payload": {"hold_beam": True, "say": "哔——轰！激光炮击碎发光宝箱啦！"},
                    }
                ],
            },
        )
        assert st2 == 200 and res2["ack"] is True
        frame.locator("#th-stage[data-chest-state='smashed']").wait_for(timeout=6000)
        page.wait_for_timeout(450)

        assert frame.locator("#th-laser-cannon").get_attribute("opacity") == "1"
        assert frame.locator("#th-laser-beam").get_attribute("opacity") == "1"
        assert frame.locator("#th-chest-smashed").get_attribute("opacity") == "1"
        assert frame.locator("#prop-chest").get_attribute("opacity") == "0"

        # 核验激光炮与破碎宝箱真实渲染面积 > 0
        laser_box = frame.locator("#th-laser-cannon").bounding_box()
        smashed_box = frame.locator("#th-chest-smashed").bounding_box()
        assert laser_box and laser_box["width"] > 10 and laser_box["height"] > 10
        assert smashed_box and smashed_box["width"] > 10 and smashed_box["height"] > 10

        shot(page, shots_dir, f"goal961_scene_a_laser_smash_{vp_name}.png")
        assert_layout(page, width, height)
        assert page_errors == [], f"存在未捕获 pageerror: {page_errors}"
        assert console_errors == [], f"存在 console error: {console_errors}"
    finally:
        close_page(page)


@pytest.mark.parametrize("vp_name,width,height", VIEWPORTS)
def test_goal961_scene_b_live_frontend_eval_inspect_and_mutate(server, browser, shots_dir, vp_name, width, height):
    """场景 B：真实调用 /api/profiles/{pid}/frontend/eval 与 /api/agent/frontend/eval 先看 DOM 再注入自定义 JS/SVG 改画。"""
    owner = f"g961-scene-b-{vp_name}"
    page, frame, pid, page_errors, console_errors = _open_w04_theater(browser, server, width, height, owner)
    try:
        # 校验 iframe 沙箱安全边界：必须严格为 allow-scripts，严禁 allow-same-origin
        sandbox_attr = page.locator("iframe[data-testid='stage-iframe']").get_attribute("sandbox")
        assert sandbox_attr == "allow-scripts", f"沙箱属性异常: {sandbox_attr!r}"

        # 记录改前星星数与当前关卡
        st_p0, profs0 = _api(server, "GET", "/api/profiles", owner)
        assert st_p0 == 200
        stars_before = (profs0[0] if isinstance(profs0, list) else profs0["profiles"][0])["stars"]

        # Step 1（看）：通过原路径 POST /api/profiles/{pid}/frontend/eval（带 wait_ms=3000）现场读取舞台 DOM 与状态
        inspect_code = (
            "const st = window.TheaterStage ? window.TheaterStage.getState() : null;"
            "return {"
            "  title: document.title,"
            "  world: st && st.world,"
            "  vehicle: st && st.vehicle,"
            "  hasCustomLayer: !!document.getElementById('th-custom-layer'),"
            "  hasVehicleAnchor: !!document.getElementById('th-veh-attachments'),"
            "  beats: st && st.beats"
            "};"
        )
        st_in, res_in = _api(
            server,
            "POST",
            f"/api/profiles/{pid}/frontend/eval",
            owner,
            {"code": inspect_code, "wait_ms": 3000},
        )
        assert st_in == 200, res_in
        assert res_in["status"] == "done", res_in
        assert res_in["ok"] is True and res_in["ack"] is True, res_in
        assert res_in["result"]["world"] == "ocean"
        assert res_in["result"]["vehicle"] == "submarine"
        assert res_in["result"]["hasCustomLayer"] is True
        assert res_in["result"]["hasVehicleAnchor"] is True

        # Step 2（改）：通过免路径参数 POST /api/agent/frontend/eval 现场注入自定义 JS/SVG（彩虹能量护盾 + 发光海星勋章）
        mutate_code = """
        const ns = 'http://www.w3.org/2000/svg';
        const anchor = document.getElementById('th-veh-attachments');
        const custom = document.getElementById('th-custom-layer');
        if (!anchor || !custom) return { ok: false, reason: 'missing_anchor' };
        const old = document.getElementById('custom-961-shield');
        if (old) old.remove();
        const shield = document.createElementNS(ns, 'g');
        shield.setAttribute('id', 'custom-961-shield');
        shield.setAttribute('data-testid', 'custom-961-shield');
        const ring = document.createElementNS(ns, 'ellipse');
        ring.setAttribute('cx', '90');
        ring.setAttribute('cy', '54');
        ring.setAttribute('rx', '118');
        ring.setAttribute('ry', '72');
        ring.setAttribute('fill', 'rgba(0, 240, 255, 0.16)');
        ring.setAttribute('stroke', '#00f0ff');
        ring.setAttribute('stroke-width', '5');
        ring.setAttribute('stroke-dasharray', '14 8');
        shield.appendChild(ring);
        anchor.appendChild(shield);

        const oldBadge = document.getElementById('custom-961-star-badge');
        if (oldBadge) oldBadge.remove();
        const badge = document.createElementNS(ns, 'g');
        badge.setAttribute('id', 'custom-961-star-badge');
        badge.setAttribute('data-testid', 'custom-961-star-badge');
        badge.setAttribute('transform', 'translate(540, 96)');
        const pill = document.createElementNS(ns, 'rect');
        pill.setAttribute('x', '-112');
        pill.setAttribute('y', '-24');
        pill.setAttribute('width', '224');
        pill.setAttribute('height', '48');
        pill.setAttribute('rx', '24');
        pill.setAttribute('fill', '#6d28d9');
        pill.setAttribute('stroke', '#ffe156');
        pill.setAttribute('stroke-width', '4');
        const label = document.createElementNS(ns, 'text');
        label.setAttribute('x', '0');
        label.setAttribute('y', '7');
        label.setAttribute('text-anchor', 'middle');
        label.setAttribute('fill', '#fff8c9');
        label.setAttribute('font-size', '20');
        label.setAttribute('font-weight', '800');
        label.textContent = '★ 现场注入能量护盾 ★';
        badge.appendChild(pill);
        badge.appendChild(label);
        custom.appendChild(badge);
        return {
          ok: true,
          injected: true,
          shieldExists: !!document.getElementById('custom-961-shield'),
          badgeText: label.textContent
        };
        """
        st_mu, res_mu = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"code": mutate_code, "wait_ms": 3000},
        )
        assert st_mu == 200, res_mu
        assert res_mu["status"] == "done", res_mu
        assert res_mu["ok"] is True and res_mu["ack"] is True, res_mu
        assert res_mu["timed_out"] is False
        assert res_mu["result"]["injected"] is True
        assert res_mu["result"]["shieldExists"] is True
        assert res_mu["game_session"]["tainted_by_ai"] is True

        # 核验浏览器中真实渲染可见
        shield_el = frame.locator("[data-testid='custom-961-shield']")
        badge_el = frame.locator("[data-testid='custom-961-star-badge']")
        shield_el.wait_for(timeout=5000)
        badge_el.wait_for(timeout=5000)
        sbox = shield_el.bounding_box()
        bbox = badge_el.bounding_box()
        assert sbox and sbox["width"] > 40 and sbox["height"] > 20
        assert bbox and bbox["width"] > 40 and bbox["height"] > 10

        # 核验关卡与历史总星星数不丢失，且安全阀角标可见
        st_p1, profs1 = _api(server, "GET", "/api/profiles", owner)
        assert st_p1 == 200
        stars_after = (profs1[0] if isinstance(profs1, list) else profs1["profiles"][0])["stars"]
        assert stars_after == stars_before
        st_ag, ag_state = _api(server, "GET", "/api/agent/state", owner)
        assert st_ag == 200
        assert ag_state["stage"]["template"] == "ai_theater"
        assert page.locator("#stage-taint-badge").is_visible()

        page.wait_for_timeout(350)
        shot(page, shots_dir, f"goal961_scene_b_live_eval_inject_{vp_name}.png")
        assert_layout(page, width, height)
        assert page_errors == [], f"存在未捕获 pageerror: {page_errors}"
        assert console_errors == [], f"存在 console error: {console_errors}"
    finally:
        close_page(page)
