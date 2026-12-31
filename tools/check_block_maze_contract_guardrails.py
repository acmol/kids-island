#!/usr/bin/env python3
"""小小AI启蒙岛 block_maze 全容器/全积木契约防复发静态守卫（目标 #1082 · BM1~BM8 严格零债务）。

复盘近 14 天内 `block_maze` 连续 3 次回归故障（#930 左右转积木缺字只显色块 → #1034 窄屏嵌套代码区截断压扁
→ #1066 rep_var/全容器与全积木拖拽漏接），落地 8 条永久性工程不变量门禁，彻底阻断“扩充新积木/新容器或改
窄屏 CSS 时遗漏部分容器/破坏交互契约”的同类重复故障：

- BM1 (`BM1_CONTAINER_SINGLE_SOURCE_PROTOCOL`):
  容器单源真源协议：强制存在统一 helper（`isLoopType`/`isLoopBlock`/`isCompoundType`/`isCompound`/
  `childListsOf`/`containerSlotsOf`/`defaultSlotName`），强制拖拽命中/落点提交/成环与深度检验/计数/删除
  统一走抽象协议，严禁回退 `findDeepestRepAt` 或在拖拽主链路中硬编码只认 `"rep"`。
- BM2 (`BM2_UNIFORM_DRAG_BINDING_ALL_BLOCKS`):
  全积木统一拖拽绑定与全容器对称交互：强制调色板渲染循环对全部 `lv.allow` 积木无差别绑定
  `pointerdown -> beginPointerDrag`；强制 `blkEl` 全部渲染分支绑定程序区 `pointerdown`；强制 Level 1B
  全部 4 类容器 5 个槽位统一调用 `appendSlotTail` 且 `rep_var` 具备 `data-depth` 层级标识。
- BM3 (`BM3_CONTAINER_CSS_SPECIFICITY_AND_SCROLL_INVARIANT`):
  封闭 #1034 根因：扫描 `block_maze.src.html` 全部样式块（含嵌套 `@media`）：
  ① `.program` / `.fn-body` 严禁非 `none` 的 `max-height` 或 `overflow-y:auto`；
  ② 任何设定 `.blk { height: <固定px> }`（含 `.app[data-level1b="1"] .blk`）的作用域后，必须存在
     不低于同特异性的 `.blk.rep` & `.blk.compound` `height: auto` 覆盖规则（防止 CSS 优先级压扁容器）；
  ③ `.main` 必须 `overflow-y:auto; overflow-x:hidden`，`.play` 必须 `height:auto`，`#badge-text`/`.hint`
     必须 `white-space:normal`。
- BM4 (`BM4_BLOCK_VISIBILITY_SVG_AND_WCAG_CONTRAST`):
  封闭 #930 根因：① 严禁脆弱 Unicode 常量（`↰`/`↱`/`⬆`）；② 强制 `BLK_ICON_SVG` 与 `.blk-lbl` 存在；
  ③ 全部 15 类积木 + `rep`/`rep_var` 全部深度变体（`depth-2`/`depth-3`/`depth-4`）的渐变两端对 `#ffffff`
  WCAG 对比度严格 ≥ 4.5:1。
- BM5 (`BM5_FRONTEND_BACKEND_SCHEMA_ISOMORPHISM`):
  前后端积木/传感器/容器枚举 100% 同构：强检 `block_maze.src.html` 与 `backend/app/block_maze_level1b.py`
  的 `ALL_ALLOW == BLOCK_TO_ALLOW.values()`（15 类）、`SENSOR_LABEL == VALID_SENSORS`（12 类）、
  全 4 类容器在 `cloneAst`/`childListsOf`/`containerSlotsOf`/`executeLevel1B` 全覆盖，且具备
  `maxSteps`/`maxRepeatDepth`/`maxCallDepth` 三重死循环保护。
- BM6 (`BM6_TEMPLATE_BUILD_SYNC_AND_LEVEL_INTEGRITY`):
  `templates/block_maze.html` 与 `templates_src/block_maze.src.html`（拼接 `kit.css`/`kit.js`）字节级一致；
  全仓 `courses/**/*.json` 所有 `block_maze` 关卡的 `allow` 均合法、无前后端嵌套深度解析漂移。
- BM7 (`BM7_CROSS_TEMPLATE_DRAG_FALLBACK_HYGIENE`):
  跨模板举一反三：全仓凡使用 HTML5 `draggable="true"`（移动端触屏支持脆弱）的模板，必须同时具备
  `addEventListener("click"` 点击交互兜底，防止出现仅拖拽无点击的移动端死锁。
- BM8 (`BM8_GUARDRAIL_SELF_INTEGRITY_AND_CI_WIRING`):
  护栏自完备与 CI 接线：强检必检文件存在性（禁止静默跳过）、`.github/workflows/backend-tests.yml` 已接线
  本守卫、配套单测与矩阵 E2E 存在且新增 E2E 零 `wait_for_timeout`（严格遵守 V25）。
"""
from __future__ import annotations

import argparse
import ast
import glob
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_RULES: tuple[str, ...] = (
    "BM1_CONTAINER_SINGLE_SOURCE_PROTOCOL",
    "BM2_UNIFORM_DRAG_BINDING_ALL_BLOCKS",
    "BM3_CONTAINER_CSS_SPECIFICITY_AND_SCROLL_INVARIANT",
    "BM4_BLOCK_VISIBILITY_SVG_AND_WCAG_CONTRAST",
    "BM5_FRONTEND_BACKEND_SCHEMA_ISOMORPHISM",
    "BM6_TEMPLATE_BUILD_SYNC_AND_LEVEL_INTEGRITY",
    "BM7_CROSS_TEMPLATE_DRAG_FALLBACK_HYGIENE",
    "BM8_GUARDRAIL_SELF_INTEGRITY_AND_CI_WIRING",
)

REQUIRED_FILES: tuple[str, ...] = (
    "templates_src/block_maze.src.html",
    "templates/block_maze.html",
    "templates_src/kit.css",
    "templates_src/kit.js",
    "backend/app/block_maze_level1b.py",
    "backend/tests/test_goal1082_block_maze_contract_guardrails.py",
    "frontend_tests/test_goal1082_block_maze_container_matrix_e2e.py",
    "docs/postmortems/goal-1082-block-maze-repeated-fault-reflection.md",
    "docs/acceptance/goal-1082-block-maze-contract-guardrails.md",
    ".github/workflows/backend-tests.yml",
)

EXPECTED_CONTAINERS: tuple[str, ...] = ("rep", "rep_var", "if", "ifelse")

EXPECTED_ALL_BLOCK_CLASSES: tuple[str, ...] = (
    "f", "l", "r", "rep", "if", "ifelse", "rep_var",
    "set_var", "inc_var", "dec_var", "pen_down", "pen_up",
    "list_push", "list_step", "fn_call",
)

EXPECTED_DEPTH_VARIANTS: tuple[tuple[str, str], ...] = (
    ("rep", "depth-2"), ("rep", "depth-3"), ("rep", "depth-4"),
    ("rep_var", "depth-2"), ("rep_var", "depth-3"), ("rep_var", "depth-4"),
)


@dataclass
class Finding:
    rule: str
    finding_id: str
    path: str
    line: int
    message: str
    details: dict[str, Any] | None = None


def _line_no(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _extract_js_function(src: str, func_name: str) -> tuple[str | None, int]:
    """按花括号配对提取顶层或闭包内 JS 函数体（忽略字符串/单行注释中的括号噪声）。"""
    m = re.search(rf"\bfunction\s+{re.escape(func_name)}\s*\([^)]*\)\s*\{{", src)
    if not m:
        return None, 1
    start_brace = m.end() - 1
    depth = 0
    i = start_brace
    n = len(src)
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[m.start() : i + 1], _line_no(src, m.start())
        i += 1
    return None, _line_no(src, m.start())


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = sorted([_rel_luminance(c1), _rel_luminance(c2)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/", lambda m: "\n" * m.group(0).count("\n"), css)


def _iter_css_rules(style_text: str, base_offset: int) -> list[tuple[str, str, str, int]]:
    """解析 CSS `<style>` 块，返回 (media_ctx, selector, decl_body, line_no) 列表（保留先后顺序）。"""
    clean = _strip_css_comments(style_text)
    rules: list[tuple[str, str, str, int]] = []

    def _walk(chunk: str, offset: int, media_ctx: str) -> None:
        i = 0
        n = len(chunk)
        while i < n:
            while i < n and chunk[i] in " \t\r\n;":
                i += 1
            if i >= n:
                break
            head_start = i
            while i < n and chunk[i] not in "{;":
                i += 1
            if i >= n:
                break
            if chunk[i] == ";":
                i += 1
                continue
            header = chunk[head_start:i].strip()
            body_start = i + 1
            depth = 1
            i += 1
            while i < n and depth > 0:
                if chunk[i] == "{":
                    depth += 1
                elif chunk[i] == "}":
                    depth -= 1
                i += 1
            body = chunk[body_start : i - 1]
            if header.startswith("@media"):
                sub_ctx = f"{media_ctx} & {header}" if media_ctx else header
                _walk(body, offset + body_start, sub_ctx)
            elif header.startswith("@"):
                continue
            else:
                rules.append((media_ctx, header, body, offset + head_start))

    _walk(clean, base_offset, "")
    return rules


def check_bm1_container_single_source_protocol(root: Path) -> list[Finding]:
    """BM1：容器单源真源协议，禁止回退只认 `rep` 的拖拽/嵌套/计数/删除硬编码分支。"""
    rule = "BM1_CONTAINER_SINGLE_SOURCE_PROTOCOL"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    if not src_path.is_file():
        return findings
    src = src_path.read_text("utf-8")
    rel = _rel(root, src_path)

    # 1) 禁止回退旧单容器函数 findDeepestRepAt
    m_old = re.search(r"\bfindDeepestRepAt\b", src)
    if m_old:
        findings.append(Finding(
            rule=rule, finding_id="bm1:legacy-findDeepestRepAt", path=rel,
            line=_line_no(src, m_old.start()),
            message="检测到已废弃的单容器命中函数 findDeepestRepAt（曾导致 #1066 rep_var/if/ifelse 无法拖入），必须使用 findDeepestContainerSlotAt",
        ))

    # 2) 必须存在全部统一容器协议 helper
    required_helpers = (
        "isLoopType", "isLoopBlock", "isCompoundType", "isCompound",
        "defaultSlotName", "childListsOf", "containerSlotsOf",
        "findDeepestContainerSlotAt",
    )
    for fn in required_helpers:
        body, ln = _extract_js_function(src, fn)
        if body is None:
            findings.append(Finding(
                rule=rule, finding_id=f"bm1:missing-helper:{fn}", path=rel, line=ln,
                message=f"缺少统一容器协议 helper 函数 {fn}()",
            ))

    # 3) isCompoundType / childListsOf / containerSlotsOf 必须覆盖全部 4 类容器
    for fn in ("isCompoundType", "childListsOf", "containerSlotsOf"):
        body, ln = _extract_js_function(src, fn)
        if body:
            for ct in EXPECTED_CONTAINERS:
                if f'"{ct}"' not in body and f"'{ct}'" not in body:
                    findings.append(Finding(
                        rule=rule, finding_id=f"bm1:{fn}:missing:{ct}", path=rel, line=ln,
                        message=f"容器协议函数 {fn}() 遗漏容器类型 {ct!r}",
                    ))

    # 4) isLoopType 必须同时包含 rep 和 rep_var
    loop_body, loop_ln = _extract_js_function(src, "isLoopType")
    if loop_body:
        for lt in ("rep", "rep_var"):
            if f'"{lt}"' not in loop_body and f"'{lt}'" not in loop_body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm1:isLoopType:missing:{lt}", path=rel, line=loop_ln,
                    message=f"循环判定函数 isLoopType() 遗漏循环类型 {lt!r}",
                ))

    # 5) 关键拖拽/嵌套/删除/计数函数必须调用统一 helper，严禁裸写 === "rep" 旁路
    must_use_protocol: dict[str, tuple[tuple[str, ...], bool]] = {
        # (必须调用的 helper 列表, 是否禁止出现裸 === "rep")
        "findDeepestContainerSlotAt": (("isCompound(", "containerSlotsOf("), True),
        "computeDropTarget": (("findDeepestContainerSlotAt(", "canNestInto("), True),
        "commitDrop": (("isCompoundType(", "isCompound(", "canNestInto("), True),
        "canNestInto": (("containsBlock(", "isLoopType(", "subtreeRepHeight(", "depthOfRep("), True),
        "countBlocks": (("childListsOf(",), True),
        "containsBlock": (("childListsOf(",), True),
        "depthOfRep": (("isLoopBlock(", "childListsOf("), True),
        "subtreeRepHeight": (("isLoopBlock(", "childListsOf("), True),
        "removeBlock": (("childListsOf(",), True),
        "add": (("isLoopType(", "isCompoundType("), True),
    }
    bare_rep_re = re.compile(r"""===\s*["']rep["']|!==\s*["']rep["']""")
    for fn, (needed_calls, forbid_bare_rep) in must_use_protocol.items():
        body, ln = _extract_js_function(src, fn)
        if not body:
            findings.append(Finding(
                rule=rule, finding_id=f"bm1:missing-fn:{fn}", path=rel, line=1,
                message=f"缺少核心交互函数 {fn}()",
            ))
            continue
        for call in needed_calls:
            if call not in body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm1:{fn}:no-{call.rstrip('(')}", path=rel, line=ln,
                    message=f"函数 {fn}() 未调用统一容器协议 {call})",
                ))
        if forbid_bare_rep:
            m_bare = bare_rep_re.search(body)
            if m_bare:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm1:{fn}:bare-rep-check", path=rel,
                    line=ln + body[: m_bare.start()].count("\n"),
                    message=f"函数 {fn}() 存在裸写 === 'rep' 旁路判断（会遗漏 rep_var/if/ifelse），请统一走 isLoop*/isCompound*/childListsOf",
                ))

    # 6) loadLevel 的 hasRepeat 提示判定不能漏掉 rep_var
    ll_body, ll_ln = _extract_js_function(src, "loadLevel")
    if ll_body:
        m_hr = re.search(r"var\s+hasRepeat\s*=([^;\n]+);", ll_body)
        if m_hr and "rep_var" not in m_hr.group(1):
            findings.append(Finding(
                rule=rule, finding_id="bm1:loadLevel:hasRepeat-missing-rep_var", path=rel,
                line=ll_ln + ll_body[: m_hr.start()].count("\n"),
                message="loadLevel() 中 hasRepeat 仅判断了 'repeat' 而遗漏了 'rep_var'",
            ))

    return findings


def check_bm2_uniform_drag_binding_all_blocks(root: Path) -> list[Finding]:
    """BM2：调色板全积木统一拖拽 + 程序区全分支统一拖拽 + 全容器槽位对称交互（含尾插与深度标记）。"""
    rule = "BM2_UNIFORM_DRAG_BINDING_ALL_BLOCKS"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    if not src_path.is_file():
        return findings
    src = src_path.read_text("utf-8")
    rel = _rel(root, src_path)

    # 1) loadLevel 调色板绑定：lv.allow.forEach 内必须无条件绑定 pointerdown -> beginPointerDrag({source: "palette"})
    ll_body, ll_ln = _extract_js_function(src, "loadLevel")
    if ll_body:
        m_pal = re.search(r"lv\.allow\.forEach\s*\(\s*function\s*\([^)]*\)\s*\{", ll_body)
        if not m_pal:
            findings.append(Finding(
                rule=rule, finding_id="bm2:missing-palette-loop", path=rel, line=ll_ln,
                message="未在 loadLevel() 中找到 lv.allow.forEach 调色板渲染循环",
            ))
        else:
            # 用花括号配对提取完整的 lv.allow.forEach 回调体
            brace_idx = m_pal.end() - 1
            depth = 0
            end_idx = brace_idx
            for ci in range(brace_idx, len(ll_body)):
                if ll_body[ci] == "{":
                    depth += 1
                elif ll_body[ci] == "}":
                    depth -= 1
                    if depth == 0:
                        end_idx = ci + 1
                        break
            pal_chunk = ll_body[brace_idx:end_idx]
            pal_ln = ll_ln + ll_body[: m_pal.start()].count("\n")
            if 'addEventListener("pointerdown"' not in pal_chunk or 'source: "palette"' not in pal_chunk:
                findings.append(Finding(
                    rule=rule, finding_id="bm2:palette-missing-pointerdown", path=rel, line=pal_ln,
                    message="调色板渲染循环未绑定 pointerdown -> beginPointerDrag({source: 'palette'})",
                ))
            # 禁止对 pointerdown 加白名单条件过滤（#1066 根因：曾用 if (code === "f" || ...) 包裹）
            if re.search(r"if\s*\([^)]*(?:code|a)\s*===\s*['\"](?:f|l|r|rep)['\"][^)]*\)[^{]*\{?[^}]*pointerdown", pal_chunk):
                findings.append(Finding(
                    rule=rule, finding_id="bm2:palette-filtered-pointerdown", path=rel, line=pal_ln,
                    message="调色板 pointerdown 拖拽绑定被白名单过滤，必须对 lv.allow 全部积木无差别绑定",
                ))

    # 2) blkEl 渲染全部 5 类分支（rep / rep_var / if+ifelse / set_var / 通用积木）均须绑定 program 拖拽
    blk_body, blk_ln = _extract_js_function(src, "blkEl")
    if not blk_body:
        findings.append(Finding(
            rule=rule, finding_id="bm2:missing-blkEl", path=rel, line=1,
            message="未找到 blkEl() 渲染函数",
        ))
    else:
        prog_drag_count = len(re.findall(r'beginPointerDrag\s*\([^)]*source\s*:\s*"program"', blk_body))
        if prog_drag_count < 5:
            findings.append(Finding(
                rule=rule, finding_id="bm2:blkEl-incomplete-drag-bindings", path=rel, line=blk_ln,
                message=f"blkEl() 仅发现 {prog_drag_count} 处程序区拖拽绑定（应 >= 5，覆盖 rep/rep_var/if+ifelse/set_var/其他积木全分支）",
            ))
        # 全容器 5 槽位均须挂接 _bodyEl/_thenEl/_elseEl 及统一尾插 appendSlotTail
        for attr in ("b._bodyEl", "b._thenEl", "b._elseEl"):
            if attr not in blk_body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm2:blkEl-missing-{attr}", path=rel, line=blk_ln,
                    message=f"blkEl() 缺少容器槽位引用 {attr}，将导致 containerSlotsOf 漏检拖拽目标",
                ))
        for tail_tid in ("rep-tail", "rep-var-tail", "if-tail", "ifelse-then-tail", "ifelse-else-tail"):
            if f'"{tail_tid}"' not in blk_body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm2:blkEl-missing-slot-tail:{tail_tid}", path=rel, line=blk_ln,
                    message=f"blkEl() 缺少容器尾插按钮 {tail_tid!r}（rep 与 rep_var/if/ifelse 必须交互对称）",
                ))
        # rep_var 必须与 rep 一样具备 data-depth 与 depth- 层级类
        m_rv = re.search(r'else\s+if\s*\(\s*b\.t\s*===\s*"rep_var"\s*\)\s*\{([\s\S]*?)else\s+if\s*\(\s*b\.t\s*===\s*"if"', blk_body)
        if not m_rv or '"data-depth"' not in m_rv.group(1) or "depth-" not in m_rv.group(1):
            findings.append(Finding(
                rule=rule, finding_id="bm2:rep_var-missing-depth-visual", path=rel, line=blk_ln,
                message="blkEl() 的 rep_var 分支缺少 data-depth 属性或 depth-N 层级视觉类（两层 rep_var 嵌套会无法区分内外层）",
            ))

    # 3) beginPointerDrag 必须放行内部按钮（.cnt / .cond-btn / .val-btn / .slot-tail）不误触发拖拽
    bpd_body, bpd_ln = _extract_js_function(src, "beginPointerDrag")
    if bpd_body:
        for sel in (".cnt", ".cond-btn", ".val-btn", ".slot-tail"):
            if sel not in bpd_body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm2:beginPointerDrag-missing-exempt:{sel}", path=rel, line=bpd_ln,
                    message=f"beginPointerDrag() 缺少内部控件免拖拽豁免 {sel!r}",
                ))

    return findings


def check_bm3_container_css_specificity_and_scroll_invariant(root: Path) -> list[Finding]:
    """BM3：封闭 #1034 根因——禁止狭小 max-height 截断与高特异性固定高度规则压扁容器块。"""
    rule = "BM3_CONTAINER_CSS_SPECIFICITY_AND_SCROLL_INVARIANT"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    if not src_path.is_file():
        return findings
    src = src_path.read_text("utf-8")
    rel = _rel(root, src_path)

    m_style = re.search(r"<style[^>]*>([\s\S]*?)</style>", src, re.I)
    if not m_style:
        findings.append(Finding(
            rule=rule, finding_id="bm3:missing-style", path=rel, line=1,
            message="未找到 block_maze <style> 样式块",
        ))
        return findings

    style_text = m_style.group(1)
    rules = _iter_css_rules(style_text, m_style.start(1))

    # 1) .program / .fn-body 严禁非 none 的 max-height 或 overflow-y:auto
    prog_rule_count = 0
    for media_ctx, selector, decl, off in rules:
        if re.search(r"(?:\.program|\.fn-body)\b", selector) and not re.search(r"\.(?:empty|drop-hover|drag-leaving|empty-fn)\b", selector):
            prog_rule_count += 1
            m_mh = re.search(r"max-height\s*:\s*([^;}\s]+)", decl, re.I)
            if m_mh and m_mh.group(1).lower() != "none":
                findings.append(Finding(
                    rule=rule, finding_id="bm3:program-max-height-cap", path=rel,
                    line=_line_no(src, off),
                    message=f"禁止对 {selector} ({media_ctx or 'base'}) 设死 max-height:{m_mh.group(1)} 导致多层嵌套代码区截断",
                ))
            if re.search(r"overflow-y\s*:\s*auto", decl, re.I):
                findings.append(Finding(
                    rule=rule, finding_id="bm3:program-internal-scroll", path=rel,
                    line=_line_no(src, off),
                    message=f"禁止对 {selector} ({media_ctx or 'base'}) 设 overflow-y:auto 造成多层嵌套内部截断滚动",
                ))
    if prog_rule_count < 4:
        findings.append(Finding(
            rule=rule, finding_id="bm3:insufficient-program-rules", path=rel, line=_line_no(src, m_style.start()),
            message=f"仅解析到 {prog_rule_count} 条 .program/.fn-body 规则，疑似样式块异常",
        ))

    # 2) 按 media_ctx 分组：凡设定基础 `.blk { height: <N>px }` 的作用域，其后必须跟有同前缀的 `.blk.rep` & `.blk.compound` `height: auto`
    by_media: dict[str, list[tuple[int, str, str, int]]] = {}
    for idx, (media_ctx, selector, decl, off) in enumerate(rules):
        by_media.setdefault(media_ctx, []).append((idx, selector, decl, off))

    for media_ctx, items in by_media.items():
        for pos, (idx, selector, decl, off) in enumerate(items):
            # 识别针对通用 .blk（排除 .palette .blk / .blk.rep / .blk.compound / 子元素 .ar / .blk-lbl）设置固定 px 高度的规则
            sels = [s.strip() for s in selector.split(",")]
            for s in sels:
                if ".palette" in s or ".blk.rep" in s or ".blk.compound" in s or ".blk-editor" in s:
                    continue
                if not re.search(r"\.blk\s*$", s):
                    continue
                m_h = re.search(r"(?:^|;)\s*height\s*:\s*(\d+(?:\.\d+)?px)", decl, re.I)
                if not m_h:
                    continue
                # 检查同 media_ctx 下，排在它之后的规则是否同时对 .blk.rep 和 .blk.compound（或全部 if/ifelse/rep_var）恢复 height:auto 且具备不低于其前缀的特异性
                prefix = s[: s.rfind(".blk")].strip()
                has_rep_auto = False
                has_compound_auto = False
                covered_compounds: set[str] = set()
                for _, next_sel, next_decl, _ in items[pos + 1 :]:
                    if not re.search(r"(?:^|;)\s*height\s*:\s*auto\b", next_decl, re.I):
                        continue
                    for ns in (x.strip() for x in next_sel.split(",")):
                        if prefix and prefix not in ns:
                            continue
                        if ".blk.rep" in ns and "depth-" not in ns and "rep_var" not in ns:
                            has_rep_auto = True
                        if ".blk.compound" in ns:
                            has_compound_auto = True
                        for cname in ("rep_var", "if", "ifelse"):
                            if re.search(rf"\.blk\.{cname}(?:\s|$)", ns):
                                covered_compounds.add(cname)
                if covered_compounds >= {"rep_var", "if", "ifelse"}:
                    has_compound_auto = True
                if not (has_rep_auto and has_compound_auto):
                    findings.append(Finding(
                        rule=rule, finding_id=f"bm3:blk-height-squash:{media_ctx or 'base'}",
                        path=rel, line=_line_no(src, off),
                        message=f"样式 `{s}` ({media_ctx or 'base'}) 设定固定高度 height:{m_h.group(1)}，但其后缺少同优先级 .blk.rep 与 .blk.compound 的 height:auto 保护（会重演 #1034 压扁复合容器）",
                    ))

    # 3) 外层滚动与标题/提示不截断不变量
    checks = [
        ("bm3:main-scroll", r"\.main\s*\{[^}]*overflow-y\s*:\s*auto[^}]*overflow-x\s*:\s*hidden", ".main 必须配置 overflow-y:auto; overflow-x:hidden"),
        ("bm3:play-height-auto", r"\.play\s*\{[^}]*height\s*:\s*auto", ".play 必须配置 height:auto"),
        ("bm3:badge-text-wrap", r"#badge-text\s*\{[^}]*white-space\s*:\s*normal", "#badge-text 必须配置 white-space:normal"),
        ("bm3:hint-wrap", r"\.hint\s*\{[^}]*white-space\s*:\s*normal", ".hint 必须配置 white-space:normal"),
    ]
    for fid, pattern, msg in checks:
        if not re.search(pattern, style_text, re.I):
            findings.append(Finding(
                rule=rule, finding_id=fid, path=rel, line=_line_no(src, m_style.start()),
                message=msg,
            ))

    return findings


def check_bm4_block_visibility_svg_and_wcag_contrast(root: Path) -> list[Finding]:
    """BM4：封闭 #930 根因——禁脆弱 Unicode、强检 SVG + 中文标签 + 全 15 积木与全深度变体 WCAG >= 4.5:1。"""
    rule = "BM4_BLOCK_VISIBILITY_SVG_AND_WCAG_CONTRAST"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    if not src_path.is_file():
        return findings
    src = src_path.read_text("utf-8")
    rel = _rel(root, src_path)

    # 1) 禁止脆弱 Unicode 箭头常量
    for bad in ('l: "↰"', "l: '↰'", 'r: "↱"', "r: '↱'", 'f: "⬆"', "f: '⬆'"):
        pos = src.find(bad)
        if pos >= 0:
            findings.append(Finding(
                rule=rule, finding_id=f"bm4:fragile-unicode:{bad}", path=rel,
                line=_line_no(src, pos),
                message=f"禁止退回移动端缺字裸 Unicode 箭头常量 {bad}（#930 根因）",
            ))

    for req_tok in ("BLK_ICON_SVG", "renderBasicBlockHtml", "blk-lbl", "前进", "左转", "右转"):
        if req_tok not in src:
            findings.append(Finding(
                rule=rule, finding_id=f"bm4:missing-token:{req_tok}", path=rel, line=1,
                message=f"block_maze 源码缺少可见性关键符号/标签 {req_tok!r}",
            ))

    # 2) 全 15 类积木渐变对比度 >= 4.5:1
    for cls in EXPECTED_ALL_BLOCK_CLASSES:
        m = re.search(
            rf"\.blk\.{re.escape(cls)}\s*\{{[^}}]*linear-gradient\([^)]*?(#[0-9a-fA-F]{{6}})\s*,\s*(#[0-9a-fA-F]{{6}})\)",
            src,
        )
        if not m:
            findings.append(Finding(
                rule=rule, finding_id=f"bm4:missing-gradient:{cls}", path=rel, line=1,
                message=f"未找到 .blk.{cls} 的双色渐变背景定义",
            ))
            continue
        for end_name, hx in (("top", m.group(1)), ("bottom", m.group(2))):
            cr = _contrast_ratio(hx, "#ffffff")
            if cr < 4.5:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm4:low-contrast:{cls}:{end_name}", path=rel,
                    line=_line_no(src, m.start()),
                    message=f".blk.{cls} {end_name} 端颜色 {hx} 对白字对比度仅 {cr:.2f}:1（< 4.5:1 WCAG AA）",
                ))

    # 3) rep 与 rep_var 的全部深度变体（depth-2/3/4）渐变对比度 >= 4.5:1
    for cls, dep in EXPECTED_DEPTH_VARIANTS:
        m = re.search(
            rf"\.blk\.{re.escape(cls)}\.{re.escape(dep)}\s*\{{[^}}]*linear-gradient\([^)]*?(#[0-9a-fA-F]{{6}})\s*,\s*(#[0-9a-fA-F]{{6}})\)",
            src,
        )
        if not m:
            findings.append(Finding(
                rule=rule, finding_id=f"bm4:missing-depth-gradient:{cls}.{dep}", path=rel, line=1,
                message=f"缺少循环容器嵌套层级配色 .blk.{cls}.{dep}",
            ))
            continue
        for end_name, hx in (("top", m.group(1)), ("bottom", m.group(2))):
            cr = _contrast_ratio(hx, "#ffffff")
            if cr < 4.5:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm4:low-contrast:{cls}.{dep}:{end_name}", path=rel,
                    line=_line_no(src, m.start()),
                    message=f".blk.{cls}.{dep} {end_name} 端颜色 {hx} 对白字对比度仅 {cr:.2f}:1（< 4.5:1 WCAG AA）",
                ))

    return findings


def _parse_backend_level1b_sets(py_path: Path) -> tuple[set[str], set[str]]:
    tree = ast.parse(py_path.read_text("utf-8"), filename=str(py_path))
    allow_set: set[str] = set()
    sensor_set: set[str] = set()
    for node in tree.body:
        target_name = None
        val = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            val = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            val = node.value
        if target_name == "BLOCK_TO_ALLOW" and isinstance(val, ast.Dict):
            for v in val.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    allow_set.add(v.value)
        elif target_name == "VALID_SENSORS" and isinstance(val, ast.Call) and val.args:
            arg0 = val.args[0]
            if isinstance(arg0, (ast.Set, ast.List, ast.Tuple)):
                for el in arg0.elts:
                    if isinstance(el, ast.Constant) and isinstance(el.value, str):
                        sensor_set.add(el.value)
    return allow_set, sensor_set


def check_bm5_frontend_backend_schema_isomorphism(root: Path) -> list[Finding]:
    """BM5：前后端积木枚举（15 类）、传感器枚举（12 类）、容器执行器与三重死循环防护 100% 同构。"""
    rule = "BM5_FRONTEND_BACKEND_SCHEMA_ISOMORPHISM"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    py_path = root / "backend" / "app" / "block_maze_level1b.py"
    if not (src_path.is_file() and py_path.is_file()):
        return findings
    src = src_path.read_text("utf-8")
    rel_src = _rel(root, src_path)

    be_allow, be_sensors = _parse_backend_level1b_sets(py_path)

    # 1) 提取前端 ALL_ALLOW
    m_allow = re.search(r"var\s+ALL_ALLOW\s*=\s*\[([\s\S]*?)\];", src)
    if not m_allow:
        findings.append(Finding(rule=rule, finding_id="bm5:missing-ALL_ALLOW", path=rel_src, line=1, message="前端缺少 ALL_ALLOW 定义"))
    else:
        fe_allow = set(re.findall(r'"([a-z0-9_]+)"', m_allow.group(1)))
        if fe_allow != be_allow:
            findings.append(Finding(
                rule=rule, finding_id="bm5:allow-drift", path=rel_src,
                line=_line_no(src, m_allow.start()),
                message=f"前后端积木枚举漂移：仅前端={sorted(fe_allow - be_allow)}，仅后端={sorted(be_allow - fe_allow)}",
            ))

    # 2) 提取前端 SENSOR_LABEL
    m_sens = re.search(r"var\s+SENSOR_LABEL\s*=\s*\{([\s\S]*?)\};", src)
    if not m_sens:
        findings.append(Finding(rule=rule, finding_id="bm5:missing-SENSOR_LABEL", path=rel_src, line=1, message="前端缺少 SENSOR_LABEL 定义"))
    else:
        fe_sensors = set(re.findall(r"([a-z0-9_]+)\s*:", m_sens.group(1)))
        if fe_sensors != be_sensors:
            findings.append(Finding(
                rule=rule, finding_id="bm5:sensor-drift", path=rel_src,
                line=_line_no(src, m_sens.start()),
                message=f"前后端传感器枚举漂移：仅前端={sorted(fe_sensors - be_sensors)}，仅后端={sorted(be_sensors - fe_sensors)}",
            ))

    # 3) executeLevel1B 必须覆盖全部 4 类容器并具备 3 重死循环保护
    exec_body, exec_ln = _extract_js_function(src, "executeLevel1B")
    if not exec_body:
        findings.append(Finding(rule=rule, finding_id="bm5:missing-executeLevel1B", path=rel_src, line=1, message="前端缺少 executeLevel1B() 解释器"))
    else:
        for ct in EXPECTED_CONTAINERS:
            if f't === "{ct}"' not in exec_body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm5:exec-missing-container:{ct}", path=rel_src, line=exec_ln,
                    message=f"executeLevel1B() 遗漏容器类型 {ct!r} 的执行分支",
                ))
        for guard_tok in ("step_limit", "depth_limit", "recursion_limit"):
            if f'"{guard_tok}"' not in exec_body:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm5:exec-missing-guard:{guard_tok}", path=rel_src, line=exec_ln,
                    message=f"executeLevel1B() 缺少死循环/无限递归保护 {guard_tok!r}",
                ))
        py_src = py_path.read_text("utf-8")
        if "allowEarlyWin" not in exec_body or "lv.requireGoal" not in exec_body:
            findings.append(Finding(
                rule=rule, finding_id="bm5:fe-missing-goal-instant-win", path=rel_src, line=exec_ln,
                message="executeLevel1B() 缺少有终点关卡到达终点瞬间即时判赢契约 allowEarlyWin（目标 #1113）",
            ))
        if "allow_early_win" not in py_src or "lv.require_goal" not in py_src:
            findings.append(Finding(
                rule=rule, finding_id="bm5:be-missing-goal-instant-win", path=_rel(root, py_path), line=1,
                message="backend execute_level1b_program() 缺少与前端同构的 allow_early_win 契约（目标 #1113）",
            ))

    # 4) cloneAst / codeOf 必须覆盖全部 4 类容器
    for fn in ("cloneAst", "codeOf"):
        body, ln = _extract_js_function(src, fn)
        if body:
            for ct in EXPECTED_CONTAINERS:
                if f'"{ct}"' not in body:
                    findings.append(Finding(
                        rule=rule, finding_id=f"bm5:{fn}-missing:{ct}", path=rel_src, line=ln,
                        message=f"函数 {fn}() 遗漏容器类型 {ct!r}",
                    ))

    return findings


def check_bm6_template_build_sync_and_level_integrity(root: Path) -> list[Finding]:
    """BM6：模板源码与构建产物字节级同步 + 全仓 block_maze 关卡配置合法性校验。"""
    rule = "BM6_TEMPLATE_BUILD_SYNC_AND_LEVEL_INTEGRITY"
    findings: list[Finding] = []
    src_path = root / "templates_src" / "block_maze.src.html"
    built_path = root / "templates" / "block_maze.html"
    kit_css = root / "templates_src" / "kit.css"
    kit_js = root / "templates_src" / "kit.js"

    if src_path.is_file() and built_path.is_file() and kit_css.is_file() and kit_js.is_file():
        expected = (
            src_path.read_text("utf-8")
            .replace("<!--@kit-css-->", f"<style>\n{kit_css.read_text('utf-8').strip()}\n</style>")
            .replace("<!--@kit-js-->", f"<script>\n{kit_js.read_text('utf-8').strip()}\n</script>")
        )
        if built_path.read_text("utf-8") != expected:
            findings.append(Finding(
                rule=rule, finding_id="bm6:template-out-of-sync", path=_rel(root, built_path), line=1,
                message="templates/block_maze.html 与 templates_src/block_maze.src.html 构建不一致，请运行 python tools/build_templates.py",
            ))

    py_path = root / "backend" / "app" / "block_maze_level1b.py"
    valid_allow, valid_sensors = _parse_backend_level1b_sets(py_path) if py_path.is_file() else (set(), set())

    courses_dir = root / "courses"
    if courses_dir.is_dir() and valid_allow:
        for p in sorted(courses_dir.rglob("*.json")):
            try:
                data = json.loads(p.read_text("utf-8"))
            except Exception:
                continue

            def _walk(obj: Any) -> None:
                if isinstance(obj, dict):
                    if obj.get("template") == "block_maze":
                        lid = str(obj.get("id") or "unknown")
                        for idx, lv in enumerate((obj.get("args") or {}).get("levels") or []):
                            if not isinstance(lv, dict):
                                continue
                            allows = set(lv.get("allow") or [])
                            bad_allow = sorted(allows - valid_allow)
                            if bad_allow:
                                findings.append(Finding(
                                    rule=rule, finding_id=f"bm6:unknown-allow:{lid}:{idx}",
                                    path=_rel(root, p), line=1,
                                    message=f"关卡 {lid}[{idx}] 含未知 allow 积木类型 {bad_allow}",
                                ))
                            sensors = set(lv.get("sensors") or [])
                            bad_sens = sorted(sensors - valid_sensors)
                            if bad_sens:
                                findings.append(Finding(
                                    rule=rule, finding_id=f"bm6:unknown-sensor:{lid}:{idx}",
                                    path=_rel(root, p), line=1,
                                    message=f"关卡 {lid}[{idx}] 含未知传感器类型 {bad_sens}",
                                ))
                            is_1b = bool(allows - {"forward", "left", "right", "repeat"}) or (
                                lv.get("mode") not in (None, "maze")
                            )
                            if is_1b and lv.get("allow_nested_repeat") is False and lv.get("max_repeat_depth") is None:
                                findings.append(Finding(
                                    rule=rule, finding_id=f"bm6:nested-depth-ambiguous:{lid}:{idx}",
                                    path=_rel(root, p), line=1,
                                    message=f"关卡 {lid}[{idx}] 写了 allow_nested_repeat=false 但未显式写 max_repeat_depth=1，会引起前后端深度解析漂移",
                                ))
                    for v in obj.values():
                        _walk(v)
                elif isinstance(obj, list):
                    for it in obj:
                        _walk(it)

            _walk(data)

    return findings


def check_bm7_cross_template_drag_fallback_hygiene(root: Path) -> list[Finding]:
    """BM7：跨模板举一反三——凡使用 HTML5 draggable="true" 的模板必须具备 click 交互兜底，防移动端触屏卡死。"""
    rule = "BM7_CROSS_TEMPLATE_DRAG_FALLBACK_HYGIENE"
    findings: list[Finding] = []
    src_dir = root / "templates_src"
    if not src_dir.is_dir():
        return findings

    drag_re = re.compile(r'draggable["\']?\s*[:=]\s*["\']?true|setAttribute\(\s*["\']draggable["\']\s*,\s*["\']true["\']')
    click_re = re.compile(r'addEventListener\(\s*["\']click["\']|\bonclick\s*=')
    for p in sorted(src_dir.glob("*.src.html")):
        txt = p.read_text("utf-8")
        m_drag = drag_re.search(txt)
        if not m_drag:
            continue
        if not click_re.search(txt):
            findings.append(Finding(
                rule=rule, finding_id=f"bm7:drag-without-click-fallback:{p.name.removesuffix('.src.html')}",
                path=_rel(root, p), line=_line_no(txt, m_drag.start()),
                message=f"模板 {p.name} 使用了移动端兼容性脆弱的 HTML5 draggable='true'，却缺少点击交互兜底（addEventListener('click')）",
            ))
    return findings


def check_bm8_self_integrity_and_ci_wiring(root: Path) -> list[Finding]:
    """BM8：必检文件零静默跳过、CI 接线与配套矩阵 E2E 零固定等待（V25 兼容）。"""
    rule = "BM8_GUARDRAIL_SELF_INTEGRITY_AND_CI_WIRING"
    findings: list[Finding] = []

    for rel in REQUIRED_FILES:
        p = root / rel
        if not p.is_file():
            findings.append(Finding(
                rule=rule, finding_id=f"bm8:missing-file:{rel}", path=rel, line=1,
                message=f"必检文件缺失（禁止静默跳过）：{rel}",
            ))

    wf_path = root / ".github" / "workflows" / "backend-tests.yml"
    if wf_path.is_file():
        wf_txt = wf_path.read_text("utf-8")
        if "check_block_maze_contract_guardrails.py" not in wf_txt:
            findings.append(Finding(
                rule=rule, finding_id="bm8:ci-not-wired", path=_rel(root, wf_path), line=1,
                message=".github/workflows/backend-tests.yml 未接线执行 tools/check_block_maze_contract_guardrails.py",
            ))

    e2e_path = root / "frontend_tests" / "test_goal1082_block_maze_container_matrix_e2e.py"
    if e2e_path.is_file():
        e2e_txt = e2e_path.read_text("utf-8")
        m_wait = re.search(r"\bwait_for_timeout\s*\(", e2e_txt)
        if m_wait:
            findings.append(Finding(
                rule=rule, finding_id="bm8:e2e-fixed-wait", path=_rel(root, e2e_path),
                line=_line_no(e2e_txt, m_wait.start()),
                message="新增矩阵 E2E 禁止使用 wait_for_timeout()（违反 V25 门禁）",
            ))
        for req_vp in ("352", "390", "1024"):
            if req_vp not in e2e_txt:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm8:e2e-missing-viewport:{req_vp}",
                    path=_rel(root, e2e_path), line=1,
                    message=f"矩阵 E2E 缺少视口覆盖 {req_vp}px",
                ))
        for ct in EXPECTED_CONTAINERS:
            if ct not in e2e_txt:
                findings.append(Finding(
                    rule=rule, finding_id=f"bm8:e2e-missing-container:{ct}",
                    path=_rel(root, e2e_path), line=1,
                    message=f"矩阵 E2E 缺少容器类型覆盖 {ct!r}",
                ))

    return findings


def run_all_checks(root: Path = REPO_ROOT) -> dict[str, Any]:
    findings: list[Finding] = []
    findings.extend(check_bm1_container_single_source_protocol(root))
    findings.extend(check_bm2_uniform_drag_binding_all_blocks(root))
    findings.extend(check_bm3_container_css_specificity_and_scroll_invariant(root))
    findings.extend(check_bm4_block_visibility_svg_and_wcag_contrast(root))
    findings.extend(check_bm5_frontend_backend_schema_isomorphism(root))
    findings.extend(check_bm6_template_build_sync_and_level_integrity(root))
    findings.extend(check_bm7_cross_template_drag_fallback_hygiene(root))
    findings.extend(check_bm8_self_integrity_and_ci_wiring(root))

    by_rule = {r: 0 for r in ALL_RULES}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1

    return {
        "ok": len(findings) == 0,
        "blocking": len(findings),
        "by_rule": by_rule,
        "findings": [asdict(f) for f in findings],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="block_maze 全容器/全积木契约防复发静态守卫（#1082 · BM1~BM8）")
    ap.add_argument("--root", type=Path, default=REPO_ROOT, help="待检仓库根目录")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = ap.parse_args(argv)

    res = run_all_checks(args.root)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res["ok"] else "FAIL"
        print(f"[block-maze-contract-guardrails] {status} | mode=STRICT (BM1~BM8 零债务) | blocking={res['blocking']}")
        for r in ALL_RULES:
            print(f"  - {r}: blocking={res['by_rule'][r]}")
        for f in res["findings"]:
            print(f"  [BLOCKING] {f['rule']} {f['path']}:{f['line']} ({f['finding_id']}): {f['message']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
