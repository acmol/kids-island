"""目标 #1010 专项回归与全仓静态防复发门禁：
严禁启蒙岛关语音后或正常游玩中任何无故自动/被动切换关卡。

覆盖：
1. 跨端 client_id 严格隔离（还原 2026-12-29 04:29–04:33 UTC 巡检 Task #2963 串台用户真机现场）；
2. 关闭语音通话态后端硬拦截（/api/agent/navigate / /api/agent/command / /api/agent/remix -> 409 target_voice_call_off），本端人工选课仍畅通；
3. 游玩中零自动切关：连错 1~20 次、停顿 20~600s、护眼到点、过关收尾均严禁产生 stage.show 强切舞台；
4. 安全验证：非法 client_id 422、跨用户越权 404、恶意 HTML 422；
5. 全仓静态防复发门禁（后端 + 前端 + 全部 21 模板 + site.json 三处提示词一致且 ≤3400 字）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.ai import DirectorProvider, MockProvider
from backend.app.config import Settings
from backend.app.courses import CourseStore
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from backend.tests.conftest import as_owner, parent_headers

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path, clock, *, ai_provider: str = "director") -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids1010.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal1010-secret-never-leak",
        allow_local_owner=False,
        ai_provider=ai_provider,
    )
    return TestClient(create_app(settings, clock=clock))


def test_cross_client_stage_show_strictly_isolated_in_events_and_sse(tmp_path, clock):
    """还原 2026-12-29 04:29–04:33 UTC 现场：巡检端 B 切关绝不能广播串台到用户手机端 A。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-1010")
    pid = c.post("/api/profiles", json={"nickname": "小探险家", "theme": "island"}, headers=alice).json()["id"]

    # 客户端 A（用户真机，关闭语音通话）同步并手动进入迷宫关
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={"client_id": "tab-phone-user", "visibility": "visible", "voice_active": False, "snapshot": {"stage_kind": "template"}},
        headers=alice,
    ).status_code == 200
    nav_a = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w01-coding-maze", "client_id": "tab-phone-user", "voice_active": False},
        headers=alice,
    )
    assert nav_a.status_code == 200
    cursor_a = nav_a.json()["event_ids"][-1]

    # 客户端 B（活体巡检端，开启语音通话）同步并多次通过 /api/stage/navigate 与 /api/agent/navigate 切关
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={"client_id": "tab-patrol-2963", "visibility": "visible", "voice_active": True, "snapshot": {"stage_kind": "companion"}},
        headers=alice,
    ).status_code == 200
    nav_b1 = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "client_id": "tab-patrol-2963", "voice_active": True},
        headers=alice,
    )
    assert nav_b1.status_code == 200
    nav_b2 = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "lesson_id": "w09-coding-loop", "client_id": "tab-patrol-2963"},
        headers=alice,
    )
    assert nav_b2.status_code == 200
    assert nav_b2.json()["target_client_id"] == "tab-patrol-2963"

    # 关键断言 1：用户手机端 A 拉取 /stage/events?client_id=tab-phone-user 严禁收到任何来自巡检端 B 的 stage.show！
    evs_a = c.get(
        f"/api/profiles/{pid}/stage/events",
        params={"after": cursor_a, "client_id": "tab-phone-user"},
        headers=alice,
    ).json()["events"]
    leaked_shows = [e for e in evs_a if e.get("command", {}).get("op") == "stage.show"]
    assert leaked_shows == [], f"巡检端 B 的 stage.show 串台泄漏到了用户手机端 A: {leaked_shows}"

    # 关键断言 2：巡检端 B 拉取 /stage/events?client_id=tab-patrol-2963 能收到属于自己的 stage.show 且携带 target_client_id
    evs_b = c.get(
        f"/api/profiles/{pid}/stage/events",
        params={"after": cursor_a, "client_id": "tab-patrol-2963"},
        headers=alice,
    ).json()["events"]
    b_shows = [e for e in evs_b if e.get("command", {}).get("op") == "stage.show"]
    assert [e["command"]["lesson_id"] for e in b_shows] == ["w08-coding-classify", "w09-coding-loop"]
    assert all(e.get("target_client_id") == "tab-patrol-2963" for e in b_shows)

    # 关键断言 3：SSE /stage/stream?client_id=tab-patrol-2963 推送的数据必须保留 target_client_id，绝不剥离
    with c.stream(
        "GET",
        f"/api/profiles/{pid}/stage/stream",
        params={"after": cursor_a, "client_id": "tab-patrol-2963", "max_events": 1},
        headers=alice,
    ) as resp:
        assert resp.status_code == 200
        raw_sse = "".join(resp.iter_text())
    data_lines = [ln[len("data: "):] for ln in raw_sse.splitlines() if ln.startswith("data: ")]
    assert data_lines, f"SSE 未推送事件: {raw_sse}"
    first_payload = json.loads(data_lines[0])
    assert first_payload["op"] == "stage.show"
    assert first_payload.get("target_client_id") == "tab-patrol-2963", f"SSE 剥离了 target_client_id: {first_payload}"


def test_agent_stage_switch_rejected_when_target_voice_call_off(tmp_path, clock):
    """关闭语音通话期间，远端 /api/agent/navigate、/api/agent/command(stage.show)、/api/agent/remix 必须被 409 拦截。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-voiceoff")
    pid = c.post("/api/profiles", json={"nickname": "乐乐", "theme": "island"}, headers=alice).json()["id"]

    # 明确上报语音通话已关闭
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={"client_id": "tab-voice-off", "visibility": "visible", "voice_active": False, "snapshot": {"stage_kind": "template"}},
        headers=alice,
    ).status_code == 200

    # 本端用户主动选课（/api/stage/navigate）仍必须畅通
    user_nav = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w01-coding-maze", "client_id": "tab-voice-off", "voice_active": False},
        headers=alice,
    )
    assert user_nav.status_code == 200
    cursor = user_nav.json()["event_ids"][-1]

    # 远端 Agent 切关 / 改题 / stage.show 指令必须返回 409 target_voice_call_off 且 0 事件入队
    r_nav = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify"},
        headers=alice,
    )
    assert r_nav.status_code == 409, r_nav.text
    assert r_nav.json()["detail"]["error"] == "target_voice_call_off"

    r_cmd = c.post(
        "/api/agent/command",
        json={"profile_id": pid, "command": {"op": "stage.show", "kind": "companion", "scene": "island"}},
        headers=alice,
    )
    assert r_cmd.status_code == 409, r_cmd.text
    assert r_cmd.json()["detail"]["error"] == "target_voice_call_off"

    r_remix = c.post(
        "/api/agent/remix",
        json={"profile_id": pid, "theme": "dino", "target": 3, "difficulty": "easy"},
        headers=alice,
    )
    assert r_remix.status_code == 409, r_remix.text
    assert r_remix.json()["detail"]["error"] == "target_voice_call_off"

    # 确认队列中确实没有任何新增 stage.show
    evs = c.get(
        f"/api/profiles/{pid}/stage/events",
        params={"after": cursor, "client_id": "tab-voice-off"},
        headers=alice,
    ).json()["events"]
    assert evs == [], f"关语音被拒后不应写入任何舞台事件: {evs}"


def test_eyecare_wrong_streak_and_idle_never_emit_stage_show(tmp_path, clock):
    """游玩中无论连错多少次、停顿多久、护眼到点、过关收尾，后端绝不发出任何 stage.show 自动切走舞台。"""
    courses = CourseStore(REPO_ROOT / "courses")
    providers = [DirectorProvider(courses), MockProvider()]
    for prov in providers:
        for wrong_n in (1, 2, 3, 5, 10, 20):
            cmds = prov.on_signal("stage.wrong", {"nickname": "糖糖", "lesson_id": "maze-stage-6", "consecutive_wrong": wrong_n})
            assert all(cm.get("op") != "stage.show" for cm in cmds), f"{prov.name} 连错 {wrong_n} 次产出 stage.show: {cmds}"
        for idle_s in (20, 60, 180, 600):
            cmds = prov.on_signal("stage.idle", {"nickname": "糖糖", "lesson_id": "maze-stage-6", "idle_sec": idle_s})
            assert all(cm.get("op") != "stage.show" for cm in cmds), f"{prov.name} 停顿 {idle_s}s 产出 stage.show: {cmds}"
        eye_cmds = prov.on_signal("eyecare.reached", {"nickname": "糖糖", "used_seconds": 1800, "total_stars": 10})
        assert all(cm.get("op") != "stage.show" for cm in eye_cmds), f"{prov.name} 护眼到点强切 stage.show: {eye_cmds}"
        assert any(cm.get("op") == "subtitle.speak" and cm.get("mood") == "sleepy" for cm in eye_cmds)

    # 端到端 HTTP 验证：playtime 越过护眼上限只发温和提醒字幕，不发 stage.show(sleepy)
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-eye")
    pid = c.post("/api/profiles", json={"nickname": "果果", "theme": "island"}, headers=alice).json()["id"]
    ph = parent_headers(c, alice)
    c.patch(f"/api/parent/profiles/{pid}/settings", json={"daily_limit_minutes": 1}, headers=ph)
    nav = c.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w01-coding-maze", "client_id": "tab-eye-1"}, headers=alice)
    cursor = nav.json()["event_ids"][-1]
    pt = c.post(f"/api/profiles/{pid}/playtime", json={"seconds": 70, "client_id": "tab-eye-1"}, headers=alice).json()
    assert pt["reached"] is True and pt["just_reached"] is True
    evs = c.get(f"/api/profiles/{pid}/stage/events", params={"after": cursor, "client_id": "tab-eye-1"}, headers=alice).json()["events"]
    assert all(e["command"]["op"] != "stage.show" for e in evs), f"护眼到点严禁发 stage.show: {evs}"
    assert any(e["command"]["op"] == "subtitle.speak" and e["command"].get("mood") == "sleepy" for e in evs)


def test_security_client_id_validation_and_cross_owner_isolation(tmp_path, clock):
    """安全验证：非法 client_id 422 防注入、跨属主 404 隔离、恶意 HTML 422 拦截。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-sec1010")
    bob = as_owner(c, "bob-sec1010")
    pid = c.post("/api/profiles", json={"nickname": "甲宝"}, headers=alice).json()["id"]

    # 跨属主严禁读取 stage/events、stage/stream 或触发 /api/agent/navigate
    assert c.get(f"/api/profiles/{pid}/stage/events", params={"client_id": "tab-a"}, headers=bob).status_code == 404
    assert c.get(f"/api/profiles/{pid}/stage/stream", params={"client_id": "tab-a", "max_events": 1}, headers=bob).status_code == 404
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w01-coding-maze"}, headers=bob).status_code == 404

    # 非法注入式 client_id 必须 422 拒绝（涵盖 stage/events、stage/stream、stage/state、agent/navigate、agent/stage/interact）
    for bad_cid in ("<script>alert(1)</script>", "../etc/passwd", "a", "x" * 80, "bad id with space"):
        assert c.get(f"/api/profiles/{pid}/stage/events", params={"client_id": bad_cid}, headers=alice).status_code == 422
        assert c.get(f"/api/profiles/{pid}/stage/stream", params={"client_id": bad_cid, "max_events": 1}, headers=alice).status_code == 422
        assert c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": bad_cid}, headers=alice).status_code == 422
        assert c.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w01-coding-maze", "client_id": bad_cid}, headers=alice).status_code == 422
        assert c.post("/api/agent/stage/interact", json={"profile_id": pid, "action_id": "shell:home", "client_id": bad_cid}, headers=alice).status_code == 422

    # 恶意 HTML 必须 422 拦截
    assert c.post(
        "/api/agent/command",
        json={"profile_id": pid, "command": {"op": "stage.show", "kind": "html", "html": "<script>document.cookie</script>"}},
        headers=alice,
    ).status_code == 422


def test_g1_agent_stage_interact_and_command_interact_rejected_when_voice_off(tmp_path, clock):
    """G1 补齐：关闭语音通话态下 /api/agent/stage/interact（含 shell:home）、/api/agent/command(stage.interact) 与 dynamic/lessons(navigate_now=true) 一律 409。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-g1")
    pid = c.post("/api/profiles", json={"nickname": "静玩宝"}, headers=alice).json()["id"]

    # 手机端显式关闭语音并同步状态
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "tab-g1-phone",
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "snapshot": {"stage_kind": "template", "lesson_id": "w01-coding-maze"},
        },
        headers={**alice, "X-Kids-Client-Secret": "sec-g1-phone-9999"},
    ).status_code == 200
    ev0 = c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": "tab-g1-phone"}, headers=alice).json()["last_event_id"]

    # 1) /api/agent/stage/interact(shell:home) 必须返回 409 target_voice_call_off
    r_int = c.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid, "action_id": "shell:home", "client_id": "tab-g1-phone"},
        headers=alice,
    )
    assert r_int.status_code == 409 and r_int.json()["detail"]["error"] == "target_voice_call_off", r_int.text

    # 2) /api/agent/stage/interact 不传 client_id（回落到唯一活跃且关语音端）也必须返回 409
    r_int2 = c.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid, "label": "回首页"},
        headers=alice,
    )
    assert r_int2.status_code == 409 and r_int2.json()["detail"]["error"] == "target_voice_call_off", r_int2.text

    # 3) /api/agent/command(stage.interact) 必须返回 409 target_voice_call_off
    r_cmd = c.post(
        "/api/agent/command",
        json={
            "profile_id": pid,
            "target_client_id": "tab-g1-phone",
            "command": {"op": "stage.interact", "request_id": "act-g1-1", "action_id": "shell:home"},
        },
        headers=alice,
    )
    assert r_cmd.status_code == 409 and r_cmd.json()["detail"]["error"] == "target_voice_call_off", r_cmd.text

    # 4) /api/courses/dynamic/lessons(navigate_now=True) 也必须返回 409 target_voice_call_off
    r_dyn = c.post(
        "/api/courses/dynamic/lessons",
        json={
            "profile_id": pid,
            "client_id": "tab-g1-phone",
            "lesson_id": "dyn-g1-block-test",
            "title": "动态关",
            "kind": "template",
            "domain": "math",
            "template": "count_bond",
            "args": {"title": "测试", "rounds": [{"target": 5, "left": 2}]},
            "navigate_now": True,
        },
        headers=alice,
    )
    assert r_dyn.status_code == 409 and r_dyn.json()["detail"]["error"] == "target_voice_call_off", r_dyn.text

    # 手机端零切屏/零操控事件泄露
    evs = c.get(f"/api/profiles/{pid}/stage/events", params={"after": ev0, "client_id": "tab-g1-phone"}, headers=alice).json()["events"]
    assert evs == [], f"关语音态下不应下发任何 stage.interact/stage.show: {evs}"


def test_g2_remote_stage_navigate_cannot_bypass_isolation_or_voice_off_even_single_client(tmp_path, clock):
    """G2 补齐：即使仅单端活跃（alive_client_count==1），远端/巡检调用 /api/stage/navigate（无 client_id 或伪造 client_id 无密钥）绝不可劫持玩家画面。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-g2")
    pid = c.post("/api/profiles", json={"nickname": "单端护航宝"}, headers=alice).json()["id"]
    sec_a = "sec-phone-g2-abcd1234"

    # 单端手机 A（alive_client_count == 1），关闭语音并绑定本地 Tab 密钥，正常手动进入 w01-coding-maze
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "tab-g2-phone",
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "snapshot": {"stage_kind": "template", "lesson_id": "w01-coding-maze"},
        },
        headers={**alice, "X-Kids-Client-Secret": sec_a},
    ).status_code == 200
    nav_local = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w01-coding-maze", "client_id": "tab-g2-phone", "voice_active": False, "voice_explicit_off": True},
        headers={**alice, "X-Kids-Client-Secret": sec_a},
    )
    assert nav_local.status_code == 200
    cursor = nav_local.json()["event_ids"][-1]

    # 攻击 1：单端活跃场景下，巡检脚本不传 client_id 调用 /api/stage/navigate -> 绝不可广播到手机 A 的 events/stream/state！
    r_untargeted = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify"},
        headers=alice,
    )
    assert r_untargeted.status_code == 200
    evs_a = c.get(f"/api/profiles/{pid}/stage/events", params={"after": cursor, "client_id": "tab-g2-phone"}, headers=alice).json()["events"]
    show_a = [e for e in evs_a if e["command"]["op"] == "stage.show"]
    assert show_a == [], f"单端活跃场景下无定向 /api/stage/navigate 严禁泄露给手机 A: {show_a}"
    st_a = c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": "tab-g2-phone"}, headers=alice).json()
    assert st_a["stage"]["lesson_id"] == "w01-coding-maze", f"无定向 navigate 不得篡改手机 A 的 stage_by_client: {st_a}"

    # 攻击 2：巡检脚本窃取 active_client_id='tab-g2-phone' 伪造 client_id（无匹配 X-Kids-Client-Secret）调 /api/stage/navigate -> 必须返回 409 拦截！
    r_forged = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w09-coding-loop", "client_id": "tab-g2-phone"},
        headers=alice,
    )
    assert r_forged.status_code == 409 and r_forged.json()["detail"]["error"] == "remote_stage_navigate_blocked", r_forged.text

    # 攻击 3：全新 Tab C 冷启动请求 stage/state?client_id=tab-g2-new -> 绝不能继承无定向的 w08-coding-classify！
    st_new = c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": "tab-g2-new"}, headers=alice).json()
    assert st_new["stage"] is None, f"新 Tab 冷启动严禁被无定向全局舞台劫持: {st_new}"

    # 正向校验：手机 A 自己带匹配 X-Kids-Client-Secret 主动切换关卡 -> 200 正常放行！
    r_legit = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w09-coding-loop", "client_id": "tab-g2-phone", "voice_active": False, "voice_explicit_off": True},
        headers={**alice, "X-Kids-Client-Secret": sec_a},
    )
    assert r_legit.status_code == 200

    # 代理剥离自定义 X-* 头兼容校验：仅靠 JSON 请求体 client_secret（无 X-Kids-Client-Secret 头）同样绑定并拦伪造且绝不回显密钥
    sec_proxy = "sec-proxy-body-9988"
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "tab-g2-proxy",
            "client_secret": sec_proxy,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "snapshot": {"stage_kind": "template", "lesson_id": "w01-coding-maze"},
        },
        headers=alice,
    ).status_code == 200
    st_bridge_txt = c.get(f"/api/profiles/{pid}/bridge/status", headers=alice).text
    assert sec_proxy not in st_bridge_txt, "bridge/status 严禁回显 client_secret"
    r_proxy_forged = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "client_id": "tab-g2-proxy"},
        headers=alice,
    )
    assert r_proxy_forged.status_code == 409 and r_proxy_forged.json()["detail"]["error"] == "remote_stage_navigate_blocked"
    r_proxy_legit = c.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "client_id": "tab-g2-proxy", "client_secret": sec_proxy},
        headers=alice,
    )
    assert r_proxy_legit.status_code == 200 and sec_proxy not in r_proxy_legit.text


def test_g3_1_stage_command_child_speak_and_restore_stage_source_guarded(tmp_path, clock):
    """G3-1 补齐：封堵 /api/stage/command 绕过、child.speak->signal() 关语音切屏与 restoreStageState() 来源/时间戳元数据。"""
    c = _make_client(tmp_path, clock)
    alice = as_owner(c, "alice-g3-1")
    pid = c.post("/api/profiles", json={"nickname": "三道闸宝"}, headers=alice).json()["id"]
    sec_a = "sec-g3-phone-xyz999"

    # 手机 A 绑定本端密钥并显式关闭语音通话，本地进入 w01-coding-maze
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "tab-g3-phone",
            "client_secret": sec_a,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "snapshot": {"stage_kind": "template", "lesson_id": "w01-coding-maze"},
        },
        headers=alice,
    ).status_code == 200
    r_nav = c.post(
        "/api/stage/navigate",
        json={
            "profile_id": pid,
            "lesson_id": "w01-coding-maze",
            "client_id": "tab-g3-phone",
            "client_secret": sec_a,
            "voice_active": False,
            "voice_explicit_off": True,
        },
        headers=alice,
    )
    assert r_nav.status_code == 200
    ev0 = r_nav.json()["event_ids"][-1]

    # 1) POST /api/stage/command 非法 target_client_id -> 必须返回 422
    r_bad_cid = c.post(
        "/api/stage/command",
        json={"profile_id": pid, "target_client_id": "<script>x</script>", "command": {"op": "stage.show", "kind": "companion", "scene": "island"}},
        headers=alice,
    )
    assert r_bad_cid.status_code == 422, r_bad_cid.text

    # 2) POST /api/stage/command 关语音态推 stage.show / stage.interact -> 必须返回 409 target_voice_call_off
    r_cmd_show = c.post(
        "/api/stage/command",
        json={
            "profile_id": pid,
            "target_client_id": "tab-g3-phone",
            "client_secret": sec_a,
            "command": {"op": "stage.show", "kind": "companion", "scene": "island"},
        },
        headers=alice,
    )
    assert r_cmd_show.status_code == 409 and r_cmd_show.json()["detail"]["error"] == "target_voice_call_off", r_cmd_show.text

    r_cmd_int = c.post(
        "/api/stage/command",
        json={
            "profile_id": pid,
            "target_client_id": "tab-g3-phone",
            "client_secret": sec_a,
            "command": {"op": "stage.interact", "request_id": "g3-int-1", "action_id": "shell:home"},
        },
        headers=alice,
    )
    assert r_cmd_int.status_code == 409 and r_cmd_int.json()["detail"]["error"] == "target_voice_call_off", r_cmd_int.text

    # 3) 即使语音处于开启态，伪造 target_client_id 无匹配 client_secret 调 /api/stage/command(stage.show) -> 409 remote_stage_command_blocked
    assert c.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "tab-g3-voice-on",
            "client_secret": "sec-g3-on-1234",
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "snapshot": {"stage_kind": "template", "lesson_id": "w01-coding-maze"},
        },
        headers=alice,
    ).status_code == 200
    r_cmd_forged = c.post(
        "/api/stage/command",
        json={
            "profile_id": pid,
            "target_client_id": "tab-g3-voice-on",
            "command": {"op": "stage.show", "kind": "companion", "scene": "island"},
        },
        headers=alice,
    )
    assert r_cmd_forged.status_code == 409 and r_cmd_forged.json()["detail"]["error"] == "remote_stage_command_blocked", r_cmd_forged.text

    # 4) child.speak -> director.py -> signal()：关语音态下（显式 voice_explicit_off 或 voice_active=False）严禁产出 stage.show 写入 stage_by_client
    r_cs1 = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "下一关", "client_id": "tab-g3-phone", "voice_active": False},
        headers=alice,
    )
    assert r_cs1.status_code == 200
    r_cs2 = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "回首页", "client_id": "tab-g3-phone"},
        headers=alice,
    )
    assert r_cs2.status_code == 200
    evs_phone = c.get(f"/api/profiles/{pid}/stage/events", params={"after": ev0, "client_id": "tab-g3-phone"}, headers=alice).json()["events"]
    leaked_ops = [e for e in evs_phone if e["command"]["op"] in ("stage.show", "stage.interact")]
    assert leaked_ops == [], f"关语音态下 child.speak->signal() 严禁写入 stage.show/stage.interact: {leaked_ops}"

    # 5) stage/state 返回 stage_source 与 stage_ts 元数据，且手机 A 舞台仍严格保持 local_nav 的 w01-coding-maze
    st_phone = c.get(f"/api/profiles/{pid}/stage/state", params={"client_id": "tab-g3-phone"}, headers=alice).json()
    assert st_phone["stage"]["lesson_id"] == "w01-coding-maze", st_phone
    assert st_phone.get("stage_source") == "local_nav", st_phone
    assert isinstance(st_phone.get("stage_ts"), (int, float)) and st_phone["stage_ts"] > 0, st_phone


def test_static_guard_no_unsolicited_auto_switch_across_full_repo():
    """永久静态防复发门禁：锁定全仓零自动换关/零跨端裸广播/零关语音被动切屏（含 interact/shell:home/user_nav）/提示词预算达标。"""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text("utf-8")
    sdk_bridge_js = (REPO_ROOT / "frontend" / "js" / "supai-sdk-bridge.js").read_text("utf-8")
    voice_bridge_js = (REPO_ROOT / "frontend" / "js" / "voice-stage-bridge.js").read_text("utf-8")
    director_py = (REPO_ROOT / "backend" / "app" / "director.py").read_text("utf-8")
    ai_py = (REPO_ROOT / "backend" / "app" / "ai.py").read_text("utf-8")
    stage_py = (REPO_ROOT / "backend" / "app" / "stage.py").read_text("utf-8")
    main_py = (REPO_ROOT / "backend" / "app" / "main.py").read_text("utf-8")
    site_json = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))

    # 1. 后端 StageHub 与 SSE/events 必须严格分端隔离且彻底移除单端无定向放行豁免
    assert "target_client_id" in stage_py and "client_id: str | None = None" in stage_py
    assert "allow_untargeted_show" not in stage_py and "allow_untargeted_show" not in main_py
    assert "allow_untargeted_stage" not in stage_py and "allow_untargeted_stage" not in main_py
    assert "client_id: str | None = Query" in main_py
    assert "target_voice_call_off" in main_py
    assert "remote_stage_navigate_blocked" in main_py
    assert "remote_stage_command_blocked" in main_py
    assert "signal.stage_switch.blocked_voice_off" in main_py
    assert "stage_meta_by_client" in stage_py and "stage_source" in stage_py
    assert "_voice_call_off" in director_py
    assert 'action="agent_stage_interact"' in main_py
    assert 'action="stage_command"' in main_py

    # 2. 后端 director.py & ai.py 绝不允许在 eyecare.reached / stage.wrong / stage.idle 产出 stage.show
    assert '"scene": "sleepy"' not in ai_py, "ai.py 禁止再发 stage.show(sleepy)"
    assert '"scene": "sleepy"' not in director_py, "director.py 禁止再发 stage.show(sleepy)"

    # 3. 前端 app.js / supai-sdk-bridge.js / voice-stage-bridge.js 必须彻底封堵 interact、shell:home 与 user_nav 豁免
    for tok in (
        "blockedPassiveStageSwitches",
        "localUserInitiated",
        "STAGE_SHOW_PASSIVE_TTL_MS",
        "pendingEyecareReminder",
        "client_id=",
        "X-Kids-Client-Secret",
        "click_stage_action",
        "voice_interact",
    ):
        assert tok in app_js, f"frontend/app.js 缺少防自动切屏门禁符号: {tok}"
    assert 'src !== "user_nav"' not in app_js, "严禁保留 user_nav 跳过关语音或 TTL 门禁的豁免分支"
    restore_block_m = re.search(r"async function restoreStageState\(\)\s*\{[\s\S]*?\n\}", app_js)
    assert restore_block_m is not None
    assert "localUserInitiated" not in restore_block_m.group(0), "restoreStageState 严禁传 localUserInitiated:true 绕过 applyCommand 门禁"
    assert "restoreVerifiedLocal" in restore_block_m.group(0) and "stage_source" in restore_block_m.group(0)
    assert "voice_call_off" in sdk_bridge_js and "click_stage_action" in sdk_bridge_js and "stage.interact" in sdk_bridge_js
    assert "voice_call_off" in voice_bridge_js and "isVoiceSwitchBlocked" in voice_bridge_js

    # 4. 全仓 21 个模板源码严禁包含“连错/超时/玩久自动换关/降难切屏”逻辑
    tpl_files = sorted((REPO_ROOT / "templates_src").glob("*.src.html")) + [REPO_ROOT / "templates" / "stage_count.html"]
    assert len(tpl_files) >= 20
    forbidden_tpl_patterns = (
        r"autoSwitchLesson|autoChangeLesson|switchToEasier|downgradeLesson",
        r'op\s*:\s*["\']stage\.show["\']',
        r"/api/stage/navigate|/api/agent/navigate",
    )
    for tf in tpl_files:
        txt = tf.read_text("utf-8")
        for pat in forbidden_tpl_patterns:
            assert not re.search(pat, txt), f"模板 {tf.name} 命中禁止的自动切关模式 {pat}"

    # 5. site.json 与 tonglu.py 三处提示词一致、<= 3400 字且显式禁玩久/连错/卡关擅自切关
    sp_agent = site_json["agent"]["system_prompt"]
    sp_site = site_json["site_agent"]["system_prompt"]
    assert sp_agent == sp_site == SITE_AGENT_SYSTEM_PROMPT
    assert len(sp_agent) <= 3400
    assert "玩久" in sp_agent and "严禁擅自切关" in sp_agent
