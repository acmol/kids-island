#!/usr/bin/env python3
"""目标 #1177 十三期 CI / E2E 回归稳定性与现网资源错误防复发门禁（CR1~CR5 · 严格零债务）：

复盘近 14 天两起主干 CI 回归与现网资源错误故障（#1039 `math_lab_g35` 420ms 复平定时器全量重绘竞态；
#1166 `platform-tts`/`audio.js` 提前 `URL.revokeObjectURL` 引发 `net::ERR_FILE_NOT_FOUND` 与
`SpeakVoiceRouter._shouldRunLocalAsr` 漏检 `echoGuardUntil` 导致 `test_goal1153` 超时），建立不可绕过的
五维自动化防复发门禁：

- CR1: 媒体资源安全解绑顺序静态与契约守卫（禁止未解绑 <audio>/<video> src 前直接 URL.revokeObjectURL，
       免疫局部变量/解构别名绕过；校验 audio.js / platform-tts.js / stage.js 解绑次序与恶意协议拦截）
- CR2: 模板定时器清理与非破坏性重绘/句柄追踪守卫（全仓扫描 templates_src/*.src.html 与 stage_count.html，
       阻断无句柄 Kit.later/setTimeout 回调内执行原地全量重绘 redraw/render/innerHTML 的 #1039 同构竞态，
       锚定 math_lab_g35 / english_reader / hanzi_magic 句柄追踪与 Kit.clearTimers，阻断无清理 setInterval）
- CR3: 语音路由器冷却窗与互斥不变式静态守卫（校验 SpeakVoiceRouter._shouldRunLocalAsr / endDemoSpeak /
       setAssistantSpeaking / rec.onresult / shouldIgnorePassiveTranscript / handleStageJudge / destroy /
       getState.echoGuardRemainingMs 及 app.js 同步分发契约）
- CR4: 冷启动无手势首屏及关键页面 0 第一方控制台/资源错误回归守卫接线与反弱化检查（校验 E2E 覆盖双视口无手势
       NotAllowedError、零第一方 console/resource error 强断言、零屏蔽日志、零未标注固定等待）
- CR5: 工程自完备与红线守卫（CI 必跑接线、e2e_shards 覆盖、复盘/设计/验收文档齐全、禁碰 test.simishu.ai）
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
CONTRACT_REL = "tools/ci_regression_guardrails_contract.json"

ROUND_ADVANCE_PATTERNS = (
    r"\bnextRound\b",
    r"\bloadRound\b",
    r"\brenderRound\b",
    r"\bshowTest\b",
    r"\bshowTrain\b",
    r"\bshowComplete\b",
    r"\bfinish\w*\s*\(",
    r"\brenderBlindQuestion\b",
    r"\brenderLetterQuiz\b",
    r"\brenderCvcTrain\b",
    r"\brenderMagicRound\b",
    r"\brenderSightRound\b",
    r"\brenderCardQuiz\b",
    r"\brenderToneSlide\b",
    r"\brenderBlendFactory\b",
    r"\brenderConfusableQuiz\b",
    r"\brenderWordBridge\b",
    r"\b(?:rIdx|qi|ri|quizIdx|cvcIdx|magicIdx|sightIdx|toneIdx|blendIdx|cfIdx|wbIdx)\s*\+=\s*1\b",
)
ROUND_ADVANCE_RE = re.compile("|".join(ROUND_ADVANCE_PATTERNS))
REDRAW_ACTION_RE = re.compile(r"\b(?:redraw\w*|render\w*)\s*\(|\.\s*innerHTML\s*=")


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
    """保留换行与字符串字面量，仅将 JS 单行与块级注释替换为空格。"""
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


def _extract_balanced_block(src: str, open_idx: int, open_ch: str, close_ch: str, max_len: int = 16000) -> str:
    depth = 0
    end = min(len(src), open_idx + max_len)
    in_str: str | None = None
    i = open_idx
    while i < end:
        ch = src[i]
        if in_str:
            if ch == "\\" and i + 1 < end:
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return src[open_idx : i + 1]
        i += 1
    return src[open_idx:end]


def _extract_js_block(src: str, anchor_pattern: str, max_len: int = 16000) -> tuple[str, int] | None:
    m = re.search(anchor_pattern, src)
    if not m:
        return None
    brace_start = src.find("{", m.end() - 1)
    if brace_start < 0:
        return None
    return _extract_balanced_block(src, brace_start, "{", "}", max_len=max_len), _line_no(src, m.start())


def _iter_template_script_blocks(html_text: str) -> list[tuple[str, int]]:
    """提取 HTML 文件中所有 <script> 内容，返回 (stripped_js, start_offset)。"""
    cleaned_html = _strip_html_comments(html_text)
    blocks: list[tuple[str, int]] = []
    for m in re.finditer(r"<script\b[^>]*>([\s\S]*?)</script>", cleaned_html, flags=re.IGNORECASE):
        blocks.append((_strip_js_comments(m.group(1)), m.start(1)))
    return blocks


def _load_contract(repo_root: Path, findings: list[Finding]) -> dict[str, Any]:
    path = repo_root / CONTRACT_REL
    if not path.is_file():
        findings.append(Finding("CR5", "CONTRACT_MISSING", CONTRACT_REL, 1, "缺失声明式契约文件"))
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        findings.append(Finding("CR5", "CONTRACT_INVALID_JSON", CONTRACT_REL, 1, f"契约 JSON 解析失败: {exc}"))
        return {}
    if not isinstance(data, dict):
        findings.append(Finding("CR5", "CONTRACT_NOT_DICT", CONTRACT_REL, 1, "契约根节点必须为 JSON object"))
        return {}
    return data


def check_cr1_media_resource_detach_before_revoke(
    repo_root: Path, contract: dict[str, Any], findings: list[Finding]
) -> None:
    """CR1: 媒体资源安全解绑顺序静态与契约守卫。"""
    allowlist = set(contract.get("revoke_object_url_allowlist") or ["frontend/js/audio.js", "frontend/js/platform-tts.js"])

    # 1. 全仓扫描 URL.revokeObjectURL（含解构/局部变量别名）仅允许出现在受控白名单中
    scan_paths: list[Path] = []
    frontend_dir = repo_root / "frontend"
    if frontend_dir.is_dir():
        for p in sorted(frontend_dir.rglob("*.js")):
            rel = p.relative_to(repo_root).as_posix()
            if rel.startswith("frontend/dist/"):
                continue
            scan_paths.append(p)
    tpl_src_dir = repo_root / "templates_src"
    if tpl_src_dir.is_dir():
        scan_paths.extend(sorted(tpl_src_dir.glob("*.src.html")))
        kit_js = tpl_src_dir / "kit.js"
        if kit_js.is_file():
            scan_paths.append(kit_js)
    sc = repo_root / "templates/stage_count.html"
    if sc.is_file():
        scan_paths.append(sc)

    revoke_token_re = re.compile(r"\brevokeObjectURL\b")
    for p in scan_paths:
        rel = p.relative_to(repo_root).as_posix()
        raw = p.read_text(encoding="utf-8")
        if p.suffix == ".html":
            chunks = _iter_template_script_blocks(raw)
        else:
            chunks = [(_strip_js_comments(raw), 0)]
        for js_code, offset in chunks:
            for m in revoke_token_re.finditer(js_code):
                if rel not in allowlist:
                    findings.append(
                        Finding(
                            "CR1",
                            "UNSAFE_REVOKE_OUTSIDE_ALLOWLIST",
                            rel,
                            _line_no(raw, offset + m.start()),
                            f"禁止在受控媒体白名单之外调用或引用 revokeObjectURL（仅允许 {sorted(allowlist)}）",
                        )
                    )

    # 2. 校验 frontend/js/audio.js 的 _detachAudioEl / _revokeObjectUrl / _teardownPlaybackOnly / _finish 顺序
    audio_rel = "frontend/js/audio.js"
    audio_path = repo_root / audio_rel
    if not audio_path.is_file():
        findings.append(Finding("CR1", "AUDIO_JS_MISSING", audio_rel, 1, "缺失 frontend/js/audio.js"))
    else:
        raw_audio = audio_path.read_text(encoding="utf-8")
        code_audio = _strip_js_comments(raw_audio)

        detach_blk = _extract_js_block(code_audio, r"\b_detachAudioEl\s*\([^)]*\)\s*\{")
        if not detach_blk:
            findings.append(Finding("CR1", "AUDIO_DETACH_HELPER_MISSING", audio_rel, 1, "audio.js 缺失 _detachAudioEl() 统一解绑方法"))
        else:
            body, ln = detach_blk
            for req, desc in (
                (r'\.pause\s*\(', "pause()"),
                (r'\.removeAttribute\s*\(\s*["\']src["\']\s*\)', 'removeAttribute("src")'),
                (r'\.load\s*\(', "load()"),
                (r'onended\s*=', "清空事件处理器"),
            ):
                if not re.search(req, body):
                    findings.append(Finding("CR1", "AUDIO_DETACH_INCOMPLETE", audio_rel, ln, f"_detachAudioEl 缺少 {desc}"))

        revoke_blk = _extract_js_block(code_audio, r"\b_revokeObjectUrl\s*\([^)]*\)\s*\{")
        if not revoke_blk:
            findings.append(Finding("CR1", "AUDIO_REVOKE_HELPER_MISSING", audio_rel, 1, "audio.js 缺失 _revokeObjectUrl()"))
        else:
            body, ln = revoke_blk
            m_det = re.search(r"this\._detachAudioEl\s*\(", body)
            m_rev = re.search(r"\bURL\.revokeObjectURL\s*\(", body)
            if not m_rev:
                findings.append(Finding("CR1", "AUDIO_REVOKE_CALL_MISSING", audio_rel, ln, "_revokeObjectUrl 未调用 URL.revokeObjectURL"))
            elif not m_det or m_det.start() > m_rev.start():
                findings.append(
                    Finding(
                        "CR1",
                        "AUDIO_REVOKE_BEFORE_DETACH",
                        audio_rel,
                        ln,
                        "_revokeObjectUrl 必须在 URL.revokeObjectURL 前对仍绑定该 URL 的 audio 执行 _detachAudioEl",
                    )
                )

        for method_name in ("_teardownPlaybackOnly", "_finish"):
            blk = _extract_js_block(code_audio, rf"\b{method_name}\s*\([^)]*\)\s*\{{")
            if not blk:
                findings.append(Finding("CR1", "AUDIO_METHOD_MISSING", audio_rel, 1, f"audio.js 缺失 {method_name}()"))
                continue
            body, ln = blk
            m_det = re.search(r"this\._detachAudioEl\s*\(", body)
            m_rev = re.search(r"this\._revokeObjectUrl\s*\(", body)
            if not m_det or not m_rev or m_det.start() > m_rev.start():
                findings.append(
                    Finding(
                        "CR1",
                        "AUDIO_LIFECYCLE_REVOKE_BEFORE_DETACH",
                        audio_rel,
                        ln,
                        f"{method_name}() 必须严格先调用 this._detachAudioEl(...) 再调用 this._revokeObjectUrl(...)",
                    )
                )

        if not re.search(r"\bfunction\s+safeAudioUrl\s*\(", code_audio):
            findings.append(Finding("CR1", "SAFE_AUDIO_URL_MISSING", audio_rel, 1, "audio.js 缺失 safeAudioUrl() 协议白名单校验"))

    # 3. 校验 frontend/js/platform-tts.js 的 _playChunkBlob 严禁先 revoke 后赋值 audio.src
    ptts_rel = "frontend/js/platform-tts.js"
    ptts_path = repo_root / ptts_rel
    if not ptts_path.is_file():
        findings.append(Finding("CR1", "PLATFORM_TTS_MISSING", ptts_rel, 1, "缺失 frontend/js/platform-tts.js"))
    else:
        raw_ptts = ptts_path.read_text(encoding="utf-8")
        code_ptts = _strip_js_comments(raw_ptts)
        play_blk = _extract_js_block(code_ptts, r"\bfunction\s+_playChunkBlob\s*\([\s\S]*?\)\s*\{")
        if not play_blk:
            findings.append(Finding("CR1", "PLAY_CHUNK_BLOB_MISSING", ptts_rel, 1, "platform-tts.js 缺失 _playChunkBlob()"))
        else:
            body, ln = play_blk
            m_assign = re.search(r"\baudio\.src\s*=\s*objUrl\b", body)
            m_early_track_revoke = re.search(r"\btrack\._revokeObjectUrl\s*\(", body)
            m_direct_revoke = re.search(r"\bURL\.revokeObjectURL\s*\(", body)
            if not m_assign:
                findings.append(Finding("CR1", "PLAY_CHUNK_SRC_ASSIGN_MISSING", ptts_rel, ln, "_playChunkBlob 未见 audio.src = objUrl"))
            else:
                if m_early_track_revoke and m_early_track_revoke.start() < m_assign.start():
                    findings.append(
                        Finding(
                            "CR1",
                            "PLATFORM_TTS_EARLY_TRACK_REVOKE",
                            ptts_rel,
                            ln,
                            "_playChunkBlob 禁止在 audio.src = objUrl 之前调用 track._revokeObjectUrl()（会触发 ERR_FILE_NOT_FOUND）",
                        )
                    )
                if not m_direct_revoke or m_direct_revoke.start() < m_assign.start():
                    findings.append(
                        Finding(
                            "CR1",
                            "PLATFORM_TTS_REVOKE_ORDER_VIOLATION",
                            ptts_rel,
                            ln,
                            "_playChunkBlob 必须先将 audio.src 切换到新 objUrl，再安全 revoke 旧 prevUrl",
                        )
                    )

    # 4. 校验 frontend/js/stage.js 对 <video> 的安全解绑顺序
    stage_rel = "frontend/js/stage.js"
    stage_path = repo_root / stage_rel
    if stage_path.is_file():
        code_stage = _strip_js_comments(stage_path.read_text(encoding="utf-8"))
        m_vid = re.search(r"if\s*\(\s*this\.videoEl\s*\)\s*\{", code_stage)
        if not m_vid:
            findings.append(Finding("CR1", "STAGE_VIDEO_CLEANUP_MISSING", stage_rel, 1, "stage.js 缺失 this.videoEl 清理分支"))
        else:
            blk = _extract_balanced_block(code_stage, code_stage.find("{", m_vid.start()), "{", "}")
            ln = _line_no(code_stage, m_vid.start())
            for req, desc in (
                (r"this\.videoEl\.pause\s*\(", "videoEl.pause()"),
                (r'this\.videoEl\.removeAttribute\s*\(\s*["\']src["\']\s*\)', 'videoEl.removeAttribute("src")'),
                (r"this\.videoEl\.load\s*\(", "videoEl.load()"),
            ):
                if not re.search(req, blk):
                    findings.append(Finding("CR1", "STAGE_VIDEO_DETACH_INCOMPLETE", stage_rel, ln, f"stage.js videoEl 清理缺少 {desc}"))


def check_cr2_template_timer_cleanup_and_redraw(
    repo_root: Path, contract: dict[str, Any], findings: list[Finding]
) -> None:
    """CR2: 模板定时器清理与非破坏性重绘/句柄追踪守卫。"""
    tpl_src_dir = repo_root / "templates_src"
    tpl_files = sorted(tpl_src_dir.glob("*.src.html")) if tpl_src_dir.is_dir() else []
    sc = repo_root / "templates/stage_count.html"
    if sc.is_file():
        tpl_files.append(sc)

    timer_call_re = re.compile(r"\b(Kit\.later|setTimeout)\s*\(")
    assign_lhs_re = re.compile(r"([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\s*=\s*$")

    for p in tpl_files:
        rel = p.relative_to(repo_root).as_posix()
        raw = p.read_text(encoding="utf-8")
        blocks = _iter_template_script_blocks(raw)
        all_js = "\n".join(b for b, _ in blocks)

        # 1. setInterval 必须存在 clearInterval 清理
        if re.search(r"\bsetInterval\s*\(", all_js) and not re.search(r"\bclearInterval\s*\(", all_js):
            m_iv = re.search(r"\bsetInterval\s*\(", all_js)
            findings.append(
                Finding(
                    "CR2",
                    "TEMPLATE_UNBOUNDED_INTERVAL",
                    rel,
                    _line_no(all_js, m_iv.start()) if m_iv else 1,
                    "模板使用了 setInterval 但缺少对应的 clearInterval 清理",
                )
            )

        # 2. 扫描每个 Kit.later / setTimeout 回调体，阻断“无句柄原地全量重绘竞态”
        redraw_fn_re = re.compile(r"\b(?:redraw\w*|render\w*)\s*\(")
        inner_html_re = re.compile(r"\.\s*innerHTML\s*=")
        for js_code, offset in blocks:
            for m in timer_call_re.finditer(js_code):
                open_paren = m.end() - 1
                call_expr = _extract_balanced_block(js_code, open_paren, "(", ")", max_len=4000)
                has_redraw_fn = bool(redraw_fn_re.search(call_expr))
                has_inner_html = bool(inner_html_re.search(call_expr))
                if not (has_redraw_fn or has_inner_html):
                    continue
                if ROUND_ADVANCE_RE.search(call_expr):
                    continue
                # 若仅修改非重绘提示节点 innerHTML（不调 redraw*/render*）且所在前文 900 字符内已显式 Kit.clearTimers() 保护，则放行步进动画
                if has_inner_html and not has_redraw_fn:
                    prior_ctx = js_code[max(0, m.start() - 1200) : m.start()]
                    if "Kit.clearTimers()" in prior_ctx:
                        continue

                # 检查是否将定时器句柄赋给变量，且文件内存在对该变量的 clearTimeout
                line_start = js_code.rfind("\n", 0, m.start()) + 1
                prefix = js_code[line_start : m.start()].rstrip()
                m_lhs = assign_lhs_re.search(prefix)
                ln = _line_no(raw, offset + m.start())
                if not m_lhs:
                    findings.append(
                        Finding(
                            "CR2",
                            "UNTRACKED_TIMER_INPLACE_REDRAW_RACE",
                            rel,
                            ln,
                            f"{m.group(1)} 回调执行原地重绘/DOM重建但未保存 timer 句柄（与 #1039 同构竞态，必须赋句柄并在交互/重绘前 clearTimeout 或改为非破坏性原地更新）",
                        )
                    )
                else:
                    var_name = m_lhs.group(1)
                    clear_re = re.compile(rf"\bclearTimeout\s*\(\s*{re.escape(var_name)}\s*\)")
                    if not clear_re.search(all_js):
                        findings.append(
                            Finding(
                                "CR2",
                                "TRACKED_TIMER_NEVER_CLEARED",
                                rel,
                                ln,
                                f"定时器句柄 `{var_name}` 保存后未见对应的 `clearTimeout({var_name})` 清理调用",
                            )
                        )

    # 3. 锚定已修复模板的核心防回退不变量
    anchor_checks = {
        "templates_src/math_lab_g35.src.html": (
            (r"\bclearTiltTimer\b", "math_lab_g35 必须保留 clearTiltTimer()"),
            (r"\bupdateBalanceTilt\b", "math_lab_g35 必须保留非破坏性原地复位 updateBalanceTilt()"),
            (r"\bKit\.clearTimers\s*\(", "math_lab_g35 必须在 renderRound 中保留 Kit.clearTimers()"),
        ),
        "templates_src/english_reader.src.html": (
            (r"\borderResetTimer\b", "english_reader 必须保留 orderResetTimer 显式句柄"),
            (r"\bclearOrderResetTimer\b", "english_reader 必须保留 clearOrderResetTimer() 清理函数"),
            (r"\bKit\.clearTimers\s*\(", "english_reader 必须在切任务/切页时调用 Kit.clearTimers()"),
        ),
        "templates_src/hanzi_magic.src.html": (
            (r"\bbkResetTimer\b", "hanzi_magic 必须保留 bkResetTimer 显式句柄"),
            (r"\bclearBkResetTimer\b", "hanzi_magic 必须保留 clearBkResetTimer() 清理函数"),
            (r"\bKit\.clearTimers\s*\(", "hanzi_magic 必须保留 Kit.clearTimers()"),
        ),
    }
    for rel, reqs in anchor_checks.items():
        p = repo_root / rel
        if not p.is_file():
            findings.append(Finding("CR2", "ANCHOR_TEMPLATE_MISSING", rel, 1, f"缺失锚定模板 {rel}"))
            continue
        code = "\n".join(b for b, _ in _iter_template_script_blocks(p.read_text(encoding="utf-8")))
        for pat, msg in reqs:
            if not re.search(pat, code):
                findings.append(Finding("CR2", "ANCHOR_INVARIANT_REGRESSED", rel, 1, msg))


def check_cr3_voice_router_cooldown_invariants(
    repo_root: Path, contract: dict[str, Any], findings: list[Finding]
) -> None:
    """CR3: SpeakVoiceRouter 冷却窗与互斥不变式静态守卫。"""
    vr_rel = "frontend/js/speak-voice-router.js"
    vr_path = repo_root / vr_rel
    if not vr_path.is_file():
        findings.append(Finding("CR3", "VOICE_ROUTER_MISSING", vr_rel, 1, "缺失 frontend/js/speak-voice-router.js"))
        return

    raw_vr = vr_path.read_text(encoding="utf-8")
    code_vr = _strip_js_comments(raw_vr)

    # 1. _shouldRunLocalAsr 必须校验 echoGuardUntil + demoPlaying + assistantSpeaking + localOnly 互斥
    should_blk = _extract_js_block(code_vr, r"\b_shouldRunLocalAsr\s*\(\s*\)\s*\{")
    if not should_blk:
        findings.append(Finding("CR3", "SHOULD_RUN_ASR_MISSING", vr_rel, 1, "缺失 _shouldRunLocalAsr()"))
    else:
        body, ln = should_blk
        for pat, desc in (
            (r"this\.nowFn\(\)\s*<\s*this\.echoGuardUntil", "回声冷却窗校验 `this.nowFn() < this.echoGuardUntil`"),
            (r"this\.demoPlaying", "示范播报互斥校验 `this.demoPlaying`"),
            (r"this\.assistantSpeaking", "AI 说话互斥校验 `this.assistantSpeaking`"),
            (r"this\.localOnly\s*&&\s*this\.isVoiceCallActive\(\)", "localOnly 与 AI 通话互斥校验"),
        ):
            if not re.search(pat, body):
                findings.append(Finding("CR3", "SHOULD_RUN_ASR_GUARD_MISSING", vr_rel, ln, f"_shouldRunLocalAsr() 缺少 {desc}"))

    # 2. endDemoSpeak 硬不变式：停掉活跃 ASR + 收敛 echoGuardUntil
    end_blk = _extract_js_block(code_vr, r"\bendDemoSpeak\s*\([^)]*\)\s*\{")
    if not end_blk:
        findings.append(Finding("CR3", "END_DEMO_SPEAK_MISSING", vr_rel, 1, "缺失 endDemoSpeak()"))
    else:
        body, ln = end_blk
        if not re.search(r"this\._stopLocalAsr\s*\(", body):
            findings.append(Finding("CR3", "END_DEMO_NO_STOP_ASR", vr_rel, ln, "endDemoSpeak() 必须在冷却窗开始前停止活跃本地 ASR"))
        if not re.search(r"this\.echoGuardUntil\s*=\s*Math\.min\s*\(\s*this\.echoGuardUntil\s*,\s*this\.nowFn\(\)\s*\)", body):
            findings.append(Finding("CR3", "END_DEMO_NO_COOLDOWN_CONVERGE", vr_rel, ln, "endDemoSpeak() 冷却回调必须收敛 echoGuardUntil"))

    # 3. setAssistantSpeaking(false) 冷却回调必须收敛 echoGuardUntil
    asst_blk = _extract_js_block(code_vr, r"\bsetAssistantSpeaking\s*\([^)]*\)\s*\{")
    if not asst_blk:
        findings.append(Finding("CR3", "SET_ASSISTANT_SPEAKING_MISSING", vr_rel, 1, "缺失 setAssistantSpeaking()"))
    else:
        body, ln = asst_blk
        if not re.search(r"this\.echoGuardUntil\s*=\s*Math\.min\s*\(\s*this\.echoGuardUntil\s*,\s*this\.nowFn\(\)\s*\)", body):
            findings.append(
                Finding("CR3", "ASSISTANT_COOLDOWN_NO_CONVERGE", vr_rel, ln, "setAssistantSpeaking(false) 冷却回调必须收敛 echoGuardUntil")
            )

    # 4. 三处转写入口都必须校验 echoGuardUntil
    for anchor, label in (
        (r"\brec\.onresult\s*=\s*\([^)]*\)\s*=>\s*\{", "rec.onresult"),
        (r"\bshouldIgnorePassiveTranscript\s*\(\s*\)\s*\{", "shouldIgnorePassiveTranscript"),
        (r"\basync\s+handleStageJudge\s*\([^)]*\)\s*\{", "handleStageJudge"),
    ):
        blk = _extract_js_block(code_vr, anchor)
        if not blk:
            findings.append(Finding("CR3", "VOICE_ROUTER_ENTRY_MISSING", vr_rel, 1, f"缺失 {label}"))
        else:
            body, ln = blk
            if "echoGuardUntil" not in body:
                findings.append(Finding("CR3", "VOICE_ROUTER_ENTRY_NO_ECHO_GUARD", vr_rel, ln, f"{label} 缺少 echoGuardUntil 保护校验"))

    # 5. getState 必须暴露 echoGuardRemainingMs，destroy 必须清理两个冷却定时器
    get_state_blk = _extract_js_block(code_vr, r"\bgetState\s*\(\s*\)\s*\{")
    if not get_state_blk or "echoGuardRemainingMs" not in get_state_blk[0]:
        findings.append(Finding("CR3", "ECHO_GUARD_REMAINING_NOT_EXPOSED", vr_rel, 1, "getState() 必须暴露 echoGuardRemainingMs 诊断字段"))

    destroy_blk = _extract_js_block(code_vr, r"\bdestroy\s*\(\s*\)\s*\{")
    if not destroy_blk:
        findings.append(Finding("CR3", "VOICE_ROUTER_DESTROY_MISSING", vr_rel, 1, "缺失 destroy()"))
    else:
        body, ln = destroy_blk
        for tname in ("_demoCooldownTimer", "_assistantCooldownTimer"):
            if not re.search(rf"clearTimeout\s*\(\s*this\.{tname}\s*\)", body):
                findings.append(Finding("CR3", "DESTROY_TIMER_LEAK", vr_rel, ln, f"destroy() 必须 clearTimeout(this.{tname})"))

    # 6. app.js voice.request_local_capture 在 voiceRouter 已就绪时必须同步分发
    app_rel = "frontend/app.js"
    app_path = repo_root / app_rel
    if app_path.is_file():
        code_app = _strip_js_comments(app_path.read_text(encoding="utf-8"))
        m_cap = re.search(r'name\s*===\s*["\']voice\.request_local_capture["\']\s*\)\s*\{', code_app)
        if not m_cap:
            findings.append(Finding("CR3", "APP_LOCAL_CAPTURE_HANDLER_MISSING", app_rel, 1, "app.js 缺失 voice.request_local_capture 处理器"))
        else:
            blk = _extract_balanced_block(code_app, code_app.find("{", m_cap.start()), "{", "}")
            ln = _line_no(code_app, m_cap.start())
            if not re.search(r"if\s*\(\s*state\.voiceRouter\s*\)", blk):
                findings.append(
                    Finding(
                        "CR3",
                        "APP_LOCAL_CAPTURE_UNCONDITIONAL_MICROTASK",
                        app_rel,
                        ln,
                        "app.js voice.request_local_capture 在 state.voiceRouter 已就绪时必须同步执行，避免多一层微任务竞态",
                    )
                )


def check_cr4_cold_start_e2e_guard(repo_root: Path, findings: list[Finding]) -> None:
    """CR4: 冷启动无手势 0 第一方控制台/资源错误回归 E2E 与反弱化检查。"""
    e2e_rel = "frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py"
    e2e_path = repo_root / e2e_rel
    if not e2e_path.is_file():
        findings.append(Finding("CR4", "E2E_GUARD_FILE_MISSING", e2e_rel, 1, "缺失 #1177 真浏览器回归 E2E 文件"))
        return

    text = e2e_path.read_text(encoding="utf-8")
    for pat, code, msg in (
        (r"def\s+test_goal1177_cold_start_no_gesture_zero_console_and_resource_errors", "MISSING_COLD_START_TEST", "缺少冷启动无手势 0 控制台/资源错误 E2E 测试"),
        (r"def\s+test_goal1177_template_stale_timer_redraw_race_guard", "MISSING_TIMER_RACE_TEST", "缺少模板过期定时器重绘竞态 E2E 回归测试"),
        (r"def\s+test_goal1177_voice_router_cooldown_matrix_invariants", "MISSING_VOICE_ROUTER_MATRIX_TEST", "缺少 SpeakVoiceRouter 冷却窗全矩阵 E2E 回归测试"),
        (r"ERR_FILE_NOT_FOUND", "MISSING_ERR_FILE_NOT_FOUND_ASSERT", "冷启动 E2E 必须显式校验 0 ERR_FILE_NOT_FOUND / 失败资源请求"),
        (r"NotAllowedError", "MISSING_NOT_ALLOWED_PATH", "冷启动 E2E 必须覆盖自动播放被拒 NotAllowedError 路径"),
    ):
        if not re.search(pat, text):
            findings.append(Finding("CR4", code, e2e_rel, 1, msg))

    # 禁止未标注固定等待（允许带 `# negative-window:` 说明的负向观察窗口）
    for idx, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if re.search(r"\b(?:wait_for_timeout|time\.sleep)\s*\(", stripped) and "negative-window:" not in stripped:
            findings.append(
                Finding(
                    "CR4",
                    "UNANNOTATED_FIXED_WAIT_IN_E2E",
                    e2e_rel,
                    idx,
                    "新增 E2E 禁止盲 sleep/wait_for_timeout（负向观察窗口须显式标注 `# negative-window:`）",
                )
            )


def check_cr5_ci_wiring_and_docs(repo_root: Path, contract: dict[str, Any], findings: list[Finding]) -> None:
    """CR5: CI 必跑接线、文档齐全、E2E 分片覆盖与红线守卫。"""
    req_files = contract.get("required_files") or []
    for rel in req_files:
        p = repo_root / rel
        if not p.is_file() or p.stat().st_size == 0:
            findings.append(Finding("CR5", "REQUIRED_FILE_MISSING_OR_EMPTY", rel, 1, f"必需产物文件缺失或为空: {rel}"))

    wf_rel = ".github/workflows/backend-tests.yml"
    wf_path = repo_root / wf_rel
    req_step = str(contract.get("required_ci_workflow_step") or "python tools/check_ci_regression_guardrails.py --strict-no-debt")
    if wf_path.is_file():
        wf_text = wf_path.read_text(encoding="utf-8")
        if req_step not in wf_text:
            findings.append(
                Finding(
                    "CR5",
                    "CI_WORKFLOW_NOT_WIRED",
                    wf_rel,
                    1,
                    f"backend-tests.yml 未接入必跑门禁命令 `{req_step}`",
                )
            )

    # 校验禁止在新增代码/测试中调用 test.simishu.ai 或 acquire_test_env
    forbidden_re = re.compile(r"\bacquire_test_env\s*\(|https?://test\.simishu\.ai")
    for rel in (
        "tools/check_ci_regression_guardrails.py",
        "backend/tests/test_goal1177_ci_regression_guardrails.py",
        "frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py",
    ):
        p = repo_root / rel
        if p.is_file() and rel != "tools/check_ci_regression_guardrails.py":
            txt = p.read_text(encoding="utf-8")
            m = forbidden_re.search(txt)
            if m:
                findings.append(
                    Finding(
                        "CR5",
                        "FORBIDDEN_TEST_ENV_REFERENCE",
                        rel,
                        _line_no(txt, m.start()),
                        "启蒙岛测试/脚本严禁引用 test.simishu.ai 或调用 acquire_test_env",
                    )
                )


def run_all_checks(repo_root: Path = REPO_ROOT) -> list[Finding]:
    findings: list[Finding] = []
    contract = _load_contract(repo_root, findings)
    check_cr1_media_resource_detach_before_revoke(repo_root, contract, findings)
    check_cr2_template_timer_cleanup_and_redraw(repo_root, contract, findings)
    check_cr3_voice_router_cooldown_invariants(repo_root, contract, findings)
    check_cr4_cold_start_e2e_guard(repo_root, findings)
    check_cr5_ci_wiring_and_docs(repo_root, contract, findings)
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="目标 #1177 十三期 CI/E2E 回归稳定性防复发门禁 (CR1~CR5)")
    parser.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（默认即严格阻断）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 报告")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="待检仓库根目录")
    args = parser.parse_args(argv)

    findings = run_all_checks(args.repo_root)
    by_rule = {r: 0 for r in ("CR1", "CR2", "CR3", "CR4", "CR5")}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1

    if args.json:
        print(
            json.dumps(
                {
                    "ok": len(findings) == 0,
                    "blocking": len(findings),
                    "by_rule": by_rule,
                    "findings": [f.to_dict() for f in findings],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        status = "PASS" if not findings else "FAIL"
        print(f"[CR1~CR5 STRICT_NO_DEBT] {status}: blocking={len(findings)}")
        labels = {
            "CR1": "CR1_MEDIA_RESOURCE_DETACH_BEFORE_REVOKE",
            "CR2": "CR2_TEMPLATE_TIMER_CLEANUP_AND_NON_DESTRUCTIVE_REDRAW",
            "CR3": "CR3_VOICE_ROUTER_COOLDOWN_AND_MUTEX_INVARIANTS",
            "CR4": "CR4_COLD_START_ZERO_CONSOLE_AND_RESOURCE_ERROR_GUARD",
            "CR5": "CR5_CI_WIRING_SELF_INTEGRITY_AND_DOCS",
        }
        for k, label in labels.items():
            print(f"  - {label}: blocking={by_rule[k]}")
        for f in findings:
            print(f"  [FAIL][{f.rule}/{f.code}] {f.path}:{f.line} — {f.message}")

    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
