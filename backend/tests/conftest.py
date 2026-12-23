import json
import shutil
import socket
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.app.config import ROOT, Settings
from backend.app.main import create_app

TZ = ZoneInfo("Asia/Shanghai")


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 14, 9, 0, 0, tzinfo=TZ)  # 周一

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def settings(tmp_path) -> Settings:
    courses = tmp_path / "courses"
    # 大体积演示视频不参与后端单测，避免每个用例复制拖慢 CI / 占满 /tmp
    shutil.copytree(ROOT / "courses", courses, ignore=shutil.ignore_patterns("*.mp4", "*.webm"))
    templates = tmp_path / "templates"
    shutil.copytree(ROOT / "templates", templates)
    (tmp_path / "media").mkdir()
    try:
        yield Settings(db_path=tmp_path / "t.db", courses_dir=courses, templates_dir=templates,
                       media_dir=tmp_path / "media", secret="test-secret", ai_provider="mock",
                       allow_local_owner=True)
    finally:
        shutil.rmtree(courses, ignore_errors=True)
        shutil.rmtree(templates, ignore_errors=True)


@pytest.fixture
def app(settings, clock):
    return create_app(settings, clock=clock)


@pytest.fixture
def client(app):
    return TestClient(app)


def as_owner(client: TestClient, owner: str) -> dict:
    return {"x-supai-user-id": owner}


@pytest.fixture
def alice(client):
    return as_owner(client, "alice")


@pytest.fixture
def bob(client):
    return as_owner(client, "bob")


@pytest.fixture
def kid(client, alice) -> int:
    r = client.post("/api/profiles", json={"nickname": "豆豆"}, headers=alice)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def result(client, headers, pid, **kw):
    body = {"lesson_id": "sample-math-1", "score": 100, "attempts": 3, "wrong_count": 0, "hints_used": 0,
            "duration_sec": 42, **kw}
    return client.post(f"/api/profiles/{pid}/lesson-result", json=body, headers=headers)


def parent_headers(client, headers) -> dict:
    ch = client.post("/api/parent/challenge", headers=headers).json()
    a, b = [int(x) for x in ch["question"].split("=")[0].split("×")]
    tok = client.post("/api/parent/unlock", json={"challenge": ch["challenge"], "answer": a * b}, headers=headers)
    assert tok.status_code == 200, tok.text
    return {**headers, "x-parent-token": tok.json()["parent_token"]}


@pytest.fixture
def live_server(settings, clock):
    """真实 uvicorn：进程内 ASGI 传输会缓冲无限 SSE，端到端流必须走真实 socket。"""
    import uvicorn
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(create_app(settings, clock=clock), host="127.0.0.1", port=port,
                                           log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(5)
