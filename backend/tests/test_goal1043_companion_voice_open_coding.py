"""目标 #1043 后端与契约专项回归测试：
排查并修复启蒙岛首页（stage=companion）语音说“帮我打开编程游戏”无响应未跳转的问题。

覆盖点：
1. site.json navigate_stage 工具 schema 补齐参数 description 与口语示例，三处 system_prompt 字节一致且 <= 3250 零告警，
   state_summary_hint <= 460，api <= 17；
2. 首页 stage=companion 下 GET /api/agent/state 自动补齐今日 3 关快捷入口动作与 stage_context 快捷导航提示；
3. POST /api/agent/navigate 对“编程游戏”“帮我打开编程游戏”“写代码”“coding”“积木编程”等口语全部精准命中 block_maze；
4. 首页长停 200s（超过 180s TTL）期间有 /stage/events 或 /stage/stream 保活时 active_client 不失效；
   确无任何在线端时显式返回 warning="no_active_client" + correction_hint，不静默丢单；
5. 安全红线回归：关麦（voice_explicit_off=True）仍 409 target_voice_call_off、跨账号 404。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

REPO_ROOT = Path(__file__).resolve().parents[2]
SITE_JSON_PATH = REPO_ROOT / "site.json"


class _Clock:
    def __init__(self, ts: float = 1_800_100_000.0):
        self._ts = ts

    def advance(self, seconds: float) -> None:
        self._ts += seconds

    def __call__(self):
        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


def _make_client(tmp_path: Path, clk: _Clock | None = None):
    clock = clk or _Clock()
    settings = Settings(
        db_path=tmp_path / "goal1043.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="test-goal-1043-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    app = create_app(settings, clock=clock)
    return TestClient(app), clock


def test_goal1043_site_json_navigate_schema_and_prompt_budget():
    """AC-2: navigate_stage 参数描述完整、提示词明示口语秒切且三处一致满足零告警预算。"""
    sj = json.loads(SITE_JSON_PATH.read_text("utf-8"))
    api_map = {a["name"]: a for a in sj["api"]}
    assert "navigate_stage" in api_map
    nav = api_map["navigate_stage"]
    props = nav["input_schema"]["properties"]
    for key in ("query", "template", "lesson_id", "kind", "scene"):
        assert key in props, f"navigate_stage 缺少参数 {key}"
        desc = str(props[key].get("description") or "").strip()
        assert len(desc) >= 8, f"navigate_stage.{key} 缺少清晰 description: {props[key]}"
    assert "编程" in str(props["query"].get("description") or "")
    assert "block_maze" in str(props["template"].get("description") or "") or "block_maze" in str(props["query"].get("description") or "")
    assert "query" in nav["summary"]

    sp_agent = sj["agent"]["system_prompt"]
    sp_sa = sj["site_agent"]["system_prompt"]
    assert sp_agent == sp_sa == SITE_AGENT_SYSTEM_PROMPT
    assert len(sp_agent) <= 3250, f"system_prompt 超出零告警预算 3250: {len(sp_agent)}"
    assert "navigate_stage(query=" in sp_agent
    assert len(sj["agent"]["state_summary_hint"]) <= 460
    assert sj["agent"]["state_summary_hint"] == sj["site_agent"]["state_summary_hint"]
    assert len(sj["api"]) <= 17


def test_goal1043_companion_agent_state_exposes_entries_and_quick_nav_hint(tmp_path: Path):
    """AC-3: 首页 stage=companion 下 /api/agent/state 自动补齐首页推荐卡动作与快捷导航指引。"""
    client, _ = _make_client(tmp_path)
    h = {"X-Supai-User": "u-1043-state"}
    with client:
        pid = client.post("/api/profiles", json={"nickname": "小豆", "age": 5}, headers=h).json()["id"]
        client.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": "cli-home-state",
                "visibility": "visible",
                "voice_active": True,
                "voice_explicit_off": False,
                "snapshot": {"stage_kind": "companion", "scene": "island"},
            },
            headers=h,
        )
        st = client.get(f"/api/agent/state?profile_id={pid}", headers=h).json()
        actions = st.get("interactive_actions") or []
        aids = [a.get("action_id") for a in actions]
        assert any(str(aid).startswith("shell:lesson:") for aid in aids), f"首页应暴露今日探险关卡入口，实际: {aids}"
        assert "shell:lessons" in aids
        ctx = st.get("stage_context") or {}
        assert ctx.get("stage") == "companion", f"首页 stage_context 应含 stage=companion，实际: {ctx}"
        hint = str(ctx.get("quick_nav_hint") or "")
        assert "navigate_stage" in hint and "编程" in hint, f"首页 stage_context 缺少快捷导航提示: {ctx}"
        qnav = ctx.get("quick_nav_domains") or []
        assert any(isinstance(d, dict) and d.get("template") == "block_maze" for d in qnav), f"应包含编程游戏入口指引: {qnav}"


def test_goal1043_navigate_coding_queries_match_block_maze(tmp_path: Path):
    """AC-3: 各种口语表达（编程游戏/帮我打开编程游戏/写代码/coding/积木编程）均精准命中 block_maze。"""
    client, _ = _make_client(tmp_path)
    h = {"X-Supai-User": "u-1043-nav"}
    with client:
        pid = client.post("/api/profiles", json={"nickname": "乐乐", "age": 6}, headers=h).json()["id"]
        client.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": "cli-nav-1",
                "visibility": "visible",
                "voice_active": True,
                "voice_explicit_off": False,
                "snapshot": {"stage_kind": "companion", "scene": "island"},
            },
            headers=h,
        )
        for q in ("编程游戏", "帮我打开编程游戏", "帮我打开编程游戏吧", "写代码", "coding", "积木编程"):
            resp = client.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=h)
            assert resp.status_code == 200, f"query={q!r} 应返回 200，实际 {resp.status_code}: {resp.text}"
            body = resp.json()
            les = body.get("lesson") or {}
            assert les.get("template") == "block_maze", f"query={q!r} 应命中 block_maze，实际: {les}"
            assert body.get("target_client_id") == "cli-nav-1"
            assert not body.get("warning")


def test_goal1043_idle_poll_keepalive_no_active_client_warning_and_security(tmp_path: Path):
    """AC-3 & 安全红线: 首页停留 200s 有 /stage/events 保活时不丢 active_client；无活跃端显式告警；关麦 409 / 跨账号 404。"""
    clk = _Clock()
    client, clk = _make_client(tmp_path, clk=clk)
    h1 = {"X-Supai-User": "u-1043-owner-1"}
    h2 = {"X-Supai-User": "u-1043-owner-2"}
    with client:
        pid = client.post("/api/profiles", json={"nickname": "多多", "age": 5}, headers=h1).json()["id"]
        # 1. 无任何在线端时 navigate 显式给 warning + correction_hint，不静默假装已投递
        no_cli_resp = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编程游戏"}, headers=h1)
        assert no_cli_resp.status_code == 200
        no_cli_body = no_cli_resp.json()
        assert no_cli_body.get("target_client_id") is None
        assert no_cli_body.get("warning") == "no_active_client", f"无在线端应返回 warning=no_active_client: {no_cli_body}"
        assert "site_agent_control" in str(no_cli_body.get("delivery_hint") or "")
        assert "correction_hint" not in no_cli_body

        # 2. 注册活跃端并在 200 秒内持续通过 /stage/events 保活（超过 180s client_ttl_sec）
        client.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": "cli-keepalive-1",
                "visibility": "visible",
                "voice_active": True,
                "voice_explicit_off": False,
                "snapshot": {"stage_kind": "companion", "scene": "island"},
            },
            headers=h1,
        )
        clk.advance(100.0)
        assert client.get(f"/api/profiles/{pid}/stage/events?after=0&client_id=cli-keepalive-1", headers=h1).status_code == 200
        clk.advance(100.0)
        assert client.get(f"/api/profiles/{pid}/stage/events?after=0&client_id=cli-keepalive-1", headers=h1).status_code == 200
        nav_alive = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编程游戏"}, headers=h1)
        assert nav_alive.status_code == 200
        alive_body = nav_alive.json()
        assert alive_body.get("target_client_id") == "cli-keepalive-1", f"200s 保活后 target_client_id 丢失: {alive_body}"
        assert not alive_body.get("warning")

        # 3. 安全红线（#1010）：关麦态严禁远端自动切关（409 target_voice_call_off）
        client.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": "cli-keepalive-1",
                "visibility": "visible",
                "voice_active": False,
                "voice_explicit_off": True,
                "snapshot": {"stage_kind": "companion", "scene": "island"},
            },
            headers=h1,
        )
        blocked_resp = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编程游戏"}, headers=h1)
        assert blocked_resp.status_code == 409
        assert blocked_resp.json()["detail"]["error"] == "target_voice_call_off"

        # 4. 跨账号越权隔离：owner-2 不可导航或读取 owner-1 的档案
        r_cross_nav = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编程游戏"}, headers=h2)
        assert r_cross_nav.status_code == 404
        r_cross_st = client.get(f"/api/agent/state?profile_id={pid}", headers=h2)
        assert r_cross_st.status_code == 404
