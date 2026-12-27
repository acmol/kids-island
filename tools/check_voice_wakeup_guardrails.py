#!/usr/bin/env python3
"""目标 #944 小小AI启蒙岛 · 语音唤醒与 UI 状态防复发静态守卫（二期）。

针对 #878 之后仍漏出 #939（慢网 8s 超时回退旧 WS hello 帧致 1008 bad_frame 哑火及
standby 假绿灯 / #talk-layer 重复唤醒按钮 / 390×844 字幕胶囊截断）与全仓同构盲区
（voice.js 同构旧 hello 直连、supai-sdk-bridge.js 失败后 existing script 永久挂起），
落地 6 条确定性静态规则（V1~V6）：

  V1_NO_LEGACY_WS_HELLO_HANDSHAKE        — 禁止生产直连 /_supai/voice-call/ws 残留废弃 hello 帧或 onopen 假绿灯
  V2_SDK_SCRIPT_LOAD_RESILIENT           — 禁止 loadPlatformSdkScript 不可逆短超时降级与 existing 死脚本永久挂起
  V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON   — 禁止 standby 未连上 WS 前顶栏 #btn-call 呈绿色「通话开」
  V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER — 禁止 #talk-layer 弹窗出现重复 ID 或重复可见文案按钮
  V5_SUBTITLE_RAIL_MOBILE_NO_CLIP_STATIC — 禁止 640px 手机端 #subtitle-rail 单行 nowrap + 狭小 max-width 挤压截断
  V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC — 强制校验二期复盘、同构盲区清单与 #865 探针冷启动规范文档完整

执行模式：
- 默认（基线不扩张）：对 baseline 中显式记账的并行在途债务（如 #939）按 max_count 追踪，
  严禁扩张或新增任何其他同构违规；#939 合入后基线项自动转为 retired_debt。
- `--strict-no-debt`：零容忍严格模式，任何规则命中即非 0 退出。
"""
from __future__ import annotations

import argparse
import html.parser
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE_PATH = REPO_ROOT / "tools" / "voice_wakeup_baseline.json"

ALL_RULES = (
    "V1_NO_LEGACY_WS_HELLO_HANDSHAKE",
    "V2_SDK_SCRIPT_LOAD_RESILIENT",
    "V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON",
    "V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER",
    "V5_SUBTITLE_RAIL_MOBILE_NO_CLIP_STATIC",
    "V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC",
    "V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)


def _strip_js_comments(src: str) -> str:
    return _LINE_COMMENT_RE.sub(r"\1", _BLOCK_COMMENT_RE.sub("", src))


def _strip_css_comments(src: str) -> str:
    return _BLOCK_COMMENT_RE.sub("", src)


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


def _extract_function_body(src: str, func_pattern: str) -> str | None:
    m = re.search(func_pattern, src)
    if not m:
        return None
    brace_idx = src.find("{", m.end() - 1)
    if brace_idx < 0:
        return None
    return _extract_brace_block(src, brace_idx)


def _check_v1_no_legacy_ws_hello_handshake(root: Path) -> list[dict[str, Any]]:
    """V1：严禁前端生产路径直连 /_supai/voice-call/ws 发送旧版 hello 帧或 onopen 假绿灯。"""
    findings: list[dict[str, Any]] = []
    js_files: list[Path] = []
    app_js = root / "frontend" / "app.js"
    if app_js.is_file():
        js_files.append(app_js)
    js_dir = root / "frontend" / "js"
    if js_dir.is_dir():
        js_files.extend(sorted(js_dir.glob("*.js")))

    hello_call_start_re = re.compile(
        r"""ws\.send\s*\(\s*JSON\.stringify\s*\(\s*\{""",
    )
    direct_vcall_ws_re = re.compile(r"""/_supai/voice-call/ws""")
    onopen_start_re = re.compile(r"ws\.onopen\s*=\s*(?:function\s*)?\([^)]*\)\s*(?:=>)?\s*\{")
    fake_live_assign_re = re.compile(r"""(?:callActive\s*=\s*true|mode\s*=\s*["']tonglu_vcall["'])""")

    for path in js_files:
        rel = path.relative_to(root).as_posix()
        cleaned = _strip_js_comments(path.read_text("utf-8"))

        # 提取所有 ws.send(JSON.stringify({ ... })) 对象字面量，检查 type:"hello" 是否缺少 audio 或 tts/formats（废弃旧握手帧）
        legacy_hello_hits = 0
        for hm in hello_call_start_re.finditer(cleaned):
            obj_block = _extract_brace_block(cleaned, hm.end() - 1)
            if not re.search(r"""["']?type["']?\s*:\s*["']hello["']""", obj_block):
                continue
            has_audio = bool(re.search(r"""\baudio\s*:""", obj_block))
            has_tts_formats = bool(re.search(r"""\btts\s*:""", obj_block) and re.search(r"""\bformats\s*:""", obj_block))
            if not (has_audio and has_tts_formats):
                legacy_hello_hits += 1

        if legacy_hello_hits:
            # 允许显式仅在 window.__kidsCallMock 单元测试桩模式下运行（不得出现在生产 /_supai/voice-call/ws 路径）
            uses_real_platform_ws = bool(direct_vcall_ws_re.search(cleaned))
            mock_only_guarded = bool(
                re.search(r"""if\s*\(\s*!mock\b[^)]*\)\s*return""", cleaned)
                or (
                    re.search(r"""if\s*\(\s*mock\s*&&\s*typeof\s+mock\.getTicket""", cleaned)
                    and not re.search(r"""fetch\s*\(\s*(?:endpoints\.ticket|ticketPath|["']/_supai/voice-call/ticket["'])""", cleaned)
                )
            )
            if uses_real_platform_ws and not mock_only_guarded:
                findings.append(
                    {
                        "rule": "V1_NO_LEGACY_WS_HELLO_HANDSHAKE",
                        "debt_id": f"V1:legacy_ws_hello:{rel}",
                        "file": rel,
                        "count": legacy_hello_hits,
                        "detail": (
                            f"{rel} 生产直连 /_supai/voice-call/ws 仍残留缺失 audio/tts.formats 的废弃 WS hello 握手帧"
                            "（新版主平台服务端返回 1008 bad_frame 致语音哑火）"
                        ),
                    }
                )

        onopen_fake_hits = 0
        for om in onopen_start_re.finditer(cleaned):
            block = _extract_brace_block(cleaned, om.end() - 1)
            if fake_live_assign_re.search(block):
                onopen_fake_hits += 1
        if onopen_fake_hits:
            findings.append(
                {
                    "rule": "V1_NO_LEGACY_WS_HELLO_HANDSHAKE",
                    "debt_id": f"V1:ws_onopen_fake_live:{rel}",
                    "file": rel,
                    "count": onopen_fake_hits,
                    "detail": f"{rel} 在 ws.onopen 未收到服务端 ready 帧前即硬置 callActive=true / tonglu_vcall 假绿灯",
                }
            )
    return findings


def _check_v2_sdk_script_load_resilient(root: Path) -> list[dict[str, Any]]:
    """V2：禁止 loadPlatformSdkScript 存在不可逆短硬超时降级或 existing 死脚本永久挂起。"""
    findings: list[dict[str, Any]] = []
    bridge = root / "frontend" / "js" / "supai-sdk-bridge.js"
    if not bridge.is_file():
        return findings
    rel = bridge.relative_to(root).as_posix()
    cleaned = _strip_js_comments(bridge.read_text("utf-8"))
    body = _extract_function_body(cleaned, r"function\s+loadPlatformSdkScript\s*\([^)]*\)\s*\{")
    if not body:
        findings.append(
            {
                "rule": "V2_SDK_SCRIPT_LOAD_RESILIENT",
                "debt_id": f"V2:missing_loader:{rel}",
                "file": rel,
                "count": 1,
                "detail": f"{rel} 缺少 loadPlatformSdkScript() 定义",
            }
        )
        return findings

    # 1. 检测不可逆短硬超时：存在 <= 10000ms setTimeout(..., N) 且在 s.onload 里没有超时后迟到恢复/重初始化回调
    timeout_matches = re.findall(r"setTimeout\s*\([^;]{0,180}?,\s*(\d+)\s*\)", body)
    short_timeouts = [int(ms) for ms in timeout_matches if int(ms) <= 10000]
    has_late_recovery = bool(
        re.search(r"(?:onLateLoad|onSdkReady|lateReady|lateLoad|supai:sdk-ready|dispatchEvent|__kidsSupaiSdk|recover|reinit|_onLateSdkLoad)", cleaned)
        and re.search(r"settled", body)
        and re.search(r"s\.onload\s*=\s*\([^)]*\)\s*=>\s*\{[^}]*(?:if\s*\(\s*settled|onLateLoad|dispatchEvent|recover|reinit)", body, re.S)
    )
    if short_timeouts and not has_late_recovery:
        findings.append(
            {
                "rule": "V2_SDK_SCRIPT_LOAD_RESILIENT",
                "debt_id": f"V2:irreversible_short_timeout:{rel}",
                "file": rel,
                "count": len(short_timeouts),
                "detail": (
                    f"{rel} loadPlatformSdkScript() 存在短硬超时 {short_timeouts}ms 且超时后无迟到 onload 恢复接管路径，"
                    "慢网下会永久锁死 unavailable 并回退旧协议"
                ),
            }
        )

    # 2. 检测 if (existing) 分支：既未在失败/超时时移除死 <script>，又未对 existing 监听加超时兜底 -> 重试永久 hang 死
    existing_body = _extract_function_body(body, r"if\s*\(\s*existing\s*\)\s*\{")
    if existing_body:
        removes_failed_script = bool(
            re.search(r"\.remove\s*\(\s*\)|removeChild", body)
            or re.search(r"dataset\.supaiSdkState|dataset\.loadState|__sdkLoadPromise", body)
        )
        existing_has_timeout = bool(re.search(r"setTimeout", existing_body))
        if not removes_failed_script and not existing_has_timeout:
            findings.append(
                {
                    "rule": "V2_SDK_SCRIPT_LOAD_RESILIENT",
                    "debt_id": f"V2:existing_script_retry_hang:{rel}",
                    "file": rel,
                    "count": 1,
                    "detail": (
                        f"{rel} loadPlatformSdkScript() 的 if (existing) 分支既未清理失败/超时后的死 <script> 标签，"
                        "也无超时兜底，首次 503/断网后再次 init() 将永久挂起"
                    ),
                }
            )
    return findings


def _check_v3_no_standby_fake_green_call_button(root: Path) -> list[dict[str, Any]]:
    """V3：禁止 standby（未连上 WS）态下顶栏 #btn-call 默认或运行时渲染为绿色「通话开」。"""
    findings: list[dict[str, Any]] = []

    index_html = root / "frontend" / "index.html"
    if index_html.is_file():
        html_text = index_html.read_text("utf-8")
        m_btn = re.search(r'<button\b[^>]*\bid="btn-call"[^>]*>.*?</button>', html_text, re.S)
        if m_btn:
            snippet = m_btn.group(0)
            open_tag = snippet.split(">", 1)[0]
            has_static_on = bool(re.search(r'class="[^"]*\bon\b[^"]*"', open_tag))
            has_static_pressed = 'aria-pressed="true"' in open_tag
            has_static_open_label = ">通话开<" in snippet
            if has_static_on or has_static_pressed or has_static_open_label:
                findings.append(
                    {
                        "rule": "V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON",
                        "debt_id": "V3:html_static_green_btn_call:frontend/index.html",
                        "file": "frontend/index.html",
                        "count": 1,
                        "detail": (
                            "frontend/index.html 中 #btn-call 静态默认硬编码了绿色 on / aria-pressed='true' / 「通话开」，"
                            "未连上 WS 的初始与 standby 态即呈假绿灯"
                        ),
                    }
                )

    app_js = root / "frontend" / "app.js"
    if app_js.is_file():
        cleaned = _strip_js_comments(app_js.read_text("utf-8"))
        fn_body = _extract_function_body(cleaned, r"function\s+renderCallButton\s*\([^)]*\)\s*\{")
        if fn_body:
            # 检测：const on = !!vs.enabled && !isError && !isWarn（未排除 standby / connecting），或 else 兜底「通话开」
            naive_on = bool(
                re.search(r"const\s+on\s*=\s*!!vs\.enabled\s*&&\s*!isError\s*&&\s*!isWarn\s*;", fn_body)
            )
            standby_excluded = bool(
                re.search(r"""vs\.status\s*===\s*["']connected["']""", fn_body.split("dom.btnCall.classList.toggle(\"on\"", 1)[0])
                or re.search(r"""vs\.status\s*!==\s*["']standby["']""", fn_body)
                or re.search(r"""isStandby""", fn_body)
            )
            fallback_open_label = bool(re.search(r"""else\s+dom\.callLabel\.textContent\s*=\s*["']通话开["']""", fn_body))
            if (naive_on and not standby_excluded) or fallback_open_label:
                findings.append(
                    {
                        "rule": "V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON",
                        "debt_id": "V3:render_call_button_standby_green:frontend/app.js",
                        "file": "frontend/app.js",
                        "count": 1,
                        "detail": (
                            "frontend/app.js renderCallButton() 未将 standby 态排除出绿灯 on，"
                            "且 else 分支回退显示「通话开」，导致未连上 WS 即亮绿灯"
                        ),
                    }
                )
    return findings


class _TalkLayerButtonParser(html.parser.HTMLParser):
    """精准解析 #talk-layer 内所有按钮的 id、data-testid、hidden 与可见文案。"""

    def __init__(self) -> None:
        super().__init__()
        self._in_talk_layer = False
        self._talk_depth = 0
        self._cur_btn: dict[str, Any] | None = None
        self.buttons: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if not self._in_talk_layer:
            if attr_map.get("id") == "talk-layer":
                self._in_talk_layer = True
                self._talk_depth = 1
            return
        if tag not in ("input", "img", "br", "hr", "meta", "link", "path", "rect", "circle"):
            self._talk_depth += 1
        if tag == "button":
            self._cur_btn = {
                "id": attr_map.get("id") or "",
                "testid": attr_map.get("data-testid") or "",
                "hidden": "hidden" in attr_map,
                "text_parts": [],
            }

    def handle_endtag(self, tag: str) -> None:
        if not self._in_talk_layer:
            return
        if tag == "button" and self._cur_btn is not None:
            text = re.sub(r"\s+", " ", "".join(self._cur_btn["text_parts"])).strip()
            self.buttons.append(
                {
                    "id": self._cur_btn["id"],
                    "testid": self._cur_btn["testid"],
                    "hidden": self._cur_btn["hidden"],
                    "text": text,
                }
            )
            self._cur_btn = None
        if tag not in ("input", "img", "br", "hr", "meta", "link", "path", "rect", "circle"):
            self._talk_depth -= 1
            if self._talk_depth <= 0:
                self._in_talk_layer = False

    def handle_data(self, data: str) -> None:
        if self._cur_btn is not None:
            self._cur_btn["text_parts"].append(data)


def _check_v4_no_duplicate_wake_button_in_talk_layer(root: Path) -> list[dict[str, Any]]:
    """V4：严禁 #talk-layer 弹窗内存在重复 ID 或重复可见文案的操作按钮（如双「重新叫醒小助手」）。"""
    findings: list[dict[str, Any]] = []
    index_html = root / "frontend" / "index.html"
    if not index_html.is_file():
        return findings
    parser = _TalkLayerButtonParser()
    parser.feed(index_html.read_text("utf-8"))

    id_counts: dict[str, int] = {}
    text_counts: dict[str, list[dict[str, Any]]] = {}
    for btn in parser.buttons:
        if btn["id"]:
            id_counts[btn["id"]] = id_counts.get(btn["id"], 0) + 1
        if not btn["hidden"] and btn["text"]:
            text_counts.setdefault(btn["text"], []).append(btn)

    for bid, cnt in sorted(id_counts.items()):
        if cnt > 1:
            findings.append(
                {
                    "rule": "V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER",
                    "debt_id": f"V4:duplicate_button_id:frontend/index.html:{bid}",
                    "file": "frontend/index.html",
                    "count": cnt,
                    "detail": f"#talk-layer 弹窗内存在 {cnt} 个重复按钮 id={bid!r}",
                }
            )
    for label, items in sorted(text_counts.items()):
        if len(items) > 1:
            refs = ", ".join(x["id"] or x["testid"] or "<unnamed>" for x in items)
            findings.append(
                {
                    "rule": "V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER",
                    "debt_id": f"V4:duplicate_button_text:frontend/index.html:{label}",
                    "file": "frontend/index.html",
                    "count": len(items),
                    "detail": f"#talk-layer 弹窗内同时出现 {len(items)} 个相同文案按钮「{label}」（{refs}）",
                }
            )
    return findings


def _check_v5_subtitle_rail_mobile_no_clip_static(root: Path) -> list[dict[str, Any]]:
    """V5：禁止 640px 手机端 #subtitle-rail .subtitle-meta 单行 nowrap + 狭小 max-width 挤压截断。"""
    findings: list[dict[str, Any]] = []
    css_path = root / "frontend" / "styles.css"
    if not css_path.is_file():
        return findings
    cleaned = _strip_css_comments(css_path.read_text("utf-8"))

    # 检查基础 .subtitle-meta 是否有 flex-wrap: nowrap
    base_meta_m = re.search(r"\.subtitle-meta\s*\{([^}]*)\}", cleaned)
    base_nowrap = bool(base_meta_m and re.search(r"flex-wrap\s*:\s*nowrap", base_meta_m.group(1)))

    # 检查 @media (max-width: 640px) 块内是否允许换行或隐藏非关键项，同时检查 .assistant-pill max-width 是否被压死 <= 120px
    mobile_blocks: list[str] = []
    for m in re.finditer(r"@media\s*\([^)]*max-width\s*:\s*640px[^)]*\)\s*\{", cleaned):
        mobile_blocks.append(_extract_brace_block(cleaned, m.end() - 1))
    mobile_css = "\n".join(mobile_blocks)

    mobile_allows_wrap = bool(re.search(r"\.subtitle-meta\s*\{[^}]*flex-wrap\s*:\s*wrap", mobile_css, re.S))
    mobile_hides_secondary_chip = bool(
        re.search(r"\.(?:mood-chip|audio-chip|mic-level-meter)[^{]*\{[^}]*display\s*:\s*none", mobile_css, re.S)
    )
    pill_max_m = re.search(r"\.assistant-pill\s*\{[^}]*max-width\s*:\s*(\d+)px", mobile_css, re.S)
    pill_max_px = int(pill_max_m.group(1)) if pill_max_m else None

    if base_nowrap and not mobile_allows_wrap and not mobile_hides_secondary_chip and (pill_max_px is None or pill_max_px <= 120):
        findings.append(
            {
                "rule": "V5_SUBTITLE_RAIL_MOBILE_NO_CLIP_STATIC",
                "debt_id": "V5:subtitle_meta_640_nowrap_squeeze:frontend/styles.css",
                "file": "frontend/styles.css",
                "count": 1,
                "detail": (
                    "frontend/styles.css 在 640px 手机端 .subtitle-meta 保持单行 nowrap 且 5 胶囊同列挤压"
                    f"（.assistant-pill max-width={pill_max_px}px），报错态会把「未找到麦克风」截断成「● 未..」"
                ),
            }
        )
    return findings


def _check_v6_docs_and_probe_spec(root: Path) -> list[dict[str, Any]]:
    """V6：校验二期深度复盘、同构盲区清单与 #865 探针冷启动窗口配合规范已完整落盘。"""
    findings: list[dict[str, Any]] = []
    guide = root / "docs" / "voice-wakeup-cross-repo-guide.md"
    if not guide.is_file():
        findings.append(
            {
                "rule": "V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC",
                "debt_id": "V6:missing_doc:docs/voice-wakeup-cross-repo-guide.md",
                "file": "docs/voice-wakeup-cross-repo-guide.md",
                "count": 1,
                "detail": "缺少跨仓语音规范文档 docs/voice-wakeup-cross-repo-guide.md",
            }
        )
    else:
        text = guide.read_text("utf-8")
        required_tokens = (
            "#707",
            "#812",
            "#837",
            "#847",
            "#878",
            "#939",
            "#944",
            "1008",
            "bad_frame",
            "voice.js",
            "loadPlatformSdkScript",
            "site_voice_e2e_probe.py",
            "冷启动",
            "standby",
            "subtitle-rail",
            "acquire_test_env",
            "test.simishu.ai",
        )
        missing = [t for t in required_tokens if t not in text]
        if missing:
            findings.append(
                {
                    "rule": "V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC",
                    "debt_id": "V6:guide_missing_v2_tokens:docs/voice-wakeup-cross-repo-guide.md",
                    "file": "docs/voice-wakeup-cross-repo-guide.md",
                    "count": len(missing),
                    "detail": f"docs/voice-wakeup-cross-repo-guide.md 缺少二期关键条目: {', '.join(missing)}",
                }
            )

    for rel in (
        "docs/history/goal-944-voice-wakeup-guardrails-v2/design.md",
        "docs/acceptance/goal-944-voice-wakeup-guardrails-v2.md",
    ):
        if not (root / rel).is_file():
            findings.append(
                {
                    "rule": "V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC",
                    "debt_id": f"V6:missing_doc:{rel}",
                    "file": rel,
                    "count": 1,
                    "detail": f"缺少目标 #944 配套文档 {rel}",
                }
            )
    return findings


def _check_v7_midcall_uplink_stall_and_track_ended_guard(root: Path) -> list[dict[str, Any]]:
    """V7（目标 #947）：严禁 _pollVoiceHealth 只检查 uplinkFrames===0 而放过中途断流或 trackReadyState==='ended'。"""
    findings: list[dict[str, Any]] = []
    bridge = root / "frontend" / "js" / "supai-sdk-bridge.js"
    if not bridge.is_file():
        return findings
    rel = bridge.relative_to(root).as_posix()
    cleaned = _strip_js_comments(bridge.read_text("utf-8"))
    if not re.search(r"class\s+SupaiSdkBridge\b", cleaned) and not re.search(r"_pollVoiceHealth\s*\(", cleaned):
        return findings
    body = _extract_function_body(cleaned, r"_pollVoiceHealth\s*\([^)]*\)\s*\{")
    if not body:
        findings.append(
            {
                "rule": "V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD",
                "debt_id": f"V7:missing_poll_voice_health:{rel}",
                "file": rel,
                "count": 1,
                "detail": f"{rel} 缺少 _pollVoiceHealth() 健康监测实现",
            }
        )
        return findings

    checks_track_ended = bool(re.search(r"""trackReadyState\s*===\s*["']ended["']""", body))
    checks_midcall_growth = bool(
        re.search(r"_lastUplinkFrames", body)
        and re.search(r"uplinkStallWarnMs", body)
        and re.search(r"""uplink_stalled_midcall""", body)
    )
    checks_sdk_stalled = bool(re.search(r"""diag\.uplinkStalled""", body))
    if not checks_track_ended:
        findings.append(
            {
                "rule": "V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD",
                "debt_id": f"V7:missing_track_ended_check:{rel}",
                "file": rel,
                "count": 1,
                "detail": f"{rel} _pollVoiceHealth() 未检测 eng.trackReadyState === 'ended'，中途采音停止后仍会假绿灯",
            }
        )
    if not checks_midcall_growth:
        findings.append(
            {
                "rule": "V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD",
                "debt_id": f"V7:missing_midcall_frame_growth_check:{rel}",
                "file": rel,
                "count": 1,
                "detail": f"{rel} _pollVoiceHealth() 缺少 uplinkFrames > 0 后的增量停滞检测（uplinkStallWarnMs / uplink_stalled_midcall）",
            }
        )
    if not checks_sdk_stalled:
        findings.append(
            {
                "rule": "V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD",
                "debt_id": f"V7:missing_sdk_stalled_propagation:{rel}",
                "file": rel,
                "count": 1,
                "detail": f"{rel} _pollVoiceHealth() 未透传 diag.uplinkStalled 断流状态",
            }
        )
    return findings


RULE_CHECKERS = {
    "V1_NO_LEGACY_WS_HELLO_HANDSHAKE": _check_v1_no_legacy_ws_hello_handshake,
    "V2_SDK_SCRIPT_LOAD_RESILIENT": _check_v2_sdk_script_load_resilient,
    "V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON": _check_v3_no_standby_fake_green_call_button,
    "V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER": _check_v4_no_duplicate_wake_button_in_talk_layer,
    "V5_SUBTITLE_RAIL_MOBILE_NO_CLIP_STATIC": _check_v5_subtitle_rail_mobile_no_clip_static,
    "V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC": _check_v6_docs_and_probe_spec,
    "V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD": _check_v7_midcall_uplink_stall_and_track_ended_guard,
}


def load_baseline(baseline_path: Path | None = None) -> dict[str, dict[str, dict[str, Any]]]:
    if baseline_path is None or not baseline_path.is_file():
        return {}
    raw = json.loads(baseline_path.read_text("utf-8"))
    rules_map: dict[str, dict[str, dict[str, Any]]] = {}
    for rule_name, entries in (raw.get("rules") or {}).items():
        by_id: dict[str, dict[str, Any]] = {}
        for item in entries:
            by_id[str(item["id"])] = dict(item)
        rules_map[rule_name] = by_id
    return rules_map


def evaluate_guardrails(
    root: Path = REPO_ROOT,
    *,
    baseline_path: Path | None = DEFAULT_BASELINE_PATH,
    strict_no_debt: bool = False,
    rules: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    selected = tuple(rules) if rules else ALL_RULES
    for r in selected:
        if r not in RULE_CHECKERS:
            raise ValueError(f"未知规则: {r}")

    baseline = {} if strict_no_debt else load_baseline(baseline_path)
    blocking: list[dict[str, Any]] = []
    tracked_debt: list[dict[str, Any]] = []
    retired_debt: list[dict[str, Any]] = []
    per_rule: dict[str, dict[str, int]] = {}

    for rule_name in selected:
        findings = RULE_CHECKERS[rule_name](root)
        bl_entries = baseline.get(rule_name, {})
        seen_ids: set[str] = set()
        r_block = r_track = r_retire = 0

        for f in findings:
            did = f["debt_id"]
            seen_ids.add(did)
            cnt = int(f.get("count", 1))
            if strict_no_debt or did not in bl_entries:
                blocking.append({**f, "status": "strict_violation" if strict_no_debt else "new_violation"})
                r_block += 1
            else:
                max_cnt = int(bl_entries[did].get("max_count", 1))
                if cnt > max_cnt:
                    blocking.append({**f, "status": "debt_expanded", "max_count": max_cnt})
                    r_block += 1
                else:
                    tracked_debt.append({**f, "status": "tracked_debt", "owner_goal": bl_entries[did].get("owner_goal", "")})
                    r_track += 1

        if not strict_no_debt:
            for did, meta in sorted(bl_entries.items()):
                if did not in seen_ids:
                    retired_debt.append(
                        {"rule": rule_name, "debt_id": did, "status": "retired_debt", "owner_goal": meta.get("owner_goal", "")}
                    )
                    r_retire += 1

        per_rule[rule_name] = {
            "blocking": r_block,
            "tracked_debt": r_track,
            "retired_debt": r_retire,
        }

    return {
        "ok": len(blocking) == 0,
        "strict_no_debt": strict_no_debt,
        "rules_checked": list(selected),
        "summary": {
            "blocking_count": len(blocking),
            "tracked_debt_count": len(tracked_debt),
            "retired_debt_count": len(retired_debt),
        },
        "per_rule": per_rule,
        "blocking": blocking,
        "tracked_debt": tracked_debt,
        "retired_debt": retired_debt,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛 · 语音唤醒与 UI 防复发静态守卫（#944）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE_PATH, help="基线债表 JSON 路径")
    parser.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线）")
    parser.add_argument("--rules", type=str, default="", help="仅执行逗号分隔的规则名")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出完整报告")
    args = parser.parse_args(argv)

    selected_rules: list[str] | None = None
    if args.rules.strip():
        selected_rules = [x.strip() for x in args.rules.split(",") if x.strip()]
        unknown = [x for x in selected_rules if x not in RULE_CHECKERS]
        if unknown:
            print(f"ERROR: 未知规则 {unknown}，可选：{list(ALL_RULES)}", file=sys.stderr)
            return 2

    report = evaluate_guardrails(
        args.root.resolve(),
        baseline_path=args.baseline,
        strict_no_debt=args.strict_no_debt,
        rules=selected_rules,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        mode = "STRICT" if args.strict_no_debt else "BASELINE"
        s = report["summary"]
        print(
            f"[voice-wakeup-guardrails:{mode}] ok={report['ok']} "
            f"blocking={s['blocking_count']} tracked_debt={s['tracked_debt_count']} retired_debt={s['retired_debt_count']}"
        )
        for item in report["blocking"]:
            print(f"  [BLOCK:{item['status']}] {item['debt_id']} -> {item['detail']}")
        for item in report["tracked_debt"]:
            print(f"  [TRACKED:{item.get('owner_goal', '')}] {item['debt_id']} -> {item['detail']}")
        for item in report["retired_debt"]:
            print(f"  [RETIRED:{item.get('owner_goal', '')}] {item['debt_id']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
