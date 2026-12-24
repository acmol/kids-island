"""目标 #847 后端 /api/tts 平台语音合成兜底与安全回归测试。"""
from __future__ import annotations

import io
import json
import logging
import math
import struct
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_sample_wav(duration_sec: float = 0.25, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n):
            v = int(0.2 * 32767 * math.sin(2 * math.pi * 440 * i / sample_rate))
            frames.extend(struct.pack("<h", v))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


@pytest.fixture()
def mock_platform_tts():
    wav_bytes = _make_sample_wav()
    state = {
        "calls": [],
        "status": 200,
        "body": wav_bytes,
        "content_type": "audio/wav",
    }

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length > 0 else b""
            try:
                doc = json.loads(raw.decode("utf-8"))
            except Exception:
                doc = {}
            state["calls"].append(
                {
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "body": doc,
                }
            )
            st = int(state["status"])
            self.send_response(st)
            if st == 200:
                self.send_header("Content-Type", state["content_type"])
                self.send_header("X-Supai-Chars", str(len(str(doc.get("text") or ""))))
                self.end_headers()
                self.wfile.write(state["body"])
            else:
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": f"upstream_{st}"}).encode("utf-8"))

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {
        "url": f"http://127.0.0.1:{port}",
        "state": state,
        "wav": wav_bytes,
    }
    server.shutdown()
    server.server_close()
    thread.join(3)


def _make_client(tmp_path: Path, *, platform_url: str = "", allow_local_owner: bool = False) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="test-847-secret-never-leak",
        allow_local_owner=allow_local_owner,
        supai_platform_url=platform_url,
    )
    app = create_app(settings)
    return TestClient(app)


def test_tts_happy_path_and_lru_cache(tmp_path: Path, mock_platform_tts: dict):
    client = _make_client(tmp_path, platform_url=mock_platform_tts["url"], allow_local_owner=False)

    cfg = client.get("/api/voice-call/config")
    assert cfg.status_code == 200
    cfg_json = cfg.json()
    assert cfg_json["endpoints"]["tts"] == "/api/tts"
    assert cfg_json["platform_tts_configured"] is True

    headers = {
        "X-Supai-User": "owner_847",
        "X-Supai-Token": "tok_847_valid_secret_value",
    }
    r1 = client.post("/api/tts", json={"text": "你好，我是波波！", "lang": "zh-CN", "format": "wav"}, headers=headers)
    assert r1.status_code == 200
    assert r1.headers["content-type"].startswith("audio/wav")
    assert r1.headers.get("x-kids-tts-cache") == "miss"
    assert r1.content[:4] == b"RIFF"
    assert r1.content == mock_platform_tts["wav"]
    assert len(mock_platform_tts["state"]["calls"]) == 1
    assert mock_platform_tts["state"]["calls"][0]["path"] == "/_platform/site/voice/tts"
    assert mock_platform_tts["state"]["calls"][0]["auth"] == "Bearer tok_847_valid_secret_value"

    # 第二次相同文本应直接命中 LRU 缓存，不再打平台 TTS
    r2 = client.post("/api/tts", json={"text": "  你好，我是波波！  ", "lang": "zh-CN", "format": "wav"}, headers=headers)
    assert r2.status_code == 200
    assert r2.headers.get("x-kids-tts-cache") == "hit"
    assert r2.content == mock_platform_tts["wav"]
    assert len(mock_platform_tts["state"]["calls"]) == 1


def test_tts_security_auth_ssrf_and_token_redaction(tmp_path: Path, mock_platform_tts: dict, caplog):
    caplog.set_level(logging.INFO)
    secret_tok = "tok_847_super_secret_must_never_leak"

    # 1. 未认证访客在 allow_local_owner=False 时必须被拒（401）
    client = _make_client(tmp_path, platform_url=mock_platform_tts["url"], allow_local_owner=False)
    r_unauth = client.post("/api/tts", json={"text": "未认证请求"})
    assert r_unauth.status_code == 401
    assert len(mock_platform_tts["state"]["calls"]) == 0

    # 2. 缺 X-Supai-Token 返回 503 且不打上游
    r_notok = client.post("/api/tts", json={"text": "缺少令牌"}, headers={"X-Supai-User": "owner_847"})
    assert r_notok.status_code == 503
    assert r_notok.json()["code"] == "tts_missing_token"
    assert len(mock_platform_tts["state"]["calls"]) == 0

    # 3. 空白文本与超长文本校验（422）
    auth_hdrs = {"X-Supai-User": "owner_847", "X-Supai-Token": secret_tok}
    assert client.post("/api/tts", json={"text": "   "}, headers=auth_hdrs).status_code == 422
    assert client.post("/api/tts", json={"text": "啊" * 241}, headers=auth_hdrs).status_code == 422

    # 4. SSRF 防护：客户端伪造 URL 头/字段完全被忽略，仍只发往配置好的 SUPAI_PLATFORM_URL
    ssrf_hdrs = {
        **auth_hdrs,
        "X-Supai-Api-Base": "http://169.254.169.254/latest/meta-data",
        "X-Forwarded-Host": "evil.example.com",
    }
    r_ssrf = client.post(
        "/api/tts",
        json={"text": "SSRF防护测试", "platform_url": "http://127.0.0.1:1", "url": "http://169.254.169.254"},
        headers=ssrf_hdrs,
    )
    assert r_ssrf.status_code == 200
    assert len(mock_platform_tts["state"]["calls"]) == 1

    # 5. 上游 403 / 429 / 500 映射正确且响应体/响应头/日志严禁泄露 X-Supai-Token
    for up_status, expected_status, expected_code in [
        (403, 503, "tts_forbidden"),
        (429, 429, "tts_rate_limited"),
        (500, 502, "tts_upstream_error"),
    ]:
        mock_platform_tts["state"]["status"] = up_status
        resp = client.post("/api/tts", json={"text": f"错误映射_{up_status}"}, headers=auth_hdrs)
        assert resp.status_code == expected_status
        assert resp.json()["code"] == expected_code
        assert secret_tok not in resp.text
        assert secret_tok not in json.dumps(dict(resp.headers))

    # 6. 未配置 SUPAI_PLATFORM_URL 返回 503 tts_unavailable
    client_no_url = _make_client(tmp_path / "no_url", platform_url="", allow_local_owner=False)
    r_no_url = client_no_url.post("/api/tts", json={"text": "未配置地址"}, headers=auth_hdrs)
    assert r_no_url.status_code == 503
    assert r_no_url.json()["code"] == "tts_unavailable"
    assert secret_tok not in r_no_url.text

    # 全部日志中不得出现任何密钥或平台代理令牌
    all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert secret_tok not in all_logs
    assert "test-847-secret-never-leak" not in all_logs
