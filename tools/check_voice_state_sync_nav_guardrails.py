#!/usr/bin/env python3
"""小小AI启蒙岛 · 十一期语音状态同步、切关留驻、反算式误触与单音频焦点/语速防复发守卫（目标 #1143 · VS1~VS7）。

承接一期 #878 至十期 #1125（V1~V35 + VA1~VA6 + VB1~VB6 + K1~K5），深度复盘近 14 天
`voice_site_wakeup` 域 17 次重复故障，重点覆盖 #1134（PR #149）上线后爆发的四类核心回归：
  - #1142-A：关闭通话→重开通话后后端 clients[0] 仍锁在 voice_explicit_off=true 致切课 409 + 家长区阻断黏滞无提示；
  - #1142-B：navigate_stage(hanzi-blocks-huiyi) 返回 200 后被选课抽屉未关/异步倒灌冲回 companion/lessons；
  - #1144：w03-math-compare / count_bond 念公式「3+几=5」即被听数字自动放 3 颗并连点 5 次「凑好啦」；
  - #1146：hanzi-preschool_4_5-u01 / hanzi_grade 连麦态本地朗读与 AI 语音双声打架（且属主红线：严禁调慢语速）。

规则清单（VS1~VS7）：
  VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT（严格零债务）
  VS2_FRONTEND_VOICE_STATE_SYNC_NO_DROP（棘轮锁定 #1142 在途债务）
  VS3_BACKEND_DUAL_BRIDGE_MONOTONIC_AND_LAYER_CONTRACT（棘轮锁定 #1142 在途债务）
  VS4_STAGE_SHOW_RETENTION_AND_LAYER_GUARD（棘轮锁定 #1142 在途债务）
  VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD（棘轮锁定 #1144 在途债务）
  VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD（安全与语速红线严格零债务；AI转写同步棘轮锁定 #1146 在途债务）
  VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT（严格零债务）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTRACT = Path(__file__).resolve().parent / "voice_state_sync_nav_contract.json"
DEFAULT_BASELINE = Path(__file__).resolve().parent / "voice_state_sync_nav_baseline.json"

ALL_RULES: tuple[str, ...] = (
    "VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
    "VS2_FRONTEND_VOICE_STATE_SYNC_NO_DROP",
    "VS3_BACKEND_DUAL_BRIDGE_MONOTONIC_AND_LAYER_CONTRACT",
    "VS4_STAGE_SHOW_RETENTION_AND_LAYER_GUARD",
    "VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD",
    "VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
    "VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
)

REQUIRED_FILES: tuple[str, ...] = (
    "tools/voice_state_sync_nav_contract.json",
    "tools/voice_state_sync_nav_baseline.json",
    "tools/check_voice_state_sync_nav_guardrails.py",
    "frontend/app.js",
    "frontend/js/bridge.js",
    "frontend/js/sdk-actions.js",
    "frontend/js/audio.js",
    "frontend/js/audio-arbiter.js",
    "frontend/js/platform-tts.js",
    "backend/app/main.py",
    "backend/app/bridge.py",
    "templates_src/kit.js",
    "templates_src/count_bond.src.html",
    "templates_src/flash_card.src.html",
    "templates_src/pattern_strip.src.html",
    "docs/postmortems/goal-1143-voice-state-sync-and-nav-guardrails-reflection.md",
    "docs/history/goal-1143-voice-state-sync-guardrails/design.md",
    "docs/acceptance/goal-1143-voice-state-sync-guardrails.md",
    "docs/design/voice-audio-wakeup-invariants.md",
    "backend/tests/test_goal1143_voice_state_sync_nav_guardrails.py",
    "frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py",
    ".github/workflows/backend-tests.yml",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)


@dataclass
class Finding:
    rule: str
    debt_id: str
    path: str
    line: int
    message: str
    count: int = 1
    details: dict[str, Any] | None = None


def _line_no(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _strip_js_comments(src: str) -> str:
    no_block = _BLOCK_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), src)
    return _LINE_COMMENT_RE.sub(lambda m: m.group(1), no_block)


def _extract_js_block(src: str, anchor_pattern: str, max_len: int = 8000) -> tuple[str, int] | None:
    """从锚点开始跳过参数圆括号后按大括号配对抽取完整 JS 函数/代码块（兼容对象解构默认参数）。"""
    m = re.search(anchor_pattern, src)
    if not m:
        return None
    scan_from = m.end() - 1
    # 若锚点以 '(' 结尾，先配对跳过完整参数列表 (...)，避免误命中 `{ force = false }` 默认解构参数
    if src[scan_from] == "(":
        pdepth = 0
        in_str: str | None = None
        escaped = False
        for i in range(scan_from, min(len(src), scan_from + 1200)):
            ch = src[i]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == in_str:
                    in_str = None
                continue
            if ch in ("'", '"', "`"):
                in_str = ch
            elif ch == "(":
                pdepth += 1
            elif ch == ")":
                pdepth -= 1
                if pdepth == 0:
                    scan_from = i + 1
                    break
    brace_start = src.find("{", scan_from)
    if brace_start < 0:
        return None
    depth = 0
    in_str = None
    escaped = False
    end = min(len(src), brace_start + max_len)
    for i in range(brace_start, end):
        ch = src[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[m.start() : i + 1], _line_no(src, m.start())
    return src[m.start() : end], _line_no(src, m.start())


def _extract_py_def(src: str, def_name: str) -> tuple[str, int] | None:
    m = re.search(rf"^(?P<indent>[ \t]*)def\s+{re.escape(def_name)}\s*\(", src, re.M)
    if not m:
        return None
    indent = len(m.group("indent"))
    start = m.start()
    lines = src[start:].splitlines(keepends=True)
    out = [lines[0]]
    for ln in lines[1:]:
        stripped = ln.strip()
        if stripped and not stripped.startswith("#"):
            cur_indent = len(ln) - len(ln.lstrip(" \t"))
            if cur_indent <= indent and (
                stripped.startswith("def ")
                or stripped.startswith("async def ")
                or stripped.startswith("class ")
                or stripped.startswith("@")
            ):
                break
        out.append(ln)
    return "".join(out), _line_no(src, start)


def check_vs1_declarative_contract(root: Path, contract_path: Path) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    rel = str(contract_path.relative_to(root)) if contract_path.is_relative_to(root) else str(contract_path)
    if not contract_path.exists():
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:missing_contract_file",
                path=rel,
                line=1,
                message="缺少声明式契约文件 tools/voice_state_sync_nav_contract.json",
            )
        )
        return findings, {}
    try:
        data = json.loads(contract_path.read_text(encoding="utf-8"))
    except Exception as exc:
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:invalid_contract_json",
                path=rel,
                line=1,
                message=f"声明式契约 JSON 解析失败: {exc}",
            )
        )
        return findings, {}

    required_sections = (
        "state_sync_contract",
        "stage_retention_contract",
        "transcript_anti_misfire_contract",
        "audio_focus_and_rate_contract",
        "security_invariants",
    )
    for sec in required_sections:
        if not isinstance(data.get(sec), dict):
            findings.append(
                Finding(
                    rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                    debt_id=f"VS1:missing_section:{sec}",
                    path=rel,
                    line=1,
                    message=f"声明式契约缺少核心节 {sec}",
                )
            )

    afr = data.get("audio_focus_and_rate_contract") or {}
    if float(afr.get("min_zh_speech_rate") or 0) < 0.92:
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:zh_speech_rate_floor_weakened",
                path=rel,
                line=1,
                message="契约中文语速下限 min_zh_speech_rate 严禁低于 0.92（属主 #1146 红线：严禁调慢语速）",
            )
        )
    if float(afr.get("min_en_speech_rate") or 0) < 0.86:
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:en_speech_rate_floor_weakened",
                path=rel,
                line=1,
                message="契约英文语速下限 min_en_speech_rate 严禁低于 0.86（属主 #1146 红线：严禁调慢语速）",
            )
        )
    if float(afr.get("forbid_tts_slowdown_below") or 0) < 0.95:
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:tts_slowdown_floor_weakened",
                path=rel,
                line=1,
                message="契约 forbid_tts_slowdown_below 严禁低于 0.95",
            )
        )
    if int(afr.get("single_active_speaker_max") or 0) != 1:
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:single_speaker_max_invalid",
                path=rel,
                line=1,
                message="契约 single_active_speaker_max 必须恒等于 1",
            )
        )

    tam = data.get("transcript_anti_misfire_contract") or {}
    if tam.get("forbid_raw_number_auto_place_and_submit") is not True:
        findings.append(
            Finding(
                rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                debt_id="VS1:raw_number_guard_disabled",
                path=rel,
                line=1,
                message="契约 forbid_raw_number_auto_place_and_submit 必须为 true",
            )
        )
    for tpl in ("count_bond", "flash_card", "pattern_strip"):
        if tpl not in (tam.get("forbid_formula_recitation_auto_submit_templates") or []):
            findings.append(
                Finding(
                    rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                    debt_id=f"VS1:missing_anti_misfire_template:{tpl}",
                    path=rel,
                    line=1,
                    message=f"契约禁算式误触模板列表缺少 {tpl}",
                )
            )

    sec_inv = data.get("security_invariants") or {}
    for key in (
        "forbid_weakening_voice_off_409_guard",
        "forbid_parent_private_leak",
        "forbid_parent_lock_bypass_on_remote_nav",
        "forbid_test_simishu_usage",
    ):
        if sec_inv.get(key) is not True:
            findings.append(
                Finding(
                    rule="VS1_DECLARATIVE_STATE_SYNC_NAV_CONTRACT",
                    debt_id=f"VS1:security_invariant_disabled:{key}",
                    path=rel,
                    line=1,
                    message=f"契约安全不变量 {key} 必须为 true",
                )
            )
    return findings, data


def check_vs2_frontend_voice_state_sync(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bridge_p = root / "frontend/js/bridge.js"
    app_p = root / "frontend/app.js"
    sdk_act_p = root / "frontend/js/sdk-actions.js"

    if bridge_p.exists():
        raw = bridge_p.read_text(encoding="utf-8")
        src = _strip_js_comments(raw)
        blk = _extract_js_block(src, r"async\s+syncNow\s*\(")
        if not blk:
            findings.append(
                Finding(
                    rule="VS2_FRONTEND_VOICE_STATE_SYNC_NO_DROP",
                    debt_id="VS2:bridge_missing_sync_now",
                    path="frontend/js/bridge.js",
                    line=1,
                    message="frontend/js/bridge.js 缺少 StateBridgeClient.syncNow 方法",
                )
            )
        else:
            body, line = blk
            drops_inflight = bool(
                re.search(r"if\s*\(\s*!profile\s*\|\|\s*this\._syncInFlight\s*\)\s*return\s+null\s*;", body)
            )
            has_pending_queue = bool(
                re.search(r"(?:_pendingSync|_syncPending|_queuedSync|_pendingReason|_pendingForce)", body)
            )
            if drops_inflight or not has_pending_queue:
                findings.append(
                    Finding(
                        rule="VS2_FRONTEND_VOICE_STATE_SYNC_NO_DROP",
                        debt_id="VS2:bridge_sync_inflight_silent_drop",
                        path="frontend/js/bridge.js",
                        line=line,
                        message="StateBridgeClient.syncNow 遇 _syncInFlight 严禁静默 return null 丢弃 force/voice_call_on 同步，必须排队补发（复盘 #1142）",
                    )
                )

    if app_p.exists():
        raw = app_p.read_text(encoding="utf-8")
        src = _strip_js_comments(raw)
        blk = _extract_js_block(src, r"function\s+syncVoiceCallAudioSuppression\s*\(")
        if blk:
            body, line = blk
            has_bridge_force = bool(re.search(r"syncNow\s*\(\s*[\"']voice_call_on[\"']\s*,\s*\{\s*force\s*:\s*true", body))
            has_state_report_flush = bool(re.search(r"(?:scheduleStateReport|flushStateReport)\s*\(", body))
            if not has_bridge_force or not has_state_report_flush:
                findings.append(
                    Finding(
                        rule="VS2_FRONTEND_VOICE_STATE_SYNC_NO_DROP",
                        debt_id="VS2:voice_toggle_missing_dual_channel_sync",
                        path="frontend/app.js",
                        line=line,
                        message="syncVoiceCallAudioSuppression 切换 voice_call_on/off 须双通道强刷 StateBridge 与 /frontend/state（防止双仓状态撕裂，复盘 #1142）",
                    )
                )

    if sdk_act_p.exists():
        raw = sdk_act_p.read_text(encoding="utf-8")
        src = _strip_js_comments(raw)
        m = re.search(r'if\s*\(\s*name\s*===\s*"navigate_stage"\s*\)', src)
        if m:
            blk = _extract_js_block(src, r'if\s*\(\s*name\s*===\s*"navigate_stage"\s*\)')
            if blk:
                body, line = blk
                has_voice_align = bool(
                    re.search(r"(?:voice_active|voice_explicit_off|syncNow\s*\(|ensureVoiceSynced)", body)
                )
                if not has_voice_align:
                    findings.append(
                        Finding(
                            rule="VS2_FRONTEND_VOICE_STATE_SYNC_NO_DROP",
                            debt_id="VS2:sdk_navigate_stage_missing_voice_alignment",
                            path="frontend/js/sdk-actions.js",
                            line=line,
                            message="sdk-actions.js navigate_stage 调用 /api/agent/navigate 前/时须对齐前端语音态，避免前端已开麦却被后端过期 409 拒绝（复盘 #1142）",
                        )
                    )
    return findings


def check_vs3_backend_dual_bridge_and_layer(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bridge_p = root / "backend/app/bridge.py"
    main_p = root / "backend/app/main.py"

    if bridge_p.exists():
        src = bridge_p.read_text(encoding="utf-8")
        rec_blk = _extract_py_def(src, "record_client_voice")
        sync_blk = _extract_py_def(src, "sync_state")
        combined = (rec_blk[0] if rec_blk else "") + "\n" + (sync_blk[0] if sync_blk else "")
        has_stale_guard = bool(
            re.search(
                r"(?:voice_seq|state_seq|voice_epoch|client_ts|voice_updated_at|stale|older|monotonic|ts\s*<\s*cur\.last_seen)",
                combined,
            )
        )
        if not has_stale_guard:
            findings.append(
                Finding(
                    rule="VS3_BACKEND_DUAL_BRIDGE_MONOTONIC_AND_LAYER_CONTRACT",
                    debt_id="VS3:backend_bridge_missing_stale_voice_guard",
                    path="backend/app/bridge.py",
                    line=rec_blk[1] if rec_blk else 1,
                    message="backend/app/bridge.py sync_state/record_client_voice 缺少防旧快照/乱序包覆写语音态的保护机制（复盘 #1142）",
                )
            )

    if main_p.exists():
        src = main_p.read_text(encoding="utf-8")
        sticky_or = re.search(
            r'open_layer\s*=\s*sb_snap_dict\.get\(\s*["\']open_layer["\']\s*\)\s+or\s+hub_snap\.get\(\s*["\']open_layer["\']\s*\)',
            src,
        )
        if sticky_or:
            findings.append(
                Finding(
                    rule="VS3_BACKEND_DUAL_BRIDGE_MONOTONIC_AND_LAYER_CONTRACT",
                    debt_id="VS3:agent_state_sticky_open_layer_or",
                    path="backend/app/main.py",
                    line=_line_no(src, sticky_or.start()),
                    message="backend/app/main.py agent_state 严禁使用 `sb_snap_dict.get('open_layer') or hub_snap.get('open_layer')` 导致 parent_private 永久黏滞（复盘 #1142）",
                )
            )

        guard_blk = _extract_py_def(src, "_guard_agent_stage_switch_voice_on")
        if guard_blk:
            gbody, gline = guard_blk
            if "correction_hint" not in gbody:
                findings.append(
                    Finding(
                        rule="VS3_BACKEND_DUAL_BRIDGE_MONOTONIC_AND_LAYER_CONTRACT",
                        debt_id="VS3:voice_off_409_missing_correction_hint",
                        path="backend/app/main.py",
                        line=gline,
                        message="_guard_agent_stage_switch_voice_on 返回 409 target_voice_call_off 时须携带结构化 correction_hint 辅助恢复（复盘 #1142）",
                    )
                )

        nav_blk = _extract_py_def(src, "agent_navigate")
        if nav_blk:
            nbody, nline = nav_blk
            if "parent_private" not in nbody and "parent-layer" not in nbody:
                findings.append(
                    Finding(
                        rule="VS3_BACKEND_DUAL_BRIDGE_MONOTONIC_AND_LAYER_CONTRACT",
                        debt_id="VS3:agent_navigate_missing_parent_private_handling",
                        path="backend/app/main.py",
                        line=nline,
                        message="agent_navigate 须显式感知 parent_private 家长区打开状态并给出结构化拦截或清晰提示（复盘 #1142）",
                    )
                )
    return findings


def check_vs4_stage_retention_and_layer_guard(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    app_p = root / "frontend/app.js"
    if not app_p.exists():
        return findings
    src = _strip_js_comments(app_p.read_text(encoding="utf-8"))

    show_blk = _extract_js_block(src, r'if\s*\(\s*cmd\.op\s*===\s*"stage\.show"\s*\)', max_len=12000)
    if show_blk:
        sbody, sline = show_blk
        closes_layer = bool(re.search(r"(?:closeLayer|closeAllLayers|closeConflictLayers)\s*\(", sbody))
        if not closes_layer:
            findings.append(
                Finding(
                    rule="VS4_STAGE_SHOW_RETENTION_AND_LAYER_GUARD",
                    debt_id="VS4:apply_command_stage_show_missing_close_conflict_layers",
                    path="frontend/app.js",
                    line=sline,
                    message="applyCommand('stage.show') 切关后未自动关闭冲突弹层（如 lessons-layer），导致 200 下发后仍被选课抽屉遮盖（复盘 #1142-B）",
                )
            )

    drawer_blk = _extract_js_block(src, r"async\s+function\s+openLessonDrawer\s*\(", max_len=6000)
    if drawer_blk:
        dbody, dline = drawer_blk
        # 检查在 await ensureLessonDrawer/syncBeforeOpen 之后是否有导航代际/取消令牌校验
        has_stale_guard = bool(
            re.search(r"(?:stageToken|navSeq|drawerSeq|openSeq|drawerEpoch|stage\.getState|lessonDrawerCancelled)", dbody)
        )
        if not has_stale_guard:
            findings.append(
                Finding(
                    rule="VS4_STAGE_SHOW_RETENTION_AND_LAYER_GUARD",
                    debt_id="VS4:open_lesson_drawer_missing_async_stale_guard",
                    path="frontend/app.js",
                    line=dline,
                    message="openLessonDrawer() 异步 await 结束后无导航代际校验即调用 showLayer('lessons-layer')，切关后可能被异步抽屉倒灌覆盖（复盘 #1142-B）",
                )
            )
    return findings


def check_vs5_transcript_anti_misfire(root: Path, contract: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []

    # 1) count_bond: 严禁裸 VoiceCall.on("transcript") 直接 submitVoiceNumber 自动放东西 + bond-check.click()
    cb_p = root / "templates_src/count_bond.src.html"
    if cb_p.exists():
        cb_raw = cb_p.read_text(encoding="utf-8")
        cb_src = _strip_js_comments(cb_raw)
        m_cb = re.search(
            r'Kit\.VoiceCall\.on\(\s*["\']transcript["\']\s*,\s*function\s*\(\s*(\w+)\s*\)\s*\{[^}]{0,160}submitVoiceNumber\s*\(',
            cb_src,
            re.S,
        )
        if m_cb:
            # 若仍绑定了 transcript -> submitVoiceNumber，则检查是否缺 isFinal + 算式排斥 + 防自动 click
            sub_blk = _extract_js_block(cb_src, r"function\s+submitVoiceNumber\s*\(")
            sub_body = sub_blk[0] if sub_blk else ""
            auto_places_and_clicks = bool(
                re.search(r'plate-right', sub_body) and re.search(r'checkBtn\.click\s*\(\s*\)', sub_body)
            )
            has_formula_guard = bool(re.search(r"(?:isFormula|formula|算式|isFinal\s*===\s*false|加.*等于|\+.*=)", m_cb.group(0) + sub_body))
            if auto_places_and_clicks or not has_formula_guard:
                findings.append(
                    Finding(
                        rule="VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD",
                        debt_id="VS5:count_bond_raw_transcript_auto_place_and_submit",
                        path="templates_src/count_bond.src.html",
                        line=_line_no(cb_src, m_cb.start()),
                        message="count_bond 严禁监听裸语音 transcript 抽取数字后直接往盘子放东西并自动点击「凑好啦」（复盘 #1144：孩子念 3+几=5 被强塞 3 颗）",
                    )
                )

    # 2) flash_card & pattern_strip: 严禁不校验 isFinal/明确意图即自动点击选项
    for tpl_name, fn_name in (("flash_card", "submitVoiceCard"), ("pattern_strip", "submitVoicePattern")):
        tp = root / f"templates_src/{tpl_name}.src.html"
        if not tp.exists():
            continue
        tsrc = _strip_js_comments(tp.read_text(encoding="utf-8"))
        mt = re.search(
            rf'Kit\.VoiceCall\.on\(\s*["\']transcript["\']\s*,\s*function\s*\(\s*\w+\s*\)\s*\{{[^}}]{{0,160}}{fn_name}\s*\(',
            tsrc,
            re.S,
        )
        if mt and not re.search(r"isFinal", mt.group(0)):
            findings.append(
                Finding(
                    rule="VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD",
                    debt_id=f"VS5:{tpl_name}_raw_transcript_auto_click",
                    path=f"templates_src/{tpl_name}.src.html",
                    line=_line_no(tsrc, mt.start()),
                    message=f"{tpl_name} 严禁不校验 isFinal 与意图门控直接将语音转写交给 {fn_name} 自动点击选项（举一反三复盘 #1144）",
                )
            )

    # 3) templates_src/kit.js: VM.parseNumber 必须排斥多数字算式/复述；Kit.VoiceCall.on 须防重复叠加
    kit_p = root / "templates_src/kit.js"
    if kit_p.exists():
        ksrc = _strip_js_comments(kit_p.read_text(encoding="utf-8"))
        pn_blk = _extract_js_block(ksrc, r"VM\.parseNumber\s*=\s*function\s*\(")
        if pn_blk:
            pbody, pline = pn_blk
            has_formula_reject = bool(
                re.search(
                    r"(?:isFormula|rejectFormula|formula|算式|[\[\(\/][^;\n]*(?:加|等于|＋|\+|＝|=)[^;\n]*[\]\)\/]\.test|hasMultipleNumbers|digitMatches\.length\s*>\s*1)",
                    pbody,
                )
            )
            if not has_formula_reject:
                findings.append(
                    Finding(
                        rule="VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD",
                        debt_id="VS5:kit_parse_number_missing_formula_rejection",
                        path="templates_src/kit.js",
                        line=pline,
                        message="Kit.voiceMatch.parseNumber 未排斥「3+几=5」「已经有了3颗再加几颗变成5颗」等算式/复述句（复盘 #1144）",
                    )
                )

        vc_on = _extract_js_block(ksrc, r"on\s*:\s*function\s*\(\s*kind\s*,\s*fn(?:\s*,\s*opts)?\s*\)", max_len=1200)
        if vc_on and "indexOf" not in vc_on[0] and "Set" not in vc_on[0] and "__vcKey" not in vc_on[0]:
            findings.append(
                Finding(
                    rule="VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD",
                    debt_id="VS5:kit_voicecall_on_duplicate_listener_leak",
                    path="templates_src/kit.js",
                    line=vc_on[1],
                    message="Kit.VoiceCall.on 未对同回调去重，模板 reset() 直接重调 init() 时会叠加旧 transcript 监听器导致单句语音触发连点多次提交（复盘 #1144）",
                )
            )

    # 4) frontend/app.js: 严禁将流式中间分片透传给 voice.transcript 或硬编码 isFinal: true
    app_p = root / "frontend/app.js"
    if app_p.exists():
        asrc = _strip_js_comments(app_p.read_text(encoding="utf-8"))
        # 检查 voice_call 路径是否无条件透传 is_final === false
        m_vc = re.search(
            r'state\.stage\.act\(\s*["\']voice\.transcript["\']\s*,\s*\{[^}]*isFinal\s*:\s*meta\s*\?\s*meta\.is_final\s*!==\s*false\s*:\s*true',
            asrc,
        )
        if m_vc:
            # 检查前 220 字符内是否已过滤非 final
            ctx_before = asrc[max(0, m_vc.start() - 220) : m_vc.start()]
            if not re.search(r"is_final\s*===\s*false|isFinal\s*&&", ctx_before):
                findings.append(
                    Finding(
                        rule="VS5_TRANSCRIPT_ANTI_FORMULA_MISFIRE_GUARD",
                        debt_id="VS5:app_js_forwards_partial_voice_call_transcript",
                        path="frontend/app.js",
                        line=_line_no(asrc, m_vc.start()),
                        message="frontend/app.js 将未过滤的 is_final=false 流式分片直接派发给 stage.act('voice.transcript')（复盘 #1144）",
                    )
                )
    return findings


def check_vs6_audio_focus_speech_rate_and_security(root: Path, contract: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    afr = contract.get("audio_focus_and_rate_contract") or {}
    min_zh = float(afr.get("min_zh_speech_rate") or 0.92)
    min_en = float(afr.get("min_en_speech_rate") or 0.86)
    min_tts = float(afr.get("forbid_tts_slowdown_below") or 0.95)

    # 1) 单音频焦点互斥：app.js onTranscript(role === "assistant") 必须同步拉高 aiSpeaking 保护（棘轮锁定 #1146 在途债务）
    app_p = root / "frontend/app.js"
    if app_p.exists():
        asrc = _strip_js_comments(app_p.read_text(encoding="utf-8"))
        asst_blk = _extract_js_block(asrc, r'if\s*\(\s*tr\.role\s*===\s*"assistant"\s*\)', max_len=2500)
        if asst_blk:
            abody, aline = asst_blk
            if not re.search(r"setAssistantSpeaking\s*\(\s*true|noteAssistantTranscript\s*\(|markAiSpeaking|holdAiSpeaking|aiSpeaking\s*=\s*true", abody):
                findings.append(
                    Finding(
                        rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                        debt_id="VS6:assistant_transcript_missing_ai_speaking_guard",
                        path="frontend/app.js",
                        line=aline,
                        message="frontend/app.js onTranscript(role='assistant') 仅 interruptLocalSpeech 未同步置 setAssistantSpeaking(true)/保护窗，导致 hanzi_grade 等自动读题与 AI 语音双声打架（复盘 #1146）",
                    )
                )

    # 2) 语速禁调慢红线（严格零债务！属主原话 U7：不要把语速给我调慢了）
    audio_p = root / "frontend/js/audio.js"
    if audio_p.exists():
        au_src = _strip_js_comments(audio_p.read_text(encoding="utf-8"))
        m_rate_tern = re.search(r"\.rate\s*=\s*isEn\s*\?\s*([0-9]+(?:\.[0-9]+)?)\s*:\s*([0-9]+(?:\.[0-9]+)?)", au_src)
        if not m_rate_tern:
            # 兜底检查所有 .rate = <num> 赋值
            rate_nums = [float(x.group(1)) for x in re.finditer(r"\bu\.rate\s*=\s*([0-9]+(?:\.[0-9]+)?)", au_src)]
            if not rate_nums or min(rate_nums) < min_en:
                findings.append(
                    Finding(
                        rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                        debt_id="VS6:speech_rate_slowed_down_audio_js",
                        path="frontend/js/audio.js",
                        line=1,
                        message=f"audio.js Web Speech 语速缺失或低于基线（zh>={min_zh}, en>={min_en}），严禁调慢语速（#1146 红线）",
                    )
                )
        else:
            en_r = float(m_rate_tern.group(1))
            zh_r = float(m_rate_tern.group(2))
            if en_r < min_en - 1e-6 or zh_r < min_zh - 1e-6:
                findings.append(
                    Finding(
                        rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                        debt_id="VS6:speech_rate_slowed_down_audio_js",
                        path="frontend/js/audio.js",
                        line=_line_no(au_src, m_rate_tern.start()),
                        message=f"audio.js 语速被调慢为 en={en_r}/zh={zh_r}（低于基线 en>={min_en}, zh>={min_zh}），严禁调慢语速（#1146 红线）",
                    )
                )

    for rel_p in ("frontend/js/audio.js", "frontend/js/platform-tts.js", "frontend/app.js", "backend/app/main.py"):
        fp = root / rel_p
        if not fp.exists():
            continue
        fsrc = _strip_js_comments(fp.read_text(encoding="utf-8")) if rel_p.endswith(".js") else fp.read_text(encoding="utf-8")
        for m_slow in re.finditer(r"(?:playbackRate|speed_ratio|tts_speed)\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)", fsrc):
            val = float(m_slow.group(1))
            if val < min_tts - 1e-6:
                findings.append(
                    Finding(
                        rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                        debt_id=f"VS6:tts_or_playback_slowdown:{rel_p}",
                        path=rel_p,
                        line=_line_no(fsrc, m_slow.start()),
                        message=f"{rel_p} 发现降速设置 {m_slow.group(0)} (< {min_tts})，违背属主 #1146 严禁调慢语速红线",
                    )
                )

    # 3) 安全底线（严格零债务）
    main_p = root / "backend/app/main.py"
    if main_p.exists():
        msrc = main_p.read_text(encoding="utf-8")
        gblk = _extract_py_def(msrc, "_guard_agent_stage_switch_voice_on")
        if not gblk or "409" not in gblk[0] or "target_voice_call_off" not in gblk[0]:
            findings.append(
                Finding(
                    rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                    debt_id="VS6:security_voice_off_409_guard_missing",
                    path="backend/app/main.py",
                    line=1,
                    message="安全红线受损：backend/app/main.py 必须保留 _guard_agent_stage_switch_voice_on (409 target_voice_call_off)",
                )
            )
        nblk = _extract_py_def(msrc, "agent_navigate")
        if not nblk or "_guard_agent_stage_switch_voice_on" not in nblk[0]:
            findings.append(
                Finding(
                    rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                    debt_id="VS6:security_agent_navigate_missing_voice_guard",
                    path="backend/app/main.py",
                    line=nblk[1] if nblk else 1,
                    message="安全红线受损：agent_navigate 必须调用 _guard_agent_stage_switch_voice_on",
                )
            )
        if "remote_stage_navigate_blocked" not in msrc:
            findings.append(
                Finding(
                    rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                    debt_id="VS6:security_remote_stage_navigate_blocked_missing",
                    path="backend/app/main.py",
                    line=1,
                    message="安全红线受损：缺少 remote_stage_navigate_blocked 跨端伪造 409 防护",
                )
            )

    if app_p.exists():
        asrc = app_p.read_text(encoding="utf-8")
        if "parent_private" not in asrc or "parent-lock-layer" not in asrc:
            findings.append(
                Finding(
                    rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                    debt_id="VS6:security_parent_private_redaction_missing",
                    path="frontend/app.js",
                    line=1,
                    message="安全红线受损：frontend/app.js 缺少 parent_private 家长私密层脱敏保护",
                )
            )

    for rel_p in (
        "backend/tests/test_goal1143_voice_state_sync_nav_guardrails.py",
        "frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py",
    ):
        fp = root / rel_p
        if fp.exists():
            txt = fp.read_text(encoding="utf-8")
            for forbidden in ("test.simishu.ai", "acquire_test_env"):
                if forbidden in txt:
                    findings.append(
                        Finding(
                            rule="VS6_AUDIO_FOCUS_SPEECH_RATE_AND_SECURITY_GUARD",
                            debt_id=f"VS6:forbidden_testenv_ref:{rel_p}:{forbidden}",
                            path=rel_p,
                            line=1,
                            message=f"严禁在启蒙岛测试中引用同路平台测试环境标识 {forbidden}",
                        )
                    )
    return findings


def check_vs7_self_integrity_ci_docs_and_no_fixed_wait(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for rel in REQUIRED_FILES:
        fp = root / rel
        if not fp.exists() or fp.stat().st_size == 0:
            findings.append(
                Finding(
                    rule="VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
                    debt_id=f"VS7:missing_required_file:{rel}",
                    path=rel,
                    line=1,
                    message=f"十一期护栏必检文件缺失或为空: {rel}",
                )
            )

    ci_p = root / ".github/workflows/backend-tests.yml"
    if ci_p.exists():
        ci_txt = ci_p.read_text(encoding="utf-8")
        if "check_voice_state_sync_nav_guardrails.py" not in ci_txt:
            findings.append(
                Finding(
                    rule="VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
                    debt_id="VS7:ci_missing_vs_guardrails",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 尚未接入 check_voice_state_sync_nav_guardrails.py 门禁",
                )
            )

    pm_p = root / "docs/postmortems/goal-1143-voice-state-sync-and-nav-guardrails-reflection.md"
    if pm_p.exists():
        pm_txt = pm_p.read_text(encoding="utf-8")
        for kw in ("#1142", "#1144", "#1146", "3dbdd39", "00d68ff", "b18ea0c", "6b02246", "VS1", "VS6", "严禁调慢语速"):
            if kw not in pm_txt:
                findings.append(
                    Finding(
                        rule="VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
                        debt_id=f"VS7:postmortem_missing_kw:{kw}",
                        path="docs/postmortems/goal-1143-voice-state-sync-and-nav-guardrails-reflection.md",
                        line=1,
                        message=f"复盘文档缺少关键追溯项 {kw}",
                    )
                )

    inv_p = root / "docs/design/voice-audio-wakeup-invariants.md"
    if inv_p.exists():
        inv_txt = inv_p.read_text(encoding="utf-8")
        if "VS1~VS7" not in inv_txt or "#1143" not in inv_txt:
            findings.append(
                Finding(
                    rule="VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
                    debt_id="VS7:invariants_doc_missing_section_9",
                    path="docs/design/voice-audio-wakeup-invariants.md",
                    line=1,
                    message="docs/design/voice-audio-wakeup-invariants.md 缺少第 9 节（#1143 VS1~VS7）",
                )
            )

    e2e_p = root / "frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py"
    if e2e_p.exists():
        e2e_lines = e2e_p.read_text(encoding="utf-8").splitlines()
        for idx, ln in enumerate(e2e_lines, start=1):
            stripped = ln.strip()
            if stripped.startswith("#"):
                continue
            if ("wait_for_timeout(" in ln or "time.sleep(" in ln) and "ALLOW_FIXED_WAIT" not in ln:
                findings.append(
                    Finding(
                        rule="VS7_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
                        debt_id=f"VS7:e2e_unannotated_fixed_wait:{idx}",
                        path="frontend_tests/test_goal1143_voice_state_nav_and_transcript_e2e.py",
                        line=idx,
                        message=f"新增 E2E 第 {idx} 行存在未标注的固定等待（违反零固定等待红线）",
                    )
                )
    return findings


def run_audit(
    root: Path = REPO_ROOT,
    *,
    contract_path: Path | None = None,
    baseline_path: Path | None = None,
    strict_no_debt: bool = False,
) -> dict[str, Any]:
    cpath = contract_path or (root / "tools/voice_state_sync_nav_contract.json")
    bpath = baseline_path or (root / "tools/voice_state_sync_nav_baseline.json")

    vs1, contract = check_vs1_declarative_contract(root, cpath)
    all_findings: list[Finding] = [
        *vs1,
        *check_vs2_frontend_voice_state_sync(root),
        *check_vs3_backend_dual_bridge_and_layer(root),
        *check_vs4_stage_retention_and_layer_guard(root),
        *check_vs5_transcript_anti_misfire(root, contract),
        *check_vs6_audio_focus_speech_rate_and_security(root, contract),
        *check_vs7_self_integrity_ci_docs_and_no_fixed_wait(root),
    ]

    baseline_entries: dict[str, dict[str, Any]] = {}
    if bpath.exists():
        try:
            bdata = json.loads(bpath.read_text(encoding="utf-8"))
            if isinstance(bdata.get("tracked_debts"), dict):
                baseline_entries = bdata["tracked_debts"]
        except Exception:
            baseline_entries = {}

    blocking: list[dict[str, Any]] = []
    tracked: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for f in all_findings:
        seen_ids.add(f.debt_id)
        item = asdict(f)
        if not strict_no_debt and f.debt_id in baseline_entries:
            item["baseline"] = baseline_entries[f.debt_id]
            tracked.append(item)
        else:
            blocking.append(item)

    retired = [
        {"debt_id": did, "baseline": meta}
        for did, meta in baseline_entries.items()
        if did not in seen_ids
    ]

    per_rule: dict[str, dict[str, int]] = {r: {"blocking": 0, "tracked_debt": 0} for r in ALL_RULES}
    for b in blocking:
        per_rule.setdefault(b["rule"], {"blocking": 0, "tracked_debt": 0})["blocking"] += 1
    for t in tracked:
        per_rule.setdefault(t["rule"], {"blocking": 0, "tracked_debt": 0})["tracked_debt"] += 1

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT_NO_DEBT" if strict_no_debt else "RATCHET",
        "blocking_count": len(blocking),
        "tracked_debt_count": len(tracked),
        "retired_debt_count": len(retired),
        "per_rule": per_rule,
        "blocking": blocking,
        "tracked_debts": tracked,
        "retired_debts": retired,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛十一期语音状态同步/切关留驻/反算式误触/音频焦点与语速守卫（VS1~VS7）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--strict-no-debt", action="store_true")
    args = parser.parse_args(argv)

    rep = run_audit(args.root, strict_no_debt=args.strict_no_debt)
    if args.as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if rep["ok"] else "FAIL"
        print(
            f"[VS1~VS7 {rep['mode']}] {status}: blocking={rep['blocking_count']} "
            f"tracked_debt={rep['tracked_debt_count']} retired_debt={rep['retired_debt_count']}"
        )
        for b in rep["blocking"]:
            print(f"  BLOCKING [{b['rule']}] {b['debt_id']} ({b['path']}:{b['line']}): {b['message']}")
        for r in rep["retired_debts"]:
            print(f"  RETIRED DEBT: {r['debt_id']} (owner={r['baseline'].get('owner_goal')}) — 可从基线清理")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
