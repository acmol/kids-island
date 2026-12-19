import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.conftest import result


def events(client, headers, pid, after=0):
    return client.get(f"/api/profiles/{pid}/stage/events?after={after}", headers=headers).json()["events"]


def test_navigate_each_kind(client, alice, kid):
    nav = lambda **b: client.post("/api/stage/navigate", json={"profile_id": kid, **b}, headers=alice)
    r = nav(lesson_id="sample-math-1").json()
    assert r["command"] == {
        "op": "stage.show", "kind": "template", "template": "sample_tap", "args": {"target": 5},
        "lesson_id": "sample-math-1", "lesson_title": "点一点数一数", "domain": "math", "pack_id": "sample",
    }
    assert len(r["event_ids"]) == 2 and r["warnings"] == []   # stage.show + 课程自带字幕
    r = nav(lesson_id="sample-image-1").json()
    assert r["command"]["kind"] == "image" and r["command"]["src"] == "/courses/sample/media/rainbow.svg"
    r = nav(lesson_id="sample-video-1").json()
    assert r["command"]["kind"] == "video" and r["command"]["autoplay"] is True
    r = nav(scene="dino_valley").json()
    assert r["command"] == {"op": "stage.show", "kind": "companion", "scene": "dino_valley"}
    ops = [(e["command"]["op"], e["command"].get("kind")) for e in events(client, alice, kid)]
    assert ops == [("stage.show", "template"), ("subtitle.speak", None), ("stage.show", "image"),
                   ("stage.show", "video"), ("stage.show", "companion")]
    assert nav(lesson_id="nope").status_code == 404


def test_navigate_warns_when_template_missing(client, alice, kid, settings):
    (settings.templates_dir / "sample_tap.html").unlink()
    r = client.post("/api/stage/navigate", json={"profile_id": kid, "lesson_id": "sample-math-1"}, headers=alice).json()
    assert r["warnings"] == ["模板 sample_tap 尚未提供"]


def test_state_tracks_current_stage_and_subtitle_independently(client, alice, kid):
    client.post("/api/stage/navigate", json={"profile_id": kid, "lesson_id": "sample-image-1"}, headers=alice)
    client.post("/api/stage/command", json={"profile_id": kid, "command": {
        "op": "subtitle.speak", "text": "看彩虹！", "mood": "happy", "audio_url": "/courses/sample/a.mp3"}}, headers=alice)
    st = client.get(f"/api/profiles/{kid}/stage/state", headers=alice).json()
    # 字幕更新不会覆盖主舞台（架构 §2：底部字幕轨独立叠加）
    assert st["stage"]["kind"] == "image" and st["subtitle"]["text"] == "看彩虹！" and st["last_event_id"] >= 2
    client.post("/api/stage/command", json={"profile_id": kid, "command": {
        "op": "stage.act", "action": "highlight_steps", "payload": {"steps": [1, 2, 3]}}}, headers=alice)
    st2 = client.get(f"/api/profiles/{kid}/stage/state", headers=alice).json()
    assert st2["stage"] == st["stage"]


def test_command_protocol_validation(client, alice, kid, settings):
    push = lambda c: client.post("/api/stage/command", json={"profile_id": kid, "command": c}, headers=alice)
    assert push({"op": "stage.show", "kind": "html", "html": "<div>AI改题</div>"}).status_code == 200
    assert push({"op": "stage.show", "kind": "template", "template": "count_bond",
                 "args": {"theme": "dino", "target": 5}}).status_code == 200
    for bad in ({"op": "nope"}, {"op": "stage.show", "kind": "movie"}, {"op": "stage.show", "kind": "image"},
                {"op": "stage.show", "kind": "template"}, {"op": "subtitle.speak", "text": ""},
                {"op": "stage.act"}, {"op": "stage.show", "kind": "html", "html": "x" * (64 * 1024 + 1)}):
        assert push(bad).status_code == 422, bad
    assert len(events(client, alice, kid)) == 2  # 非法指令一条都没推出去


def test_channels_are_per_profile(client, alice, bob, kid):
    k2 = client.post("/api/profiles", json={"nickname": "二宝"}, headers=alice).json()["id"]
    client.post("/api/stage/navigate", json={"profile_id": kid, "lesson_id": "sample-image-1"}, headers=alice)
    assert len(events(client, alice, kid)) == 1 and events(client, alice, k2) == []


def test_poll_after_cursor(client, alice, kid):
    for s in ("a", "b", "c"):
        client.post("/api/stage/navigate", json={"profile_id": kid, "scene": s}, headers=alice)
    evs = events(client, alice, kid)
    assert [e["command"]["scene"] for e in events(client, alice, kid, after=evs[0]["id"])] == ["b", "c"]


def test_ring_buffer_is_bounded(settings, clock, alice):
    settings.event_buffer_size = 5
    c = TestClient(create_app(settings, clock=clock))
    pid = c.post("/api/profiles", json={"nickname": "k"}, headers=alice).json()["id"]
    for i in range(12):
        c.post("/api/stage/navigate", json={"profile_id": pid, "scene": f"s{i}"}, headers=alice)
    evs = events(c, alice, pid)
    assert [e["command"]["scene"] for e in evs] == [f"s{i}" for i in range(7, 12)]


def test_mock_ai_reacts_to_signals(client, alice, kid):
    r = result(client, alice, kid).json()
    sub = [e["command"] for e in events(client, alice, kid)]
    assert r["event_ids"] and sub[0]["op"] == "subtitle.speak" and "豆豆" in sub[0]["text"] and "3" in sub[0]["text"]
    # 连错 1 次：不打扰；连错 2 次：引导 + 分步演示
    client.post(f"/api/profiles/{kid}/events", json={"event": "stage.wrong", "lesson_id": "sample-math-1",
                                                      "consecutive_wrong": 1, "selected": 6, "expected": 5}, headers=alice)
    n = len(events(client, alice, kid))
    r = client.post(f"/api/profiles/{kid}/events", json={"event": "stage.wrong", "lesson_id": "sample-math-1",
                                                          "consecutive_wrong": 2, "selected": 6, "expected": 5}, headers=alice)
    assert len(r.json()["event_ids"]) == 2 and len(events(client, alice, kid)) == n + 2
    assert events(client, alice, kid)[-1]["command"]["op"] == "stage.act"
    r = client.post(f"/api/profiles/{kid}/events", json={"event": "stage.idle", "idle_sec": 10}, headers=alice)
    assert r.json()["event_ids"] == []
    r = client.post(f"/api/profiles/{kid}/events", json={"event": "stage.idle", "idle_sec": 25}, headers=alice)
    assert len(r.json()["event_ids"]) == 1
    r = client.post(f"/api/profiles/{kid}/events", json={"event": "child.speak", "transcript": "我想换消防车"}, headers=alice)
    assert r.status_code == 200 and r.json()["event_ids"] == []


def test_null_provider_is_silent_but_scoring_still_works(settings, clock, alice):
    settings.ai_provider = "none"
    c = TestClient(create_app(settings, clock=clock))
    pid = c.post("/api/profiles", json={"nickname": "k"}, headers=alice).json()["id"]
    r = result(c, alice, pid).json()
    assert r["total_stars"] == 3 and r["event_ids"] == [] and events(c, alice, pid) == []
    # 无 AI 时人工导航照常
    assert c.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "sample-image-1"},
                  headers=alice).status_code == 200


def test_provider_exception_contract_invalid_commands_dropped(settings, clock, alice):
    from backend.app.ai import AIProvider

    class Bad(AIProvider):
        name = "bad"

        def on_signal(self, signal, context):
            return [{"op": "evil"}, {"op": "subtitle.speak", "text": "ok"}]

    c = TestClient(create_app(settings, ai=Bad(), clock=clock))
    pid = c.post("/api/profiles", json={"nickname": "k"}, headers=alice).json()["id"]
    r = result(c, alice, pid).json()
    assert len(r["event_ids"]) == 1 and [e["command"]["op"] for e in events(c, alice, pid)] == ["subtitle.speak"]


def test_sse_replay_with_max_events(client, alice, kid):
    for s in ("a", "b", "c"):
        client.post("/api/stage/navigate", json={"profile_id": kid, "scene": s}, headers=alice)
    r = client.get(f"/api/profiles/{kid}/stage/stream?max_events=2", headers=alice)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    data = [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]
    assert [d["scene"] for d in data] == ["a", "b"]
    ids = [int(l[4:]) for l in r.text.splitlines() if l.startswith("id: ")]
    r2 = client.get(f"/api/profiles/{kid}/stage/stream?max_events=1", headers={**alice, "last-event-id": str(ids[1])})
    assert [json.loads(l[6:])["scene"] for l in r2.text.splitlines() if l.startswith("data: ")] == ["c"]


def test_sse_live_push_over_real_server(live_server):
    h = {"x-supai-user-id": "alice"}
    with httpx.Client(base_url=live_server, headers=h, timeout=5) as c:
        pid = c.post("/api/profiles", json={"nickname": "实时"}).json()["id"]
        lines: list[str] = []
        ready = threading.Event()

        def reader():
            with c.stream("GET", f"/api/profiles/{pid}/stage/stream?max_events=3") as r:
                for line in r.iter_lines():
                    lines.append(line)
                    if line.startswith(": connected"):
                        ready.set()

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        assert ready.wait(5)
        t0 = time.time()
        c.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "sample-image-1"})
        c.post("/api/stage/command", json={"profile_id": pid, "command": {"op": "subtitle.speak", "text": "你好"}})
        c.post("/api/stage/command", json={"profile_id": pid, "command": {"op": "stage.act", "action": "celebrate"}})
        t.join(5)
        assert not t.is_alive(), lines
        data = [json.loads(l[6:]) for l in lines if l.startswith("data: ")]
        assert [d["op"] for d in data] == ["stage.show", "subtitle.speak", "stage.act"]
        assert time.time() - t0 < 3  # 推送是实时的，不是靠轮询


def test_sse_replays_missed_events_after_reconnect(live_server):
    h = {"x-supai-user-id": "alice"}
    with httpx.Client(base_url=live_server, headers=h, timeout=5) as c:
        pid = c.post("/api/profiles", json={"nickname": "重连"}).json()["id"]
        for s in ("a", "b", "c"):
            c.post("/api/stage/navigate", json={"profile_id": pid, "scene": s})
        got = []
        with c.stream("GET", f"/api/profiles/{pid}/stage/stream?max_events=2", headers={"last-event-id": "1"}) as r:
            got = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
        assert [g["scene"] for g in got] == ["b", "c"]


def test_sse_dedups_event_published_between_subscribe_and_replay(app, client, alice, kid, monkeypatch):
    """订阅先于重放：窗口内发布的事件既在重放里又在订阅队列里，必须只发一次。"""
    hub = app.state.hub
    hub.publish(kid, {"op": "stage.act", "action": "e1"})
    real_since = hub.since

    def racing_since(pid, after=0):
        hub.publish(pid, {"op": "stage.act", "action": "e2"})  # 订阅之后、重放之前到达
        return real_since(pid, after)

    monkeypatch.setattr(hub, "since", racing_since)
    threading.Timer(0.5, lambda: hub.publish(kid, {"op": "stage.act", "action": "e3"})).start()
    r = client.get(f"/api/profiles/{kid}/stage/stream?max_events=3", headers=alice)
    assert [json.loads(l[6:])["action"] for l in r.text.splitlines() if l.startswith("data: ")] == ["e1", "e2", "e3"]
