from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.conftest import parent_headers, result


def test_playtime_accumulates_per_day(client, alice, kid, clock):
    assert client.get(f"/api/profiles/{kid}/playtime", headers=alice).json() == {
        "day": "2026-12-14", "used_seconds": 0, "limit_seconds": 1200, "remaining_seconds": 1200, "reached": False}
    for s in (60, 120, 30):
        r = client.post(f"/api/profiles/{kid}/playtime", json={"seconds": s}, headers=alice).json()
    assert r["used_seconds"] == 210 and r["remaining_seconds"] == 990 and r["reached"] is False
    clock.advance(days=1)
    assert client.get(f"/api/profiles/{kid}/playtime", headers=alice).json()["used_seconds"] == 0
    client.post(f"/api/profiles/{kid}/playtime", json={"seconds": 45}, headers=alice)
    daily = client.get(f"/api/profiles/{kid}/stats?days=2", headers=alice).json()["daily"]
    assert [(d["day"], d["play_seconds"]) for d in daily] == [("2026-12-14", 210), ("2026-12-15", 45)]
    assert client.get(f"/api/profiles/{kid}/stats", headers=alice).json()["summary"]["play_seconds_total"] == 255


def test_playtime_validation(client, alice, kid):
    for bad in (0, -5, 301):
        assert client.post(f"/api/profiles/{kid}/playtime", json={"seconds": bad}, headers=alice).status_code == 422


def test_eyecare_triggers_once_when_limit_crossed(client, alice, kid):
    client.post("/api/parent/challenge", headers=alice)
    ph = parent_headers(client, alice)
    client.patch(f"/api/parent/profiles/{kid}/settings", json={"daily_limit_minutes": 1}, headers=ph)
    r = client.post(f"/api/profiles/{kid}/playtime", json={"seconds": 59}, headers=alice).json()
    assert r["reached"] is False and r["just_reached"] is False and r["event_ids"] == []
    r = client.post(f"/api/profiles/{kid}/playtime", json={"seconds": 5}, headers=alice).json()
    assert r["reached"] is True and r["just_reached"] is True and len(r["event_ids"]) == 1
    cmds = [e["command"] for e in client.get(f"/api/profiles/{kid}/stage/events", headers=alice).json()["events"]]
    assert all(c.get("op") != "stage.show" for c in cmds)
    assert cmds[0]["op"] == "subtitle.speak" and cmds[0]["mood"] == "sleepy" and cmds[0].get("event_kind") == "eyecare_reached"
    r = client.post(f"/api/profiles/{kid}/playtime", json={"seconds": 30}, headers=alice).json()
    assert r["just_reached"] is False and r["event_ids"] == [] and r["remaining_seconds"] == 0


def test_parent_lock_requires_correct_answer(client, alice, kid):
    assert client.get(f"/api/parent/profiles/{kid}/report", headers=alice).status_code == 403
    ch = client.post("/api/parent/challenge", headers=alice).json()
    a, b = [int(x) for x in ch["question"].split("=")[0].split("×")]
    bad = client.post("/api/parent/unlock", json={"challenge": ch["challenge"], "answer": a * b + 1}, headers=alice)
    assert bad.status_code == 403
    assert client.post("/api/parent/unlock", json={"challenge": "garbage.x", "answer": 1}, headers=alice).status_code == 403
    assert client.get(f"/api/parent/profiles/{kid}/report", headers={**alice, "x-parent-token": "x.y"}).status_code == 403


def test_parent_token_bound_to_owner_and_expires(client, alice, bob, kid, clock):
    ph = parent_headers(client, alice)
    assert client.get(f"/api/parent/profiles/{kid}/report", headers=ph).status_code == 200
    # 把 alice 的令牌拿给 bob 用：被拒
    assert client.get(f"/api/parent/profiles/{kid}/report",
                      headers={**bob, "x-parent-token": ph["x-parent-token"]}).status_code == 403
    # bob 自己解锁后也看不到 alice 的孩子
    pb = parent_headers(client, bob)
    assert client.get(f"/api/parent/profiles/{kid}/report", headers=pb).status_code == 404
    clock.advance(seconds=601)
    assert client.get(f"/api/parent/profiles/{kid}/report", headers=ph).status_code == 403


def test_challenge_expires(client, alice, clock):
    ch = client.post("/api/parent/challenge", headers=alice).json()
    a, b = [int(x) for x in ch["question"].split("=")[0].split("×")]
    clock.advance(seconds=121)
    assert client.post("/api/parent/unlock", json={"challenge": ch["challenge"], "answer": a * b},
                       headers=alice).status_code == 403


def test_challenge_cannot_be_used_by_other_owner(client, alice, bob):
    ch = client.post("/api/parent/challenge", headers=alice).json()
    a, b = [int(x) for x in ch["question"].split("=")[0].split("×")]
    assert client.post("/api/parent/unlock", json={"challenge": ch["challenge"], "answer": a * b},
                       headers=bob).status_code == 403


def test_parent_settings_and_note_week(client, alice, kid):
    ph = parent_headers(client, alice)
    p = client.patch(f"/api/parent/profiles/{kid}/settings",
                     json={"daily_limit_minutes": 15, "difficulty": "hard", "parent_note": "这周多练数数"}, headers=ph).json()
    assert p["daily_limit_minutes"] == 15 and p["difficulty"] == "hard"
    assert p["parent_note"] == "这周多练数数" and p["parent_note_week"] == "2026-W51"
    # 部分更新不丢其他字段
    p = client.patch(f"/api/parent/profiles/{kid}/settings", json={"difficulty": "easy"}, headers=ph).json()
    assert p["daily_limit_minutes"] == 15 and p["parent_note"] == "这周多练数数" and p["difficulty"] == "easy"
    assert client.get(f"/api/profiles/{kid}/playtime", headers=alice).json()["limit_seconds"] == 900
    for bad in ({"daily_limit_minutes": 0}, {"daily_limit_minutes": 181}, {"difficulty": "insane"}):
        assert client.patch(f"/api/parent/profiles/{kid}/settings", json=bad, headers=ph).status_code == 422


def test_child_cannot_change_parent_settings(client, alice, kid):
    r = client.patch(f"/api/parent/profiles/{kid}/settings", json={"daily_limit_minutes": 180}, headers=alice)
    assert r.status_code == 403
    assert client.get(f"/api/profiles/{kid}", headers=alice).json()["daily_limit_minutes"] == 20


def test_parent_report_contents_and_delete(client, alice, kid):
    result(client, alice, kid, lesson_id="sample-literacy-1", score=60, wrong_count=2, wrong_details=[{"a": 1}])
    client.post(f"/api/profiles/{kid}/playtime", json={"seconds": 100}, headers=alice)
    ph = parent_headers(client, alice)
    rep = client.get(f"/api/parent/profiles/{kid}/report", headers=ph).json()
    assert rep["profile"]["id"] == kid and rep["stats"]["summary"]["results"] == 1
    assert len(rep["wrong_book"]) == 1 and [h["hanzi"] for h in rep["known_hanzi"]] == ["日", "月"]
    assert rep["playtime"]["used_seconds"] == 100 and rep["stats"]["weak_points"][0]["lesson_id"] == "sample-literacy-1"
    assert client.delete(f"/api/parent/profiles/{kid}", headers=ph).status_code == 204
    assert client.get(f"/api/profiles/{kid}", headers=alice).status_code == 404


def test_data_persists_across_restart(settings, clock, alice):
    c1 = TestClient(create_app(settings, clock=clock))
    pid = c1.post("/api/profiles", json={"nickname": "持久"}, headers=alice).json()["id"]
    result(c1, alice, pid)
    c2 = TestClient(create_app(settings, clock=clock))
    assert c2.get(f"/api/profiles/{pid}", headers=alice).json()["stars"] == 3


def test_parent_token_in_query_for_reverse_proxy(client, alice, kid):
    """平台站点代理会剥离 X-Parent-Token 自定义请求头，query 兜底也要可用。"""
    ph = parent_headers(client, alice)
    tok = ph["x-parent-token"]
    assert client.get(f"/api/parent/profiles/{kid}/report", headers=alice).status_code == 403
    ok = client.get(f"/api/parent/profiles/{kid}/report?parent_token={tok}", headers=alice)
    assert ok.status_code == 200 and "stats" in ok.json()
    bad = client.get(f"/api/parent/profiles/{kid}/report?parent_token=nope", headers=alice)
    assert bad.status_code == 403
