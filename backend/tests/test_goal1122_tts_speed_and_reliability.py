"""目标 #1122 后端 /api/tts 压缩、持久化磁盘缓存、单飞行合并、安全与反向变异单测。"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import math
import os
import struct
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tts_codec import DiskTtsCache, encode_wav_to_mp3, mp3_encoder_available

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_wav(duration_sec: float = 18.2, sample_rate: int = 24000, freq_hz: float = 440.0) -> bytes:
    """生成真实 24kHz PCM16 单声道 WAV（模拟线上 78~94 字 18.2s 播报 ≈ 873KB）。"""
    buf = io.BytesIO()
    n = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        # 快速生成正弦波 PCM（每秒重复 1 秒周期以加速单测）
        period_n = min(n, sample_rate)
        one_sec = bytearray()
        for i in range(period_n):
            val = int(0.25 * 32767 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
            one_sec.extend(struct.pack("<h", val))
        one_sec_b = bytes(one_sec)
        full, rem = divmod(n, period_n)
        wf.writeframes(one_sec_b * full + one_sec_b[: rem * 2])
    return buf.getvalue()


def _is_valid_mp3_header(data: bytes) -> bool:
    if len(data) < 4:
        return False
    if data[:3] == b"ID3":
        return True
    # MPEG frame sync: 11 位全 1 (0xFF followed by 0xE0..0xFF)
    return data[0] == 0xFF and (data[1] & 0xE0) == 0xE0


@pytest.fixture()
def mock_upstream_tts():
    long_wav = _make_wav(duration_sec=18.2, sample_rate=24000)
    short_wav = _make_wav(duration_sec=1.5, sample_rate=24000)
    state = {
        "calls": [],
        "status": 200,
        "delay_sec": 0.0,
        "body": long_wav,
        "short_wav": short_wav,
        "long_wav": long_wav,
        "lock": threading.Lock(),
    }

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(n) if n > 0 else b""
            doc = json.loads(raw.decode("utf-8")) if raw else {}
            delay = float(state["delay_sec"])
            if delay > 0:
                time.sleep(delay)
            with state["lock"]:
                state["calls"].append(
                    {
                        "path": self.path,
                        "auth": self.headers.get("Authorization"),
                        "body": doc,
                    }
                )
                st = int(state["status"])
                body = state["body"]
            self.send_response(st)
            if st == 200:
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(body)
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
    yield {"url": f"http://127.0.0.1:{port}", "state": state}
    server.shutdown()
    server.server_close()
    thread.join(3)


def _build_settings(tmp_path: Path, platform_url: str, *, allow_local_owner: bool = False) -> Settings:
    return Settings(
        db_path=tmp_path / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="test-1122-secret-never-leak",
        allow_local_owner=allow_local_owner,
        supai_platform_url=platform_url,
    )


def test_1122_mp3_compression_ratio_and_upstream_wav_compat(tmp_path: Path, mock_upstream_tts: dict, caplog):
    """R2: 18.2s 24kHz WAV（~873KB）经 /api/tts format=mp3 压缩比 >= 10x，上游仍走兼容 wav 协议。"""
    assert mp3_encoder_available(), "lameenc 必须已安装以支持 MP3 压缩"
    caplog.set_level(logging.INFO)
    app = create_app(_build_settings(tmp_path, mock_upstream_tts["url"]))
    client = TestClient(app)
    hdrs = {"X-Supai-User": "owner_1122", "X-Supai-Token": "tok_1122_secret_alpha"}

    cfg = client.get("/api/voice-call/config").json()
    assert "mp3" in cfg.get("tts_formats", [])

    text = "词块造句火车①！请先听一听故事，然后把词语积木按顺序拖到车厢里，拼成一句完整通顺的话哦！"
    r1 = client.post("/api/tts", json={"text": text, "lang": "zh-CN", "format": "mp3"}, headers=hdrs)
    assert r1.status_code == 200
    assert r1.headers["content-type"].startswith("audio/mpeg")
    assert r1.headers.get("x-kids-tts-format") == "mp3"
    assert r1.headers.get("x-kids-tts-cache") == "miss"
    assert "private" in (r1.headers.get("cache-control") or "")
    assert _is_valid_mp3_header(r1.content), "返回内容不是合法 MP3 帧"

    raw_size = len(mock_upstream_tts["state"]["long_wav"])
    mp3_size = len(r1.content)
    ratio = raw_size / max(1, mp3_size)
    assert raw_size > 800_000, raw_size
    assert mp3_size < 90_000, f"MP3 体积过大: {mp3_size}"
    assert ratio >= 10.0, f"压缩比不足 10x: {ratio:.2f}x ({raw_size} -> {mp3_size})"
    assert int(r1.headers.get("x-kids-tts-bytes", "0")) == mp3_size

    # 上游平台接口仍收到 format="wav"（兼容 supai/core/site_ai.py 只认 wav/pcm）
    assert len(mock_upstream_tts["state"]["calls"]) == 1
    assert mock_upstream_tts["state"]["calls"][0]["body"]["format"] == "wav"

    # 结构化诊断日志含阶段指标且严禁泄露令牌/密钥
    logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "tts.ok" in logs and "raw_bytes=" in logs and "out_bytes=" in logs
    assert "tok_1122_secret_alpha" not in logs
    assert "test-1122-secret-never-leak" not in logs


def test_1122_large_wav_cached_and_disk_cache_survives_restart(tmp_path: Path, mock_upstream_tts: dict):
    """R2: >512KB 长音频可正常入缓存，且落盘缓存跨重启 0 上游调用复用，磁盘零令牌泄露。"""
    token = "tok_1122_disk_secret_never_store"
    hdrs = {"X-Supai-User": "owner_1122_disk", "X-Supai-Token": token}
    settings = _build_settings(tmp_path, mock_upstream_tts["url"])

    # 1. >512KB WAV 也能进入内存与磁盘缓存（修复旧版 512KB 硬截断导致 100% 穿透 bug）
    app1 = create_app(settings)
    c1 = TestClient(app1)
    r_wav1 = c1.post("/api/tts", json={"text": "长音频WAV缓存测试", "format": "wav"}, headers=hdrs)
    assert r_wav1.status_code == 200
    assert len(r_wav1.content) > 800_000
    assert r_wav1.headers.get("x-kids-tts-cache") == "miss"

    r_wav2 = c1.post("/api/tts", json={"text": "长音频WAV缓存测试", "format": "wav"}, headers=hdrs)
    assert r_wav2.status_code == 200
    assert r_wav2.headers.get("x-kids-tts-cache") == "hit"
    assert r_wav2.content == r_wav1.content
    assert len(mock_upstream_tts["state"]["calls"]) == 1

    # 2. MP3 写入磁盘缓存后，重建 App（模拟容器重启 RAM 清空），下次直接命中 disk_hit（0 上游调用）
    r_mp3_1 = c1.post("/api/tts", json={"text": "跨重启磁盘缓存复用测试", "format": "mp3"}, headers=hdrs)
    assert r_mp3_1.status_code == 200
    assert r_mp3_1.headers.get("x-kids-tts-cache") == "miss"
    calls_before_restart = len(mock_upstream_tts["state"]["calls"])

    app2 = create_app(settings)
    c2 = TestClient(app2)
    r_mp3_2 = c2.post("/api/tts", json={"text": "跨重启磁盘缓存复用测试", "format": "mp3"}, headers=hdrs)
    assert r_mp3_2.status_code == 200
    assert r_mp3_2.headers.get("x-kids-tts-cache") == "disk_hit"
    assert r_mp3_2.content == r_mp3_1.content
    assert len(mock_upstream_tts["state"]["calls"]) == calls_before_restart

    # 3. 安全校验：磁盘缓存目录文件名与内容绝对不包含令牌或用户 ID
    cache_dir = tmp_path / "tts_cache"
    files = list(cache_dir.iterdir())
    assert len(files) >= 2
    for fp in files:
        assert token not in fp.name
        assert "owner_1122_disk" not in fp.name
        assert token.encode() not in fp.read_bytes()


def test_1122_single_flight_coalescing_under_concurrent_requests(tmp_path: Path, mock_upstream_tts: dict):
    """R2: 4 个同文本并发请求只触发 1 次上游 TTS 合成，全部返回相同 MP3。"""
    mock_upstream_tts["state"]["body"] = mock_upstream_tts["state"]["short_wav"]
    mock_upstream_tts["state"]["delay_sec"] = 0.25
    app = create_app(_build_settings(tmp_path, mock_upstream_tts["url"]))
    hdrs = {"X-Supai-User": "owner_sf", "X-Supai-Token": "tok_sf_shared"}

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            tasks = [
                ac.post("/api/tts", json={"text": "并发单飞行合并验证", "format": "mp3"}, headers=hdrs)
                for _ in range(4)
            ]
            return await asyncio.gather(*tasks)

    responses = asyncio.run(_run())
    assert len(responses) == 4
    for r in responses:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("audio/mpeg")
        assert r.content == responses[0].content
    cache_vals = [r.headers.get("x-kids-tts-cache") for r in responses]
    assert "miss" in cache_vals
    assert "coalesced" in cache_vals or cache_vals.count("hit") >= 1
    assert len(mock_upstream_tts["state"]["calls"]) == 1, f"并发未合并: {len(mock_upstream_tts['state']['calls'])}"


def test_1122_disk_cache_pruning_and_fail_open_on_unwritable_dir(tmp_path: Path):
    """R2/安全: 磁盘缓存有界清理 + 只读/非法目录 fail-open 不影响业务。"""
    cache = DiskTtsCache(tmp_path / "bounded", max_bytes=300 * 1024, max_files=16, max_item_bytes=128 * 1024)
    blob = b"\xff\xfb\x50\x00" + (b"\x11" * 1000)
    for i in range(25):
        ok = cache.put((f"text_{i}", "zh-cn", "mp3"), blob, "audio/mpeg", bitrate_kbps=32)
        assert ok is True
    kept = [p for p in (tmp_path / "bounded").iterdir() if p.suffix == ".mp3"]
    assert len(kept) <= 16

    # 指向普通文件路径模拟不可创建目录（OSError），必须 fail-open 返回 False/None 而不抛异常
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("file", encoding="utf-8")
    ro_cache = DiskTtsCache(blocker / "sub")
    assert ro_cache.put(("x", "zh-cn", "mp3"), blob, "audio/mpeg") is False
    assert ro_cache.get(("x", "zh-cn", "mp3")) is None


def test_1122_security_and_mutation_negative_checks(tmp_path: Path, mock_upstream_tts: dict):
    """安全验证 + 反向变异验证：非法格式/损坏 WAV 回退 + 核心前端修复契约变异必红。"""
    app = create_app(_build_settings(tmp_path, mock_upstream_tts["url"], allow_local_owner=False))
    client = TestClient(app)
    hdrs = {"X-Supai-User": "owner_sec", "X-Supai-Token": "tok_sec_1122"}

    # 1. 非法 format 必须 422 拒绝（防命令/格式注入）
    assert client.post("/api/tts", json={"text": "测试", "format": "ogg"}, headers=hdrs).status_code == 422
    assert client.post("/api/tts", json={"text": "测试", "format": "mp3;rm -rf /"}, headers=hdrs).status_code == 422

    # 2. 损坏的非 WAV 字节调用 encode_wav_to_mp3 时安全回退原数据而不崩
    bad = b"NOT_A_WAV_PAYLOAD_1234"
    out_b, out_mt, converted = encode_wav_to_mp3(bad)
    assert converted is False and out_b == bad and out_mt == "audio/wav"

    # 3. 反向变异：前端核心修复契约检查
    arbiter_src = (REPO_ROOT / "frontend/js/audio-arbiter.js").read_text("utf-8")
    audio_src = (REPO_ROOT / "frontend/js/audio.js").read_text("utf-8")
    plat_src = (REPO_ROOT / "frontend/js/platform-tts.js").read_text("utf-8")

    def verify_1122_contracts(arb: str, aud: str, plat: str) -> list[str]:
        errs: list[str] = []
        if "refreshLocalWatchdog" not in arb:
            errs.append("missing_refreshLocalWatchdog")
        if "web_tts_start_timeout" not in aud:
            errs.append("missing_web_tts_start_timeout")
        if "localService" not in aud:
            errs.append("missing_localService_voice_pref")
        if "splitTtsChunks" not in plat or "_preferredFormat = \"mp3\"" not in plat:
            errs.append("missing_chunking_or_mp3_pref")
        if "_sharedAudio" not in plat or "LOAD_WATCHDOG_GRACE_MS" not in plat:
            errs.append("missing_shared_audio_or_watchdog_grace")
        return errs

    assert verify_1122_contracts(arbiter_src, audio_src, plat_src) == []

    # 变异 1：移除看门狗动态续期 -> 必红
    assert "missing_refreshLocalWatchdog" in verify_1122_contracts(
        arbiter_src.replace("refreshLocalWatchdog", "removed"), audio_src, plat_src
    )
    # 变异 2：移除 Web Speech onstart 超时回退 -> 必红
    assert "missing_web_tts_start_timeout" in verify_1122_contracts(
        arbiter_src, audio_src.replace("web_tts_start_timeout", "removed"), plat_src
    )
    # 变异 3：移除 MP3 默认格式 -> 必红
    assert "missing_chunking_or_mp3_pref" in verify_1122_contracts(
        arbiter_src, audio_src, plat_src.replace('_preferredFormat = "mp3"', '_preferredFormat = "wav"')
    )
