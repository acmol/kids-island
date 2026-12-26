"""目标 #930 后端/静态契约测试：block_maze 积木按钮可见性、无缺字 Unicode 箭头、SVG 图标与对比度守卫。

背景：2026-12-26 属主手机端实测 w03-coding-maze 时，左转/右转积木按钮只显示纯色块、看不到“左/右”文字或箭头。
根因：
1. templates_src/block_maze.src.html 用裸 Unicode 符号 ARROW = { f: "⬆", l: "↰", r: "↱" } 渲染按钮，无文字标签、无内联 SVG；
   ZCOOLKuaiLe-Regular.ttf（KidsRound）完全缺失 U+2B06/U+21B0/U+21B1，且移动端系统字体对非 Emoji 的 ↰/↱ 缺字或隐身；
2. 旧按钮背景 #7fd8f5/#5cb9e8、#a6e38a/#73cc72、#ffbf69/#ff9b45 配白字 #fff，WCAG 对比度仅 1.50:1~2.20:1。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "templates_src" / "block_maze.src.html"
BUILT_PATH = REPO_ROOT / "templates" / "block_maze.html"

# 脆弱的移动端缺字 Unicode 符号（KidsRound 字库均 gid=None，禁止用于积木按钮主内容）
FRAGILE_GLYPHS = ("↰", "↱", "⬆", "✎", "⤴", "▸", "★", "◀", "▶")


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = sorted([_rel_luminance(c1), _rel_luminance(c2)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_block_maze_uses_inline_svg_and_chinese_labels_not_fragile_unicode():
    """核心契约：源码与产物均必须使用内联 SVG 矢量图标 + 显式中文标签，禁止退回裸 ↰/↱/⬆ 渲染。"""
    for path in (SRC_PATH, BUILT_PATH):
        text = path.read_text(encoding="utf-8")
        # 1. 禁止旧的裸箭头常量表
        assert 'l: "↰"' not in text and "l: '↰'" not in text, f"{path.name} 仍在使用易缺字裸字符 ↰"
        assert 'r: "↱"' not in text and "r: '↱'" not in text, f"{path.name} 仍在使用易缺字裸字符 ↱"
        assert 'f: "⬆"' not in text and "f: '⬆'" not in text, f"{path.name} 仍在使用裸 Emoji 字符 ⬆"
        # 2. 必须存在内联 SVG 方向图标定义与渲染函数
        assert "BLK_ICON_SVG" in text, f"{path.name} 缺少内联 SVG 积木图标定义 BLK_ICON_SVG"
        assert "renderBasicBlockHtml" in text, f"{path.name} 缺少基础方向积木图文渲染函数 renderBasicBlockHtml"
        # 3. 方向标签中必须显式包含“前进 / 左转 / 右转”以及程序区紧凑标签“前 / 左 / 右”
        for kw in ("前进", "左转", "右转"):
            assert kw in text, f"{path.name} 缺少清晰中文方向标签 {kw}"


def test_block_maze_block_gradients_meet_wcag_aa_contrast():
    """全部 15 类积木的渐变色两端对白色前景 (#ffffff) 对比度均须 >= 4.5:1。"""
    text = SRC_PATH.read_text(encoding="utf-8")
    block_classes = [
        "f",
        "l",
        "r",
        "rep",
        "if",
        "ifelse",
        "rep_var",
        "set_var",
        "inc_var",
        "dec_var",
        "pen_down",
        "pen_up",
        "list_push",
        "list_step",
        "fn_call",
    ]
    for cls in block_classes:
        m = re.search(
            rf"\.blk\.{re.escape(cls)}\s*\{{[^}}]*linear-gradient\([^)]*?(#[0-9a-fA-F]{{6}})\s*,\s*(#[0-9a-fA-F]{{6}})\)",
            text,
        )
        assert m is not None, f"未找到 .blk.{cls} 的渐变背景定义"
        top_hex, bot_hex = m.group(1), m.group(2)
        cr_top = _contrast_ratio(top_hex, "#ffffff")
        cr_bot = _contrast_ratio(bot_hex, "#ffffff")
        assert cr_top >= 4.5, f".blk.{cls} 浅端背景 {top_hex} 与白字对比度仅 {cr_top:.2f}:1 (< 4.5:1)"
        assert cr_bot >= 4.5, f".blk.{cls} 深端背景 {bot_hex} 与白字对比度仅 {cr_bot:.2f}:1 (< 4.5:1)"


def test_block_maze_built_matches_source():
    """构建产物 templates/block_maze.html 必须与 templates_src/block_maze.src.html 同步。"""
    css = (REPO_ROOT / "templates_src" / "kit.css").read_text("utf-8").strip()
    js = (REPO_ROOT / "templates_src" / "kit.js").read_text("utf-8").strip()
    expected = (
        SRC_PATH.read_text("utf-8")
        .replace("<!--@kit-css-->", f"<style>\n{css}\n</style>")
        .replace("<!--@kit-js-->", f"<script>\n{js}\n</script>")
    )
    assert BUILT_PATH.read_text("utf-8") == expected, "templates/block_maze.html 未同步构建，请运行 tools/build_templates.py"
