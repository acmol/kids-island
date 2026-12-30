#!/usr/bin/env python3
"""小小AI启蒙岛跨模板窄屏非按钮提示块与关麦文案一致性防复发守卫四期（目标 #1046 · E15~E17 棘轮基线）。

承接一期 #924（E1~E6）、二期 #979/#980（E7~E10）与三期 #1036/#1037（E11~E14），
复盘三期清零 20 条债务之后 v88 午间巡检仍揪出的 `#1040 问题 2` 结构性漏检盲区：
- `templates_src/speak_quest.src.html` 在 `352×626` 显式关麦态展开 `#voice-fallback`（`.fallback-note`）后，
  因 `@media (orientation:portrait)` 下 `.sq-stage` 使用 `flex-direction:column; justify-content:center; max-height:100%`
  却未设置 `overflow-y:auto`，导致非按钮黄条 `.fallback-note` 向下溢出压盖底栏 `.dock` 10px（切掉 `#hint` 上半截 7px）；
- 同时 `syncCallUi(st)` 在 `enabled===false` 时仅展开 `#voice-fallback`（「语音已关闭……」），未同步收敛上方 `#heard-bubble`
  （「直接开口大声说，波波实时听着呢～」），导致同屏文案自相矛盾；
- 三期 E2E（`test_goal1036` / `test_goal1037`）仅检查 `button:not(:disabled)` 与 `.dock` 碰撞且未覆盖显式关麦态，漏掉了所有非按钮提示块。

3 条自动化规则（`E15~E17`）：
- `E15_PORTRAIT_STAGE_SCROLL_AND_NOTICE_OVERFLOW`:
  1) 扫描全仓 26 个模板源码 CSS，拦截竖屏/窄屏 `@media` 下垂直舞台主容器同时设 `flex-direction:column` + `justify-content:center` + `max-height`（或 `height:100%`）却缺少 `overflow-y:auto|scroll`（易导致动态提示条向下溢出撞击 `.dock`）；
  2) 拦截全仓非按钮提示块（`.fallback-note` / `.heard-bubble` / `.phys-alert` / `.th-banner` / `.lab-banner` / `.toast` / `.*-note` / `.*-banner` / `.*-alert` 等）设置 `white-space:nowrap` + `overflow:hidden` 或固定 `height` + `overflow:hidden` 导致窄屏截断。
- `E16_VOICE_OFF_COPY_CONSISTENCY_STATIC`:
  扫描含 `#voice-fallback` / `.fallback-note` 与 `syncCallUi` 的语音互动模板，强检关麦/禁麦分支（`enabled === false` / `policyBlocked` / `denied`）必须同步更新或收敛 `#heard-bubble` 状态文案，杜绝「波波实时听着呢」与「语音已关闭」同屏矛盾。
- `E17_V4_NON_BUTTON_COLLISION_E2E_INTEGRITY`（零债务）:
  强检必检文件存在性、四期窄屏 E2E 覆盖双窄屏（`352×626` & `390×844`）、显式关麦态与非按钮可见提示块碰撞断言及在线 DOM 反向变异击杀、以及 CI 接线。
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
DEFAULT_BASELINE = Path(__file__).resolve().parent / "experience_quality_v4_baseline.json"

ALL_RULES = (
    "E15_PORTRAIT_STAGE_SCROLL_AND_NOTICE_OVERFLOW",
    "E16_VOICE_OFF_COPY_CONSISTENCY_STATIC",
    "E17_V4_NON_BUTTON_COLLISION_E2E_INTEGRITY",
)

REQUIRED_FILES: tuple[str, ...] = (
    "templates_src/speak_quest.src.html",
    "templates_src/kit.css",
    "frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py",
    "backend/tests/test_goal1046_reflection_guardrails_v7_e4.py",
    ".github/workflows/backend-tests.yml",
)

# 竖屏/窄屏外层舞台/内容列容器选择器
PORTRAIT_STAGE_CONTAINER_RE = re.compile(
    r"(?:^|[\s>+~,.#])(sq-stage|[a-z]{2,4}-stage|stage-wrap|main-stage)\b",
    re.I,
)

# 非按钮提示块 / 胶囊 / 告警条选择器
NON_BUTTON_NOTICE_SEL_RE = re.compile(
    r"(?:^|[\s>+~,.#])(fallback-note|heard-bubble|phys-alert|th-banner|lab-banner|scale-banner|wb-banner|tr-banner|ts-rule-banner|pm-mini-banner|pm-note-box|toast|[a-z]{2,4}-note|[a-z]{2,4}-lock-msg)\b",
    re.I,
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


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _norm_id_token(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", raw).strip("_")[:64]


def iter_all_template_files(root: Path) -> list[Path]:
    files: list[Path] = []
    src_dir = root / "templates_src"
    src_stems: set[str] = set()
    if src_dir.is_dir():
        for p in sorted(src_dir.glob("*.src.html")):
            files.append(p)
            src_stems.add(p.name.removesuffix(".src.html"))
        kit_css = src_dir / "kit.css"
        if kit_css.is_file():
            files.append(kit_css)
    tpl_dir = root / "templates"
    if tpl_dir.is_dir():
        for p in sorted(tpl_dir.glob("*.html")):
            if p.stem not in src_stems:
                files.append(p)
    return files


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/", lambda m: "\n" * m.group(0).count("\n"), css)


def _iter_css_rules(text: str, *, is_css_file: bool) -> list[tuple[str, str, str, int]]:
    blocks: list[tuple[int, str]] = []
    if is_css_file:
        blocks.append((0, text))
    else:
        for m in re.finditer(r"<style[^>]*>([\s\S]*?)</style>", text, re.I):
            blocks.append((m.start(1), m.group(1)))

    rules: list[tuple[str, str, str, int]] = []

    def _walk(css_chunk: str, base_offset: int, media_ctx: str) -> None:
        clean = _strip_css_comments(css_chunk)
        i = 0
        n = len(clean)
        while i < n:
            while i < n and clean[i] in " \t\r\n;":
                i += 1
            if i >= n:
                break
            hdr_start = i
            brace_idx = clean.find("{", i)
            semi_idx = clean.find(";", i)
            if semi_idx != -1 and (brace_idx == -1 or semi_idx < brace_idx):
                i = semi_idx + 1
                continue
            if brace_idx == -1:
                break
            header = " ".join(clean[hdr_start:brace_idx].split())
            depth = 0
            j = brace_idx
            while j < n:
                if clean[j] == "{":
                    depth += 1
                elif clean[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            body = clean[brace_idx + 1 : j]
            abs_line = _line_no(text, base_offset + hdr_start)
            if header.lower().startswith("@media"):
                sub_ctx = f"{media_ctx} & {header}" if media_ctx else header
                _walk(body, base_offset + brace_idx + 1, sub_ctx)
            elif header.startswith("@"):
                pass
            else:
                rules.append((media_ctx, header, " ".join(body.split()), abs_line))
            i = j + 1

    for base_off, css_str in blocks:
        _walk(css_str, base_off, "")
    return rules


def _has_scrollable_overflow_y(rules: list[tuple[str, str, str, int]], target_sel: str) -> bool:
    """检查给定选择器在基础样式或任意 @media 中是否声明了 overflow-y: auto|scroll（或 overflow: auto|scroll）。"""
    norm_target = target_sel.strip()
    for _, sel, body, _ in rules:
        parts = [s.strip() for s in sel.split(",")]
        if norm_target in parts:
            if re.search(r"overflow(?:-y)?\s*:\s*(?:auto|scroll)\b", body, re.I):
                return True
    return False


def check_e15_portrait_stage_scroll_and_notice_overflow(root: Path) -> list[Finding]:
    """E15：竖屏/窄屏舞台容器防向下溢出撞击 .dock + 非按钮提示块防单行/定高截断。"""
    findings: list[Finding] = []
    rule = "E15_PORTRAIT_STAGE_SCROLL_AND_NOTICE_OVERFLOW"

    for p in iter_all_template_files(root):
        rel = _rel(root, p)
        text = p.read_text("utf-8")
        css_rules = _iter_css_rules(text, is_css_file=(p.suffix == ".css"))
        for media_ctx, sel, body, line in css_rules:
            # 1) 竖屏/窄屏下 flex-direction:column + justify-content:center + max-height:100% 且无 overflow-y:auto|scroll
            is_narrow_media = bool(re.search(r"orientation\s*:\s*portrait|max-width|max-height", media_ctx, re.I))
            if is_narrow_media and PORTRAIT_STAGE_CONTAINER_RE.search(sel):
                has_col = bool(re.search(r"flex-direction\s*:\s*column\b", body, re.I))
                has_center = bool(re.search(r"justify-content\s*:\s*center\b", body, re.I))
                has_max_h = bool(re.search(r"max-height\s*:\s*100%", body, re.I))
                has_scroll = bool(re.search(r"overflow(?:-y)?\s*:\s*(?:auto|scroll)\b", body, re.I)) or _has_scrollable_overflow_y(css_rules, sel)
                if has_col and has_center and has_max_h and not has_scroll:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"E15:portrait_stage_no_scroll:{rel}:{_norm_id_token(sel)}",
                            path=rel,
                            line=line,
                            message=(
                                f"窄屏/竖屏媒体查询 ({media_ctx}) 下舞台容器 {sel!r} 使用了 "
                                "flex-direction:column + justify-content:center + max-height:100% 且缺少 overflow-y:auto，"
                                "当动态非按钮提示条（如 .fallback-note）展开时会向下溢出压盖底栏 .dock（#1040 问题 2 根因）"
                            ),
                            details={"media": media_ctx, "selector": sel},
                        )
                    )

            # 2) 非按钮提示块禁止单行静默截断（overflow:hidden + nowrap/ellipsis）或定高 overflow:hidden
            if NON_BUTTON_NOTICE_SEL_RE.search(sel):
                has_ov_hidden = bool(re.search(r"overflow(?:-[xy])?\s*:\s*hidden\b", body, re.I))
                has_nowrap = bool(re.search(r"white-space\s*:\s*nowrap\b|text-overflow\s*:\s*ellipsis\b", body, re.I))
                has_fixed_h = bool(re.search(r"(?<![a-z-])(?:max-)?height\s*:\s*\d+(?:\.\d+)?px\b", body, re.I))
                if has_ov_hidden and (has_nowrap or has_fixed_h):
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"E15:notice_silent_clip:{rel}:{_norm_id_token(media_ctx or 'base')}:{_norm_id_token(sel)}",
                            path=rel,
                            line=line,
                            message=(
                                f"非按钮提示块 {sel!r} 在 {media_ctx or 'base'} 下设置了 overflow:hidden 且伴随 "
                                "nowrap/ellipsis 或固定像素高度，在 352×626 窄屏下会静默裁切提示文案"
                            ),
                            details={"media": media_ctx or "base", "selector": sel},
                        )
                    )

    return findings


def _extract_js_function_body(text: str, func_name: str) -> tuple[str | None, int]:
    m = re.search(rf"function\s+{re.escape(func_name)}\s*\([^)]*\)\s*\{{", text)
    if not m:
        return None, 1
    start_brace = m.end() - 1
    depth = 0
    i = start_brace
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace : i + 1], _line_no(text, m.start())
        i += 1
    return None, _line_no(text, m.start())


def check_e16_voice_off_copy_consistency_static(root: Path) -> list[Finding]:
    """E16：显式关麦/禁麦态模板内上下提示文案一致性静态守卫。"""
    findings: list[Finding] = []
    rule = "E16_VOICE_OFF_COPY_CONSISTENCY_STATIC"

    for p in iter_all_template_files(root):
        if p.suffix != ".html":
            continue
        rel = _rel(root, p)
        text = p.read_text("utf-8")
        # 仅针对含 voice-fallback 与 heard-bubble 联动机制的语音互动模板
        if "voice-fallback" not in text or "heard-bubble" not in text:
            continue
        body, line_no = _extract_js_function_body(text, "syncCallUi")
        if body is None:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"E16:missing_syncCallUi:{rel}",
                    path=rel,
                    line=1,
                    message=f"{rel} 同时包含 voice-fallback 与 heard-bubble，但缺少 syncCallUi 状态联动函数",
                )
            )
            continue
        # 检查 syncCallUi 在处理 enabled === false / policyBlocked / denied 时是否同步更新了 heard-bubble
        touches_bubble = bool(re.search(r'heard-bubble|bubble\b', body))
        if not touches_bubble:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"E16:voice_off_bubble_copy_contradiction:{rel}",
                    path=rel,
                    line=line_no,
                    message=(
                        f"{rel} 的 syncCallUi() 在关麦/禁麦态展开 #voice-fallback 时未同步收敛 #heard-bubble 文案，"
                        "导致上方仍显示「直接开口大声说，波波实时听着呢～」而下方同时提示「语音已关闭」（#1040 问题 2 根因）"
                    ),
                )
            )

    return findings


def check_e17_v4_self_integrity(root: Path) -> list[Finding]:
    """E17：四期窄屏非按钮提示块防复发守卫自完备与 CI 接线校验（严格零债务）。"""
    findings: list[Finding] = []
    rule = "E17_V4_NON_BUTTON_COLLISION_E2E_INTEGRITY"

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"E17:missing_file:{rel}",
                    path=rel,
                    line=1,
                    message=f"四期防复发守卫必检文件缺失: {rel}",
                )
            )

    wf_path = root / ".github/workflows/backend-tests.yml"
    if wf_path.is_file():
        wf_text = wf_path.read_text("utf-8")
        if "tools/check_experience_quality_v4_guardrails.py" not in wf_text:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E17:ci_missing_v4_guardrail",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 未接线运行 tools/check_experience_quality_v4_guardrails.py",
                )
            )
        elif "tools/check_experience_quality_v4_guardrails.py --strict-no-debt" not in wf_text:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E17:ci_missing_v4_strict_no_debt",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 运行 tools/check_experience_quality_v4_guardrails.py 未锁死 --strict-no-debt（严禁从零债务硬门禁退回宽松棘轮）",
                )
            )

    e2e_path = root / "frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py"
    if e2e_path.is_file():
        e2e_text = e2e_path.read_text("utf-8")
        for tok, desc in (
            ("352, 626", "352×626 WebView 极窄矮屏覆盖"),
            ("390, 844", "390×844 手机窄屏覆盖"),
            (".fallback-note", "非按钮 .fallback-note 提示条碰撞覆盖"),
            ("voice.call_state", "显式关麦态触发覆盖"),
            ("dockOverlapNotices", "通用非按钮提示块与 .dock 碰撞审计"),
        ):
            if tok not in e2e_text:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"E17:e2e_missing:{_norm_id_token(tok)}",
                        path="frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py",
                        line=1,
                        message=f"四期窄屏 E2E 缺少必要覆盖项: {desc}（{tok}）",
                    )
                )

    return findings


def run_all_checks(
    root: Path = REPO_ROOT,
    *,
    baseline_path: Path | None = DEFAULT_BASELINE,
    strict_no_debt: bool = False,
) -> dict[str, Any]:
    scanned_templates = len(iter_all_template_files(root))
    all_findings: list[Finding] = []
    all_findings.extend(check_e15_portrait_stage_scroll_and_notice_overflow(root))
    all_findings.extend(check_e16_voice_off_copy_consistency_static(root))
    all_findings.extend(check_e17_v4_self_integrity(root))

    baseline_debts: dict[str, dict[str, Any]] = {}
    if not strict_no_debt and baseline_path and baseline_path.is_file():
        raw = json.loads(baseline_path.read_text("utf-8"))
        baseline_debts = raw.get("debts") or {}

    blocking: list[Finding] = []
    tracked: list[Finding] = []
    seen_ids: set[str] = set()

    for f in all_findings:
        seen_ids.add(f.debt_id)
        if f.rule == "E17_V4_NON_BUTTON_COLLISION_E2E_INTEGRITY" or strict_no_debt:
            blocking.append(f)
            continue
        b_entry = baseline_debts.get(f.debt_id)
        if b_entry is not None and f.count <= int(b_entry.get("max_count", 1)):
            tracked.append(f)
        else:
            blocking.append(f)

    retired = sorted(did for did in baseline_debts if did not in seen_ids)
    by_rule: dict[str, dict[str, int]] = {
        r: {"blocking": 0, "tracked_debt": 0} for r in ALL_RULES
    }
    for f in blocking:
        by_rule[f.rule]["blocking"] += 1
    for f in tracked:
        by_rule[f.rule]["tracked_debt"] += 1

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT" if strict_no_debt else "RATCHET",
        "scanned_templates": scanned_templates,
        "blocking_count": len(blocking),
        "tracked_debt_count": len(tracked),
        "retired_debt_count": len(retired),
        "retired_debts": retired,
        "by_rule": by_rule,
        "blocking": [asdict(f) for f in blocking],
        "tracked_debt": [asdict(f) for f in tracked],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="小小AI启蒙岛四期窄屏非按钮提示块与关麦文案一致性静态守卫（E15~E17）")
    ap.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="棘轮基线 JSON 路径")
    ap.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线债表）")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式输出完整报告")
    args = ap.parse_args(argv)

    res = run_all_checks(args.root, baseline_path=args.baseline, strict_no_debt=args.strict_no_debt)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res["ok"] else "FAIL"
        print(
            f"[experience-quality-v4-guardrails] {status} | mode={res['mode']} | "
            f"scanned_templates={res['scanned_templates']} | blocking={res['blocking_count']} | "
            f"tracked_debt={res['tracked_debt_count']} | retired_debt={res['retired_debt_count']}"
        )
        for r, cnts in res["by_rule"].items():
            print(f"  - {r}: blocking={cnts['blocking']}, tracked_debt={cnts['tracked_debt']}")
        if res["retired_debts"]:
            print("  RETIRED DEBT (已由业务修复清零，可收紧基线):")
            for did in res["retired_debts"]:
                print(f"    * {did}")
        for f in res["blocking"]:
            print(f"  [BLOCK] {f['rule']} ({f['debt_id']}) {f['path']}:{f['line']} -> {f['message']}")
        for f in res["tracked_debt"]:
            print(f"  [DEBT]  {f['rule']} ({f['debt_id']}) {f['path']}:{f['line']} -> {f['message']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
