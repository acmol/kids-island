import pytest

from backend.app.config import Settings


def test_whoami_header_and_local_fallback(client):
    assert client.get("/_supai/whoami").json() == {"id": "local_owner", "source": "local_fallback", "local": True}
    r = client.get("/_supai/whoami", headers={"x-supai-user-id": "u_123"}).json()
    assert r["id"] == "u_123" and r["local"] is False
    r = client.get("/_supai/whoami", headers={"X-Supai-User": "ref_abc", "x-supai-user-id": "other"}).json()
    assert r == {"id": "ref_abc", "source": "header:x-supai-user", "local": False}


def test_whoami_rejects_illegal_id(client):
    assert client.get("/_supai/whoami", headers={"x-supai-user-id": "a b;drop"}).status_code == 400


def test_no_fallback_in_production_mode(settings, clock):
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    settings.allow_local_owner = False
    c = TestClient(create_app(settings, clock=clock))
    assert c.get("/_supai/whoami").status_code == 401
    assert c.get("/api/profiles").status_code == 401
    assert c.get("/api/profiles", headers={"x-supai-user-id": "u1"}).status_code == 200


def test_profile_defaults_and_update(client, alice):
    p = client.post("/api/profiles", json={"nickname": " 豆豆 ", "theme": "dino"}, headers=alice).json()
    assert p["nickname"] == "豆豆" and p["theme"] == "dino" and p["stars"] == 0
    assert p["unlocked_outfits"] == [] and p["daily_limit_minutes"] == 20 and p["difficulty"] == "normal"
    assert p["parent_note"] == ""
    q = client.patch(f"/api/profiles/{p['id']}", json={"nickname": "果果"}, headers=alice).json()
    assert q["nickname"] == "果果" and q["theme"] == "dino"
    assert client.post("/api/profiles", json={"nickname": ""}, headers=alice).status_code == 422


def test_profile_cap(client, alice):
    for i in range(8):
        assert client.post("/api/profiles", json={"nickname": f"k{i}"}, headers=alice).status_code == 201
    assert client.post("/api/profiles", json={"nickname": "x"}, headers=alice).status_code == 409


def test_profiles_isolated_between_owners(client, alice, bob, kid):
    assert client.get("/api/profiles", headers=bob).json() == []
    assert len(client.get("/api/profiles", headers=alice).json()) == 1
    # 同一档案 id，换成 bob 访问：所有端点一律 404（不泄露是否存在）
    pid = kid
    probes = [
        ("get", f"/api/profiles/{pid}", None), ("patch", f"/api/profiles/{pid}", {"nickname": "x"}),
        ("delete", f"/api/profiles/{pid}", None),
        ("get", f"/api/profiles/{pid}/stats", None), ("get", f"/api/profiles/{pid}/progress", None),
        ("get", f"/api/profiles/{pid}/wrong-book", None), ("get", f"/api/profiles/{pid}/hanzi", None),
        ("get", f"/api/profiles/{pid}/playtime", None), ("post", f"/api/profiles/{pid}/playtime", {"seconds": 5}),
        ("get", f"/api/profiles/{pid}/stage/state", None), ("get", f"/api/profiles/{pid}/stage/events", None),
        ("get", f"/api/profiles/{pid}/stage/stream?max_events=1", None),
        ("post", f"/api/profiles/{pid}/lesson-result",
         {"lesson_id": "sample-math-1", "score": 100}),
        ("post", f"/api/profiles/{pid}/events", {"event": "stage.idle", "idle_sec": 30}),
        ("post", "/api/stage/navigate", {"profile_id": pid, "lesson_id": "sample-math-1"}),
        ("post", "/api/stage/command", {"profile_id": pid, "command": {"op": "stage.act", "action": "x"}}),
    ]
    for method, url, body in probes:
        r = getattr(client, method)(url, headers=bob, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, url, r.status_code)
    assert client.get(f"/api/profiles/{pid}", headers=alice).json()["nickname"] == "豆豆"
    assert client.get(f"/api/profiles/{pid}/stats", headers=alice).json()["summary"]["results"] == 0


def test_isolated_scores_and_stats(client, alice, bob, kid):
    pb = client.post("/api/profiles", json={"nickname": "乙"}, headers=bob).json()["id"]
    from backend.tests.conftest import result
    assert result(client, alice, kid).status_code == 200
    assert client.get(f"/api/profiles/{pb}", headers=bob).json()["stars"] == 0
    assert client.get(f"/api/profiles/{pb}/stats", headers=bob).json()["summary"]["results"] == 0
    assert client.get(f"/api/profiles/{kid}", headers=alice).json()["stars"] == 3
