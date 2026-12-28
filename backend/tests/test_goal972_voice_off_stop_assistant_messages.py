"""目标 #972 后端与静态守卫测试：关闭语音通话时彻底停止向站点小助手发任何消息并全部切回原有自动语音。"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _start_mock_tonglu_server():
    calls: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            body = json.loads(raw) if raw else {}
            calls.append({
                "path": self.path,
                "user": self.headers.get("X-Supai-User"),
                "signal": body.get("signal"),
                "silent": body.get("silent"),
            })
            if self.path == "/supai/v1/site-agent/tasks":
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"task_id": "task-972-1", "task_no": 2972, "reused": False}).encode())
                return
            if self.path.endswith("/state"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True}).encode())
                return
            if self.path.endswith("/events"):
                sig = body.get("signal")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {"commands": [{"op": "subtitle.speak", "text": f"站点助手收到:{sig}", "mood": "happy"}]}
                    ).encode()
                )
                return
            self.send_response(404)
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, calls


def _mk_tonglu_client(tmp_path: Path, port: int) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids972.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal972-secret-never-leak",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        tonglu_api_base=f"http://127.0.0.1:{port}",
        tonglu_site_id="kids-island",
    )
    return TestClient(create_app(settings))


def _events(client: TestClient, headers: dict[str, str], pid: int, after: int = 0) -> list[dict]:
    r = client.get(f"/api/profiles/{pid}/stage/events?after={after}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["events"]


def test_backend_tonglu_four_states_zero_messages_when_voice_off_and_fallback_auto_voice(tmp_path: Path):
    """覆盖四状态：初始关闭 / 开启通话中 / 开启后关闭 / 无预同步直发 voice_active=False，验证关闭态 0 消息且全回原有自动语音。"""
    srv, calls = _start_mock_tonglu_server()
    try:
        c = _mk_tonglu_client(tmp_path, srv.server_address[1])
        alice_h = {"X-Supai-User": "alice972", "X-Supai-Site": "kids-island", "X-Supai-Token": "tok-alice-972-secret"}
        bob_h = {"X-Supai-User": "bob972", "X-Supai-Site": "kids-island", "X-Supai-Token": "tok-bob-972-secret"}

        pid = c.post("/api/profiles", json={"nickname": "小宇"}, headers=alice_h).json()["id"]
        pid_bob = c.post("/api/profiles", json={"nickname": "小美"}, headers=bob_h).json()["id"]

        # 安全校验：跨用户访问严格 404 隔离
        assert c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={"client_id": "cli-bob", "visibility": "visible", "voice_active": False},
            headers=bob_h,
        ).status_code == 404
        assert c.get(f"/api/profiles/{pid}/bridge/status", headers=bob_h).status_code == 404

        # 状态 1：初始未开启语音通话（voice_active=False）
        r_sync_off = c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={"client_id": "cli-972-a", "visibility": "visible", "voice_active": False, "snapshot": {"stage_kind": "companion"}},
            headers=alice_h,
        )
        assert r_sync_off.status_code == 200

        # 选课、答错、等待、通关、护眼、点波波 -> 全部 0 次触达站点小助手，全部走本地 DirectorProvider 自动语音
        r_nav = c.post(
            "/api/stage/navigate",
            json={"profile_id": pid, "lesson_id": "w01-coding-maze", "client_id": "cli-972-a", "voice_active": False},
            headers=alice_h,
        )
        assert r_nav.status_code == 200

        r_wrong = c.post(
            f"/api/profiles/{pid}/events",
            json={"event": "stage.wrong", "lesson_id": "w01-coding-maze", "consecutive_wrong": 2, "client_id": "cli-972-a", "voice_active": False},
            headers=alice_h,
        )
        assert r_wrong.status_code == 200 and len(r_wrong.json()["event_ids"]) >= 1

        r_idle = c.post(
            f"/api/profiles/{pid}/events",
            json={"event": "stage.idle", "lesson_id": "w01-coding-maze", "idle_sec": 25, "client_id": "cli-972-a", "voice_active": False},
            headers=alice_h,
        )
        assert r_idle.status_code == 200

        r_res = c.post(
            f"/api/profiles/{pid}/lesson-result",
            json={
                "lesson_id": "w01-coding-maze",
                "pack_id": "age-4-5",
                "domain": "coding",
                "template": "block_maze",
                "score": 100,
                "attempts": 3,
                "wrong_count": 0,
                "client_id": "cli-972-a",
                "voice_active": False,
            },
            headers=alice_h,
        )
        assert r_res.status_code == 200 and len(r_res.json()["event_ids"]) >= 1

        r_tap = c.post(
            f"/api/profiles/{pid}/events",
            json={"event": "child.speak", "transcript": "点一点波波", "client_id": "cli-972-a", "voice_active": False},
            headers=alice_h,
        )
        assert r_tap.status_code == 200 and len(r_tap.json()["event_ids"]) >= 1

        assert len(calls) == 0, f"语音通话关闭态下严禁向站点助手发送任何 HTTP 请求，实际={calls}"
        evs_off = _events(c, alice_h, pid)
        sub_texts = [e["command"]["text"] for e in evs_off if e["command"].get("op") == "subtitle.speak"]
        assert len(sub_texts) >= 3, f"关闭语音通话后应由本地自动语音完整产出播报，实际={sub_texts}"
        assert all("站点助手收到:" not in t for t in sub_texts)

        status_off = c.get(f"/api/profiles/{pid}/bridge/status", headers=alice_h).json()
        assert status_off["tonglu"]["mode"] == "fallback"
        assert status_off["tonglu"]["last_reason"] == "voice_call_off"
        # 安全校验：诊断状态与日志绝不泄露 Token 或密钥
        dump_off = json.dumps(status_off, ensure_ascii=False)
        assert "tok-alice-972-secret" not in dump_off
        assert "goal972-secret-never-leak" not in dump_off

        # 状态 2：开启语音通话（voice_active=True）-> 正常投递给站点小助手
        cursor = evs_off[-1]["id"]
        r_sync_on = c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={"client_id": "cli-972-a", "visibility": "visible", "voice_active": True, "snapshot": {"stage_kind": "template"}},
            headers=alice_h,
        )
        assert r_sync_on.status_code == 200
        r_speak_on = c.post(
            f"/api/profiles/{pid}/events",
            json={"event": "child.speak", "transcript": "你好波波", "client_id": "cli-972-a", "voice_active": True},
            headers=alice_h,
        )
        assert r_speak_on.status_code == 200
        assert len(calls) >= 2, f"开启通话后应正常发送给站点助手: {calls}"
        assert any(x["path"].endswith("/events") and x["signal"] == "child.speak" for x in calls)
        evs_on = _events(c, alice_h, pid, after=cursor)
        assert any("站点助手收到:child.speak" in e["command"].get("text", "") for e in evs_on)
        cursor = evs_on[-1]["id"]

        # 状态 3：开启后关闭语音通话 -> 立刻彻底停发，新增调用数严格为 0，切回自动语音
        calls_before_hangup = len(calls)
        r_sync_off2 = c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={"client_id": "cli-972-a", "visibility": "visible", "voice_active": False, "reason": "voice_call_off", "snapshot": {"stage_kind": "template"}},
            headers=alice_h,
        )
        assert r_sync_off2.status_code == 200
        # 即使后续事件省略 voice_active，StateBridge 已知活跃端关闭 -> 依然 0 投递
        r_wrong2 = c.post(
            f"/api/profiles/{pid}/events",
            json={"event": "stage.wrong", "lesson_id": "w01-coding-maze", "consecutive_wrong": 3, "client_id": "cli-972-a"},
            headers=alice_h,
        )
        assert r_wrong2.status_code == 200
        for _ in range(4):
            c.post(f"/api/profiles/{pid}/playtime", json={"seconds": 300, "client_id": "cli-972-a", "voice_active": False}, headers=alice_h)
        assert len(calls) == calls_before_hangup, f"关闭通话后严禁再向站点助手发消息，新增={calls[calls_before_hangup:]}"
        evs_after_off = _events(c, alice_h, pid, after=cursor)
        assert any(e["command"].get("op") == "subtitle.speak" and "站点助手收到:" not in e["command"].get("text", "") for e in evs_after_off)

        # 状态 4：全新用户（未调用过 bridge/sync）首笔事件即带 voice_active=False -> 0 次建 Task / 发消息
        calls_before_bob = len(calls)
        r_bob = c.post(
            f"/api/profiles/{pid_bob}/lesson-result",
            json={
                "lesson_id": "w01-coding-maze",
                "pack_id": "age-4-5",
                "domain": "coding",
                "template": "block_maze",
                "score": 100,
                "attempts": 2,
                "wrong_count": 0,
                "voice_active": False,
            },
            headers=bob_h,
        )
        assert r_bob.status_code == 200
        assert len(calls) == calls_before_bob, f"未预同步直接携带 voice_active=False 仍漏发给站点助手: {calls[calls_before_bob:]}"
    finally:
        srv.shutdown()
        srv.server_close()


def test_frontend_voice_off_single_authority_gate_static_guard():
    """静态守卫（#972）：锁定前后端关闭语音通话停发站点助手消息的全部门禁与挂断清队契约。"""
    sdk_js = (REPO_ROOT / "frontend" / "js" / "supai-sdk-bridge.js").read_text("utf-8")
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text("utf-8")
    tonglu_py = (REPO_ROOT / "backend" / "app" / "tonglu.py").read_text("utf-8")

    # 1. SupaiSdkBridge 必须具备单一门禁与挂断清队
    for tok in (
        "isVoiceCallActive()",
        "_canOutboundToAgent()",
        "cancelPendingOutbound(",
        "blockedOutboundCount",
        "voice_call_off_mid_async",
    ):
        assert tok in sdk_js, f"supai-sdk-bridge.js 缺少 #972 关键门禁符号: {tok}"

    # pushState / notifyMajorEvent / _callSdkLocalSpeech 全部必须校验 _canOutboundToAgent()
    for method_pat in (
        r"async\s+pushState\s*\([^)]*\)\s*\{[\s\S]{0,240}_canOutboundToAgent\(\)",
        r"async\s+notifyMajorEvent\s*\([^)]*\)\s*\{[\s\S]{0,260}_canOutboundToAgent\(\)",
        r"_callSdkLocalSpeech\s*\([^)]*\)\s*\{[\s\S]{0,160}_canOutboundToAgent\(\)",
    ):
        assert re.search(method_pat, sdk_js), f"supai-sdk-bridge.js 外发方法缺少 _canOutboundToAgent() 门禁: {method_pat}"

    # 2. app.js 必须具备显式关闭门禁、挂断清空防抖定时器、网络层 /_supai/agent/ 拦截及全业务入口接入
    for tok in (
        "AGENT_OUTBOUND_RE",
        "isVoiceCallExplicitlyOff",
        "clearPendingAssistantOutbound",
        "canSendToAgent: () => isVoiceCallSuppressing()",
        "assistantOutboundBlocked",
    ):
        assert tok in app_js, f"frontend/app.js 缺少 #972 关键门禁符号: {tok}"

    # GameFinishBridge.onNotifySdk 与 SpeakVoiceRouter.onForwardToAi 必须有 !isVoiceCallSuppressing() 拦截
    assert re.search(r"onNotifySdk\s*:\s*async\s*\([^)]*\)\s*=>\s*\{\s*if\s*\(\s*!isVoiceCallSuppressing\(\)\s*\)", app_js)
    assert re.search(r"onForwardToAi\s*:\s*async\s*\([^)]*\)\s*=>\s*\{\s*if\s*\(\s*!isVoiceCallSuppressing\(\)\s*\)", app_js)

    # 3. backend tonglu.py 必须具备 _voice_call_off 拦截并切回 fallback
    assert "_voice_call_off" in tonglu_py and 'reason="voice_call_off"' in tonglu_py
