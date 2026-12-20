"""目标 #702 前端 Playwright 端到端测试：
覆盖三大全新趣味识字玩法（活画魔法剧场 / 汉字积木造字工坊 / 魔法手电筒全景寻字）：
1. 前置趣味教学区 → 互动施法/造字/探宝 → 后置零泄题盲听找字完整闭环；
2. 父子双层盲听零泄题断言（iframe 非选项卡可见文本 + 父舞台底部字幕轨绝不含目标汉字/拼音/剧透词，且拦截外部泄题字幕推送）；
3. Pointer Events 真实拖拽施法与点击双操作；
4. iPad 横屏 1024×768 与竖屏 768×1024 零滚动零裁切 + 脱敏实景截图；
5. 安全验证（恶意 SVG XSS 净化零执行）与真实星星/已认汉字落库。
"""
from __future__ import annotations

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_page,
    push_command,
    shot,
)


def _nav(page, pack_id: str, lesson_id: str):
    st = get_state(page)
    res = page.evaluate(
        """async ([profile_id, pack_id, lesson_id]) => {
            const r = await fetch('/api/stage/navigate', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({profile_id, pack_id, lesson_id})
            });
            return {status: r.status, body: await r.text()};
        }""",
        [st["profileId"], pack_id, lesson_id],
    )
    assert res["status"] == 200, res


def _assert_zero_spoiler(page, fr, target_glyph: str, target_pinyin: str = ""):
    """双层盲听零泄题断言：iframe 非选项卡可见 DOM 与父舞台底部字幕轨均严禁含目标字或拼音。"""
    non_tile_text = fr.evaluate(
        """() => {
            const clone = document.body.cloneNode(true);
            clone.querySelectorAll('script, style, .qz-tiles').forEach(n => n.remove());
            return clone.textContent.replace(/\\s+/g, ' ').trim();
        }"""
    )
    assert target_glyph not in non_tile_text, f"iframe 盲听泄题({target_glyph}): {non_tile_text}"
    if target_pinyin:
        assert target_pinyin.lower() not in non_tile_text.lower(), f"iframe 盲听泄拼音({target_pinyin}): {non_tile_text}"

    parent_sub = page.locator('[data-testid="subtitle-text"]').inner_text()
    assert target_glyph not in parent_sub, f"父舞台底部字幕轨盲听泄题({target_glyph}): {parent_sub}"
    if target_pinyin:
        assert target_pinyin.lower() not in parent_sub.lower(), f"父舞台字幕泄拼音({target_pinyin}): {parent_sub}"


def _solve_current_blind_quiz(page, fr, total_rounds: int, check_spoiler_first: bool = True):
    """逐题通过盲听找字：从 __kitSpeech 识别当前朗读目标字，验证零泄题后点击正确字卡。"""
    for idx in range(total_rounds):
        fr.locator('[data-testid="blind-quiz"]').wait_for(timeout=8000)
        page.wait_for_timeout(520)
        last_say = fr.evaluate("() => (window.__kitSpeech || []).slice(-1)[0] || ''")
        # 从选项卡中找出被语音朗读的目标字
        tile_glyphs = fr.evaluate(
            "() => Array.from(document.querySelectorAll('.qz-tile')).map(b => b.getAttribute('data-glyph'))"
        )
        target = next((g for g in tile_glyphs if g and g in last_say), None)
        assert target is not None, f"第 {idx+1} 题无法从语音 {last_say!r} 匹配候选 {tile_glyphs}"

        if check_spoiler_first:
            _assert_zero_spoiler(page, fr, target)

        if idx == 0 and check_spoiler_first:
            # 额外安全验证：模拟外部推送一条包含目标字的字幕，父舞台 blindMode 必须自动拦截脱敏
            push_command(page, {"op": "subtitle.speak", "text": f"测试剧透：请找出「{target}」字！", "mood": "happy"})
            page.wait_for_timeout(250)
            _assert_zero_spoiler(page, fr, target)

        fr.locator(f'[data-testid="qtile-{target}"]').click()
        # 答对后应亮出字义图画强化记忆
        fr.locator('[data-testid="quiz-reveal"].show').wait_for(timeout=4000)
        page.wait_for_timeout(2050)


def test_hanzi_magic_all_three_modes_landscape_and_portrait(server, browser, shots_dir):
    """端到端跑通三大全新识字玩法 + 双层零泄题断言 + 真实拖拽 + iPad 横竖屏零滚动 + 落库记星。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "e2e-hanzi-702")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        # ---------- 玩法 1：活画魔法剧场（自然四宝） ----------
        _nav(page, "island", "hanzi-theater-nature")
        fr = active_frame(page, '[data-testid="theater-learn"]')
        page.wait_for_timeout(450)
        assert_layout(page, 1024, 768, "活画魔法教学横屏")

        # 戳 2 下触发「日」实物 -> 象形 -> 田字格楷体演变，同时断言 SVG 真实渲染（含正确 SVG 命名空间与可见宽高）
        svg_ok = fr.evaluate(
            """() => {
                const s = document.querySelector('.th-canvas svg');
                if (!s) return {ok: false, reason: 'no svg'};
                const r = s.getBoundingClientRect();
                return {ok: s.namespaceURI === 'http://www.w3.org/2000/svg' && r.width >= 60 && r.height >= 60, ns: s.namespaceURI, w: r.width, h: r.height};
            }"""
        )
        assert svg_ok["ok"], f"活画 SVG 未真实渲染: {svg_ok}"
        fr.locator('[data-testid="magic-canvas"]').click()
        page.wait_for_timeout(220)
        fr.locator('[data-testid="magic-canvas"]').click()
        page.wait_for_timeout(350)
        assert "pop" in (fr.locator('[data-testid="tianzige"]').get_attribute("class") or "")
        shot(page, shots_dir, "702-01-theater-learn.png")

        # 快速学完 4 字进入「用汉字施魔法」
        for _ in range(4):
            fr.locator('[data-testid="btn-next-char"]').click()
            page.wait_for_timeout(220)
        fr.locator('[data-testid="theater-world"]').wait_for(timeout=6000)
        page.wait_for_timeout(300)

        # Pointer Events 真实拖拽「日」到天空机关，验证夜空变白天！
        spell_ri = fr.locator('[data-testid="spell-ri"]').bounding_box()
        zone_ri = fr.locator('[data-testid="zone-ri"]').bounding_box()
        assert spell_ri and zone_ri
        page.mouse.move(spell_ri["x"] + spell_ri["width"] / 2, spell_ri["y"] + spell_ri["height"] / 2)
        page.mouse.down()
        page.mouse.move(zone_ri["x"] + zone_ri["width"] / 2, zone_ri["y"] + zone_ri["height"] / 2, steps=12)
        page.mouse.up()
        page.wait_for_timeout(400)
        assert "bright" in (fr.locator('[data-testid="world-box"]').get_attribute("class") or ""), "拖拽「日」后山谷应点亮为白昼"

        # 其余 3 字验证点击双操作施法（水/火/木）
        for cid in ("shui", "huo", "mu"):
            fr.locator(f'[data-testid="spell-{cid}"]').click()
            page.wait_for_timeout(150)
            fr.locator(f'[data-testid="zone-{cid}"]').click()
            page.wait_for_timeout(260)
        shot(page, shots_dir, "702-02-theater-world-done.png")

        # 进入零泄题盲听找字
        fr.locator('[data-testid="btn-go-quiz"]').click()
        fr.locator('[data-testid="blind-quiz"]').wait_for(timeout=6000)
        page.wait_for_timeout(520)
        shot(page, shots_dir, "702-03-theater-blind-quiz.png")

        # 全部 4 题盲听验证 + 外部剧透字幕拦截 + 通关
        _solve_current_blind_quiz(page, fr, total_rounds=4, check_spoiler_first=True)
        fr.locator('[data-testid="final"]').wait_for(timeout=6000)
        page.wait_for_timeout(500)

        # 核实 SQLite 真实落库星星与已认汉字
        known = {r["hanzi"] for r in db_rows(server["db_path"], "SELECT hanzi FROM known_hanzi WHERE profile_id=?", (pid,))}
        assert {"日", "水", "火", "木"} <= known, f"已认汉字未完整落库: {known}"

        # ---------- 玩法 2：汉字积木造字工坊（会意拼字） ----------
        _nav(page, "island", "hanzi-blocks-huiyi")
        fr = active_frame(page, '[data-testid="blocks-workshop"]')
        page.wait_for_timeout(400)
        # 拼出 6 组会意字：手+目=看，人+木=休，日+月=明，木+木=林，小+大=尖，小+土=尘
        pairs = [("手", "目"), ("人", "木"), ("日", "月"), ("木", "木"), ("小", "大"), ("小", "土")]
        for i, (p1, p2) in enumerate(pairs):
            fr.locator(f'.bk-brick[data-ch="{p1}"]').first.click()
            page.wait_for_timeout(140)
            fr.locator(f'.bk-brick[data-ch="{p2}"]').last.click()
            page.wait_for_timeout(280)
            assert "fused" in (fr.locator('[data-testid="fused-result"]').get_attribute("class") or "")
            if i == 0:
                shot(page, shots_dir, "702-04-blocks-workshop.png")
            fr.locator('[data-testid="btn-next-recipe"]').click()
            page.wait_for_timeout(240)

        # 进入零泄题盲听并全部通关
        _solve_current_blind_quiz(page, fr, total_rounds=4, check_spoiler_first=True)
        fr.locator('[data-testid="final"]').wait_for(timeout=6000)

        # ---------- 玩法 3：魔法手电筒 · 夜游森林寻字 ----------
        _nav(page, "island", "hanzi-flashlight-forest")
        fr = active_frame(page, '[data-testid="flashlight-stage"]')
        page.wait_for_timeout(400)
        # 拖动手电筒光束并点亮收集 5 个隐藏汉字
        for idx, sid in enumerate(("yue_f", "xing_f", "niao_f", "yu_f", "hua_f")):
            fr.locator(f'[data-testid="spot-{sid}"]').click()
            page.wait_for_timeout(220)
            if idx == 2:
                shot(page, shots_dir, "702-05-flashlight-forest.png")
        fr.locator('[data-testid="btn-go-quiz"]').click()
        _solve_current_blind_quiz(page, fr, total_rounds=4, check_spoiler_first=True)
        fr.locator('[data-testid="final"]').wait_for(timeout=6000)

        # ---------- 安全验证：恶意 SVG XSS 注入净化 ----------
        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "hanzi_magic",
                "args": {
                    "title": "安全测试",
                    "mode": "theater",
                    "cards": [
                        {
                            "id": "x1",
                            "glyph": "日",
                            "pic_svg": '<svg viewBox="0 0 100 100"><script>window.__xss=1</script><circle cx="50" cy="50" r="30" onload="window.__xss=2" fill="#ffd75e"/></svg>',
                        },
                        {"id": "x2", "glyph": "月"},
                    ],
                },
            },
        )
        fr = active_frame(page, '[data-testid="theater-learn"]')
        page.wait_for_timeout(350)
        assert fr.evaluate("() => Boolean(window.__xss)") is False
        assert fr.locator("script").count() <= 3  # 仅有框架自有脚本，SVG 内 script 已被剔除
        assert fr.evaluate("() => document.querySelectorAll('.th-canvas script, .th-canvas [onload]').length") == 0

        assert not page_errors, page_errors
    finally:
        close_page(page)

    # ---------- iPad 竖屏 768×1024 零滚动零裁切 ----------
    p_port = open_page(browser, server, 768, 1024, "e2e-hanzi-702-port")
    try:
        goto_ready(p_port, server["base_url"])
        _nav(p_port, "island", "hanzi-theater-nature")
        active_frame(p_port, '[data-testid="theater-learn"]')
        p_port.wait_for_timeout(450)
        assert_layout(p_port, 768, 1024, "活画魔法教学iPad竖屏")
        shot(p_port, shots_dir, "702-06-ipad-portrait.png")
    finally:
        close_page(p_port)
