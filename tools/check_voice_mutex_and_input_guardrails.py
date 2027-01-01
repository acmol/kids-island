#!/usr/bin/env python3
"""目标 #1173 十二期不可绕过防复发门禁（VM1~VM6 · 严格零债务）：

针对近 14 天 voice_site_wakeup 17 次重复故障（特别是 #1143 之后新增 #1144 听数字误触发、
#1146 双声打架与“严禁调慢语速”红线，以及本轮全仓盘点挖出的 V32 别名逃逸、science_lab 闲聊跳步
与 Kit.VoiceCall.on 指数级监听器泄漏），建立全仓不可绕过的声明式自动化守卫：

- VM1: 声明式契约完整性与全仓 30 模板 100% 穷举登记（新增未分类模板直接 FAIL）
- VM2: 全仓禁止绕过 AudioArbiter 裸调 speechSynthesis/SpeechSynthesisUtterance/new Audio/<audio>
       （彻底封死局部变量别名 `var s = window.speechSynthesis; s.speak(u)` 绕过）+ 单音频焦点互斥接线完整性
- VM3: 全仓 30 模板语音输入防误触契约（禁裸 SpeechRecognition、非语音题型禁被动改写/推进、
       Kit.VoiceCall.on 防重复叠加 + 精确整句指令 + 算式拒识 + 双层 isFinal=false 拦截）
- VM4: 全仓语速防调慢硬红线守卫（严禁调慢 audio.js / kit.js / stage_count / 模板动态 rate / 后端 speed_ratio）
- VM5: 安全与策略底线守卫（关麦 409 + correction_hint、家长私密防护、三处 system_prompt 一致、禁碰 test.simishu.ai）
- VM6: 工程自完备（CI 门禁接线、十一期 --strict-no-debt、复盘/设计/验收文档、新增 E2E 零未标注固定等待）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_REL = "tools/voice_mutex_input_contract.json"

REQUIRED_FILES = (
    "tools/voice_mutex_input_contract.json",
    "tools/check_voice_mutex_and_input_guardrails.py",
    "tools/check_voice_state_sync_nav_guardrails.py",
    "tools/voice_state_sync_nav_baseline.json",
    "backend/tests/test_goal1173_voice_mutex_input_guardrails.py",
    "frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py",
    "docs/postmortems/goal-1173-voice-mutex-and-input-guardrails-reflection.md",
    "docs/acceptance/goal-1173-voice-mutex-input-guardrails.md",
    "docs/design/voice-audio-wakeup-invariants.md",
    ".github/workflows/backend-tests.yml",
)


@dataclass
class Finding:
    rule: str
    code: str
    path: str
    line: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "code": self.code,
            "path": self.path,
            "line": self.line,
            "message": self.message,
        }


def _line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, max(0, pos)) + 1


def _strip_js_comments(src: str) -> str:
    """保留换行与字符串字面量，仅将 JS 单行与块级注释替换为空格，避免行号偏移或误剥离字符串。"""
    out: list[str] = []
    i = 0
    n = len(src)
    in_str: str | None = None
    while i < n:
        ch = src[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if src[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_html_comments(src: str) -> str:
    return re.sub(r"<!--[\s\S]*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), src)


def _extract_js_block(src: str, anchor_pattern: str, max_len: int = 10000) -> tuple[str, int] | None:
    m = re.search(anchor_pattern, src)
    if not m:
        return None
    brace_start = src.find("{", m.end() - 1)
    if brace_start < 0:
        return None
    depth = 0
    i = brace_start
    end = min(len(src), brace_start + max_len)
    in_str: str | None = None
    while i < end:
        ch = src[i]
        if in_str:
            if ch == "\\" and i + 1 < end:
                i += 2
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', "`"):
                in_str = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return src[m.start() : i + 1], _line_no(src, m.start())
        i += 1
    return None


def _extract_voicecall_transcript_blocks(src: str) -> list[tuple[str, str, int]]:
    """提取所有 Kit.VoiceCall.on('transcript', ...) 完整调用文本（含第三个 opts 参数）及回调体。"""
    results: list[tuple[str, str, int]] = []
    for m in re.finditer(r'Kit\.VoiceCall\.on\s*\(\s*["\']transcript["\']\s*,', src):
        paren_start = src.find("(", m.start())
        if paren_start < 0:
            continue
        depth = 0
        i = paren_start
        end = min(len(src), paren_start + 8000)
        in_str: str | None = None
        while i < end:
            ch = src[i]
            if in_str:
                if ch == "\\" and i + 1 < end:
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
            else:
                if ch in ("'", '"', "`"):
                    in_str = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        full_call = src[m.start() : i + 1]
                        results.append((full_call, src[m.end() : i], _line_no(src, m.start())))
                        break
            i += 1
    return results


def _discover_all_templates(root: Path) -> dict[str, Path]:
    """发现全仓所有模板：templates_src/*.src.html 优先，补充未纳入 templates_src/ 的直出 templates/*.html。"""
    mapping: dict[str, Path] = {}
    src_dir = root / "templates_src"
    if src_dir.is_dir():
        for fp in sorted(src_dir.glob("*.src.html")):
            name = fp.name[:-len(".src.html")]
            mapping[name] = fp
    tpl_dir = root / "templates"
    if tpl_dir.is_dir():
        for fp in sorted(tpl_dir.glob("*.html")):
            name = fp.stem
            if name not in mapping:
                mapping[name] = fp
    return mapping


def _load_contract(root: Path) -> tuple[dict[str, Any] | None, list[Finding]]:
    findings: list[Finding] = []
    cp = root / CONTRACT_REL
    if not cp.is_file():
        findings.append(Finding("VM1_DECLARATIVE_CONTRACT_AND_30_TEMPLATE_EXHAUSTIVENESS", "VM1:missing_contract", CONTRACT_REL, 1, "缺少十二期声明式契约文件"))
        return None, findings
    try:
        data = json.loads(cp.read_text(encoding="utf-8"))
    except Exception as exc:
        findings.append(Finding("VM1_DECLARATIVE_CONTRACT_AND_30_TEMPLATE_EXHAUSTIVENESS", "VM1:invalid_contract_json", CONTRACT_REL, 1, f"契约 JSON 解析失败: {exc}"))
        return None, findings
    return data, findings


def check_vm1_contract_and_exhaustiveness(root: Path, contract: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    rule = "VM1_DECLARATIVE_CONTRACT_AND_30_TEMPLATE_EXHAUSTIVENESS"

    rates = contract.get("speech_rate_floor_contract") or {}
    checks = [
        ("audio_js_min_zh_rate", 0.92),
        ("audio_js_min_en_rate", 0.86),
        ("kit_js_min_zh_rate", 0.88),
        ("kit_js_min_en_rate", 0.88),
        ("stage_count_min_zh_rate", 0.88),
        ("global_min_playback_or_tts_speed", 0.95),
    ]
    for k, floor in checks:
        val = float(rates.get(k) or 0.0)
        if val < floor:
            findings.append(Finding(rule, f"VM1:rate_floor_weakened:{k}", CONTRACT_REL, 1, f"契约语速下限 {k}={val} 低于不可退化基线 {floor}"))
    if rates.get("forbid_dynamic_rate_override_in_templates") is not True:
        findings.append(Finding(rule, "VM1:dynamic_rate_override_allowed", CONTRACT_REL, 1, "契约必须开启 forbid_dynamic_rate_override_in_templates=true"))

    matrix = contract.get("template_voice_input_matrix") or {}
    expected_buckets = ("none", "passive_reject_only", "strict_nav_helper", "controlled_voice_interactive")
    declared: dict[str, str] = {}
    for b in expected_buckets:
        items = matrix.get(b)
        if not isinstance(items, list):
            findings.append(Finding(rule, f"VM1:missing_matrix_bucket:{b}", CONTRACT_REL, 1, f"契约缺少模板分类桶 {b}"))
            continue
        for name in items:
            if name in declared:
                findings.append(Finding(rule, f"VM1:duplicate_template_entry:{name}", CONTRACT_REL, 1, f"模板 {name} 重复登记在 {declared[name]} 与 {b}"))
            declared[name] = b

    actual_templates = _discover_all_templates(root)
    for name, fp in actual_templates.items():
        if name not in declared:
            findings.append(
                Finding(
                    rule,
                    f"VM1:unregistered_template:{name}",
                    fp.relative_to(root).as_posix(),
                    1,
                    f"模板 {name} 未登记在 {CONTRACT_REL} template_voice_input_matrix 中；新增模板必须显式声明语音输入分类",
                )
            )
    for name in sorted(set(declared) - set(actual_templates)):
        findings.append(Finding(rule, f"VM1:stale_template_in_contract:{name}", CONTRACT_REL, 1, f"契约中存在仓库已删除模板 {name}"))
    return findings


def check_vm2_no_arbiter_bypass_and_mutex_chain(root: Path, contract: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    rule = "VM2_REPO_WIDE_NO_ARBITER_BYPASS_AND_MUTEX_CHAIN"
    whitelist: dict[str, list[str]] = contract.get("audio_engine_whitelist") or {}

    # 1) 扫描全部 frontend/、templates_src/ 与直出 templates/ 文件，严禁非白名单触碰裸音频/朗读 API
    scan_paths: list[Path] = []
    if (root / "frontend/app.js").is_file():
        scan_paths.append(root / "frontend/app.js")
    if (root / "frontend/js").is_dir():
        scan_paths.extend(sorted((root / "frontend/js").glob("*.js")))
    if (root / "templates_src/kit.js").is_file():
        scan_paths.append(root / "templates_src/kit.js")
    for _, fp in sorted(_discover_all_templates(root).items()):
        scan_paths.append(fp)

    raw_tts_re = re.compile(r"\bspeechSynthesis\b|\bSpeechSynthesisUtterance\b")
    raw_audio_re = re.compile(r"\bnew\s+Audio\s*\(|createElement\s*\(\s*['\"]audio['\"]\s*\)|<audio\b", re.IGNORECASE)

    for fp in scan_paths:
        rel = fp.relative_to(root).as_posix()
        raw = fp.read_text(encoding="utf-8", errors="ignore")
        cleaned = _strip_js_comments(_strip_html_comments(raw))
        allowed = set(whitelist.get(rel, []))

        m_tts = raw_tts_re.search(cleaned)
        if m_tts:
            if not (allowed & {"speechSynthesis", "speechSynthesis_cancel_only", "standalone_speechSynthesis_fallback"}):
                findings.append(
                    Finding(
                        rule,
                        f"VM2:raw_speech_synthesis_bypass:{rel}",
                        rel,
                        _line_no(cleaned, m_tts.start()),
                        f"{rel} 非受控白名单模块却引用了 speechSynthesis/SpeechSynthesisUtterance（封堵局部变量别名绕过 AudioArbiter）",
                    )
                )
            elif "speechSynthesis_cancel_only" in allowed:
                bad_speak = re.search(r"\bSpeechSynthesisUtterance\b|\.speak\s*\(", cleaned)
                if bad_speak:
                    findings.append(
                        Finding(
                            rule,
                            f"VM2:cancel_only_module_called_speak:{rel}",
                            rel,
                            _line_no(cleaned, bad_speak.start()),
                            f"{rel} 仅允许 speechSynthesis.cancel()，严禁构造 Utterance 或调用 speak()",
                        )
                    )
            elif "standalone_speechSynthesis_fallback" in allowed:
                # 必须先有托管态委托 stage.demo_speak 并提前 return，且在 speechSynthesis 之前
                hosted_pos = cleaned.find("stage.demo_speak")
                tts_pos = m_tts.start()
                if hosted_pos < 0:
                    findings.append(
                        Finding(
                            rule,
                            f"VM2:fallback_missing_hosted_delegation:{rel}",
                            rel,
                            _line_no(cleaned, tts_pos),
                            f"{rel} 独立回退 speechSynthesis 前必须先在托管态委托 stage.demo_speak 交给父窗口 AudioArbiter",
                        )
                    )
                if rel == "templates/stage_count.html":
                    if "voice.tts_stop" not in cleaned or "voice.tts_mute" not in cleaned:
                        findings.append(
                            Finding(
                                rule,
                                "VM2:stage_count_missing_parent_stop_hook",
                                rel,
                                1,
                                "templates/stage_count.html 必须响应父窗口 voice.tts_stop 与 voice.tts_mute 停播信号",
                            )
                        )

        m_audio = raw_audio_re.search(cleaned)
        if m_audio and "new_audio" not in allowed:
            findings.append(
                Finding(
                    rule,
                    f"VM2:raw_html_audio_bypass:{rel}",
                    rel,
                    _line_no(cleaned, m_audio.start()),
                    f"{rel} 非受控白名单模块却创建/播放 Audio 元素，可能绕过 AudioArbiter 与 AI 语音双声打架",
                )
            )

    # 2) 单音频焦点互斥核心接线完整性（复盘 #1146）
    mutex_specs = [
        ("frontend/js/supai-sdk-bridge.js", [
            ("VM2:sdk_missing_active_sources_probe", r"eng\.activeSources", "SupaiSdkBridge 缺少 engine.activeSources 尾音硬件实时探测"),
            ("VM2:sdk_missing_hearing_state", r'stateName\s*===\s*"hearing"', "SupaiSdkBridge 缺少 hearing 状态解析"),
            ("VM2:sdk_missing_local_speech_ai_flag", r"ls\.aiSpeaking", "SupaiSdkBridge 缺少 localSpeech.aiSpeaking 解析"),
            ("VM2:sdk_missing_assistant_transcript_hold", r"noteAssistantTranscript\s*\(", "SupaiSdkBridge 缺少 noteAssistantTranscript 保护窗"),
            ("VM2:sdk_missing_ai_interrupt_hold", r"noteAiInterrupt\s*\(", "SupaiSdkBridge 缺少 noteAiInterrupt 保护窗"),
        ]),
        ("frontend/js/audio-arbiter.js", [
            ("VM2:arbiter_missing_sync_external_busy", r"_syncExternalBusy\s*\(", "AudioArbiter 缺少 _syncExternalBusy 同步硬件门禁"),
            ("VM2:arbiter_missing_reentrant_guard", r"const\s+entering\s*=\s*next\s*&&\s*!this\.aiSpeaking", "AudioArbiter.setAiSpeaking(true) 缺少重入保护（重入可能误清排队）"),
            ("VM2:arbiter_missing_defer_when_ai", r"req\.deferWhenAiSpeaking", "AudioArbiter 缺少 deferWhenAiSpeaking 单槽排队"),
        ]),
        ("frontend/js/audio.js", [
            ("VM2:audio_js_missing_preplay_yield_gate", r"_prePlayYielded\s*\(", "SubtitleTrack(audio.js) 缺少起播前最终门禁 _prePlayYielded"),
        ]),
        ("frontend/js/platform-tts.js", [
            ("VM2:platform_tts_missing_preplay_yield_gate", r"_prePlayYielded\s*\(", "platform-tts.js 缺少起播前最终门禁 _prePlayYielded"),
        ]),
        ("frontend/app.js", [
            ("VM2:app_missing_assistant_transcript_hold_call", r"noteAssistantTranscript\s*\(", "app.js onTranscript(assistant) 缺少 noteAssistantTranscript 保护窗接线"),
            ("VM2:app_missing_ai_interrupt_split", r'reason\s*===\s*"ai_speaking"', "app.js onLocalSpeechInterrupt 缺少 ai_speaking 分流"),
            ("VM2:app_missing_defer_when_ai_fallback", r"deferWhenAi\s*=\s*true", "app.js handleUserDemoSpeak 缺少无 stopPlayback 钩子时排队避让"),
        ]),
        ("templates_src/hanzi_grade.src.html", [
            ("VM2:hanzi_grade_missing_clear_auto_speak", r"function\s+clearAutoSpeak\s*\(", "hanzi_grade.src.html 缺少 clearAutoSpeak 自动读题延迟定时器清理"),
        ]),
    ]
    for rel, rules in mutex_specs:
        fp = root / rel
        if not fp.is_file():
            findings.append(Finding(rule, f"VM2:missing_mutex_file:{rel}", rel, 1, f"缺少音频互斥核心文件 {rel}"))
            continue
        cleaned = _strip_js_comments(fp.read_text(encoding="utf-8"))
        for code, pat, msg in rules:
            if not re.search(pat, cleaned):
                findings.append(Finding(rule, code, rel, 1, msg))
    return findings


def check_vm3_voice_input_anti_misfire_contract(root: Path, contract: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    rule = "VM3_ALL_TEMPLATE_VOICE_INPUT_ANTI_MISFIRE_CONTRACT"
    matrix = contract.get("template_voice_input_matrix") or {}
    all_tpls = _discover_all_templates(root)

    # 1) 全仓模板禁止绕过 Kit.VoiceCall 直接实例化 SpeechRecognition
    sr_re = re.compile(r"\b(?:webkit)?SpeechRecognition\b")
    for name, fp in sorted(all_tpls.items()):
        rel = fp.relative_to(root).as_posix()
        cleaned = _strip_js_comments(_strip_html_comments(fp.read_text(encoding="utf-8", errors="ignore")))
        m_sr = sr_re.search(cleaned)
        if m_sr:
            findings.append(Finding(rule, f"VM3:template_raw_speech_recognition:{name}", rel, _line_no(cleaned, m_sr.start()), f"模板 {name} 严禁直接调用 SpeechRecognition 绕过壳层受控收音与防误触通道"))

    # 2) none 类模板严禁监听 transcript
    for name in matrix.get("none") or []:
        fp = all_tpls.get(name)
        if not fp:
            continue
        rel = fp.relative_to(root).as_posix()
        cleaned = _strip_js_comments(_strip_html_comments(fp.read_text(encoding="utf-8", errors="ignore")))
        blocks = _extract_voicecall_transcript_blocks(cleaned)
        if blocks:
            findings.append(Finding(rule, f"VM3:none_template_registered_transcript:{name}", rel, blocks[0][2], f"纯触控模板 {name} 归类为 none，严禁监听 Kit.VoiceCall.on('transcript')"))

    # 3) passive_reject_only 类模板严禁在被动 transcript 回调里解析数字或自动作答/提交
    forbidden_passive = re.compile(r"\b(?:parseNumber|submitVoiceNumber|submitVoicePattern|bond-check)\b|\.click\s*\(")
    for name in matrix.get("passive_reject_only") or []:
        fp = all_tpls.get(name)
        if not fp:
            continue
        rel = fp.relative_to(root).as_posix()
        cleaned = _strip_js_comments(_strip_html_comments(fp.read_text(encoding="utf-8", errors="ignore")))
        blocks = _extract_voicecall_transcript_blocks(cleaned)
        for full_call, body, line in blocks:
            if forbidden_passive.search(body):
                findings.append(Finding(rule, f"VM3:passive_reject_template_auto_action:{name}", rel, line, f"模板 {name} 被动 transcript 严禁调用 parseNumber/submitVoice*/.click() 自动放物或提交（复盘 #1144）"))
            if name == "flash_card" and ".tiles" not in body:
                findings.append(Finding(rule, "VM3:flash_card_missing_quiz_tiles_guard", rel, line, "flash_card 被动 transcript 必须检查 .tiles 测验态并阻断自动选卡"))

    # 4) strict_nav_helper 类模板（10 个理科/语文交互实验台）：防闲聊推进步骤 + 防重玩叠加泄漏 + 必须精确整句校验
    forbidden_helper_act = re.compile(r"\b(?:parseNumber|submit\w*|check\w*|place\w*|put\w*)\s*\(|\.next\s*\(|\.click\s*\(")
    for name in matrix.get("strict_nav_helper") or []:
        fp = all_tpls.get(name)
        if not fp:
            continue
        rel = fp.relative_to(root).as_posix()
        cleaned = _strip_js_comments(_strip_html_comments(fp.read_text(encoding="utf-8", errors="ignore")))
        blocks = _extract_voicecall_transcript_blocks(cleaned)
        if not blocks:
            findings.append(Finding(rule, f"VM3:strict_nav_helper_missing_transcript_handler:{name}", rel, 1, f"strict_nav_helper 模板 {name} 未找到 transcript 监听块，若已移除请改归类为 none"))
            continue
        for full_call, body, line in blocks:
            if forbidden_helper_act.search(body):
                findings.append(
                    Finding(
                        rule,
                        f"VM3:strict_nav_helper_mutates_game_state:{name}",
                        rel,
                        line,
                        f"非语音交互模板 {name} 的被动 transcript 严禁调用 .next()/.click()/parseNumber/submit*() 自动推进实验或改写答题状态（复盘 #1144/#1173）",
                    )
                )
            if "key:" not in full_call and 'key"' not in full_call and "key'" not in full_call:
                findings.append(
                    Finding(
                        rule,
                        f"VM3:strict_nav_helper_missing_dedup_key:{name}",
                        rel,
                        line,
                        f"模板 {name} 的 Kit.VoiceCall.on('transcript', ..., {{ key }}) 缺少防重复注册 key，重玩调 init() 会造成指数级监听器叠加泄漏（复盘 #1173）",
                    )
                )
            if "matchExactCommand" not in body:
                findings.append(
                    Finding(
                        rule,
                        f"VM3:strict_nav_helper_missing_exact_command_guard:{name}",
                        rel,
                        line,
                        f"模板 {name} 的被动 transcript 必须通过 Kit.VoiceCall.matchExactCommand 校验精确整句指令，严禁松散子串匹配闲聊语句",
                    )
                )

    # 5) 共享库 kit.js 与壳层 app.js 防线：去重 + key 替换 + 精确指令 + 算式拒识 + 双层 isFinal=false 拦截
    kit_p = root / "templates_src/kit.js"
    if kit_p.is_file():
        ksrc = _strip_js_comments(kit_p.read_text(encoding="utf-8"))
        on_blk = _extract_js_block(ksrc, r"on\s*:\s*function\s*\(\s*kind\s*,\s*fn(?:\s*,\s*opts)?\s*\)", max_len=1200)
        if not on_blk or "indexOf" not in on_blk[0] or "__vcKey" not in on_blk[0]:
            findings.append(Finding(rule, "VM3:kit_voicecall_on_missing_dedup_and_key_replace", "templates_src/kit.js", on_blk[1] if on_blk else 1, "Kit.VoiceCall.on 必须同时支持同回调去重(indexOf)与命名槽替换(__vcKey)"))
        if "matchExactCommand" not in ksrc:
            findings.append(Finding(rule, "VM3:kit_missing_match_exact_command", "templates_src/kit.js", 1, "templates_src/kit.js 缺少 Kit.VoiceCall.matchExactCommand 精确指令工具"))
        if "VM.isFormulaOrNonAnswer" not in ksrc:
            findings.append(Finding(rule, "VM3:kit_missing_formula_guard", "templates_src/kit.js", 1, "templates_src/kit.js 缺少 VM.isFormulaOrNonAnswer 算式/复述句拒识护栏"))
        if "kit_dropped_interim_transcript" not in ksrc or "payload.isFinal === false" not in ksrc:
            findings.append(Finding(rule, "VM3:kit_missing_interim_drop_guard", "templates_src/kit.js", 1, "templates_src/kit.js 缺少 isFinal===false 流式中间态丢弃护栏"))

    app_p = root / "frontend/app.js"
    if app_p.is_file():
        asrc = _strip_js_comments(app_p.read_text(encoding="utf-8"))
        if "skipped_interim_stage_transcript" not in asrc or "meta.is_final !== false" not in asrc:
            findings.append(Finding(rule, "VM3:app_missing_interim_transcript_filter", "frontend/app.js", 1, "frontend/app.js 缺少 is_final===false 流式中间态拦截守卫"))
    return findings


def check_vm4_repo_wide_speech_rate_guard(root: Path, contract: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    rule = "VM4_REPO_WIDE_SPEECH_RATE_ANTI_SLOWDOWN_GUARD"
    rates = contract.get("speech_rate_floor_contract") or {}
    min_audio_zh = float(rates.get("audio_js_min_zh_rate") or 0.92)
    min_audio_en = float(rates.get("audio_js_min_en_rate") or 0.86)
    min_kit_zh = float(rates.get("kit_js_min_zh_rate") or 0.88)
    min_kit_en = float(rates.get("kit_js_min_en_rate") or 0.88)
    min_sc_zh = float(rates.get("stage_count_min_zh_rate") or 0.88)
    min_global_speed = float(rates.get("global_min_playback_or_tts_speed") or 0.95)

    # 1) audio.js 语速基线锁死（zh >= 0.92, en >= 0.86）
    audio_p = root / "frontend/js/audio.js"
    if audio_p.is_file():
        src = _strip_js_comments(audio_p.read_text(encoding="utf-8"))
        m = re.search(r"u\.rate\s*=\s*isEn\s*\?\s*([0-9.]+)\s*:\s*([0-9.]+)", src)
        if not m:
            findings.append(Finding(rule, "VM4:audio_js_rate_expr_missing", "frontend/js/audio.js", 1, "frontend/js/audio.js 缺少标准语速表达式 u.rate = isEn ? 0.86 : 0.92"))
        else:
            en_r, zh_r = float(m.group(1)), float(m.group(2))
            if en_r < min_audio_en or zh_r < min_audio_zh:
                findings.append(
                    Finding(
                        rule,
                        "VM4:audio_js_speech_rate_slowed",
                        "frontend/js/audio.js",
                        _line_no(src, m.start()),
                        f"红线违背！audio.js 语速被调慢为 en={en_r}/zh={zh_r}（下限 en>={min_audio_en}, zh>={min_audio_zh}）",
                    )
                )

    # 2) kit.js 语速基线锁死（zh >= 0.88, en >= 0.88，严禁任何降速）
    kit_p = root / "templates_src/kit.js"
    if kit_p.is_file():
        src = _strip_js_comments(kit_p.read_text(encoding="utf-8"))
        m_zh = re.search(r"u\.lang\s*=\s*lang\s*\|\|\s*['\"]zh-CN['\"]\s*;\s*u\.rate\s*=\s*([0-9.]+)", src)
        if not m_zh:
            findings.append(Finding(rule, "VM4:kit_js_zh_rate_missing", "templates_src/kit.js", 1, "templates_src/kit.js 缺少独立态中文语速配置 u.rate = 0.88"))
        elif float(m_zh.group(1)) < min_kit_zh:
            findings.append(Finding(rule, "VM4:kit_js_zh_rate_slowed", "templates_src/kit.js", _line_no(src, m_zh.start()), f"红线违背！kit.js 中文语速被调慢为 {m_zh.group(1)}（下限 >={min_kit_zh}）"))
        m_en = re.search(r"if\s*\(\s*isEn\s*\)\s*\{[^}]*u\.rate\s*=\s*([0-9.]+)", src)
        if m_en and float(m_en.group(1)) < min_kit_en:
            findings.append(Finding(rule, "VM4:kit_js_en_rate_slowed", "templates_src/kit.js", _line_no(src, m_en.start()), f"红线违背！kit.js 英语语速被调慢为 {m_en.group(1)}（下限 >={min_kit_en}）"))
        kit_floor = max(min_kit_zh, min_kit_en)
        for m_any in re.finditer(r"\bu\.rate\s*=\s*([0-9.]+)", src):
            if float(m_any.group(1)) < kit_floor:
                code = "VM4:kit_js_en_rate_slowed" if (m_en and m_any.start() >= m_en.start()) else "VM4:kit_js_rate_slowed"
                if not any(f.code == code and f.line == _line_no(src, m_any.start()) for f in findings):
                    findings.append(Finding(rule, code, "templates_src/kit.js", _line_no(src, m_any.start()), f"红线违背！kit.js 语速被调慢为 {m_any.group(1)}（下限 >={kit_floor}）"))

    # 3) stage_count.html 语速基线锁死（>= 0.88）
    sc_p = root / "templates/stage_count.html"
    if sc_p.is_file():
        src = _strip_js_comments(_strip_html_comments(sc_p.read_text(encoding="utf-8")))
        for m in re.finditer(r"\bu\.rate\s*=\s*([0-9.]+)", src):
            if float(m.group(1)) < min_sc_zh:
                findings.append(Finding(rule, "VM4:stage_count_rate_slowed", "templates/stage_count.html", _line_no(src, m.start()), f"红线违背！stage_count.html 语速被调慢为 {m.group(1)}（下限 >={min_sc_zh}）"))

    # 4) 所有 templates_src/*.src.html 严禁出现任何 .rate 覆写或 opts.rate 降速后门
    for fp in sorted((root / "templates_src").glob("*.src.html")):
        rel = fp.relative_to(root).as_posix()
        src = _strip_js_comments(_strip_html_comments(fp.read_text(encoding="utf-8")))
        m_dyn = re.search(r"\b(?:u|utter|utterance|audio|el)\.rate\s*=|\bopts\.rate\b|\bplaybackRate\s*=", src)
        if m_dyn:
            findings.append(Finding(rule, f"VM4:template_rate_override_forbidden:{fp.stem}", rel, _line_no(src, m_dyn.start()), f"模板 {rel} 严禁自定义/透传语速参数（{m_dyn.group(0)}），防止绕过全仓语速红线"))

    # 5) 全仓前后端与 site.json 严禁注入 < 0.95 的 playbackRate / speed_ratio / speechRate / speaking_rate
    speed_files: list[Path] = []
    if (root / "frontend/app.js").is_file():
        speed_files.append(root / "frontend/app.js")
    if (root / "frontend/js").is_dir():
        speed_files.extend(sorted((root / "frontend/js").glob("*.js")))
    if (root / "backend/app").is_dir():
        speed_files.extend(sorted((root / "backend/app").glob("*.py")))
    if (root / "site.json").is_file():
        speed_files.append(root / "site.json")

    speed_re = re.compile(r"(?:playbackRate|speed_ratio|speechRate|speech_rate|speaking_rate|voice_speed)['\"]?\s*[:=]\s*([0-9.]+)")
    for fp in speed_files:
        rel = fp.relative_to(root).as_posix()
        raw = fp.read_text(encoding="utf-8", errors="ignore")
        cleaned = _strip_js_comments(raw) if fp.suffix == ".js" else raw
        for m in speed_re.finditer(cleaned):
            val = float(m.group(1))
            if 0.0 < val < min_global_speed:
                findings.append(
                    Finding(
                        rule,
                        f"VM4:global_speed_slowdown:{rel}",
                        rel,
                        _line_no(cleaned, m.start()),
                        f"红线违背！{rel} 检测到调慢语速配置 {m.group(0)}（严禁低于 {min_global_speed}）",
                    )
                )
    return findings


def check_vm5_security_and_policy_boundaries(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    rule = "VM5_SECURITY_AND_POLICY_BOUNDARY_GUARD"

    main_p = root / "backend/app/main.py"
    if main_p.is_file():
        msrc = main_p.read_text(encoding="utf-8")
        if '"error": "target_voice_call_off"' not in msrc or '"correction_hint":' not in msrc:
            findings.append(Finding(rule, "VM5:voice_off_409_or_hint_missing", "backend/app/main.py", 1, "backend/app/main.py 必须保留 409 target_voice_call_off 门禁并携带 correction_hint"))
        if '"error": "target_parent_private_open"' not in msrc:
            findings.append(Finding(rule, "VM5:parent_private_409_guard_missing", "backend/app/main.py", 1, "backend/app/main.py 必须保留家长私密区 409 target_parent_private_open 防护"))

    site_p = root / "site.json"
    tonglu_p = root / "backend/app/tonglu.py"
    if site_p.is_file() and tonglu_p.is_file():
        try:
            sj = json.loads(site_p.read_text(encoding="utf-8"))
            ap = (sj.get("agent") or {}).get("system_prompt") or ""
            sp = (sj.get("site_agent") or {}).get("system_prompt") or ""
            if ap != sp:
                findings.append(Finding(rule, "VM5:site_json_prompt_mismatch", "site.json", 1, "site.json 中 agent.system_prompt 与 site_agent.system_prompt 必须一致"))
            if "念算式" not in ap:
                findings.append(Finding(rule, "VM5:system_prompt_missing_formula_rule", "site.json", 1, "system_prompt 缺少禁止孩子念算式代点约束"))
        except Exception as exc:
            findings.append(Finding(rule, "VM5:site_json_parse_error", "site.json", 1, f"site.json 解析失败: {exc}"))

    # 严禁在本期测试/工具脚本中引用平台测试环境 test.simishu.ai 或 acquire_test_env
    for rel in (
        "backend/tests/test_goal1173_voice_mutex_input_guardrails.py",
        "frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py",
    ):
        fp = root / rel
        if fp.is_file():
            txt = fp.read_text(encoding="utf-8")
            if "acquire_test_env" in txt or "test.simishu.ai" in txt:
                findings.append(Finding(rule, f"VM5:forbidden_platform_testenv_ref:{rel}", rel, 1, f"{rel} 严禁引用 test.simishu.ai 或 acquire_test_env"))
    return findings


def check_vm6_self_integrity_ci_docs_and_e2e(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    rule = "VM6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT"

    for rel in REQUIRED_FILES:
        fp = root / rel
        if not fp.is_file() or fp.stat().st_size == 0:
            findings.append(Finding(rule, f"VM6:missing_required_file:{rel}", rel, 1, f"缺少必需交付文件或文件为空: {rel}"))

    ci_p = root / ".github/workflows/backend-tests.yml"
    if ci_p.is_file():
        ci_txt = ci_p.read_text(encoding="utf-8")
        if "check_voice_mutex_and_input_guardrails.py" not in ci_txt:
            findings.append(Finding(rule, "VM6:ci_missing_v12_guardrails", ".github/workflows/backend-tests.yml", 1, "CI 缺少十二期护栏 check_voice_mutex_and_input_guardrails.py 步骤"))
        if "check_voice_state_sync_nav_guardrails.py --strict-no-debt" not in ci_txt:
            findings.append(Finding(rule, "VM6:ci_v11_not_strict_no_debt", ".github/workflows/backend-tests.yml", 1, "十一期护栏债务已清零，CI 必须运行 check_voice_state_sync_nav_guardrails.py --strict-no-debt"))

    e2e_p = root / "frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py"
    if e2e_p.is_file():
        for idx, line in enumerate(e2e_p.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if ("wait_for_timeout(" in line or "time.sleep(" in line) and "WAIT_OK:" not in line:
                findings.append(Finding(rule, f"VM6:e2e_unannotated_fixed_wait:L{idx}", "frontend_tests/test_goal1173_voice_mutex_and_input_guardrails_e2e.py", idx, "新增 E2E 严禁出现未标注 WAIT_OK: 理由的固定等待"))

    inv_p = root / "docs/design/voice-audio-wakeup-invariants.md"
    if inv_p.is_file():
        inv_txt = inv_p.read_text(encoding="utf-8")
        if "VM1~VM6" not in inv_txt or "#1173" not in inv_txt:
            findings.append(Finding(rule, "VM6:invariants_doc_missing_v12", "docs/design/voice-audio-wakeup-invariants.md", 1, "docs/design/voice-audio-wakeup-invariants.md 缺少第 10 节 #1173 VM1~VM6 铁律"))
    return findings


def run_audit(root: Path = REPO_ROOT) -> dict[str, Any]:
    contract, findings = _load_contract(root)
    if contract is not None:
        findings.extend(check_vm1_contract_and_exhaustiveness(root, contract))
        findings.extend(check_vm2_no_arbiter_bypass_and_mutex_chain(root, contract))
        findings.extend(check_vm3_voice_input_anti_misfire_contract(root, contract))
        findings.extend(check_vm4_repo_wide_speech_rate_guard(root, contract))
    findings.extend(check_vm5_security_and_policy_boundaries(root))
    findings.extend(check_vm6_self_integrity_ci_docs_and_e2e(root))

    per_rule: dict[str, int] = {
        "VM1_DECLARATIVE_CONTRACT_AND_30_TEMPLATE_EXHAUSTIVENESS": 0,
        "VM2_REPO_WIDE_NO_ARBITER_BYPASS_AND_MUTEX_CHAIN": 0,
        "VM3_ALL_TEMPLATE_VOICE_INPUT_ANTI_MISFIRE_CONTRACT": 0,
        "VM4_REPO_WIDE_SPEECH_RATE_ANTI_SLOWDOWN_GUARD": 0,
        "VM5_SECURITY_AND_POLICY_BOUNDARY_GUARD": 0,
        "VM6_SELF_INTEGRITY_CI_DOCS_AND_NO_FIXED_WAIT": 0,
    }
    for f in findings:
        per_rule[f.rule] = per_rule.get(f.rule, 0) + 1
    return {
        "ok": len(findings) == 0,
        "mode": "STRICT_NO_DEBT",
        "blocking_count": len(findings),
        "per_rule": per_rule,
        "blocking": [f.to_dict() for f in findings],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="目标 #1173 十二期全仓音频互斥、语音输入防误触与语速禁调慢门禁（VM1~VM6 · 严格零债务）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    parser.add_argument("--strict-no-debt", action="store_true", help="显式严格零债务模式（默认即严格零债务）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args(argv)

    rep = run_audit(args.root)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if rep["ok"] else "FAIL"
        print(f"[VM1~VM6 STRICT_NO_DEBT] {status}: blocking={rep['blocking_count']}")
        for rule, cnt in rep["per_rule"].items():
            print(f"  - {rule}: blocking={cnt}")
        for b in rep["blocking"]:
            print(f"  BLOCKING [{b['rule']}] {b['code']} ({b['path']}:{b['line']}): {b['message']}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
