"""目标 #707 后端回归测试：验证 /api/agent/lessons (list_lessons) 与 /api/agent/state (get_stage_state) 毫秒级无锁响应。"""
from __future__ import annotations

import concurrent.futures
import time


def test_agent_list_lessons_and_state_fast_and_concurrent(client):
    """验证 list_lessons 与 get_stage_state 在并发读写（含 bridge/sync 与 playtime 心跳）下毫秒级返回且无 SQLite 锁死。"""
    headers = {"X-Supai-User": "perf_kid_707"}
    prof = client.post("/api/profiles", json={"nickname": "小探险家", "theme": "island"}, headers=headers)
    assert prof.status_code == 201
    pid = prof.json()["id"]

    # 先同步一次前端状态
    sync = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "cl_perf_1",
            "visibility": "visible",
            "voice_active": True,
            "reason": "voice_state",
            "snapshot": {"stage_kind": "template", "template": "story_theater", "stars": 83},
        },
        headers=headers,
    )
    assert sync.status_code == 200

    # 1. 基础过滤与响应耗时核验
    t0 = time.perf_counter()
    res_lessons = client.get("/api/agent/lessons", params={"limit": 30}, headers=headers)
    elapsed_lessons_ms = (time.perf_counter() - t0) * 1000
    assert res_lessons.status_code == 200
    data_lessons = res_lessons.json()
    assert len(data_lessons["lessons"]) > 0
    assert "story_theater" in data_lessons["templates"]
    assert elapsed_lessons_ms < 500, f"/api/agent/lessons too slow: {elapsed_lessons_ms:.1f}ms"

    # 关键词过滤验证
    res_story = client.get("/api/agent/lessons", params={"q": "story_theater", "limit": 20}, headers=headers)
    assert res_story.status_code == 200
    assert all("story_theater" in (item.get("template") or "") or "story_theater" in item["id"] for item in res_story.json()["lessons"])

    t1 = time.perf_counter()
    res_state = client.get("/api/agent/state", headers=headers)
    elapsed_state_ms = (time.perf_counter() - t1) * 1000
    assert res_state.status_code == 200
    assert res_state.json()["profile"]["id"] == pid
    assert res_state.json()["active_client_id"] == "cl_perf_1"
    assert elapsed_state_ms < 500, f"/api/agent/state too slow: {elapsed_state_ms:.1f}ms"

    # 2. 模拟语音通话期间并发轮询 + 写操作下的高并发 list_lessons / get_stage_state（20 并发无锁死）
    def _worker(idx: int) -> tuple[str, int, float]:
        s = time.perf_counter()
        if idx % 4 == 0:
            r = client.get("/api/agent/lessons", params={"limit": 30}, headers=headers)
            kind = "list_lessons"
        elif idx % 4 == 1:
            r = client.get("/api/agent/state", headers=headers)
            kind = "get_stage_state"
        elif idx % 4 == 2:
            r = client.post(
                f"/api/profiles/{pid}/bridge/sync",
                json={"client_id": "cl_perf_1", "visibility": "visible", "voice_active": True, "reason": "periodic", "snapshot": {"stage_kind": "template"}},
                headers=headers,
            )
            kind = "bridge_sync"
        else:
            r = client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 5, "client_id": "cl_perf_1"}, headers=headers)
            kind = "playtime"
        return kind, r.status_code, (time.perf_counter() - s) * 1000

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(24)))

    for kind, status, ms in results:
        assert status == 200, f"{kind} failed with HTTP {status}"
        assert ms < 1000, f"{kind} exceeded 1000ms under concurrency: {ms:.1f}ms"
