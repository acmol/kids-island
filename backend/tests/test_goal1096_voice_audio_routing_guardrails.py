"""目标 #1096 语音播报三通道路由契约与拼音发音九期防复发守卫（VA1~VA6）单测、真实日志回放、反向变异击杀与安全验证。

覆盖范围：
1. 默认棘轮模式（RATCHET）全绿 + 严格零债务模式（--strict-no-debt）先红精准暴露 #1094 在途债务（证明守卫非空壳）；
2. Task #3194（2026-12-31 04:18Z–04:21Z，pinyin-s1-aoe）真实线上事件序列先红后绿回放：
   - 复刻 master@6ee4658 缺陷路由器 → 真实回放全部违例红灯（主动点播 0 声音、反冲 template_read_aloud/request_hint、裸字母 a 交 AI）；
   - 按 VA1 声明式三通道契约求值器 evaluate_audio_route() 回放 → 全部通过绿灯；
3. 12 项定向反向变异击杀（全量 VA1~VA6，独立 tmp_path 副本零污染真实工作区）：
   - 模拟篡改 VA1 契约、恢复 VA2 连麦一刀切静音/反冲 template_read_aloud/HELP_HINT_BTN_RE 误伤 btn-hear、
     破坏 VA3 拼音课程包新增裸字母/撤除拼音通道、破坏 VA4 仲裁/打断/脱敏、破坏 VA5 kit.js/模板 setReadAloud、
     撤除 VA6 CI 步骤/复盘关键条款，全部必返回非 0 退出码并精准命中目标规则 ID；
4. 安全与健壮性验证：
   - 家长私密层 parent_private 与盲听 blindForbidden 脱敏守卫不可被绕过；
   - AudioArbiter 凭据脱敏正则与 stripSayPrefix 不可被破坏；
   - 非法/损坏 JSON 契约文件安全报错拦截不崩溃。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_voice_audio_routing_guardrails as va_guard


def _copy_va_repo(tmp_path: Path) -> Path:
    """构造独立隔离仓库副本供反向变异击杀与先红后绿修复态验证（零修改工作区）。"""
    for rel in va_guard.REQUIRED_FILES:
        src = REPO_ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for tpl in sorted((REPO_ROOT / "templates_src").glob("*.src.html")):
        dst = tmp_path / "templates_src" / tpl.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tpl, dst)
    sc = REPO_ROOT / "templates/stage_count.html"
    if sc.is_file():
        dst = tmp_path / "templates/stage_count.html"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sc, dst)
    return tmp_path


def _apply_compliant_1094_patch(clone: Path) -> None:
    """确认隔离副本已处于 #1094 合规态（--strict-no-debt 严格 0 债务），供后续反向变异击杀使用。"""
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), strict_no_debt=True)
    assert rep["ok"] and rep["blocking_count"] == 0, rep["blocking"]


# ---------- 1. 默认棘轮模式与严格模式（先红后绿） ----------


def test_va_guardrails_pass_in_ratchet_mode():
    """九期守卫默认棘轮与严格零债务模式均 0 阻断、0 残账，VA1~VA6 全部 0 债务。"""
    findings = va_guard.run_all_checks(REPO_ROOT)
    rep = va_guard.evaluate_findings(findings, baseline_path=va_guard.DEFAULT_BASELINE, strict_no_debt=False)
    assert rep["ok"], f"VA1~VA6 存在阻断违规:\n{json.dumps(rep['blocking'], ensure_ascii=False, indent=2)}"
    assert rep["blocking_count"] == 0
    assert rep["tracked_debt_count"] == 0
    assert rep["retired_debt_count"] == 0
    assert rep["by_rule"]["VA1_DECLARATIVE_AUDIO_ROUTING_CONTRACT"] == {"blocking": 0, "tracked_debt": 0}
    assert rep["by_rule"]["VA6_SELF_INTEGRITY_CI_AND_DOCS"] == {"blocking": 0, "tracked_debt": 0}
    assert va_guard.main(["--root", str(REPO_ROOT)]) == 0
    assert va_guard.main(["--root", str(REPO_ROOT), "--strict-no-debt"]) == 0


def test_va_guardrails_strict_mode_red_before_fix_and_green_after_fix(tmp_path: Path):
    """先红后绿：当前已完成 #1094 清债严格模式 0 债务绿灯；在副本还原 #1094 修复前缺陷必精确红灯拦截。"""
    # 当前仓库已合规：--strict-no-debt 必须 0 阻断通过
    strict_now = va_guard.evaluate_findings(va_guard.run_all_checks(REPO_ROOT), strict_no_debt=True)
    assert strict_now["ok"] and strict_now["blocking_count"] == 0
    assert va_guard.main(["--root", str(REPO_ROOT), "--strict-no-debt"]) == 0

    # 反向还原修复前缺陷副本：严格模式必红并精准命中 VA2/VA3 全部核心规则
    clone = _copy_va_repo(tmp_path)
    app_p = clone / "frontend/app.js"
    app_p.write_text(
        app_p.read_text("utf-8")
        .replace("if (inCall && !userInitiated && !localDirect && isAiHostedIntro) {", "if (isVoiceCallSuppressing()) {")
        .replace("const audioUrl = typeof (data && data.audioUrl) === \"string\" ? data.audioUrl.trim().slice(0, 240) : \"\";", "")
        .replace("audio_url: audioUrl || null", ""),
        "utf-8",
    )
    sync_p = clone / "frontend/js/action-sync.js"
    sync_p.write_text(
        sync_p.read_text("utf-8")
        .replace("if (userInitiated) return false;", "")
        .replace("btn-(?:guide|learn-guide|world|blocks|fl)-hear", "btn-.*hear")
        .replace('const isPinyinLesson = !!(state.currentLesson && state.currentLesson.template === "pinyin_magic");', "")
        .replace("const isHelp = !isPinyinLesson && (HELP_HINT_BTN_RE.test(target) || HELP_HINT_BTN_RE.test(tid));", "const isHelp = HELP_HINT_BTN_RE.test(target) || HELP_HINT_BTN_RE.test(tid);"),
        "utf-8",
    )
    py_tpl = clone / "templates_src/pinyin_magic.src.html"
    py_tpl.write_text(
        py_tpl.read_text("utf-8").replace('localDirect: true, forceLocal: true, channel: "pinyin_phonetic"', "localDirect: true"),
        "utf-8",
    )
    pack_p = clone / "courses/pinyin/course-pack.json"
    pack = json.loads(pack_p.read_text("utf-8"))
    pack["weeks"][0]["lessons"][0]["args"]["cards"][0]["speak"] = "a，张大嘴巴 a a a，阿姨的 ā"
    pack_p.write_text(json.dumps(pack, ensure_ascii=False, indent=2), "utf-8")

    strict_before = va_guard.evaluate_findings(va_guard.run_all_checks(clone), strict_no_debt=True)
    assert not strict_before["ok"]
    assert va_guard.main(["--root", str(clone), "--strict-no-debt"]) == 1
    found_ids = {f["debt_id"] for f in strict_before["blocking"]}
    assert "VA2:handleUserDemoSpeak_suppresses_userInitiated_in_voice_call" in found_ids
    assert "VA2:forwardTemplateSpeechToAgent_routes_userInitiated_to_ai" in found_ids
    assert "VA2:help_hint_regex_captures_explicit_audio_buttons" in found_ids
    assert "VA3:routing_missing_pinyin_phonetic_isolation" in found_ids
    assert "VA3:pinyin_magic_missing_phonetic_audio_channel" in found_ids
    assert "VA3:pinyin_bare_latin_speak_without_asset:pinyin-s1-aoe" in found_ids


# ---------- 2. Task #3194 真实线上事件序列先红后绿回放 ----------


REAL_TASK_3194_EVENTS = [
    {
        "ts": "2026-12-31T04:18:52.322484+00:00",
        "label": "进关 pinyin-s1-aoe 自动读题",
        "voice_call_active": True,
        "user_initiated": False,
        "template": "pinyin_magic",
        "lesson_id": "pinyin-s1-aoe",
        "button": "auto_enter",
        "text": "a，张大嘴巴 a a a，阿姨的 ā",
    },
    {
        "ts": "2026-12-31T04:20:03.678675+00:00",
        "label": "用户点击顶栏「再听一遍题目」(kit-read-aloud)",
        "voice_call_active": True,
        "user_initiated": True,
        "template": "pinyin_magic",
        "lesson_id": "pinyin-s1-aoe",
        "button": "kit-read-aloud",
        "text": "a，张大嘴巴 a a a，阿姨的 ā",
    },
    {
        "ts": "2026-12-31T04:20:07.209674+00:00",
        "label": "用户点击「听示范/听读音」(btn-hear)",
        "voice_call_active": True,
        "user_initiated": True,
        "template": "pinyin_magic",
        "lesson_id": "pinyin-s1-aoe",
        "button": "btn-hear",
        "text": "a，张大嘴巴 a a a，阿姨的 ā",
    },
    {
        "ts": "2026-12-31T04:21:18.660371+00:00",
        "label": "用户点击「听发音」(btn-card-speak)",
        "voice_call_active": True,
        "user_initiated": True,
        "template": "pinyin_magic",
        "lesson_id": "pinyin-s1-aoe",
        "button": "btn-card-speak",
        "text": "a，张大嘴巴 a a a，阿姨的 ā",
    },
]


def _legacy_master_router(ev: dict) -> dict:
    """精确复刻 master@6ee4658（PR #124）frontend/app.js:2801 + action-sync.js:6 的真实故障路由。"""
    call_on = bool(ev["voice_call_active"])
    btn = ev["button"]
    if call_on:
        return {
            "local_play": False,
            "forward_to_agent_read_aloud": True,
            "force_wake_agent_help_hint": btn == "btn-hear",
            "ai_tts_bare_latin_leaked": va_guard.has_bare_latin_pinyin(ev["text"]),
        }
    return {
        "local_play": True,
        "forward_to_agent_read_aloud": False,
        "force_wake_agent_help_hint": False,
        "ai_tts_bare_latin_leaked": False,
    }


def test_real_task3194_event_sequence_replay_red_vs_green():
    """真实数据回放：Task #3194 四条线上真实事件在旧路由器下全部红灯违例，在 VA1 契约路由器下全部绿灯合规。"""
    contract = va_guard.load_contract()

    # 先红：验证旧路由器 100% 复现线上 3 类违例
    legacy_violations = []
    for ev in REAL_TASK_3194_EVENTS:
        out = _legacy_master_router(ev)
        if ev["user_initiated"] and not out["local_play"]:
            legacy_violations.append(f"silent_click:{ev['button']}")
        if out["ai_tts_bare_latin_leaked"]:
            legacy_violations.append(f"bare_latin_to_ai:{ev['button']}")
        if out["force_wake_agent_help_hint"]:
            legacy_violations.append(f"misclassified_help_hint:{ev['button']}")
    assert len(legacy_violations) == 8, f"预期 8 项真实回放违例，实际: {legacy_violations}"

    # 后绿：按 VA1 声明式契约求值（配合专用拼音音频资产）全部合规
    for ev in REAL_TASK_3194_EVENTS:
        routed = va_guard.evaluate_audio_route(
            contract,
            {**ev, "audio_url": "/media/pinyin/a.wav"},
        )
        assert routed["channel"] == "pinyin_phonetic"
        assert routed["local_play"] is True
        assert routed["forward_to_agent_read_aloud"] is False
        assert routed["force_wake_agent_help_hint"] is False
        assert routed["ai_tts_bare_latin_blocked"] is True
        assert routed["phonetic_compliant"] is True

    # 同时验证非拼音关（science_lab）：连麦主动点读本地 0ms 播且不反冲 AI，自动进关读题受控不双播
    sci_click = va_guard.evaluate_audio_route(
        contract,
        {"voice_call_active": True, "user_initiated": True, "template": "science_lab", "lesson_id": "body-g3-life-02", "text": "心脏在哪里跳动？"},
    )
    assert sci_click["channel"] == "user_explicit_click"
    assert sci_click["local_play"] is True
    assert sci_click["forward_to_agent_read_aloud"] is False

    sci_auto = va_guard.evaluate_audio_route(
        contract,
        {"voice_call_active": True, "user_initiated": False, "template": "science_lab", "lesson_id": "body-g3-life-02", "text": "心脏在哪里跳动？"},
    )
    assert sci_auto["channel"] == "auto_enter_prompt"
    assert sci_auto["local_play"] is False
    assert sci_auto["forward_to_agent_read_aloud"] is True


# ---------- 3. 12 项定向反向变异击杀（全量 VA1~VA6） ----------


def test_mutation_01_va1_allow_user_click_ai_read_aloud_is_killed(tmp_path: Path):
    """变异 1（VA1）：篡改契约允许连麦主动点击转 AI 代念且不要求 0ms 本地播，守卫必红。"""
    clone = _copy_va_repo(tmp_path)
    cp = clone / "tools/voice_audio_routing_contract.json"
    data = json.loads(cp.read_text("utf-8"))
    data["channels"]["user_explicit_click"]["voice_call_on"]["local_play"] = "muted"
    data["channels"]["user_explicit_click"]["voice_call_on"]["forward_to_agent_read_aloud"] = "allowed"
    cp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    ids = {f["debt_id"] for f in rep["blocking"]}
    assert "VA1:user_explicit_click_not_required_0ms" in ids
    assert "VA1:user_explicit_click_allows_ai_read_aloud" in ids


def test_mutation_02_va1_allow_pinyin_bare_latin_ai_tts_is_killed(tmp_path: Path):
    """变异 2（VA1）：篡改契约允许拼音裸拉丁字母交 AI TTS 朗读，守卫必红。"""
    clone = _copy_va_repo(tmp_path)
    cp = clone / "tools/voice_audio_routing_contract.json"
    data = json.loads(cp.read_text("utf-8"))
    data["channels"]["pinyin_phonetic"]["voice_call_on"]["ai_tts_bare_latin_forbidden"] = False
    cp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert any(f["debt_id"] == "VA1:pinyin_phonetic_allows_bare_latin_ai_tts" for f in rep["blocking"])


def test_mutation_03_va2_reintroduce_unconditional_voice_mute_is_killed(tmp_path: Path):
    """变异 3（VA2）：在合规修复副本中误恢复 handleUserDemoSpeak 连麦一刀切静音，严格门禁必红。"""
    clone = _copy_va_repo(tmp_path)
    _apply_compliant_1094_patch(clone)
    assert va_guard.main(["--root", str(clone), "--strict-no-debt"]) == 0

    app_p = clone / "frontend/app.js"
    app_p.write_text(
        app_p.read_text("utf-8").replace("if (inCall && !userInitiated && !localDirect && isAiHostedIntro) {", "if (isVoiceCallSuppressing()) {"),
        "utf-8",
    )
    assert va_guard.main(["--root", str(clone), "--strict-no-debt"]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), strict_no_debt=True)
    assert any(f["debt_id"] == "VA2:handleUserDemoSpeak_suppresses_userInitiated_in_voice_call" for f in rep["blocking"])


def test_mutation_04_va2_route_user_click_to_template_read_aloud_is_killed(tmp_path: Path):
    """变异 4（VA2）：在合规修复副本中误将 userInitiated 重新推给 template_read_aloud，必红。"""
    clone = _copy_va_repo(tmp_path)
    _apply_compliant_1094_patch(clone)
    sync_p = clone / "frontend/js/action-sync.js"
    sync_p.write_text(sync_p.read_text("utf-8").replace("if (userInitiated) return false;", ""), "utf-8")

    assert va_guard.main(["--root", str(clone), "--strict-no-debt"]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), strict_no_debt=True)
    assert any(f["debt_id"] == "VA2:forwardTemplateSpeechToAgent_routes_userInitiated_to_ai" for f in rep["blocking"])


def test_mutation_05_va2_help_hint_regex_recaptures_btn_hear_is_killed(tmp_path: Path):
    """变异 5（VA2）：在合规修复副本中恢复宽泛正则 btn-.*hear 误伤 btn-hear，必红。"""
    clone = _copy_va_repo(tmp_path)
    _apply_compliant_1094_patch(clone)
    sync_p = clone / "frontend/js/action-sync.js"
    sync_p.write_text(
        sync_p.read_text("utf-8").replace(
            "btn-(?:guide|learn-guide|world|blocks|fl)-hear",
            "btn-.*hear",
        ),
        "utf-8",
    )
    assert va_guard.main(["--root", str(clone), "--strict-no-debt"]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), strict_no_debt=True)
    assert any(f["debt_id"] == "VA2:help_hint_regex_captures_explicit_audio_buttons" for f in rep["blocking"])


def test_mutation_06_va3_new_bare_latin_pinyin_lesson_breaks_ratchet_immediately(tmp_path: Path):
    """变异 6（VA3）：即使在默认棘轮模式下，向 courses/pinyin/course-pack.json 新增裸拉丁字母拼音课也立即红灯阻断。"""
    clone = _copy_va_repo(tmp_path)
    pack_p = clone / "courses/pinyin/course-pack.json"
    pack = json.loads(pack_p.read_text("utf-8"))
    pack["weeks"][0]["lessons"].append(
        {
            "id": "pinyin-s9-new-mutated",
            "title": "新增未合规拼音关",
            "template": "pinyin_magic",
            "args": {"cards": [{"symbol": "x", "speak": "x，大西瓜 x x x"}]},
        }
    )
    pack_p.write_text(json.dumps(pack, ensure_ascii=False, indent=2), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert any(f["debt_id"] == "VA3:pinyin_bare_latin_speak_without_asset:pinyin-s9-new-mutated" for f in rep["blocking"])


def test_mutation_07_va3_remove_pinyin_phonetic_channel_marker_is_killed(tmp_path: Path):
    """变异 7（VA3）：在合规修复副本中撤除 pinyin_magic 专用拼音音频通道标记，必红。"""
    clone = _copy_va_repo(tmp_path)
    _apply_compliant_1094_patch(clone)
    py_tpl = clone / "templates_src/pinyin_magic.src.html"
    py_tpl.write_text(
        py_tpl.read_text("utf-8").replace('localDirect: true, forceLocal: true, channel: "pinyin_phonetic"', "localDirect: true"),
        "utf-8",
    )
    assert va_guard.main(["--root", str(clone), "--strict-no-debt"]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), strict_no_debt=True)
    assert any(f["debt_id"] == "VA3:pinyin_magic_missing_phonetic_audio_channel" for f in rep["blocking"])


def test_mutation_08_va4_remove_voice_call_coordination_and_interrupt_is_killed(tmp_path: Path):
    """变异 8（VA4）：破坏 audio-arbiter.js 优先级或删除 audio.js 进入连麦毫秒级打断，必红。"""
    clone = _copy_va_repo(tmp_path)
    aud = clone / "frontend/js/audio.js"
    aud.write_text(aud.read_text("utf-8").replace('interruptLocalSpeech("voice_call_enter")', "/* mutated */"), "utf-8")
    arb = clone / "frontend/js/audio-arbiter.js"
    arb.write_text(arb.read_text("utf-8").replace("if (this.userSpeaking)", "if (false)"), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    ids = {f["debt_id"] for f in rep["blocking"]}
    assert "VA4:audio_missing_voice_call_enter_interrupt" in ids
    assert "VA4:arbiter_missing_user_priority" in ids


def test_mutation_09_va5_kit_read_aloud_missing_user_initiated_is_killed(tmp_path: Path):
    """变异 9（VA5）：移除 templates_src/kit.js 顶栏读题按钮的 userInitiated: true，守卫必红。"""
    clone = _copy_va_repo(tmp_path)
    kit = clone / "templates_src/kit.js"
    kit.write_text(
        kit.read_text("utf-8").replace(
            'window.StageBridge.onAct("read_aloud", { userInitiated: true })',
            'window.StageBridge.onAct("read_aloud", {})',
        ),
        "utf-8",
    )
    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert any(f["debt_id"] == "VA5:kit_read_aloud_btn_missing_user_initiated" for f in rep["blocking"])


def test_mutation_10_va5_template_removes_set_read_aloud_is_killed(tmp_path: Path):
    """变异 10（VA5）：从 count_bond.src.html 删去 Kit.setReadAloud 注册，默认棘轮模式立即红灯阻断。"""
    clone = _copy_va_repo(tmp_path)
    cb = clone / "templates_src/count_bond.src.html"
    raw = cb.read_text("utf-8")
    assert "Kit.setReadAloud(" in raw
    cb.write_text(raw.replace("Kit.setReadAloud(", "/* removed */ ("), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert any(f["debt_id"] == "VA5:template_missing_setReadAloud:count_bond" for f in rep["blocking"])


def test_mutation_11_va6_remove_ci_step_is_killed(tmp_path: Path):
    """变异 11（VA6）：从 .github/workflows/backend-tests.yml 移除 VA1~VA6 门禁步骤，严格零容忍阻断。"""
    clone = _copy_va_repo(tmp_path)
    ci = clone / ".github/workflows/backend-tests.yml"
    ci.write_text(ci.read_text("utf-8").replace("tools/check_voice_audio_routing_guardrails.py", "tools/noop.py"), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert any(f["debt_id"] == "VA6:ci_missing_va_guardrail_step" for f in rep["blocking"])


def test_mutation_12_va6_postmortem_missing_key_evidence_is_killed(tmp_path: Path):
    """变异 12（VA6）：删除复盘文档中的 #1094 或 Task #3194 证据锚点，严格零容忍阻断。"""
    clone = _copy_va_repo(tmp_path)
    pm = clone / "docs/postmortems/goal-1096-voice-routing-and-pinyin-13-faults-reflection.md"
    pm.write_text(pm.read_text("utf-8").replace("Task #3194", "Task REDACTED"), "utf-8")

    assert va_guard.main(["--root", str(clone)]) == 1
    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert any(f["debt_id"] == "VA6:postmortem_missing_token:Task #3194" for f in rep["blocking"])


# ---------- 4. 安全与健壮性边界验证 ----------


def test_security_redaction_invariants_and_malformed_contract_safety(tmp_path: Path):
    """安全验证：破坏凭据脱敏/家长私密/盲听保护均须拦截；损坏 JSON 契约安全报错不崩溃。"""
    clone = _copy_va_repo(tmp_path)
    sync_p = clone / "frontend/js/action-sync.js"
    sync_p.write_text(
        sync_p.read_text("utf-8").replace("parent_private", "raw_parent").replace("blindForbidden", "raw_blind"),
        "utf-8",
    )
    arb_p = clone / "frontend/js/audio-arbiter.js"
    arb_p.write_text(arb_p.read_text("utf-8").replace("SENSITIVE_RE", "NO_REDACT_RE"), "utf-8")

    rep = va_guard.evaluate_findings(va_guard.run_all_checks(clone), baseline_path=clone / "tools/voice_audio_routing_baseline.json")
    assert not rep["ok"]
    ids = {f["debt_id"] for f in rep["blocking"]}
    assert "VA4:action_sync_missing_parent_privacy" in ids
    assert "VA4:action_sync_missing_blind_redaction" in ids
    assert "VA4:arbiter_missing_sensitive_redaction" in ids

    # 损坏 JSON 契约必须安全返回 VA1:contract_invalid_json 而不抛未捕获异常
    clone2 = _copy_va_repo(tmp_path / "bad_json")
    (clone2 / "tools/voice_audio_routing_contract.json").write_text("{ invalid json !!!", "utf-8")
    bad_findings = va_guard.check_va1_declarative_contract(clone2)
    assert len(bad_findings) == 1
    assert bad_findings[0].debt_id == "VA1:contract_invalid_json"
