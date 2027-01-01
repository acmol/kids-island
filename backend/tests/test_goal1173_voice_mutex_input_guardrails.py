"""目标 #1173 十二期全仓音频互斥、30 模板语音输入防误触与语速禁调慢护栏（VM1~VM6）单元测试与反向变异击杀。"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from tools import check_voice_mutex_and_input_guardrails as guard
from tools import check_voice_state_sync_nav_guardrails as v11_guard

REPO_ROOT = Path(__file__).resolve().parents[2]


def _copy_minimal_repo(tmp_path: Path) -> Path:
    """构造完整隔离副本用于真实反向变异击杀测试（不污染工作区，秒级完成）。"""
    dst = tmp_path / "repo"
    copy_dirs = ("frontend/js", "templates_src", "tools", "backend/app", ".github/workflows")
    for rel_dir in copy_dirs:
        src_d = REPO_ROOT / rel_dir
        if src_d.is_dir():
            shutil.copytree(src_d, dst / rel_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (dst / "templates").mkdir(parents=True, exist_ok=True)
    for name in ("sample_tap.html", "stage_count.html"):
        shutil.copy2(REPO_ROOT / "templates" / name, dst / "templates" / name)
    for rel_file in (
        "frontend/app.js",
        "site.json",
        "docs/postmortems/goal-1173-voice-mutex-and-input-guardrails-reflection.md",
        "docs/acceptance/goal-1173-voice-mutex-input-guardrails.md",
        "docs/design/voice-audio-wakeup-invariants.md",
        "backend/tests/test_goal1173_voice_mutex_input_guardrails.py",
        "frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py",
    ):
        src_f = REPO_ROOT / rel_file
        dst_f = dst / rel_file
        dst_f.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_f, dst_f)
    return dst


def test_vm1_to_vm6_strict_no_debt_passes_on_repo() -> None:
    """十二期 VM1~VM6 与十一期 VS1~VS7 在当前仓库均必须严格 0 债务全绿。"""
    rep = guard.run_audit(REPO_ROOT)
    assert rep["ok"] is True, json.dumps(rep["blocking"], ensure_ascii=False, indent=2)
    assert rep["blocking_count"] == 0
    for rule_name, cnt in rep["per_rule"].items():
        assert cnt == 0, f"{rule_name} blocking={cnt}"

    rep_v11 = v11_guard.run_audit(REPO_ROOT, strict_no_debt=True)
    assert rep_v11["ok"] is True, json.dumps(rep_v11["blocking"], ensure_ascii=False, indent=2)
    assert rep_v11["blocking_count"] == 0
    assert rep_v11["tracked_debt_count"] == 0


def test_all_30_templates_exhaustively_classified() -> None:
    """核验全仓 30 个模板（28 templates_src + 2 直出）100% 登记在十二期契约矩阵中。"""
    contract = json.loads((REPO_ROOT / "tools/voice_mutex_input_contract.json").read_text(encoding="utf-8"))
    matrix = contract["template_voice_input_matrix"]
    total = sum(len(v) for v in matrix.values())
    assert total >= 30, f"全仓模板总数异常: {total}"
    assert "science_lab" in matrix["strict_nav_helper"]
    assert "count_bond" in matrix["passive_reject_only"]
    assert "english_phonics_lab" in matrix["controlled_voice_interactive"]
    assert "stage_count" in matrix["none"]


@pytest.mark.parametrize(
    "mutation_name,rel_path,mutator,expected_code_prefix",
    [
        (
            "VM1_add_unregistered_template_fails",
            "templates_src/_mutated_unregistered.src.html",
            lambda _s: "<!doctype html><html><body><script>Kit.speak('hi');</script></body></html>",
            "VM1:unregistered_template:_mutated_unregistered",
        ),
        (
            "VM2_alias_speech_synthesis_bypass_in_template_killed",
            "templates_src/english_phonics_lab.src.html",
            lambda s: s + "\n<script>function bad(){ var s = window.speechSynthesis; var u = new SpeechSynthesisUtterance('hi'); s.speak(u); }</script>\n",
            "VM2:raw_speech_synthesis_bypass:templates_src/english_phonics_lab.src.html",
        ),
        (
            "VM2_raw_new_audio_bypass_in_frontend_js_killed",
            "frontend/js/companion.js",
            lambda s: s + "\nexport function _badPlay(){ return new Audio('/x.mp3').play(); }\n",
            "VM2:raw_html_audio_bypass:frontend/js/companion.js",
        ),
        (
            "VM2_remove_preplay_yield_gate_in_platform_tts_killed",
            "frontend/js/platform-tts.js",
            lambda s: s.replace("_prePlayYielded", "_removedGate"),
            "VM2:platform_tts_missing_preplay_yield_gate",
        ),
        (
            "VM3_science_lab_casual_word_auto_next_killed",
            "templates_src/science_lab.src.html",
            lambda s: s.replace(
                'if (Kit.VoiceCall.matchExactCommand(txt, /^(?:朗读|读一遍|念一遍)$/)) { act("read_aloud", {}); }',
                'if (/太阳|下雨/.test(txt) && currentLabCtrl) { currentLabCtrl.next(); }',
            ),
            "VM3:strict_nav_helper_mutates_game_state:science_lab",
        ),
        (
            "VM3_math_lab_missing_dedup_key_listener_leak_killed",
            "templates_src/math_lab_g35.src.html",
            lambda s: s.replace(', { key: "stage_transcript" });', ");"),
            "VM3:strict_nav_helper_missing_dedup_key:math_lab_g35",
        ),
        (
            "VM3_count_bond_reintroduce_raw_parse_number_killed",
            "templates_src/count_bond.src.html",
            lambda s: s.replace(
                'console.info("[kids-island][count_bond] passive_transcript_ignored", {',
                'var n = Kit.voiceMatch.parseNumber(ev.transcript); if (n) submitVoiceNumber({ number: n }); console.info("[kids-island][count_bond] passive_transcript_ignored", {',
            ),
            "VM3:passive_reject_template_auto_action:count_bond",
        ),
        (
            "VM1_weaken_kit_en_rate_floor_to_086_killed",
            "tools/voice_mutex_input_contract.json",
            lambda s: s.replace('"kit_js_min_en_rate": 0.88', '"kit_js_min_en_rate": 0.86'),
            "VM1:rate_floor_weakened:kit_js_min_en_rate",
        ),
        (
            "VM4_slow_down_audio_js_zh_rate_killed",
            "frontend/js/audio.js",
            lambda s: s.replace("u.rate = isEn ? 0.86 : 0.92;", "u.rate = isEn ? 0.86 : 0.78;"),
            "VM4:audio_js_speech_rate_slowed",
        ),
        (
            "VM4_slow_down_kit_js_en_rate_to_086_killed",
            "templates_src/kit.js",
            lambda s: s.replace("if (isEn) { u.pitch = 1.08; }", "if (isEn) { u.rate = 0.86; u.pitch = 1.08; }"),
            "VM4:kit_js_en_rate_slowed",
        ),
        (
            "VM4_reintroduce_template_dynamic_opts_rate_killed",
            "templates_src/english_phonics_lab.src.html",
            lambda s: s.replace("target: opts.target || \"\"", "target: opts.target || \"\" /* */; var _r = opts.rate;"),
            "VM4:template_rate_override_forbidden:english_phonics_lab.src",
        ),
        (
            "VM4_inject_backend_slow_speed_ratio_killed",
            "backend/app/main.py",
            lambda s: s + "\n_BAD_TTS_SLOW = {'speed_ratio': 0.80}\n",
            "VM4:global_speed_slowdown:backend/app/main.py",
        ),
        (
            "VM5_remove_409_correction_hint_killed",
            "backend/app/main.py",
            lambda s: s.replace('"correction_hint":', '"ignored_hint":'),
            "VM5:voice_off_409_or_hint_missing",
        ),
        (
            "VM6_inject_unannotated_fixed_wait_killed",
            "frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py",
            lambda s: s + "\ndef _bad_wait(p):\n    p.wait_for_timeout(300)\n",
            "VM6:e2e_unannotated_fixed_wait:",
        ),
    ],
)
def test_reverse_mutation_kills_every_vm_rule(
    tmp_path: Path,
    mutation_name: str,
    rel_path: str,
    mutator,
    expected_code_prefix: str,
) -> None:
    """反向变异验证：注入音频绕过、闲聊推进、监听器泄漏或语速调慢，VM1~VM6 必须 100% 精准击杀。"""
    dst = _copy_minimal_repo(tmp_path)
    assert guard.run_audit(dst)["ok"] is True, "干净副本应 100% 通过 VM1~VM6"

    target = dst / rel_path
    before = target.read_text(encoding="utf-8") if target.exists() else ""
    after = mutator(before)
    assert after != before, f"mutation {mutation_name} did not alter {rel_path}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(after, encoding="utf-8")

    rep = guard.run_audit(dst)
    assert rep["ok"] is False, f"mutation {mutation_name} was NOT killed!"
    codes = [b["code"] for b in rep["blocking"]]
    assert any(c.startswith(expected_code_prefix) for c in codes), (
        f"mutation {mutation_name} expected prefix {expected_code_prefix!r}, got {codes}"
    )


def test_backend_voice_off_409_includes_correction_hint() -> None:
    """安全与可恢复性真测：关麦态调用 /api/agent/navigate 必须硬返 409 target_voice_call_off 且携带结构化 correction_hint。"""
    with tempfile.TemporaryDirectory() as td:
        app = create_app(Settings(db_path=Path(td) / "v12.db"))
        with TestClient(app) as client:
            pid = client.post("/api/profiles", json={"nickname": "小护栏", "age": 5}).json()["id"]
            cid = "tab-vm1173-sec"
            sec = "secret-vm1173-abcdef"
            r_off = client.post(
                f"/api/profiles/{pid}/bridge/sync",
                json={
                    "client_id": cid,
                    "client_secret": sec,
                    "visibility": "visible",
                    "voice_active": False,
                    "voice_explicit_off": True,
                    "reason": "voice_call_off",
                },
            )
            assert r_off.status_code == 200

            r_nav = client.post(
                "/api/agent/navigate",
                json={"profile_id": pid, "client_id": cid, "lesson_id": "w03-math-compare"},
            )
            assert r_nav.status_code == 409
            detail = r_nav.json()["detail"]
            assert detail["error"] == "target_voice_call_off"
            assert detail.get("correction_hint") and "语音通话" in detail["correction_hint"]
