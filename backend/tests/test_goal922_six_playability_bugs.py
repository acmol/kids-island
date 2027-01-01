"""目标 #922 静态与接口守卫单测：覆盖 6 项现网真实体验 Bug 的回归防线与范围红线。"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_bug01_no_stage_count_subtitle_answer_spoiler_and_templates_retained():
    """BUG-01：所有 stage_count 关卡字幕不得剧透答案数字；且不擅自删除 4 个 C 级模板。"""
    pack = json.loads((REPO_ROOT / "courses" / "island" / "course-pack.json").read_text(encoding="utf-8"))
    stage_count_lessons = []
    for week in pack.get("weeks", []):
        for lesson in week.get("lessons", []):
            if lesson.get("template") == "stage_count":
                stage_count_lessons.append(lesson)
                cnt = (lesson.get("args") or {}).get("count")
                sub = str(lesson.get("subtitle") or "")
                assert cnt is not None
                assert str(cnt) not in sub, f"{lesson['id']} 字幕剧透答案 {cnt}: {sub!r}"
    # 目标 #1151：早期 stage_count 体验关（island-count / island-count-2）已从正式课程目录移除，4 个 C 级模板文件保持完好不擅删
    assert len(stage_count_lessons) == 0
    # 边界守卫：4 个 C 级模板未被擅自删除
    for tpl in ("stage_count", "flash_card", "story_theater", "sample_tap"):
        assert (REPO_ROOT / "templates" / f"{tpl}.html").is_file(), f"不应擅自删除模板 {tpl}"


def test_bug02_block_maze_par_tip_checks_repeat_availability():
    """BUG-02：block_maze 三星提示必须检查本关是否允许循环积木（repeat / rep_var）。"""
    src = (REPO_ROOT / "templates_src" / "block_maze.src.html").read_text(encoding="utf-8")
    assert re.search(
        r'var\s+hasRepeat\s*=\s*lv\.allow\.indexOf\("repeat"\)\s*>=\s*0(?:\s*\|\|\s*lv\.allow\.indexOf\("rep_var"\)\s*>=\s*0)?;',
        src,
    )
    assert 'else if (lv.parBlocks && hasRepeat)' in src
    assert 'else if (lv.parBlocks) tipTxt = "用不超过 "' in src
    built = (REPO_ROOT / "templates" / "block_maze.html").read_text(encoding="utf-8")
    assert 'else if (lv.parBlocks && hasRepeat)' in built


def test_bug03_hanzi_grade_mobile_pocket_wraps_without_horizontal_clip():
    """BUG-03：hanzi_grade 手机竖屏 8 字口袋不得强制 nowrap 横向裁切。"""
    src = (REPO_ROOT / "templates_src" / "hanzi_grade.src.html").read_text(encoding="utf-8")
    assert "hg-pocket{flex-wrap:nowrap" not in src
    assert "grid-template-columns:repeat(4,minmax(0,1fr))" in src
    built = (REPO_ROOT / "templates" / "hanzi_grade.html").read_text(encoding="utf-8")
    assert "hg-pocket{flex-wrap:nowrap" not in built


def test_bug04_english_phonics_k_stage_hides_ipa_and_adapts_rhyme_ui():
    """BUG-04：english_phonics_lab K 段隐藏 IPA 国际音标，整词韵律卡使用慢速跟读/欢快儿歌节奏。"""
    src = (REPO_ROOT / "templates_src" / "english_phonics_lab.src.html").read_text(encoding="utf-8")
    assert "function isKStageLesson()" in src
    assert "function isRhymeWordLesson()" in src
    assert '"慢速跟读"' in src
    assert '"欢快儿歌节奏"' in src
    built = (REPO_ROOT / "templates" / "english_phonics_lab.html").read_text(encoding="utf-8")
    assert "function isKStageLesson()" in built


def test_bug05_life_math_shapes3d_decouples_experiment_from_answer_pick():
    """BUG-05：life_math_studio 立体图形实验点击与作答勾选解耦，提供独立勾选按钮。"""
    src = (REPO_ROOT / "templates_src" / "life_math_studio.src.html").read_text(encoding="utf-8")
    assert 'testid: "shape-pick-toggle"' in src
    assert "点我实验/选中" not in src
    # 确认卡片点击逻辑中不再直接翻转 picked[sh]
    card_click_block = re.search(
        r'round\.shapes\.forEach\(function \(sh\) \{[\s\S]*?cards\.appendChild\(card\);',
        src,
    )
    assert card_click_block is not None
    assert "picked[sh] = !picked[sh]" not in card_click_block.group(0)


def test_bug06_welcome_subtitle_and_drawer_tab_alignment():
    """BUG-06：首页欢迎语引导舞台上的小冒险且 100% 落于 kids-shell.woff2 首屏字集，选课抽屉左首标签零半截裁切。"""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "你好呀，我是波波！点一点右上角的「选课」，挑一个喜欢的冒险吧！" not in app_js
    m = re.search(r'function showWelcomeCompanion\(\)[\s\S]*?text:\s*"([^"]+)"', app_js)
    assert m is not None
    welcome_text = m.group(1)
    assert "舞台上的小冒险" in welcome_text
    # 守卫 1Mbps 首屏字体子集：欢迎语全部字符必须在 kids-shell.woff2 覆盖范围内
    chunks = json.loads((REPO_ROOT / "frontend" / "fonts" / "font-chunks.json").read_text(encoding="utf-8"))["chunks"]
    shell = next(c for c in chunks if c["file"] == "kids-shell.woff2")
    allowed = set()
    for part in shell["unicode_range"].split(","):
        part = part.strip().replace("U+", "")
        if "-" in part:
            a, b = part.split("-")
            for cp in range(int(a, 16), int(b, 16) + 1):
                allowed.add(chr(cp))
        else:
            allowed.add(chr(int(part, 16)))
    missing = [ch for ch in welcome_text if ch not in allowed]
    assert missing == [], f"首页欢迎语含 kids-shell.woff2 未收录字符，会破坏 1Mbps 首屏懒加载预算: {missing}"
    drawer_js = (REPO_ROOT / "frontend" / "js" / "lesson-drawer.js").read_text(encoding="utf-8")
    assert "if (activeRight <= sw.clientWidth + 1)" in drawer_js
    assert "sw.scrollLeft = 0;" in drawer_js
    css = (REPO_ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert re.search(r"\.pack-switcher\s*\{[^}]*position:\s*relative;", css)
