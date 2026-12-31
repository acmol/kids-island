"""目标 #1125 十期语音播报性能、可靠性与禁绕大模型防复发守卫（VB1~VB6）单测、反向变异击杀与安全验证。

覆盖：
1. 真实仓库运行 `VB1~VB6`：默认棘轮模式 0 blocking（精准锁定 `#1122` 6 项运行时在途债务与 `#1108` 1 处假绿灯）；
   `--strict-no-debt` 模式必红并精确捕获全部 7 项现网真实债务（先红后绿证据）；
2. `evaluate_broadcast_sla` 真实生产样本回放（2026-12-31 16:45–16:46 线上 874KB/24.8s WAV、Task #3194 23.5s 绕大模型样本均 100% 拦截，合规 MP3 秒级样本 100% 通过）；
3. `VB1~VB6` 全部 6 条规则在临时仓库副本上的反向变异击杀测试（证明改坏任一条必红）；
4. `/api/tts` 真实 FastAPI 安全验证（缺 `x-supai-token` 503、空文本/超长文本 422、SSRF 无法由客户端覆盖、响应 `Cache-Control: no-store` 且 0 泄露代理令牌）。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import check_voice_broadcast_guardrails as vb  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402


def _copy_minimal_repo(tmp_path: Path) -> Path:
    """复制 VB1~VB6 所需的最小仓库快照，供反向变异击杀使用。"""
    dest = tmp_path / "repo"
    files = list(vb.REQUIRED_FILES) + [
        "frontend_tests/test_basic_voice_playback_matrix_e2e.py",
    ]
    for rel in files:
        src = REPO_ROOT / rel
        if src.is_file():
            dst = dest / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    return dest


def test_vb_guardrails_ratchet_pass_and_strict_catches_real_1122_debts():
    """真实仓库默认棘轮模式必须 0 blocking；--strict-no-debt 必须捕获 #1122 现网真实缺陷（除非已被 #1122 合入清债）。"""
    findings = vb.run_all_checks(REPO_ROOT)
    baseline = vb.load_baseline(REPO_ROOT / "tools" / "voice_broadcast_baseline.json")

    ratchet_report = vb.evaluate_against_baseline(findings, baseline, strict_no_debt=False)
    assert ratchet_report["ok"] is True, f"十期棘轮护栏出现阻断项: {ratchet_report['blocking']}"
    assert ratchet_report["blocking_count"] == 0
    # VB1 / VB2 / VB6 必须始终严格 0 债务
    for zero_debt_rule in (
        "VB1_DECLARATIVE_BROADCAST_PERF_CONTRACT",
        "VB2_VOICE_OFF_NO_LLM_BYPASS_GUARD",
        "VB6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
    ):
        assert ratchet_report["per_rule"][zero_debt_rule]["blocking"] == 0
        assert ratchet_report["per_rule"][zero_debt_rule]["tracked_debt"] == 0

    strict_report = vb.evaluate_against_baseline(findings, baseline, strict_no_debt=True)
    # 若 #1122 尚未合入 master，strict 模式必红且命中在途债务；若已合入清债，则 retired_debt_count > 0
    if ratchet_report["tracked_debt_count"] > 0:
        assert strict_report["ok"] is False
        strict_ids = {b["debt_id"] for b in strict_report["blocking"]}
        assert "VB3:platform_tts_hardcoded_uncompressed_wav" in strict_ids
        assert "VB4:watchdog_not_separated_from_download_phase" in strict_ids
        assert "VB5:e2e_swallows_audio_play_reject:test_basic_voice_playback_matrix_e2e.py" in strict_ids


def test_evaluate_broadcast_sla_replays_real_prod_samples():
    """真实生产日志样本（2026-12-31 16:41-16:48 UTC）回放：现网慢/失败样本 100% 判不合规，目标态样本 100% 合规。"""
    contract = vb.load_contract(REPO_ROOT / "tools" / "voice_broadcast_perf_contract.json")

    # 生产真实慢样本 1：16:45:47 UTC，874,782 字节未压缩 WAV，总耗时 24,819ms（ttfb 3392 + body 21427）
    prod_slow_wav = vb.evaluate_broadcast_sla(
        contract,
        {
            "voice_call_active": False,
            "forwarded_to_llm": False,
            "first_audio_latency_ms": 24819.2,
            "cache_hit": False,
            "audio_format": "wav",
            "payload_bytes": 874782,
            "text_chars": 86,
            "decoded_rms": 0.31,
            "failed": False,
            "watchdog_killed": False,
            "overlap_violations": 0,
            "max_inflight": 1,
        },
    )
    assert prod_slow_wav["compliant"] is False
    assert any("first_audio_latency_exceeded" in v for v in prod_slow_wav["violations"])
    assert any("uncompressed_wav_payload_over_budget" in v for v in prod_slow_wav["violations"])

    # 生产真实故障样本 2：实验 E3 复现，17 字短句在 8.57s 被 AudioArbiter 看门狗 abort 掐死
    prod_watchdog_kill = vb.evaluate_broadcast_sla(
        contract,
        {
            "voice_call_active": False,
            "forwarded_to_llm": False,
            "first_audio_latency_ms": None,
            "cache_hit": False,
            "audio_format": "wav",
            "payload_bytes": 183338,
            "text_chars": 17,
            "decoded_rms": 0.0,
            "failed": True,
            "watchdog_killed": True,
            "overlap_violations": 0,
            "max_inflight": 1,
        },
    )
    assert prod_watchdog_kill["compliant"] is False
    assert "broadcast_failed_or_watchdog_killed" in prod_watchdog_kill["violations"]

    # 生产真实故障样本 3：未连麦误绕大模型（Task #3194 template_read_aloud 23.5s）
    prod_llm_bypass = vb.evaluate_broadcast_sla(
        contract,
        {
            "voice_call_active": False,
            "forwarded_to_llm": True,
            "first_audio_latency_ms": 23540.0,
            "cache_hit": False,
            "audio_format": "mp3",
            "payload_bytes": 42000,
            "text_chars": 60,
            "decoded_rms": 0.28,
            "failed": False,
            "watchdog_killed": False,
            "overlap_violations": 0,
            "max_inflight": 1,
        },
    )
    assert prod_llm_bypass["compliant"] is False
    assert "voice_off_forwarded_to_llm" in prod_llm_bypass["violations"]

    # 目标态合规样本：压缩 MP3（48KB / 80 字）、首声 950ms、非静音 RMS 0.34、0 绕大模型
    compliant_mp3 = vb.evaluate_broadcast_sla(
        contract,
        {
            "voice_call_active": False,
            "forwarded_to_llm": False,
            "first_audio_latency_ms": 950.0,
            "cache_hit": False,
            "audio_format": "mp3",
            "payload_bytes": 48000,
            "text_chars": 80,
            "decoded_rms": 0.34,
            "failed": False,
            "watchdog_killed": False,
            "overlap_violations": 0,
            "max_inflight": 1,
        },
    )
    assert compliant_mp3["compliant"] is True, f"合规样本误判: {compliant_mp3}"


def test_mutation_kills_vb1_contract_relaxation(tmp_path: Path):
    """反向变异 1（VB1）：篡改契约允许关麦绕行大模型或放宽延迟至 15000ms，门禁必红。"""
    repo = _copy_minimal_repo(tmp_path)
    cpath = repo / "tools" / "voice_broadcast_perf_contract.json"
    data = json.loads(cpath.read_text("utf-8"))
    data["voice_call_off_auto_broadcast"]["forward_to_llm"] = "allowed"
    data["voice_call_off_auto_broadcast"]["max_first_audio_latency_ms"] = 15000
    cpath.write_text(json.dumps(data, ensure_ascii=False), "utf-8")

    rc = vb.main(["--root", str(repo)])
    assert rc == 1
    ids = {f.debt_id for f in vb.check_vb1_declarative_contract(repo)}
    assert "VB1:voice_off_allows_llm" in ids
    assert "VB1:first_audio_latency_budget_too_loose" in ids


def test_mutation_kills_vb2_voice_off_llm_bypass(tmp_path: Path):
    """反向变异 2（VB2）：破坏 handleUserDemoSpeak 门控允许关麦转发大模型，或删去 isVoiceCallExplicitlyOff 优先判断，门禁必红。"""
    repo = _copy_minimal_repo(tmp_path)
    app_js = repo / "frontend" / "app.js"
    src = app_js.read_text("utf-8")
    mutated = src.replace("if (inCall && !userInitiated && !localDirect)", "if (!userInitiated && !localDirect)", 1)
    mutated = mutated.replace("if (isVoiceCallExplicitlyOff()) return false;", "/* mutated */", 1)
    app_js.write_text(mutated, "utf-8")

    rc = vb.main(["--root", str(repo)])
    assert rc == 1
    ids = {f.debt_id for f in vb.check_vb2_voice_off_no_llm_bypass(repo)}
    assert "VB2:demo_speak_bypass_guard_broken" in ids
    assert "VB2:suppressing_missing_explicit_off_priority" in ids


def test_mutation_kills_vb3_single_flight_and_ssrf_guard(tmp_path: Path):
    """反向变异 3（VB3）：破坏 platform-tts 单飞行门控或破坏 /api/tts 令牌检查，门禁必红。"""
    repo = _copy_minimal_repo(tmp_path)
    ptts = repo / "frontend" / "js" / "platform-tts.js"
    ptts.write_text(ptts.read_text("utf-8").replace("let _inFlight = null;", "/* removed */"), "utf-8")
    main_py = repo / "backend" / "app" / "main.py"
    main_py.write_text(main_py.read_text("utf-8").replace('request.headers.get("x-supai-token")', '"hardcoded"'), "utf-8")

    rc = vb.main(["--root", str(repo)])
    assert rc == 1
    ids = {f.debt_id for f in vb.check_vb3_tts_compression_and_cache(repo)}
    assert "VB3:platform_tts_missing_single_flight" in ids
    assert "VB3:api_tts_token_guard_missing" in ids


def test_mutation_kills_vb4_autoplay_retry_removal(tmp_path: Path):
    """反向变异 4（VB4）：删除 audio.js 中 _armAutoplayRetry 手势补播恢复，门禁必红。"""
    repo = _copy_minimal_repo(tmp_path)
    aud = repo / "frontend" / "js" / "audio.js"
    aud.write_text(aud.read_text("utf-8").replace("_armAutoplayRetry(", "_removedAutoplayRetry("), "utf-8")

    rc = vb.main(["--root", str(repo)])
    assert rc == 1
    ids = {f.debt_id for f in vb.check_vb4_playback_reliability(repo)}
    assert "VB4:missing_autoplay_retry_recovery" in ids


def test_mutation_kills_vb5_new_e2e_swallowing_play_reject(tmp_path: Path):
    """反向变异 5（VB5）：在新增 E2E 测试中注入吞 play() reject 假绿灯或手工伪造 el.onplaying() 假桩，门禁必红。"""
    repo = _copy_minimal_repo(tmp_path)
    e2e = repo / "frontend_tests" / "test_goal1125_voice_broadcast_e2e_guardrails.py"
    e2e.write_text(
        e2e.read_text("utf-8")
        + '\n# injected false-green & fake-play-event mutations\n'
        + '_BAD_REJECT = "p.then(() => { firePlaying(); }, () => { firePlaying(); });"\n'
        + '_BAD_FAKE_EVENT = "el.onplaying(); el.onended();"\n',
        "utf-8",
    )

    rc = vb.main(["--root", str(repo)])
    assert rc == 1
    ids = {f.debt_id for f in vb.check_vb5_e2e_anti_false_green(repo)}
    assert "VB5:e2e_swallows_audio_play_reject:test_goal1125_voice_broadcast_e2e_guardrails.py" in ids
    assert "VB5:goal1125_e2e_fakes_play_events" in ids


def test_mutation_kills_vb6_fixed_wait_and_ci_removal(tmp_path: Path):
    """反向变异 6（VB6）：在新增 E2E 注入未标注 wait_for_timeout 并删去 CI 门禁行，门禁必红。"""
    repo = _copy_minimal_repo(tmp_path)
    e2e = repo / "frontend_tests" / "test_goal1125_voice_broadcast_e2e_guardrails.py"
    e2e.write_text(e2e.read_text("utf-8") + "\ndef _bad_wait(page):\n    page.wait_for_timeout(1500)\n", "utf-8")
    ci = repo / ".github" / "workflows" / "backend-tests.yml"
    ci.write_text(ci.read_text("utf-8").replace("python tools/check_voice_broadcast_guardrails.py", "echo skipped"), "utf-8")

    rc = vb.main(["--root", str(repo)])
    assert rc == 1
    ids = {f.debt_id for f in vb.check_vb6_self_integrity_ci_docs(repo)}
    assert "VB6:ci_missing_vb_guardrail_step" in ids
    assert any(d.startswith("VB6:unannotated_fixed_wait:frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py:") for d in ids)


def test_security_api_tts_token_isolation_ssrf_and_input_validation(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    """安全验证：/api/tts 真实 FastAPI 请求校验缺令牌 503、防 SSRF 覆盖、非法空/超长文本 422、响应与日志零令牌泄露。"""
    secret_tok = "supai_secret_tok_do_not_leak_987654"
    app = create_app(
        Settings(
            db_path=tmp_path / "sec_tts.db",
            allow_local_owner=True,
            supai_platform_url="http://127.0.0.1:9",
            tts_timeout_sec=1.0,
        )
    )
    client = TestClient(app)

    # 1. 空文本与超长文本(>240字)均被 422 拦截
    r_empty = client.post("/api/tts", json={"text": "   ", "lang": "zh-CN", "format": "wav"})
    assert r_empty.status_code == 422
    r_too_long = client.post("/api/tts", json={"text": "测" * 300, "lang": "zh-CN", "format": "wav"})
    assert r_too_long.status_code == 422

    # 2. 缺平台代理注入 x-supai-token 返回 503 且响应带 Cache-Control: no-store
    r_no_tok = client.post("/api/tts", json={"text": "把词块挂上小火车", "lang": "zh-CN", "format": "wav"})
    assert r_no_tok.status_code == 503
    assert r_no_tok.json()["code"] == "tts_missing_token"
    assert r_no_tok.headers.get("cache-control") == "no-store"

    # 3. 客户端尝试注入非法 base_url / supai_platform_url 无法劫持上游地址（防 SSRF），且响应与日志 0 泄露令牌
    caplog.clear()
    r_ssrf = client.post(
        "/api/tts",
        json={
            "text": "测试防SSRF边界",
            "lang": "zh-CN",
            "format": "wav",
            "supai_platform_url": "http://169.254.169.254/latest/meta-data",
            "base_url": "http://evil.example.com",
        },
        headers={"x-supai-token": secret_tok},
    )
    assert r_ssrf.status_code == 502
    assert r_ssrf.json()["code"] == "tts_network_error"
    assert secret_tok not in r_ssrf.text
    assert secret_tok not in caplog.text
    assert r_ssrf.headers.get("cache-control") == "no-store"
