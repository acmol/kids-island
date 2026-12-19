"""目标 #722 后端与站点配置契约单测：sw.js 缓存、site.json 与提示词、full 模式打包与 #699 权限保留。"""
from __future__ import annotations

import json
from pathlib import Path

from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_722_site_json_prompts_and_full_manifest_contract():
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert site["permissions"] == ["microphone", "voice:call", "site_agent:task", "site_agent:control"]
    for prompt in (
        site["agent"]["system_prompt"],
        site["site_agent"]["system_prompt"],
        SITE_AGENT_SYSTEM_PROMPT,
    ):
        assert "语音答题未命中/求助" in prompt
        assert "speak_quest" in prompt

    manifest = build_manifest(
        image="ghcr.io/acmol/kids-island-backend:deadbeef",
        mode="full",
        tonglu_site_id="c6a10e8f-ff03-465b-94ca-3adf9a3e682a",
    )
    assert manifest["permissions"] == ["microphone", "voice:call", "site_agent:task", "site_agent:control"]
    assert manifest["backend"]["env"]["KIDS_DB"] == "/data/kids.db"
    assert manifest["backend"]["env"]["KIDS_ALLOW_LOCAL_OWNER"] == "0"
    assert "语音答题未命中/求助" in manifest["agent"]["system_prompt"]


def test_722_sw_caches_speak_voice_router_and_stage_allows_mic_only_for_speak_quest():
    sw = (REPO_ROOT / "frontend" / "sw.js").read_text("utf-8")
    assert "/js/speak-voice-router.js" in sw

    stage_js = (REPO_ROOT / "frontend" / "js" / "stage.js").read_text("utf-8")
    assert 'cmd.template === "speak_quest"' in stage_js
    assert '"autoplay; microphone"' in stage_js
    assert 'allow-same-origin' not in stage_js
