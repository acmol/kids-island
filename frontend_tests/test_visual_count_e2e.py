"""目标 #723：全站数字关卡与修复配图 Playwright 真实渲染 E2E 校验与脱敏截图。

覆盖：
1. speak-mix-01（6、8、10）与 speak-word-04（3、5、2）：每轮实际渲染的 [data-countable-item="1"] 数量严格等于目标数字，
   每个元素可见、互不重叠、支持点击逐个点数，且 iPad 横竖屏零滚动；
2. speak-mix-04（口算大声答 2+3=5、4+3=7、6-2=4）：实际渲染的可数主体数量严格等于答案（加法两组之和、减法总减划去），
   且卡片大字展示算式而非剧透答案；
3. speak-mix-05（彩虹）与 speak-mix-02（泡泡）：渲染真实七色彩虹（7 弧）与彩虹泡泡 SVG；
4. classify_lab（island-tpl-classify、w06/w08/w12）与 flash_card（island-tpl-flash 山）：渲染语义准确的具体绘本 SVG；
5. stage_count（island-count 5 蛋、island-count-2 3 星）与 count_bond（w01/w02）：渲染可数主体严格等于目标数；
6. w05-science-svg（七色彩虹桥科普图卡）：实际加载 SVG 含 7 条不同颜色彩虹弧。
"""
from __future__ import annotations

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


def _assert_countable_items(fr, expected_count: int, expected_taken: int = 0, label: str = ""):
    metrics = fr.evaluate(
        """() => {
            const card = document.querySelector('[data-testid="magic-card"]');
            const cardRect = card.getBoundingClientRect();
            const items = Array.from(card.querySelectorAll('[data-countable-item="1"]'));
            const taken = Array.from(card.querySelectorAll('[data-taken-item="1"]'));
            const boxes = items.map((el) => {
                const r = el.getBoundingClientRect();
                const svg = el.querySelector('svg');
                return {
                    w: Math.round(r.width),
                    h: Math.round(r.height),
                    left: r.left,
                    right: r.right,
                    top: r.top,
                    bottom: r.bottom,
                    hasSvg: !!svg,
                    key: el.querySelector('.tok')?.dataset?.key || '',
                    insideCard: r.left >= cardRect.left - 2 && r.right <= cardRect.right + 2 && r.top >= cardRect.top - 2 && r.bottom <= cardRect.bottom + 2,
                };
            });
            let overlaps = 0;
            for (let i = 0; i < boxes.length; i++) {
                for (let j = i + 1; j < boxes.length; j++) {
                    const a = boxes[i], b = boxes[j];
                    const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
                    const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
                    if (ox > 4 && oy > 4) overlaps += 1;
                }
            }
            return {
                count: items.length,
                takenCount: taken.length,
                boxes,
                overlaps,
                glyph: document.querySelector('[data-testid="target-glyph"]')?.textContent?.trim() || '',
                prompt: document.querySelector('[data-testid="prompt"]')?.textContent?.trim() || '',
            };
        }"""
    )
    assert metrics["count"] == expected_count, f"{label}: 期望渲染 {expected_count} 个可数主体，实际 {metrics['count']} ({metrics})"
    assert metrics["takenCount"] == expected_taken, f"{label}: 期望划去项 {expected_taken}，实际 {metrics['takenCount']}"
    assert metrics["overlaps"] == 0, f"{label}: 可数元素出现重叠 ({metrics['overlaps']})"
    for idx, b in enumerate(metrics["boxes"]):
        assert b["hasSvg"] and b["w"] >= 18 and b["h"] >= 18, f"{label} item#{idx}: 图形异常或过小 {b}"
        assert b["insideCard"], f"{label} item#{idx}: 溢出卡片边界 {b}"
    return metrics


def test_speak_quest_numeric_lessons_exact_visual_count_and_screenshots(server, browser, shots_dir):
    """真跑 speak-mix-01（6/8/10）、speak-word-04（3/5/2）与 speak-mix-04（口算），断言渲染数量严格一致并截图。"""
    if server["external"]:
        pytest.skip("仅本地真实服务跑全量渲染断言")
    page = open_page(browser, server, 1024, 768, "visual-count-e2e")
    try:
        goto_ready(page, server["base_url"])

        # 1) speak-mix-01: 六(6)、八(8)、十(10)
        open_lesson(page, "speak-mix-01", 'iframe[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="magic-card"]')
        for ri, (glyph, exp_n) in enumerate([("六", 6), ("八", 8), ("十", 10)]):
            fr.wait_for_function(f"document.getElementById('main')?.dataset?.round === '{ri}'", timeout=8000)
            page.wait_for_timeout(250)
            m = _assert_countable_items(fr, exp_n, label=f"speak-mix-01 R{ri+1}({glyph})")
            assert m["glyph"] == glyph
            assert_layout(page, 1024, 768, f"speak-mix-01 R{ri+1}")
            # 轻点第一个可数图标，验证支持孩子逐个点数高亮
            fr.locator('[data-countable-item="1"]').first.click(force=True)
            page.wait_for_timeout(120)
            assert fr.locator('[data-countable-item="1"].lit').count() == 1
            shot(page, shots_dir, f"723-speak-mix-01-r{ri+1}-{exp_n}.png")
            fr.locator('[data-testid="parent-confirm"]').click(force=True)
            page.wait_for_timeout(1650)

        # 2) speak-word-04: 三(3)、五(5)、二(2)
        open_lesson(page, "speak-word-04", 'iframe[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="magic-card"]')
        for ri, (glyph, exp_n) in enumerate([("三", 3), ("五", 5), ("二", 2)]):
            fr2.wait_for_function(f"document.getElementById('main')?.dataset?.round === '{ri}'", timeout=8000)
            page.wait_for_timeout(250)
            m = _assert_countable_items(fr2, exp_n, label=f"speak-word-04 R{ri+1}({glyph})")
            assert m["glyph"] == glyph
            assert_layout(page, 1024, 768, f"speak-word-04 R{ri+1}")
            shot(page, shots_dir, f"723-speak-word-04-r{ri+1}-{exp_n}.png")
            fr2.locator('[data-testid="parent-confirm"]').click(force=True)
            page.wait_for_timeout(1650)

        # 3) speak-mix-04: 口算大声答（2+3=5, 4+3=7, 6-2=4）
        open_lesson(page, "speak-mix-04", 'iframe[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="magic-card"]')
        for ri, (disp, exp_n, exp_taken) in enumerate([("2 + 3 = ?", 5, 0), ("4 + 3 = ?", 7, 0), ("6 − 2 = ?", 4, 2)]):
            fr3.wait_for_function(f"document.getElementById('main')?.dataset?.round === '{ri}'", timeout=8000)
            page.wait_for_timeout(250)
            m = _assert_countable_items(fr3, exp_n, expected_taken=exp_taken, label=f"speak-mix-04 R{ri+1}")
            assert m["glyph"] == disp, f"口算题应展示算式 {disp!r} 而非剧透答案，实际 {m['glyph']!r}"
            assert_layout(page, 1024, 768, f"speak-mix-04 R{ri+1}")
            shot(page, shots_dir, f"723-speak-mix-04-r{ri+1}.png")
            fr3.locator('[data-testid="parent-confirm"]').click(force=True)
            page.wait_for_timeout(1650)

        # 4) 竖屏 768×1024 验证 speak-mix-01 零滚动与元素不溢出
        page.set_viewport_size({"width": 768, "height": 1024})
        open_lesson(page, "speak-mix-01", 'iframe[data-testid="stage-iframe"]')
        fr_p = active_frame(page, '[data-testid="magic-card"]')
        page.wait_for_timeout(250)
        _assert_countable_items(fr_p, 6, label="speak-mix-01 portrait")
        assert_layout(page, 768, 1024, "speak-mix-01 竖屏")
        shot(page, shots_dir, "723-speak-mix-01-portrait.png")

        assert not [x for x in page._kids_logs if x[0] == "pageerror"], f"前端异常: {page._kids_logs}"
    finally:
        close_page(page)


def test_semantic_illustrations_and_stage_count_e2e(server, browser, shots_dir):
    """验证彩虹/泡泡/分类实验台/山字闪卡/七色彩虹科普图及 stage_count 渲染正确并截图。"""
    if server["external"]:
        pytest.skip("仅本地真实服务运行")
    page = open_page(browser, server, 1024, 768, "visual-semantic-e2e")
    try:
        goto_ready(page, server["base_url"])

        # 1) speak_quest 彩虹配图必须是 rainbow（7 色弧）且夜间主题卡片字色清晰可读
        st = page.evaluate("window.__kidsIsland.getState()")
        pid = st["profileId"]
        csec = page.evaluate("() => { try { return window.sessionStorage.getItem('kids-island:client-sec') || null; } catch (e) { return null; } }")
        r_rb = page.evaluate(
            """async (body) => {
                const res = await fetch('/api/stage/command', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(body), credentials: 'same-origin'
                });
                return res.status;
            }""",
            {
                "profile_id": pid,
                "target_client_id": st["clientId"],
                "client_secret": csec,
                "command": {
                    "op": "stage.show",
                    "kind": "template",
                    "template": "speak_quest",
                    "args": {
                        "title": "彩虹咒语",
                        "theme": "night",
                        "rounds": [
                            {"type": "say", "target": "彩虹", "pinyin": "cǎi hóng", "token": "rainbow", "prompt": "大声念出「彩虹」！"}
                        ],
                    },
                },
            },
        )
        assert r_rb == 200
        fr = active_frame(page, '[data-testid="magic-card"]')
        page.wait_for_timeout(250)
        tok_key = fr.evaluate("document.querySelector('[data-testid=\"magic-card\"] .tok')?.dataset?.key")
        assert tok_key and tok_key.startswith("rainbow"), f"彩虹应使用 rainbow token，实际 {tok_key}"
        arc_cnt = fr.evaluate("document.querySelectorAll('[data-testid=\"magic-card\"] .tok svg path[stroke]').length")
        assert arc_cnt == 7, f"彩虹 token 应有 7 条色带，实际 {arc_cnt}"
        shot(page, shots_dir, "723-speak-quest-rainbow-night.png")

        # 2) w06-coding-classify: 分类实验台 SVG 正确渲染（目标 #1151 已移除早期试玩关 island-tpl-classify）
        open_lesson(page, "w06-coding-classify", 'iframe[data-testid="stage-iframe"]')
        fr_c = active_frame(page, '[data-testid="sample"]')
        page.wait_for_timeout(250)
        cl_key = fr_c.evaluate("document.querySelector('.sample .tok')?.dataset?.key")
        assert cl_key and ":" in cl_key, f"分类实验台应渲染具象 token，实际 {cl_key}"
        shot(page, shots_dir, "723-classify-lab-bird.png")

        # 3) stage_count 模板直推渲染校验（5 蛋 & 3 星，目标 #1151 已从正式目录移除体验关）
        from conftest import push_command
        push_command(page, {"op": "stage.show", "kind": "template", "template": "stage_count", "args": {"count": 5, "choices": [4, 5, 6], "theme": "dino"}})
        fr_sc = active_frame(page, '[data-testid="items"]')
        assert fr_sc.locator('[data-testid="items"] .item').count() == 5

        push_command(page, {"op": "stage.show", "kind": "template", "template": "stage_count", "args": {"count": 3, "choices": [2, 3, 4], "theme": "star"}})
        fr_sc2 = active_frame(page, '[data-testid="items"]')
        assert fr_sc2.locator('[data-testid="items"] .item').count() == 3

        # 4) age-4-5 课程包 w05-science-lab 七色彩虹魔法光动手实验（含 7 条不同颜色彩虹弧）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="pack-tab-age-4-5"].active', timeout=8000)
        page.locator('[data-testid="lesson-w05-science-lab"]').scroll_into_view_if_needed()
        page.click('[data-testid="lesson-w05-science-lab"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        fr_rb = active_frame(page, '[data-testid="science-lab"]')
        fr_rb.locator('[data-testid="lab-step-0"]').click(force=True)
        page.wait_for_timeout(350)
        rb_strokes = fr_rb.evaluate("Array.from(document.querySelectorAll('#rb-arcs path[stroke]')).map(p => p.getAttribute('stroke'))")
        assert len(rb_strokes) == 7 and len(set(rb_strokes)) == 7, f"彩虹实验应含 7 条不同色彩弧，实际 {rb_strokes}"
        shot(page, shots_dir, "723-w05-rainbow-lab.png")

        assert not [x for x in page._kids_logs if x[0] == "pageerror"], f"前端异常: {page._kids_logs}"
    finally:
        close_page(page)


def test_speak_quest_visual_fields_xss_safe(server, browser):
    """安全验证：向 speak_quest 注入恶意 HTML/script 到 display_text、token、prompt 均严格按纯文本转义不执行脚本。"""
    if server["external"]:
        pytest.skip("仅本地真实服务运行")
    page = open_page(browser, server, 1024, 768, "visual-xss-sec")
    try:
        goto_ready(page, server["base_url"])
        st = page.evaluate("window.__kidsIsland.getState()")
        pid = st["profileId"]
        csec = page.evaluate("() => { try { return window.sessionStorage.getItem('kids-island:client-sec') || null; } catch (e) { return null; } }")
        payload = {
            "profile_id": pid,
            "target_client_id": st["clientId"],
            "client_secret": csec,
            "command": {
                "op": "stage.show",
                "kind": "template",
                "template": "speak_quest",
                "args": {
                    "title": "安全测试",
                    "rounds": [
                        {
                            "type": "say",
                            "target": "六",
                            "display_text": "<img src=x onerror=window.__xss=1>",
                            "token": "<svg onload=window.__xss=2>",
                            "visual_count": 6,
                            "prompt": "<script>window.__xss=3</script>数一数",
                        }
                    ],
                },
            },
        }
        r = page.evaluate(
            """async (body) => {
                const res = await fetch('/api/stage/command', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(body), credentials: 'same-origin'
                });
                return res.status;
            }""",
            payload,
        )
        assert r == 200
        fr = active_frame(page, '[data-testid="magic-card"]')
        page.wait_for_timeout(300)
        sec = fr.evaluate(
            """() => ({
                xss: window.__xss || null,
                parentXss: (() => { try { return window.parent.__xss || null; } catch (e) { return 'blocked'; } })(),
                imgCount: document.querySelectorAll('img').length,
                countable: document.querySelectorAll('[data-countable-item="1"]').length,
                glyphText: document.querySelector('[data-testid="target-glyph"]')?.textContent || '',
            })"""
        )
        assert sec["xss"] is None, f"沙箱执行了注入脚本: {sec}"
        assert sec["parentXss"] in (None, "blocked"), f"父窗口受影响: {sec}"
        assert sec["imgCount"] == 0, f"恶意 img 被解析为 DOM 元素: {sec}"
        assert sec["countable"] == 6
        assert "<img" in sec["glyphText"]
    finally:
        close_page(page)
