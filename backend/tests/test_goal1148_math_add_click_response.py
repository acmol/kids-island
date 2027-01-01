"""目标 #1148 回归单测：启蒙岛加法类关卡（2+1=3等）点击物品响应性与防遮挡静态守卫。"""
from __future__ import annotations

import re
from pathlib import Path

from tools.build_templates import build_all

ROOT = Path(__file__).resolve().parents[2]
COUNT_BOND_SRC = ROOT / "templates_src" / "count_bond.src.html"
COUNT_BOND_BUILT = ROOT / "templates" / "count_bond.html"
MATH_LAB_SRC = ROOT / "templates_src" / "math_lab_g35.src.html"
MATH_LAB_BUILT = ROOT / "templates" / "math_lab_g35.html"


def test_entrance_animations_never_lock_item_transform_with_forwards_or_both():
    """入场动画严禁使用 forwards/both 永久锁死 transform，避免屏蔽 .lit / :active / Kit.hop 反馈。"""
    src = COUNT_BOND_SRC.read_text("utf-8")
    for cls in (r"\.item\.fly-l", r"\.item\.fly-r", r"\.item\.drop-in", r"\.stick-single\.borrowed", r"\.stick-bundle\.pop-in"):
        m = re.search(rf"{cls}\{{[^}}]*animation:([^;}}]+)", src)
        assert m, f"未找到样式规则 {cls}"
        anim_decl = m.group(1)
        assert not re.search(r"\b(both|forwards)\b", anim_decl), (
            f"{cls} 使用了会永久锁死 transform 的 fill-mode: {anim_decl!r}"
        )


def test_count_bond_clears_entrance_classes_and_has_touch_wiggle_tap_helper():
    """count_bond 须在入场动画结束/点击时清理入场动画类，并具备移动端轻滑容错点击封装。"""
    src = COUNT_BOND_SRC.read_text("utf-8")
    assert "function bindTap(" in src, "缺少统一轻滑容错点击封装 bindTap"
    assert "function clearEntranceAnim(" in src, "缺少入场动画类清理函数 clearEntranceAnim"
    assert "animationend" in src, "入场动画结束后应自动清理动画类"
    assert "pointerdown" in src and "pointerup" in src, "bindTap 须监听 pointerdown/pointerup 处理轻滑吞 click"


def test_count_bond_add_bond_vertical_interactive_surfaces_wired():
    """add 的 + 徽章、bond 的左侧已有盘/右侧再放盘、vertical 小棒均须绑定真实交互。"""
    src = COUNT_BOND_SRC.read_text("utf-8")
    # 1. add 模式：+ 徽章应是可点击 button 且点击触发合并动画
    assert re.search(r'Kit\.h\("button",\s*\{[^}]*class:\s*"op-badge"', src), (
        "loadAdd 中 + 徽章（op-badge）应为可点击 button，避免看似可点却无反应"
    )
    # 2. add 模式：手动点苹果时须取消残留自动演示定时器并标记 userInitiated: true
    assert "cancelAddDemo" in src or "demoRunning" in src, "loadAdd 须在用户点击物品时取消自动演示定时器防计数冲突"
    assert re.search(r'Kit\.speak\(cnNum\(lit\),\s*"zh-CN",\s*\{\s*userInitiated:\s*true\s*\}\)', src), (
        "用户手动点击计数播报应传 userInitiated: true，确保连麦/读题期间立即有声响应"
    )
    # 3. bond 模式：左侧已有盘物品与右侧再放盘均有交互响应
    assert "bond-given" in src or "plate-left" in src
    assert "已有 " in src and "bindTap(leftItem" in src, "loadBond 左侧已有盘物品应绑定点击计数/弹跳反馈"
    assert 'right.addEventListener("click"' in src or "bindTap(right" in src, (
        "loadBond 右侧虚线再放盘应响应点击快速放物"
    )
    # 4. vertical_add / vertical_sub 小棒捆与单根小棒应绑定点击反馈
    assert "bindStickFeedback(" in src, "vertical_add/vertical_sub 小棒须绑定点击反馈 bindStickFeedback"


def test_math_lab_g35_area_split_text_passes_pointer_events_through():
    """math_lab_g35 矩形分配律覆盖在 rect 上的 text 标签必须声明 pointer-events=\"none\" 防吞点击。"""
    src = MATH_LAB_SRC.read_text("utf-8")
    left_label = re.search(r'<text[^>]*>[^<]*点我算左块', src)
    right_label = re.search(r'<text[^>]*>[^<]*点我算右块', src)
    assert left_label and right_label, "未找到 math_lab_g35 矩形分配律左右块标签"
    assert 'pointer-events="none"' in left_label.group(0), "左块 SVG <text> 缺少 pointer-events=\"none\""
    assert 'pointer-events="none"' in right_label.group(0), "右块 SVG <text> 缺少 pointer-events=\"none\""


def test_built_templates_match_sources():
    """构建产物 templates/count_bond.html 与 templates/math_lab_g35.html 必须与源码一致。"""
    built = build_all()
    assert COUNT_BOND_BUILT.read_text("utf-8") == built["count_bond"]
    assert MATH_LAB_BUILT.read_text("utf-8") == built["math_lab_g35"]
