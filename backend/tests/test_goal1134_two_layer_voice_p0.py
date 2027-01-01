"""目标 #1134 专项单测、安全验证与护栏反向变异测试：
1. 契约与三处 system_prompt 字节级一致 + 预算守卫；
2. 反向变异验证：恢复 165ms 裸 RMS 硬杀、恢复旧方案 A（常规关转大模型）、删去 reportLocalSpeech 上报，护栏必红；
3. 后端真实 FastAPI 验证：/frontend/state 上报结构化 localSpeech + shadowProtectTerms + last_read_prompt、单次答错静默 vs 连错卡壳白名单、跨用户越权隔离。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools import check_voice_audio_routing_guardrails as va
from tools import check_voice_broadcast_guardrails as vb

REPO_ROOT = Path(__file__).resolve().parents[2]


def _copy_minimal_va_repo(tmp_path: Path) -> Path:
    dst = tmp_path / "repo"
    for rel in (
        "frontend/app.js",
        "frontend/js/action-sync.js",
        "frontend/js/audio.js",
        "frontend/js/audio-arbiter.js",
        "frontend/js/supai-sdk-bridge.js",
        "frontend/js/platform-tts.js",
        "backend/app/main.py",
        "tools/voice_audio_routing_contract.json",
        "tools/voice_broadcast_perf_contract.json",
    ):
        src = REPO_ROOT / rel
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
    return dst


def test_goal1134_contract_and_prompt_consistency():
    """验证契约与三处 system_prompt 同步更新两层语音口径且严守字数预算。"""
    contract = json.loads((REPO_ROOT / "tools/voice_audio_routing_contract.json").read_text("utf-8"))
    a_on = contract["channels"]["auto_enter_prompt"]["voice_call_on"]
    assert a_on["local_play"] == "regular_level_layer1_direct_zero_llm"
    assert a_on["forward_regular_level_to_llm"] == "forbidden"
    assert a_on["forbid_raw_rms_barge_in"] is True
    assert set(a_on["ai_hosted_intro_templates"]) == {"ai_theater", "ai_roleplay_world", "ai_magic_studio"}

    site_json = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert site_json["agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert site_json["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 3400
    assert "0大模型" in SITE_AGENT_SYSTEM_PROMPT
    assert "禁AI念裸拼音字母" in SITE_AGENT_SYSTEM_PROMPT


def test_mutation_01_restoring_165ms_raw_rms_barge_in_is_killed(tmp_path: Path):
    """反向变异 1：在 frontend/app.js 恢复 165ms 裸 RMS 硬杀（rms >= 0.075 / local_mic_barge_in），VA4 必红。"""
    repo = _copy_minimal_va_repo(tmp_path)
    app_js = repo / "frontend/app.js"
    app_js.write_text(
        app_js.read_text("utf-8")
        + '\nfunction _badRms(lv){ if (lv.rms >= 0.075) state.subtitle.interruptLocalSpeech("local_mic_barge_in", { pulseUserMs: 1200 }); }\n',
        "utf-8",
    )
    ids = {f.debt_id for f in va.check_va4_auto_enter_coordination_and_security(repo)}
    assert "VA4:raw_rms_barge_in_forbidden" in ids


def test_mutation_02_restoring_scheme_a_for_regular_levels_is_killed(tmp_path: Path):
    """反向变异 2：删去 AI_HOSTED_INTRO_TEMPLATES 白名单导致常规关回退方案 A 转大模型，VA4 与 VB2 必红。"""
    repo = _copy_minimal_va_repo(tmp_path)
    app_js = repo / "frontend/app.js"
    mutated = app_js.read_text("utf-8").replace(
        "if (inCall && !userInitiated && !localDirect && isAiHostedIntro)",
        "if (inCall && !userInitiated && !localDirect)",
        1,
    ).replace("AI_HOSTED_INTRO_TEMPLATES.has(curTpl)", "true", 1)
    app_js.write_text(mutated, "utf-8")

    va_ids = {f.debt_id for f in va.check_va4_auto_enter_coordination_and_security(repo)}
    vb_ids = {f.debt_id for f in vb.check_vb2_voice_off_no_llm_bypass(repo)}
    assert "VA4:handleUserDemoSpeak_missing_ai_hosted_intro_allowlist" in va_ids
    assert "VB2:demo_speak_bypass_guard_broken" in vb_ids


def test_mutation_03_removing_reportLocalSpeech_bridge_is_killed(tmp_path: Path):
    """反向变异 3：删除 SupaiSdkBridge 的 reportLocalSpeech 特性检测与 protectTerms 上报，VA4 必红。"""
    repo = _copy_minimal_va_repo(tmp_path)
    sdk_js = repo / "frontend/js/supai-sdk-bridge.js"
    mutated = sdk_js.read_text("utf-8").replace("reportLocalSpeech", "removedLegacyHook").replace("protectTerms", "removedTerms")
    sdk_js.write_text(mutated, "utf-8")

    va_ids = {f.debt_id for f in va.check_va4_auto_enter_coordination_and_security(repo)}
    assert "VA4:sdk_bridge_missing_reportLocalSpeech" in va_ids


def test_backend_frontend_state_structured_local_speech_and_single_wrong_silence(tmp_path: Path):
    """真实 FastAPI 接口校验：上报结构化 localSpeech/shadowProtectTerms/last_read_prompt、单次答错静默 vs 连错2次提醒、跨用户越权拒绝。"""
    app = create_app(
        Settings(
            db_path=tmp_path / "goal1134.db",
            allow_local_owner=True,
            ai_provider="director",
        )
    )
    client = TestClient(app)
    hdr_a = {"X-Supai-User": "user-a-1134"}
    hdr_b = {"X-Supai-User": "user-b-1134"}

    r_prof = client.get("/api/profiles", headers=hdr_a)
    assert r_prof.status_code == 200
    profs = r_prof.json()
    if isinstance(profs, dict):
        profs = profs.get("profiles") or []
    if not profs:
        r_new = client.post("/api/profiles", headers=hdr_a, json={"nickname": "小测试", "age": 5})
        assert r_new.status_code in (200, 201), r_new.text
        pid = r_new.json()["id"]
    else:
        pid = profs[0]["id"]

    # 1) 上报带结构化 localSpeech + shadowProtectTerms + last_read_prompt 的状态快照
    r_state = client.post(
        f"/api/profiles/{pid}/frontend/state",
        headers=hdr_a,
        json={
            "client_id": "cli-1134-a",
            "visibility": "visible",
            "call_active": True,
            "call_enabled": True,
            "stage": {"kind": "template", "template": "pinyin_magic"},
            "localSpeech": {
                "speaking": True,
                "text": "张大嘴巴 啊",
                "ts": 1798781500000,
                "currentText": "张大嘴巴 啊",
                "lastSpokenText": "",
                "endedAt": None,
                "source": "essential_prompt",
            },
            "shadowProtectTerms": ["啊", "张大嘴巴", "a"],
            "last_read_prompt": "张大嘴巴 啊",
        },
    )
    assert r_state.status_code == 200, r_state.text

    # 2) 单次答错（consecutive_wrong=1）静默处理：0 条 AI 唤醒指令
    r_wrong1 = client.post(
        f"/api/profiles/{pid}/events",
        headers=hdr_a,
        json={
            "event": "stage.wrong",
            "lesson_id": "w01-math-count",
            "consecutive_wrong": 1,
            "selected": 2,
            "expected": 3,
            "client_id": "cli-1134-a",
            "voice_active": True,
        },
    )
    assert r_wrong1.status_code == 200, r_wrong1.text
    assert r_wrong1.json().get("event_ids") == [], f"单次答错不应触发 AI 提醒: {r_wrong1.json()}"

    # 3) 连续答错（consecutive_wrong=2）触发白名单温和点拨
    r_wrong2 = client.post(
        f"/api/profiles/{pid}/events",
        headers=hdr_a,
        json={
            "event": "stage.wrong",
            "lesson_id": "w01-math-count",
            "consecutive_wrong": 2,
            "selected": 2,
            "expected": 3,
            "client_id": "cli-1134-a",
            "voice_active": True,
        },
    )
    assert r_wrong2.status_code == 200, r_wrong2.text
    assert len(r_wrong2.json().get("event_ids") or []) >= 1, f"连错 2 次应触发卡壳点拨: {r_wrong2.json()}"

    # 4) 安全验证：跨用户 B 尝试写入用户 A 的 frontend/state 必须被拒绝（403/404）
    r_unauth = client.post(
        f"/api/profiles/{pid}/frontend/state",
        headers=hdr_b,
        json={"client_id": "cli-evil", "shadowProtectTerms": ["injected"]},
    )
    assert r_unauth.status_code in (403, 404), f"越权写入未拦截: {r_unauth.status_code}"
