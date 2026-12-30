"""目标 #1035 专项回归与安全测试：
1. stage_eval（后端兼容端点 + game-sessions/taint）触发 tainted_by_ai=True 时返回结构化 score_tainted / game_session_id / keep_score_available / keep_score_hint（只读与 demo 分别精准区分）；
2. keep_score_after_js_inject 通关前预开启保分资格（keep_score_armed）→ 孩子独立通关自动结星（awarded_js_keep_score）→ 家长看板标红留痕与幂等防重发；
3. 安全红线：预开启保分后若再次发生写操作 JS 注入自动撤销预授权（防先保后作弊）；demo 局 409、错 ack 400、短 reason 400、家长暂停 AI 发星拦截、跨账号 404 隔离；
4. 切关后未传 game_session_id 调用 keep_score_after_js_inject 返回 400 session_not_js_injected，附清晰时机说明与 recent_js_injected_session 指针，且显式传原 game_session_id 可合规补保；
5. site.json 与 tonglu.py 系统提示词三处一致、预算零告警、keep_score_after_js_inject 工具描述与 schema 完整。
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.star_policy import CUSTOM_GAME_ACK, JS_INJECT_ACK
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest, validate_release_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"X-Supai-User": "alice-1035"}
BOB = {"X-Supai-User": "bob-1035"}


class _FakeClock:
    def __init__(self, ts: float = 1_800_000_000.0):
        self._ts = ts

    def advance(self, seconds: float = 0.0) -> None:
        self._ts += seconds

    def __call__(self):
        from datetime import datetime, timezone

        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


def _make_app(tmp_path: Path):
    clk = _FakeClock()
    s = Settings(
        db_path=tmp_path / "goal1035.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="sec-1035",
        allow_local_owner=False,
        ai_provider="none",
    )
    app = create_app(s, clock=clk)
    client = TestClient(app)
    pid = client.post("/api/profiles", json={"nickname": "迷宫宝"}, headers=ALICE).json()["id"]
    return client, pid, clk


def _unlock_parent(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    ch = client.post("/api/parent/challenge", headers=headers).json()
    a, b = [int(x.strip()) for x in ch["question"].split("=")[0].split("×")]
    tok = client.post("/api/parent/unlock", json={"challenge": ch["challenge"], "answer": a * b}, headers=headers).json()["parent_token"]
    return {**headers, "X-Parent-Token": tok}


def test_stage_eval_and_taint_return_structured_keep_score_hint(tmp_path: Path):
    """写操作 stage_eval 与 /game-sessions/taint 必须返回醒目结构化保分引导；只读不清分无提示；demo 局不可保分。"""
    client, pid, _ = _make_app(tmp_path)
    nav = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE)
    assert nav.status_code == 200, nav.text
    sid = nav.json()["game_session"]["session_id"]

    # 注册活跃前端
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-1035", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "block_maze"}},
        headers=ALICE,
    )

    # 1. 只读查询 -> score_tainted=False, keep_score_available=False, keep_score_hint=None
    r_ro = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "return {h: document.body.clientHeight};", "readonly": True, "wait_ms": 0},
        headers=ALICE,
    )
    assert r_ro.status_code == 200, r_ro.text
    d_ro = r_ro.json()
    assert d_ro["readonly"] is True
    assert d_ro["score_tainted"] is False
    assert d_ro["keep_score_available"] is False
    assert d_ro["keep_score_hint"] is None

    # 2. 写操作（模拟纯 CSS 调整 #program）-> score_tainted=True + 醒目 keep_score_hint + game_session_id
    r_wr = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "const p=document.getElementById('program'); if(p){p.style.maxHeight='240px';} return {ok:true};", "wait_ms": 0},
        headers=ALICE,
    )
    assert r_wr.status_code == 200, r_wr.text
    d_wr = r_wr.json()
    assert d_wr["readonly"] is False
    assert d_wr["tainted_by_ai"] is True
    assert d_wr["score_tainted"] is True
    assert d_wr["game_session_id"] == sid
    assert d_wr["keep_score_available"] is True
    assert d_wr["keep_score_tool"] == "keep_score_after_js_inject"
    assert "keep_score_after_js_inject" in (d_wr["keep_score_hint"] or "")
    assert "纯样式" in (d_wr["keep_score_hint"] or "")
    assert "切关前" in (d_wr["keep_score_hint"] or "")

    # /game-sessions/taint 直接调用同样返回结构化保分提示
    r_taint = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid, "taint_reason": "sandbox_js_injected", "detail": "css_fix"},
        headers=ALICE,
    )
    assert r_taint.status_code == 200
    dt = r_taint.json()
    assert dt["score_tainted"] is True and dt["keep_score_available"] is True and dt["game_session_id"] == sid
    assert "keep_score_after_js_inject" in (dt["keep_score_hint"] or "")

    # 3. 显式 demo 局 -> keep_score_available=False 且提示严禁保分
    nav_demo = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-02", "pack_id": "island"}, headers=ALICE)
    sid_demo = nav_demo.json()["game_session"]["session_id"]
    client.post("/api/agent/stage/demo-mode", json={"profile_id": pid, "enabled": True, "session_id": sid_demo}, headers=ALICE)
    r_demo_taint = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid_demo, "taint_reason": "sandbox_js_injected", "detail": "demo_eval"},
        headers=ALICE,
    )
    assert r_demo_taint.status_code == 200
    dd = r_demo_taint.json()
    assert dd["score_tainted"] is True
    assert dd["keep_score_available"] is False
    assert "严禁保分" in (dd["keep_score_hint"] or "")


def test_preclear_keep_score_arm_auto_settles_on_clear_and_revokes_on_second_inject(tmp_path: Path):
    """通关前纯样式修改立即调 keep_score_after_js_inject 预开启保分 → 通关自动得星 + 家长看板标红；二次注入自动撤销防先保后作弊。"""
    client, pid, clk = _make_app(tmp_path)

    # 场景 A：正常预开启保分 → 孩子独立 88 分（3/3题）通关 → 自动获 2 颗星 + 家长看板标红留痕 + 幂等防重发
    nav = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE)
    assert nav.status_code == 200
    sid = nav.json()["game_session"]["session_id"]
    taint = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid, "taint_reason": "sandbox_js_injected", "detail": "pure_css_height"},
        headers=ALICE,
    )
    assert taint.status_code == 200

    # 通关前（valid_questions=0）立即调 keep_score_after_js_inject -> 预开启保分资格（暂不提前发星）
    arm = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "game_session_id": sid,
            "keep_score": 2,
            "ack": JS_INJECT_ACK,
            "difficulty_tier": "L2_practice",
            "domain": "coding",
            "skill_tag": "maze_g3_cond_01",
            "title": "条件判断迷宫 1",
            "reason": "仅调整代码区滚动高度样式，未改题未降难，由孩子独立完成",
        },
        headers=ALICE,
    )
    assert arm.status_code == 200, arm.text
    ad = arm.json()
    assert ad["ok"] is True
    assert ad["armed"] is True
    assert ad["decision_status"] == "keep_score_armed"
    assert ad["awarded_stars"] == 0
    assert ad["total_stars"] == 0
    assert client.get(f"/api/profiles/{pid}", headers=ALICE).json()["stars"] == 0

    # 孩子独立游玩 35s 后 88 分（3/3题）通关 -> 自动结算获得 2 颗星！
    clk.advance(seconds=35)
    res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-g3-cond-01",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 88,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 35,
            "game_session_id": sid,
            "tainted_by_ai": True,
            "taint_reason": "sandbox_js_injected",
        },
        headers=ALICE,
    )
    assert res.status_code == 200, res.text
    rd = res.json()
    assert rd["stars_awarded"] == 2
    assert rd["total_stars"] == 2
    assert rd["decision_status"] == "awarded_js_keep_score"
    assert rd["keep_score_applied"] is True
    assert rd["flagged_for_parent"] is True

    # 幂等保护：再次调 keep_score_after_js_inject 不会双倍发星
    replay = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "game_session_id": sid,
            "keep_score": 2,
            "ack": JS_INJECT_ACK,
            "reason": "重复调用幂等保护验证",
        },
        headers=ALICE,
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert client.get(f"/api/profiles/{pid}", headers=ALICE).json()["stars"] == 2

    # 家长看板审计流水必须标红留痕 js_injected=True
    ph = _unlock_parent(client, ALICE)
    rep = client.get(f"/api/parent/profiles/{pid}/report", headers=ph).json()
    js_rows = [r for r in rep["star_ledger"] if r["source_type"] == "js_inject_keep_score" and r["decision_status"] == "awarded"]
    assert len(js_rows) == 1
    assert js_rows[0]["js_injected"] is True
    assert "含 JS 注入" in js_rows[0]["reason"]

    # 场景 B（安全红线）：预开启保分后若中途再次发生写操作注入 -> 自动撤销预授权，通关恢复默认清 0！
    clk.advance(seconds=120)
    nav2 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-02", "pack_id": "island"}, headers=ALICE)
    sid2 = nav2.json()["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid2, "taint_reason": "sandbox_js_injected", "detail": "css1"}, headers=ALICE)
    arm2 = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "game_session_id": sid2,
            "keep_score": 2,
            "ack": JS_INJECT_ACK,
            "domain": "coding",
            "skill_tag": "maze_g3_cond_02",
            "reason": "仅调整第一次样式布局高度",
        },
        headers=ALICE,
    )
    assert arm2.status_code == 200 and arm2.json()["armed"] is True

    # 随后发生第二次写操作注入 -> 必须自动撤销预授权
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid2, "taint_reason": "sandbox_js_injected", "detail": "second_mut"}, headers=ALICE)
    st_mid = client.get("/api/agent/state", params={"profile_id": pid}, headers=ALICE).json()
    assert st_mid["active_game_session"]["keep_score_armed"] is False

    clk.advance(seconds=35)
    res2 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-g3-cond-02",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 35,
            "game_session_id": sid2,
            "tainted_by_ai": True,
            "taint_reason": "sandbox_js_injected",
        },
        headers=ALICE,
    )
    assert res2.status_code == 200
    assert res2.json()["stars_awarded"] == 0
    assert res2.json()["decision_status"] == "default_zero_js_injected"
    assert client.get(f"/api/profiles/{pid}", headers=ALICE).json()["stars"] == 2


def test_post_switch_400_session_not_js_injected_clarity_and_security_guards(tmp_path: Path):
    """切关后未传 game_session_id 返回清晰的 400 session_not_js_injected 与上一局指针；显式传 game_session_id 可补保；安全边界全拦截。"""
    client, pid, clk = _make_app(tmp_path)

    # 1. 第 1 关 maze-g3-cond-01 被写注入且未保分通关
    nav1 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE)
    sid1 = nav1.json()["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid1, "taint_reason": "sandbox_js_injected", "detail": "css_scroll"}, headers=ALICE)
    clk.advance(seconds=35)
    r1 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "maze-g3-cond-01",
            "pack_id": "island",
            "domain": "coding",
            "template": "block_maze",
            "score": 88,
            "attempts": 4,
            "wrong_count": 0,
            "duration_sec": 35,
            "game_session_id": sid1,
            "tainted_by_ai": True,
            "taint_reason": "sandbox_js_injected",
        },
        headers=ALICE,
    )
    assert r1.status_code == 200 and r1.json()["stars_awarded"] == 0

    # 2. 切到第 2 关 maze-g3-cond-02（干净会话）后不传 game_session_id 调 keep_score_after_js_inject -> 400 附清晰说明与上一局指针
    nav2 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-02", "pack_id": "island"}, headers=ALICE)
    sid2 = nav2.json()["game_session"]["session_id"]
    assert sid2 != sid1

    r_err = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "keep_score": 2,
            "ack": JS_INJECT_ACK,
            "difficulty_tier": "L2_practice",
            "domain": "coding",
            "skill_tag": "maze_g3_cond_01",
            "reason": "仅调整了上一关代码区高度，孩子独立通关",
        },
        headers=ALICE,
    )
    assert r_err.status_code == 400, r_err.text
    det = r_err.json()["detail"]
    assert det["error"] == "session_not_js_injected"
    assert det["session_id"] == sid2
    assert "切到下一关前" in det["message"] or "切关前" in det["message"]
    assert "game_session_id" in det["message"]
    assert det["hint"]
    assert det["recent_js_injected_session"]["session_id"] == sid1
    assert det["recent_js_injected_session"]["lesson_id"] == "maze-g3-cond-01"

    # 3. 安全验证：Bob 越权尝试为 Alice 的 sid1 保分 -> 404
    r_bob = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "game_session_id": sid1,
            "keep_score": 2,
            "ack": JS_INJECT_ACK,
            "reason": "越权尝试保分测试",
        },
        headers=BOB,
    )
    assert r_bob.status_code == 404

    # 4. 安全验证：错 ack / 混用 CUSTOM_GAME_ACK / 过短 reason -> 400
    assert client.post(
        "/api/agent/stars/keep-score",
        json={"profile_id": pid, "game_session_id": sid1, "keep_score": 2, "ack": CUSTOM_GAME_ACK, "reason": "混用ack测试"},
        headers=ALICE,
    ).status_code == 400
    assert client.post(
        "/api/agent/stars/keep-score",
        json={"profile_id": pid, "game_session_id": sid1, "keep_score": 2, "ack": JS_INJECT_ACK, "reason": "太短"},
        headers=ALICE,
    ).status_code == 400

    # 5. 按提示显式传入 game_session_id=sid1 -> 合规补保成功获得 2 颗星！
    r_ok = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "game_session_id": sid1,
            "keep_score": 2,
            "ack": JS_INJECT_ACK,
            "difficulty_tier": "L2_practice",
            "domain": "coding",
            "skill_tag": "maze_g3_cond_01",
            "reason": "仅调整了代码区滚动高度样式，孩子独立通关",
        },
        headers=ALICE,
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["ok"] is True and r_ok.json()["awarded_stars"] == 2

    # 6. 纯干净局（已无未保分上一局）误调 -> 仍返回清晰 400 且无 recent_js_injected_session
    r_clean_err = client.post(
        "/api/agent/stars/keep-score",
        json={
            "profile_id": pid,
            "keep_score": 1,
            "ack": JS_INJECT_ACK,
            "reason": "对干净局误调保分接口测试",
        },
        headers=ALICE,
    )
    assert r_clean_err.status_code == 400
    det2 = r_clean_err.json()["detail"]
    assert det2["error"] == "session_not_js_injected"
    assert "recent_js_injected_session" not in det2
    assert "正确时机" in det2["message"]


def test_site_prompt_and_keep_score_tool_contract_within_budget(tmp_path: Path):
    """site.json 与 tonglu.py 系统提示词和工具定义同步更新且满足 #1002 预算与打包守卫。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    p1 = site["agent"]["system_prompt"]
    p2 = site["site_agent"]["system_prompt"]
    assert p1 == p2 == SITE_AGENT_SYSTEM_PROMPT
    assert len(p1) <= 3250, f"system_prompt 超过 3250 零告警预算: {len(p1)}"
    for tok in ("纯样式/排版/可读性修复", "keep_score_after_js_inject", "切关前", "game_session_id", "提前告知不计星", JS_INJECT_ACK):
        assert tok in p1, f"system_prompt 缺少关键引导词: {tok}"

    api_map = {a["name"]: a for a in site["api"]}
    ks = api_map["keep_score_after_js_inject"]
    assert 1 <= len(ks["summary"]) <= 300
    assert JS_INJECT_ACK in ks["desc"]
    assert "纯样式" in ks["desc"] and "切关前" in ks["desc"]
    assert "game_session_id" in ks["input_schema"]["properties"]
    assert "difficulty_tier" in ks["input_schema"]["properties"]

    manifest = build_manifest(image="ghcr.io/acmol/kids-island-backend:goal1035test", mode="full")
    assert validate_release_manifest(manifest) == []
    zpath = write_zip(manifest, tmp_path / "goal1035.zip")
    zrep = verify_zip_bundle(zpath)
    assert zrep["ok"] is True, zrep
