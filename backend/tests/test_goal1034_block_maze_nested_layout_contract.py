"""目标 #1034 后端/静态契约测试：block_maze 多层嵌套代码区自适应展开、防复合积木优先级压扁及窄屏标题/提示不截断守卫。

背景：
- 2026-12-29T23:48Z（2026-12-30）属主实测 maze-g3-cond-01 时，两层重复嵌套再放积木后代码区显示不全。
- 根因：
  1. PR #68（ed80217e）在 @media (max-width:520px) and (orientation:portrait) 中添加
     `.app[data-level1b="1"] .blk { height: 38px }`，优先级 (0,3,0) 覆盖了 `.blk.rep` / `.blk.compound`
     的 `height: auto` (0,2,0)，把所有复合积木压扁成 38px；
  2. `.program` 与 `.fn-body` 在多视口下写死过小 `max-height`（最低仅 106px / 58px）；
  3. `.main` 不可滚动且 `.play` 设 `height:100%; justify-content:center`，窄屏溢出时顶栏被地图遮挡、底栏被挤出；
  4. `.badge` 限 `max-width:56%` 且 `#badge-text`/`#hint` 均 `white-space:nowrap; overflow:hidden`。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "templates_src" / "block_maze.src.html"
BUILT_PATH = REPO_ROOT / "templates" / "block_maze.html"


def _extract_block_maze_style(text: str) -> str:
    m = re.search(r"<style>(.*?)</style>", text, flags=re.S)
    assert m is not None, "未找到 block_maze 样式块"
    return m.group(1)


def test_goal1034_program_and_fn_body_never_hard_cap_max_height():
    """契约 1：.program 与 .fn-body 不得再设狭小的固定/vh max-height 导致多层嵌套被截断。"""
    src = SRC_PATH.read_text(encoding="utf-8")
    style = _extract_block_maze_style(src)

    prog_rules = re.findall(r"(?:\.program|\.fn-body)\s*\{[^}]*\}", style)
    assert len(prog_rules) >= 5, f"未匹配到足够的 .program/.fn-body 规则: {prog_rules}"
    for rule in prog_rules:
        m_mh = re.search(r"max-height\s*:\s*([^;}\s]+)", rule)
        if m_mh:
            assert m_mh.group(1) == "none", f"禁止对 .program/.fn-body 设死 max-height 截断嵌套块: {rule}"
        assert "overflow-y:auto" not in rule.replace(" ", ""), f"禁止 .program/.fn-body 内部截断滚动: {rule}"


def test_goal1034_mobile_level1b_compound_blocks_keep_auto_height():
    """契约 2：在窄屏竖屏媒体查询中，复合积木（.blk.rep/.blk.compound）必须在 .app[data-level1b='1'] .blk 之后显式保持 height:auto。"""
    src = SRC_PATH.read_text(encoding="utf-8")
    style = _extract_block_maze_style(src)

    m_mq = re.search(
        r"@media\s*\(max-width\s*:\s*520px\)\s*and\s*\(orientation\s*:\s*portrait\)\s*\{(.*?)\n  \}",
        style,
        flags=re.S,
    )
    assert m_mq is not None, "未找到 @media (max-width:520px) and (orientation:portrait) 规则块"
    mq_body = m_mq.group(1)

    idx_base = mq_body.find('.app[data-level1b="1"] .blk{')
    idx_compound = mq_body.find('.app[data-level1b="1"] .blk.rep,')
    assert idx_base >= 0, "未找到基础 .app[data-level1b='1'] .blk 规则"
    assert idx_compound > idx_base, "复合积木 .blk.rep/.blk.compound 规则必须排在 .app[data-level1b='1'] .blk 之后以防优先级覆盖"

    compound_segment = mq_body[idx_compound : idx_compound + 260]
    assert "height:auto" in compound_segment.replace(" ", ""), f"复合积木必须显式设置 height:auto: {compound_segment}"


def test_goal1034_main_scroll_and_unclipped_badge_hint_contract():
    """契约 3：.main 承接纵向滚动防止挤压底栏/盖住顶栏；#badge-text 与 .hint 在 block_maze 中允许完整展示不硬截断。"""
    src = SRC_PATH.read_text(encoding="utf-8")
    style = _extract_block_maze_style(src)

    assert re.search(r"\.main\s*\{[^}]*overflow-y\s*:\s*auto[^}]*overflow-x\s*:\s*hidden", style), (
        ".main 必须配置 overflow-y:auto; overflow-x:hidden 以承接多层嵌套后的内容滚动"
    )
    assert re.search(r"\.play\s*\{[^}]*height\s*:\s*auto", style), (
        ".play 必须使用 height:auto 避免内容增长时上下溢出遮挡顶栏"
    )
    assert re.search(r"#badge-text\s*\{[^}]*white-space\s*:\s*normal", style), (
        "#badge-text 必须允许换行/完整显示，不得 nowrap 硬截断"
    )
    assert re.search(r"\.hint\s*\{[^}]*white-space\s*:\s*normal", style), (
        "block_maze 内 .hint 必须允许换行完整显示，不得 nowrap 硬截断"
    )


def test_goal1034_built_template_matches_source():
    """契约 4：templates/block_maze.html 必须与 templates_src/block_maze.src.html 保持构建一致。"""
    css = (REPO_ROOT / "templates_src" / "kit.css").read_text("utf-8").strip()
    js = (REPO_ROOT / "templates_src" / "kit.js").read_text("utf-8").strip()
    expected = (
        SRC_PATH.read_text("utf-8")
        .replace("<!--@kit-css-->", f"<style>\n{css}\n</style>")
        .replace("<!--@kit-js-->", f"<script>\n{js}\n</script>")
    )
    assert BUILT_PATH.read_text("utf-8") == expected, "templates/block_maze.html 未同步构建，请运行 tools/build_templates.py"
