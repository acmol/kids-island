"""目标 #1190 后端契约、清单校验、旧平台兼容打包与前端源码防回归单测。"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from tools.build_site_zip import WAKE_AGENT_KEYS, build_manifest, validate_release_manifest, write_zip

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="test-secret-1190",
        allow_local_owner=True,
        ai_provider="none",
    )
    return TestClient(create_app(settings))


def test_site_json_declares_default_wake_word_nomi_contract():
    """site.json 的 agent 与 site_agent 块均须完整声明默认「波波」唤醒词与 6000ms 短回复窗。"""
    raw = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    for block_name in ("agent", "site_agent"):
        blk = raw[block_name]
        assert blk["voice_trigger_mode"] == "wake_word", f"{block_name} 默认必须为 wake_word"
        assert blk["wake_words"][0] == "波波", f"{block_name} 主唤醒词必须为波波"
        assert len(blk["wake_words"]) >= 3, f"{block_name} 应含常见儿童/ASR 同音容错词"
        assert 1000 <= int(blk["reply_window_ms"]) <= 15000
        assert int(blk["reply_window_ms"]) == 6000


def test_voice_call_config_exposes_wake_word_defaults(tmp_path: Path):
    """/api/voice-call/config 应透出与 site.json 一致的默认唤醒词配置，且保留既有字段。"""
    client = _make_client(tmp_path)
    resp = client.get("/api/voice-call/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["default_enabled"] is True
    assert data["voice_trigger_mode"] == "wake_word"
    assert data["wake_words"][0] == "波波"
    assert data["reply_window_ms"] == 6000
    vt = data["voice_trigger"]
    assert vt["mode"] == "wake_word"
    assert vt["primary_wake_word"] == "波波"
    assert vt["reply_window_ms"] == 6000
    assert "宝宝" in vt["wake_words"]


def test_build_site_zip_full_and_legacy_platform_compat(tmp_path: Path):
    """build_site_zip 默认 full 保留全部唤醒词字段；--legacy-platform-agent-keys 仅剥离 agent 新增 3 键不丢权。"""
    img = "ghcr.io/acmol/kids-island-backend:1190test"

    full_manifest = build_manifest(image=img, mode="full")
    assert validate_release_manifest(full_manifest) == []
    for k in WAKE_AGENT_KEYS:
        assert k in full_manifest["agent"], f"默认 full 包应包含 agent.{k}"
        assert k in full_manifest["site_agent"], f"默认 full 包应包含 site_agent.{k}"

    legacy_manifest = build_manifest(image=img, mode="full", legacy_platform_agent_keys=True)
    assert validate_release_manifest(legacy_manifest, legacy_platform_agent_keys=True) == []
    for k in WAKE_AGENT_KEYS:
        assert k not in legacy_manifest["agent"], f"旧平台兼容包不应向 agent 写入未知键 {k}"
        assert k in legacy_manifest["site_agent"], f"旧平台兼容包仍应在 site_agent 保留 {k}"
    # 权限与 scopes 绝不丢失
    assert set(legacy_manifest["permissions"]) == {"microphone", "voice:call", "site_agent:task", "site_agent:control"}
    assert len(legacy_manifest["platform_scopes"]) == 4

    out_zip = write_zip(legacy_manifest, tmp_path / "legacy.zip")
    with zipfile.ZipFile(out_zip) as zf:
        assert zf.namelist() == ["site.json"]


def test_validate_release_manifest_rejects_bad_wake_word_config():
    """非法唤醒词配置（如 XSS 字符、空词表配 wake_word、越界 reply_window_ms）须被硬拦截。"""
    base = build_manifest(image="ghcr.io/acmol/kids-island-backend:1190bad", mode="full")

    bad_xss = json.loads(json.dumps(base))
    bad_xss["agent"]["wake_words"] = ["<script>alert(1)</script>"]
    errs_xss = validate_release_manifest(bad_xss)
    assert any("wake_words" in e for e in errs_xss), f"应拦截 XSS 唤醒词，实际: {errs_xss}"

    bad_empty = json.loads(json.dumps(base))
    bad_empty["agent"]["wake_words"] = []
    bad_empty["agent"]["voice_trigger_mode"] = "wake_word"
    errs_empty = validate_release_manifest(bad_empty)
    assert any("wake_words" in e for e in errs_empty), f"空词表配 wake_word 应拦截，实际: {errs_empty}"

    bad_rw = json.loads(json.dumps(base))
    bad_rw["agent"]["reply_window_ms"] = 99999
    errs_rw = validate_release_manifest(bad_rw)
    assert any("reply_window_ms" in e for e in errs_rw), f"越界 reply_window_ms 应拦截，实际: {errs_rw}"


def test_frontend_zero_jargon_in_wake_word_copy():
    """用户可见唤醒词引导与免唤醒风险文案严禁包含工程黑话。"""
    src = (REPO_ROOT / "frontend" / "js" / "voice-trigger-ui.js").read_text("utf-8")
    assert "btn-voice-trigger-toggle" in src
    assert "voice-wake-pill" in src
    # 检查面向用户的中文文案块（排除顶部黑话过滤正则本身）
    copy_region = src.split("export function buildVoiceTriggerCopy", 1)[1].split("function ensureBoboHaloSvg", 1)[0]
    for bad in ("全双工", "ASR", "VAD", "WebSocket", "SDK"):
        assert bad not in copy_region, f"用户可见唤醒文案不得出现工程黑话 {bad!r}"
