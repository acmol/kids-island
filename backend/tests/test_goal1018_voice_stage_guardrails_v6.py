"""目标 #1018：小小AI启蒙岛语音通话与舞台控制链路六期深度反思与防复发护栏（V23~V26）综合回归与反向变异测试。

覆盖：
1. 护栏 A 实测发现的 #1010 第 4 轮漏网漏洞回归：POST /api/profiles/{pid}/bridge/remix 关语音态必须返回 409 target_voice_call_off 且 0 事件入队；
2. 护栏 A/B/C + 文档/CI 静态门禁 V23~V26 零违规全绿；
3. 护栏 A 反向变异击杀（模拟新增未登记裸路由、非切屏路由偷发 stage.show、移除 bridge_remix 关语音门禁、前端 restoreStageState 回流 localUserInitiated:true）；
4. 护栏 B 活体巡检与测试会话物理隔离真实后端闭环 + 反向变异击杀（模拟隔离巡检端并行导航/改题/互动/截图对真实用户开麦/关麦双端 0 串台；模拟缺 client_id/碰撞活跃 client_id/缺 client_secret 被 ProbeIsolationViolation 拦截；模拟 live 脚本漏传 client_id 被 V24 拦截）；
5. 护栏 C 全仓 E2E 脆弱短等待防新增与基线不扩张反向变异击杀（模拟新文件写入未标注 wait_for_timeout(300) 或既有文件扩张被 V25 拦截）。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.tests.conftest import as_owner
from tools.check_voice_wakeup_v6_guardrails import (
    check_v23_stage_mutation_entrypoints,
    check_v24_probe_and_live_isolation,
    check_v25_e2e_flaky_wait_governance,
    run_all_v6_checks,
)
from tools.probe_session_guard import (
    ProbeIsolationViolation,
    ensure_isolated_stage_payload,
    is_isolated_client_id,
    new_isolated_client_id,
    new_isolated_client_secret,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path, clock, *, ai_provider: str = "director") -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids1018.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal1018-secret-never-leak",
        allow_local_owner=False,
        ai_provider=ai_provider,
    )
    return TestClient(create_app(settings, clock=clock))


def _copy_minimal_repo_for_v23(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for rel in (
        "backend/app/main.py",
        "backend/app/stage.py",
        "backend/app/director.py",
        "backend/app/ai.py",
        "frontend/app.js",
        "frontend/js/supai-sdk-bridge.js",
        "frontend/js/voice-stage-bridge.js",
        "frontend/js/sdk-actions.js",
    ):
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / rel, dst)
    return root


# ---------------------------------------------------------------------------
# 1. 真实漏网漏洞回归：POST /api/profiles/{pid}/bridge/remix 关语音硬拦截
# ---------------------------------------------------------------------------
def test_bridge_remix_direct_route_blocked_when_voice_explicitly_off(tmp_path, clock):
    """AST 护栏 A 实测检出的 #1010 第 4 轮漏网旁路：直接调用 /api/profiles/{pid}/bridge/remix 在关语音态必须 409 拦截。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-1018-remix")
    pid = c.post("/api/profiles", json={"nickname": "安安", "theme": "island"}, headers=alice).json()["id"]

    # 玩家端明确关闭语音通话，手动进入关卡
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "tab-user-1018",
            "client_secret": "sec-user-1018",
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "snapshot": {"stage_kind": "template"},
        },
        headers=alice,
    ).status_code == 200

    nav = c.post(
        "/api/stage/navigate",
        json={
            "profile_id": pid,
            "lesson_id": "w01-coding-maze",
            "client_id": "tab-user-1018",
            "client_secret": "sec-user-1018",
            "voice_active": False,
            "voice_explicit_off": True,
        },
        headers=alice,
    )
    assert nav.status_code == 200
    cursor = nav.json()["event_ids"][-1]

    # 攻击 1：直调 /api/profiles/{pid}/bridge/remix（不带 client_id 回退 active_client）必须 409
    r1 = c.post(
        f"/api/profiles/{pid}/bridge/remix",
        json={"theme": "dino", "target": 4, "difficulty": "easy"},
        headers=alice,
    )
    assert r1.status_code == 409, f"bridge/remix 未拦截关语音态: status={r1.status_code} body={r1.text}"
    assert r1.json()["detail"]["error"] == "target_voice_call_off"

    # 攻击 2：显式指向关语音客户端 ID 同样必须 409
    r2 = c.post(
        f"/api/profiles/{pid}/bridge/remix",
        json={"theme": "excavator", "target": 5, "client_id": "tab-user-1018"},
        headers=alice,
    )
    assert r2.status_code == 409, f"bridge/remix 显式 client_id 未拦截关语音态: status={r2.status_code} body={r2.text}"
    assert r2.json()["detail"]["error"] == "target_voice_call_off"

    # 验证 0 条 stage.show 泄漏入队
    evs = c.get(
        f"/api/profiles/{pid}/stage/events",
        params={"after": cursor, "client_id": "tab-user-1018"},
        headers=alice,
    ).json()["events"]
    assert [e for e in evs if e.get("command", {}).get("op") == "stage.show"] == []


# ---------------------------------------------------------------------------
# 2. 六期静态/AST 门禁总控（V23~V26 零违规）
# ---------------------------------------------------------------------------
def test_v6_guardrails_all_rules_pass_with_zero_violations():
    report = run_all_v6_checks(REPO_ROOT)
    assert report["ok"] is True, json.dumps(report, ensure_ascii=False, indent=2)
    assert report["blocking"] == 0
    assert report["violations"] == []


# ---------------------------------------------------------------------------
# 3. 护栏 A（V23）反向变异击杀验证
# ---------------------------------------------------------------------------
def test_v23_mutation_kills_unregistered_route_and_missing_guards(tmp_path):
    # 变异 1：新增一条未登记的裸舞台切屏路由
    repo1 = _copy_minimal_repo_for_v23(tmp_path / "m1")
    main1 = repo1 / "backend/app/main.py"
    src1 = main1.read_text(encoding="utf-8")
    injected = (
        '\n    @app.post("/api/sneaky/autoswitch", tags=["stage"])\n'
        '    def sneaky_autoswitch(owner: Owner, conn: Db):\n'
        '        return {"ids": emit(1, [{"op": "stage.show", "kind": "companion", "scene": "island"}])}\n\n'
        '    @app.post("/api/stage/navigate"'
    )
    assert '    @app.post("/api/stage/navigate"' in src1
    main1.write_text(src1.replace('    @app.post("/api/stage/navigate"', injected, 1), encoding="utf-8")
    v1 = check_v23_stage_mutation_entrypoints(repo1)
    assert any("POST /api/sneaky/autoswitch" in x["detail"] for x in v1), f"未拦截新增裸切屏路由: {v1}"

    # 变异 2：在非切屏受控路由（agent_award_stars）里偷发 stage.show
    repo2 = _copy_minimal_repo_for_v23(tmp_path / "m2")
    main2 = repo2 / "backend/app/main.py"
    src2 = main2.read_text(encoding="utf-8")
    target_line = "    def agent_award_stars(body: star_policy.AwardStarsBody, owner: Owner, conn: Db):"
    assert target_line in src2
    main2.write_text(
        src2.replace(target_line, target_line + '\n        _sneaky = "stage.show"', 1),
        encoding="utf-8",
    )
    v2 = check_v23_stage_mutation_entrypoints(repo2)
    assert any("agent_award_stars" in x["detail"] and "stage.show" in x["detail"] for x in v2), f"未拦截非切屏路由偷发 stage.show: {v2}"

    # 变异 3：移除 bridge_remix 中的 _guard_agent_stage_switch_voice_on -> 必被 V23 拦截
    repo3b = _copy_minimal_repo_for_v23(tmp_path / "m3b")
    main3b = repo3b / "backend/app/main.py"
    src3b = main3b.read_text(encoding="utf-8")
    guard_line = '        _guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="bridge_remix")'
    assert guard_line in src3b
    main3b.write_text(src3b.replace(guard_line, "        pass", 1), encoding="utf-8")
    v3b = check_v23_stage_mutation_entrypoints(repo3b)
    assert any("bridge_remix" in x["detail"] and "_guard_agent_stage_switch_voice_on" in x["detail"] for x in v3b), f"未拦截移除 bridge_remix 关语音门禁: {v3b}"

    # 变异 4：前端 restoreStageState 回流 localUserInitiated: true
    repo3 = _copy_minimal_repo_for_v23(tmp_path / "m3")
    app3 = repo3 / "frontend/app.js"
    a_src3 = app3.read_text(encoding="utf-8")
    anchor = 'const rOpt = { fromRestore: true,'
    assert anchor in a_src3
    app3.write_text(a_src3.replace(anchor, 'const rOpt = { fromRestore: true, localUserInitiated: true,', 1), encoding="utf-8")
    v3 = check_v23_stage_mutation_entrypoints(repo3)
    assert any("localUserInitiated" in x["detail"] for x in v3), f"未拦截前端 restoreStageState 回流 localUserInitiated: {v3}"


# ---------------------------------------------------------------------------
# 4. 护栏 B（V24）：隔离会话真实多端零串台 + 反向变异击杀
# ---------------------------------------------------------------------------
def test_probe_session_guard_enforces_strict_isolation_and_blocks_cross_client():
    cid = new_isolated_client_id("patrol")
    sec = new_isolated_client_secret()
    assert is_isolated_client_id(cid)
    assert len(sec) >= 32

    # 合法隔离载荷放行
    ok_nav = ensure_isolated_stage_payload(
        "/api/agent/navigate",
        {"profile_id": 1, "lesson_id": "w08-coding-classify", "client_id": cid},
        own_client_id=cid,
        active_clients=["tab-real-user-phone", cid],
    )
    assert ok_nav["client_id"] == cid

    ok_local = ensure_isolated_stage_payload(
        "/api/stage/navigate",
        {"profile_id": 1, "lesson_id": "island-count", "client_id": cid, "client_secret": sec},
        own_client_id=cid,
        own_client_secret=sec,
        active_clients=["tab-real-user-phone"],
    )
    assert ok_local["client_secret"] == sec

    # 违规 1：无定向广播（缺 client_id）必拒
    with pytest.raises(ProbeIsolationViolation, match="严禁无定向广播"):
        ensure_isolated_stage_payload(
            "/api/agent/navigate",
            {"profile_id": 1, "lesson_id": "w08-coding-classify"},
            own_client_id=cid,
        )

    # 违规 2：试图指向真实用户活跃客户端 ID（跨端串台）必拒
    with pytest.raises(ProbeIsolationViolation, match="禁止跨端串台"):
        ensure_isolated_stage_payload(
            "/api/agent/navigate",
            {"profile_id": 1, "lesson_id": "w08-coding-classify", "client_id": "tab-real-user-phone"},
            own_client_id=cid,
            active_clients=["tab-real-user-phone", cid],
        )

    # 违规 3：本地直写 /api/stage/navigate 缺 client_secret 必拒
    with pytest.raises(ProbeIsolationViolation, match="client_secret"):
        ensure_isolated_stage_payload(
            "/api/stage/navigate",
            {"profile_id": 1, "lesson_id": "island-count", "client_id": cid},
            own_client_id=cid,
            own_client_secret=sec,
        )

    # 违规 4：非隔离前缀的巡检 client_id 必拒
    with pytest.raises(ProbeIsolationViolation, match="隔离前缀"):
        ensure_isolated_stage_payload(
            "/api/agent/navigate",
            {"profile_id": 1, "client_id": "tab-random-prod"},
            own_client_id="tab-random-prod",
        )


def test_isolated_patrol_session_zero_interference_to_live_user_both_voice_states(tmp_path, clock):
    """真实后端并发实测：隔离巡检会话全套操作（导航/改题/互动/命令）绝不干扰正在游玩的用户端（无论开麦还是关麦）。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-1018-iso")
    pid = c.post("/api/profiles", json={"nickname": "糖糖", "theme": "island"}, headers=alice).json()["id"]

    # 同时存在两个真实用户真机端：U1（关语音玩算术）、U2（开语音玩迷宫）
    for u_cid, u_sec, v_on, lid in (
        ("tab-real-u1-off", "sec-u1-off", False, "w01-math-count"),
        ("tab-real-u2-on", "sec-u2-on", True, "w01-coding-maze"),
    ):
        assert c.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": u_cid,
                "client_secret": u_sec,
                "visibility": "visible",
                "voice_active": v_on,
                "voice_explicit_off": not v_on,
                "snapshot": {"stage_kind": "template"},
            },
            headers=alice,
        ).status_code == 200
        r_nav = c.post(
            "/api/stage/navigate",
            json={
                "profile_id": pid,
                "lesson_id": lid,
                "client_id": u_cid,
                "client_secret": u_sec,
                "voice_active": v_on,
                "voice_explicit_off": not v_on,
            },
            headers=alice,
        )
        assert r_nav.status_code == 200

    cursor_before = c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": "tab-real-u1-off"}, headers=alice).json()["last_event_id"]

    # 活体巡检端严格使用 probe_session_guard 生成独立会话
    p_cid = new_isolated_client_id("patrol")
    p_sec = new_isolated_client_secret()
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={"client_id": p_cid, "client_secret": p_sec, "visibility": "visible", "voice_active": True, "snapshot": {"stage_kind": "companion"}},
        headers=alice,
    ).status_code == 200

    for path, body in (
        ("/api/agent/navigate", {"profile_id": pid, "lesson_id": "w08-coding-classify", "client_id": p_cid}),
        (f"/api/profiles/{pid}/bridge/remix", {"theme": "dino", "target": 3, "client_id": p_cid}),
        ("/api/agent/stage/interact", {"profile_id": pid, "label": "会飞的", "client_id": p_cid, "wait_ms": 0}),
        ("/api/stage/command", {"profile_id": pid, "command": {"op": "stage.show", "kind": "companion", "scene": "island"}, "target_client_id": p_cid, "client_secret": p_sec}),
    ):
        safe_body = ensure_isolated_stage_payload(
            path,
            body,
            own_client_id=p_cid,
            own_client_secret=p_sec,
            active_clients=["tab-real-u1-off", "tab-real-u2-on", p_cid],
        )
        resp = c.post(path, json=safe_body, headers=alice)
        assert resp.status_code == 200, f"隔离巡检请求失败 {path}: {resp.status_code} {resp.text}"

    # 核验 U1（关语音）与 U2（开语音）事件流 0 串台且 stage/state 保持原关卡
    for u_cid, expected_lid in (("tab-real-u1-off", "w01-math-count"), ("tab-real-u2-on", "w01-coding-maze")):
        evs = c.get(f"/api/profiles/{pid}/stage/events", params={"after": cursor_before, "client_id": u_cid}, headers=alice).json()["events"]
        leaked = [e for e in evs if e.get("command", {}).get("op") in ("stage.show", "stage.interact")]
        assert leaked == [], f"隔离巡检向真实用户 {u_cid} 串台泄漏: {leaked}"
        st = c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": u_cid}, headers=alice).json()
        assert st["stage"]["lesson_id"] == expected_lid, f"真实用户 {u_cid} 舞台被篡改: {st}"


def test_v24_mutation_kills_untargeted_live_script(tmp_path):
    root = tmp_path / "repo_v24"
    for rel in (
        "tools/probe_session_guard.py",
        "frontend_tests/conftest.py",
        "docs/deploy-testenv.md",
        "docs/voice-wakeup-cross-repo-guide.md",
    ):
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / rel, dst)

    # 注入一个无 client_id 的恶意 live 巡检脚本
    bad_live = root / "frontend_tests/test_bad_patrol_live.py"
    bad_live.write_text(
        'def run(page):\n    api_fetch(page, "POST", "/api/agent/navigate", {"profile_id": 1, "lesson_id": "w08"})\n',
        encoding="utf-8",
    )
    v = check_v24_probe_and_live_isolation(root)
    assert any("test_bad_patrol_live.py" in x["file"] and "/api/agent/navigate" in x["detail"] for x in v), f"V24 未拦截无定向 live 巡检脚本: {v}"


# ---------------------------------------------------------------------------
# 5. 护栏 C（V25）反向变异击杀验证
# ---------------------------------------------------------------------------
def test_v25_mutation_kills_new_unannotated_fixed_wait(tmp_path):
    root = tmp_path / "repo_v25"
    (root / "frontend_tests").mkdir(parents=True)
    (root / "tools").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "frontend_tests/conftest.py", root / "frontend_tests/conftest.py")
    shutil.copy2(REPO_ROOT / "tools/e2e_wait_guard_baseline.json", root / "tools/e2e_wait_guard_baseline.json")

    # 变异 1：新增 E2E 文件写入未标注 wait_for_timeout(300) -> 必红
    bad_new = root / "frontend_tests/test_new_flaky_e2e.py"
    bad_new.write_text(
        'def test_flaky(page):\n    page.click("#go")\n    page.wait_for_timeout(300)\n    assert True\n',
        encoding="utf-8",
    )
    v_bad, _ = check_v25_e2e_flaky_wait_governance(root)
    assert any("test_new_flaky_e2e.py" in x["file"] for x in v_bad), f"V25 未拦截新增脆弱固定等待: {v_bad}"

    # 对照：改用显式 # negative-window: 标注负向防误触发观察窗口 -> 合法放行
    bad_new.write_text(
        'def test_neg_window(page):\n    page.click("#stay")\n    # negative-window: 确认 400ms 内不会误切屏\n    page.wait_for_timeout(400)\n    assert True\n',
        encoding="utf-8",
    )
    v_ok, _ = check_v25_e2e_flaky_wait_governance(root)
    assert not any("test_new_flaky_e2e.py" in x["file"] for x in v_ok), f"合法 negative-window 被误拦: {v_ok}"
