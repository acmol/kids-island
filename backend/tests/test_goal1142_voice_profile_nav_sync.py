"""目标 #1142 回归单测（基于 Task #3194 2027-01-01 09:48~10:01 UTC 真实日志事件序列回放）：
1. 多孩切档路由：profile 1 关语音 + 打开家长区 -> 切到 profile 2 并关家长区 + 重开语音后，
   不传 profile_id 调用 get_stage_state / navigate_stage / list_lessons 必须自动命中活跃档案 profile 2，
   且同一 client_id 必须从旧档案 profile 1 的 StateBridge 与 FrontendBridgeHub 原子摘除；
2. 语音重开乱序防护：client_seq 较小的旧 voice_call_off 晚到时不得覆写较新的 voice_call_on；
3. 家长区切课透明反馈：活跃端停留在 parent_private 时 navigate_stage 返回结构化 409 target_parent_private_open
   （带可读提示且绝不误报 target_voice_call_off），关闭家长区后立即放行 200；
4. 选课抽屉/常规状态切课：多孩切档后调用 navigate_stage(lesson_id="hanzi-blocks-huiyi") 广播到活跃档案 profile 2；
5. 安全红线（#1010）与跨账号隔离：真正显式关语音仍严格 409 target_voice_call_off；不同 owner 共用 client_id 互不影响。
"""
from __future__ import annotations

import time


def _mk_profile(client, headers, nickname: str) -> int:
    r = client.post("/api/profiles", json={"nickname": nickname, "theme": "island"}, headers=headers)
    assert r.status_code in (200, 201), r.text
    return int(r.json()["id"])


def test_real_incident_replay_multi_profile_switch_resolves_active_profile_and_detaches_old(client, alice):
    """完整回放 2027-01-01 09:48~10:01 UTC 线上故障：
    profile 1(小探险家) voice_call_off + parent_private -> 新建并切换 profile 2(七喜) -> 关家长区 + voice_call_on ->
    不传 profile_id 调 get_stage_state / navigate_stage(w09-math-add) / navigate_stage(hanzi-blocks-huiyi)。
    """
    pid1 = _mk_profile(client, alice, "小探险家")
    pid2 = _mk_profile(client, alice, "七喜")
    cid = "tab-myck6qzb-ow3a6q"
    csec = "sec-incident-1142-replay"

    # 1) 09:48:12~09:48:54：用户在 profile 1 下关闭通话并打开家长看板
    r_off = client.post(
        f"/api/profiles/{pid1}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "reason": "voice_call_off",
            "snapshot": {"stage_kind": "companion", "open_layer": "parent_private"},
            "recent_actions": [
                {"action": "voice_call_off", "ts": 1798796892, "target": "关闭通话"},
                {"action": "layer_open", "ts": 1798796910, "target": "parent_private"},
            ],
        },
        headers=alice,
    )
    assert r_off.status_code == 200, r_off.text

    r_fe1 = client.post(
        f"/api/profiles/{pid1}/frontend/state",
        json={
            "client_id": cid,
            "visibility": "visible",
            "call_active": False,
            "call_enabled": False,
            "voice_explicit_off": True,
            "open_layer": "parent_private",
            "stage_context": {"open_layer": "parent_private"},
        },
        headers=alice,
    )
    assert r_fe1.status_code == 200, r_fe1.text

    # 2) 09:48:54 之后：用户在家长看板切到 profile 2(七喜)，关掉家长区并重开语音通话
    r_on = client.post(
        f"/api/profiles/{pid2}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "voice_call_on",
            "snapshot": {"stage_kind": "companion", "open_layer": None},
            "recent_actions": [
                {"action": "layer_close", "ts": 1798796940, "target": "parent_private"},
                {"action": "voice_call_on", "ts": 1798796941, "target": "开启通话"},
            ],
        },
        headers=alice,
    )
    assert r_on.status_code == 200, r_on.text

    r_fe2 = client.post(
        f"/api/profiles/{pid2}/frontend/state",
        json={
            "client_id": cid,
            "visibility": "visible",
            "call_active": True,
            "call_enabled": True,
            "voice_explicit_off": False,
            "open_layer": None,
            "stage": {"kind": "companion", "scene": "island"},
        },
        headers=alice,
    )
    assert r_fe2.status_code == 200, r_fe2.text

    # 3) 同一 client_id 必须已从旧档案 pid1 原子摘除（StateBridge + FrontendBridgeHub 均不残留僵尸端）
    st_old = client.get("/api/agent/state", params={"profile_id": pid1}, headers=alice).json()
    assert st_old["clients"] == [], f"旧档案 pid1 仍残留僵尸客户端: {st_old['clients']}"
    assert st_old["active_client_id"] is None, f"旧档案 pid1 仍残留过期 active_client_id: {st_old['active_client_id']}"

    # 4) 不传 profile_id 调用 get_stage_state，必须自动命中活跃档案 pid2(七喜) 且语音开启、无 parent_private
    st_auto = client.get("/api/agent/state", headers=alice).json()
    assert st_auto["profile"]["id"] == pid2, f"默认 get_stage_state 仍错误命中旧档案: {st_auto['profile']}"
    assert st_auto["clients"][0]["voice_active"] is True
    assert st_auto["clients"][0]["voice_explicit_off"] is False
    assert st_auto["stage_context"].get("open_layer") != "parent_private"

    # 5) 不传 profile_id 立即调用 navigate_stage(w09-math-add)，必须返回 200 并投递到活跃档案 pid2
    nav_add = client.post("/api/agent/navigate", json={"lesson_id": "w09-math-add"}, headers=alice)
    assert nav_add.status_code == 200, f"重开语音切档后切课仍被拦截: {nav_add.status_code} {nav_add.text}"
    body_add = nav_add.json()
    assert body_add["profile_id"] == pid2
    assert body_add["target_client_id"] == cid
    assert body_add["lesson"]["id"] == "w09-math-add"

    # 6) 10:01 场景：不传 profile_id 调 navigate_stage(hanzi-blocks-huiyi)，必须投递到活跃档案 pid2 的事件流
    nav_hz = client.post("/api/agent/navigate", json={"lesson_id": "hanzi-blocks-huiyi", "query": "汉字"}, headers=alice)
    assert nav_hz.status_code == 200, nav_hz.text
    body_hz = nav_hz.json()
    assert body_hz["profile_id"] == pid2
    assert body_hz["target_client_id"] == cid
    assert body_hz["lesson"]["id"] == "hanzi-blocks-huiyi"
    evs_p2 = client.get(f"/api/profiles/{pid2}/stage/events?after=0&client_id={cid}", headers=alice).json()["events"]
    assert any(
        (e.get("command") or {}).get("lesson_id") == "hanzi-blocks-huiyi"
        for e in evs_p2
    ), f"pid2 事件流未收到 hanzi-blocks-huiyi: {evs_p2}"

    # 7) list_lessons 不传 profile_id 也必须默认指向当前活跃档案 pid2
    ls_resp = client.get("/api/agent/lessons", params={"q": "加法"}, headers=alice)
    assert ls_resp.status_code == 200
    assert ls_resp.json()["profile_id"] == pid2


def test_stale_out_of_order_voice_off_does_not_overwrite_newer_voice_on(client, alice):
    """乱序旧包防护：较早的 client_seq=1(voice_call_off) 晚于 client_seq=2(voice_call_on) 到达时，
    不得将已重开的语音状态回写为 voice_explicit_off=True。"""
    pid = _mk_profile(client, alice, "乱序宝")
    cid = "tab-seq-guard-1"

    # 先到：较新的 voice_call_on (client_seq=2)
    r_new = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_seq": 2,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "voice_call_on",
            "snapshot": {"stage_kind": "companion"},
        },
        headers=alice,
    )
    assert r_new.status_code == 200, r_new.text

    # 晚到：较旧的 voice_call_off (client_seq=1)
    r_old = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_seq": 1,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "reason": "voice_call_off",
            "snapshot": {"stage_kind": "companion"},
        },
        headers=alice,
    )
    assert r_old.status_code == 200, r_old.text

    st = client.get("/api/agent/state", params={"profile_id": pid}, headers=alice).json()
    assert st["clients"][0]["voice_active"] is True
    assert st["clients"][0]["voice_explicit_off"] is False

    nav = client.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w09-math-add"}, headers=alice)
    assert nav.status_code == 200, f"乱序旧包导致误拦 409: {nav.status_code} {nav.text}"


def test_parent_private_open_returns_clear_409_and_recovers_after_close(client, alice):
    """家长区（parent_private）打开期间：
    1) voice_call_on 上报仍即时生效（不报 target_voice_call_off）；
    2) navigate_stage 返回清晰 409 target_parent_private_open + 可读中文提示；
    3) 退出家长区后立即切课成功 200。
    """
    pid = _mk_profile(client, alice, "家长区宝")
    cid = "tab-parent-guard-1"

    client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "voice_call_on",
            "snapshot": {"stage_kind": "companion", "open_layer": "parent_private"},
        },
        headers=alice,
    )
    r_priv = client.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w09-math-add"}, headers=alice)
    assert r_priv.status_code == 409, f"家长区打开时应明确返回 409: {r_priv.status_code} {r_priv.text}"
    det = r_priv.json()["detail"]
    assert det["error"] == "target_parent_private_open", f"应返回 target_parent_private_open 而非误报: {det}"
    assert "家长" in det["message"]
    assert det.get("user_prompt_hint")

    # 关闭家长区后，立即切课成功 200
    client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "layer_close",
            "snapshot": {"stage_kind": "companion", "open_layer": None},
        },
        headers=alice,
    )
    r_ok = client.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w09-math-add"}, headers=alice)
    assert r_ok.status_code == 200, f"关闭家长区后切课应成功: {r_ok.status_code} {r_ok.text}"


def test_real_voice_off_guard_and_cross_owner_client_id_isolation(client, alice, bob):
    """安全底线：
    1) #1010 真正关闭语音通话时，navigate_stage 仍严格返回 409 target_voice_call_off；
    2) 跨账号隔离：bob 使用相同 client_id 字符串同步状态时，不得摘除或影响 alice 的会话与活跃档案。
    """
    pid_a = _mk_profile(client, alice, "爱丽丝宝")
    pid_b = _mk_profile(client, bob, "鲍勃宝")
    shared_cid = "tab-shared-id-99"

    client.post(
        f"/api/profiles/{pid_a}/bridge/sync",
        json={
            "client_id": shared_cid,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "reason": "voice_call_off",
            "snapshot": {"stage_kind": "companion"},
        },
        headers=alice,
    )
    # bob 用同名 client_id 同步 voice_active=True，绝不能解除 alice 的关麦保护或摘除 alice 的 client
    client.post(
        f"/api/profiles/{pid_b}/bridge/sync",
        json={
            "client_id": shared_cid,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "voice_call_on",
            "snapshot": {"stage_kind": "companion"},
        },
        headers=bob,
    )

    r_a = client.post("/api/agent/navigate", json={"lesson_id": "w09-math-add"}, headers=alice)
    assert r_a.status_code == 409, f"跨账号同步后 alice 关麦护栏失效: {r_a.status_code} {r_a.text}"
    assert r_a.json()["detail"]["error"] == "target_voice_call_off"

    r_b = client.post("/api/agent/navigate", json={"lesson_id": "w09-math-add"}, headers=bob)
    assert r_b.status_code == 200, r_b.text
    assert r_b.json()["profile_id"] == pid_b


def test_visible_foreground_tab_voice_off_beats_hidden_background_tab_and_clears_old_snapshot(client, alice):
    """线上实测发现的多标签页边界：
    属主在档案 1 留有后台隐藏标签页（visibility=hidden, voice_explicit_off=None），
    同时在前台可见标签页切换到档案 2 并点击关闭语音通话（visibility=visible, voice_explicit_off=True）。
    此时：
    1) 不传 profile_id 时，活跃档案必须仍选举前台可见的档案 2，不得跳回后台隐藏的档案 1；
    2) navigate_stage 必须按档案 2 的关麦状态返回 409 target_voice_call_off（守住 #1010 底线）；
    3) 原迁移标签页在旧档案 1 留下的 snapshot 须随 client_id 摘除同步清理，避免跨档幽灵快照。
    """
    pid1 = _mk_profile(client, alice, "小探险家")
    pid2 = _mk_profile(client, alice, "七喜")
    bg_tab = "tab-bg-hidden-01"
    fg_tab = "tab-fg-visible-02"

    # 后台隐藏标签页停在档案 1（未显式关麦）
    client.post(
        f"/api/profiles/{pid1}/bridge/sync",
        json={
            "client_id": bg_tab,
            "visibility": "hidden",
            "voice_active": False,
            "reason": "periodic",
            "snapshot": {"stage_kind": "companion", "stars": 141},
        },
        headers=alice,
    )
    # 前台标签页先在档案 1 同步过一次，再切换到档案 2 并显式关闭语音通话
    client.post(
        f"/api/profiles/{pid1}/bridge/sync",
        json={
            "client_id": fg_tab,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "client_seq": 1,
            "reason": "voice_call_on",
            "snapshot": {"stage_kind": "companion", "stars": 141},
        },
        headers=alice,
    )
    client.post(
        f"/api/profiles/{pid2}/bridge/sync",
        json={
            "client_id": fg_tab,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "client_seq": 2,
            "reason": "voice_call_off",
            "snapshot": {"stage_kind": "companion", "stars": 3},
        },
        headers=alice,
    )

    # 1) 不传 profile_id 必须留在前台可见的档案 2
    st = client.get("/api/agent/state", headers=alice).json()
    assert st["profile"]["id"] == pid2, f"前台关麦后活跃档案误跳回后台隐藏档案 1: {st['profile']}"
    assert st["active_client_id"] == fg_tab

    # 2) 不传 profile_id 调 navigate_stage 必须按前台档案 2 拦截 409 target_voice_call_off
    nav = client.post("/api/agent/navigate", json={"lesson_id": "w09-math-add"}, headers=alice)
    assert nav.status_code == 409, f"前台关麦应返回 409 而非误切后台隐藏档案: {nav.status_code} {nav.text}"
    assert nav.json()["detail"]["error"] == "target_voice_call_off"

    # 3) 旧档案 1 不再残留已迁移 fg_tab 的幽灵 snapshot
    st1 = client.get(f"/api/agent/state?profile_id={pid1}", headers=alice).json()
    snap1 = st1.get("frontend_snapshot") or {}
    assert snap1.get("client_id") != fg_tab, f"旧档案仍残留已迁移标签页幽灵快照: {snap1}"

