"""目标 #1143 十一期防复发护栏单元测试、全量反向变异击杀（VS1~VS7）与 FastAPI 状态机/安全契约验证。"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from tools import check_voice_state_sync_nav_guardrails as guard

REPO_ROOT = Path(__file__).resolve().parents[2]


def _replace_js_block(src: str, anchor_pattern: str, replacement: str, max_len: int = 12000) -> str:
    blk = guard._extract_js_block(src, anchor_pattern, max_len=max_len)
    assert blk is not None, f"JS block not found for pattern: {anchor_pattern}"
    return src.replace(blk[0], replacement, 1)


def _replace_py_def(src: str, def_name: str, replacement: str) -> str:
    blk = guard._extract_py_def(src, def_name)
    assert blk is not None, f"Python def not found: {def_name}"
    return src.replace(blk[0], replacement, 1)


def _make_clean_sandbox_copy(tmp_path: Path) -> Path:
    """构造最小化且已全量清债的临时仓库副本（与并行 PR #150/#151/#153 合入顺序无关），用于验证 VS1~VS7 反向变异必红击杀。"""
    dst = tmp_path / "repo"
    for rel in guard.REQUIRED_FILES:
        src_f = REPO_ROOT / rel
        dst_f = dst / rel
        dst_f.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_f, dst_f)

    # 在副本中将基线清零，并以规范的“合规实现”覆盖尚未清债的局部函数，保证 strict_no_debt=True 全绿基线不受上游合入顺序影响
    (dst / "tools/voice_state_sync_nav_baseline.json").write_text(
        json.dumps({"schema_version": 1, "goal": 1143, "tracked_debts": {}}, ensure_ascii=False),
        encoding="utf-8",
    )

    # VS2 合规副本：bridge.js syncNow
    bridge_js = (dst / "frontend/js/bridge.js").read_text(encoding="utf-8")
    bridge_js = _replace_js_block(
        bridge_js,
        r"async\s+syncNow\s*\(",
        'async syncNow(reason = "periodic", { force = false } = {}) {\n'
        "    if (this.pausedForAuth) return null;\n"
        "    const profile = this.getProfile ? this.getProfile() : null;\n"
        "    if (!profile) return null;\n"
        "    if (this._syncInFlight) { this._pendingSync = reason; if (force) this._pendingForce = true; return null; }\n"
        "    return null;\n"
        "  }",
    )
    (dst / "frontend/js/bridge.js").write_text(bridge_js, encoding="utf-8")

    # VS2 / VS4 / VS5 / VS6 合规副本：frontend/app.js
    app_js = (dst / "frontend/app.js").read_text(encoding="utf-8")
    app_js = _replace_js_block(
        app_js,
        r"function\s+syncVoiceCallAudioSuppression\s*\(",
        'function syncVoiceCallAudioSuppression(reason = "voice_state") {\n'
        '  if (state.bridge) state.bridge.syncNow("voice_call_on", { force: true }).catch(() => {});\n'
        "  scheduleStateReport(true, { force: true });\n"
        "  return true;\n"
        "}",
    )
    if not re.search(r"(?:closeLayer|closeAllLayers|closeConflictLayers)\s*\(", guard._extract_js_block(app_js, r'if\s*\(\s*cmd\.op\s*===\s*"stage\.show"\s*\)', max_len=12000)[0]):
        app_js = app_js.replace(
            "state.stage.show(cmd, meta || {});",
            'if (cmd.kind !== "companion") closeLayer("lessons-layer");\n    state.stage.show(cmd, meta || {});',
            1,
        )
    drawer_blk = guard._extract_js_block(app_js, r"async\s+function\s+openLessonDrawer\s*\(", max_len=6000)
    assert drawer_blk is not None
    if not re.search(r"(?:stageToken|navSeq|drawerSeq|openSeq|drawerEpoch|stage\.getState|lessonDrawerCancelled)", drawer_blk[0]):
        patched_drawer = drawer_blk[0].replace(
            "{",
            "{\n  const drawerEpoch = state.stage ? state.stage.getState().token : 0;",
            1,
        )
        app_js = app_js.replace(drawer_blk[0], patched_drawer, 1)

    asst_blk = guard._extract_js_block(app_js, r'if\s*\(\s*tr\.role\s*===\s*"assistant"\s*\)', max_len=2500)
    assert asst_blk is not None
    if not re.search(r"setAssistantSpeaking\s*\(\s*true|noteAssistantTranscript\s*\(|markAiSpeaking|holdAiSpeaking|aiSpeaking\s*=\s*true", asst_blk[0]):
        patched_asst = asst_blk[0].replace(
            'state.subtitle.interruptLocalSpeech("sdk_assistant_transcript");',
            'state.subtitle.setAssistantSpeaking(true, "sdk_assistant_transcript");\n          state.subtitle.interruptLocalSpeech("sdk_assistant_transcript");',
            1,
        )
        app_js = app_js.replace(asst_blk[0], patched_asst, 1)
    (dst / "frontend/app.js").write_text(app_js, encoding="utf-8")

    # VS2 合规副本：frontend/js/sdk-actions.js
    sdk_act = (dst / "frontend/js/sdk-actions.js").read_text(encoding="utf-8")
    nav_js_blk = guard._extract_js_block(sdk_act, r'if\s*\(\s*name\s*===\s*"navigate_stage"\s*\)')
    assert nav_js_blk is not None
    if not re.search(r"(?:voice_active|voice_explicit_off|syncNow\s*\(|ensureVoiceSynced)", nav_js_blk[0]):
        patched_nav_js = nav_js_blk[0].replace(
            "try {",
            'try {\n      if (state.bridge && state.bridge.syncNow) await state.bridge.syncNow("sdk_nav", { force: true });',
            1,
        )
        sdk_act = sdk_act.replace(nav_js_blk[0], patched_nav_js, 1)
    (dst / "frontend/js/sdk-actions.js").write_text(sdk_act, encoding="utf-8")

    # VS3 合规副本：backend/app/bridge.py & backend/app/main.py
    bridge_py = (dst / "backend/app/bridge.py").read_text(encoding="utf-8")
    rec_blk = guard._extract_py_def(bridge_py, "record_client_voice")
    assert rec_blk is not None
    if not re.search(r"(?:voice_seq|state_seq|voice_epoch|client_ts|voice_updated_at|stale|older|monotonic|ts\s*<\s*cur\.last_seen)", rec_blk[0]):
        patched_rec = rec_blk[0].replace(
            "if cur is None:",
            "if cur is not None and ts < cur.last_seen:\n                return\n            if cur is None:",
            1,
        )
        bridge_py = bridge_py.replace(rec_blk[0], patched_rec, 1)
    (dst / "backend/app/bridge.py").write_text(bridge_py, encoding="utf-8")

    main_py = (dst / "backend/app/main.py").read_text(encoding="utf-8")
    main_py = main_py.replace(
        'open_layer = sb_snap_dict.get("open_layer") or hub_snap.get("open_layer")',
        'open_layer = hub_snap.get("open_layer") if float(hub_state.get("updated_at") or 0) >= float(sb_snap_dict.get("updated_at") or 0) else sb_snap_dict.get("open_layer")',
    )
    gblk = guard._extract_py_def(main_py, "_guard_agent_stage_switch_voice_on")
    assert gblk is not None
    if "correction_hint" not in gblk[0]:
        patched_gblk = gblk[0].replace(
            '"target_client_id": target_cid,',
            '"target_client_id": target_cid,\n                    "correction_hint": "请让孩子点击顶部波波语音开关重新开启通话后再切课",',
            1,
        )
        main_py = main_py.replace(gblk[0], patched_gblk, 1)
    nblk = guard._extract_py_def(main_py, "agent_navigate")
    assert nblk is not None
    if "parent_private" not in nblk[0] and "parent-layer" not in nblk[0]:
        patched_nblk = nblk[0].replace(
            '_guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="agent_navigate")',
            '_guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="agent_navigate")\n        _cur_layer = (app.state.state_bridge.status(pid, now=now_ts).get("snapshot") or {}).get("open_layer")\n        _is_parent_private = (_cur_layer == "parent_private")',
            1,
        )
        main_py = main_py.replace(nblk[0], patched_nblk, 1)
    (dst / "backend/app/main.py").write_text(main_py, encoding="utf-8")

    # VS5 合规副本：kit.js（VM.parseNumber 已由 #1144 修复；仅补 VoiceCall.on 去重）
    kit_js = (dst / "templates_src/kit.js").read_text(encoding="utf-8")
    kit_js = kit_js.replace(
        'on: function (kind, fn) { if (vcListeners[kind] && typeof fn === "function") vcListeners[kind].push(fn); },',
        'on: function (kind, fn) { if (vcListeners[kind] && typeof fn === "function" && vcListeners[kind].indexOf(fn) < 0) vcListeners[kind].push(fn); },',
    )
    (dst / "templates_src/kit.js").write_text(kit_js, encoding="utf-8")
    return dst


def test_vs1_to_vs7_ratchet_passes_on_repo() -> None:
    """十一期 VS1~VS7 守卫在当前仓库棘轮模式下必须 0 阻断通过，且 VS1/VS6(安全与语速)/VS7 严格 0 债务。"""
    rep = guard.run_audit(REPO_ROOT, strict_no_debt=False)
    assert rep["ok"] is True, json.dumps(rep["blocking"], ensure_ascii=False, indent=2)
    assert rep["blocking_count"] == 0
    assert rep["per_rule"]["VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT"] == {"blocking": 0, "tracked_debt": 0}
    assert rep["per_rule"]["VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT"] == {"blocking": 0, "tracked_debt": 0}
    # 确认语速、安全及已合入的 #1144 5 项核心项均为 0 债务
    for item in rep["tracked_debts"]:
        assert "speech_rate" not in item["debt_id"]
        assert "slowdown" not in item["debt_id"]
        assert "security_" not in item["debt_id"]
        assert item["debt_id"] not in (
            "VS5:count_bond_raw_transcript_auto_place_and_submit",
            "VS5:flash_card_raw_transcript_auto_click",
            "VS5:pattern_strip_raw_transcript_auto_click",
            "VS5:kit_parse_number_missing_formula_rejection",
            "VS5:app_js_forwards_partial_voice_call_transcript",
        )


def test_clean_sandbox_passes_strict_no_debt(tmp_path: Path) -> None:
    """确认合规副本在 strict_no_debt=True 下全规则严格 0 债务绿灯，作为所有反向变异测试的干净基线。"""
    dst = _make_clean_sandbox_copy(tmp_path)
    rep = guard.run_audit(dst, strict_no_debt=True)
    assert rep["ok"] is True, json.dumps(rep["blocking"], ensure_ascii=False, indent=2)
    assert rep["blocking_count"] == 0


@pytest.mark.parametrize(
    "mutation_name,rel_path,mutator,expected_debt_prefix",
    [
        (
            "VS1_weaken_zh_speech_rate_floor",
            "tools/voice_state_sync_nav_contract.json",
            lambda s: s.replace('"min_zh_speech_rate": 0.92', '"min_zh_speech_rate": 0.75'),
            "VS1:zh_speech_rate_floor_weakened",
        ),
        (
            "VS1_disable_raw_number_guard",
            "tools/voice_state_sync_nav_contract.json",
            lambda s: s.replace('"forbid_raw_number_auto_place_and_submit": true', '"forbid_raw_number_auto_place_and_submit": false'),
            "VS1:raw_number_guard_disabled",
        ),
        (
            "VS2_reintroduce_sync_inflight_drop",
            "frontend/js/bridge.js",
            lambda s: _replace_js_block(
                s,
                r"async\s+syncNow\s*\(",
                'async syncNow(reason = "periodic", { force = false } = {}) {\n    if (!profile || this._syncInFlight) return null;\n  }',
            ),
            "VS2:bridge_sync_inflight_silent_drop",
        ),
        (
            "VS2_remove_dual_channel_state_report_flush",
            "frontend/app.js",
            lambda s: _replace_js_block(
                s,
                r"function\s+syncVoiceCallAudioSuppression\s*\(",
                'function syncVoiceCallAudioSuppression(reason = "voice_state") {\n  if (state.bridge) state.bridge.syncNow("voice_call_on", { force: true }).catch(() => {});\n  return true;\n}',
            ),
            "VS2:voice_toggle_missing_dual_channel_sync",
        ),
        (
            "VS2_remove_sdk_navigate_voice_alignment",
            "frontend/js/sdk-actions.js",
            lambda s: _replace_js_block(
                s,
                r'if\s*\(\s*name\s*===\s*"navigate_stage"\s*\)',
                'if (name === "navigate_stage") {\n    return await state.api.post("/api/agent/navigate", { profile_id: state.profile.id, client_id: cid, lesson_id: p.lesson_id || null });\n  }',
            ),
            "VS2:sdk_navigate_stage_missing_voice_alignment",
        ),
        (
            "VS3_reintroduce_sticky_open_layer_or",
            "backend/app/main.py",
            lambda s: re.sub(
                r"open_layer\s*=\s*[^\n]+",
                'open_layer = sb_snap_dict.get("open_layer") or hub_snap.get("open_layer")',
                s,
                count=1,
            ),
            "VS3:agent_state_sticky_open_layer_or",
        ),
        (
            "VS3_remove_stale_voice_guard",
            "backend/app/bridge.py",
            lambda s: _replace_py_def(
                _replace_py_def(
                    s,
                    "record_client_voice",
                    "    def record_client_voice(self, pid, client_id, voice_active, now=None, *, voice_explicit_off=None):\n        return None\n",
                ),
                "sync_state",
                "    def sync_state(self, pid, *, client_id, visibility='visible', voice_active=None, voice_explicit_off=None, reason='periodic', snapshot=None, recent_actions=None, now=None):\n        return {'ok': True}\n",
            ),
            "VS3:backend_bridge_missing_stale_voice_guard",
        ),
        (
            "VS3_remove_409_correction_hint",
            "backend/app/main.py",
            lambda s: _replace_py_def(
                s,
                "_guard_agent_stage_switch_voice_on",
                '    def _guard_agent_stage_switch_voice_on(pid: int, target_cid: str | None, *, now_ts: float, action: str) -> None:\n        raise HTTPException(409, detail={"error": "target_voice_call_off", "target_client_id": target_cid})\n',
            ),
            "VS3:voice_off_409_missing_correction_hint",
        ),
        (
            "VS4_remove_stage_show_close_layer",
            "frontend/app.js",
            lambda s: _replace_js_block(
                s,
                r'if\s*\(\s*cmd\.op\s*===\s*"stage\.show"\s*\)',
                'if (cmd.op === "stage.show") {\n    state.stage.show(cmd, meta || {});\n    return;\n  }',
                max_len=12000,
            ),
            "VS4:apply_command_stage_show_missing_close_conflict_layers",
        ),
        (
            "VS4_remove_open_lesson_drawer_stale_guard",
            "frontend/app.js",
            lambda s: _replace_js_block(
                s,
                r"async\s+function\s+openLessonDrawer\s*\(",
                'async function openLessonDrawer() {\n  const ctrl = await ensureLessonDrawer();\n  ctrl.renderLessonDrawer();\n  showLayer("lessons-layer");\n}',
                max_len=6000,
            ),
            "VS4:open_lesson_drawer_missing_async_stale_guard",
        ),
        (
            "VS5_reintroduce_count_bond_raw_transcript",
            "templates_src/count_bond.src.html",
            lambda s: s.replace(
                "loadRound();",
                'Kit.VoiceCall.on("transcript", function (ev) { if (ev && ev.transcript) submitVoiceNumber(ev); });\n    loadRound();',
                1,
            ),
            "VS5:count_bond_raw_transcript_auto_place_and_submit",
        ),
        (
            "VS5_remove_kit_formula_rejection",
            "templates_src/kit.js",
            lambda s: _replace_js_block(
                s,
                r"VM\.parseNumber\s*=\s*function\s*\(",
                "VM.parseNumber = function (text) {\n    var raw = VM.normalize(text);\n    if (!raw) return null;\n    var m = raw.match(/\\d{1,3}/);\n    return m ? parseInt(m[0], 10) : null;\n  }",
            ),
            "VS5:kit_parse_number_missing_formula_rejection",
        ),
        (
            "VS5_reintroduce_duplicate_voicecall_listener",
            "templates_src/kit.js",
            lambda s: _replace_js_block(
                s,
                r"on\s*:\s*function\s*\(\s*kind\s*,\s*fn(?:\s*,\s*opts)?\s*\)",
                'on: function (kind, fn) { if (vcListeners[kind] && typeof fn === "function") vcListeners[kind].push(fn); }',
                max_len=1200,
            ),
            "VS5:kit_voicecall_on_duplicate_listener_leak",
        ),
        (
            "VS6_slow_down_zh_speech_rate_forbidden",
            "frontend/js/audio.js",
            lambda s: s.replace("u.rate = isEn ? 0.86 : 0.92;", "u.rate = isEn ? 0.86 : 0.78;"),
            "VS6:speech_rate_slowed_down_audio_js",
        ),
        (
            "VS6_inject_tts_playback_slowdown_forbidden",
            "frontend/js/platform-tts.js",
            lambda s: s + "\nconst _badSlow = { playbackRate: 0.82 };\n",
            "VS6:tts_or_playback_slowdown:frontend/js/platform-tts.js",
        ),
        (
            "VS6_weaken_voice_off_409_security_guard",
            "backend/app/main.py",
            lambda s: s.replace('"error": "target_voice_call_off",', '"error": "ignored_off",'),
            "VS6:security_voice_off_409_guard_missing",
        ),
        (
            "VS6_remove_assistant_transcript_ai_speaking_guard",
            "frontend/app.js",
            lambda s: _replace_js_block(
                s,
                r'if\s*\(\s*tr\.role\s*===\s*"assistant"\s*\)',
                'if (tr.role === "assistant") {\n        state.subtitle.interruptLocalSpeech("sdk_assistant_transcript");\n      }',
                max_len=2500,
            ),
            "VS6:assistant_transcript_missing_ai_speaking_guard",
        ),
        (
            "VS7_inject_unannotated_fixed_wait_in_e2e",
            "frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py",
            lambda s: s + "\ndef _bad_wait(page):\n    page.wait_for_timeout(500)\n",
            "VS7:e2e_unannotated_fixed_wait:",
        ),
        (
            "VS7_remove_ci_step_in_workflow",
            ".github/workflows/backend-tests.yml",
            lambda s: s.replace("check_voice_state_sync_nav_guardrails.py", "removed_guard.py"),
            "VS7:ci_missing_vs_guardrails",
        ),
    ],
)
def test_reverse_mutation_kills_every_vs_rule(
    tmp_path: Path,
    mutation_name: str,
    rel_path: str,
    mutator,
    expected_debt_prefix: str,
) -> None:
    """反向变异验证：破坏 VS1~VS7 任意一条不变量（含调慢语速、算式误触、同步丢包、安全削弱），守卫必须红灯精准击杀。"""
    dst = _make_clean_sandbox_copy(tmp_path)
    target_file = dst / rel_path
    before = target_file.read_text(encoding="utf-8")
    after = mutator(before)
    assert after != before, f"mutation {mutation_name} did not alter {rel_path}"
    target_file.write_text(after, encoding="utf-8")

    rep = guard.run_audit(dst, strict_no_debt=True)
    assert rep["ok"] is False, f"mutation {mutation_name} was NOT killed!"
    hit_ids = [b["debt_id"] for b in rep["blocking"]]
    assert any(h.startswith(expected_debt_prefix) for h in hit_ids), (
        f"mutation {mutation_name} expected prefix {expected_debt_prefix!r}, got {hit_ids}"
    )


def test_backend_voice_off_on_roundtrip_and_security_boundaries() -> None:
    """真实 FastAPI 状态机与安全契约：关麦 409 底线、重开语音恢复 200、家长区隐私零泄露、伪造 client_secret 409 拦截。"""
    with tempfile.TemporaryDirectory() as td:
        app = create_app(Settings(db_path=Path(td) / "contract.db"))
        with TestClient(app) as client:
            pid = client.post("/api/profiles", json={"nickname": "小探险家", "age": 5}).json()["id"]
            cid = "tab-vs1143-roundtrip"
            sec = "secret-valid-123456789"

            # 1. 初始开麦态
            r_on1 = client.post(
                f"/api/profiles/{pid}/bridge/sync",
                json={
                    "client_id": cid,
                    "client_secret": sec,
                    "visibility": "visible",
                    "voice_active": True,
                    "voice_explicit_off": False,
                    "reason": "boot",
                    "snapshot": {"stage_kind": "companion", "open_layer": None},
                    "recent_actions": [],
                },
            )
            assert r_on1.status_code == 200

            # 2. 用户关闭语音通话 -> 远端 navigate_stage 必须硬返回 409 target_voice_call_off（安全底线不退化）
            r_off = client.post(
                f"/api/profiles/{pid}/bridge/sync",
                json={
                    "client_id": cid,
                    "client_secret": sec,
                    "visibility": "visible",
                    "voice_active": False,
                    "voice_explicit_off": True,
                    "reason": "voice_call_off",
                    "snapshot": {"stage_kind": "companion", "open_layer": None},
                    "recent_actions": [{"action": "voice_call_off", "target": "关闭通话"}],
                },
            )
            assert r_off.status_code == 200
            r_nav_blocked = client.post(
                "/api/agent/navigate",
                json={"profile_id": pid, "client_id": cid, "lesson_id": "w09-math-add"},
            )
            assert r_nav_blocked.status_code == 409
            assert r_nav_blocked.json()["detail"]["error"] == "target_voice_call_off"

            # 3. 用户重开语音通话（voice_call_on 清零 voice_explicit_off）-> 立即 navigate_stage 必须恢复 200
            r_on2 = client.post(
                f"/api/profiles/{pid}/bridge/sync",
                json={
                    "client_id": cid,
                    "client_secret": sec,
                    "visibility": "visible",
                    "voice_active": True,
                    "voice_explicit_off": False,
                    "reason": "voice_call_on",
                    "snapshot": {"stage_kind": "companion", "open_layer": None},
                    "recent_actions": [{"action": "voice_call_on", "target": "开启通话"}],
                },
            )
            assert r_on2.status_code == 200
            r_nav_ok = client.post(
                "/api/agent/navigate",
                json={"profile_id": pid, "client_id": cid, "lesson_id": "w09-math-add"},
            )
            assert r_nav_ok.status_code == 200
            assert r_nav_ok.json()["lesson"]["id"] == "w09-math-add"

            # 4. 安全验证：家长私密层打开时，get_stage_state 必须脱敏清空 interactive_actions 且不泄露敏感词
            r_priv = client.post(
                f"/api/profiles/{pid}/bridge/sync",
                json={
                    "client_id": cid,
                    "client_secret": sec,
                    "visibility": "visible",
                    "voice_active": True,
                    "voice_explicit_off": False,
                    "reason": "layer_open",
                    "snapshot": {
                        "stage_kind": "companion",
                        "open_layer": "parent_private",
                        "interactive_actions": [{"action_id": "secret_parent_btn", "label": "家长锁答案42"}],
                    },
                    "recent_actions": [{"action": "layer_open", "target": "parent_private"}],
                },
            )
            assert r_priv.status_code == 200
            st_priv = client.get(f"/api/agent/state?profile_id={pid}").json()
            assert st_priv["interactive_actions"] == []
            assert st_priv["stage_context"].get("open_layer") == "parent_private"
            assert "家长锁答案42" not in json.dumps(st_priv["interactive_actions"], ensure_ascii=False)

            # 5. 安全验证：伪造/错误 client_secret 通过 /api/stage/navigate 远端切关必须被 409 拦截
            r_forged = client.post(
                "/api/stage/navigate",
                json={
                    "profile_id": pid,
                    "client_id": cid,
                    "client_secret": "wrong-forged-secret-000",
                    "lesson_id": "hanzi-blocks-huiyi",
                },
            )
            assert r_forged.status_code == 409
            assert r_forged.json()["detail"]["error"] == "remote_stage_navigate_blocked"
