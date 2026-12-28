"""目标 #986 后端回归测试：冷启动不残留 sleepy、护眼开关/续时、幂等去重与安全隔离。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.tests.conftest import as_owner, parent_headers


def _director_client(tmp_path, clock):
    settings = Settings(
        db_path=tmp_path / "kids986.db",
        ai_provider="director",
        secret="goal986-secret",
    )
    return TestClient(create_app(settings, clock=clock))


def test_stage_hub_does_not_persist_sleepy_on_cold_start_state(tmp_path, clock):
    """复现 2026-12-28 23:14 现场：当日累计 1850/1800s 后，stage/events 留痕但 stage/state 绝不残留 sleepy。"""
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice-986")
    pid = client.post("/api/profiles", json={"nickname": "小探险家", "theme": "island"}, headers=alice).json()["id"]
    ph = parent_headers(client, alice)
    client.patch(f"/api/parent/profiles/{pid}/settings", json={"daily_limit_minutes": 30}, headers=ph)

    # 先进入正常伙伴舞台
    nav = client.post("/api/stage/navigate", json={"profile_id": pid, "scene": "island"}, headers=alice)
    assert nav.status_code == 200

    # 分次累计 950s + 900s = 1850s（严格还原现场数据）
    last = None
    for sec in (300, 300, 300, 50, 300, 300, 300):
        last = client.post(f"/api/profiles/{pid}/playtime", json={"seconds": sec}, headers=alice).json()
    assert last["used_seconds"] == 1850 and last["limit_seconds"] == 1800 and last["reached"] is True

    # 实时事件流仍记录护眼提醒，保持既有事件协议兼容
    evs = client.get(f"/api/profiles/{pid}/stage/events", headers=alice).json()["events"]
    assert any(e["command"].get("op") == "subtitle.speak" and e["command"].get("event_kind") == "eyecare_reached" for e in evs)

    # 关键：stage/state（供冷启动恢复与 get_stage_state）绝不能持久化残留 sleepy 舞台或 sleepy 字幕
    st = client.get(f"/api/profiles/{pid}/stage/state", headers=alice).json()
    assert not (st.get("stage") and st["stage"].get("scene") == "sleepy"), f"stage/state 残留 sleepy: {st}"
    assert not (st.get("subtitle") and st["subtitle"].get("mood") == "sleepy"), f"subtitle 残留 sleepy: {st}"

    # 站点助手状态接口同步兼容且不被 sleepy 污染
    ag = client.get(f"/api/agent/state?profile_id={pid}", headers=alice).json()
    assert ag["playtime"] == {
        "day": last["day"],
        "used_seconds": 1850,
        "limit_seconds": 1800,
        "remaining_seconds": 0,
        "reached": True,
    }
    assert not (ag.get("stage") and ag["stage"].get("scene") == "sleepy")


def test_playtime_extend_unblocks_reached_and_isolates_owner(tmp_path, clock):
    """续时接口让已满额档案立刻恢复剩余时长，跨日归零，且严格校验属主隔离与参数边界。"""
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice-ext")
    bob = as_owner(client, "bob-ext")
    pid = client.post("/api/profiles", json={"nickname": "豆豆"}, headers=alice).json()["id"]
    ph = parent_headers(client, alice)
    client.patch(f"/api/parent/profiles/{pid}/settings", json={"daily_limit_minutes": 1}, headers=ph)
    client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 90}, headers=alice)

    before = client.get(f"/api/profiles/{pid}/playtime", headers=alice).json()
    assert before["reached"] is True and before["used_seconds"] == 90 and before["limit_seconds"] == 60

    # 非属主续时必须 404（防越权）
    assert client.post(f"/api/profiles/{pid}/playtime/extend", json={"minutes": 15}, headers=bob).status_code == 404
    # 非法参数必须 422
    for bad in ({"minutes": 0}, {"minutes": 4}, {"minutes": 61}, {"minutes": -10}):
        assert client.post(f"/api/profiles/{pid}/playtime/extend", json=bad, headers=alice).status_code == 422

    # 正常续时 15 分钟：即使之前已超额 30 秒，续时后仍保证至少有完整 15 分钟（900s）可用
    ext = client.post(f"/api/profiles/{pid}/playtime/extend", json={"minutes": 15}, headers=alice)
    assert ext.status_code == 200
    data = ext.json()
    assert data["reached"] is False
    assert data["remaining_seconds"] >= 900
    assert data["limit_seconds"] >= data["used_seconds"] + 900

    # 跨日自动恢复为基础每日上限（60s）
    clock.advance(days=1)
    nxt = client.get(f"/api/profiles/{pid}/playtime", headers=alice).json()
    assert nxt["used_seconds"] == 0 and nxt["limit_seconds"] == 60 and nxt["reached"] is False


def test_parent_eyecare_toggle_disables_reached_and_requires_parent_lock(tmp_path, clock):
    """家长可关闭/开启护眼提醒，关闭时不触发 reached/eyecare.reached；必须家长锁保护。"""
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice-toggle")
    bob = as_owner(client, "bob-toggle")
    pid = client.post("/api/profiles", json={"nickname": "果果"}, headers=alice).json()["id"]

    # 默认开启
    assert client.get(f"/api/profiles/{pid}", headers=alice).json()["eyecare_enabled"] is True

    # 未解锁家长锁禁止修改（403）
    assert client.patch(
        f"/api/parent/profiles/{pid}/settings",
        json={"eyecare_enabled": False},
        headers=alice,
    ).status_code == 403

    # 跨属主家长令牌禁止修改（404）
    pb = parent_headers(client, bob)
    assert client.patch(
        f"/api/parent/profiles/{pid}/settings",
        json={"eyecare_enabled": False},
        headers=pb,
    ).status_code == 404

    # 正确家长锁关闭护眼提醒 + 设 1 分钟上限
    ph = parent_headers(client, alice)
    upd = client.patch(
        f"/api/parent/profiles/{pid}/settings",
        json={"daily_limit_minutes": 1, "eyecare_enabled": False},
        headers=ph,
    )
    assert upd.status_code == 200 and upd.json()["eyecare_enabled"] is False

    # 超过 1 分钟也不再触发 reached 或 eyecare.reached 事件
    r = client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 120}, headers=alice).json()
    assert r["used_seconds"] == 120
    assert r["reached"] is False and r["just_reached"] is False and r["event_ids"] == []

    # 重新开启护眼提醒后，playtime 状态准确反映 reached=True
    upd2 = client.patch(
        f"/api/parent/profiles/{pid}/settings",
        json={"eyecare_enabled": True},
        headers=ph,
    )
    assert upd2.status_code == 200 and upd2.json()["eyecare_enabled"] is True
    pt2 = client.get(f"/api/profiles/{pid}/playtime", headers=alice).json()
    assert pt2["reached"] is True


def test_playtime_report_id_idempotency(tmp_path, clock):
    """相同 report_id 重发心跳不会重复累加 used_seconds。"""
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice-idem")
    pid = client.post("/api/profiles", json={"nickname": "乐乐"}, headers=alice).json()["id"]

    r1 = client.post(
        f"/api/profiles/{pid}/playtime",
        json={"seconds": 15, "client_id": "tab-1", "report_id": "hb-001"},
        headers=alice,
    ).json()
    r2 = client.post(
        f"/api/profiles/{pid}/playtime",
        json={"seconds": 15, "client_id": "tab-1", "report_id": "hb-001"},
        headers=alice,
    ).json()
    r3 = client.post(
        f"/api/profiles/{pid}/playtime",
        json={"seconds": 10, "client_id": "tab-1", "report_id": "hb-002"},
        headers=alice,
    ).json()
    assert r1["used_seconds"] == 15
    assert r2["used_seconds"] == 15
    assert r3["used_seconds"] == 25
