#!/usr/bin/env python3
"""小小AI启蒙岛 · 十期语音播报性能、可靠性与禁绕大模型防复发守卫（目标 #1125 · VB1~VB6）。

承接一期 #878 至九期 #1096（V1~V35 + VA1~VA6 + K1~K5），系统复盘近 14 天 `voice_site_wakeup` 域
14 次重复故障（含 #989/#1010/#1043/#1069/#1094/#1108 及最新 #1122 关闭语音通话时自动语音播报极慢且成功率低），
在九期“三通道路由”基础上正交补齐性能预算、载荷格式、缓存覆盖、看门狗/手势/回退可靠性及 E2E 防假绿灯门禁：

  VB1_DECLARATIVE_BROADCAST_PERF_CONTRACT（严格零债务）
      — 校验真相源 `tools/voice_broadcast_perf_contract.json` 完整且关键预算/开关不可退化。
  VB2_VOICE_OFF_NO_LLM_BYPASS_GUARD（严格零债务）
      — 校验未连麦（已关闭语音通话）自动播报严禁绕行大模型：
        `isVoiceCallSuppressing` 优先遵守 `isVoiceCallExplicitlyOff`、
        `handleUserDemoSpeak` 仅 `inCall && !userInitiated && !localDirect` 允许转发、
        `forwardTemplateSpeechToAgent` 首行检查 `!isVoiceActive()`、
        `SupaiSdkBridge.reportTemplateSpeechEvent`/`notifyMajorEvent` 双重检查 `_canOutboundToAgent()`。
  VB3_TTS_COMPRESSION_PAYLOAD_AND_CACHE_GUARD（棘轮锁定 #1122 在途债务）
      — 校验平台兜底 `/api/tts` 传输与缓存契约：
        (1) `frontend/js/platform-tts.js` 严禁硬编码唯一未压缩 `const format = "wav"`（须优先压缩格式 mp3 等），
            且守住单飞行 `_inFlight` 与客户端 LRU 缓存；
        (2) `backend/app/main.py` 需支持 `mp3` 压缩格式（兼容 `wav`），`_tts_cache_put` 单条上限 >= 1MB 避免长句缓存穿透；
        (3) 安全红线（严格零债务）：服务端仅用 `settings.supai_platform_url`（防 SSRF），响应保持 `no-store`，不向客户端泄露 `x-supai-token`。
  VB4_PLAYBACK_RELIABILITY_WATCHDOG_AND_FALLBACK_GUARD（棘轮锁定 #1122 在途债务）
      — 校验播报成功率红线：
        (1) `audio-arbiter.js` + `platform-tts.js` 看门狗必须分离网络下载期与播放期，避免弱网下载中途被短句看门狗误杀；
        (2) `platform-tts.js` 必须复用共享/预解锁音频播放器（避免异步 fetch 后 `new Audio()` 丢手势触发 `NotAllowedError`）；
        (3) `audio.js` 的 `speechSynthesis.speak` 必须具备 `onstart` 看门狗超时回退 `/api/tts`，且保留 `_armAutoplayRetry` 手势补播。
  VB5_E2E_ANTI_FALSE_GREEN_AND_DUAL_MODE_GUARD（棘轮锁定 #1108 既有 1 处假绿灯，新增 E2E 严格零债务）
      — 扫描 `frontend_tests/` 下语音播报 E2E 测试：
        (1) 严禁将 `HTMLAudioElement.prototype.play()` 的 reject 回调静默包装为成功（杜绝假绿灯）；
        (2) 校验 `frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py` 完整覆盖未连麦自动读题、
            0 绕大模型、真实解码音频能量 RMS、弱网延迟/缓存、`NotAllowedError` 真实拒播与手势补播、连麦/未连麦双态切换。
  VB6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT（严格零债务）
      — 校验十期必检文件齐全、CI 已接线、复盘/设计/验收/铁律文档关键章节完整、新增测试严格 0 处未标注固定等待。

运行模式：
- 默认模式（棘轮基线不扩张）：对照 `tools/voice_broadcast_baseline.json`，精确锁定与并行在跑 `#1122`（Task #3324）
  及既有 `#1108` 关联的存量债务；严禁任何新增违规或债务扩张，待 `#1122` 合入后自动标 `RETIRED DEBT`。
- `--strict-no-debt` 模式：忽略基线债表，要求 `VB1~VB6` 全部严格 0 债务。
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
DEFAULT_CONTRACT = Path(__file__).resolve().parent / "voice_broadcast_perf_contract.json"
DEFAULT_BASELINE = Path(__file__).resolve().parent / "voice_broadcast_baseline.json"

ALL_RULES: tuple[str, ...] = (
    "VB1_DECLARATIVE_BROADCAST_PERF_CONTRACT",
    "VB2_VOICE_OFF_NO_LLM_BYPASS_GUARD",
    "VB3_TTS_COMPRESSION_PAYLOAD_AND_CACHE_GUARD",
    "VB4_PLAYBACK_RELIABILITY_WATCHDOG_AND_FALLBACK_GUARD",
    "VB5_E2E_ANTI_FALSE_GREEN_AND_DUAL_MODE_GUARD",
    "VB6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT",
)

REQUIRED_FILES: tuple[str, ...] = (
    "tools/voice_broadcast_perf_contract.json",
    "tools/check_voice_broadcast_guardrails.py",
    "tools/voice_broadcast_baseline.json",
    "frontend/app.js",
    "frontend/js/audio.js",
    "frontend/js/audio-arbiter.js",
    "frontend/js/platform-tts.js",
    "frontend/js/action-sync.js",
    "frontend/js/supai-sdk-bridge.js",
    "backend/app/main.py",
    "docs/postmortems/goal-1125-voice-broadcast-14-faults-reflection.md",
    "docs/history/goal-1125-voice-broadcast-guardrails/design.md",
    "docs/acceptance/goal-1125-voice-broadcast-guardrails.md",
    "docs/design/voice-audio-wakeup-invariants.md",
    "backend/tests/test_goal1125_voice_broadcast_guardrails.py",
    "frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py",
    ".github/workflows/backend-tests.yml",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)

# 检出在 E2E 测试里把 audio.play() reject 直接当成功回调的假绿灯反模式（同时兼容纯 JS 与 Python f-string 双花括号）
_SWALLOW_PLAY_REJECT_RE = re.compile(
    r"\.then\(\s*\(\s*\)\s*=>\s*\{+\s*firePlaying\s*\(\s*\)\s*;?\s*\}+\s*,\s*\(\s*[^)]*\)\s*=>\s*\{+\s*firePlaying\s*\(\s*\)\s*;?\s*\}+\s*\)"
    r"|\.catch\(\s*\(\s*[^)]*\)\s*=>\s*\{+[^}]{0,120}(?:firePlaying|onplaying)\s*\(\s*\)",
    re.S,
)

# 检出在 #1125 真实音频 E2E 中手工伪造 el.onplaying()/el.onended() 替代原生 audio.play() 的假桩反模式
_FAKE_PLAY_SYNTH_EVENT_RE = re.compile(
    r"\b(?:el|this|audio)\s*\.\s*onplaying\s*\(\s*\)|\b(?:el|this|audio)\s*\.\s*onended\s*\(\s*\)",
    re.S,
)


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


def _extract_top_level_js_func(text: str, start_idx: int) -> str:
    brace_start = text.find("{", start_idx)
    if brace_start < 0:
        return ""
    m_end = re.search(r"\n\}[ \t]*(?:\n|$)", text[brace_start:])
    if m_end:
        return text[brace_start : brace_start + m_end.end()]
    return text[brace_start:]


def load_contract(path: Path = DEFAULT_CONTRACT) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text("utf-8"))


def evaluate_broadcast_sla(contract: dict[str, Any], sample: dict[str, Any]) -> dict[str, Any]:
    """按十期声明式性能与可靠性契约评估单次播报样本（供线上日志回放与自动化门禁使用）。

    sample 字段：
      - voice_call_active: bool
      - forwarded_to_llm: bool
      - first_audio_latency_ms: float | None
      - cache_hit: bool
      - audio_format: str (e.g. "mp3", "wav")
      - payload_bytes: int
      - text_chars: int
      - decoded_rms: float
      - failed: bool
      - watchdog_killed: bool
      - overlap_violations: int
      - max_inflight: int
    """
    violations: list[str] = []
    off_cfg = contract.get("voice_call_off_auto_broadcast") or {}
    on_cfg = contract.get("voice_call_on_coexistence") or {}
    tts_cfg = contract.get("tts_transport_and_cache") or {}

    call_on = bool(sample.get("voice_call_active"))
    forwarded = bool(sample.get("forwarded_to_llm"))
    latency = sample.get("first_audio_latency_ms")
    cache_hit = bool(sample.get("cache_hit"))
    fmt = str(sample.get("audio_format") or "").lower().strip()
    payload_bytes = int(sample.get("payload_bytes") or 0)
    text_chars = max(1, int(sample.get("text_chars") or 1))
    rms = float(sample.get("decoded_rms") or 0.0)
    failed = bool(sample.get("failed"))
    watchdog_killed = bool(sample.get("watchdog_killed"))
    overlaps = int(sample.get("overlap_violations") or 0)
    max_inflight = int(sample.get("max_inflight") or 1)

    if not call_on and forwarded and off_cfg.get("forward_to_llm") == "forbidden":
        violations.append("voice_off_forwarded_to_llm")

    if failed or watchdog_killed:
        violations.append("broadcast_failed_or_watchdog_killed")

    lat_limit = float(
        off_cfg.get("cache_hit_first_audio_latency_ms", 300)
        if cache_hit
        else off_cfg.get("max_first_audio_latency_ms", 2500)
    )
    if latency is None or float(latency) > lat_limit:
        violations.append(f"first_audio_latency_exceeded:{latency}>{lat_limit}")

    min_rms = float(off_cfg.get("min_decoded_audio_rms", 0.05))
    if rms < min_rms:
        violations.append(f"decoded_audio_rms_too_low:{rms:.4f}<{min_rms}")

    pref_fmts = {str(x).lower() for x in (tts_cfg.get("preferred_compressed_formats") or ["mp3", "ogg", "opus"])}
    if fmt and fmt == "wav" and tts_cfg.get("forbid_hardcoded_wav_only") and payload_bytes > int(
        tts_cfg.get("max_single_utterance_payload_bytes", 160000)
    ):
        violations.append(f"uncompressed_wav_payload_over_budget:{payload_bytes}")

    max_bytes = int(tts_cfg.get("max_single_utterance_payload_bytes", 160000))
    if payload_bytes > max_bytes:
        violations.append(f"payload_bytes_over_budget:{payload_bytes}>{max_bytes}")

    max_bpc = float(tts_cfg.get("max_compressed_payload_bytes_per_char", 1200))
    if payload_bytes > 0 and (payload_bytes / text_chars) > max_bpc:
        violations.append(f"bytes_per_char_over_budget:{payload_bytes / text_chars:.1f}>{max_bpc}")

    if overlaps > int(on_cfg.get("overlap_violations_budget", 0)):
        violations.append(f"audio_arbiter_overlap:{overlaps}")

    if max_inflight > int(off_cfg.get("single_flight_max_inflight", 1)):
        violations.append(f"single_flight_exceeded:{max_inflight}")

    if fmt and fmt not in pref_fmts and not cache_hit and payload_bytes > 100000:
        violations.append(f"non_preferred_heavy_format:{fmt}")

    return {
        "compliant": len(violations) == 0,
        "violations": violations,
    }


def check_vb1_declarative_contract(root: Path) -> list[Finding]:
    """VB1：校验声明式语音播报性能与可靠性契约完整且红线不可被改松。"""
    rule = "VB1_DECLARATIVE_BROADCAST_PERF_CONTRACT"
    rel = "tools/voice_broadcast_perf_contract.json"
    cpath = root / rel
    if not cpath.is_file():
        return [Finding(rule, "VB1:missing_contract_file", rel, 1, f"缺少十期契约文件 {rel}")]
    try:
        contract = json.loads(cpath.read_text("utf-8"))
    except Exception as exc:
        return [Finding(rule, "VB1:invalid_contract_json", rel, 1, f"契约 JSON 解析失败: {exc}")]

    findings: list[Finding] = []
    off_cfg = contract.get("voice_call_off_auto_broadcast") or {}
    if off_cfg.get("forward_to_llm") != "forbidden":
        findings.append(
            Finding(rule, "VB1:voice_off_allows_llm", rel, 1, "voice_call_off_auto_broadcast.forward_to_llm 必须为 'forbidden'")
        )
    if not (0 < float(off_cfg.get("max_first_audio_latency_ms", 0)) <= 3000):
        findings.append(
            Finding(rule, "VB1:first_audio_latency_budget_too_loose", rel, 1, "max_first_audio_latency_ms 必须在 (0, 3000] ms 内")
        )
    if float(off_cfg.get("min_decoded_audio_rms", 0)) < 0.05:
        findings.append(
            Finding(rule, "VB1:min_decoded_rms_too_low", rel, 1, "min_decoded_audio_rms 不得低于 0.05")
        )
    if float(off_cfg.get("max_failure_rate", 1.0)) > 0.0:
        findings.append(
            Finding(rule, "VB1:failure_rate_budget_nonzero", rel, 1, "常规回归环境 max_failure_rate 必须为 0.0")
        )

    tts_cfg = contract.get("tts_transport_and_cache") or {}
    if tts_cfg.get("forbid_hardcoded_wav_only") is not True:
        findings.append(
            Finding(rule, "VB1:wav_only_not_forbidden", rel, 1, "tts_transport_and_cache.forbid_hardcoded_wav_only 必须为 true")
        )
    if int(tts_cfg.get("min_backend_cache_single_entry_bytes", 0)) < 1024 * 1024:
        findings.append(
            Finding(rule, "VB1:backend_cache_min_too_small", rel, 1, "min_backend_cache_single_entry_bytes 必须 >= 1048576 (1MB)")
        )

    rel_cfg = contract.get("playback_reliability") or {}
    for key in (
        "watchdog_must_separate_download_phase",
        "require_shared_audio_element_reuse",
        "require_web_speech_onstart_fallback_watchdog",
        "require_autoplay_gesture_retry",
        "forbid_swallowing_audio_play_reject_in_tests",
    ):
        if rel_cfg.get(key) is not True:
            findings.append(Finding(rule, f"VB1:reliability_flag_disabled:{key}", rel, 1, f"playback_reliability.{key} 必须为 true"))

    sec_cfg = contract.get("security_invariants") or {}
    for key in ("token_redaction_required", "ssrf_platform_url_server_only", "blind_mode_redaction_required", "parent_layer_redaction_required"):
        if sec_cfg.get(key) is not True:
            findings.append(Finding(rule, f"VB1:security_flag_disabled:{key}", rel, 1, f"security_invariants.{key} 必须为 true"))

    return findings


def check_vb2_voice_off_no_llm_bypass(root: Path) -> list[Finding]:
    """VB2：校验关闭语音通话时自动播报严禁绕行大模型（严格零债务）。"""
    rule = "VB2_VOICE_OFF_NO_LLM_BYPASS_GUARD"
    findings: list[Finding] = []

    app_rel = "frontend/app.js"
    app_path = root / app_rel
    if not app_path.is_file():
        return [Finding(rule, "VB2:missing_app_js", app_rel, 1, f"缺少 {app_rel}")]
    app_src = _strip_js_comments(app_path.read_text("utf-8"))

    m_sup = re.search(r"function\s+isVoiceCallSuppressing\s*\(\s*\)\s*\{", app_src)
    if not m_sup:
        findings.append(Finding(rule, "VB2:missing_isVoiceCallSuppressing", app_rel, 1, "缺少 isVoiceCallSuppressing()"))
    else:
        sup_body = _extract_top_level_js_func(app_src, m_sup.start())
        if not re.search(r"if\s*\(\s*isVoiceCallExplicitlyOff\s*\(\s*\)\s*\)\s*return\s+false\s*;", sup_body):
            findings.append(
                Finding(
                    rule,
                    "VB2:suppressing_missing_explicit_off_priority",
                    app_rel,
                    _line_no(app_src, m_sup.start()),
                    "isVoiceCallSuppressing() 必须最先检查 isVoiceCallExplicitlyOff() 返回 false，防止关麦后仍判为连麦态",
                )
            )

    m_demo = re.search(r"function\s+handleUserDemoSpeak\s*\([^)]*\)\s*\{", app_src)
    if not m_demo:
        findings.append(Finding(rule, "VB2:missing_handleUserDemoSpeak", app_rel, 1, "缺少 handleUserDemoSpeak()"))
    else:
        demo_body = _extract_top_level_js_func(app_src, m_demo.start())
        if not re.search(r"if\s*\(\s*inCall\s*&&\s*!userInitiated\s*&&\s*!localDirect\s*&&\s*isAiHostedIntro\s*\)", demo_body):
            findings.append(
                Finding(
                    rule,
                    "VB2:demo_speak_bypass_guard_broken",
                    app_rel,
                    _line_no(app_src, m_demo.start()),
                    "handleUserDemoSpeak() 必须严格限定仅 inCall && !userInitiated && !localDirect && isAiHostedIntro 才可转发 AI，未连麦与常规关卡禁止绕行大模型",
                )
            )

    act_rel = "frontend/js/action-sync.js"
    act_path = root / act_rel
    if act_path.is_file():
        act_src = _strip_js_comments(act_path.read_text("utf-8"))
        m_fwd = re.search(r"export\s+function\s+forwardTemplateSpeechToAgent\s*\(", act_src)
        if not m_fwd:
            findings.append(Finding(rule, "VB2:missing_forwardTemplateSpeechToAgent", act_rel, 1, "缺少 forwardTemplateSpeechToAgent()"))
        else:
            fwd_body = _extract_top_level_js_func(act_src, m_fwd.start())
            if not re.search(r'if\s*\(\s*typeof\s+isVoiceActive\s*===\s*"function"\s*&&\s*!isVoiceActive\s*\(\s*\)\s*\)\s*return\s+false\s*;', fwd_body):
                findings.append(
                    Finding(
                        rule,
                        "VB2:forward_speech_missing_voice_off_guard",
                        act_rel,
                        _line_no(act_src, m_fwd.start()),
                        "forwardTemplateSpeechToAgent() 必须校验 !isVoiceActive() 时立即 return false",
                    )
                )
    else:
        findings.append(Finding(rule, "VB2:missing_action_sync", act_rel, 1, f"缺少 {act_rel}"))

    sdk_rel = "frontend/js/supai-sdk-bridge.js"
    sdk_path = root / sdk_rel
    if sdk_path.is_file():
        sdk_src = _strip_js_comments(sdk_path.read_text("utf-8"))
        for fn_name in ("reportTemplateSpeechEvent", "notifyMajorEvent"):
            m_fn = re.search(rf"async\s+{fn_name}\s*\([^)]*\)\s*\{{", sdk_src)
            if not m_fn:
                findings.append(Finding(rule, f"VB2:missing_sdk_{fn_name}", sdk_rel, 1, f"SupaiSdkBridge 缺少 {fn_name}()"))
            else:
                snippet = sdk_src[m_fn.start() : m_fn.start() + 900]
                if "if (!this._canOutboundToAgent())" not in snippet:
                    findings.append(
                        Finding(
                            rule,
                            f"VB2:sdk_{fn_name}_missing_outbound_guard",
                            sdk_rel,
                            _line_no(sdk_src, m_fn.start()),
                            f"SupaiSdkBridge.{fn_name}() 必须校验 !this._canOutboundToAgent() 阻断关麦外发大模型",
                        )
                    )
    else:
        findings.append(Finding(rule, "VB2:missing_supai_sdk_bridge", sdk_rel, 1, f"缺少 {sdk_rel}"))

    return findings


def check_vb3_tts_compression_and_cache(root: Path) -> list[Finding]:
    """VB3：校验平台 TTS 压缩格式、载荷/缓存预算、单飞行与安全边界。"""
    rule = "VB3_TTS_COMPRESSION_PAYLOAD_AND_CACHE_GUARD"
    findings: list[Finding] = []

    ptts_rel = "frontend/js/platform-tts.js"
    ptts_path = root / ptts_rel
    if not ptts_path.is_file():
        return [Finding(rule, "VB3:missing_platform_tts", ptts_rel, 1, f"缺少 {ptts_rel}")]
    ptts_src = _strip_js_comments(ptts_path.read_text("utf-8"))

    # (1) 禁止硬编码唯一未压缩 wav（#1122 核心根因：643~894KB WAV 在弱网耗时 10~24.8s）
    m_wav = re.search(r'\bconst\s+format\s*=\s*["\']wav["\']\s*;', ptts_src)
    has_compressed = bool(re.search(r'["\'](?:mp3|ogg|opus)["\']', ptts_src))
    if m_wav or not has_compressed:
        line = _line_no(ptts_src, m_wav.start()) if m_wav else 1
        findings.append(
            Finding(
                rule,
                "VB3:platform_tts_hardcoded_uncompressed_wav",
                ptts_rel,
                line,
                "frontend/js/platform-tts.js 硬编码未压缩 format='wav'（80字高达643-894KB，弱网下载达21s），必须优先请求压缩音频格式(mp3)",
            )
        )

    # (2) 单飞行并发 <= 1 与客户端 LRU 缓存不可退化（严格零债务）
    if "let _inFlight = null" not in ptts_src or "_fetchSingleFlightBlob" not in ptts_src:
        findings.append(
            Finding(rule, "VB3:platform_tts_missing_single_flight", ptts_rel, 1, "platform-tts.js 缺失单飞行并发控制(_inFlight/_fetchSingleFlightBlob)")
        )
    if "const _blobCache = new Map()" not in ptts_src or "_cacheGet(" not in ptts_src or "_cachePut(" not in ptts_src:
        findings.append(
            Finding(rule, "VB3:platform_tts_missing_lru_cache", ptts_rel, 1, "platform-tts.js 缺失客户端有界 Blob LRU 缓存")
        )

    # (3) 后端 /api/tts 检查：支持 mp3 + 缓存单条上限 >= 1MB + SSRF/令牌安全边界
    main_rel = "backend/app/main.py"
    main_path = root / main_rel
    if not main_path.is_file():
        findings.append(Finding(rule, "VB3:missing_backend_main", main_rel, 1, f"缺少 {main_rel}"))
        return findings
    main_src = main_path.read_text("utf-8")

    # 检查 TtsRequest 是否支持 mp3（同时保持向后兼容 wav）
    m_req = re.search(r"class\s+TtsRequest\b[\s\S]{0,600}", main_src)
    if not m_req:
        findings.append(Finding(rule, "VB3:missing_tts_request_model", main_rel, 1, "backend/app/main.py 缺少 TtsRequest 定义"))
    else:
        req_block = m_req.group(0)
        if "mp3" not in req_block:
            findings.append(
                Finding(
                    rule,
                    "VB3:backend_tts_missing_mp3_format",
                    main_rel,
                    _line_no(main_src, m_req.start()),
                    "TtsRequest.format 未支持压缩格式 mp3（仅 wav 会导致长句载荷暴涨 12-16 倍）",
                )
            )

    # 检查 _tts_cache_put 单条上限不得为 512 * 1024（导致 643~894KB 长读题永久缓存穿透）
    m_cput = re.search(r"def\s+_tts_cache_put\b[\s\S]{0,900}", main_src)
    if not m_cput:
        findings.append(Finding(rule, "VB3:missing_tts_cache_put", main_rel, 1, "backend/app/main.py 缺少 _tts_cache_put"))
    else:
        cput_block = m_cput.group(0)
        m_small_cap = re.search(r"min\(\s*512\s*\*\s*1024\s*,", cput_block)
        if m_small_cap:
            findings.append(
                Finding(
                    rule,
                    "VB3:backend_tts_cache_cap_too_small_512kb",
                    main_rel,
                    _line_no(main_src, m_cput.start() + m_small_cap.start()),
                    "_tts_cache_put 单条上限为 512KB，导致 643-894KB 长读题永久缓存穿透，必须放宽至 >= 1MB（或配合 mp3 压缩同步治理）",
                )
            )

    # 安全红线（严格零债务）：禁止从客户端请求覆盖 platform_url（SSRF），禁止响应缓存或泄露 token
    m_ep = re.search(r'@app\.post\("/api/tts"[\s\S]{0,3200}', main_src)
    if not m_ep:
        findings.append(Finding(rule, "VB3:missing_api_tts_endpoint", main_rel, 1, "缺少 @app.post('/api/tts') 端点"))
    else:
        ep_block = m_ep.group(0)
        if "settings.supai_platform_url" not in ep_block:
            findings.append(
                Finding(rule, "VB3:api_tts_ssrf_guard_missing", main_rel, _line_no(main_src, m_ep.start()), "/api/tts 必须仅读取服务端 settings.supai_platform_url 严防 SSRF")
            )
        if 'request.headers.get("x-supai-token")' not in ep_block:
            findings.append(
                Finding(rule, "VB3:api_tts_token_guard_missing", main_rel, _line_no(main_src, m_ep.start()), "/api/tts 必须校验平台代理注入的 x-supai-token")
            )
        if "platform_token" in ep_block and re.search(r'JSONResponse\([^)]*platform_token|log\.(?:info|warning|error)\([^)]*platform_token', ep_block):
            findings.append(
                Finding(rule, "VB3:api_tts_token_leak_risk", main_rel, _line_no(main_src, m_ep.start()), "/api/tts 响应或日志疑似泄露 platform_token")
            )

    return findings


def check_vb4_playback_reliability(root: Path) -> list[Finding]:
    """VB4：校验下载期看门狗分离、共享播放器复用防 NotAllowedError、Web Speech onstart 兜底。"""
    rule = "VB4_PLAYBACK_RELIABILITY_WATCHDOG_AND_FALLBACK_GUARD"
    findings: list[Finding] = []

    arb_rel = "frontend/js/audio-arbiter.js"
    ptts_rel = "frontend/js/platform-tts.js"
    aud_rel = "frontend/js/audio.js"

    arb_src = _strip_js_comments((root / arb_rel).read_text("utf-8")) if (root / arb_rel).is_file() else ""
    ptts_src = _strip_js_comments((root / ptts_rel).read_text("utf-8")) if (root / ptts_rel).is_file() else ""
    aud_src = _strip_js_comments((root / aud_rel).read_text("utf-8")) if (root / aud_rel).is_file() else ""

    # (1) 看门狗下载期与播放期分离（防弱网下载 8.5s 即触发 watchdog_timeout 掐死音频）
    has_wd_extend = bool(
        re.search(r"\b(?:extendWatchdog|resetWatchdog|refreshWatchdog|armPlaybackWatchdog|pauseWatchdogForFetch|setLocalFetching)\s*\(", arb_src)
        and re.search(r"\b(?:extendWatchdog|resetWatchdog|refreshWatchdog|armPlaybackWatchdog|pauseWatchdogForFetch|setLocalFetching)\s*\(", ptts_src + "\n" + aud_src)
    )
    if not has_wd_extend:
        findings.append(
            Finding(
                rule,
                "VB4:watchdog_not_separated_from_download_phase",
                arb_rel,
                341,
                "AudioArbiter 看门狗未与 /api/tts 网络下载期分离（17字短句下载8.57s即被 watchdog_timeout 误杀），需提供下载期续期/重置机制",
            )
        )

    # (2) 共享音频播放器复用（防异步 fetch 完成后 new Audio() 丢失手势激活报 NotAllowedError）
    has_shared_audio = bool(
        re.search(r"_sharedAudioEl|_reusableAudio|ensureSharedAudio|unlockAudioElement|track\._sharedAudio|this\._sharedAudio", ptts_src + "\n" + aud_src)
    )
    if not has_shared_audio:
        m_new = re.search(r"new\s+Audio\s*\(\s*\)", ptts_src)
        findings.append(
            Finding(
                rule,
                "VB4:platform_tts_missing_shared_audio_reuse",
                ptts_rel,
                _line_no(ptts_src, m_new.start()) if m_new else 1,
                "platform-tts.js 每次异步 fetch 后新建 new Audio()，移动端易因手势过期触发 NotAllowedError 拒播，应复用已解锁音频元素",
            )
        )

    # (3) Web Speech speechSynthesis 必须有 onstart 看门狗回退 /api/tts
    m_fb = re.search(r"_fallbackTts\s*\([^)]*\)\s*\{", aud_src)
    if not m_fb:
        findings.append(Finding(rule, "VB4:missing_fallback_tts", aud_rel, 1, "audio.js 缺少 _fallbackTts()"))
    else:
        fb_slice = aud_src[m_fb.start() : m_fb.start() + 4500]
        has_onstart_watchdog = bool(
            re.search(r"onstartTimer|startWatchdog|webSpeechStartTimer|speechStartTimer|started\s*=\s*false[\s\S]{0,1200}setTimeout[\s\S]{0,600}onWebFail", fb_slice)
        )
        if not has_onstart_watchdog:
            findings.append(
                Finding(
                    rule,
                    "VB4:web_speech_missing_onstart_fallback_watchdog",
                    aud_rel,
                    _line_no(aud_src, m_fb.start()),
                    "audio.js:_fallbackTts 缺少 speechSynthesis onstart 超时看门狗，静默卡在 queued 时永不降级 /api/tts",
                )
            )

    # (4) 严格零债务：保留 _armAutoplayRetry 手势补播与音频仲裁清理
    if "_armAutoplayRetry(" not in aud_src:
        findings.append(Finding(rule, "VB4:missing_autoplay_retry_recovery", aud_rel, 1, "audio.js 缺失 _armAutoplayRetry 手势补播恢复机制"))

    return findings


def check_vb5_e2e_anti_false_green(root: Path) -> list[Finding]:
    """VB5：扫描语音 E2E 测试，严禁吞掉 audio.play() reject 制造假绿灯，并强制存在十期端到端契约测试。"""
    rule = "VB5_E2E_ANTI_FALSE_GREEN_AND_DUAL_MODE_GUARD"
    findings: list[Finding] = []

    ft_dir = root / "frontend_tests"
    if not ft_dir.is_dir():
        return [Finding(rule, "VB5:missing_frontend_tests_dir", "frontend_tests", 1, "缺少 frontend_tests 目录")]

    # (1) 扫描全部 E2E 文件，捕获把 play() reject 伪装成成功的假绿灯代码
    for py_file in sorted(ft_dir.glob("test_*.py")):
        rel = py_file.relative_to(root).as_posix()
        src = py_file.read_text("utf-8", errors="ignore")
        for m in _SWALLOW_PLAY_REJECT_RE.finditer(src):
            findings.append(
                Finding(
                    rule,
                    f"VB5:e2e_swallows_audio_play_reject:{py_file.name}",
                    rel,
                    _line_no(src, m.start()),
                    f"{rel} 将 HTMLAudioElement.play() 的 reject 回调强行当成功执行，会掩盖真机 NotAllowedError 拒播导致假绿灯",
                )
            )

    # (2) 校验十期端到端必跑防复发测试文件与核心去桩真实播放断言俱全（严格零债务）
    e2e_rel = "frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py"
    e2e_path = root / e2e_rel
    if not e2e_path.is_file():
        findings.append(Finding(rule, "VB5:missing_goal1125_e2e", e2e_rel, 1, f"缺少十期必跑端到端契约测试 {e2e_rel}"))
    else:
        e2e_src = e2e_path.read_text("utf-8")
        # 严禁在 #1125 契约 E2E 中手工伪造 el.onplaying()/el.onended() 替代原生 audio.play()
        m_fake = _FAKE_PLAY_SYNTH_EVENT_RE.search(e2e_src)
        if m_fake:
            findings.append(
                Finding(
                    rule,
                    "VB5:goal1125_e2e_fakes_play_events",
                    e2e_rel,
                    _line_no(e2e_src, m_fake.start()),
                    f"{e2e_rel} 严禁手工调用 el.onplaying()/el.onended() 伪造播放事件，必须走浏览器原生 HTMLAudioElement.play() 与真实音频采集",
                )
            )
        required_markers = {
            "sentence_builder": "需覆盖 #1122 典型关卡 sentence_builder（词块造句火车）未连麦自动读题",
            "template_read_aloud": "需显式断言未连麦自动读题 0 次发送 template_read_aloud 给大模型",
            "NotAllowedError": "需显式测试真实 audio.play() reject(NotAllowedError) 暴露与手势补播恢复",
            "decodeAudioData": "需通过浏览器原生 AudioContext.decodeAudioData 解码真实响应 AudioBuffer 计算 RMS",
            "createMediaElementSource": "需通过原生 createMediaElementSource + AnalyserNode 实时采集播放输出波形 RMS",
            "getFloatTimeDomainData": "需在真实 playing 阶段经 AnalyserNode.getFloatTimeDomainData 采样真实输出能量",
            "platformTtsCacheHits": "需校验同句重播命中缓存",
            "overlapViolations": "需校验 AudioArbiter overlapViolations == 0",
            "platformTtsMaxInFlight": "需校验高频抢占下单飞行 platformTtsMaxInFlight <= 1",
        }
        for marker, desc in required_markers.items():
            if marker not in e2e_src:
                findings.append(Finding(rule, f"VB5:goal1125_e2e_missing:{marker}", e2e_rel, 1, f"{e2e_rel} 缺少关键断言 `{marker}`：{desc}"))

    return findings


def _check_zero_fixed_waits(root: Path, rel_paths: tuple[str, ...]) -> list[Finding]:
    rule = "VB6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT"
    findings: list[Finding] = []
    for rel in rel_paths:
        fpath = root / rel
        if not fpath.is_file():
            continue
        src = fpath.read_text("utf-8")
        lines = src.splitlines()
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError as exc:
            findings.append(Finding(rule, f"VB6:syntax_error:{rel}", rel, exc.lineno or 1, f"语法错误: {exc}"))
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            call_name = ""
            if isinstance(fn, ast.Attribute) and fn.attr in {"wait_for_timeout", "sleep"}:
                call_name = fn.attr
            elif isinstance(fn, ast.Name) and fn.id == "sleep":
                call_name = fn.id
            if not call_name:
                continue
            lineno = getattr(node, "lineno", 1)
            line_text = lines[lineno - 1] if 0 < lineno <= len(lines) else ""
            if "intentional-wait:" in line_text:
                continue
            findings.append(
                Finding(
                    rule,
                    f"VB6:unannotated_fixed_wait:{rel}:{lineno}",
                    rel,
                    lineno,
                    f"新增测试禁止未标注固定等待 `{call_name}(...)`（对齐 V25/V35）",
                )
            )
    return findings


def check_vb6_self_integrity_ci_docs(root: Path) -> list[Finding]:
    """VB6：校验十期必检文件、CI 接线、复盘/规范文档与零固定等待（严格零债务）。"""
    rule = "VB6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT"
    findings: list[Finding] = []

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            findings.append(Finding(rule, f"VB6:missing_required_file:{rel}", rel, 1, f"缺少十期必检文件 {rel}"))

    ci_rel = ".github/workflows/backend-tests.yml"
    ci_path = root / ci_rel
    if ci_path.is_file():
        ci_src = ci_path.read_text("utf-8")
        if "python tools/check_voice_broadcast_guardrails.py" not in ci_src:
            findings.append(
                Finding(rule, "VB6:ci_missing_vb_guardrail_step", ci_rel, 1, f"{ci_rel} 未接入 `python tools/check_voice_broadcast_guardrails.py`")
            )

    pm_rel = "docs/postmortems/goal-1125-voice-broadcast-14-faults-reflection.md"
    pm_path = root / pm_rel
    if pm_path.is_file():
        pm_src = pm_path.read_text("utf-8")
        for token in ("#1122", "#1094", "#1108", "VB1", "VB6", "时间线", "盲区"):
            if token not in pm_src:
                findings.append(Finding(rule, f"VB6:postmortem_missing:{token}", pm_rel, 1, f"复盘文档缺少关键内容 `{token}`"))

    inv_rel = "docs/design/voice-audio-wakeup-invariants.md"
    inv_path = root / inv_rel
    if inv_path.is_file():
        inv_src = inv_path.read_text("utf-8")
        if "VB1~VB6" not in inv_src:
            findings.append(Finding(rule, "VB6:invariants_doc_missing_vb", inv_rel, 1, "铁律手册未收录十期 VB1~VB6 防复发条款"))

    findings.extend(
        _check_zero_fixed_waits(
            root,
            (
                "backend/tests/test_goal1125_voice_broadcast_guardrails.py",
                "frontend_tests/test_goal1125_voice_broadcast_e2e_guardrails.py",
            ),
        )
    )
    return findings


def run_all_checks(root: Path = REPO_ROOT) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_vb1_declarative_contract(root))
    findings.extend(check_vb2_voice_off_no_llm_bypass(root))
    findings.extend(check_vb3_tts_compression_and_cache(root))
    findings.extend(check_vb4_playback_reliability(root))
    findings.extend(check_vb5_e2e_anti_false_green(root))
    findings.extend(check_vb6_self_integrity_ci_docs(root))
    return findings


def load_baseline(path: Path = DEFAULT_BASELINE) -> dict[str, int]:
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text("utf-8"))
    debts = raw.get("debts") or {}
    out: dict[str, int] = {}
    for did, meta in debts.items():
        if isinstance(meta, dict):
            out[did] = int(meta.get("max_count", 1))
        else:
            out[did] = int(meta)
    return out


def evaluate_against_baseline(
    findings: list[Finding],
    baseline: dict[str, int],
    *,
    strict_no_debt: bool = False,
) -> dict[str, Any]:
    by_id: dict[str, list[Finding]] = {}
    for f in findings:
        by_id.setdefault(f.debt_id, []).append(f)

    blocking: list[Finding] = []
    tracked_debt: list[Finding] = []
    retired_debt: list[str] = []

    if strict_no_debt:
        blocking = list(findings)
    else:
        for did, items in by_id.items():
            total_count = sum(x.count for x in items)
            cap = baseline.get(did)
            if cap is None:
                blocking.extend(items)
            elif total_count > cap:
                blocking.extend(items)
            else:
                tracked_debt.extend(items)
        for did in sorted(baseline.keys()):
            if did not in by_id:
                retired_debt.append(did)

    per_rule: dict[str, dict[str, int]] = {r: {"blocking": 0, "tracked_debt": 0} for r in ALL_RULES}
    for f in blocking:
        per_rule.setdefault(f.rule, {"blocking": 0, "tracked_debt": 0})["blocking"] += 1
    for f in tracked_debt:
        per_rule.setdefault(f.rule, {"blocking": 0, "tracked_debt": 0})["tracked_debt"] += 1

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT_NO_DEBT" if strict_no_debt else "RATCHET",
        "blocking_count": len(blocking),
        "tracked_debt_count": len(tracked_debt),
        "retired_debt_count": len(retired_debt),
        "per_rule": per_rule,
        "blocking": [asdict(x) for x in blocking],
        "tracked_debt": [asdict(x) for x in tracked_debt],
        "retired_debt": retired_debt,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛十期语音播报性能与可靠性防复发守卫（VB1~VB6）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    parser.add_argument("--baseline", type=Path, default=None, help="棘轮基线 JSON 路径")
    parser.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线）")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    baseline_path = args.baseline or (root / "tools" / "voice_broadcast_baseline.json")
    findings = run_all_checks(root)
    baseline = load_baseline(baseline_path)
    report = evaluate_against_baseline(findings, baseline, strict_no_debt=args.strict_no_debt)

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"[voice-broadcast-guardrails] {status} | mode={report['mode']} | "
            f"blocking={report['blocking_count']} | tracked_debt={report['tracked_debt_count']} | "
            f"retired_debt={report['retired_debt_count']}"
        )
        for r in ALL_RULES:
            st = report["per_rule"][r]
            print(f"  - {r}: blocking={st['blocking']}, tracked_debt={st['tracked_debt']}")
        if report["blocking"]:
            print("BLOCKING FINDINGS:")
            for b in report["blocking"]:
                print(f"  [FAIL] {b['debt_id']} ({b['path']}:{b['line']}): {b['message']}")
        if report["tracked_debt"]:
            print("TRACKED IN-FLIGHT DEBT (归属 #1122 / #1108 清债，严禁扩张):")
            for d in report["tracked_debt"]:
                print(f"  [DEBT] {d['debt_id']} ({d['path']}:{d['line']}): {d['message']}")
        if report["retired_debt"]:
            print("RETIRED DEBT (已由业务 PR 修复，可从基线清理并切 --strict-no-debt):")
            for rid in report["retired_debt"]:
                print(f"  [RETIRED] {rid}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
