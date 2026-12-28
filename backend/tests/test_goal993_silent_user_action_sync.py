"""目标 #993 后端与契约专项测试：
1. StateBridge recent_actions 扩容至 20 条环形缓冲、紧凑字段与 <8KB 超限平滑裁剪；
2. 安全校验：剥离敏感键与凭据、跨用户 404 隔离；
3. TongluSiteProvider 开启通话静默上报（silent=True, allow_silence=True, force_speech=False）与关闭通话 0 外发（#972）；
4. site.json 与 backend/app/tonglu.py 三处 system_prompt 与 state_summary_hint 成对写透“用户看不到普通聊天须用 [say]”与“仅日常操作同步可沉默/直接答不先查状态”，且通过发布包防丢权硬守卫。
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.bridge import MAX_RECENT_ACTIONS
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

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
                "signal": body.get("signal"),
                "silent": body.get("silent"),
                "allow_silence": body.get("allow_silence"),
                "force_speech": body.get("force_speech"),
                "context": body.get("context"),
            })
            if self.path == "/supai/v1/site-agent/tasks":
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"task_id": "task-993-1", "task_no": 2993, "reused": True}).encode())
                return
            if self.path.endswith("/state"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True}).encode())
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"commands": []}).encode())

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, calls


def _mk_client(tmp_path: Path, *, port: int | None = None) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids993.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal993-secret-never-leak",
        allow_local_owner=True,
        ai_provider="tonglu" if port else "director",
        ai_fallback="director",
        tonglu_api_base=f"http://127.0.0.1:{port}" if port else "",
        tonglu_site_id="kids-island",
    )
    return TestClient(create_app(settings))


def test_recent_actions_ring_buffer_20_order_sanitization_and_8kb_budget(tmp_path: Path):
    """AC-1 & AC-5：recent_actions 保留最近 20 条有序精简轨迹、反映在 get_stage_state、脱敏敏感字段并跨用户隔离。"""
    assert 15 <= MAX_RECENT_ACTIONS <= 20
    c = _mk_client(tmp_path)
    alice_h = {"X-Supai-User": "alice993"}
    bob_h = {"X-Supai-User": "bob993"}

    pid = c.post("/api/profiles", json={"nickname": "小探险家993"}, headers=alice_h).json()["id"]
    c.post("/api/profiles", json={"nickname": "其他用户993"}, headers=bob_h)

    actions_25 = [
        {
            "ts": 1700000000 + i,
            "action": "tap_option" if i % 2 == 0 else "open_lesson",
            "target": f"选项{i}",
            "lesson_id": "w01-coding-maze",
            "detail": f"步骤{i} Bearer secret_leak_993_{i}" if i == 24 else f"步骤{i}",
            "token": f"drop-me-{i}",
            "cookie": "supai_session=drop-cookie",
        }
        for i in range(25)
    ]

    r = c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "cli-993-main",
            "visibility": "visible",
            "voice_active": True,
            "reason": "act:tap_option",
            "snapshot": {
                "stage_kind": "template",
                "lesson_id": "w01-coding-maze",
                "lesson_title": "积木走迷宫",
                "page_context": {
                    "prompt": "把前进积木放进格子里",
                    "visible_buttons": ["前进", "右转", "出发"],
                },
            },
            "recent_actions": actions_25,
        },
        headers=alice_h,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["silent"] is True
    assert body["snapshot_bytes"] <= 8192

    st = c.get(f"/api/agent/state?profile_id={pid}", headers=alice_h).json()
    acts = st["recent_actions"]
    assert len(acts) == MAX_RECENT_ACTIONS, f"应环形保留 {MAX_RECENT_ACTIONS} 条，实际 {len(acts)}"
    assert acts[0]["target"] == "选项5" and acts[-1]["target"] == "选项24"
    assert [a["ts"] for a in acts] == sorted(a["ts"] for a in acts)
    assert st["frontend_snapshot"]["page_context"]["visible_buttons"] == ["前进", "右转", "出发"]

    # 安全校验：凭据、敏感键与密钥绝不泄露
    dumped = json.dumps(st, ensure_ascii=False)
    assert "secret_leak_993_24" not in dumped
    assert "drop-me-" not in dumped
    assert "drop-cookie" not in dumped
    assert "goal993-secret-never-leak" not in dumped
    assert "[REDACTED]" in acts[-1]["detail"]

    # 跨用户隔离：bob 无法读写 alice 的 bridge/sync 或 agent/state
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={"client_id": "cli-bob", "visibility": "visible", "voice_active": False},
        headers=bob_h,
    ).status_code == 404
    assert c.get(f"/api/agent/state?profile_id={pid}", headers=bob_h).status_code == 404

    # 接近 8KB 预算时平滑裁剪 recent_actions，确保不报错且严格 <=8KB
    r_tight = c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "cli-993-main",
            "visibility": "visible",
            "voice_active": True,
            "reason": "act:tight",
            "snapshot": {
                "stage_kind": "template",
                "pad1": "a" * 1000,
                "pad2": "b" * 1000,
                "pad3": "c" * 1000,
                "pad4": "d" * 1000,
                "pad5": "e" * 1000,
                "pad6": "f" * 1000,
                "pad7": "g" * 1000,
            },
            "recent_actions": actions_25,
        },
        headers=alice_h,
    )
    assert r_tight.status_code == 200, r_tight.text
    assert r_tight.json()["snapshot_bytes"] <= 8192


def test_tonglu_silent_action_sync_voice_on_vs_voice_off(tmp_path: Path):
    """AC-2 & AC-3：voice_active=True 时操作静默同步到 /state 且 force_speech=False；voice_active=False 时严格 0 外发。"""
    srv, calls = _start_mock_tonglu_server()
    try:
        c = _mk_client(tmp_path, port=srv.server_address[1])
        h = {"X-Supai-User": "kid993", "X-Supai-Site": "kids-island", "X-Supai-Token": "tok-993-secret"}
        pid = c.post("/api/profiles", json={"nickname": "乐乐993"}, headers=h).json()["id"]

        # 1. voice_active=False -> 0 次外发给站点助手，但本地 get_stage_state 仍完整保留 recent_actions
        r_off = c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": "cli-993-off",
                "visibility": "visible",
                "voice_active": False,
                "reason": "act:tap_option",
                "snapshot": {"stage_kind": "template", "lesson_id": "w01-math-count"},
                "recent_actions": [{"ts": 1700000100, "action": "tap_option", "target": "苹果3", "lesson_id": "w01-math-count"}],
            },
            headers=h,
        )
        assert r_off.status_code == 200
        assert len(calls) == 0, f"关麦态严禁向站点助手发送任何 HTTP 请求: {calls}"
        st_off = c.get(f"/api/agent/state?profile_id={pid}", headers=h).json()
        assert st_off["recent_actions"][-1]["target"] == "苹果3"

        # 2. voice_active=True -> 静默推送到 /state，不产出强制播报指令，且显式标注 allow_silence=True / force_speech=False
        r_on = c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": "cli-993-off",
                "visibility": "visible",
                "voice_active": True,
                "reason": "act:open_lesson",
                "snapshot": {"stage_kind": "template", "lesson_id": "w01-coding-maze"},
                "recent_actions": [
                    {"ts": 1700000100, "action": "tap_option", "target": "苹果3", "lesson_id": "w01-math-count"},
                    {"ts": 1700000110, "action": "open_lesson", "target": "积木走迷宫", "lesson_id": "w01-coding-maze"},
                ],
            },
            headers=h,
        )
        assert r_on.status_code == 200
        state_calls = [x for x in calls if x["path"].endswith("/state")]
        assert len(state_calls) == 1, calls
        sc = state_calls[0]
        assert sc["silent"] is True
        assert sc["allow_silence"] is True
        assert sc["force_speech"] is False
        assert len(sc["context"]["recent_actions"]) == 2
        assert sc["context"]["recent_actions"][-1]["action"] == "open_lesson"
        # 静默同步绝不产生强制播报舞台事件
        evs = c.get(f"/api/profiles/{pid}/stage/events?after=0", headers=h).json()["events"]
        assert evs == []
        # Token 绝不泄露
        assert "tok-993-secret" not in json.dumps(sc["context"], ensure_ascii=False)
    finally:
        srv.shutdown()
        srv.server_close()


def test_site_manifest_prompt_and_hint_cover_993_visibility_and_silent_sync(tmp_path: Path):
    """AC-4：三处 system_prompt 与两处 state_summary_hint 成对写透聊天不可见规则、操作静默同步与秒答规则，并通过发布包硬守卫。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    p_agent = site["agent"]["system_prompt"]
    p_site = site["site_agent"]["system_prompt"]
    assert p_agent == p_site == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000, f"system_prompt 超长: {len(SITE_AGENT_SYSTEM_PROMPT)}"

    for must in (
        "用户看不到你的聊天窗口",
        "不带 [say] 等于没说",
        "静默同步",
        "保持沉默",
        "我先查一下页面状态",
        "听提示/读一遍",
        "act/q/btns",
    ):
        assert must in SITE_AGENT_SYSTEM_PROMPT, f"system_prompt 缺少 #993 关键规则: {must}"

    hint_a = site["agent"]["state_summary_hint"]
    hint_s = site["site_agent"]["state_summary_hint"]
    assert hint_a == hint_s and len(hint_a) <= 500
    for must_h in ("用户看不到普通聊天", "[say]", "静默操作事件", "先查状态"):
        assert must_h in hint_a, f"state_summary_hint 缺少 #993 关键提示: {must_h}"

    manifest = build_manifest(image="ghcr.io/acmol/kids-island-backend:deadbeef", mode="full")
    zpath = write_zip(manifest, tmp_path / "site993.zip")
    rep = verify_zip_bundle(zpath)
    assert rep["ok"] is True, rep
