#!/usr/bin/env python3
"""目标 #949 小小AI启蒙岛 · 语音唤醒与首屏预算防复发静态守卫（三期，V8~V12）。

与二期守卫 tools/check_voice_wakeup_guardrails.py 独立隔离（避免与并行修复 PR #72 冲突），
针对 #878/#944 及 7/7 探针仍漏出 #947 故障暴露的系统盲区，落地 5 条零债务硬门禁：

  V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY
      — 禁止 frontend/js/voice.js 在 ws.onopen 假绿灯，强制处理 ready/error 帧并准确分类 HTTP 401 -> auth_expired
  V9_FIRST_SCREEN_WIRE_BUDGET_STATIC_GUARD
      — 首屏静态壳 160 KB 传输预算前置检查（静态壳 wire 上限 154 KB、预警线 148 KB，严禁首屏静态 import 懒加载模块）
  V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT
      — 半双工静音门控超时释放防锁死契约（AudioArbiter 看门狗 + UplinkGate 空 reasons 恢复 + app.js pagehide 配对释放）
  V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT
      — 跨仓语音协议与诊断字段契约校验（活跃态集合对齐、标准 hello 帧字段完整、audioSuspended/uplinkStalled 禁假绿灯映射）
  V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN
      — 强制校验 voice_wakeup_baseline.json 零未清债务，以及三期深度复盘/跨仓契约文档齐全
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_V3_RULES = (
    "V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY",
    "V9_FIRST_SCREEN_WIRE_BUDGET_STATIC_GUARD",
    "V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT",
    "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",
    "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",
)

# 1 Mbps 弱网首屏硬红线 160 KB（test_lazy_loading_1mbps_e2e.py）；
# 静态壳 wire 硬上限 154 KB（预留 >= 6 KB 给首屏动态 API 与响应头），148 KB 触发提前预警。
DEFAULT_SHELL_WIRE_HARD_LIMIT_BYTES = 154 * 1024
DEFAULT_SHELL_WIRE_WARN_BYTES = 148 * 1024

FORBIDDEN_FIRST_SCREEN_IMPORTS = (
    "js/speak-voice-router.js",
    "js/game-finish-bridge.js",
    "js/sdk-context.js",
    "js/platform-tts.js",
    "js/parent-report.js",
    "js/lesson-result.js",
    "js/voice-stage-bridge.js",
    "js/action-sync.js",
    "js/eyecare-rest.js",
    "js/stage-eval-action.js",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)
_STATIC_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:[^;]+?\s+from\s+)?["'](\.[^"']+)["']""",
    re.M,
)


def _strip_js_comments(src: str) -> str:
    return _LINE_COMMENT_RE.sub(r"\1", _BLOCK_COMMENT_RE.sub("", src))


def _extract_brace_block(src: str, start_brace_idx: int) -> str:
    depth = 0
    for idx in range(start_brace_idx, len(src)):
        ch = src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start_brace_idx : idx + 1]
    return src[start_brace_idx:]


def _extract_function_body(src: str, pattern: str) -> str | None:
    m = re.search(pattern, src)
    if not m:
        return None
    brace_idx = src.find("{", m.end() - 1)
    if brace_idx < 0:
        return None
    return _extract_brace_block(src, brace_idx)


def _extract_js_set_strings(src: str, const_name: str) -> set[str]:
    m = re.search(rf"const\s+{re.escape(const_name)}\s*=\s*new\s+Set\(\[(?P<body>[^\]]+)\]\)", src)
    if not m:
        return set()
    return {a or b for a, b in re.findall(r'"([^"]+)"|\'([^\']+)\'', m.group("body"))}


def measure_first_screen_shell_budget(root: Path) -> dict[str, Any]:
    """静态计算首屏外壳资源闭包（index.html + styles.css + app.js 顶层静态 import 闭包 + kids-shell.woff2）的 wire 字节。"""
    fe_root = root / "frontend"
    files: list[str] = []
    for seed in ("index.html", "styles.css", "app.js"):
        if (fe_root / seed).is_file():
            files.append(seed)

    idx = 0
    while idx < len(files):
        rel = files[idx]
        idx += 1
        if not rel.endswith(".js"):
            continue
        fp = fe_root / rel
        if not fp.is_file():
            continue
        cleaned = _strip_js_comments(fp.read_text("utf-8"))
        for m in _STATIC_IMPORT_RE.finditer(cleaned):
            spec = m.group(1)
            target = (fp.parent / spec).resolve()
            try:
                child_rel = target.relative_to(fe_root.resolve()).as_posix()
            except ValueError:
                continue
            if child_rel not in files and target.is_file():
                files.append(child_rel)

    if (fe_root / "fonts" / "kids-shell.woff2").is_file():
        files.append("fonts/kids-shell.woff2")

    breakdown: list[dict[str, Any]] = []
    total_raw = 0
    total_wire = 0
    for rel in files:
        raw_bytes = (fe_root / rel).read_bytes()
        wire_bytes = len(raw_bytes) if rel.endswith(".woff2") else len(gzip.compress(raw_bytes, compresslevel=6))
        total_raw += len(raw_bytes)
        total_wire += wire_bytes
        breakdown.append({"file": rel, "raw_bytes": len(raw_bytes), "wire_bytes": wire_bytes})

    breakdown.sort(key=lambda x: (-x["wire_bytes"], x["file"]))
    forbidden_hits = [f for f in files if f in FORBIDDEN_FIRST_SCREEN_IMPORTS]
    return {
        "file_count": len(files),
        "total_raw_bytes": total_raw,
        "total_wire_bytes": total_wire,
        "total_wire_kb": round(total_wire / 1024.0, 2),
        "hard_limit_bytes": DEFAULT_SHELL_WIRE_HARD_LIMIT_BYTES,
        "warn_limit_bytes": DEFAULT_SHELL_WIRE_WARN_BYTES,
        "headroom_bytes": DEFAULT_SHELL_WIRE_HARD_LIMIT_BYTES - total_wire,
        "headroom_kb": round((DEFAULT_SHELL_WIRE_HARD_LIMIT_BYTES - total_wire) / 1024.0, 2),
        "warn_exceeded": total_wire > DEFAULT_SHELL_WIRE_WARN_BYTES,
        "forbidden_static_imports": forbidden_hits,
        "top_files": breakdown[:6],
    }


def _check_v8_voice_js_no_onopen_fake_live_and_401(root: Path) -> list[dict[str, Any]]:
    """V8：frontend/js/voice.js 严禁 ws.onopen 假绿灯，必须处理 ready/error 帧并准确区分 401 auth_expired。"""
    findings: list[dict[str, Any]] = []
    voice_js = root / "frontend" / "js" / "voice.js"
    if not voice_js.is_file():
        return findings
    rel = voice_js.relative_to(root).as_posix()
    cleaned = _strip_js_comments(voice_js.read_text("utf-8"))

    # 1. ws.onopen 不得置 callActive=true 或 mode="tonglu_vcall"
    onopen_re = re.compile(r"ws\.onopen\s*=\s*(?:function\s*)?\([^)]*\)\s*(?:=>)?\s*\{")
    for m in onopen_re.finditer(cleaned):
        blk = _extract_brace_block(cleaned, m.end() - 1)
        if re.search(r"""(?:callActive\s*=\s*true|mode\s*=\s*["']tonglu_vcall["'])""", blk):
            findings.append(
                {
                    "rule": "V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY",
                    "id": f"V8:voice_js_onopen_fake_live:{rel}",
                    "file": rel,
                    "detail": f"{rel} 在 ws.onopen 收到服务端 ready 前即置 callActive=true/tonglu_vcall 假绿灯",
                }
            )
            break

    # 2. ws.onmessage 必须显式处理 ready 与 error 帧
    onmessage_body = _extract_function_body(cleaned, r"ws\.onmessage\s*=\s*(?:function\s*)?\([^)]*\)\s*(?:=>)?\s*\{")
    if not onmessage_body or not re.search(r"""msg\.type\s*===\s*["']ready["']""", onmessage_body):
        findings.append(
            {
                "rule": "V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY",
                "id": f"V8:voice_js_missing_ready_handler:{rel}",
                "file": rel,
                "detail": f"{rel} ws.onmessage 缺少 msg.type === 'ready' 握手成功确认分支",
            }
        )
    if not onmessage_body or not re.search(r"""msg\.type\s*===\s*["']error["']""", onmessage_body):
        findings.append(
            {
                "rule": "V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY",
                "id": f"V8:voice_js_missing_error_handler:{rel}",
                "file": rel,
                "detail": f"{rel} ws.onmessage 缺少 msg.type === 'error' 错误处理分支（会吞掉服务端 1008/bad_frame）",
            }
        )

    # 3. 必须区分 HTTP 401 -> auth_expired（不得误归为 local_fallback）
    has_401_check = bool(re.search(r"res\.status\s*===\s*401", cleaned))
    has_auth_expired_mode = bool(re.search(r"""["']auth_expired["']""", cleaned))
    if not (has_401_check and has_auth_expired_mode):
        findings.append(
            {
                "rule": "V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY",
                "id": f"V8:voice_js_missing_401_auth_expired:{rel}",
                "file": rel,
                "detail": f"{rel} 未将 HTTP 401 显式分类为 auth_expired，会导致登录失效被伪装为 local_fallback",
            }
        )
    return findings


def _check_v9_first_screen_wire_budget_static(root: Path) -> list[dict[str, Any]]:
    """V9：首屏静态外壳 160 KB 传输预算静态前置检查（含懒加载防提前静态 import 守卫）。"""
    findings: list[dict[str, Any]] = []
    fe_root = root / "frontend"
    if not (fe_root / "app.js").is_file():
        return findings

    metrics = measure_first_screen_shell_budget(root)
    for leaked in metrics["forbidden_static_imports"]:
        findings.append(
            {
                "rule": "V9_FIRST_SCREEN_WIRE_BUDGET_STATIC_GUARD",
                "id": f"V9:forbidden_first_screen_static_import:{leaked}",
                "file": "frontend/app.js",
                "detail": f"首屏静态 import 闭包违规提前加载按需模块 frontend/{leaked}，将破坏 160 KB 首屏弱网预算",
            }
        )
    if metrics["total_wire_bytes"] > metrics["hard_limit_bytes"]:
        top_desc = ", ".join(f"{x['file']}={x['wire_bytes']/1024:.1f}KB" for x in metrics["top_files"][:4])
        findings.append(
            {
                "rule": "V9_FIRST_SCREEN_WIRE_BUDGET_STATIC_GUARD",
                "id": "V9:first_screen_shell_wire_budget_exceeded:frontend",
                "file": "frontend/app.js",
                "detail": (
                    f"首屏静态外壳 gzip 传输体积 {metrics['total_wire_kb']} KB ({metrics['total_wire_bytes']} B) "
                    f"超过静态硬上限 {metrics['hard_limit_bytes']/1024:.1f} KB（160 KB 总预算扣减动态 API 余量）；"
                    f"Top 文件：{top_desc}"
                ),
            }
        )
    return findings


def _check_v10_uplink_gate_and_arbiter_watchdog_contract(root: Path) -> list[dict[str, Any]]:
    """V10：半双工静音门控超时释放防锁死契约（防本地播报卡死后永久静音上行麦）。"""
    findings: list[dict[str, Any]] = []

    arbiter_path = root / "frontend" / "js" / "audio-arbiter.js"
    if arbiter_path.is_file():
        rel = arbiter_path.relative_to(root).as_posix()
        cleaned = _strip_js_comments(arbiter_path.read_text("utf-8"))
        has_watchdog = bool(
            re.search(r"_watchdogTimer\s*=\s*setTimeout\s*\(", cleaned)
            and re.search(r"watchdog_timeout", cleaned)
            and re.search(r"_finalizeLocalSpeech\s*\(", cleaned)
        )
        if not has_watchdog:
            findings.append(
                {
                    "rule": "V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT",
                    "id": f"V10:arbiter_missing_watchdog_release:{rel}",
                    "file": rel,
                    "detail": f"{rel} 缺少本地播报 _watchdogTimer 超时自愈（watchdog_timeout -> _finalizeLocalSpeech），onended 丢失将锁死上行麦",
                }
            )

    bridge_path = root / "frontend" / "js" / "supai-sdk-bridge.js"
    if bridge_path.is_file():
        rel = bridge_path.relative_to(root).as_posix()
        cleaned = _strip_js_comments(bridge_path.read_text("utf-8"))
        reconcile_body = _extract_function_body(cleaned, r"reconcile\s*\([^)]*\)\s*\{")
        if not reconcile_body or not (
            re.search(r"actual\s*===\s*true", reconcile_body)
            and re.search(r"applyUplinkPause\s*\(\s*false", reconcile_body)
        ):
            findings.append(
                {
                    "rule": "V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT",
                    "id": f"V10:uplink_gate_missing_forced_resume:{rel}",
                    "file": rel,
                    "detail": f"{rel} UplinkGate.reconcile() 缺少在 reasons 清空且 actual===true 时强制 applyUplinkPause(false) 恢复逻辑",
                }
            )

    app_path = root / "frontend" / "app.js"
    if app_path.is_file():
        rel = app_path.relative_to(root).as_posix()
        cleaned = _strip_js_comments(app_path.read_text("utf-8"))
        if "uplinkGate.acquire" in cleaned:
            has_web_tts_pair = (
                bool(re.search(r"""uplinkGate\.acquire\s*\(\s*["']web_tts["']""", cleaned))
                and bool(re.search(r"""uplinkGate\.release\s*\(\s*["']web_tts["']""", cleaned))
            )
            has_pagehide_release = bool(re.search(r"""uplinkGate\.release\s*\(\s*["']web_tts["']\s*,\s*["']pagehide["']""", cleaned))
            if not (has_web_tts_pair and has_pagehide_release):
                findings.append(
                    {
                        "rule": "V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT",
                        "id": f"V10:app_missing_uplink_gate_release_pair:{rel}",
                        "file": rel,
                        "detail": f"{rel} 对 uplinkGate('web_tts') 缺少配对 release 或 pagehide 兜底释放",
                    }
                )
    return findings


def _check_v11_cross_repo_voice_protocol_contract(root: Path) -> list[dict[str, Any]]:
    """V11：跨仓协议字段与降级映射守卫（状态集合对齐 + 标准 hello 帧 + 降级状态绝不误映射为 connected）。"""
    findings: list[dict[str, Any]] = []
    bridge_path = root / "frontend" / "js" / "supai-sdk-bridge.js"
    client_path = root / "frontend" / "js" / "voice-call-client.js"
    voice_path = root / "frontend" / "js" / "voice.js"

    if bridge_path.is_file() and client_path.is_file():
        bridge_src = _strip_js_comments(bridge_path.read_text("utf-8"))
        client_src = _strip_js_comments(client_path.read_text("utf-8"))

        # 1. CONNECTED_VOICE_STATES 与 SDK_CONNECTED_STATES 严格一致
        b_set = _extract_js_set_strings(bridge_src, "CONNECTED_VOICE_STATES")
        c_set = _extract_js_set_strings(client_src, "SDK_CONNECTED_STATES")
        if not b_set or b_set != c_set or "user_speaking" not in b_set:
            findings.append(
                {
                    "rule": "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",
                    "id": "V11:connected_voice_states_drift:frontend/js",
                    "file": "frontend/js/supai-sdk-bridge.js",
                    "detail": f"语音活跃态集合漂移：bridge={sorted(b_set)} vs client={sorted(c_set)}",
                }
            )

        # 2. mapSdkVoiceStateToCallState 必须将 audioSuspended/uplinkStalled 映射为非绿灯降级态
        map_body = _extract_function_body(client_src, r"function\s+mapSdkVoiceStateToCallState\s*\([^)]*\)\s*\{")
        if not map_body or not (
            re.search(r"""status\s*:\s*["']audio_suspended["']""", map_body)
            and re.search(r"""status\s*:\s*["']no_audio["']""", map_body)
            and re.search(r"""status\s*:\s*["']slow_connect["']""", map_body)
        ):
            findings.append(
                {
                    "rule": "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",
                    "id": "V11:map_sdk_state_missing_degraded_states:frontend/js/voice-call-client.js",
                    "file": "frontend/js/voice-call-client.js",
                    "detail": "mapSdkVoiceStateToCallState() 缺少 audio_suspended / no_audio / slow_connect 非绿灯降级映射",
                }
            )

        # 3. buildVoiceCallHelloFrame 标准协议字段完整（与主平台 acmol/supai voice_call 网关对齐）
        hello_body = _extract_function_body(client_src, r"function\s+buildVoiceCallHelloFrame\s*\([^)]*\)\s*\{")
        if not hello_body or not all(
            re.search(pat, hello_body)
            for pat in (r"""type\s*:\s*["']hello["']""", r"\bclient_source\b", r"\baudio\s*:", r"\btts\s*:", r"\bformats\s*:")
        ):
            findings.append(
                {
                    "rule": "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",
                    "id": "V11:voice_call_client_hello_contract_drift:frontend/js/voice-call-client.js",
                    "file": "frontend/js/voice-call-client.js",
                    "detail": "buildVoiceCallHelloFrame() 缺少跨仓标准握手必需字段（type/client_source/audio/tts.formats）",
                }
            )

        # 4. supai-sdk-bridge.js 必须读取主平台 site-sdk.js getAudioDiagnostics() 的核心诊断字段
        required_diag_fields = ("getAudioDiagnostics", "audioSuspended", "ctxState", "uplinkFrames", "uplinkPaused")
        missing_diag = [k for k in required_diag_fields if k not in bridge_src]
        if missing_diag:
            findings.append(
                {
                    "rule": "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",
                    "id": "V11:sdk_bridge_missing_diag_fields:frontend/js/supai-sdk-bridge.js",
                    "file": "frontend/js/supai-sdk-bridge.js",
                    "detail": f"supai-sdk-bridge.js 缺少跨仓诊断核心字段读取：{', '.join(missing_diag)}",
                }
            )

    if voice_path.is_file():
        v_src = _strip_js_comments(voice_path.read_text("utf-8"))
        if not all(re.search(pat, v_src) for pat in (r"""type\s*:\s*["']hello["']""", r"\bclient_source\b", r"\baudio\s*:", r"\btts\s*:", r"\bformats\s*:")):
            findings.append(
                {
                    "rule": "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",
                    "id": "V11:voice_js_hello_contract_drift:frontend/js/voice.js",
                    "file": "frontend/js/voice.js",
                    "detail": "voice.js 缺少跨仓标准握手必需字段（type/client_source/audio/tts.formats）",
                }
            )
    return findings


def _check_v12_v3_docs_and_baseline_clean(root: Path) -> list[dict[str, Any]]:
    """V12：校验二期遗留基线债表彻底归零，且三期反思文档与跨仓验收规范完整落盘。"""
    findings: list[dict[str, Any]] = []

    bl_path = root / "tools" / "voice_wakeup_baseline.json"
    if bl_path.is_file():
        try:
            raw = json.loads(bl_path.read_text("utf-8"))
            remaining = [
                f"{rule}:{item.get('id')}"
                for rule, items in (raw.get("rules") or {}).items()
                for item in (items or [])
            ]
            if remaining:
                findings.append(
                    {
                        "rule": "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",
                        "id": "V12:baseline_not_clean:tools/voice_wakeup_baseline.json",
                        "file": "tools/voice_wakeup_baseline.json",
                        "detail": f"tools/voice_wakeup_baseline.json 仍残留 {len(remaining)} 条未清债务：{', '.join(remaining[:4])}",
                    }
                )
        except Exception as exc:
            findings.append(
                {
                    "rule": "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",
                    "id": "V12:baseline_invalid_json:tools/voice_wakeup_baseline.json",
                    "file": "tools/voice_wakeup_baseline.json",
                    "detail": f"tools/voice_wakeup_baseline.json 解析失败：{exc}",
                }
            )

    guide = root / "docs" / "voice-wakeup-cross-repo-guide.md"
    if not guide.is_file():
        findings.append(
            {
                "rule": "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",
                "id": "V12:missing_guide:docs/voice-wakeup-cross-repo-guide.md",
                "file": "docs/voice-wakeup-cross-repo-guide.md",
                "detail": "缺少跨仓语音规范文档 docs/voice-wakeup-cross-repo-guide.md",
            }
        )
    else:
        text = guide.read_text("utf-8")
        required_tokens = (
            "#947",
            "#949",
            "51094521f33f",
            "activity_pause",
            "SupaiNativeAudio",
            "trackReadyState",
            "uplink_stalled_midcall",
            "160 KB",
            "auth_expired",
            "check_voice_wakeup_v3_guardrails.py",
        )
        missing = [t for t in required_tokens if t not in text]
        if missing:
            findings.append(
                {
                    "rule": "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",
                    "id": "V12:guide_missing_v3_tokens:docs/voice-wakeup-cross-repo-guide.md",
                    "file": "docs/voice-wakeup-cross-repo-guide.md",
                    "detail": f"docs/voice-wakeup-cross-repo-guide.md 缺少三期关键条目：{', '.join(missing)}",
                }
            )

    for rel in (
        "docs/history/goal-949-voice-wakeup-guardrails-v3/design.md",
        "docs/acceptance/goal-949-voice-wakeup-guardrails-v3.md",
    ):
        if not (root / rel).is_file():
            findings.append(
                {
                    "rule": "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",
                    "id": f"V12:missing_doc:{rel}",
                    "file": rel,
                    "detail": f"缺少目标 #949 配套文档 {rel}",
                }
            )
    return findings


RULE_CHECKERS = {
    "V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY": _check_v8_voice_js_no_onopen_fake_live_and_401,
    "V9_FIRST_SCREEN_WIRE_BUDGET_STATIC_GUARD": _check_v9_first_screen_wire_budget_static,
    "V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT": _check_v10_uplink_gate_and_arbiter_watchdog_contract,
    "V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT": _check_v11_cross_repo_voice_protocol_contract,
    "V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN": _check_v12_v3_docs_and_baseline_clean,
}


def evaluate_v3_guardrails(
    root: Path = REPO_ROOT,
    *,
    rules: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    selected = tuple(rules) if rules else ALL_V3_RULES
    for r in selected:
        if r not in RULE_CHECKERS:
            raise ValueError(f"未知三期守卫规则: {r}")

    blocking: list[dict[str, Any]] = []
    per_rule: dict[str, int] = {}
    for r in selected:
        hits = RULE_CHECKERS[r](root)
        blocking.extend(hits)
        per_rule[r] = len(hits)

    budget = measure_first_screen_shell_budget(root) if (root / "frontend" / "app.js").is_file() else None
    warnings: list[str] = []
    if budget and budget["warn_exceeded"] and budget["total_wire_bytes"] <= budget["hard_limit_bytes"]:
        warnings.append(
            f"首屏静态外壳 gzip 体积 {budget['total_wire_kb']} KB 已超预警线 {budget['warn_limit_bytes']/1024:.1f} KB"
            f"（距硬上限 {budget['hard_limit_bytes']/1024:.1f} KB 仅余 {budget['headroom_kb']} KB），新增代码务必保持精简或按需懒加载"
        )

    return {
        "ok": len(blocking) == 0,
        "rules_checked": list(selected),
        "blocking_count": len(blocking),
        "per_rule": per_rule,
        "blocking": blocking,
        "warnings": warnings,
        "first_screen_budget": budget,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛 · 语音唤醒与首屏预算防复发静态守卫（#949 三期 V8~V12）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--rules", type=str, default="", help="仅执行逗号分隔的规则名")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = parser.parse_args(argv)

    selected: list[str] | None = None
    if args.rules.strip():
        selected = [x.strip() for x in args.rules.split(",") if x.strip()]
        unknown = [x for x in selected if x not in RULE_CHECKERS]
        if unknown:
            print(f"ERROR: 未知三期守卫规则 {unknown}，可选：{list(ALL_V3_RULES)}", file=sys.stderr)
            return 2

    report = evaluate_v3_guardrails(args.root.resolve(), rules=selected)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        budget = report.get("first_screen_budget")
        b_str = f" shell_wire={budget['total_wire_kb']}KB/{budget['hard_limit_bytes']/1024:.0f}KB" if budget else ""
        print(f"[voice-wakeup-guardrails-v3] ok={report['ok']} blocking={report['blocking_count']}{b_str}")
        for w in report["warnings"]:
            print(f"  [WARN] {w}")
        for item in report["blocking"]:
            print(f"  [BLOCK] {item['id']} -> {item['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
