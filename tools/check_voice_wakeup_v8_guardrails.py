#!/usr/bin/env python3
"""小小AI启蒙岛语音通话、托管站点唤醒与音频仲裁八期防复发静态守卫（目标 #1080 · V31~V35）。

承接一期 #878 至七期 #1046（V1~V30），深度复盘近 14 天 `voice_site_wakeup` 域 12+ 次故障
（#707/#812/#837/#939/#947/#950/#972/#977/#987/#989/#1010/#1033/#1040/#1043/#1045/#1052/#1060/#1061/#1064/#1069/#1079），
补齐前 7 期聚焦壳层单点补丁后仍残留的 5 类跨域架构盲区：

  V31_ACTION_PROTOCOL_CLOSED_LOOP
      — 四层动作协议闭环校验（supai-sdk-bridge.js actions ↔ sdk-actions.js 分发分支 ↔
        SUPPORTED_LOCAL_STAGE_OPS ↔ site.json api[]），根治 #1064 `unknown_action:stage.act` 等漂移。
  V32_TEMPLATE_AUDIO_ARBITER_AND_READ_ALOUD_MATRIX
      — 全量 templates_src/*.src.html 音频与读题矩阵守卫：
        (1) 零容忍禁止模板绕过 AudioArbiter 直接调用 speechSynthesis.speak / new Audio；
        (2) 强制每个互动模板具备语音播报调用（Kit.speak / Kit.say speak）；
        (3) 棘轮追踪全模板 read_aloud / 重读指令覆盖，严禁新增哑巴/不可重读模板。
  V33_STAGE_SWITCH_AND_ARBITER_CLEANUP_INVARIANTS
      — 切关与音频仲裁清理不变量守卫：
        (1) app.js 全切关入口（navigateToLesson / showWelcomeCompanion / applyCommand stage.show）必调 resetSubtitleForStage；
        (2) audio-arbiter.js stopLocalSpeech 清理 _deferredPrompt 防跨关诈尸播报（#1080 实验实锤缺陷，棘轮追踪待清零）；
        (3) audio.js _schedulePlatformTtsAfterLoad 门控需覆盖 videoPlaying / aiSpeaking / userSpeaking（棘轮追踪待清零）；
        (4) frontend/js/audio-arbiter-invariants.js 完整导出全部 8 条硬不变量 I1~I8 与探针。
  V34_PROXY_COMPAT_AND_AUTH_BOUNDARY_GUARD
      — 托管站点反代兼容、权限边界与防请求风暴守卫：
        (1) backend/app/main.py `_read_client_secret` 同时兼容 JSON body `client_secret` 与 Header `x-kids-client-secret`；
        (2) `/api/stage/navigate`、`/api/stage/command` 必走双通道密钥验签；
        (3) `/api/agent/navigate`、`/api/agent/command` 必走 `_guard_agent_stage_switch_voice_on`；
        (4) `site.json` 严禁注册与平台同源重叠的后端队列 `frontend_eval`；
        (5) `voice.js` 保留单 WS 互斥所有权守卫 `__kidsSupaiSdkVoiceOwned` 及 401 -> `auth_expired` 分类。
  V35_VOICE_WAKEUP_V8_SELF_INTEGRITY_AND_DOCS（严格零债务）
      — 校验八期必检文件齐全、CI 接线完整、复盘/防坑架构文档章节齐全，且新增 E2E 严格 0 处未标注固定等待（对齐 V25）。

运行模式：
- 默认模式（棘轮基线不扩张）：对照 `tools/voice_wakeup_v8_baseline.json`，允许存量债务减少或清零（标记 `RETIRED DEBT`），
  严禁任何新增违规或单条债务计数扩张；确保与并行在跑 PR（#1064/#1065/#1069/#1079）零冲突共存。
- `--strict-no-debt` 模式：忽略基线债表，要求 V31~V35 全部严格 0 债务。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = Path(__file__).resolve().parent / "voice_wakeup_v8_baseline.json"

ALL_RULES: tuple[str, ...] = (
    "V31_ACTION_PROTOCOL_CLOSED_LOOP",
    "V32_TEMPLATE_AUDIO_ARBITER_AND_READ_ALOUD_MATRIX",
    "V33_STAGE_SWITCH_AND_ARBITER_CLEANUP_INVARIANTS",
    "V34_PROXY_COMPAT_AND_AUTH_BOUNDARY_GUARD",
    "V35_VOICE_WAKEUP_V8_SELF_INTEGRITY_AND_DOCS",
)

REQUIRED_FILES: tuple[str, ...] = (
    "site.json",
    "backend/app/main.py",
    "frontend/app.js",
    "frontend/js/audio.js",
    "frontend/js/audio-arbiter.js",
    "frontend/js/audio-arbiter-invariants.js",
    "frontend/js/sdk-actions.js",
    "frontend/js/supai-sdk-bridge.js",
    "frontend/js/voice.js",
    "templates_src/kit.js",
    "docs/postmortems/goal-1080-voice-site-wakeup-12-faults-reflection.md",
    "docs/design/voice-audio-wakeup-invariants.md",
    "docs/history/goal-1080-voice-wakeup-v8-guardrails/design.md",
    "docs/acceptance/goal-1080-voice-wakeup-v8-guardrails.md",
    "backend/tests/test_goal1080_voice_wakeup_v8_guardrails.py",
    "frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py",
    ".github/workflows/backend-tests.yml",
)

REQUIRED_INVARIANTS: tuple[str, ...] = (
    "I1_SINGLE_ACTIVE_SPEAKER",
    "I2_PRIORITY_DOMINANCE",
    "I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK",
    "I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED",
    "I5_AGENT_SAY_ONLY_CHANNEL_PURITY",
    "I6_STAGE_SWITCH_ZERO_RESIDUAL",
    "I7_LOCAL_SPEECH_CONSISTENCY",
    "I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK",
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


def _extract_braced_block(text: str, start_idx: int) -> str:
    """从 start_idx 之后的第一个 '{' 起按括号配对提取完整块文本。"""
    brace_start = text.find("{", start_idx)
    if brace_start < 0:
        return ""
    depth = 0
    in_str: str | None = None
    escaped = False
    for idx in range(brace_start, len(text)):
        ch = text[idx]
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
                return text[brace_start : idx + 1]
    return text[brace_start:]


def _extract_top_level_js_func(text: str, start_idx: int) -> str:
    """提取顶层 function ...() { ... } 函数体（匹配行首闭合 `}`，免疫正则表达式中的 `}` 字面量）。"""
    brace_start = text.find("{", start_idx)
    if brace_start < 0:
        return ""
    m_end = re.search(r"\n\}[ \t]*(?:\n|$)", text[brace_start:])
    if m_end:
        return text[brace_start : brace_start + m_end.end()]
    return text[brace_start:]


def _extract_indented_method_body(text: str, start_idx: int) -> str:
    """提取 class 内 2 空格缩进方法体（匹配同等缩进 `  }` 闭合）。"""
    brace_start = text.find("{", start_idx)
    if brace_start < 0:
        return ""
    m_end = re.search(r"\n  \}[ \t]*(?:\n|$)", text[brace_start:])
    if m_end:
        return text[brace_start : brace_start + m_end.end()]
    return _extract_braced_block(text, start_idx)
def _find_py_func(tree: ast.AST, func_name: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            return node
    return None


def _find_py_route_func(tree: ast.AST, route_path: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and dec.args:
                    arg0 = dec.args[0]
                    if isinstance(arg0, ast.Constant) and arg0.value == route_path:
                        return node
    return None


def check_v31_action_protocol_closed_loop(root: Path) -> list[Finding]:
    """V31：四层动作协议闭环校验（supai-sdk-bridge ↔ sdk-actions ↔ SUPPORTED_LOCAL_STAGE_OPS ↔ site.json）。"""
    findings: list[Finding] = []
    rule = "V31_ACTION_PROTOCOL_CLOSED_LOOP"

    sb_path = root / "frontend/js/supai-sdk-bridge.js"
    sa_path = root / "frontend/js/sdk-actions.js"
    site_path = root / "site.json"

    if not (sb_path.is_file() and sa_path.is_file()):
        return findings

    sb_raw = sb_path.read_text("utf-8")
    sa_raw = sa_path.read_text("utf-8")
    sb_code = _strip_js_comments(sb_raw)
    sa_code = _strip_js_comments(sa_raw)

    # 1) 提取 supai-sdk-bridge.js 注册的 actions = { key: (params) => this._runAction("target", params) }
    m_actions = re.search(r"\bconst\s+actions\s*=\s*\{", sb_code)
    if not m_actions:
        findings.append(
            Finding(
                rule=rule,
                debt_id="V31:sdk_bridge_missing_actions_registry",
                path="frontend/js/supai-sdk-bridge.js",
                line=1,
                message="supai-sdk-bridge.js 缺少 const actions = {...} 动作注册表",
            )
        )
    else:
        actions_block = _extract_braced_block(sb_code, m_actions.start())
        run_action_targets = re.findall(r'_runAction\s*\(\s*["\']([^"\']+)["\']', actions_block)
        # 提取 sdk-actions.js runSupaiSdkAction 支持处理的动作名集合
        handled_names = set(re.findall(r'\bname\s*===\s*["\']([^"\']+)["\']', sa_code))
        handled_names.update(re.findall(r'["\']([^"\']+)["\']\s*===\s*name\b', sa_code))
        # 同时兼容 Set/Map 方式分发（例如 SUPPORTED_LOCAL_STAGE_OPS.has(name)）
        supports_local_ops_directly = bool(re.search(r"SUPPORTED_LOCAL_STAGE_OPS\.has\s*\(\s*name\s*\)", sa_code))
        local_ops = set(re.findall(r'["\']((?:stage|subtitle|stars)\.[a-z0-9_]+)["\']', sa_code[:700]))
        if supports_local_ops_directly:
            handled_names.update(local_ops)

        for tgt in sorted(set(run_action_targets)):
            if tgt not in handled_names:
                off = sb_raw.find(tgt, m_actions.start())
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V31:bridge_action_unhandled:{tgt}",
                        path="frontend/js/sdk-actions.js",
                        line=_line_no(sb_raw, off if off >= 0 else m_actions.start()),
                        message=f"supai-sdk-bridge.js 注册转发到 _runAction('{tgt}')，但 sdk-actions.js 无对应分发分支",
                        details={"action": tgt},
                    )
                )

        # 2) 防止 #1064 unknown_action:stage.act 复发：SUPPORTED_LOCAL_STAGE_OPS 中的 stage.act 必须可被直接路由
        if "stage.act" in local_ops and "stage.act" not in handled_names:
            off_sa = sa_raw.find("stage.act")
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V31:sdk_actions_missing_direct_stage_act_route",
                    path="frontend/js/sdk-actions.js",
                    line=_line_no(sa_raw, off_sa if off_sa >= 0 else 0),
                    message=(
                        "SUPPORTED_LOCAL_STAGE_OPS 声明了 'stage.act'，但 runSupaiSdkAction 未提供 name==='stage.act' "
                        "（或 SUPPORTED_LOCAL_STAGE_OPS.has(name)）直接路由，导致站点助手调用 action='stage.act' 返回 unknown_action:stage.act（#1064 根因）"
                    ),
                )
            )

        # 3) 校验关键导航与交互动作在 bridge 与 sdk-actions 双边闭合
        for core_act in ("navigate_stage", "click_stage_action", "get_stage_actions", "stage_command", "stage_eval"):
            if core_act not in handled_names:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V31:sdk_actions_missing_core:{core_act}",
                        path="frontend/js/sdk-actions.js",
                        line=1,
                        message=f"sdk-actions.js 缺少核心动作 {core_act} 的分发处理分支",
                    )
                )

    # 4) 校验 site.json api[] 关键导航/交互工具存在
    if site_path.is_file():
        try:
            site = json.loads(site_path.read_text("utf-8"))
        except Exception as exc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V31:site_json_parse_error",
                    path="site.json",
                    line=1,
                    message=f"site.json JSON 解析失败: {exc}",
                )
            )
            site = {}
        api_names = {a.get("name") for a in (site.get("api") or []) if isinstance(a, dict)}
        for req_api in ("get_stage_state", "navigate_stage", "stage_command"):
            if req_api not in api_names:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V31:site_json_missing_api:{req_api}",
                        path="site.json",
                        line=1,
                        message=f"site.json api[] 缺少核心语音交互/导航工具 {req_api}",
                    )
                )

    return findings


def check_v32_template_audio_arbiter_and_read_aloud_matrix(root: Path) -> list[Finding]:
    """V32：全量模板音频仲裁合规（禁绕过 AudioArbiter）与语音/read_aloud 覆盖矩阵。"""
    findings: list[Finding] = []
    rule = "V32_TEMPLATE_AUDIO_ARBITER_AND_READ_ALOUD_MATRIX"

    tpl_dir = root / "templates_src"
    if not tpl_dir.is_dir():
        findings.append(
            Finding(
                rule=rule,
                debt_id="V32:missing_templates_src_dir",
                path="templates_src",
                line=1,
                message="缺少 templates_src/ 目录，无法审计模板音频契约",
            )
        )
        return findings

    src_files = sorted(tpl_dir.glob("*.src.html"))
    if not src_files:
        findings.append(
            Finding(
                rule=rule,
                debt_id="V32:empty_templates_src",
                path="templates_src",
                line=1,
                message="templates_src/ 下未找到任何 *.src.html 模板文件",
            )
        )
        return findings

    for p in src_files:
        raw = p.read_text("utf-8")
        rel = p.relative_to(root).as_posix()
        # 1) 严禁任何模板直接绕过 Kit.speak / AudioArbiter 调 speechSynthesis.speak 或 new Audio
        m_tts = re.search(r"\bspeechSynthesis\.speak\s*\(", raw)
        if m_tts:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"V32:template_bypass_arbiter_tts:{p.stem}",
                    path=rel,
                    line=_line_no(raw, m_tts.start()),
                    message=f"模板 {rel} 直接调用 speechSynthesis.speak() 绕过父窗口 AudioArbiter，会造成语音通话双声打架",
                )
            )
        m_audio = re.search(r"\bnew\s+Audio\s*\(", raw)
        if m_audio:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"V32:template_bypass_arbiter_audio:{p.stem}",
                    path=rel,
                    line=_line_no(raw, m_audio.start()),
                    message=f"模板 {rel} 直接调用 new Audio() 绕过父窗口 AudioArbiter，严禁模板私自播音",
                )
            )

        # 2) 每个模板必须至少具备一次通过 Kit.speak 或 Kit.say(..., {speak:...}) 的语音输出
        has_kit_speak = bool(re.search(r"\bKit\.speak\s*\(", raw)) or bool(
            re.search(r"\bKit\.say\s*\([^)]*speak\s*:", raw, re.S)
        )
        if not has_kit_speak:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"V32:template_missing_kit_speak:{p.stem}",
                    path=rel,
                    line=1,
                    message=f"模板 {rel} 缺少任何 Kit.speak / Kit.say(speak) 语音调用，幼儿无识字能力时将无法听题",
                )
            )

        # 3) read_aloud / 重读指令覆盖矩阵（棘轮追踪存量缺口，严禁新增缺口模板）
        has_read_aloud = bool(re.search(r"read_aloud|重读|读一遍|朗读题目|data-testid=\"btn-read\"", raw))
        if not has_read_aloud:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"V32:template_missing_read_aloud:{p.stem}",
                    path=rel,
                    line=1,
                    message=f"模板 {rel} 未声明 read_aloud 或重读入口，站点助手/幼儿无法可靠重播当前题目",
                )
            )

    # 4) 核验 templates_src/kit.js 在托管 iframe 内强制委托父窗口 AudioArbiter（stage.demo_speak）
    kit_path = tpl_dir / "kit.js"
    if kit_path.is_file():
        kit_raw = kit_path.read_text("utf-8")
        if 'Kit.emit("stage.demo_speak"' not in kit_raw and "Kit.emit('stage.demo_speak'" not in kit_raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V32:kit_js_missing_hosted_demo_speak_delegation",
                    path="templates_src/kit.js",
                    line=1,
                    message="templates_src/kit.js 缺少向父窗口委托 stage.demo_speak 仲裁的逻辑",
                )
            )

    return findings


def check_v33_stage_switch_and_arbiter_cleanup_invariants(root: Path) -> list[Finding]:
    """V33：切关原子清理、AudioArbiter 延迟队列防诈尸、平台 TTS 延迟门控与运行时不变量模块校验。"""
    findings: list[Finding] = []
    rule = "V33_STAGE_SWITCH_AND_ARBITER_CLEANUP_INVARIANTS"

    # 1) app.js 切关核心入口必须调用 resetSubtitleForStage
    app_path = root / "frontend/app.js"
    if app_path.is_file():
        app_raw = app_path.read_text("utf-8")
        app_code = _strip_js_comments(app_raw)
        for fn_name in ("navigateToLesson", "showWelcomeCompanion", "applyCommand"):
            m_fn = re.search(rf"\b(?:async\s+)?function\s+{fn_name}\s*\(", app_code)
            if not m_fn:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V33:app_missing_function:{fn_name}",
                        path="frontend/app.js",
                        line=1,
                        message=f"frontend/app.js 缺少核心切关函数 {fn_name}",
                    )
                )
                continue
            body = _extract_top_level_js_func(app_code, m_fn.start())
            if "resetSubtitleForStage(" not in body:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V33:stage_switch_missing_reset_subtitle:{fn_name}",
                        path="frontend/app.js",
                        line=_line_no(app_raw, m_fn.start()),
                        message=f"frontend/app.js {fn_name}() 未调用 resetSubtitleForStage()，切关时会导致旧关字幕轨与播报残留（#1061）",
                    )
                )

    # 2) audio-arbiter.js stopLocalSpeech 必须清理 _deferredPrompt，防止旧关题目在切关后被 AI 说完时诈尸播报
    arb_path = root / "frontend/js/audio-arbiter.js"
    if arb_path.is_file():
        arb_raw = arb_path.read_text("utf-8")
        arb_code = _strip_js_comments(arb_raw)
        m_stop = re.search(r"^[ \t]+stopLocalSpeech\s*\(", arb_code, re.M)
        if not m_stop:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V33:audio_arbiter_missing_stopLocalSpeech",
                    path="frontend/js/audio-arbiter.js",
                    line=1,
                    message="frontend/js/audio-arbiter.js 缺少 stopLocalSpeech 方法",
                )
            )
        else:
            stop_body = _extract_indented_method_body(arb_code, m_stop.start())
            m_fin = re.search(r"^[ \t]+_finalizeLocalSpeech\s*\(", arb_code, re.M)
            fin_body = _extract_indented_method_body(arb_code, m_fin.start()) if m_fin else ""
            if "_clearDeferred(" not in stop_body and "_clearDeferred(" not in fin_body:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V33:audio_arbiter_stop_missing_clear_deferred",
                        path="frontend/js/audio-arbiter.js",
                        line=_line_no(arb_raw, m_stop.start()),
                        message=(
                            "AudioArbiter.stopLocalSpeech() 与 _finalizeLocalSpeech() 均未调用 _clearDeferred()："
                            "若 AI 说话期间旧关 essentialPrompt 入队，切关调用 stopSpeech 后待 AI 结束时旧关题目会在新关诈尸播报"
                        ),
                    )
                )

    # 3) audio.js _schedulePlatformTtsAfterLoad 延迟回调必须校验 videoPlaying / aiSpeaking / userSpeaking
    aud_path = root / "frontend/js/audio.js"
    if aud_path.is_file():
        aud_raw = aud_path.read_text("utf-8")
        aud_code = _strip_js_comments(aud_raw)
        m_defer = re.search(r"^[ \t]+_schedulePlatformTtsAfterLoad\s*\(", aud_code, re.M)
        if m_defer:
            defer_body = _extract_indented_method_body(aud_code, m_defer.start())
            missing_guards = [
                g for g in ("videoPlaying", "aiSpeaking", "userSpeaking") if g not in defer_body
            ]
            if missing_guards:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V33:audio_load_gate_missing_arbiter_recheck",
                        path="frontend/js/audio.js",
                        line=_line_no(aud_raw, m_defer.start()),
                        message=(
                            f"SubtitleTrack._schedulePlatformTtsAfterLoad 恢复回调缺少状态重检 {missing_guards}，"
                            "窗口 load 延迟后可能绕过视频/AI/用户优先权触发平台 TTS"
                        ),
                        details={"missing_guards": missing_guards},
                    )
                )

    # 4) 校验独立不变量模块 frontend/js/audio-arbiter-invariants.js 完整导出全部 8 条硬不变量与探针
    inv_path = root / "frontend/js/audio-arbiter-invariants.js"
    if inv_path.is_file():
        inv_raw = inv_path.read_text("utf-8")
        for inv_id in REQUIRED_INVARIANTS:
            if inv_id not in inv_raw:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V33:invariants_module_missing:{inv_id}",
                        path="frontend/js/audio-arbiter-invariants.js",
                        line=1,
                        message=f"audio-arbiter-invariants.js 缺少硬不变量定义 {inv_id}",
                    )
                )
        for export_sym in (
            "export function evaluateAudioArbiterInvariants",
            "export function assertAudioArbiterInvariants",
            "export function createArbiterTransitionProbe",
        ):
            if export_sym not in inv_raw:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V33:invariants_module_missing_export:{export_sym.split()[-1]}",
                        path="frontend/js/audio-arbiter-invariants.js",
                        line=1,
                        message=f"audio-arbiter-invariants.js 缺少必需导出 `{export_sym}`",
                    )
                )

    return findings


def check_v34_proxy_compat_and_auth_boundary_guard(root: Path) -> list[Finding]:
    """V34：托管站点反代双通道密钥兼容、关麦远端阻断、防双队列超时与双 WS 互斥守卫。"""
    findings: list[Finding] = []
    rule = "V34_PROXY_COMPAT_AND_AUTH_BOUNDARY_GUARD"

    # 1) backend/app/main.py AST 扫描
    main_path = root / "backend/app/main.py"
    if main_path.is_file():
        main_raw = main_path.read_text("utf-8")
        tree = ast.parse(main_raw, filename="backend/app/main.py")

        fn_read = _find_py_func(tree, "_read_client_secret")
        if fn_read is None:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V34:main_missing_read_client_secret",
                    path="backend/app/main.py",
                    line=1,
                    message="backend/app/main.py 缺少 _read_client_secret 反代双通道密钥读取器",
                )
            )
        else:
            body_names: set[str] = set()
            body_strs: set[str] = set()
            for stmt in fn_read.body:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Name):
                        body_names.add(sub.id)
                    elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        body_strs.add(sub.value.lower())
            if "body_secret" not in body_names or "x-kids-client-secret" not in body_strs:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V34:read_client_secret_not_dual_channel",
                        path="backend/app/main.py",
                        line=fn_read.lineno,
                        message="_read_client_secret 必须同时支持 JSON body client_secret 与 x-kids-client-secret Header，防止反代剥离自定义头致 403（#1010 PR #98）",
                    )
                )

        for route in ("/api/stage/navigate", "/api/stage/command"):
            fn = _find_py_route_func(tree, route)
            if fn is None:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V34:main_missing_route:{route}",
                        path="backend/app/main.py",
                        line=1,
                        message=f"backend/app/main.py 缺少路由 {route}",
                    )
                )
            else:
                seg = ast.get_source_segment(main_raw, fn) or ""
                if "_read_client_secret" not in seg or "verify_client_secret" not in seg:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"V34:route_missing_secret_verify:{route}",
                            path="backend/app/main.py",
                            line=fn.lineno,
                            message=f"路由 {route} 未调用 _read_client_secret + verify_client_secret 校验，存在跨标签页/反代鉴权缺口",
                        )
                    )

        for route in ("/api/agent/navigate", "/api/agent/command"):
            fn = _find_py_route_func(tree, route)
            if fn is None:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V34:main_missing_route:{route}",
                        path="backend/app/main.py",
                        line=1,
                        message=f"backend/app/main.py 缺少路由 {route}",
                    )
                )
            else:
                seg = ast.get_source_segment(main_raw, fn) or ""
                if "_guard_agent_stage_switch_voice_on" not in seg:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"V34:agent_route_missing_voice_off_guard:{route}",
                            path="backend/app/main.py",
                            line=fn.lineno,
                            message=f"路由 {route} 未调用 _guard_agent_stage_switch_voice_on，关语音态可能被远端切屏（#1010）",
                        )
                    )

    # 2) site.json 严禁重新暴露重叠后端队列 frontend_eval（防 #989 超时复发）
    site_path = root / "site.json"
    if site_path.is_file():
        try:
            site = json.loads(site_path.read_text("utf-8"))
        except Exception:
            site = {}
        for item in site.get("api") or []:
            if not isinstance(item, dict):
                continue
            if item.get("name") == "frontend_eval" or str(item.get("path") or "").endswith("/frontend/eval"):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V34:site_json_reintroduced_backend_frontend_eval",
                        path="site.json",
                        line=1,
                        message="site.json 重新暴露了与平台同源重叠的后端队列 frontend_eval 接口，会导致 #989 回执超时复发",
                    )
                )
            if item.get("name") == "click_stage_action" or str(item.get("path") or "").endswith("/stage/interact"):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V34:site_json_reintroduced_backend_click_stage_action",
                        path="site.json",
                        line=1,
                        message="site.json 重新暴露了与平台同源重叠的后端 SSE 队列 click_stage_action 接口，会导致 #1086 1500-3000ms 超时复发",
                    )
                )

    # 3) frontend/js/voice.js 保留单 WS 互斥所有权与 401 -> auth_expired 防请求风暴守卫
    voice_path = root / "frontend/js/voice.js"
    if voice_path.is_file():
        v_raw = voice_path.read_text("utf-8")
        if "__kidsSupaiSdkVoiceOwned" not in v_raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V34:voice_js_missing_single_ws_ownership_guard",
                    path="frontend/js/voice.js",
                    line=1,
                    message="frontend/js/voice.js 缺少 __kidsSupaiSdkVoiceOwned 单 WS 互斥守卫，托管站可能建双条 WS 冲突",
                )
            )
        if "auth_expired" not in v_raw or "401" not in v_raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V34:voice_js_missing_401_auth_expired_guard",
                    path="frontend/js/voice.js",
                    line=1,
                    message="frontend/js/voice.js 缺少 HTTP 401 -> auth_expired 停轮询防风暴守卫",
                )
            )

    return findings


def check_v35_self_integrity_and_docs(root: Path) -> list[Finding]:
    """V35：八期守卫自完备、CI 接线、深度复盘与防坑架构文档及新增 E2E 零固定等待校验（严格零债务）。"""
    findings: list[Finding] = []
    rule = "V35_VOICE_WAKEUP_V8_SELF_INTEGRITY_AND_DOCS"

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"V35:missing_required_file:{rel}",
                    path=rel,
                    line=1,
                    message=f"缺少八期必检文件 {rel}（禁止静默跳过）",
                )
            )

    ci_path = root / ".github/workflows/backend-tests.yml"
    if ci_path.is_file():
        ci_raw = ci_path.read_text("utf-8")
        if "tools/check_voice_wakeup_v8_guardrails.py" not in ci_raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V35:ci_missing_v8_guardrail_step",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 未接入 tools/check_voice_wakeup_v8_guardrails.py 门禁",
                )
            )

    pm_path = root / "docs/postmortems/goal-1080-voice-site-wakeup-12-faults-reflection.md"
    if pm_path.is_file():
        pm_raw = pm_path.read_text("utf-8")
        for token in ("#950", "#987", "#989", "#1010", "#1043", "#1069", "故障模式分类矩阵", "V31", "I1_SINGLE_ACTIVE_SPEAKER"):
            if token not in pm_raw:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V35:postmortem_missing_section:{token}",
                        path="docs/postmortems/goal-1080-voice-site-wakeup-12-faults-reflection.md",
                        line=1,
                        message=f"深度复盘文档缺少关键故障编号或章节 `{token}`",
                    )
                )

    arch_path = root / "docs/design/voice-audio-wakeup-invariants.md"
    if arch_path.is_file():
        arch_raw = arch_path.read_text("utf-8")
        for token in ("I1_SINGLE_ACTIVE_SPEAKER", "I6_STAGE_SWITCH_ZERO_RESIDUAL", "V31", "V34", "Checklist"):
            if token not in arch_raw:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V35:arch_doc_missing_section:{token}",
                        path="docs/design/voice-audio-wakeup-invariants.md",
                        line=1,
                        message=f"开发者防坑架构文档缺少关键条款 `{token}`",
                    )
                )

    # 校验新增 E2E 严格遵守 V25（0 处未标注 wait_for_timeout / sleep）
    e2e_path = root / "frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py"
    if e2e_path.is_file():
        e2e_raw = e2e_path.read_text("utf-8")
        e2e_tree = ast.parse(e2e_raw, filename=e2e_path.name)
        lines = e2e_raw.splitlines()
        for node in ast.walk(e2e_tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("wait_for_timeout", "sleep"):
                    line_txt = lines[node.lineno - 1] if 0 < node.lineno <= len(lines) else ""
                    if "# negative-window:" not in line_txt and "# mock-delay:" not in line_txt:
                        findings.append(
                            Finding(
                                rule=rule,
                                debt_id=f"V35:e2e_unannotated_fixed_wait:L{node.lineno}",
                                path="frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py",
                                line=node.lineno,
                                message=f"新增 E2E 第 {node.lineno} 行出现未标注固定等待 `{node.func.attr}`，违背 V25 零等待红线",
                            )
                        )

    return findings


def run_all_checks(root: Path = REPO_ROOT) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_v31_action_protocol_closed_loop(root))
    findings.extend(check_v32_template_audio_arbiter_and_read_aloud_matrix(root))
    findings.extend(check_v33_stage_switch_and_arbiter_cleanup_invariants(root))
    findings.extend(check_v34_proxy_compat_and_auth_boundary_guard(root))
    findings.extend(check_v35_self_integrity_and_docs(root))
    return findings


def load_baseline(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text("utf-8"))
    debts = raw.get("debts")
    return debts if isinstance(debts, dict) else {}


def evaluate_findings(
    findings: list[Finding],
    *,
    baseline_path: Path | None = DEFAULT_BASELINE,
    strict_no_debt: bool = False,
) -> dict[str, Any]:
    baseline = {} if (strict_no_debt or baseline_path is None) else load_baseline(baseline_path)

    blocking: list[Finding] = []
    tracked_debt: list[Finding] = []
    seen_ids: set[str] = set()

    for f in findings:
        seen_ids.add(f.debt_id)
        if f.rule == "V35_VOICE_WAKEUP_V8_SELF_INTEGRITY_AND_DOCS":
            blocking.append(f)
            continue
        entry = baseline.get(f.debt_id)
        if entry is None:
            blocking.append(f)
        else:
            max_cnt = int(entry.get("max_count", 1))
            if f.count > max_cnt:
                blocking.append(f)
            else:
                tracked_debt.append(f)

    retired_debt = sorted(did for did in baseline if did not in seen_ids)

    by_rule: dict[str, dict[str, int]] = {
        r: {"blocking": 0, "tracked_debt": 0} for r in ALL_RULES
    }
    for f in blocking:
        by_rule[f.rule]["blocking"] += 1
    for f in tracked_debt:
        by_rule[f.rule]["tracked_debt"] += 1

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT_NO_DEBT" if strict_no_debt else "RATCHET",
        "blocking_count": len(blocking),
        "tracked_debt_count": len(tracked_debt),
        "retired_debt_count": len(retired_debt),
        "by_rule": by_rule,
        "blocking": [asdict(f) for f in blocking],
        "tracked_debt": [asdict(f) for f in tracked_debt],
        "retired_debt": retired_debt,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛语音/唤醒/音频防复发八期静态门禁（V31~V35）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="棘轮基线 JSON 路径")
    parser.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线债表）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = parser.parse_args(argv)

    findings = run_all_checks(args.root)
    report = evaluate_findings(findings, baseline_path=args.baseline, strict_no_debt=args.strict_no_debt)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"[voice-wakeup-v8-guardrails] {status} | mode={report['mode']} "
            f"| blocking={report['blocking_count']} | tracked_debt={report['tracked_debt_count']} "
            f"| retired_debt={report['retired_debt_count']}"
        )
        for r, stats in report["by_rule"].items():
            print(f"  - {r}: blocking={stats['blocking']}, tracked_debt={stats['tracked_debt']}")
        if report["blocking"]:
            print("BLOCKING FINDINGS:")
            for item in report["blocking"]:
                print(f"  [{item['rule']}] {item['debt_id']} ({item['path']}:{item['line']}): {item['message']}")
        if report["retired_debt"]:
            print("RETIRED DEBT (可从基线清理):")
            for did in report["retired_debt"]:
                print(f"  - {did}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
