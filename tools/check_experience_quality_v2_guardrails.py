#!/usr/bin/env python3
"""小小AI启蒙岛体验质量与交互状态防复发守卫二期（目标 #979 / #980 · E7~E10 严格零债务）。

在一期 #924（E1~E6）之后，2026-12-28 v66 活体巡检（#975）仍在快速迭代 #960/#962/#971/#972
后捕获 #977 的 5 项共性前端状态与双视口体验缺陷。本守卫以严格零债务（0 blocking）模式
直接封堵其背后的 4 类结构性盲区，并在目标 #980 完成 3 项盲区加固：
- 所有 E7~E10 受检目标文件均通过 ``_require_file()`` 强制存在性校验（缺失/重命名即阻断，严禁 ``is_file()`` 静默跳过）；
- 提供 ``discover_mount_cue_templates()`` 动态扫描全仓 ``templates_src/*.src.html`` 中全部调用 ``mountCue(`` 的模板，
  供后端单测与双视口 Playwright 护栏共同锁死 100% 覆盖（当前共 14 个模板，新增漏配即自动打红）。

- E7 (``E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE``):
  封闭 P1-2（#btn-call 从关麦态重开停在 standby 需点两次）：
  强制 ``voice-call-client.js`` / ``supai-sdk-bridge.js`` / ``app.js`` 统一维护
  ``kids-island:call-enabled`` 与 ``kids-island:vcall-disabled`` 双键单一真源，
  ``disconnect("disabled")`` 同步置 ``enabled=false``，``toggle()`` 覆盖 ``disabled``，
  ``connect()`` 在 ``delegated_to_sdk`` 且 ``this.enabled`` 时主动拉起 ``setVoiceEnabled(true)``，
  ``setVoiceEnabled(true)`` 在调用 ``startVoice`` 前即时清除 ``voiceExplicitOff=false``。
- E8 (``E8_VOICE_OFF_SUBTITLE_SEMANTICS``):
  封闭 P2-3（关麦态底部字幕残留站点助手误导文案）：
  强制 ``assistant-status.js`` 在显式关麦态优先输出「自动语音播报」而非「正在叫醒小助手/小助手准备好了」；
  ``app.js`` 的 ``startAssistantWarmup()`` 在显式关麦态跳过 ``markWaking``；
  ``platform-tts.js`` 不得再出现含糊的「正在准备语音…」。
- E9 (``E9_STAGE_HOME_NAVIGATION_CONTRACT``):
  封闭 P2-4（进课后顶栏缺少返回首页入口）：
  强制 ``frontend/index.html`` 提供语义化按钮 ``#btn-home`` 与 ``#brand-home-chip``；
  ``stage.js`` 与 ``app.js`` 联动 ``onStageKindChange`` / ``syncHomeButtonUi`` 与点击回首页；
  ``styles.css`` 保障桌面/手机热区下限（>=48px / >=44px，运行时 E2E 容差下限 43.5px）。
- E10 (``E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC``):
  封闭 P2-2（手机 390×844 右下胶囊遮挡按钮）与 P2-5（toast/SDK 浮层遮挡家长看板保存状态）：
  强制 ``templates_src/kit.js`` 关麦态胶囊展示文案紧凑（<=6 字，禁回退「通话已关·点此重开」）；
  ``templates_src/science_lab.src.html`` 非 ``phys-mode`` 窄屏保持 ``flex-wrap:wrap``；
  ``app.js`` 同步 ``body.parent-open``；``styles.css`` 强制 ``.toast`` 设 ``pointer-events:none``、
  家长抽屉开启时 ``body.parent-open .toast`` 避让且压低平台 SDK 注入浮层层级至 ``.layer`` 之下。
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

ALL_RULES = (
    "E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE",
    "E8_VOICE_OFF_SUBTITLE_SEMANTICS",
    "E9_STAGE_HOME_NAVIGATION_CONTRACT",
    "E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC",
)

# 每条规则必检的目标文件清单（目标 #980：严禁 is_file() 静默跳过，任一文件缺失或移动即阻断）
RULE_REQUIRED_FILES: dict[str, tuple[str, ...]] = {
    "E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE": (
        "frontend/js/voice-call-client.js",
        "frontend/js/supai-sdk-bridge.js",
        "frontend/app.js",
    ),
    "E8_VOICE_OFF_SUBTITLE_SEMANTICS": (
        "frontend/js/assistant-status.js",
        "frontend/app.js",
        "frontend/js/platform-tts.js",
    ),
    "E9_STAGE_HOME_NAVIGATION_CONTRACT": (
        "frontend/index.html",
        "frontend/app.js",
        "frontend/js/stage.js",
        "frontend/styles.css",
    ),
    "E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC": (
        "templates_src/kit.js",
        "templates_src/science_lab.src.html",
        "frontend/app.js",
        "frontend/styles.css",
    ),
}

MOUNT_CUE_CALL_RE = re.compile(r"\bmountCue\s*\(")


def discover_mount_cue_templates(root: Path = REPO_ROOT) -> list[str]:
    """动态扫描 templates_src/*.src.html 中全部调用 mountCue( 的课程模板名（按字母序返回）。"""
    tpl_dir = root / "templates_src"
    if not tpl_dir.is_dir():
        raise FileNotFoundError(f"缺少模板源码目录：{tpl_dir}")
    names: list[str] = []
    for src_file in sorted(tpl_dir.glob("*.src.html")):
        if MOUNT_CUE_CALL_RE.search(src_file.read_text("utf-8")):
            names.append(src_file.name.removesuffix(".src.html"))
    return names


@dataclass
class Finding:
    rule: str
    debt_id: str
    path: str
    line: int
    message: str


def _line_no(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _extract_braced_block(text: str, start_brace_idx: int) -> str:
    """从 `{` 位置起按花括号深度提取完整代码块。"""
    if start_brace_idx < 0 or start_brace_idx >= len(text) or text[start_brace_idx] != "{":
        return ""
    depth = 0
    for idx in range(start_brace_idx, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace_idx : idx + 1]
    return text[start_brace_idx:]


def _extract_fn_body(text: str, pattern: str) -> tuple[int, str]:
    m = re.search(pattern, text)
    if not m:
        return -1, ""
    brace_idx = text.find("{", m.end() - 1)
    if brace_idx < 0:
        return -1, ""
    return m.start(), _extract_braced_block(text, brace_idx)


def _require_file(
    root: Path,
    rel_path: str,
    *,
    rule: str,
    rule_code: str,
    findings: list[Finding],
) -> str | None:
    """读取必检目标文件；若文件缺失或被移动，立即记录阻断 Finding 而非静默跳过（#980）。"""
    target = root / rel_path
    if not target.is_file():
        findings.append(
            Finding(
                rule=rule,
                debt_id=f"{rule_code}:missing:{rel_path}",
                path=rel_path,
                line=1,
                message=f"缺少必检目标文件 {rel_path}（禁止静默跳过；如文件已移动或重命名，请同步更新护栏检查路径）",
            )
        )
        return None
    return target.read_text("utf-8")


def check_e7_voice_state_single_source_and_toggle(root: Path) -> list[Finding]:
    """E7：语音通话关麦/重开状态机与双键持久化单一真源守卫（#977 P1-2）。"""
    findings: list[Finding] = []
    rule = "E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE"

    src = _require_file(root, "frontend/js/voice-call-client.js", rule=rule, rule_code="E7", findings=findings)
    if src is not None:
        if "kids-island:vcall-disabled" not in src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:voice_call_client:missing_disabled_storage_key",
                    path="frontend/js/voice-call-client.js",
                    line=1,
                    message="voice-call-client.js 未声明/同步 kids-island:vcall-disabled，存在双键状态漂移风险（P1-2）",
                )
            )
        pos, read_body = _extract_fn_body(src, r"function\s+readPreference\s*\([^)]*\)\s*\{")
        if not read_body or not re.search(r"DISABLED_STORAGE_KEY|vcall-disabled", read_body):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:voice_call_client:read_preference_ignores_vcall_disabled",
                    path="frontend/js/voice-call-client.js",
                    line=_line_no(src, pos) if pos >= 0 else 1,
                    message="voice-call-client.js readPreference() 未读取 vcall-disabled 键，无法兜底双键不一致",
                )
            )
        pos, save_body = _extract_fn_body(src, r"function\s+savePreference\s*\([^)]*\)\s*\{")
        if not save_body or not re.search(r"DISABLED_STORAGE_KEY|vcall-disabled", save_body):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:voice_call_client:save_preference_single_key_only",
                    path="frontend/js/voice-call-client.js",
                    line=_line_no(src, pos) if pos >= 0 else 1,
                    message="voice-call-client.js savePreference() 未同步写入 call-enabled 与 vcall-disabled 双键",
                )
            )
        pos, toggle_body = _extract_fn_body(src, r"async\s+toggle\s*\([^)]*\)\s*\{")
        if not toggle_body or not re.search(r'this\.status\s*===\s*["\']disabled["\']', toggle_body):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:voice_call_client:toggle_missing_disabled_branch",
                    path="frontend/js/voice-call-client.js",
                    line=_line_no(src, pos) if pos >= 0 else 1,
                    message="voice-call-client.js toggle() 未将 status === 'disabled' 纳入强制开启集合，会导致关麦重开需点两次",
                )
            )
        pos, disc_body = _extract_fn_body(src, r"disconnect\s*\([^)]*\)\s*\{")
        if not disc_body or not re.search(r'nextStatus\s*===\s*["\']disabled["\'][^;\n]*this\.enabled\s*=\s*false', disc_body):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:voice_call_client:disconnect_disabled_stale_enabled",
                    path="frontend/js/voice-call-client.js",
                    line=_line_no(src, pos) if pos >= 0 else 1,
                    message="voice-call-client.js disconnect('disabled') 未同步置 this.enabled = false",
                )
            )
        del_m = re.search(r'call\.reason\s*===\s*["\']delegated_to_sdk["\']([\s\S]{0,600})', src)
        if not del_m or "setVoiceEnabled(true)" not in del_m.group(1):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:voice_call_client:delegated_to_sdk_no_start_voice",
                    path="frontend/js/voice-call-client.js",
                    line=_line_no(src, del_m.start()) if del_m else 1,
                    message="voice-call-client.js connect() 在 delegated_to_sdk 分支未主动调用 supaiSdk.setVoiceEnabled(true)，会卡在 standby",
                )
            )

    ssrc = _require_file(root, "frontend/js/supai-sdk-bridge.js", rule=rule, rule_code="E7", findings=findings)
    if ssrc is not None:
        pos, set_body = _extract_fn_body(ssrc, r"async\s+setVoiceEnabled\s*\([^)]*\)\s*\{")
        if not set_body:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:sdk_bridge:missing_set_voice_enabled",
                    path="frontend/js/supai-sdk-bridge.js",
                    line=1,
                    message="supai-sdk-bridge.js 缺少 async setVoiceEnabled() 方法，无法验证 voiceExplicitOff 清理时序",
                )
            )
        else:
            start_idx = set_body.find("startVoice(")
            clear_idx = set_body.find("this.state.voiceExplicitOff = false")
            if clear_idx < 0 or (start_idx >= 0 and clear_idx > start_idx):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="E7:sdk_bridge:voice_explicit_off_not_cleared_before_start",
                        path="frontend/js/supai-sdk-bridge.js",
                        line=_line_no(ssrc, pos) if pos >= 0 else 1,
                        message="supai-sdk-bridge.js setVoiceEnabled(true) 未在调用 startVoice() 前即时清除 voiceExplicitOff = false",
                    )
                )

    asrc = _require_file(root, "frontend/app.js", rule=rule, rule_code="E7", findings=findings)
    if asrc is not None:
        btn_m = re.search(r"if\s*\(\s*dom\.btnCall\s*\)\s*\{([\s\S]{0,2200})", asrc)
        if not btn_m:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:app_js:missing_btn_call_handler",
                    path="frontend/app.js",
                    line=1,
                    message="frontend/app.js 缺少 if (dom.btnCall) 点击事件绑定，无法保障语音按钮双键同步",
                )
            )
        else:
            bbody = btn_m.group(1)
            if not (
                'storageSet("kids-island:call-enabled", "1")' in bbody
                and 'storageSet("kids-island:vcall-disabled", "0")' in bbody
                and 'curVc.status === "disabled"' in bbody
            ):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="E7:app_js:btn_call_handler_incomplete_dual_key_sync",
                        path="frontend/app.js",
                        line=_line_no(asrc, btn_m.start()),
                        message="frontend/app.js #btn-call 点击处理未在开启前同步双键或未判定 curVc.status === 'disabled'",
                    )
                )
        req_m = re.search(r'name\s*===\s*["\']voice\.request_call["\']([\s\S]{0,600})', asrc)
        if not req_m:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E7:app_js:missing_request_call_handler",
                    path="frontend/app.js",
                    line=1,
                    message="frontend/app.js 缺少 voice.request_call 回调处理，无法保障课程胶囊重开同步双键",
                )
            )
        else:
            rbody = req_m.group(1)
            if not (
                'storageSet("kids-island:call-enabled", "1")' in rbody
                and 'storageSet("kids-island:vcall-disabled", "0")' in rbody
            ):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="E7:app_js:request_call_missing_dual_key_sync",
                        path="frontend/app.js",
                        line=_line_no(asrc, req_m.start()),
                        message="frontend/app.js voice.request_call 回调未同步清除双存储键",
                    )
                )

    return findings


def check_e8_voice_off_subtitle_semantics(root: Path) -> list[Finding]:
    """E8：关麦态底部字幕与助手状态语义净化守卫（#977 P2-3）。"""
    findings: list[Finding] = []
    rule = "E8_VOICE_OFF_SUBTITLE_SEMANTICS"

    src = _require_file(root, "frontend/js/assistant-status.js", rule=rule, rule_code="E8", findings=findings)
    if src is not None:
        has_off_branch = bool(
            re.search(r"isExplicitVoiceOff", src)
            and re.search(r'assistantLabel\s*=\s*["\']自动语音播报["\']', src)
        )
        if not has_off_branch:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E8:assistant_status:missing_explicit_voice_off_label",
                    path="frontend/js/assistant-status.js",
                    line=1,
                    message="assistant-status.js 缺少显式关麦态优先分支（应展示「自动语音播报」而非站点助手状态）",
                )
            )
        else:
            # 确认显式关麦态判断位于 waking/connecting 之前，避免启动时抢占为「正在叫醒小助手…」
            off_pos = src.find('this.state.assistantLabel = "自动语音播报"')
            wake_pos = src.find('this.state.assistantLabel = slow ? "叫醒有点慢…"')
            if wake_pos >= 0 and off_pos > wake_pos:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="E8:assistant_status:voice_off_after_waking_branch",
                        path="frontend/js/assistant-status.js",
                        line=_line_no(src, off_pos),
                        message="assistant-status.js 显式关麦态分支排在 waking 分支之后，关麦启动仍会泄露「正在叫醒小助手」",
                    )
                )

    asrc = _require_file(root, "frontend/app.js", rule=rule, rule_code="E8", findings=findings)
    if asrc is not None:
        pos, warm_body = _extract_fn_body(asrc, r"function\s+startAssistantWarmup\s*\([^)]*\)\s*\{")
        if warm_body and "markWaking(" in warm_body:
            if "isVoiceCallExplicitlyOff()" not in warm_body:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="E8:app_js:warmup_unconditional_mark_waking",
                        path="frontend/app.js",
                        line=_line_no(asrc, pos) if pos >= 0 else 1,
                        message="frontend/app.js startAssistantWarmup() 未按 isVoiceCallExplicitlyOff() 守卫，关麦启动会误显「正在叫醒小助手」",
                    )
                )

    tsrc = _require_file(root, "frontend/js/platform-tts.js", rule=rule, rule_code="E8", findings=findings)
    if tsrc is not None:
        bad_m = re.search(r"正在准备语音", tsrc)
        if bad_m:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E8:platform_tts:ambiguous_preparing_voice_copy",
                    path="frontend/js/platform-tts.js",
                    line=_line_no(tsrc, bad_m.start()),
                    message="frontend/js/platform-tts.js 仍包含含糊文案「正在准备语音…」，应明确为「自动语音加载中…」",
                )
            )

    return findings


def check_e9_stage_home_navigation_contract(root: Path) -> list[Finding]:
    """E9：课程舞台顶栏返回首页核心导航契约守卫（#977 P2-4）。"""
    findings: list[Finding] = []
    rule = "E9_STAGE_HOME_NAVIGATION_CONTRACT"

    hsrc = _require_file(root, "frontend/index.html", rule=rule, rule_code="E9", findings=findings)
    if hsrc is not None:
        if not re.search(r'<button[^>]*id="btn-home"[^>]*data-testid="btn-home"', hsrc):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E9:index_html:missing_btn_home_button",
                    path="frontend/index.html",
                    line=1,
                    message='frontend/index.html 顶栏缺少语义化返回首页按钮 <button id="btn-home" data-testid="btn-home">',
                )
            )
        if 'data-testid="brand-home-chip"' not in hsrc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E9:index_html:missing_brand_home_chip",
                    path="frontend/index.html",
                    line=1,
                    message='frontend/index.html 缺少进课态回首页徽标 data-testid="brand-home-chip"',
                )
            )

    asrc = _require_file(root, "frontend/app.js", rule=rule, rule_code="E9", findings=findings)
    if asrc is not None:
        if "function syncHomeButtonUi(" not in asrc or "if (dom.btnHome)" not in asrc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E9:app_js:missing_btn_home_wiring",
                    path="frontend/app.js",
                    line=1,
                    message="frontend/app.js 缺少 syncHomeButtonUi() 或 #btn-home 点击回首页事件绑定",
                )
            )

    stsrc = _require_file(root, "frontend/js/stage.js", rule=rule, rule_code="E9", findings=findings)
    if stsrc is not None:
        if "onStageKindChange" not in stsrc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E9:stage_js:missing_stage_kind_change_hook",
                    path="frontend/js/stage.js",
                    line=1,
                    message="frontend/js/stage.js 缺少 onStageKindChange 回调，无法同步进课/首页顶栏返回入口",
                )
            )

    csrc = _require_file(root, "frontend/styles.css", rule=rule, rule_code="E9", findings=findings)
    if csrc is not None:
        if ".brand-home-btn" not in csrc or not re.search(r"\.brand-home-btn\s*\{[^}]*min-height\s*:\s*(?:4[4-9]|[5-9]\d)px", csrc):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E9:styles_css:brand_home_btn_missing_hotzone",
                    path="frontend/styles.css",
                    line=1,
                    message="frontend/styles.css .brand-home-btn 缺少 >=44px 热区声明",
                )
            )

    return findings


def check_e10_overlay_zindex_and_mobile_collision_static(root: Path) -> list[Finding]:
    """E10：手机端胶囊防遮挡与全局浮层（toast / SDK 浮层）分层避让静态守卫（#977 P2-2 & P2-5）。"""
    findings: list[Finding] = []
    rule = "E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC"

    # 1. kit.js 关麦胶囊文案必须保持紧凑（严禁退化回 9 字超长「通话已关·点此重开」）
    ksrc = _require_file(root, "templates_src/kit.js", rule=rule, rule_code="E10", findings=findings)
    if ksrc is not None:
        bad_m = re.search(r'txt\.textContent\s*=\s*[^;\n]*通话已关·点此重开', ksrc)
        if bad_m:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:kit_js:bloated_off_capsule_text",
                    path="templates_src/kit.js",
                    line=_line_no(ksrc, bad_m.start()),
                    message="templates_src/kit.js 关麦态胶囊文案退化为过长的「通话已关·点此重开」，390px 竖屏易遮挡实验按钮（P2-2）",
                )
            )
        cue_m = re.search(r'txt\.textContent\s*=\s*on\s*\?\s*labelText\s*:\s*["\']([^"\']+)["\']', ksrc)
        if cue_m and len(cue_m.group(1)) > 6:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:kit_js:off_capsule_text_too_long",
                    path="templates_src/kit.js",
                    line=_line_no(ksrc, cue_m.start()),
                    message=f"templates_src/kit.js 关麦态胶囊展示文案过长（{cue_m.group(1)!r}，{len(cue_m.group(1))} 字 > 6 字上限）",
                )
            )

    # 2. science_lab.src.html 非 phys-mode 窄屏必须允许 .lab-bar / .lab-actions 安全换行
    slsrc = _require_file(root, "templates_src/science_lab.src.html", rule=rule, rule_code="E10", findings=findings)
    if slsrc is not None:
        if not (
            re.search(r"body:not\(\.phys-mode\)\s*\.lab-bar\s*\{[^}]*flex-wrap\s*:\s*wrap", slsrc)
            and re.search(r"body:not\(\.phys-mode\)\s*\.lab-actions\s*\{[^}]*flex-wrap\s*:\s*wrap", slsrc)
        ):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:science_lab:missing_narrow_wrap_guard",
                    path="templates_src/science_lab.src.html",
                    line=1,
                    message="templates_src/science_lab.src.html 缺少非 phys-mode 窄屏 .lab-bar/.lab-actions 的 flex-wrap:wrap 保护（P2-2）",
                )
            )

    # 3. app.js 必须同步 body.parent-open 类名以供浮层避让
    asrc = _require_file(root, "frontend/app.js", rule=rule, rule_code="E10", findings=findings)
    if asrc is not None:
        if 'classList.toggle("parent-open"' not in asrc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:app_js:missing_parent_open_body_class",
                    path="frontend/app.js",
                    line=1,
                    message='frontend/app.js 缺少 document.body.classList.toggle("parent-open", ...) 同步，浮层无法感知家长抽屉开启（P2-5）',
                )
            )

    # 4. styles.css .toast 不得拦截点击、家长开启时须避让、且压低 SDK 注入浮层 z-index < .layer
    csrc = _require_file(root, "frontend/styles.css", rule=rule, rule_code="E10", findings=findings)
    if csrc is not None:
        toast_m = re.search(r"(?:^|\n)\.toast\s*\{([^}]*)\}", csrc)
        if not toast_m or not re.search(r"pointer-events\s*:\s*none", toast_m.group(1)):
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:styles_css:toast_missing_pointer_events_none",
                    path="frontend/styles.css",
                    line=_line_no(csrc, toast_m.start()) if toast_m else 1,
                    message="frontend/styles.css .toast 缺少 pointer-events: none，会拦截下方控件交互（P2-5）",
                )
            )
        if "body.parent-open .toast" not in csrc:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:styles_css:missing_parent_open_toast_dodge",
                    path="frontend/styles.css",
                    line=1,
                    message="frontend/styles.css 缺少 body.parent-open .toast 避让规则（P2-5）",
                )
            )

        layer_m = re.search(r"(?:^|\n)\.layer\s*\{([^}]*)\}", csrc)
        layer_z = None
        if layer_m:
            zm = re.search(r"z-index\s*:\s*(\d+)", layer_m.group(1))
            if zm:
                layer_z = int(zm.group(1))

        sdk_m = re.search(r"body\.parent-open\s+\[id\*=[\"']supai-voice[\"'][\s\S]{0,400}?\{([^}]*)\}", csrc)
        if not sdk_m:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E10:styles_css:missing_parent_open_sdk_toast_z_cap",
                    path="frontend/styles.css",
                    line=1,
                    message="frontend/styles.css 缺少家长抽屉开启时压低平台 SDK 注入浮层 z-index 的规则（P2-5）",
                )
            )
        else:
            sz_m = re.search(r"z-index\s*:\s*(\d+)", sdk_m.group(1))
            if not sz_m or (layer_z is not None and int(sz_m.group(1)) >= layer_z):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="E10:styles_css:sdk_toast_z_not_below_layer",
                        path="frontend/styles.css",
                        line=_line_no(csrc, sdk_m.start()),
                        message=f"frontend/styles.css 家长抽屉开启时 SDK 浮层 z-index 必须严格低于 .layer ({layer_z})",
                    )
                )

    return findings


RULE_RUNNERS = {
    "E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE": check_e7_voice_state_single_source_and_toggle,
    "E8_VOICE_OFF_SUBTITLE_SEMANTICS": check_e8_voice_off_subtitle_semantics,
    "E9_STAGE_HOME_NAVIGATION_CONTRACT": check_e9_stage_home_navigation_contract,
    "E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC": check_e10_overlay_zindex_and_mobile_collision_static,
}


def evaluate_guardrails(
    root: Path = REPO_ROOT,
    *,
    rules: tuple[str, ...] | list[str] = ALL_RULES,
) -> dict[str, Any]:
    """严格零债务执行 E7~E10 二期静态护栏。"""
    selected = [r for r in rules if r in RULE_RUNNERS]
    all_findings: list[Finding] = []
    for rule in selected:
        all_findings.extend(RULE_RUNNERS[rule](root))

    blocking = [asdict(f) for f in all_findings]
    per_rule = {
        rule: {"blocking": sum(1 for x in blocking if x["rule"] == rule)}
        for rule in selected
    }
    return {
        "ok": len(blocking) == 0,
        "strict_no_debt": True,
        "root": str(root.resolve()),
        "rules_checked": selected,
        "summary": {
            "blocking_count": len(blocking),
        },
        "per_rule": per_rule,
        "blocking": blocking,
    }


def _print_human(report: dict[str, Any]) -> None:
    status = "PASS" if report["ok"] else "FAIL"
    print(f"[experience-quality-v2-guardrails] {status} | mode=STRICT (零债务 E7~E10)")
    print(f"  blocking={report['summary']['blocking_count']}")
    for rule, stats in report["per_rule"].items():
        print(f"  - {rule}: blocking={stats['blocking']}")
    if report["blocking"]:
        print("\n[BLOCKING VIOLATIONS]")
        for item in report["blocking"]:
            print(f"  ✗ [{item['rule']}] {item['path']}:{item['line']} id={item['debt_id']} -> {item['message']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛体验质量与交互状态防复发守卫二期（E7~E10）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--rules", type=str, default="", help="仅运行指定规则（逗号分隔）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    if args.rules.strip():
        req_rules = [r.strip() for r in args.rules.split(",") if r.strip()]
        unknown = [r for r in req_rules if r not in RULE_RUNNERS]
        if unknown:
            print(f"未知规则：{unknown}，可选：{list(ALL_RULES)}", file=sys.stderr)
            return 2
        selected: tuple[str, ...] | list[str] = req_rules
    else:
        selected = ALL_RULES

    report = evaluate_guardrails(args.root, rules=selected)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
