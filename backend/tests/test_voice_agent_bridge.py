"""目标 #698 后端测试：speak_quest 15 关 Schema 与保护、常开通话配置、前端状态多端仲裁、按需截图、沙箱 JS 注入、动态增关与越权隔离。"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
OWNER_A = {"x-supai-user-id": "owner-voice-a"}
OWNER_B = {"x-supai-user-id": "owner-voice-b"}


def _mk_profile(client, headers, name="小语"):
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201
    return r.json()["id"]


def test_speak_quest_schema_examples_and_15_lessons_pack(client):
    schema = json.loads((ROOT / "templates" / "schemas" / "speak_quest.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    examples = json.loads((ROOT / "templates" / "schemas" / "examples" / "speak_quest.json").read_text("utf-8"))
    assert len(examples) >= 2
    for ex in examples:
        jsonschema.validate(ex["args"], schema)

    # 非法参数应被拒绝
    for bad in [
        {"rounds": []},
        {"rounds": [{"type": "say"}]},
        {"rounds": [{"type": "energy", "scene": "volcano"}]},
        {"rounds": [{"type": "say", "target": "日"}], "unknown_field": 1},
    ]:
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, schema)

    # 模块化周课校验（已清理全部声控能量/吹气/大声喊关，保留 7 关纯开口念字词/口算关）与静态直访 404 防护
    week_file = ROOT / "courses" / "island" / "weeks" / "speak_quest.json"
    raw = json.loads(week_file.read_text("utf-8"))
    assert [w["week"] for w in raw["weeks"]] == [31, 33]
    lessons = [les for w in raw["weeks"] for les in w["lessons"]]
    assert len(lessons) == 7
    for les in lessons:
        assert les["template"] == "speak_quest"
        assert not les["id"].startswith("speak-energy")
        assert all(r.get("type") != "energy" for r in les["args"].get("rounds", []))
        jsonschema.validate(les["args"], schema)

    # 后端目录仅暴露合法开口念字词关且不含任何声控能量关，静态路径不可直访
    cat = client.get("/api/courses/island/catalog").json()
    ids = {les["id"] for w in cat["weeks"] for les in w["lessons"]}
    speak_ids = sorted(i for i in ids if i.startswith("speak-"))
    assert len(speak_ids) == 7
    assert {"speak-word-01", "speak-word-05", "speak-mix-01", "speak-mix-04"} <= set(speak_ids)
    assert not any(i.startswith("speak-energy") for i in speak_ids)
    assert client.get("/courses/island/weeks/speak_quest.json").status_code == 404
    assert client.get("/templates/speak_quest.html").status_code == 200


def test_voice_call_config_defaults_enabled(client):
    r = client.get("/api/voice-call/config")
    assert r.status_code == 200
    d = r.json()
    assert d["default_enabled"] is True
    assert d["allow_explicit_disable"] is True
    assert d["task_scope"] == "per_user"
    assert d["audio"]["uplink_rate"] == 16000
    assert d["audio"]["downlink_rate"] == 24000
    assert d["platform_prereq_goal"] == 699


def test_local_speech_frontend_state_and_prompt_contract(client):
    """验证目标 #821：frontend/state 接受并回传 localSpeech，且三处 system_prompt 含 localSpeech 协同指引并 <= 4000 字。"""
    pid = _mk_profile(client, OWNER_A)
    r_ls = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "cli-local-speech-821",
            "visibility": "visible",
            "call_active": True,
            "call_enabled": True,
            "stage": {"kind": "template", "template": "story_theater", "token": 2, "hasIframe": True},
            "localSpeech": {
                "speaking": True,
                "currentText": "小熊早起喝牛奶",
                "lastSpokenText": "故事马上开始啦",
                "endedAt": None,
                "source": "template_auto",
            },
        },
        headers=OWNER_A,
    )
    assert r_ls.status_code == 200
    g_ls = client.get(
        f"/api/profiles/{pid}/frontend/state",
        params={"client_id": "cli-local-speech-821"},
        headers=OWNER_A,
    )
    assert g_ls.status_code == 200
    af = g_ls.json().get("state") or {}
    assert af.get("localSpeech", {}).get("speaking") is True
    assert af.get("localSpeech", {}).get("currentText") == "小熊早起喝牛奶"
    manifest = json.loads((Path(__file__).resolve().parents[2] / "site.json").read_text(encoding="utf-8"))
    from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
    assert manifest["agent"]["system_prompt"] == manifest["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert "localSpeech" in SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000


def test_frontend_state_multi_client_arbitration_and_size_limit(client):
    pid = _mk_profile(client, OWNER_A)

    # 端 1 可见但未通话
    r1 = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-desktop", "visibility": "visible", "call_active": False, "stage": {"kind": "companion"}},
        headers=OWNER_A,
    )
    assert r1.status_code == 200 and r1.json()["active_client_id"] == "tab-desktop"

    # 端 2 正在通话 → 仲裁胜出成为 active_client_id
    r2 = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-ipad", "visibility": "visible", "call_active": True,
            "stage": {"kind": "template", "template": "speak_quest"},
            "template_state": {"round_index": 0, "target": "太阳"},
            "html_summary": {"title": "开口魔法屋", "prompt": "大声念出「太阳」"},
        },
        headers=OWNER_A,
    )
    assert r2.status_code == 200 and r2.json()["active_client_id"] == "tab-ipad"

    # 端 1 晚于端 2 再次上报（时间戳更新，但未开通话）→ 正在通话的端 2 必须仍胜出
    r2b = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-desktop", "visibility": "visible", "call_active": False, "stage": {"kind": "companion"}},
        headers=OWNER_A,
    )
    assert r2b.status_code == 200 and r2b.json()["active_client_id"] == "tab-ipad"

    st = client.get(f"/api/profiles/{pid}/frontend/state", headers=OWNER_A).json()
    assert st["active_client_id"] == "tab-ipad"
    assert st["state"]["template_state"]["target"] == "太阳"
    assert st["screenshot_count"] == 0
    assert len(st["clients"]) == 2

    # 端 2 切后台关通话 → 端 1 自动接管活跃端
    r3 = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-ipad", "visibility": "hidden", "call_active": False, "stage": {"kind": "companion"}},
        headers=OWNER_A,
    )
    assert r3.status_code == 200 and r3.json()["active_client_id"] == "tab-desktop"

    # 超大状态包被拒绝
    huge = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-ipad", "template_state": {"blob": "x" * 30000}},
        headers=OWNER_A,
    )
    assert huge.status_code == 422


def test_on_demand_screenshot_and_stage_eval_roundtrip(client):
    pid = _mk_profile(client, OWNER_A)
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-1", "visibility": "visible", "call_active": True},
        headers=OWNER_A,
    )

    # 按需截图请求 → 下发 stage.capture
    req = client.post(f"/api/profiles/{pid}/frontend/screenshot/request", json={"reason": "inspect"}, headers=OWNER_A)
    assert req.status_code == 200
    rid = req.json()["request_id"]
    assert req.json()["target_client_id"] == "tab-1"
    evs = client.get(f"/api/profiles/{pid}/stage/events", headers=OWNER_A).json()["events"]
    assert any(e["command"]["op"] == "stage.capture" and e["command"]["request_id"] == rid for e in evs)

    # 安全：非图片前缀拒绝
    bad_shot = client.post(
        f"/api/profiles/{pid}/frontend/screenshot",
        json={"request_id": rid, "client_id": "tab-1", "data_url": "data:text/html;base64,PHNjcmlwdD48L3NjcmlwdD4="},
        headers=OWNER_A,
    )
    assert bad_shot.status_code == 422

    # 合法 PNG 回传并可取回
    png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    up = client.post(
        f"/api/profiles/{pid}/frontend/screenshot",
        json={"request_id": rid, "client_id": "tab-1", "data_url": png, "meta": {"width": 320, "height": 240}},
        headers=OWNER_A,
    )
    assert up.status_code == 200
    got = client.get(f"/api/profiles/{pid}/frontend/screenshot?request_id={rid}", headers=OWNER_A)
    assert got.status_code == 200 and got.json()["data_url"] == png

    # 沙箱 JS 注入请求 + 回报
    ev_req = client.post(f"/api/profiles/{pid}/frontend/eval", json={"code": "return 2 + 3;"}, headers=OWNER_A)
    assert ev_req.status_code == 200
    eid = ev_req.json()["request_id"]
    assert ev_req.json()["status"] == "pending"
    ev_res = client.post(
        f"/api/profiles/{pid}/frontend/eval/result",
        json={"request_id": eid, "client_id": "tab-1", "ok": True, "result": 5},
        headers=OWNER_A,
    )
    assert ev_res.status_code == 200
    got_ev = client.get(f"/api/profiles/{pid}/frontend/eval/{eid}", headers=OWNER_A)
    assert got_ev.status_code == 200 and got_ev.json()["ok"] is True and got_ev.json()["result"] == 5

    # 超长代码拒绝
    assert client.post(f"/api/profiles/{pid}/frontend/eval", json={"code": "a" * 17000}, headers=OWNER_A).status_code == 422


def test_dynamic_lessons_crud_navigate_scoring_and_isolation(client):
    pid_a = _mk_profile(client, OWNER_A, "大宝")
    pid_b = _mk_profile(client, OWNER_B, "别家娃")

    # Agent 为用户 A 动态新增一节开口说话关并立即打开
    created = client.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "dyn-dino-speak-01",
            "title": "波波定制：恐龙口令关",
            "domain": "literacy",
            "kind": "template",
            "template": "speak_quest",
            "args": {"title": "恐龙口令", "rounds": [{"type": "say", "target": "恐龙", "aliases": ["小恐龙"]}]},
            "subtitle": "大声喊出恐龙的名字吧！",
            "profile_id": pid_a,
            "navigate_now": True,
        },
        headers=OWNER_A,
    )
    assert created.status_code == 201
    assert len(created.json()["event_ids"]) >= 1

    # 用户 A 目录可见第 99 周，用户 B 不可见（严格隔离）
    cat_a = client.get("/api/courses/island/catalog", headers=OWNER_A).json()
    cat_b = client.get("/api/courses/island/catalog", headers=OWNER_B).json()
    ids_a = {l["id"] for w in cat_a["weeks"] for l in w["lessons"]}
    ids_b = {l["id"] for w in cat_b["weeks"] for l in w["lessons"]}
    assert "dyn-dino-speak-01" in ids_a
    assert "dyn-dino-speak-01" not in ids_b

    # 用户 A 可导航与记分攒星，用户 B 导航返回 404
    nav_a = client.post("/api/stage/navigate", json={"profile_id": pid_a, "lesson_id": "dyn-dino-speak-01"}, headers=OWNER_A)
    assert nav_a.status_code == 200
    nav_b = client.post("/api/stage/navigate", json={"profile_id": pid_b, "lesson_id": "dyn-dino-speak-01"}, headers=OWNER_B)
    assert nav_b.status_code == 404

    score_a = client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={"lesson_id": "dyn-dino-speak-01", "pack_id": "island", "domain": "literacy", "template": "speak_quest", "score": 100},
        headers=OWNER_A,
    )
    assert score_a.status_code == 200 and score_a.json()["stars"] == 3

    # 黄金事件流记录了增关、导航与过关
    agent_evs = client.get(f"/api/profiles/{pid_a}/agent/events", headers=OWNER_A).json()["events"]
    kinds = [e["kind"] for e in agent_evs]
    assert {"lesson.created", "stage.navigate", "lesson.completed"} <= set(kinds)

    # 删除隔离：用户 B 删不掉，用户 A 可删
    assert client.delete("/api/courses/dynamic/lessons/dyn-dino-speak-01", headers=OWNER_B).status_code == 404
    assert client.delete("/api/courses/dynamic/lessons/dyn-dino-speak-01", headers=OWNER_A).status_code == 204


def test_security_cross_owner_bridge_isolation(client):
    pid_a = _mk_profile(client, OWNER_A, "A宝")
    _mk_profile(client, OWNER_B, "B宝")
    client.post(f"/api/profiles/{pid_a}/frontend/state", json={"client_id": "c1", "call_active": True}, headers=OWNER_A)
    req_id = client.post(f"/api/profiles/{pid_a}/frontend/eval", json={"code": "return 1;"}, headers=OWNER_A).json()["request_id"]

    # 用户 B 对用户 A 的全部感知与操控端点均须 404
    assert client.get(f"/api/profiles/{pid_a}/frontend/state", headers=OWNER_B).status_code == 404
    assert client.post(f"/api/profiles/{pid_a}/frontend/state", json={"client_id": "evil"}, headers=OWNER_B).status_code == 404
    assert client.get(f"/api/profiles/{pid_a}/agent/events", headers=OWNER_B).status_code == 404
    assert client.post(f"/api/profiles/{pid_a}/frontend/screenshot/request", json={}, headers=OWNER_B).status_code == 404
    assert client.get(f"/api/profiles/{pid_a}/frontend/screenshot", headers=OWNER_B).status_code == 404
    assert client.post(f"/api/profiles/{pid_a}/frontend/eval", json={"code": "return 1;"}, headers=OWNER_B).status_code == 404
    assert client.get(f"/api/profiles/{pid_a}/frontend/eval/{req_id}", headers=OWNER_B).status_code == 404
