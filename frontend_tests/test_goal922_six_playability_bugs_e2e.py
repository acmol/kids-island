"""目标 #922：修复启蒙岛 #918 游戏深审发现的 6 项现网真实体验 Bug（先红后绿双视口 E2E 回归测试）。

覆盖全部 6 项现网体验 Bug（依据 docs/product/v2-evolution-roadmap.md §1.3）：
- BUG-01：stage_count（island-count）底部字幕不剧透答案“5 颗蛋”，保留 stage_count 模板可正常通关；
- BUG-02：block_maze（w01-coding-maze 第 1 关）仅允许前进积木时，底部提示不误提“重复”积木；
- BUG-03：hanzi_grade 手机竖屏（390×844）底部 8 字切换栏全部 8 字完整可见、第 8 字“土”零裁切；
- BUG-04：english_phonics_lab K 段（如 en-k34-rhyme-animals）隐藏国际音标 IPA，整词韵律卡使用适龄按钮与引导文案；
- BUG-05：life_math_studio（lm-shapes3d-01）点击图形卡片仅放上斜坡实验，不自动勾选答案，通过独立选择操作勾选通关；
- BUG-06：选课抽屉左首课程包标签初始零裁切 + 首页波波欢迎语与首页推荐卡一致（双视口验证）。
"""
from __future__ import annotations

import os
import re
import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)

SHOT_PREFIX = os.environ.get("KIDS_922_SHOT_PREFIX", "922-after")
IPA_PATTERN = re.compile(r"/[^/\s]{2,}/")


def _switch_pack_and_open(page, pack_id: str, lesson_id: str, wait_sel: str = '[data-testid="stage-iframe"]'):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]', state="visible", timeout=10000)
    tab = page.locator(f'[data-testid="pack-tab-{pack_id}"]')
    tab.wait_for(state="visible", timeout=10000)
    if tab.get_attribute("aria-selected") != "true":
        tab.click()
    lesson_btn = page.locator(f'[data-testid="lesson-{lesson_id}"]')
    lesson_btn.wait_for(state="visible", timeout=12000)
    lesson_btn.click()
    page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=10000)
    page.wait_for_selector(wait_sel, timeout=15000)


def test_bug01_stage_count_no_answer_spoiler(server, browser, shots_dir):
    """BUG-01：stage_count 模板（通过 stage.show 直推，目标 #1151 已移除早期体验关 island-count）开局字幕与题干不得剧透答案 5。"""
    from conftest import push_command
    page = open_page(browser, server, 1024, 768, "e2e-922-bug01")
    try:
        goto_ready(page, server["base_url"])
        push_command(page, {
            "op": "stage.show",
            "kind": "template",
            "template": "stage_count",
            "lesson_id": "w01-math-count",
            "lesson_title": "数一数恐龙蛋",
            "domain": "math",
            "pack_id": "age-4-5",
            "args": {"count": 5, "choices": [4, 5, 6], "theme": "dino"},
        })
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=15000)
        fr = active_frame(page, '[data-testid="stage-count"]', timeout_ms=15000)
        page.wait_for_timeout(350)
        shot(page, shots_dir, f"{SHOT_PREFIX}-bug01-stage-count-ipad.png")

        sub_txt = page.locator("#subtitle-text").inner_text().strip()
        prompt_txt = fr.locator('[data-testid="prompt"]').inner_text().strip()
        assert "5 颗蛋" not in sub_txt and "5颗蛋" not in sub_txt and "5" not in sub_txt, (
            f"BUG-01 剧透答案：底部字幕仍包含答案数字 5 -> {sub_txt!r}"
        )
        assert "5" not in prompt_txt, f"题干不应剧透答案 5 -> {prompt_txt!r}"
        # 确认 stage_count 模板未被误删，5 颗蛋与选 5 正常可玩
        assert fr.locator('[data-testid^="item-"]').count() == 5
        fr.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector("#reward-pop.show", timeout=10000)
    finally:
        close_page(page)


def test_bug02_block_maze_no_repeat_hint_without_repeat_block(server, browser, shots_dir):
    """BUG-02：w01-coding-maze 第 1 关只有前进积木时，提示不得误提“重复”积木。"""
    page = open_page(browser, server, 1024, 768, "e2e-922-bug02")
    try:
        goto_ready(page, server["base_url"])
        _switch_pack_and_open(page, "age-4-5", "w01-coding-maze")
        fr = active_frame(page, '[data-testid="prompt"]', timeout_ms=15000)
        page.wait_for_timeout(350)
        shot(page, shots_dir, f"{SHOT_PREFIX}-bug02-block-maze-ipad.png")

        # 确认第 1 关积木区确实没有“重复”积木
        assert fr.locator('[data-testid="pal-repeat"]').count() == 0, "第 1 关不应出现重复积木"
        assert fr.locator('[data-testid="pal-forward"]').count() >= 1, "第 1 关应有前进积木"

        # 底部提示栏与父窗口字幕均不得误提“重复”
        iframe_hint = fr.locator("#hint").inner_text().strip() if fr.locator("#hint").count() else ""
        parent_sub = page.locator("#subtitle-text").inner_text().strip()
        assert "重复" not in iframe_hint, f"BUG-02 底部提示栏误提重复积木: {iframe_hint!r}"
        assert "重复" not in parent_sub, f"BUG-02 父窗口字幕误提重复积木: {parent_sub!r}"
    finally:
        close_page(page)


def test_bug03_hanzi_grade_mobile_8_chars_no_clipping(server, browser, shots_dir):
    """BUG-03：手机竖屏 390×844 下 hanzi_grade 第 1 关 8 字切换栏第 8 字“土”不得被裁切。"""
    page = open_page(browser, server, 390, 844, "e2e-922-bug03")
    try:
        goto_ready(page, server["base_url"])
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="pack-tab-hanzi-curriculum"]', timeout=10000)
        page.click('[data-testid="pack-tab-hanzi-curriculum"]')
        page.wait_for_selector('[data-testid="hanzi-unit-hanzi-preschool_4_5-u01"]', timeout=12000)
        page.click('[data-testid="hanzi-unit-hanzi-preschool_4_5-u01"]')
        fr = active_frame(page, '[data-testid="hg-learn-board"]', timeout_ms=15000)
        page.wait_for_timeout(350)
        shot(page, shots_dir, f"{SHOT_PREFIX}-bug03-hanzi-grade-mobile.png")

        geo = fr.evaluate(
            """() => {
                const pocket = document.querySelector('[data-testid="hg-pocket"]');
                const pr = pocket.getBoundingClientRect();
                const slots = Array.from(pocket.querySelectorAll('.hg-slot')).map((el) => {
                    const r = el.getBoundingClientRect();
                    return {
                        text: el.textContent.trim(),
                        left: r.left,
                        right: r.right,
                        top: r.top,
                        bottom: r.bottom,
                        width: r.width,
                        height: r.height,
                    };
                });
                const learn = document.querySelector('.hg-learn').getBoundingClientRect();
                const acts = document.querySelector('.hg-actions').getBoundingClientRect();
                return {
                    viewportWidth: window.innerWidth,
                    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 2,
                    pocketOverflowX: pocket.scrollWidth > pocket.clientWidth + 2,
                    pocketRect: { left: pr.left, right: pr.right, top: pr.top, bottom: pr.bottom },
                    learnBottom: learn.bottom,
                    actsTop: acts.top,
                    slots,
                };
            }"""
        )
        assert not geo["docOverflow"], f"手机竖屏整页横向溢出: {geo}"
        assert len(geo["slots"]) == 8, f"预期第 1 关 8 个汉字，实际: {geo['slots']}"
        assert not geo["pocketOverflowX"], f"BUG-03 8 字栏存在横向滚动裁切: {geo}"
        pr = geo["pocketRect"]
        for s in geo["slots"]:
            assert s["left"] >= pr["left"] - 1 and s["right"] <= pr["right"] + 1, (
                f"BUG-03 字槽 {s['text']!r} 超出字袋边界: slot={s}, pocket={pr}"
            )
            assert s["right"] <= geo["viewportWidth"] - 1, (
                f"BUG-03 字槽 {s['text']!r} 超出手机视口右边界: slot={s}, vw={geo['viewportWidth']}"
            )
        assert pr["top"] >= geo["learnBottom"] - 2, f"字袋与字卡重叠: {geo}"
        assert geo["actsTop"] >= pr["bottom"] - 2, f"字袋与操作按钮重叠: {geo}"
    finally:
        close_page(page)


def test_bug04_english_phonics_k_stage_no_ipa_and_rhyme_labels(server, browser, shots_dir):
    """BUG-04：english_phonics_lab K 段隐藏国际音标 IPA，整词韵律卡按钮文案适龄。"""
    page = open_page(browser, server, 1024, 768, "e2e-922-bug04")
    try:
        goto_ready(page, server["base_url"])
        _switch_pack_and_open(page, "english", "en-k34-rhyme-animals")
        fr = active_frame(page, '[data-testid="mode-letter-explore"]', timeout_ms=15000)
        page.wait_for_timeout(350)
        shot(page, shots_dir, f"{SHOT_PREFIX}-bug04-english-phonics-ipad.png")

        board_txt = fr.locator('[data-testid="mode-letter-explore"]').inner_text()
        btn_name_txt = fr.locator('[data-testid="btn-say-name"]').inner_text().strip()
        btn_sound_txt = fr.locator('[data-testid="btn-say-sound"]').inner_text().strip()

        assert not IPA_PATTERN.search(board_txt), (
            f"BUG-04 K 小班页面仍展示国际音标 IPA: {IPA_PATTERN.findall(board_txt)!r} | text={board_txt!r}"
        )
        assert btn_name_txt != "听字母名", f"BUG-04 整词韵律卡不应显示“听字母名”: {btn_name_txt!r}"
        assert btn_sound_txt != "听自然音", f"BUG-04 整词韵律卡不应显示“听自然音”: {btn_sound_txt!r}"
        assert "字母精灵" not in board_txt, f"BUG-04 整词韵律卡不应把 Hello! 称作字母精灵: {board_txt!r}"

        # 再验证 K 中班字母课也对幼儿隐藏 IPA 音标（保留字母名/自然音教学）
        _switch_pack_and_open(page, "english", "en-k45-alpha-ag")
        fr2 = active_frame(page, '[data-testid="mode-letter-explore"]', timeout_ms=15000)
        page.wait_for_timeout(250)
        k45_txt = fr2.locator('[data-testid="mode-letter-explore"]').inner_text()
        assert not IPA_PATTERN.search(k45_txt), (
            f"BUG-04 K 中班页面仍展示国际音标 IPA: {IPA_PATTERN.findall(k45_txt)!r}"
        )
    finally:
        close_page(page)


def test_bug05_life_math_shapes3d_experiment_decoupled_from_pick(server, browser, shots_dir):
    """BUG-05：lm-shapes3d-01 点图形卡片仅做斜坡实验，不自动勾选为答案。"""
    page = open_page(browser, server, 1024, 768, "e2e-922-bug05")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "lm-shapes3d-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="shapes-lab-canvas"]', timeout_ms=15000)
        page.wait_for_timeout(350)

        # 点击正方体做实验：应触发斜坡实验，但不应自动勾选为答案
        fr.locator('[data-testid="shape-card-cube"]').click()
        page.wait_for_timeout(350)
        shot(page, shots_dir, f"{SHOT_PREFIX}-bug05-life-math-shapes3d-ipad.png")

        note_txt = fr.locator("#s3-lab-note").text_content() or ""
        assert "正方体" in note_txt, f"点击正方体未触发斜坡实验说明: {note_txt!r}"
        cube_cls = fr.locator('[data-testid="shape-card-cube"]').get_attribute("class") or ""
        assert "picked" not in cube_cls.split(), (
            f"BUG-05 点击正方体做实验时误自动勾选答案: class={cube_cls!r}"
        )

        # 通过独立勾选按钮勾选圆柱与球体并成功提交过关
        pick_toggle = fr.locator('[data-testid="shape-pick-toggle"]')
        assert pick_toggle.count() == 1, "实验结果区缺少独立的“选它作答/取消选择”按钮"
        fr.locator('[data-testid="shape-card-cylinder"]').click()
        page.wait_for_timeout(150)
        pick_toggle.click()
        fr.locator('[data-testid="shape-card-sphere"]').click()
        page.wait_for_timeout(150)
        pick_toggle.click()
        fr.locator('[data-testid="lm-submit"]').click()
        page.wait_for_timeout(750)
        # 应顺利进入第 2 回合（题干变化）
        p2 = fr.locator(".lm-prompt").inner_text()
        assert "堆叠" in p2 or "叠" in p2, f"第 1 回合未能正常通过进入第 2 回合: {p2!r}"
        # 校验手机竖屏 390×844 下新增实验选择条同样零溢出
        page_m = open_page(browser, server, 390, 844, "e2e-922-bug05-mobile")
        try:
            goto_ready(page_m, server["base_url"])
            open_lesson(page_m, "lm-shapes3d-01", '[data-testid="stage-iframe"]')
            fr_m = active_frame(page_m, '[data-testid="shapes-lab-canvas"]', timeout_ms=15000)
            page_m.wait_for_timeout(300)
            fr_m.locator('[data-testid="shape-card-cube"]').click()
            page_m.wait_for_timeout(250)
            shot(page_m, shots_dir, f"{SHOT_PREFIX}-bug05-life-math-shapes3d-mobile.png")
            overflow_m = fr_m.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
            assert not overflow_m, "手机竖屏下 life_math_studio 实验结果条出现横向溢出"
            assert "picked" not in (fr_m.locator('[data-testid="shape-card-cube"]').get_attribute("class") or "").split()
        finally:
            close_page(page_m)
    finally:
        close_page(page)


def test_bug06a_welcome_subtitle_matches_quick_play(server, browser, shots_dir):
    """BUG-06a：首页已有推荐卡时，波波欢迎语应与首页推荐卡一致（双视口）。"""
    for vw, vh, tag in ((1024, 768, "ipad"), (390, 844, "mobile")):
        page = open_page(browser, server, vw, vh, f"e2e-922-bug06a-{tag}")
        try:
            goto_ready(page, server["base_url"])
            page.wait_for_timeout(350)
            shot(page, shots_dir, f"{SHOT_PREFIX}-bug06-welcome-{tag}.png")

            has_quick = page.locator('[data-testid="quick-play-list"] button, .quick-play-card').count() > 0
            welcome_sub = page.locator("#subtitle-text").inner_text().strip()
            assert has_quick, f"{tag} 首页应渲染推荐卡"
            assert "点一点右上角的「选课」，挑一个喜欢的冒险吧" not in welcome_sub, (
                f"BUG-06a ({tag}) 首页已有推荐卡但波波欢迎语仍只让点右上角选课: {welcome_sub!r}"
            )
            assert_layout(page, vw, vh, f"922-welcome-{tag}")
        finally:
            close_page(page)


def test_bug06b_drawer_first_tab_no_left_clipping(server, browser, shots_dir):
    """BUG-06b：选课抽屉初始打开时，左首课程包标签与激活标签零左边界半截裁切（双视口）。"""
    for vw, vh, tag in ((1024, 768, "ipad"), (390, 844, "mobile")):
        page = open_page(browser, server, vw, vh, f"e2e-922-bug06b-{tag}")
        try:
            goto_ready(page, server["base_url"])
            page.click('[data-testid="open-lessons"]')
            page.wait_for_selector('[data-testid="pack-switcher"]', state="visible", timeout=10000)
            page.wait_for_timeout(300)
            shot(page, shots_dir, f"{SHOT_PREFIX}-bug06-drawer-{tag}.png")

            tab_geo = page.evaluate(
                """() => {
                    const sw = document.querySelector('[data-testid="pack-switcher"]');
                    const sr = sw.getBoundingClientRect();
                    const tabs = Array.from(sw.querySelectorAll('.pack-tab')).map((el, idx) => {
                        const r = el.getBoundingClientRect();
                        return {
                            idx,
                            packId: el.dataset.packId,
                            active: el.classList.contains('active'),
                            title: (el.querySelector('.pack-tab-title') || el).textContent.trim(),
                            left: r.left,
                            right: r.right,
                            width: r.width,
                        };
                    });
                    const partiallyClippedLeft = tabs.filter(
                        (t) => t.left < sr.left - 1 && t.right > sr.left + 1
                    );
                    const activeTab = tabs.find((t) => t.active) || null;
                    return {
                        scrollLeft: sw.scrollLeft,
                        swLeft: sr.left,
                        swRight: sr.right,
                        swWidth: sr.width,
                        tabs,
                        activeTab,
                        partiallyClippedLeft,
                    };
                }"""
            )
            assert tab_geo["activeTab"] is not None, f"未找到激活课程包标签: {tab_geo}"
            at = tab_geo["activeTab"]
            assert at["left"] >= tab_geo["swLeft"] - 1 and at["right"] <= tab_geo["swRight"] + 1, (
                f"BUG-06b ({tag}) 激活标签未完整可见: active={at}, sw=[{tab_geo['swLeft']}, {tab_geo['swRight']}]"
            )
            assert tab_geo["partiallyClippedLeft"] == [], (
                f"BUG-06b ({tag}) 选课抽屉左首标签被左边界半截裁切: clipped={tab_geo['partiallyClippedLeft']}, "
                f"scrollLeft={tab_geo['scrollLeft']}, sw=[{tab_geo['swLeft']}, {tab_geo['swRight']}]"
            )
            assert_layout(page, vw, vh, f"922-drawer-{tag}")
        finally:
            close_page(page)
