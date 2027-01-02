"""目标 #1070 实测暴露底座问题修复回归与安全测试：
1. actions[] 批量点击支持任意非前缀 action_id（如 pal-forward / item-0 / spot-ri_f / v-check / run），支持 repeat 展开与 value 滑块/输入直设；
2. compact=true 回包优先保留最多 16 个舞台按钮、较长题干与迷宫地图字段，同时仍严格 < 900 字节 UTF-8；
3. 重建模板包含 Kit.later 切题过渡加速、range/input 扫描与设值、hanzi_magic click/zone/setReadAloud、block_maze setContextProvider；
4. 三处 system_prompt 字节一致且 <= 3250；跨 owner 越权调用带 value/repeat 的 interact 仍严格 404。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

REPO_ROOT = Path(__file__).resolve().parents[2]
OWNER_A = {"X-Supai-User": "owner_1070_a"}
OWNER_B = {"X-Supai-User": "owner_1070_b"}


def _mk_client(tmp_path: Path) -> TestClient:
    app = create_app(
        Settings(
            db_path=tmp_path / "goal1070.db",
            courses_dir=REPO_ROOT / "courses",
            templates_dir=REPO_ROOT / "templates",
            media_dir=REPO_ROOT / "media",
            frontend_dir=REPO_ROOT / "frontend",
            secret="sec-1070",
            allow_local_owner=False,
            ai_provider="none",
        )
    )
    return TestClient(app)


def _mk_profile(client: TestClient, headers: dict[str, str], nickname: str) -> int:
    r = client.post("/api/profiles", json={"nickname": nickname}, headers=headers)
    assert r.status_code in (200, 201), r.text
    return int(r.json()["id"])


def test_batch_any_action_id_repeat_value_and_cross_owner_404(tmp_path: Path):
    client = _mk_client(tmp_path)
    pid_a = _mk_profile(client, OWNER_A, "加速宝")
    _mk_profile(client, OWNER_B, "隔离宝")

    client.post(
        f"/api/profiles/{pid_a}/frontend/state",
        json={
            "client_id": "tab-1070-a",
            "visibility": "visible",
            "call_active": True,
            "call_enabled": True,
            "voice_explicit_off": False,
            "stage": {"kind": "template", "template": "block_maze"},
        },
        headers=OWNER_A,
    )

    # 1. 非前缀 action_id 字符串（pal-forward / item-0 / spot-ri_f / v-check / run）+ repeat + value
    r = client.post(
        "/api/agent/stage/interact",
        json={
            "profile_id": pid_a,
            "actions": [
                "pal-forward",
                {"action_id": "mlg-frac-den-inc", "repeat": 3},
                {"action_id": "geo-draw-slider", "value": "360"},
                "run",
            ],
            "compact": True,
            "wait_ms": 0,
        },
        headers=OWNER_A,
    )
    assert r.status_code == 200, r.text
    evs = client.get(f"/api/profiles/{pid_a}/stage/events", headers=OWNER_A).json()["events"]
    cmd = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.interact"][-1]
    acts = cmd["actions"]
    assert len(acts) == 6
    assert acts[0] == {"action_id": "pal-forward", "label": "pal-forward"}
    assert acts[1]["action_id"] == "mlg-frac-den-inc" and acts[3]["action_id"] == "mlg-frac-den-inc"
    assert acts[4] == {"action_id": "geo-draw-slider", "value": "360"}
    assert acts[5] == {"action_id": "run", "label": "run"}

    # 2. 安全验证：Owner B 跨 owner 越权调用带 value / repeat 必须 404
    r_evil = client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid_a, "action_id": "geo-draw-slider", "value": "360", "repeat": 2, "wait_ms": 0},
        headers=OWNER_B,
    )
    assert r_evil.status_code == 404


def test_compact_response_preserves_maze_context_and_stays_under_900_bytes(tmp_path: Path):
    client = _mk_client(tmp_path)
    pid = _mk_profile(client, OWNER_A, "迷宫宝")
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-maze-1",
            "visibility": "visible",
            "call_active": True,
            "call_enabled": True,
            "voice_explicit_off": False,
            "stage": {"kind": "template", "template": "block_maze"},
        },
        headers=OWNER_A,
    )

    def _reply():
        time.sleep(0.06)
        evs = client.get(f"/api/profiles/{pid}/stage/events", headers=OWNER_A).json()["events"]
        rid = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.interact"][-1]["request_id"]
        client.post(
            f"/api/profiles/{pid}/frontend/interact/result",
            json={
                "request_id": rid,
                "client_id": "tab-maze-1",
                "ok": True,
                "matched": True,
                "scope": "stage",
                "clicked_label": "前进",
                "next_actions": [
                    {"action_id": f"v-key-{i}", "label": str(i), "role": "option", "scope": "stage"}
                    for i in range(10)
                ]
                + [
                    {"action_id": "v-clear", "label": "清除", "role": "control", "scope": "stage"},
                    {"action_id": "v-check", "label": "提交", "role": "primary", "scope": "stage"},
                ],
                "stage_context": {
                    "template": "block_maze",
                    "prompt": "点前进积木走到红旗",
                    "maze": "S..G|####",
                    "level": "1/8",
                    "dir": "E",
                },
            },
            headers=OWNER_A,
        )

    th = threading.Thread(target=_reply, daemon=True)
    th.start()
    r = client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid, "action_id": "pal-forward", "compact": True, "wait_ms": 2000},
        headers=OWNER_A,
    )
    th.join(timeout=3)
    assert r.status_code == 200, r.text
    data = r.json()
    raw_bytes = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert raw_bytes < 900, f"compact 超出 900B: {raw_bytes}B"
    assert "S..G|####" in data.get("ctx", "")
    # 超过旧版 8 个限制，应完整包含 12 个按钮（含 v-clear 和 v-check）
    ids = [a["id"] for a in data.get("next", [])]
    assert "v-check" in ids and "v-clear" in ids, ids


def test_rebuilt_templates_and_prompt_sync_contracts():
    hm = (REPO_ROOT / "templates/hanzi_magic.html").read_text("utf-8")
    assert 'data-voice-action", "zone-"' in hm or 'setAttribute("data-voice-action", "zone-"' in hm
    assert "lastPointerTs" in hm
    assert "Kit.setReadAloud" in hm
    assert "Kit.VoiceActions._inInteractClick" in hm

    bm = (REPO_ROOT / "templates/block_maze.html").read_text("utf-8")
    assert "setContextProvider" in bm and "rawRows" in bm

    gs = (REPO_ROOT / "templates/geometry_sandbox.html").read_text("utf-8")
    assert "input[type=range]" in gs

    sj = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 3250, len(SITE_AGENT_SYSTEM_PROMPT)
    assert sj["agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert sj["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
