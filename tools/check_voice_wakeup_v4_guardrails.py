#!/usr/bin/env python3
"""目标 #953 小小AI启蒙岛 · 语音与字幕双通道防复发静态守卫（四期，V13~V17）。

针对三期 #949 完成后数小时仍暴露 #950（开启通话/站点助手时下方文字提示与 Agent say 对不上，
本地提示覆写下方字幕栏）以及主干 E2E 红灯 test_goal949_voice_wakeup_contract_v3_e2e.py:174
（assert 3 == 2，page.goto("/") 激活后台 app.js 并发 WS 建链污染 FakeWS 窗口），
落地 5 条零债务硬门禁（V13~V17）：

  V13_SUBTITLE_DOM_SINGLE_WRITER_GATE
      — 锁定全仓 #subtitle-text / subtitleText / subtitle-speaker DOM 单一受控写入出口：
        除 frontend/js/audio.js 四个受控方法外严禁任何文件直写字幕 DOM，且 audio.js 严禁使用 innerHTML
  V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT
      — 锁定 SubtitleTrack.agentSayOnly 单一真相源（通话态清空 text/source/last、epoch 乱序拦截、
        点读/课程音频不污染 source==='agent_say'、replay 禁重播旧机器提示、assistantEcho 同步清理）
  V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT
      — 锁定通话开启态下 app.js 严禁将本地/advisory 提示静默写入字幕，必须经 notifyMajorEvent 转交 Agent，
        且 Agent 字幕回显必须走 setAgentSay + 透传 onStopPlayback
  V16_VOICE_E2E_ISOLATION_NO_BACKGROUND_WS_RACE
      — 锁定 frontend_tests 中覆写全局 window.WebSocket 并断言 sent 计数的纯协议测试不得在未隔离后台
        app.js startAssistantWarmup() 的完整首页 "/" 上直接竞态执行（防止 assert 3 == 2 回归）
  V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT
      — 校验四期深度复盘与验收文档、跨仓规范第十章以及 site.json / tonglu.py 字幕单一通道提示词约束齐全
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_V4_RULES = (
    "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
    "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
    "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
    "V16_VOICE_E2E_ISOLATION_NO_BACKGROUND_WS_RACE",
    "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)

# 允许直接写 this.textEl.textContent 的 4 个受控方法（仅限 frontend/js/audio.js）
_AUDIO_JS_ALLOWED_TEXTEL_METHODS = (
    "clearSubtitle",
    "setAgentSay",
    "speak",
    "_startCoordinatedDemoPlayback",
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


def _extract_method_body(src: str, pattern: str) -> str | None:
    m = re.search(pattern, src)
    if not m:
        return None
    brace_idx = src.find("{", m.end() - 1)
    if brace_idx < 0:
        return None
    return _extract_brace_block(src, brace_idx)


def _iter_frontend_and_template_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for base in (root / "frontend", root / "templates_src"):
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix in {".js", ".html", ".htm"}:
                out.append(p)
    return out


def _check_v13_subtitle_dom_single_writer_gate(root: Path) -> list[dict[str, Any]]:
    """V13：全仓字幕 DOM 单一受控写入出口守卫（严禁绕过 audio.js 直写字幕 DOM，严禁 innerHTML）。"""
    findings: list[dict[str, Any]] = []

    direct_write_patterns = [
        re.compile(
            r"""\b(?:dom\.)?(?:subtitleText|subtitleSpeaker)\s*\.\s*(?:textContent|innerText|innerHTML)\s*="""
        ),
        re.compile(
            r"""\b(?:dom\.)?(?:subtitleText|subtitleSpeaker)\s*\.\s*(?:insertAdjacentHTML|replaceChildren)\s*\("""
        ),
        re.compile(
            r"""(?:getElementById|querySelector|\$)\s*\(\s*["']#?subtitle-(?:text|speaker)["']\s*\)\s*\.\s*(?:textContent|innerText|innerHTML)\s*="""
        ),
        re.compile(
            r"""(?:getElementById|querySelector|\$)\s*\(\s*["']#?subtitle-(?:text|speaker)["']\s*\)\s*\.\s*(?:insertAdjacentHTML|replaceChildren)\s*\("""
        ),
    ]

    for fp in _iter_frontend_and_template_files(root):
        rel = fp.relative_to(root).as_posix()
        if rel == "frontend/js/audio.js":
            continue
        cleaned = _strip_js_comments(fp.read_text("utf-8", errors="ignore"))
        for pat in direct_write_patterns:
            m = pat.search(cleaned)
            if m:
                findings.append(
                    {
                        "rule": "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
                        "id": f"V13:direct_subtitle_dom_write:{rel}",
                        "file": rel,
                        "detail": f"{rel} 绕过 audio.js 受控入口直接写入字幕 DOM：{m.group(0)[:80]}",
                    }
                )
                break

    # 深度核查唯一受控写入者 frontend/js/audio.js
    audio_path = root / "frontend" / "js" / "audio.js"
    if not audio_path.is_file():
        return findings
    rel_audio = audio_path.relative_to(root).as_posix()
    cleaned_audio = _strip_js_comments(audio_path.read_text("utf-8"))

    # 1. audio.js 严禁使用 this.textEl.innerHTML / insertAdjacentHTML（防 XSS）
    if re.search(r"""this\.textEl\s*\.\s*(?:innerHTML|outerHTML|insertAdjacentHTML)""", cleaned_audio):
        findings.append(
            {
                "rule": "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
                "id": f"V13:audio_js_subtitle_innerhtml_forbidden:{rel_audio}",
                "file": rel_audio,
                "detail": f"{rel_audio} 违规对 this.textEl 使用 innerHTML/insertAdjacentHTML，存在字幕 XSS 注入风险",
            }
        )

    # 2. 枚举所有 this.textEl.(textContent|innerText) = 写入点，确保每一处都落在 4 个受控方法内
    all_writes = list(re.finditer(r"""this\.textEl\s*\.\s*(?:textContent|innerText)\s*=""", cleaned_audio))
    if not all_writes:
        findings.append(
            {
                "rule": "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
                "id": f"V13:audio_js_missing_textel_writers:{rel_audio}",
                "file": rel_audio,
                "detail": f"{rel_audio} 未找到任何受控字幕写入方法（SubtitleTrack 契约受损）",
            }
        )
        return findings

    allowed_ranges: list[tuple[str, int, int, str]] = []
    method_patterns = {
        "clearSubtitle": r"\bclearSubtitle\s*\([^)]*\)\s*\{",
        "setAgentSay": r"\bsetAgentSay\s*\([^)]*\)\s*\{",
        "speak": r"\bspeak\s*\(\s*cmd\b[^)]*\)\s*\{",
        "_startCoordinatedDemoPlayback": r"\b_startCoordinatedDemoPlayback\s*\([^)]*\)\s*\{",
    }
    for name, pat in method_patterns.items():
        m = re.search(pat, cleaned_audio)
        if m:
            bstart = cleaned_audio.find("{", m.end() - 1)
            if bstart >= 0:
                body = _extract_brace_block(cleaned_audio, bstart)
                allowed_ranges.append((name, bstart, bstart + len(body), body))

    for wm in all_writes:
        pos = wm.start()
        matched_method = None
        for name, s_idx, e_idx, _ in allowed_ranges:
            if s_idx <= pos < e_idx:
                matched_method = name
                break
        if matched_method is None:
            findings.append(
                {
                    "rule": "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
                    "id": f"V13:audio_js_uncontrolled_textel_write:{rel_audio}:{pos}",
                    "file": rel_audio,
                    "detail": f"{rel_audio} 在非受控方法内直接写入 this.textEl（仅允许 {_AUDIO_JS_ALLOWED_TEXTEL_METHODS}）",
                }
            )

    # 3. speak() 与 _startCoordinatedDemoPlayback() 写入 this.textEl 前必须受 !this.state.agentSayOnly 门控
    by_name = {name: body for name, _, _, body in allowed_ranges}
    speak_body = by_name.get("speak") or ""
    speak_gate_blk = _extract_method_body(speak_body, r"if\s*\(\s*!this\.state\.agentSayOnly\s*\)\s*\{") or ""
    if not re.search(r"""this\.textEl\.textContent\s*=""", speak_gate_blk):
        findings.append(
            {
                "rule": "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
                "id": f"V13:speak_missing_agent_say_only_gate:{rel_audio}",
                "file": rel_audio,
                "detail": f"{rel_audio} speak() 写入 this.textEl.textContent 缺少 !this.state.agentSayOnly 硬门控",
            }
        )
    demo_body = by_name.get("_startCoordinatedDemoPlayback") or ""
    demo_gate_blk = _extract_method_body(
        demo_body,
        r"if\s*\([^)]*!keepSubtitle[^)]*!this\.state\.agentSayOnly[^)]*\)\s*\{",
    ) or ""
    if not re.search(r"""this\.textEl\.textContent\s*=""", demo_gate_blk):
        findings.append(
            {
                "rule": "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE",
                "id": f"V13:demo_missing_agent_say_only_gate:{rel_audio}",
                "file": rel_audio,
                "detail": f"{rel_audio} _startCoordinatedDemoPlayback() 写入 this.textEl.textContent 缺少 !keepSubtitle && !this.state.agentSayOnly 硬门控",
            }
        )
    return findings


def _check_v14_agent_say_only_state_source_and_epoch(root: Path) -> list[dict[str, Any]]:
    """V14：锁定 agentSayOnly 单一真相源、epoch 乱序拦截、source 防污染、replay 与 assistantEcho 零残留。"""
    findings: list[dict[str, Any]] = []
    audio_path = root / "frontend" / "js" / "audio.js"
    if audio_path.is_file():
        rel = audio_path.relative_to(root).as_posix()
        cleaned = _strip_js_comments(audio_path.read_text("utf-8"))

        # 1. setVoiceCallActive 必须同步绑定 agentSayOnly 与 dataset.agentSayOnly，进入态清空非 agent_say 字幕，退出态重置 epoch
        svca_body = _extract_method_body(cleaned, r"\bsetVoiceCallActive\s*\([^)]*\)\s*\{") or ""
        if not (
            re.search(r"this\.state\.agentSayOnly\s*=", svca_body)
            and re.search(r"dataset\.agentSayOnly", svca_body)
            and re.search(r"""this\.state\.source\s*!==\s*["']agent_say["']""", svca_body)
            and re.search(r"this\.clearSubtitle\s*\(", svca_body)
            and re.search(r"this\.state\.agentSayEpoch\s*=\s*null", svca_body)
        ):
            findings.append(
                {
                    "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                    "id": f"V14:set_voice_call_active_contract_broken:{rel}",
                    "file": rel,
                    "detail": f"{rel} setVoiceCallActive() 缺少 agentSayOnly 同步绑定、非 agent_say 清空或退出重置 agentSayEpoch 逻辑",
                }
            )

        # 2. clearSubtitle 必须同步清空 text / source / last，避免通话开启后 replay 重播旧机器提示
        clear_body = _extract_method_body(cleaned, r"\bclearSubtitle\s*\([^)]*\)\s*\{") or ""
        if not (
            re.search(r"""this\.state\.text\s*=\s*["']["']""", clear_body)
            and re.search(r"""this\.state\.source\s*=\s*["']none["']""", clear_body)
            and re.search(r"""this\.state\.last\s*=\s*null""", clear_body)
        ):
            findings.append(
                {
                    "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                    "id": f"V14:clear_subtitle_missing_last_reset:{rel}",
                    "file": rel,
                    "detail": f"{rel} clearSubtitle() 必须同时清空 text、source='none' 与 last=null，防止 replay() 重播旧机器提示",
                }
            )

        # 3. setAgentSay 必须剥离 [say] 前缀、校验 _isOlderEpoch 并置 source = "agent_say"
        say_body = _extract_method_body(cleaned, r"\bsetAgentSay\s*\([^)]*\)\s*\{") or ""
        if not (
            re.search(r"stripSayPrefix\s*\(", say_body)
            and re.search(r"this\._isOlderEpoch\s*\(", say_body)
            and re.search(r"""this\.state\.source\s*=\s*["']agent_say["']""", say_body)
        ):
            findings.append(
                {
                    "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                    "id": f"V14:set_agent_say_contract_broken:{rel}",
                    "file": rel,
                    "detail": f"{rel} setAgentSay() 缺少 stripSayPrefix、_isOlderEpoch 乱序拦截或 source='agent_say' 标记",
                }
            )

        # 4. handleAgentStopPlayback 必须联动 arbiter.setAiSpeaking(false) 并推进 agentSayEpoch
        stop_body = _extract_method_body(cleaned, r"\bhandleAgentStopPlayback\s*\([^)]*\)\s*\{") or ""
        if not (
            re.search(r"this\.arbiter\.setAiSpeaking\s*\(\s*false", stop_body)
            and re.search(r"this\.state\.agentSayEpoch", stop_body)
        ):
            findings.append(
                {
                    "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                    "id": f"V14:handle_stop_playback_contract_broken:{rel}",
                    "file": rel,
                    "detail": f"{rel} handleAgentStopPlayback() 缺少 arbiter.setAiSpeaking(false) 或 agentSayEpoch 推进",
                }
            )

        # 5. _playNarration / _startCoordinatedDemoPlayback / _fallbackTts 不得在 agentSayOnly 下污染 this.state.source
        for mname, mpat in (
            ("_playNarration", r"\b_playNarration\s*\([^)]*\)\s*\{"),
            ("_startCoordinatedDemoPlayback", r"\b_startCoordinatedDemoPlayback\s*\([^)]*\)\s*\{"),
            ("_fallbackTts", r"\b_fallbackTts\s*\([^)]*\)\s*\{"),
        ):
            mbody = _extract_method_body(cleaned, mpat) or ""
            for sm in re.finditer(r"([^\n;]*this\.state\.source\s*=)", mbody):
                stmt = sm.group(1)
                if "!this.state.agentSayOnly" not in stmt:
                    findings.append(
                        {
                            "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                            "id": f"V14:audio_method_pollutes_subtitle_source:{rel}:{mname}",
                            "file": rel,
                            "detail": f"{rel} {mname}() 无条件覆写 this.state.source，会在通话态污染 agent_say 真相源",
                        }
                    )
                    break

        # 6. replay() 在 agentSayOnly 态下禁止重播非 agent_say 字幕
        replay_body = _extract_method_body(cleaned, r"\breplay\s*\([^)]*\)\s*\{") or ""
        if not re.search(r"""this\.state\.agentSayOnly\s*&&\s*this\.state\.source\s*!==\s*["']agent_say["']""", replay_body):
            findings.append(
                {
                    "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                    "id": f"V14:replay_missing_agent_say_only_guard:{rel}",
                    "file": rel,
                    "detail": f"{rel} replay() 缺少通话态禁止重播非 agent_say 旧提示的守卫",
                }
            )

    # 7. assistant-status.js 同步 assistantEcho 必须遵守 agentSayOnly 门控并在进入通话态清空非 agent_say 旧回显
    astat_path = root / "frontend" / "js" / "assistant-status.js"
    if astat_path.is_file():
        rel_a = astat_path.relative_to(root).as_posix()
        cleaned_a = _strip_js_comments(astat_path.read_text("utf-8"))
        sync_body = _extract_method_body(cleaned_a, r"\bsyncFromSources\s*\([^)]*\)\s*\{") or ""
        has_gate = bool(
            re.search(r"""!subtitle\.agentSayOnly\s*\|\|\s*subtitle\.source\s*===\s*["']agent_say["']""", sync_body)
        )
        has_clear = bool(
            re.search(r"""subtitle\.agentSayOnly[\s\S]{0,120}?this\.state\.assistantEcho\s*=\s*["']["']""", sync_body)
        )
        if not (has_gate and has_clear):
            findings.append(
                {
                    "rule": "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT",
                    "id": f"V14:assistant_status_echo_gate_broken:{rel_a}",
                    "file": rel_a,
                    "detail": f"{rel_a} syncFromSources() 缺少 agentSayOnly 回显门控或进入通话态清空旧机器 assistantEcho 逻辑",
                }
            )
    return findings


def _check_v15_incall_local_prompt_forward_to_agent(root: Path) -> list[dict[str, Any]]:
    """V15：锁定通话开启态本地提示禁覆写字幕并转交 Agent，Agent say 必须走 setAgentSay + 透传 onStopPlayback。"""
    findings: list[dict[str, Any]] = []
    app_path = root / "frontend" / "app.js"
    if app_path.is_file():
        rel = app_path.relative_to(root).as_posix()
        cleaned = _strip_js_comments(app_path.read_text("utf-8"))

        # 1. applyCommand 中 cmd.op === "subtitle.speak" 分支在 isVoiceCallSuppressing() 下严禁 silent:true 覆写，必须走 notifyMajorEvent
        sub_branch = _extract_method_body(cleaned, r"""if\s*\(\s*cmd\.op\s*===\s*["']subtitle\.speak["']\s*\)\s*\{""") or ""
        suppress_blk = _extract_method_body(sub_branch, r"if\s*\(\s*isVoiceCallSuppressing\s*\(\s*\)\s*\)\s*\{") or ""
        if not suppress_blk:
            findings.append(
                {
                    "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                    "id": f"V15:missing_incall_subtitle_suppress_branch:{rel}",
                    "file": rel,
                    "detail": f"{rel} applyCommand('subtitle.speak') 缺少 isVoiceCallSuppressing() 通话态拦截分支",
                }
            )
        else:
            if re.search(r"state\.subtitle\.speak\s*\([^;]*silent\s*:\s*true", suppress_blk):
                findings.append(
                    {
                        "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                        "id": f"V15:incall_silent_subtitle_overwrite_regression:{rel}",
                        "file": rel,
                        "detail": f"{rel} 通话开启态违规恢复了 state.subtitle.speak(..., {{ silent: true }}) 静默覆写字幕（#950 回归）",
                    }
                )
            if not (re.search(r"notifyMajorEvent\s*\(", suppress_blk) and re.search(r"\bsuggestedSpeech\b", suppress_blk)):
                findings.append(
                    {
                        "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                        "id": f"V15:incall_missing_notify_major_event_forward:{rel}",
                        "file": rel,
                        "detail": f"{rel} 通话开启态拦截本地 subtitle.speak 后缺少 notifyMajorEvent(suggestedSpeech) 转交 Agent",
                    }
                )

        # 2. showWelcomeCompanion() 必须受 !isVoiceCallSuppressing() 保护
        welcome_body = _extract_method_body(cleaned, r"function\s+showWelcomeCompanion\s*\([^)]*\)\s*\{") or ""
        if not re.search(r"if\s*\(\s*!isVoiceCallSuppressing\s*\(\s*\)\s*\)", welcome_body):
            findings.append(
                {
                    "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                    "id": f"V15:welcome_companion_missing_voice_guard:{rel}",
                    "file": rel,
                    "detail": f"{rel} showWelcomeCompanion() 缺少 !isVoiceCallSuppressing() 守卫，会在通话态覆写静态欢迎语",
                }
            )

        # 3. stage.blind_mode 在通话开启态不得写入本地机器安全文案，仅清禁词
        blind_body = _extract_method_body(cleaned, r"""else\s+if\s*\(\s*name\s*===\s*["']stage\.blind_mode["']\s*\)\s*\{""") or ""
        if not (
            re.search(r"isVoiceCallSuppressing\s*\(\s*\)", blind_body)
            and re.search(r"clearSubtitle\s*\(", blind_body)
        ):
            findings.append(
                {
                    "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                    "id": f"V15:blind_mode_missing_incall_clear_guard:{rel}",
                    "file": rel,
                    "detail": f"{rel} stage.blind_mode 缺少通话态 clearSubtitle 防泄题分流（否则会覆写机器盲听文案）",
                }
            )

        # 4. onAgentSay 与 SupaiSdkBridge onTranscript(role === "assistant") 必须走 setAgentSay 而非 speak()，并接入 handleAgentStopPlayback
        agent_say_cb = _extract_method_body(cleaned, r"\bonAgentSay\s*:\s*\([^)]*\)\s*=>\s*\{") or ""
        if not re.search(r"state\.subtitle\.setAgentSay\s*\(", agent_say_cb) or re.search(r"state\.subtitle\.speak\s*\(", agent_say_cb):
            findings.append(
                {
                    "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                    "id": f"V15:onAgentSay_must_use_set_agent_say:{rel}",
                    "file": rel,
                    "detail": f"{rel} onAgentSay 必须经 state.subtitle.setAgentSay() 写字幕且严禁退回调用 speak()",
                }
            )
        assistant_tr_cb = ""
        for tm in re.finditer(r"\bonTranscript\s*:\s*\([^)]*\)\s*=>\s*\{", cleaned):
            blk = _extract_brace_block(cleaned, tm.end() - 1)
            if re.search(r"""\.role\s*===\s*["']assistant["']""", blk):
                assistant_tr_cb = blk
                break
        if not assistant_tr_cb or not re.search(r"state\.subtitle\.setAgentSay\s*\(", assistant_tr_cb) or re.search(r"state\.subtitle\.speak\s*\(", assistant_tr_cb):
            findings.append(
                {
                    "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                    "id": f"V15:onTranscript_must_use_set_agent_say:{rel}",
                    "file": rel,
                    "detail": f"{rel} SupaiSdkBridge onTranscript(role==='assistant') 必须经 state.subtitle.setAgentSay() 写字幕且严禁退回调用 speak()",
                }
            )
        if cleaned.count("handleAgentStopPlayback") < 2:
            findings.append(
                {
                    "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                    "id": f"V15:app_missing_dual_stop_playback_wiring:{rel}",
                    "file": rel,
                    "detail": f"{rel} 必须同时在 VoiceCallClient 与 SupaiSdkBridge 回调中接线 handleAgentStopPlayback()",
                }
            )

    # 5. supai-sdk-bridge.js 与 voice-call-client.js 必须透传 onStopPlayback
    for rel_sub in ("frontend/js/supai-sdk-bridge.js", "frontend/js/voice-call-client.js"):
        p = root / rel_sub
        if p.is_file():
            c = _strip_js_comments(p.read_text("utf-8"))
            if "onStopPlayback" not in c:
                findings.append(
                    {
                        "rule": "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT",
                        "id": f"V15:missing_on_stop_playback_passthrough:{rel_sub}",
                        "file": rel_sub,
                        "detail": f"{rel_sub} 缺少 onStopPlayback 回调透传，会导致语音打断与字幕切句脱节",
                    }
                )
    return findings


def _check_v16_voice_e2e_isolation_no_bg_ws_race(root: Path) -> list[dict[str, Any]]:
    """V16：禁止在未隔离后台 app.js 的完整首页 "/" 上覆写全局 window.WebSocket 并断言 sent 长度。"""
    findings: list[dict[str, Any]] = []
    fe_tests = root / "frontend_tests"
    if not fe_tests.is_dir():
        return findings

    for pyf in sorted(fe_tests.glob("test_*.py")):
        src = pyf.read_text("utf-8", errors="ignore")
        if "window.WebSocket" not in src or "/js/voice.js" not in src:
            continue
        rel = pyf.relative_to(root).as_posix()
        # 检查每个使用 window.WebSocket 替换且 import /js/voice.js 的测试函数
        fn_blocks = re.split(r"(?=^def\s+test_)", src, flags=re.M)
        for blk in fn_blocks:
            if not blk.startswith("def test_"):
                continue
            if "window.WebSocket" not in blk or "/js/voice.js" not in blk:
                continue
            fn_m = re.match(r"def\s+(test_[A-Za-z0-9_]+)", blk)
            fn_name = fn_m.group(1) if fn_m else "unknown"
            # 检查在首个 window.WebSocket = 覆写之前，最近的 page.goto 是否直接加载了完整首页 "/"
            ws_idx = blk.find("window.WebSocket")
            prefix = blk[:ws_idx]
            gotos = list(re.finditer(r"""page\.goto\s*\(([^)]+)\)""", prefix))
            if not gotos:
                continue
            last_goto_arg = gotos[-1].group(1)
            loads_root_index = bool(re.search(r"""['"][^'"]*/['"]|['"]\/['"]|\}\/['"]""", last_goto_arg))
            uses_isolated_harness = bool(
                re.search(r"harness|__test_|blank|about:blank", last_goto_arg, re.I)
                or re.search(r"page\.route\s*\([^)]*app\.js", prefix)
            )
            if loads_root_index and not uses_isolated_harness:
                findings.append(
                    {
                        "rule": "V16_VOICE_E2E_ISOLATION_NO_BACKGROUND_WS_RACE",
                        "id": f"V16:unisolated_root_page_ws_mock:{rel}:{fn_name}",
                        "file": rel,
                        "detail": (
                            f"{rel}::{fn_name} 在未隔离后台 app.js startAssistantWarmup() 的完整首页 '/' 上覆写全局 "
                            "window.WebSocket 测试 /js/voice.js，会触发后台 state.voice/voiceCall 并发建链竞态（assert 3 == 2）"
                        ),
                    }
                )
    return findings


def _check_v17_v4_docs_and_prompt_contract(root: Path) -> list[dict[str, Any]]:
    """V17：校验四期复盘文档、跨仓规范第十章与 site.json/tonglu.py 字幕单一通道约束齐全。"""
    findings: list[dict[str, Any]] = []

    guide = root / "docs" / "voice-wakeup-cross-repo-guide.md"
    if not guide.is_file():
        findings.append(
            {
                "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                "id": "V17:missing_guide:docs/voice-wakeup-cross-repo-guide.md",
                "file": "docs/voice-wakeup-cross-repo-guide.md",
                "detail": "缺少跨仓规范文档 docs/voice-wakeup-cross-repo-guide.md",
            }
        )
    else:
        text = guide.read_text("utf-8")
        required_tokens = (
            "#950",
            "#953",
            "agentSayOnly",
            "setAgentSay",
            "startAssistantWarmup",
            "assert 3 == 2",
            "check_voice_wakeup_v4_guardrails.py",
            "V13",
            "V17",
        )
        missing = [t for t in required_tokens if t not in text]
        if missing:
            findings.append(
                {
                    "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                    "id": "V17:guide_missing_v4_tokens:docs/voice-wakeup-cross-repo-guide.md",
                    "file": "docs/voice-wakeup-cross-repo-guide.md",
                    "detail": f"docs/voice-wakeup-cross-repo-guide.md 缺少四期复盘关键条目：{', '.join(missing)}",
                }
            )

    for rel in (
        "docs/history/goal-953-subtitle-guardrails-v4/design.md",
        "docs/acceptance/goal-953-subtitle-guardrails-v4.md",
    ):
        if not (root / rel).is_file():
            findings.append(
                {
                    "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                    "id": f"V17:missing_doc:{rel}",
                    "file": rel,
                    "detail": f"缺少目标 #953 配套文档 {rel}",
                }
            )

    # 校验 site.json 与 backend/app/tonglu.py 的字幕单一通道提示词约束
    site_json = root / "site.json"
    if site_json.is_file():
        try:
            sdata = json.loads(site_json.read_text("utf-8"))
            sp = str(((sdata.get("agent") or {}).get("system_prompt")) or "")
            if "subtitle.speak" not in sp or "[say]" not in sp:
                findings.append(
                    {
                        "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                        "id": "V17:site_json_missing_say_subtitle_rule:site.json",
                        "file": "site.json",
                        "detail": "site.json agent.system_prompt 缺少开启通话仅通过 [say] 显示字幕、禁调 subtitle.speak 的约束",
                    }
                )
            elif len(sp) > 4000:
                findings.append(
                    {
                        "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                        "id": "V17:site_json_system_prompt_too_long:site.json",
                        "file": "site.json",
                        "detail": f"site.json agent.system_prompt 长度 {len(sp)} 超过 4000 字符上限",
                    }
                )
        except Exception as exc:
            findings.append(
                {
                    "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                    "id": "V17:site_json_invalid:site.json",
                    "file": "site.json",
                    "detail": f"site.json 解析失败：{exc}",
                }
            )

    tonglu_py = root / "backend" / "app" / "tonglu.py"
    if tonglu_py.is_file():
        t_src = tonglu_py.read_text("utf-8")
        if "subtitle.speak" not in t_src or "[say]" not in t_src:
            findings.append(
                {
                    "rule": "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT",
                    "id": "V17:tonglu_py_missing_say_subtitle_rule:backend/app/tonglu.py",
                    "file": "backend/app/tonglu.py",
                    "detail": "backend/app/tonglu.py 提示词缺少开启通话严格仅用 [say] 写字幕、禁调 subtitle.speak 的约束",
                }
            )
    return findings


RULE_CHECKERS = {
    "V13_SUBTITLE_DOM_SINGLE_WRITER_GATE": _check_v13_subtitle_dom_single_writer_gate,
    "V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT": _check_v14_agent_say_only_state_source_and_epoch,
    "V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT": _check_v15_incall_local_prompt_forward_to_agent,
    "V16_VOICE_E2E_ISOLATION_NO_BACKGROUND_WS_RACE": _check_v16_voice_e2e_isolation_no_bg_ws_race,
    "V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT": _check_v17_v4_docs_and_prompt_contract,
}


def evaluate_v4_guardrails(
    root: Path = REPO_ROOT,
    *,
    rules: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    selected = tuple(rules) if rules else ALL_V4_RULES
    for r in selected:
        if r not in RULE_CHECKERS:
            raise ValueError(f"未知四期守卫规则: {r}")

    blocking: list[dict[str, Any]] = []
    per_rule: dict[str, int] = {}
    for r in selected:
        hits = RULE_CHECKERS[r](root)
        blocking.extend(hits)
        per_rule[r] = len(hits)

    return {
        "ok": len(blocking) == 0,
        "rules_checked": list(selected),
        "blocking_count": len(blocking),
        "per_rule": per_rule,
        "blocking": blocking,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛 · 语音与字幕双通道防复发静态守卫（#953 四期 V13~V17）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--rules", type=str, default="", help="仅执行逗号分隔的规则名")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = parser.parse_args(argv)

    selected: list[str] | None = None
    if args.rules.strip():
        selected = [x.strip() for x in args.rules.split(",") if x.strip()]
        unknown = [x for x in selected if x not in RULE_CHECKERS]
        if unknown:
            print(f"ERROR: 未知四期守卫规则 {unknown}，可选：{list(ALL_V4_RULES)}", file=sys.stderr)
            return 2

    report = evaluate_v4_guardrails(args.root.resolve(), rules=selected)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"[voice-wakeup-guardrails-v4] ok={report['ok']} blocking={report['blocking_count']}")
        for item in report["blocking"]:
            print(f"  [BLOCK] {item['id']} -> {item['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
