#!/usr/bin/env python3
"""小小AI启蒙岛双视口与窄屏满载/深嵌套体验防复发守卫三期（目标 #1036 · E11~E14 棘轮基线）。

承接一期 #924（E1~E6）与二期 #979/#980（E7~E10），复盘其后在 `block_maze` 连续漏出的两次窄屏故障
（#930 左右转积木无字只显色块、#1034 窄屏 352×626 下两层重复嵌套后 #program 及 #badge-text/#hint 截断），
将全仓 26 个模板的 4 类窄屏结构性反模式永久锁死在 CI 门禁中：

- E11 (`E11_NARROW_INTERACTIVE_HEIGHT_TRAP`):
  拦截核心交互/编程/阅读/作答容器硬编码过紧 `max-height`（固定 <160px / <28vh / clamp 下限 <140px 或中值 <30vh）
  以及对核心阅读/作答面板设置不可滚动 `overflow:hidden` 导致窄矮屏（352×626）深嵌套/满载内容被静默裁切。
- E12 (`E12_TEXT_SILENT_TRUNCATION_STATIC`):
  拦截全仓模板与 `kit.css` 中标题/徽章/题干/提示条（`.badge`/`#badge-text`/`.hint`/`#hint`/`.er-book-title`/`.hm-guide-text` 等）
  设置 `overflow:hidden` + `white-space:nowrap`/`text-overflow:ellipsis` 导致 352px 窄屏长标题/提示静默截断。
- E13 (`E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY`):
  封闭 #930 根因与同类回归：①拦截 `@media` 手机窄屏下对语义文本/按钮标签设置 `display:none`/`font-size:0`/`visibility:hidden`；
  ②拦截把移动端字库易缺失的裸罕见 Unicode 符号（`↰↱⬆◀▶✎⤴` 等）作为唯一按钮/积木文案（无中文、无字母数字、无内联 SVG）；
  ③锁死 `block_maze.src.html` 的 `BLK_ICON_SVG` 内联 SVG + `.blk-lbl` 中文标签防回退契约。
- E14 (`E14_V3_GUARDRAIL_SELF_INTEGRITY`):
  沿用 #980 教训，严格零债务：①通过 `_require_file()` 强制校验全部必检文件存在性（禁止静默跳过）；
  ②校验三期窄屏 E2E 覆盖 `352×626` 与 `390×844` 双窄屏视口与 `maze-g3-cond-01` 深嵌套验证；
  ③校验 `.github/workflows/backend-tests.yml` 已接线执行本三期静态守卫。

运行模式：
- 默认模式（棘轮基线不扩张）：对照 `tools/experience_quality_v3_baseline.json`，允许存量债务减少或归零
  （归零项标记 `RETIRED DEBT` 不误红 CI），严禁任何新增违规或单条计数扩张；支持在 `#1034` 并行修复合入前后均保持 CI 全绿。
- `--strict-no-debt` 模式：忽略基线债表，要求 E11~E14 全部严格 0 债务。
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
DEFAULT_BASELINE = Path(__file__).resolve().parent / "experience_quality_v3_baseline.json"

ALL_RULES = (
    "E11_NARROW_INTERACTIVE_HEIGHT_TRAP",
    "E12_TEXT_SILENT_TRUNCATION_STATIC",
    "E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY",
    "E14_V3_GUARDRAIL_SELF_INTEGRITY",
)

# 必检文件清单（缺失即阻断，严禁 is_file() 静默跳过）
REQUIRED_FILES: tuple[str, ...] = (
    "templates_src/kit.css",
    "templates_src/block_maze.src.html",
    "tools/e2e_shards.py",
    "frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py",
    ".github/workflows/backend-tests.yml",
)

# E11：核心交互/代码/阅读容器选择器关键词（排除纯图形/SVG/装饰/单元格）
E11_INTERACTIVE_SEL_RE = re.compile(
    r"(?:^|[\s>+~,.#\[])(program|fn-body|code[-_]?area|workspace|editor|sentences|er-sentences|er-body|phys-body|phys-panel|magic-card|answer[-_]?box|input[-_]?area|block[-_]?tray|hg-pocket)\b",
    re.I,
)
E11_EXCLUDE_GRAPHIC_SEL_RE = re.compile(
    r"\b(svg|canvas|img|deco|cloud|meadow|tank|dot|icon|badge|cell|bobo|confetti)\b",
    re.I,
)
E11_OVERFLOW_HIDDEN_TARGET_RE = re.compile(
    r"(?:^|[\s>+~,.#])(er-body|phys-body|magic-card|program|fn-body|workspace|er-sentences|answer[-_]?box)\b",
    re.I,
)

# E12：标题/徽章/提示条选择器（窄屏无换行截断高危）
E12_TEXT_BAR_SEL_RE = re.compile(
    r"(?:^|[\s>+~,.#])(badge|badge-text|hint|prompt|book-title|er-book-title|guide-text|hm-guide-text|subtitle|banner|tip)\b",
    re.I,
)
E12_EXCLUDE_SEL_RE = re.compile(r"\b(token-badge|list-pill|hud-pill|feedback)\b", re.I)

# E13：移动端字库易缺失的裸罕见 Unicode 箭头/符号
FRAGILE_UNICODE_CHARS = "↰↱↲↳↵↶↷↺↻⬆⬇⬅➡◀▶▲▼◂▸✎⤴"
FRAGILE_UNICODE_ONLY_STR_RE = re.compile(
    rf"""(?P<q>['"])(?P<val>[\s{re.escape(FRAGILE_UNICODE_CHARS)}]+)(?P=q)"""
)
ARROW_MAP_BARE_RE = re.compile(
    r"""(?:var|let|const)\s+ARROW\s*=\s*\{[^}]{0,120}[↰↱⬆][^}]{0,120}\}"""
)
CSS_HIDE_TEXT_RE = re.compile(
    r"""(?:display\s*:\s*none|font-size\s*:\s*0(?:px|rem|em|%)?(?:\s*!important)?(?:\s*;|\s*$)|visibility\s*:\s*hidden|text-indent\s*:\s*-\d{3,}px)""",
    re.I,
)
# @media 中隐藏以下纯视觉动画/装饰不算“隐藏按钮/语义文本”
E13_HIDE_EXEMPT_SEL_RE = re.compile(
    r"""(?:\.deco|\.cloud|\.meadow|\.vc-bars|\.confetti|\.spark|::before|::after|\.dock\b)""",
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


def iter_all_template_files(root: Path) -> list[Path]:
    """发现全仓所有待检模板源码文件（templates_src/*.src.html + kit.css + 独立未编译 templates/*.html）。"""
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
    """保持换行数不变地抹掉 /* ... */ 注释，确保行号精确。"""
    return re.sub(r"/\*[\s\S]*?\*/", lambda m: "\n" * m.group(0).count("\n"), css)


def _iter_css_rules(text: str, *, is_css_file: bool) -> list[tuple[str, str, str, int]]:
    """从 HTML `<style>` 或纯 CSS 文件中解析全部 (media_ctx, selector, decl_body, line_no)。"""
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
            # Find matching closing brace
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
                # @keyframes / @font-face / @supports 等跳过规则体扫描
                pass
            else:
                rules.append((media_ctx, header, " ".join(body.split()), abs_line))
            i = j + 1

    for base_off, css_str in blocks:
        _walk(css_str, base_off, "")
    return rules


def _parse_tight_max_height(val: str) -> str | None:
    """判定 max-height 值是否属于窄屏过紧高度陷阱；若命中返回简短原因，否则返回 None。"""
    v = val.strip().lower().replace("!important", "").strip()
    if v in {"none", "100%", "100vh", "100dvh", "auto", "fit-content", "max-content", "unset"}:
        return None
    # 1) clamp(lo, mid, hi)
    cm = re.match(r"^clamp\(\s*([^,]+),\s*([^,]+),\s*([^)]+)\)$", v)
    if cm:
        lo_s, mid_s, hi_s = cm.group(1).strip(), cm.group(2).strip(), cm.group(3).strip()
        lo_px = re.match(r"^(\d+(?:\.\d+)?)px$", lo_s)
        mid_vh = re.match(r"^(\d+(?:\.\d+)?)d?vh$", mid_s)
        hi_px = re.match(r"^(\d+(?:\.\d+)?)px$", hi_s)
        if lo_px and float(lo_px.group(1)) < 140:
            return f"clamp 下限 {lo_s} < 140px"
        if mid_vh and float(mid_vh.group(1)) < 30:
            return f"clamp 视口占比 {mid_s} < 30vh"
        if hi_px and float(hi_px.group(1)) < 180:
            return f"clamp 上限 {hi_s} < 180px"
        return None
    # 2) 固定 px
    pm = re.match(r"^(\d+(?:\.\d+)?)px$", v)
    if pm and float(pm.group(1)) < 160:
        return f"固定像素 {v} < 160px"
    # 3) 固定 vh/dvh
    vm = re.match(r"^(\d+(?:\.\d+)?)d?vh$", v)
    if vm and float(vm.group(1)) < 28:
        return f"视口高度占比 {v} < 28vh"
    return None


def _norm_id_token(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", raw).strip("_")[:64]


def check_e11_narrow_interactive_height_trap(root: Path) -> list[Finding]:
    """E11：核心交互/编程/阅读容器过紧 max-height 与不可滚 overflow:hidden 陷阱守卫。"""
    findings: list[Finding] = []
    rule = "E11_NARROW_INTERACTIVE_HEIGHT_TRAP"

    for p in iter_all_template_files(root):
        rel = _rel(root, p)
        text = p.read_text("utf-8")
        css_rules = _iter_css_rules(text, is_css_file=(p.suffix == ".css"))
        for media_ctx, sel, body, line in css_rules:
            if E11_EXCLUDE_GRAPHIC_SEL_RE.search(sel):
                continue
            # 1) 核心交互容器过紧 max-height
            if E11_INTERACTIVE_SEL_RE.search(sel):
                for mh_m in re.finditer(r"(?<![a-z-])max-height\s*:\s*([^;]+)", body, re.I):
                    mh_val = mh_m.group(1).strip()
                    reason = _parse_tight_max_height(mh_val)
                    if reason:
                        ctx_tag = _norm_id_token(media_ctx) if media_ctx else "base"
                        sel_tag = _norm_id_token(sel)
                        findings.append(
                            Finding(
                                rule=rule,
                                debt_id=f"E11:max_height:{rel}:{ctx_tag}:{sel_tag}",
                                path=rel,
                                line=line,
                                message=(
                                    f"核心交互容器 `{sel}`（{media_ctx or '默认'}）声明过紧 "
                                    f"`max-height:{mh_val}`（{reason}），在 352×626 窄矮屏满载/深嵌套下极易截断内容"
                                ),
                                details={"media": media_ctx, "selector": sel, "max_height": mh_val, "reason": reason},
                            )
                        )
            # 2) 核心阅读/作答容器直接 overflow:hidden（无滚动容错）
            if E11_OVERFLOW_HIDDEN_TARGET_RE.search(sel):
                if re.search(r"(?<![a-z-])overflow(?:-y)?\s*:\s*hidden\b", body, re.I):
                    ctx_tag = _norm_id_token(media_ctx) if media_ctx else "base"
                    sel_tag = _norm_id_token(sel)
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"E11:overflow_hidden:{rel}:{ctx_tag}:{sel_tag}",
                            path=rel,
                            line=line,
                            message=(
                                f"核心交互/内容容器 `{sel}`（{media_ctx or '默认'}）声明 `overflow:hidden`（不可滚动），"
                                f"在 352×626 窄矮屏下易静默纵裁内部文本或控件"
                            ),
                            details={"media": media_ctx, "selector": sel},
                        )
                    )
    return findings


def check_e12_text_silent_truncation_static(root: Path) -> list[Finding]:
    """E12：标题/徽章/提示条窄屏单行 overflow:hidden 静默截断守卫。"""
    findings: list[Finding] = []
    rule = "E12_TEXT_SILENT_TRUNCATION_STATIC"

    for p in iter_all_template_files(root):
        rel = _rel(root, p)
        text = p.read_text("utf-8")
        css_rules = _iter_css_rules(text, is_css_file=(p.suffix == ".css"))
        for media_ctx, sel, body, line in css_rules:
            if not E12_TEXT_BAR_SEL_RE.search(sel) or E12_EXCLUDE_SEL_RE.search(sel):
                continue
            has_ovf_hidden = bool(re.search(r"(?<![a-z-])overflow(?:-x)?\s*:\s*hidden\b", body, re.I))
            has_nowrap_or_ellipsis = bool(
                re.search(r"white-space\s*:\s*nowrap\b|text-overflow\s*:\s*ellipsis\b", body, re.I)
            )
            if has_ovf_hidden and has_nowrap_or_ellipsis:
                ctx_tag = _norm_id_token(media_ctx) if media_ctx else "base"
                sel_tag = _norm_id_token(sel)
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"E12:text_clip:{rel}:{ctx_tag}:{sel_tag}",
                        path=rel,
                        line=line,
                        message=(
                            f"标题/提示元素 `{sel}`（{media_ctx or '默认'}）写死 `overflow:hidden` + "
                            f"`nowrap/ellipsis`，在 352px 窄屏长标题/长提示场景下会发生静默截断"
                        ),
                        details={"media": media_ctx, "selector": sel},
                    )
                )
    return findings


def check_e13_button_visible_label_and_font_safety(root: Path) -> list[Finding]:
    """E13：手机端按钮/标签防隐身与字库安全守卫（封闭 #930 根因与跨模板同类反模式）。"""
    findings: list[Finding] = []
    rule = "E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY"

    for p in iter_all_template_files(root):
        rel = _rel(root, p)
        text = p.read_text("utf-8")
        # 1) @media 窄屏样式中隐藏语义文本/按钮标签
        css_rules = _iter_css_rules(text, is_css_file=(p.suffix == ".css"))
        for media_ctx, sel, body, line in css_rules:
            if not media_ctx:
                continue
            if "prefers-reduced-motion" in media_ctx.lower():
                continue
            if E13_HIDE_EXEMPT_SEL_RE.search(sel):
                continue
            if CSS_HIDE_TEXT_RE.search(body):
                ctx_tag = _norm_id_token(media_ctx)
                sel_tag = _norm_id_token(sel)
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"E13:media_hide:{rel}:{ctx_tag}:{sel_tag}",
                        path=rel,
                        line=line,
                        message=(
                            f"移动端媒体查询 `{media_ctx}` 对 `{sel}` 使用隐藏样式（display:none/font-size:0/visibility:hidden），"
                            f"易导致窄屏缺失按钮标签或上下文标题"
                        ),
                        details={"media": media_ctx, "selector": sel, "body": body[:120]},
                    )
                )

        # 2) 脚本/模板中禁止把易缺字的裸罕见 Unicode 作为唯一按钮文本或 ARROW 映射
        if p.suffix == ".html":
            for m in ARROW_MAP_BARE_RE.finditer(text):
                line = _line_no(text, m.start())
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"E13:bare_arrow_map:{rel}:L{line}",
                        path=rel,
                        line=line,
                        message=(
                            "检测到裸 Unicode 方向箭头映射 `ARROW = {...}`（#930 根因：`KidsRound` 与手机系统字库缺字），"
                            "必须使用内联 SVG + 中文文字标签替代"
                        ),
                    )
                )
            # 检查按钮构造中的 text: "↰" / textContent = "↱" 等纯罕见符号无文字兜底
            for m in re.finditer(
                r"""(?:text\s*:|textContent\s*=|innerText\s*=)\s*(['"])([^'"\n]{1,6})\1""",
                text,
            ):
                val = m.group(2).strip()
                if val and all(ch in FRAGILE_UNICODE_CHARS or ch.isspace() for ch in val):
                    line = _line_no(text, m.start())
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"E13:bare_unicode_btn:{rel}:{_norm_id_token(val)}:L{line}",
                            path=rel,
                            line=line,
                            message=(
                                f"检测到纯裸罕见 Unicode 按钮文本 `{val}`（无中文/字母/内联 SVG 兜底），"
                                f"在手机 WebView 易退化为空白纯色块（#930 根因）"
                            ),
                        )
                    )

    # 3) 锁定 block_maze #930 已修好的内联 SVG + 中文标签契约不回退
    bm_path = root / "templates_src" / "block_maze.src.html"
    if bm_path.is_file():
        bm_src = bm_path.read_text("utf-8")
        if "BLK_ICON_SVG" not in bm_src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E13:block_maze:missing_blk_icon_svg",
                    path="templates_src/block_maze.src.html",
                    line=1,
                    message="block_maze.src.html 缺少 BLK_ICON_SVG 内联 SVG 积木图标集（#930 契约回退）",
                )
            )
        if ".blk-lbl" not in bm_src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E13:block_maze:missing_blk_lbl",
                    path="templates_src/block_maze.src.html",
                    line=1,
                    message="block_maze.src.html 缺少 .blk-lbl 中文标签样式（#930 契约回退）",
                )
            )
    return findings


def check_e14_v3_guardrail_self_integrity(root: Path) -> list[Finding]:
    """E14：三期防线自检完整性守卫（严格零债务：禁静默跳过 + 双窄屏 E2E + CI 接线）。"""
    findings: list[Finding] = []
    rule = "E14_V3_GUARDRAIL_SELF_INTEGRITY"

    contents: dict[str, str] = {}
    for rel in REQUIRED_FILES:
        target = root / rel
        if not target.is_file():
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"E14:missing:{rel}",
                    path=rel,
                    line=1,
                    message=f"缺少三期防线必检文件 {rel}（禁止静默跳过）",
                )
            )
        else:
            contents[rel] = target.read_text("utf-8")

    # 校验三期 E2E 测试覆盖 352×626 与 390×844 双窄屏视口及 maze-g3-cond-01 深嵌套场景
    e2e_rel = "frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py"
    e2e_src = contents.get(e2e_rel, "")
    if e2e_src:
        if "352" not in e2e_src or "626" not in e2e_src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E14:e2e:missing_352x626_viewport",
                    path=e2e_rel,
                    line=1,
                    message="三期窄屏 E2E 缺少真实 WebView 窄矮屏 352×626 视口定义",
                )
            )
        if "390" not in e2e_src or "844" not in e2e_src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E14:e2e:missing_390x844_viewport",
                    path=e2e_rel,
                    line=1,
                    message="三期窄屏 E2E 缺少标准手机 390×844 视口定义",
                )
            )
        if "maze-g3-cond-01" not in e2e_src:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="E14:e2e:missing_maze_g3_nested_scenario",
                    path=e2e_rel,
                    line=1,
                    message="三期窄屏 E2E 缺少 maze-g3-cond-01 两层重复嵌套实测场景",
                )
            )

    # 校验 backend-tests.yml 已接线运行三期静态守卫
    ci_rel = ".github/workflows/backend-tests.yml"
    ci_src = contents.get(ci_rel, "")
    if ci_src and "check_experience_quality_v3_guardrails.py" not in ci_src:
        findings.append(
            Finding(
                rule=rule,
                debt_id="E14:ci:missing_v3_guardrail_step",
                path=ci_rel,
                line=1,
                message="backend-tests.yml 尚未接入 tools/check_experience_quality_v3_guardrails.py 必填门禁",
            )
        )

    return findings


RULE_CHECKERS = {
    "E11_NARROW_INTERACTIVE_HEIGHT_TRAP": check_e11_narrow_interactive_height_trap,
    "E12_TEXT_SILENT_TRUNCATION_STATIC": check_e12_text_silent_truncation_static,
    "E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY": check_e13_button_visible_label_and_font_safety,
    "E14_V3_GUARDRAIL_SELF_INTEGRITY": check_e14_v3_guardrail_self_integrity,
}


def load_baseline(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text("utf-8"))
    rules = raw.get("rules") or {}
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for rule_name, entries in rules.items():
        bucket: dict[str, dict[str, Any]] = {}
        for item in entries or []:
            if isinstance(item, dict) and item.get("id"):
                bucket[str(item["id"])] = item
        out[rule_name] = bucket
    return out


def run_guardrails(
    root: Path = REPO_ROOT,
    *,
    baseline_path: Path = DEFAULT_BASELINE,
    strict_no_debt: bool = False,
    rules: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    selected = list(ALL_RULES if not rules else rules)
    unknown = [r for r in selected if r not in RULE_CHECKERS]
    if unknown:
        raise ValueError(f"未知规则: {unknown}，可选：{list(ALL_RULES)}")

    baseline = {} if strict_no_debt else load_baseline(baseline_path)

    blocking: list[dict[str, Any]] = []
    tracked_debt: list[dict[str, Any]] = []
    retired_debt: list[dict[str, Any]] = []
    per_rule: dict[str, dict[str, int]] = {}

    for rule_name in selected:
        raw_findings = RULE_CHECKERS[rule_name](root)
        # 聚合相同 debt_id（用于同文件多处相同反模式的精确棘轮计数）
        grouped: dict[str, Finding] = {}
        for f in raw_findings:
            if f.debt_id in grouped:
                grouped[f.debt_id].count += f.count
            else:
                grouped[f.debt_id] = Finding(
                    rule=f.rule,
                    debt_id=f.debt_id,
                    path=f.path,
                    line=f.line,
                    message=f.message,
                    count=f.count,
                    details=f.details,
                )

        rule_base = baseline.get(rule_name, {})
        r_block = r_debt = r_retired = 0
        seen_ids: set[str] = set()

        for debt_id, f in sorted(grouped.items()):
            seen_ids.add(debt_id)
            rec = asdict(f)
            base_entry = rule_base.get(debt_id)
            if not strict_no_debt and base_entry is not None:
                max_cnt = int(base_entry.get("max_count", 1))
                rec["max_count"] = max_cnt
                rec["owner_goal"] = base_entry.get("owner_goal", "")
                if f.count <= max_cnt:
                    tracked_debt.append(rec)
                    r_debt += 1
                else:
                    rec["message"] = f"{f.message}（计数扩张 {f.count} > 基线上限 {max_cnt}）"
                    blocking.append(rec)
                    r_block += 1
            else:
                blocking.append(rec)
                r_block += 1

        if not strict_no_debt:
            for debt_id, base_entry in sorted(rule_base.items()):
                if debt_id not in seen_ids:
                    retired_debt.append(
                        {
                            "rule": rule_name,
                            "debt_id": debt_id,
                            "owner_goal": base_entry.get("owner_goal", ""),
                            "reason": base_entry.get("reason", ""),
                        }
                    )
                    r_retired += 1

        per_rule[rule_name] = {
            "blocking": r_block,
            "tracked_debt": r_debt,
            "retired_debt": r_retired,
        }

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT" if strict_no_debt else "BASELINE",
        "blocking": blocking,
        "tracked_debt": tracked_debt,
        "retired_debt": retired_debt,
        "per_rule": per_rule,
        "template_files_scanned": len(iter_all_template_files(root)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛三期窄屏满载/深嵌套体验防复发守卫（E11~E14）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="棘轮基线 JSON 路径")
    parser.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线）")
    parser.add_argument("--rules", nargs="*", help="仅运行指定规则")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = parser.parse_args(argv)

    try:
        report = run_guardrails(
            root=args.root,
            baseline_path=args.baseline,
            strict_no_debt=args.strict_no_debt,
            rules=args.rules,
        )
    except ValueError as exc:
        print(f"[experience-quality-v3-guardrails] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        mode_desc = "STRICT (零债务 E11~E14)" if args.strict_no_debt else "BASELINE (棘轮不扩张模式)"
        print(f"[experience-quality-v3-guardrails] {status} | mode={mode_desc}")
        print(
            f"  scanned_templates={report['template_files_scanned']} | blocking={len(report['blocking'])} "
            f"| tracked_debt={len(report['tracked_debt'])} | retired_debt={len(report['retired_debt'])}"
        )
        for rname, stats in report["per_rule"].items():
            print(
                f"  - {rname}: blocking={stats['blocking']}, "
                f"tracked_debt={stats['tracked_debt']}, retired_debt={stats['retired_debt']}"
            )
        if report["blocking"]:
            print("\n[BLOCKING VIOLATIONS]")
            for item in report["blocking"]:
                print(
                    f"  ✗ [{item['rule']}] {item['path']}:{item['line']} "
                    f"id={item['debt_id']} count={item['count']} -> {item['message']}"
                )
        if report["tracked_debt"]:
            print("\n[TRACKED RATCHET DEBT (non-blocking in baseline mode)]")
            for item in report["tracked_debt"]:
                print(
                    f"  • [{item['rule']}] ({item.get('owner_goal')}) {item['path']}:{item['line']} "
                    f"id={item['debt_id']} count={item['count']}/{item.get('max_count')} -> {item['message']}"
                )
        if report["retired_debt"]:
            print("\n[RETIRED DEBT (已清零，可从基线删除并锁死零回归)]")
            for item in report["retired_debt"]:
                print(f"  ✓ [{item['rule']}] {item['debt_id']} ({item.get('owner_goal')})")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
