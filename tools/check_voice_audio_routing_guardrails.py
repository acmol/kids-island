#!/usr/bin/env python3
"""小小AI启蒙岛语音播报三通道路由契约与拼音发音九期防复发守卫（目标 #1096 · VA1~VA6）。

承接一期 #878 至八期 #1080（V1~V35 + K1~K5），深度复盘近 14 天 `voice_site_wakeup` 域 13 次故障
（#707/#812/#837/#939/#947/#950/#987/#989/#1010/#1043/#1064/#1069/#1094），建立统一声明式三通道音频路由门禁：

  VA1_DECLARATIVE_AUDIO_ROUTING_CONTRACT
      — 校验声明式音频路由契约真相源 `tools/voice_audio_routing_contract.json` 完整且不可退化，
        严格区隔 `user_explicit_click`、`pinyin_phonetic`、`auto_enter_prompt` 三通道策略矩阵与安全不变量。
  VA2_USER_EXPLICIT_CLICK_LOCAL_0MS_GUARD
      — 校验用户主动点击「读题 / 再听一遍题目 / 听示范 / 听发音 / 听读音 / 小喇叭」时：
        (1) `frontend/app.js:handleUserDemoSpeak` 在连麦态严禁一刀切吞音，必须放行 `userInitiated` 0 延迟本地出声；
        (2) `frontend/js/action-sync.js:forwardTemplateSpeechToAgent` 严禁将 `userInitiated` 主动点播反冲为 `template_read_aloud`；
        (3) `frontend/js/action-sync.js:HELP_HINT_BTN_RE` 严禁误捕获 `btn-hear` / 听示范 / 听发音 / 听读音触发 `request_hint` 强唤醒 AI。
  VA3_PINYIN_PHONETIC_NO_AI_TTS_GUARD
      — 校验汉语拼音单音/声韵母严禁裸拉丁字母交由通用 AI TTS 朗读成英文字母：
        (1) `frontend/app.js` / `frontend/js/action-sync.js` 在向 AI 转发播报前必须隔离拼音单音/裸拉丁字母；
        (2) `templates_src/pinyin_magic.src.html` 必须显式标识拼音专用音频/发音通道（而非纯裸文本丢通用 TTS）；
        (3) `courses/pinyin/course-pack.json` 全量 18 课 `speak` 审计，逐课追踪裸拉丁字母且缺专用音频资产的条目（严禁新增/扩张）。
  VA4_AUTO_ENTER_PROMPT_CONTROLLED_COORDINATION
      — 校验系统自动进关读题（`auto_enter_prompt`）保持受控协调防双播：
        (1) `frontend/js/audio-arbiter.js` 保留 `user > ai > local` 仲裁与 `overlapViolations` 追踪；
        (2) `frontend/js/audio.js` 保留 `setVoiceCallActive` 打断、`_armAutoplayRetry` 手势补播与 `stripSayPrefix`；
        (3) `frontend/app.js` 保留连麦态对自动读题的协调门控，同时守住 `action-sync.js` 盲听与家长私密脱敏。
  VA5_ALL_TEMPLATES_EXPLICIT_AUDIO_AUDIT
      — 扫描全站 25 套模板（24 `templates_src/*.src.html` + `templates/stage_count.html`）与 `templates_src/kit.js`：
        (1) `kit.js` 顶栏 `kit-read-aloud`、波波头像、提示栏与 `makeSpeakBtn` 必显式传 `userInitiated: true`（严格零债务）；
        (2) 全部互动模板必注册 `Kit.setReadAloud(`（棘轮追踪存量缺口，严禁新增）；
        (3) 模板内点击播报调用（如 `story_theater` 点击元素）不得遗漏 `userInitiated` 标记（棘轮追踪存量缺口，严禁新增）。
  VA6_SELF_INTEGRITY_CI_AND_DOCS（严格零债务）
      — 校验九期必检文件齐全、`.github/workflows/backend-tests.yml` 已接线、复盘与架构文档核心章节完整、
        新增单测严格 0 处未标注固定等待（对齐 V25）。

运行模式：
- 默认模式（棘轮基线不扩张）：对照 `tools/voice_audio_routing_baseline.json`，精确锁定与并行在跑 `#1094`
  关联的存量债务；严禁任何新增违规或单条债务计数扩张，待 `#1094` 合入清零后自动标 `RETIRED DEBT`。
- `--strict-no-debt` 模式：忽略基线债表，要求 VA1~VA6 全部严格 0 债务。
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
DEFAULT_CONTRACT = Path(__file__).resolve().parent / "voice_audio_routing_contract.json"
DEFAULT_BASELINE = Path(__file__).resolve().parent / "voice_audio_routing_baseline.json"

ALL_RULES: tuple[str, ...] = (
    "VA1_DECLARATIVE_AUDIO_ROUTING_CONTRACT",
    "VA2_USER_EXPLICIT_CLICK_LOCAL_0MS_GUARD",
    "VA3_PINYIN_PHONETIC_NO_AI_TTS_GUARD",
    "VA4_AUTO_ENTER_PROMPT_CONTROLLED_COORDINATION",
    "VA5_ALL_TEMPLATES_EXPLICIT_AUDIO_AUDIT",
    "VA6_SELF_INTEGRITY_CI_AND_DOCS",
)

REQUIRED_FILES: tuple[str, ...] = (
    "tools/voice_audio_routing_contract.json",
    "tools/check_voice_audio_routing_guardrails.py",
    "tools/voice_audio_routing_baseline.json",
    "frontend/app.js",
    "frontend/js/action-sync.js",
    "frontend/js/audio.js",
    "frontend/js/audio-arbiter.js",
    "templates_src/kit.js",
    "templates_src/pinyin_magic.src.html",
    "courses/pinyin/course-pack.json",
    "docs/postmortems/goal-1096-voice-routing-and-pinyin-13-faults-reflection.md",
    "docs/history/goal-1096-voice-audio-routing-guardrails/design.md",
    "docs/acceptance/goal-1096-voice-audio-routing-guardrails.md",
    "docs/voice-wakeup-cross-repo-guide.md",
    "docs/design/voice-audio-wakeup-invariants.md",
    "backend/tests/test_goal1096_voice_audio_routing_guardrails.py",
    ".github/workflows/backend-tests.yml",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)
DEFAULT_BARE_LATIN_PINYIN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:zh|ch|sh|ng|ang|eng|ing|ong|[a-zü]{1,4})(?![A-Za-z0-9_])"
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


def has_bare_latin_pinyin(text: str, pattern: str | None = None) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    rx = re.compile(pattern) if pattern else DEFAULT_BARE_LATIN_PINYIN_RE
    return bool(rx.search(text))


def evaluate_audio_route(contract: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    """按声明式三通道契约求值单次播报事件的合规路由决策（供事件回放与回归测试使用）。

    event 字段：
      - voice_call_active: bool
      - user_initiated: bool
      - template: str (如 "pinyin_magic", "science_lab")
      - lesson_id: str (如 "pinyin-s1-aoe")
      - text: str
      - audio_url: str | None
      - phonetic_safe: bool (是否已使用专用拼音音频资产或纯中文安全发音映射)
      - channel: str | None (可选显式覆盖)
    """
    channels = contract.get("channels") or {}
    call_on = bool(event.get("voice_call_active"))
    user_init = bool(event.get("user_initiated"))
    tpl = str(event.get("template") or "")
    lesson_id = str(event.get("lesson_id") or "")
    text = str(event.get("text") or "")
    audio_url = str(event.get("audio_url") or "").strip()
    phonetic_safe = bool(event.get("phonetic_safe")) or bool(audio_url)

    py_cfg = channels.get("pinyin_phonetic") or {}
    py_pattern = py_cfg.get("bare_latin_pinyin_pattern")
    protected_tpls = set(py_cfg.get("protected_templates") or ["pinyin_magic"])
    is_pinyin = (
        event.get("channel") == "pinyin_phonetic"
        or tpl in protected_tpls
        or lesson_id.startswith("pinyin-")
    )
    bare_latin = has_bare_latin_pinyin(text, py_pattern)

    if is_pinyin and (user_init or bare_latin):
        channel = "pinyin_phonetic"
    elif user_init:
        channel = "user_explicit_click"
    else:
        channel = "auto_enter_prompt"

    if channel == "pinyin_phonetic":
        return {
            "channel": channel,
            "local_play": True,
            "forward_to_agent_read_aloud": False,
            "force_wake_agent_help_hint": False,
            "ai_tts_bare_latin_blocked": True,
            "requires_phonetic_asset": bare_latin,
            "phonetic_compliant": (not bare_latin) or phonetic_safe,
            "silent_state_sync": call_on,
        }

    if channel == "user_explicit_click":
        return {
            "channel": channel,
            "local_play": True,
            "forward_to_agent_read_aloud": False,
            "force_wake_agent_help_hint": False,
            "ai_tts_bare_latin_blocked": False,
            "requires_phonetic_asset": False,
            "phonetic_compliant": True,
            "silent_state_sync": call_on,
        }

    # auto_enter_prompt
    return {
        "channel": channel,
        "local_play": not call_on,
        "forward_to_agent_read_aloud": call_on and not (is_pinyin and bare_latin),
        "force_wake_agent_help_hint": False,
        "ai_tts_bare_latin_blocked": is_pinyin and bare_latin,
        "requires_phonetic_asset": is_pinyin and bare_latin,
        "phonetic_compliant": (not (is_pinyin and bare_latin)) or phonetic_safe,
        "silent_state_sync": call_on,
    }


def check_va1_declarative_contract(root: Path) -> list[Finding]:
    """VA1：校验声明式三通道音频路由契约完整、字段齐全且严禁策略退化。"""
    findings: list[Finding] = []
    rule = "VA1_DECLARATIVE_AUDIO_ROUTING_CONTRACT"
    rel = "tools/voice_audio_routing_contract.json"
    cpath = root / rel
    if not cpath.is_file():
        return [
            Finding(
                rule=rule,
                debt_id="VA1:missing_contract_file",
                path=rel,
                line=1,
                message=f"缺少声明式音频路由契约文件 {rel}",
            )
        ]

    try:
        contract = json.loads(cpath.read_text("utf-8"))
    except Exception as exc:
        return [
            Finding(
                rule=rule,
                debt_id="VA1:contract_invalid_json",
                path=rel,
                line=1,
                message=f"契约 JSON 解析失败: {exc}",
            )
        ]

    channels = contract.get("channels") if isinstance(contract, dict) else None
    if not isinstance(channels, dict):
        return [
            Finding(
                rule=rule,
                debt_id="VA1:contract_missing_channels",
                path=rel,
                line=1,
                message="契约缺少 channels 顶层三通道定义",
            )
        ]

    for ch in ("user_explicit_click", "pinyin_phonetic", "auto_enter_prompt"):
        if not isinstance(channels.get(ch), dict):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"VA1:missing_channel:{ch}",
                    path=rel,
                    line=1,
                    message=f"音频路由契约缺少必需通道 `{ch}`",
                )
            )

    u_ch = channels.get("user_explicit_click") or {}
    u_on = u_ch.get("voice_call_on") or {}
    if u_on.get("local_play") != "required_0ms":
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:user_explicit_click_not_required_0ms",
                path=rel,
                line=1,
                message="user_explicit_click.voice_call_on.local_play 必须为 'required_0ms'，严禁连麦静默吞掉用户主动点播",
            )
        )
    if u_on.get("forward_to_agent_read_aloud") != "forbidden":
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:user_explicit_click_allows_ai_read_aloud",
                path=rel,
                line=1,
                message="user_explicit_click.voice_call_on.forward_to_agent_read_aloud 必须为 'forbidden'",
            )
        )
    if u_on.get("force_wake_agent_help_hint") != "forbidden":
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:user_explicit_click_allows_force_wake_hint",
                path=rel,
                line=1,
                message="user_explicit_click.voice_call_on.force_wake_agent_help_hint 必须为 'forbidden'",
            )
        )

    p_ch = channels.get("pinyin_phonetic") or {}
    p_on = p_ch.get("voice_call_on") or {}
    if p_on.get("forward_bare_latin_to_ai_tts") != "forbidden" or p_on.get("ai_tts_bare_latin_forbidden") is not True:
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:pinyin_phonetic_allows_bare_latin_ai_tts",
                path=rel,
                line=1,
                message="pinyin_phonetic 必须严格禁止将裸拉丁字母交给 AI TTS 朗读（forward_bare_latin_to_ai_tts='forbidden' 且 ai_tts_bare_latin_forbidden=true）",
            )
        )
    if not p_ch.get("bare_latin_pinyin_pattern"):
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:pinyin_missing_bare_latin_pattern",
                path=rel,
                line=1,
                message="pinyin_phonetic 缺少 bare_latin_pinyin_pattern 检测正则",
            )
        )

    a_ch = channels.get("auto_enter_prompt") or {}
    a_on = a_ch.get("voice_call_on") or {}
    if a_on.get("requires_audio_arbiter_single_speaker") is not True:
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:auto_enter_missing_arbiter_single_speaker",
                path=rel,
                line=1,
                message="auto_enter_prompt 必须强制 requires_audio_arbiter_single_speaker=true",
            )
        )
    if a_on.get("must_not_suppress_user_explicit_click") is not True:
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA1:auto_enter_missing_no_suppress_user_click",
                path=rel,
                line=1,
                message="auto_enter_prompt 必须强制 must_not_suppress_user_explicit_click=true",
            )
        )

    sec = contract.get("security_invariants") or {}
    for k in (
        "strip_say_prefix_required",
        "sensitive_token_redaction_required",
        "blind_mode_forbidden_redaction_required",
        "parent_layer_privacy_redaction_required",
    ):
        if sec.get(k) is not True:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"VA1:security_invariant_disabled:{k}",
                    path=rel,
                    line=1,
                    message=f"安全不变量 security_invariants.{k} 必须为 true",
                )
            )

    return findings


def check_va2_user_explicit_click_guard(root: Path) -> list[Finding]:
    """VA2：校验用户主动点播（userInitiated）连麦必 0ms 本地播且不向 AI 反冲代念/强唤醒。"""
    findings: list[Finding] = []
    rule = "VA2_USER_EXPLICIT_CLICK_LOCAL_0MS_GUARD"

    app_path = root / "frontend/app.js"
    if app_path.is_file():
        app_raw = app_path.read_text("utf-8")
        app_code = _strip_js_comments(app_raw)
        m_fn = re.search(r"\bfunction\s+handleUserDemoSpeak\s*\(", app_code)
        if not m_fn:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA2:app_missing_handleUserDemoSpeak",
                    path="frontend/app.js",
                    line=1,
                    message="frontend/app.js 缺少核心音频路由入口 handleUserDemoSpeak()",
                )
            )
        else:
            body = _extract_top_level_js_func(app_code, m_fn.start())
            # 核查是否存在连麦一刀切拦截：if (isVoiceCallSuppressing()) { ... forwardTemplateSpeechToAgent ... return; }
            # 合规写法必须排除 userInitiated（例如 if (isVoiceCallSuppressing() && !userInitiated ...) 或在之前/内部放行 userInitiated 走本地 speakUserDemo）
            m_uncond = re.search(r"if\s*\(\s*isVoiceCallSuppressing\s*\(\s*\)\s*\)\s*\{", body)
            if m_uncond:
                sub = body[m_uncond.start() : m_uncond.start() + 900]
                # 检查条件块内是否显式判断 !userInitiated 或提前放行 userInitiated
                has_user_bypass = bool(
                    re.search(r"if\s*\(\s*(?:!\s*userInitiated|userInitiated\b)", sub)
                    and "speakUserDemo" in sub
                )
                if not has_user_bypass:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id="VA2:handleUserDemoSpeak_suppresses_userInitiated_in_voice_call",
                            path="frontend/app.js",
                            line=_line_no(app_raw, m_fn.start() + m_uncond.start()),
                            message=(
                                "handleUserDemoSpeak() 在 `if (isVoiceCallSuppressing())` 中未豁免 `userInitiated`，"
                                "导致连麦态下用户主动点击「读题/听示范/听发音/听读音」本地 0 声音并反冲 AI（#1094 根因）"
                            ),
                        )
                    )

        # 目标 #1108：校验首页 onCompanionTap（「点一点波波」）在连麦态下必须直接触发本地主动发声，禁止仅发 sendChildSpeak 被 applyCommand 静默吞掉
        m_tap = re.search(r"\bonCompanionTap\s*:\s*\(\s*\)\s*=>\s*\{", app_code)
        if m_tap:
            tap_body = _extract_top_level_js_func(app_code, m_tap.start())
            has_local_speak = (
                "speakUserDemo" in tap_body
                and bool(re.search(r"userInitiated\s*:\s*true", tap_body))
            )
            if not has_local_speak:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="VA2:companion_tap_silent_in_voice_call",
                        path="frontend/app.js",
                        line=_line_no(app_raw, m_tap.start()),
                        message=(
                            "onCompanionTap() 缺少连麦态本地主动发声（speakUserDemo(..., { userInitiated: true })），"
                            "导致首页点击「点一点波波」被 applyCommand 静默拦截变成哑巴（#1108 根因）"
                        ),
                    )
                )

    sync_path = root / "frontend/js/action-sync.js"
    if sync_path.is_file():
        sync_raw = sync_path.read_text("utf-8")
        sync_code = _strip_js_comments(sync_raw)
        # 1) forwardTemplateSpeechToAgent 不应把 userInitiated 主动点播当作 template_read_aloud 强推给 AI 代念
        m_fwd = re.search(r"\bexport\s+function\s+forwardTemplateSpeechToAgent\s*\(", sync_code)
        if not m_fwd:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA2:action_sync_missing_forwardTemplateSpeechToAgent",
                    path="frontend/js/action-sync.js",
                    line=1,
                    message="frontend/js/action-sync.js 缺少 forwardTemplateSpeechToAgent()",
                )
            )
        else:
            fwd_body = _extract_top_level_js_func(sync_code, m_fwd.start())
            rejects_user_click = bool(
                re.search(r"if\s*\(\s*userInitiated\b[^)]*\)\s*return\s+false", fwd_body)
            )
            promotes_user_click_to_read_aloud = bool(
                re.search(r"const\s+isPrompt\s*=\s*!!\s*\(\s*essentialPrompt\s*\|\|\s*userInitiated\s*\)", fwd_body)
            )
            if promotes_user_click_to_read_aloud and not rejects_user_click:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="VA2:forwardTemplateSpeechToAgent_routes_userInitiated_to_ai",
                        path="frontend/js/action-sync.js",
                        line=_line_no(sync_raw, m_fwd.start()),
                        message=(
                            "forwardTemplateSpeechToAgent() 将 `userInitiated` 归入 `isPrompt` 并发送 `template_read_aloud` 给 AI 代念，"
                            "违背 user_explicit_click 禁止反冲 AI 契约（#1094 根因）"
                        ),
                    )
                )

        # 2) HELP_HINT_BTN_RE 严禁用宽泛 btn-.*hear 误捕获 btn-hear（听示范/听读音）
        m_re = re.search(r"const\s+HELP_HINT_BTN_RE\s*=\s*/([^/]+)/", sync_code)
        if m_re:
            pattern_str = m_re.group(1)
            try:
                py_re = re.compile(pattern_str, re.I)
                misclassified = [
                    tok for tok in ("btn-hear", "btn-card-speak", "kit-read-aloud", "听示范", "听发音", "听读音", "再听一遍题目")
                    if py_re.search(tok)
                ]
            except re.error:
                misclassified = ["btn-hear"] if "btn-.*hear" in pattern_str else []
            if misclassified:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="VA2:help_hint_regex_captures_explicit_audio_buttons",
                        path="frontend/js/action-sync.js",
                        line=_line_no(sync_raw, m_re.start()),
                        message=(
                            f"HELP_HINT_BTN_RE (/{pattern_str}/) 误捕获显式播音按钮 {misclassified}，"
                            "会将「听示范/听读音」误作 request_hint 强唤醒 AI（wakeAgent:true）并引发打断（Task #3194 实锤）"
                        ),
                        details={"misclassified": misclassified, "pattern": pattern_str},
                    )
                )

    return findings


def check_va3_pinyin_phonetic_guard(root: Path, contract: dict[str, Any]) -> list[Finding]:
    """VA3：校验拼音单音/声韵母严禁裸拉丁字母交由 AI TTS 念成英文，扫描路由层、模板层与拼音大纲。"""
    findings: list[Finding] = []
    rule = "VA3_PINYIN_PHONETIC_NO_AI_TTS_GUARD"
    py_cfg = (contract.get("channels") or {}).get("pinyin_phonetic") or {}
    bare_pat = py_cfg.get("bare_latin_pinyin_pattern")

    # 1) 路由层（app.js / action-sync.js）必须存在拼音专用保护门控（不将拼音单音裸推 AI TTS）
    app_raw = (root / "frontend/app.js").read_text("utf-8") if (root / "frontend/app.js").is_file() else ""
    sync_raw = (root / "frontend/js/action-sync.js").read_text("utf-8") if (root / "frontend/js/action-sync.js").is_file() else ""
    routing_guard_tokens = (
        "pinyin_phonetic",
        "pinyin_magic",
        "isPinyin",
        "phoneticOnly",
        "forceLocal",
        "localOnly",
        "noAiTts",
        "audioUrl",
        "audio_url",
    )
    app_demo_fn = ""
    m_fn = re.search(r"\bfunction\s+handleUserDemoSpeak\s*\(", _strip_js_comments(app_raw))
    if m_fn:
        app_demo_fn = _extract_top_level_js_func(_strip_js_comments(app_raw), m_fn.start())
    m_fwd = re.search(r"\bexport\s+function\s+forwardTemplateSpeechToAgent\s*\(", _strip_js_comments(sync_raw))
    fwd_fn = _extract_top_level_js_func(_strip_js_comments(sync_raw), m_fwd.start()) if m_fwd else ""

    if not any(tok in app_demo_fn or tok in fwd_fn for tok in routing_guard_tokens):
        findings.append(
            Finding(
                rule=rule,
                debt_id="VA3:routing_missing_pinyin_phonetic_isolation",
                path="frontend/app.js",
                line=_line_no(app_raw, m_fn.start()) if m_fn else 1,
                message=(
                    "handleUserDemoSpeak() 与 forwardTemplateSpeechToAgent() 均无拼音专用发音隔离门控"
                    "（如 pinyin_phonetic / forceLocal / localOnly / audioUrl），连麦时会将拼音裸字母直推 AI TTS（#1094 根因）"
                ),
            )
        )

    # 2) 模板层（templates_src/pinyin_magic.src.html）必须声明拼音专用发音资产或通道（不能仅传裸文本走默认 TTS）
    py_tpl_path = root / "templates_src/pinyin_magic.src.html"
    if py_tpl_path.is_file():
        py_tpl = py_tpl_path.read_text("utf-8")
        tpl_phonetic_markers = (
            "pinyin_phonetic",
            "audio_url",
            "audioUrl",
            "phonetic",
            "forceLocal",
            "localOnly",
            "playPinyin",
            "sanitizePinyin",
            "/media/pinyin/",
            "/api/pinyin/audio",
        )
        if not any(m in py_tpl for m in tpl_phonetic_markers):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA3:pinyin_magic_missing_phonetic_audio_channel",
                    path="templates_src/pinyin_magic.src.html",
                    line=1,
                    message=(
                        "templates_src/pinyin_magic.src.html 未声明专用拼音音频资产/通道标记"
                        "（audio_url / audioUrl / phonetic / forceLocal / playPinyin），会直接将裸拉丁字母送通用 TTS 念成英文"
                    ),
                )
            )

    # 3) 大纲/课程包层（courses/pinyin/course-pack.json）全量 18 课逐课扫描裸拉丁字母 speak
    pack_path = root / "courses/pinyin/course-pack.json"
    if pack_path.is_file():
        try:
            pack = json.loads(pack_path.read_text("utf-8"))
        except Exception as exc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA3:pinyin_pack_invalid_json",
                    path="courses/pinyin/course-pack.json",
                    line=1,
                    message=f"courses/pinyin/course-pack.json JSON 解析失败: {exc}",
                )
            )
            pack = {}

        lesson_counts: dict[str, int] = {}
        lesson_samples: dict[str, list[str]] = {}

        def _scan_lesson(lid: str, obj: Any) -> None:
            if isinstance(obj, dict):
                has_asset = bool(
                    obj.get("audio_url")
                    or obj.get("audioUrl")
                    or obj.get("phonetic_audio")
                    or obj.get("tts_safe_speak")
                )
                for k, v in obj.items():
                    if k == "speak" and isinstance(v, str) and v.strip():
                        if has_bare_latin_pinyin(v, bare_pat) and not has_asset:
                            lesson_counts[lid] = lesson_counts.get(lid, 0) + 1
                            s_list = lesson_samples.setdefault(lid, [])
                            if len(s_list) < 2:
                                s_list.append(v[:48])
                    else:
                        _scan_lesson(lid, v)
            elif isinstance(obj, list):
                for item in obj:
                    _scan_lesson(lid, item)

        for week in pack.get("weeks") or []:
            for lesson in week.get("lessons") or []:
                lid = str(lesson.get("id") or "unknown")
                _scan_lesson(lid, lesson)

        for lid in sorted(lesson_counts):
            cnt = lesson_counts[lid]
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"VA3:pinyin_bare_latin_speak_without_asset:{lid}",
                    path="courses/pinyin/course-pack.json",
                    line=1,
                    count=cnt,
                    message=(
                        f"拼音课 `{lid}` 存在 {cnt} 条含裸拉丁字母且缺少专用音频资产/安全映射的 speak 字段"
                        f"（示例: {lesson_samples.get(lid, [])}），通用 TTS/AI 易读成英文字母"
                    ),
                    details={"lesson_id": lid, "count": cnt, "samples": lesson_samples.get(lid, [])},
                )
            )

    return findings


def check_va4_auto_enter_coordination_and_security(root: Path) -> list[Finding]:
    """VA4：校验自动进关读题受控防双播、AudioArbiter 优先级、打断/手势补播与脱敏安全边界。"""
    findings: list[Finding] = []
    rule = "VA4_AUTO_ENTER_PROMPT_CONTROLLED_COORDINATION"

    arb_path = root / "frontend/js/audio-arbiter.js"
    if arb_path.is_file():
        arb = arb_path.read_text("utf-8")
        for tok, did, msg in (
            ("overlapViolations", "VA4:arbiter_missing_overlap_audit", "AudioArbiter 缺少 overlapViolations 零叠音审计"),
            ("SENSITIVE_RE", "VA4:arbiter_missing_sensitive_redaction", "AudioArbiter 缺少 SENSITIVE_RE 凭据脱敏正则"),
            ("if (this.userSpeaking)", "VA4:arbiter_missing_user_priority", "AudioArbiter 缺少 userSpeaking 最高优先级门控"),
            ("if (this.aiSpeaking)", "VA4:arbiter_missing_ai_priority", "AudioArbiter 缺少 aiSpeaking 次高优先级门控"),
        ):
            if tok not in arb:
                findings.append(Finding(rule=rule, debt_id=did, path="frontend/js/audio-arbiter.js", line=1, message=msg))

    aud_path = root / "frontend/js/audio.js"
    if aud_path.is_file():
        aud = aud_path.read_text("utf-8")
        for tok, did, msg in (
            ("export function stripSayPrefix", "VA4:audio_missing_strip_say_prefix", "audio.js 缺少 stripSayPrefix 协议标签清洗"),
            ("_armAutoplayRetry", "VA4:audio_missing_autoplay_retry", "audio.js 缺少 _armAutoplayRetry 浏览器手势解锁补播"),
            ("interruptLocalSpeech(\"voice_call_enter\")", "VA4:audio_missing_voice_call_enter_interrupt", "setVoiceCallActive(true) 缺少进入连麦毫秒级打断旧播报"),
        ):
            if tok not in aud:
                findings.append(Finding(rule=rule, debt_id=did, path="frontend/js/audio.js", line=1, message=msg))

    app_path = root / "frontend/app.js"
    if app_path.is_file():
        app = _strip_js_comments(app_path.read_text("utf-8"))
        m_fn = re.search(r"\bfunction\s+handleUserDemoSpeak\s*\(", app)
        if m_fn:
            body = _extract_top_level_js_func(app, m_fn.start())
            if "isVoiceCallSuppressing()" not in body:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="VA4:handleUserDemoSpeak_missing_voice_call_coordination",
                        path="frontend/app.js",
                        line=_line_no(app, m_fn.start()),
                        message="handleUserDemoSpeak() 丢失连麦态 isVoiceCallSuppressing() 自动读题防双播协调分支（防回到 #707 双声打架）",
                    )
                )
            # 目标 #1134：常规关严禁走方案 A 转大模型，仅开放式 AI 创意剧场白名单可转发
            if "AI_HOSTED_INTRO_TEMPLATES" not in body or "isAiHostedIntro" not in body:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="VA4:handleUserDemoSpeak_missing_ai_hosted_intro_allowlist",
                        path="frontend/app.js",
                        line=_line_no(app, m_fn.start()),
                        message="handleUserDemoSpeak() 缺少开放 AI 剧场白名单(AI_HOSTED_INTRO_TEMPLATES)，会导致常规关自动读题回退到旧方案 A 绕大模型（#1134 红线）",
                    )
                )
        # 目标 #1134：严禁恢复 165ms 裸 RMS 音量硬杀本地播报（防止儿童跟读/环境声误杀 Layer 1 读题）
        if "local_mic_barge_in" in app or re.search(r"rms\s*>=\s*0\.075", app):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA4:raw_rms_barge_in_forbidden",
                    path="frontend/app.js",
                    line=1,
                    message="frontend/app.js 严禁使用 165ms 裸 RMS(rms >= 0.075 / local_mic_barge_in) 一刀切硬杀本地读题（#1134 红线）",
                )
            )

    sdk_path = root / "frontend/js/supai-sdk-bridge.js"
    if sdk_path.is_file():
        sdk_src = _strip_js_comments(sdk_path.read_text("utf-8"))
        if "reportLocalSpeech" not in sdk_src or "protectTerms" not in sdk_src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA4:sdk_bridge_missing_reportLocalSpeech",
                    path="frontend/js/supai-sdk-bridge.js",
                    line=1,
                    message="SupaiSdkBridge 缺少与平台 #1135 对齐的 reportLocalSpeech({ speaking, text, protectTerms }) 特性检测上报",
                )
            )

    sync_path = root / "frontend/js/action-sync.js"
    if sync_path.is_file():
        sync = sync_path.read_text("utf-8")
        for tok, did, msg in (
            ("parent_private", "VA4:action_sync_missing_parent_privacy", "action-sync.js 缺少家长私密层 parent_private 脱敏保护"),
            ("blindForbidden", "VA4:action_sync_missing_blind_redaction", "action-sync.js 缺少盲听 blindForbidden 泄题词脱敏保护"),
        ):
            if tok not in sync:
                findings.append(Finding(rule=rule, debt_id=did, path="frontend/js/action-sync.js", line=1, message=msg))

    return findings


def check_va5_all_templates_explicit_audio_audit(root: Path, contract: dict[str, Any]) -> list[Finding]:
    """VA5：扫描全站模板（kit.js + 24 src 模板 + stage_count.html），校验主动点播 userInitiated 与 setReadAloud。"""
    findings: list[Finding] = []
    rule = "VA5_ALL_TEMPLATES_EXPLICIT_AUDIO_AUDIT"

    # 1) templates_src/kit.js 核心点播基元必须显式标 userInitiated: true（严格零债务）
    kit_path = root / "templates_src/kit.js"
    if kit_path.is_file():
        kit_raw = kit_path.read_text("utf-8")
        for tok, did, msg in (
            ('window.StageBridge.onAct("read_aloud", { userInitiated: true })', "VA5:kit_read_aloud_btn_missing_user_initiated", "kit.js 顶栏「读题」/波波点击触发 read_aloud 必须显式传 userInitiated: true"),
            ("Kit.makeSpeakBtn", "VA5:kit_missing_makeSpeakBtn", "kit.js 缺少防误触点读小喇叭工厂 Kit.makeSpeakBtn"),
            ("userInitiated: true", "VA5:kit_missing_userInitiated_flag", "kit.js 缺少 userInitiated: true 主动点播标识"),
            ('Kit.emit("stage.demo_speak"', "VA5:kit_missing_stage_demo_speak", "kit.js 缺少托管态 stage.demo_speak 委托"),
        ):
            if tok not in kit_raw:
                findings.append(Finding(rule=rule, debt_id=did, path="templates_src/kit.js", line=1, message=msg))

        # 专项核查 Kit.makeSpeakBtn 内部必须传 userInitiated: true
        m_msb = re.search(r"Kit\.makeSpeakBtn\s*=\s*function", kit_raw)
        if m_msb:
            seg = kit_raw[m_msb.start() : m_msb.start() + 1200]
            if "userInitiated: true" not in seg:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="VA5:kit_makeSpeakBtn_missing_userInitiated",
                        path="templates_src/kit.js",
                        line=_line_no(kit_raw, m_msb.start()),
                        message="Kit.makeSpeakBtn 点击回调调用 Kit.speak 时必须显式传 userInitiated: true",
                    )
                )

    # 2) 全量 templates_src/*.src.html 扫描
    tpl_dir = root / "templates_src"
    expected_tpls = set(contract.get("required_templates") or [])
    actual_files = sorted(tpl_dir.glob("*.src.html")) if tpl_dir.is_dir() else []
    actual_names = {p.name[:-len(".src.html")] for p in actual_files}

    for miss in sorted(expected_tpls - actual_names):
        findings.append(
            Finding(
                rule=rule,
                debt_id=f"VA5:missing_required_template:{miss}",
                path=f"templates_src/{miss}.src.html",
                line=1,
                message=f"契约登记的模板 templates_src/{miss}.src.html 不存在",
            )
        )

    for p in actual_files:
        name = p.name[:-len(".src.html")]
        rel = p.relative_to(root).as_posix()
        raw = p.read_text("utf-8")
        # 2a) 每个互动模板都应调用 Kit.setReadAloud 注册统一重读入口
        if "Kit.setReadAloud(" not in raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"VA5:template_missing_setReadAloud:{name}",
                    path=rel,
                    line=1,
                    message=f"模板 {rel} 未注册 Kit.setReadAloud(...)，用户点击顶栏「🔊 读题」或波波将退化到弱兜底",
                )
            )
        # 2b) 每个模板中点击/显式点播应至少存在 userInitiated 标记（排除纯单向 Kit.setReadAloud 透传 opts 的情况）
        has_explicit_ui = bool(re.search(r"userInitiated\s*:", raw))
        # 检测是否把单参数 Kit.speak(x) 直接用在交互点击处理器中（无 userInitiated: true）
        bare_click_speaks = re.findall(r"Kit\.sfx\.\w+\([^)]*\)\s*;\s*Kit\.speak\([^,)]+\)\s*;", raw)
        if bare_click_speaks and not has_explicit_ui:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"VA5:template_click_speak_missing_userInitiated:{name}",
                    path=rel,
                    line=1,
                    count=len(bare_click_speaks),
                    message=(
                        f"模板 {rel} 存在 {len(bare_click_speaks)} 处点击音效后直接单参调 Kit.speak(text) "
                        "且全文无 userInitiated 显式标记，连麦态下会被误判为自动播报吞音"
                    ),
                )
            )

    # 3) 独立底座模板 templates/stage_count.html 核查
    sc = root / "templates/stage_count.html"
    if sc.is_file():
        sc_raw = sc.read_text("utf-8")
        if "userInitiated" not in sc_raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA5:stage_count_missing_userInitiated",
                    path="templates/stage_count.html",
                    line=1,
                    message="templates/stage_count.html 缺少 userInitiated 主动点播标识",
                )
            )

    return findings


def check_va6_self_integrity_ci_and_docs(root: Path) -> list[Finding]:
    """VA6：九期守卫自完备、CI 接线、复盘/契约文档完整与新增测试零固定等待（严格零债务）。"""
    findings: list[Finding] = []
    rule = "VA6_SELF_INTEGRITY_CI_AND_DOCS"

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"VA6:missing_required_file:{rel}",
                    path=rel,
                    line=1,
                    message=f"缺少九期必检文件 {rel}（严禁静默跳过）",
                )
            )

    ci_path = root / ".github/workflows/backend-tests.yml"
    if ci_path.is_file():
        ci_raw = ci_path.read_text("utf-8")
        if "tools/check_voice_audio_routing_guardrails.py" not in ci_raw:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="VA6:ci_missing_va_guardrail_step",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 未接入 tools/check_voice_audio_routing_guardrails.py 门禁",
                )
            )

    pm_path = root / "docs/postmortems/goal-1096-voice-routing-and-pinyin-13-faults-reflection.md"
    if pm_path.is_file():
        pm_raw = pm_path.read_text("utf-8")
        for token in (
            "#987",
            "#989",
            "#1010",
            "#1043",
            "#1064",
            "#1069",
            "#1094",
            "9cbf981",
            "86f996c",
            "Task #3194",
            "user_explicit_click",
            "pinyin_phonetic",
            "auto_enter_prompt",
            "VA1",
            "VA6",
        ):
            if token not in pm_raw:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"VA6:postmortem_missing_token:{token}",
                        path="docs/postmortems/goal-1096-voice-routing-and-pinyin-13-faults-reflection.md",
                        line=1,
                        message=f"深度复盘文档缺少关键编号/时间线/日志或契约条款 `{token}`",
                    )
                )

    for doc_rel, tokens in (
        ("docs/voice-wakeup-cross-repo-guide.md", ("#1096", "#1094", "user_explicit_click", "pinyin_phonetic", "VA1~VA6")),
        ("docs/design/voice-audio-wakeup-invariants.md", ("#1096", "user_explicit_click", "pinyin_phonetic", "auto_enter_prompt", "check_voice_audio_routing_guardrails.py")),
    ):
        dp = root / doc_rel
        if dp.is_file():
            raw = dp.read_text("utf-8")
            for tok in tokens:
                if tok not in raw:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"VA6:doc_missing_token:{doc_rel}:{tok}",
                            path=doc_rel,
                            line=1,
                            message=f"仓库规范文档 {doc_rel} 缺少九期契约要点 `{tok}`",
                        )
                    )

    # 校验新增单测零未标注固定等待（对齐 V25）
    test_path = root / "backend/tests/test_goal1096_voice_audio_routing_guardrails.py"
    if test_path.is_file():
        t_raw = test_path.read_text("utf-8")
        t_tree = ast.parse(t_raw, filename=test_path.name)
        lines = t_raw.splitlines()
        for node in ast.walk(t_tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("wait_for_timeout", "sleep"):
                    line_txt = lines[node.lineno - 1] if 0 < node.lineno <= len(lines) else ""
                    if "# negative-window:" not in line_txt and "# mock-delay:" not in line_txt:
                        findings.append(
                            Finding(
                                rule=rule,
                                debt_id=f"VA6:test_unannotated_fixed_wait:L{node.lineno}",
                                path="backend/tests/test_goal1096_voice_audio_routing_guardrails.py",
                                line=node.lineno,
                                message=f"新增测试第 {node.lineno} 行存在未标注固定等待 `{node.func.attr}`",
                            )
                        )

    return findings


def run_all_checks(root: Path = REPO_ROOT, contract_path: Path | None = None) -> list[Finding]:
    cpath = contract_path or (root / "tools/voice_audio_routing_contract.json")
    contract = load_contract(cpath)
    findings: list[Finding] = []
    findings.extend(check_va1_declarative_contract(root))
    findings.extend(check_va2_user_explicit_click_guard(root))
    findings.extend(check_va3_pinyin_phonetic_guard(root, contract))
    findings.extend(check_va4_auto_enter_coordination_and_security(root))
    findings.extend(check_va5_all_templates_explicit_audio_audit(root, contract))
    findings.extend(check_va6_self_integrity_ci_and_docs(root))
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
        if f.rule in ("VA1_DECLARATIVE_AUDIO_ROUTING_CONTRACT", "VA6_SELF_INTEGRITY_CI_AND_DOCS"):
            blocking.append(f)
            continue
        entry = baseline.get(f.debt_id)
        if isinstance(entry, dict) and int(f.count) <= int(entry.get("max_count", 0)):
            tracked_debt.append(f)
        else:
            blocking.append(f)

    retired_debt = sorted(k for k in baseline if k not in seen_ids)

    by_rule: dict[str, dict[str, int]] = {r: {"blocking": 0, "tracked_debt": 0} for r in ALL_RULES}
    for f in blocking:
        by_rule.setdefault(f.rule, {"blocking": 0, "tracked_debt": 0})["blocking"] += 1
    for f in tracked_debt:
        by_rule.setdefault(f.rule, {"blocking": 0, "tracked_debt": 0})["tracked_debt"] += 1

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
    ap = argparse.ArgumentParser(description="目标 #1096 语音播报三通道路由契约与拼音发音防复发门禁（VA1~VA6）")
    ap.add_argument("--root", default=str(REPO_ROOT), help="仓库根目录")
    ap.add_argument("--baseline", default="", help="棘轮基线 JSON 路径（默认 <root>/tools/voice_audio_routing_baseline.json）")
    ap.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线）")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    baseline_path = Path(args.baseline).resolve() if args.baseline else (root / "tools/voice_audio_routing_baseline.json")
    findings = run_all_checks(root)
    report = evaluate_findings(findings, baseline_path=baseline_path, strict_no_debt=args.strict_no_debt)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"[voice-audio-routing-guardrails] {status} | mode={report['mode']} "
            f"| blocking={report['blocking_count']} | tracked_debt={report['tracked_debt_count']} "
            f"| retired_debt={report['retired_debt_count']}"
        )
        for r in ALL_RULES:
            st = report["by_rule"][r]
            print(f"  - {r}: blocking={st['blocking']}, tracked_debt={st['tracked_debt']}")
        if report["blocking"]:
            print("BLOCKING FINDINGS:")
            for f in report["blocking"]:
                print(f"  * [{f['rule']}] {f['debt_id']} ({f['path']}:{f['line']}, count={f['count']}): {f['message']}")
        if report["retired_debt"]:
            print("RETIRED DEBT (可从基线清理):")
            for d in report["retired_debt"]:
                print(f"  - {d}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
