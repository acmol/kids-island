"""目标 #989 后端单测与安全回归：
1. 收敛重叠前端 JS 通道：site.json 移除慢速后端队列接口 frontend_eval / get_frontend_eval，
   三处 system_prompt 明确宿主(site_agent_get_state/site_agent_inject_js)与沙箱 iframe(site_agent_control action='stage_eval')分工，
   发布守卫阻止重新回流。
2. 后端兼容端点 (/api/agent/frontend/eval, /api/profiles/{pid}/frontend/eval) 活跃 tab 选路、
   失活 tab 自动回退与无活跃端 0ms 快速失败，杜绝 2s 死等拖垮实时语音。
3. 事件驱动毫秒级唤醒与生产真实 payload 回放（eval-4408767586b0 / eval-c4546ea1bfae）。
4. 跨用户安全隔离（Owner B 无法向 Owner A 注入、越权查结果或探测活跃客户端）。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from backend.app.agent_bridge import CLIENT_ALIVE_SEC
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest, validate_release_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
OWNER_A = {"x-supai-user-id": "owner-989-a"}
OWNER_B = {"x-supai-user-id": "owner-989-b"}
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:goal989test"


def _mk_profile(client, headers, name="小探险家"):
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_site_json_removes_redundant_frontend_eval_and_clarifies_tool_boundaries(tmp_path: Path):
    """核心做减法守卫：site.json 不再暴露 frontend_eval / get_frontend_eval，提示词明确直连分工，打包守卫禁止回流。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    api_names = {a["name"] for a in site["api"]}
    assert "frontend_eval" not in api_names
    assert "get_frontend_eval" not in api_names
    for keep in ("stage_command", "remix_lesson", "navigate_stage", "get_stage_state", "request_agent_screenshot"):
        assert keep in api_names

    # 三处 system_prompt 字节一致且清晰划分宿主 vs 沙箱通道
    assert site["agent"]["system_prompt"] == site["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000
    for token in (
        "site_agent_get_state",
        "site_agent_inject_js",
        "site_agent_control(kind='action',action='stage_eval'",
        "已摘除慢速后端队列",
    ):
        assert token in SITE_AGENT_SYSTEM_PROMPT
    assert "call_site_api(api='frontend_eval'" not in SITE_AGENT_SYSTEM_PROMPT
    assert "get_frontend_eval" not in SITE_AGENT_SYSTEM_PROMPT

    # 打包与验包全绿
    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    assert validate_release_manifest(manifest) == []
    zpath = write_zip(manifest, tmp_path / "site-989.zip")
    rep = verify_zip_bundle(zpath)
    assert rep["ok"] is True, rep

    # 反向守卫：重新塞入 get_frontend_eval 必须被拒绝
    bad = json.loads(json.dumps(manifest))
    bad["api"].append({
        "name": "get_frontend_eval",
        "method": "GET",
        "path": "/api/agent/frontend/eval",
        "summary": "bad regression",
        "needs_approval": False,
        "input_schema": {"type": "object"},
    })
    errs = validate_release_manifest(bad)
    assert any("get_frontend_eval" in e for e in errs), errs


def test_stale_tab_with_old_call_active_never_hijacks_live_visible_tab(client):
    """根因修复：已失活旧 tab（>180s 前 call_active=True）严禁劫持当前活跃可见 tab。"""
    pid = _mk_profile(client, OWNER_A, "路由宝")
    now = time.time()
    app = client.app

    app.state.bridge.report_state(
        pid,
        "tab-stale-call",
        {"visibility": "visible", "call_active": True},
        now=now - (CLIENT_ALIVE_SEC + 120),
    )
    app.state.bridge.report_state(
        pid,
        "tab-live-now",
        {"visibility": "visible", "call_active": False},
        now=now,
    )

    st = app.state.bridge.get_state(pid)
    assert st["active_client_id"] == "tab-live-now"

    r = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "return {ok: true};", "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r.status_code == 200
    d = r.json()
    assert d["target_client_id"] == "tab-live-now"
    assert d["client_alive"] is True
    assert d["fallback_used"] is False
    assert d["last_seen_ms"] is not None and d["last_seen_ms"] < 5000
    assert d["deprecated"] is True
    assert "stage_eval" in d["recommended_channel"]


def test_offline_and_stale_clients_fast_fail_without_blocking_voice(client):
    """快速失败：无活跃端或所有端均已失活时 0ms 立即失败返回结构化诊断字段，绝不死等 wait_ms 拖垮语音。"""
    pid_empty = _mk_profile(client, OWNER_A, "无端宝")
    t0 = time.monotonic()
    r1 = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid_empty, "code": "return 1;", "wait_ms": 2000},
        headers=OWNER_A,
    )
    dt1_ms = (time.monotonic() - t0) * 1000
    assert r1.status_code == 200
    d1 = r1.json()
    assert dt1_ms < 400, f"离线快速失败不应阻塞等待，实际耗时 {dt1_ms:.1f}ms"
    assert d1["status"] == "failed"
    assert d1["ack"] is False
    assert d1["timed_out"] is False
    assert d1["client_alive"] is False
    assert d1["failure_reason"] == "no_active_client"
    assert d1["sse_subscribers"] == 0
    assert d1["fallback_used"] is False
    assert d1["event_id"] is None

    # 仅有已失活旧 tab 时同样立即快速失败并返回 target_client_stale + last_seen_ms
    pid_stale = _mk_profile(client, OWNER_A, "陈旧宝")
    now = time.time()
    client.app.state.bridge.report_state(
        pid_stale,
        "tab-my7f33zd-old",
        {"visibility": "visible", "call_active": True},
        now=now - (CLIENT_ALIVE_SEC + 300),
    )
    t1 = time.monotonic()
    r2 = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid_stale, "code": "return 2;", "wait_ms": 2000},
        headers=OWNER_A,
    )
    dt2_ms = (time.monotonic() - t1) * 1000
    assert r2.status_code == 200
    d2 = r2.json()
    assert dt2_ms < 400
    assert d2["status"] == "failed"
    assert d2["timed_out"] is False
    assert d2["client_alive"] is False
    assert d2["failure_reason"] == "target_client_stale"
    assert d2["last_seen_ms"] is not None and d2["last_seen_ms"] >= CLIENT_ALIVE_SEC * 1000


def test_explicit_offline_client_id_falls_back_to_live_tab_and_wakes_immediately(client):
    """自动回退 + 事件驱动唤醒：显式指定已关闭旧 tab 时自动改派至活跃 tab，并在回执瞬间毫秒级返回（回放 w08/w12 真实载荷）。"""
    pid = _mk_profile(client, OWNER_A, "回退宝")
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-live-active",
            "visibility": "visible",
            "call_active": True,
            "stage": {"kind": "template", "template": "classify_lab"},
        },
        headers=OWNER_A,
    )

    real_w08_code = (
        "const btns=[...document.querySelectorAll('button,[role=button],.btn,a')]"
        ".map(b=>({id:b.id||null,cls:(b.className||'').toString().slice(0,50),txt:(b.innerText||'').trim().slice(0,40)})); "
        "return {btns:btns.slice(0,80), text:(document.body.innerText||'').slice(0,600)};"
    )
    real_w08_result = {
        "btns": [],
        "text": "会飞 vs 不会飞实验台\n你是小 AI 的好老师！\n小 AI 又聪明了一点点，谢谢你的教导\n小 AI 猜对啦！",
    }

    def _fast_callback():
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            evs = client.get(f"/api/profiles/{pid}/stage/events", headers=OWNER_A).json()["events"]
            eval_cmds = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.eval"]
            if eval_cmds:
                cmd = eval_cmds[-1]
                assert cmd["target_client_id"] == "tab-live-active"
                client.post(
                    f"/api/profiles/{pid}/frontend/eval/result",
                    json={
                        "request_id": cmd["request_id"],
                        "client_id": "tab-live-active",
                        "ok": True,
                        "result": real_w08_result,
                    },
                    headers=OWNER_A,
                )
                return
            time.sleep(0.01)

    t = threading.Thread(target=_fast_callback, daemon=True)
    t.start()
    t0 = time.monotonic()
    r = client.post(
        "/api/agent/frontend/eval",
        json={
            "profile_id": pid,
            "client_id": "tab-closed-old",
            "code": real_w08_code,
            "wait_ms": 2000,
        },
        headers=OWNER_A,
    )
    dt_ms = (time.monotonic() - t0) * 1000
    t.join(2)
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "done"
    assert d["ok"] is True
    assert d["ack"] is True
    assert d["timed_out"] is False
    assert d["target_client_id"] == "tab-live-active"
    assert d["requested_client_id"] == "tab-closed-old"
    assert d["fallback_used"] is True
    assert d["client_alive"] is True
    assert d["failure_reason"] is None
    assert d["result"] == real_w08_result
    assert dt_ms < 800, f"事件驱动唤醒耗时异常偏高: {dt_ms:.1f}ms"


def test_cross_owner_security_isolation_on_eval_and_routing(client):
    """安全隔离：Owner B 无法利用自动回退向 Owner A 派发 eval、读结果或探测 Owner A 客户端在线态。"""
    pid_a = _mk_profile(client, OWNER_A, "甲宝")
    _mk_profile(client, OWNER_B, "乙宝")
    client.post(
        f"/api/profiles/{pid_a}/frontend/state",
        json={"client_id": "tab-owner-a-secret", "visibility": "visible", "call_active": True},
        headers=OWNER_A,
    )

    # Owner B 尝试指定 Owner A 的 profile_id 必须 404
    r_cross = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid_a, "code": "return 1;", "wait_ms": 500},
        headers=OWNER_B,
    )
    assert r_cross.status_code == 404

    # Owner B 用自己档案调用不会命中 Owner A 的活跃 tab，而是立刻 fast_fail no_active_client
    r_b = client.post(
        "/api/agent/frontend/eval",
        json={"client_id": "tab-owner-a-secret", "code": "return 1;", "wait_ms": 1000},
        headers=OWNER_B,
    )
    assert r_b.status_code == 200
    db = r_b.json()
    assert db["client_alive"] is False
    assert db["status"] == "failed"
    assert db["failure_reason"] == "target_client_offline"
    assert db["target_client_id"] == "tab-owner-a-secret"
    assert db["fallback_used"] is False
