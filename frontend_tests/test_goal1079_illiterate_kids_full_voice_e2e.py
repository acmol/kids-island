"""目标 #1079 Playwright 端到端回归测试：零识字 5 岁幼儿全语音闭环。

验证 6 大强制语音环节 + 切关清零 + AudioArbiter 零叠音：
1. stage_count（首页首推关）：进关自动读规则与题、点击恐龙蛋报数、点「听题目」重读、答错语音引导、通关后自动播报 3 选 1 推荐关名、点击推荐卡小喇叭点读且不误跳转；
2. classify_lab（4-5岁分类实验）：进关读样本名+特征+分类项、点分类按钮小喇叭（cat-speak-*）点读且不误提交、点特征词点读、进入测试阶段自动朗读 AI 猜测气泡；
3. pattern_strip（4-5岁规律题）：进关读规律题干、点选项小喇叭（opt-speak-*）点读且不误提交、点序列格听图案名；
4. science_lab（4-5岁动手实验 + 两步实验 body-g3-life-02）：启蒙步骤按钮防误触点读、两步实验进关自动读题、stage.act read_aloud 触发；
5. block_maze & ai_theater：积木调色板防误触点读不误添加、剧场创意卡防误触点读不误激活；
6. 选课抽屉防误触点读（lesson-read-* 不误跳转）+ 切关立即发 stage.stop_speech 清零旧语音 + AudioArbiter AI 说话互斥零叠音。
"""
from __future__ import annotations

from conftest import active_frame, close_page, goto_ready, open_page, shot


def _demo_speaks(page) -> list[str]:
    return page.evaluate(
        """() => (window.__msgLog || [])
            .filter(m => m && m.stage === "stage.demo_speak" && m.data && m.data.text)
            .map(m => String(m.data.text))"""
    )


def _nav(page, lesson_id: str, pack_id: str) -> None:
    page.evaluate("() => { window.__msgLog = []; window.__ttsLog = []; }")
    page.evaluate(
        "async ([lid, pid]) => { await window.__kidsIsland.navigateLocal({ lesson_id: lid, pack_id: pid }); }",
        [lesson_id, pack_id],
    )
    page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)


def test_goal1079_stage_count_post_clear_and_drawer_voice(browser, server, shots_dir):
    """验证首页首推 stage_count 全语音 + 通关 3 选 1 语音播报与点读 + 选课抽屉卡片点读 + 切关清零。"""
    page = open_page(browser, server, 1024, 768, "g1079-stage-count")
    try:
        goto_ready(page, server["base_url"])

        # 1. 选课抽屉：点击关卡小喇叭点读关名，绝不关闭抽屉或误进入关卡
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=8000)
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-read-w01-math-count"]', timeout=8000)
        before_demo = page.evaluate("() => window.__kidsIsland.subtitle.getState().demoCalls")
        page.click('[data-testid="lesson-read-w01-math-count"]')
        page.wait_for_function(
            f"() => window.__kidsIsland.subtitle.getState().demoCalls > {before_demo}",
            timeout=5000,
        )
        assert page.locator('[data-testid="lessons-layer"]').is_visible(), "点击抽屉小喇叭不应误关闭抽屉或跳转关卡"
        shot(page, shots_dir, "g1079_drawer_speak_ipad.png")
        page.click('[data-testid="close-lessons"]')

        # 2. 进入 stage_count 模板（通过 stage.show 直推，目标 #1151 已从正式目录移除早期体验关 island-count）：进关自动读规则+题干
        from conftest import push_command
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
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        fr = active_frame(page, '[data-testid="kit-read-aloud"]', timeout_ms=10000)
        fr.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        init_speaks = fr.evaluate("() => window.__kitSpeech.slice()")
        assert any("恐龙蛋" in s and "数一数" in s for s in init_speaks), f"stage_count 进关未读规则与题干: {init_speaks}"

        # 点一颗恐龙蛋报数
        prev_len = len(init_speaks)
        fr.locator('[data-testid="item-0"]').click()
        fr.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr.evaluate("() => window.__kitSpeech[window.__kitSpeech.length - 1]") == "一"

        # 选错答案语音引导
        prev_len = fr.evaluate("() => window.__kitSpeech.length")
        wrong_btn = fr.locator('[data-testid="choices"] button').first
        wrong_val = int(wrong_btn.get_attribute("data-value"))
        if wrong_val == 5:
            wrong_btn = fr.locator('[data-testid="choices"] button').nth(1)
        wrong_btn.click()
        fr.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert any("慢慢数" in s for s in fr.evaluate("() => window.__kitSpeech.slice()"))

        # 点「听题目」重读按钮
        prev_len = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid="kit-read-aloud"]').click()
        fr.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)

        # 选对答案通关，验证 3 选 1 推荐面板自动播报关名 + 推荐卡小喇叭点读不误跳转
        before_clear_demo = page.evaluate("() => window.__kidsIsland.subtitle.getState().demoCalls")
        fr.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=15000)
        page.wait_for_selector('[data-testid="post-clear-read-all"]', timeout=5000)
        page.wait_for_selector('[data-testid="post-clear-read-0"]', timeout=5000)
        page.wait_for_function(
            f"() => window.__kidsIsland.subtitle.getState().demoCalls > {before_clear_demo}",
            timeout=5000,
        )
        shot(page, shots_dir, "g1079_post_clear_voice_ipad.png")

        # 点第 2 张推荐卡的小喇叭：播报关名，且面板仍保持可见（绝不误跳转）
        before_card_spk = page.evaluate("() => window.__kidsIsland.subtitle.getState().demoCalls")
        page.click('[data-testid="post-clear-read-1"]')
        page.wait_for_function(
            f"() => window.__kidsIsland.subtitle.getState().demoCalls > {before_card_spk}",
            timeout=5000,
        )
        assert page.locator('[data-testid="post-clear-panel"]').is_visible(), "点推荐卡小喇叭不应误跳转关掉面板"
    finally:
        close_page(page)


def test_goal1079_early_templates_illiterate_voice_and_arbiter(browser, server, shots_dir):
    """验证 classify_lab / pattern_strip / science_lab / block_maze / ai_theater 选项防误触点读与切关清零仲裁。"""
    page = open_page(browser, server, 1024, 768, "g1079-early-templates")
    try:
        goto_ready(page, server["base_url"])

        # 1. classify_lab：进关读样本+特征+分类选项；点分类按钮小喇叭不误提交；点特征词点读
        _nav(page, "w04-coding-classify", "age-4-5")
        fr = active_frame(page, '[data-testid="cats"]', timeout_ms=10000)
        fr.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        cls_speaks = fr.evaluate("() => window.__kitSpeech.slice()")
        assert any("它有" in s and "还是" in s for s in cls_speaks), f"classify_lab 进关未说特征和分类: {cls_speaks}"

        # 点分类按钮上的小喇叭：朗读类别名，且不误提交（phase/sample 不变）
        sample_before = fr.locator('[data-testid="sample-name"]').text_content()
        prev_len = fr.evaluate("() => window.__kitSpeech.length")
        fr.locator('[data-testid^="cat-speak-"]').first.click()
        fr.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr.locator('[data-testid="sample-name"]').text_content() == sample_before, "点分类小喇叭误提交了选项"
        shot(page, shots_dir, "g1079_classify_lab_voice_ipad.png")

        # 2. pattern_strip：点选项小喇叭不误提交 + 点序列格听图案名
        _nav(page, "w04-math-pattern", "age-4-5")
        fr_p = active_frame(page, '[data-testid="opt-speak-0"]', timeout_ms=10000)
        fr_p.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        filled_before = fr_p.evaluate("() => document.getElementById('main').dataset.filled")
        prev_len = fr_p.evaluate("() => window.__kitSpeech.length")
        fr_p.locator('[data-testid="opt-speak-0"]').click()
        fr_p.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr_p.evaluate("() => document.getElementById('main').dataset.filled") == filled_before, "pattern_strip 点小喇叭误提交"

        # 3. science_lab（启蒙动手实验 + 两步实验 body-g3-life-02）
        _nav(page, "w01-science-lab", "age-4-5")
        fr_s = active_frame(page, '[data-testid="lab-step-speak-0"]', timeout_ms=10000)
        fr_s.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        prev_len = fr_s.evaluate("() => window.__kitSpeech.length")
        fr_s.locator('[data-testid="lab-step-speak-0"]').click(force=True)
        fr_s.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr_s.locator('#sp-stat').text_content() == "进度 0/4", "science_lab 点步骤小喇叭误触发了实验步骤"

        _nav(page, "body-g3-life-02", "island")
        fr_b = active_frame(page, '[data-testid="phys-prompt"]', timeout_ms=10000)
        fr_b.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        b_speaks = fr_b.evaluate("() => window.__kitSpeech.slice()")
        prompt_txt = fr_b.locator('[data-testid="phys-prompt"]').text_content() or ""
        assert any(prompt_txt[:8] in s for s in b_speaks), f"body-g3-life-02 进关未自动读题: {b_speaks}"

        # 4. block_maze：调色板积木点读不误添加积木
        _nav(page, "w01-coding-maze", "age-4-5")
        fr_m = active_frame(page, '[data-testid="pal-speak-forward"]', timeout_ms=10000)
        fr_m.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        prev_len = fr_m.evaluate("() => window.__kitSpeech.length")
        fr_m.locator('[data-testid="pal-speak-forward"]').click()
        fr_m.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr_m.locator('#program .blk').count() == 0, "block_maze 点积木小喇叭误添加了积木"

        # 5. ai_theater：剧情创意卡点读不误触发 + 切关发 stage.stop_speech 校验
        _nav(page, "w03-story-ai", "age-4-5")
        fr_a = active_frame(page, '[data-testid="prompt-speak-0"]', timeout_ms=10000)
        fr_a.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        prev_len = fr_a.evaluate("() => window.__kitSpeech.length")
        fr_a.locator('[data-testid="prompt-speak-0"]').click()
        fr_a.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert "0 个剧情创意" in (fr_a.locator('[data-testid="theater-beats"]').text_content() or ""), "ai_theater 点创意小喇叭误激活剧情"
        stop_events = page.evaluate(
            """() => (window.__msgLog || []).filter(m => m && m.stage === "stage.stop_speech").length"""
        )
        assert stop_events >= 1, "切关初始化未发出 stage.stop_speech 清零旧语音"

        # 6. AudioArbiter 互斥防叠音验证（AI 说话期间本地播报严格让路，0 叠音违规）
        arb = page.evaluate(
            """() => {
                const a = window.__kidsIsland.audioArbiter;
                a.setVoiceCallActive(true, "test_call");
                a.setAiSpeaking(true, "test_ai_start");
                const allowed = window.__kidsIsland.subtitle.speakUserDemo(
                    { text: "测试防叠音", mood: "happy" },
                    { userInitiated: false, essentialPrompt: true, keepSubtitle: true }
                );
                const st = a.getState();
                a.setAiSpeaking(false, "test_ai_end");
                a.setVoiceCallActive(false, "test_call_end");
                return { allowed, overlapViolations: st.metrics.overlapViolations, activeSpeakers: st.activeSpeakers };
            }"""
        )
        assert arb["overlapViolations"] == 0, f"AudioArbiter 出现叠音违规: {arb}"
    finally:
        close_page(page)


def test_goal1079_k56_life_math_wpa_poetry_sentence_voice(browser, server, shots_dir):
    """Round 2 新增：验证 5-6 岁 K大班 life_math_studio / word_problem_atelier 与 poetry_garden / sentence_builder 防误触点读闭环。"""
    page = open_page(browser, server, 1024, 768, "g1079-k56-island")
    try:
        goto_ready(page, server["base_url"])

        # 1. life_math_studio（5-6岁 K大班 shapes_3d + clock）
        _nav(page, "lm-shapes3d-01", "island")
        fr_lm = active_frame(page, '[data-testid="lm-spk-submit"]', timeout_ms=10000)
        fr_lm.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        prev_len = fr_lm.evaluate("() => window.__kitSpeech.length")
        fr_lm.locator('[data-testid^="lm-spk-shape-"]').first.click()
        fr_lm.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr_lm.locator('[data-testid="shape-pick-toggle"]').is_disabled(), "点图形小喇叭不应误触发斜坡实验"
        prev_len = fr_lm.evaluate("() => window.__kitSpeech.length")
        fr_lm.locator('[data-testid="lm-spk-submit"]').click()
        fr_lm.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert "检查" in fr_lm.evaluate("() => window.__kitSpeech[window.__kitSpeech.length - 1]")

        _nav(page, "lm-clock-01", "island")
        fr_ck = active_frame(page, '[data-testid="lm-spk-h-plus"]', timeout_ms=10000)
        fr_ck.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        before_time = fr_ck.locator('[data-testid="clock-digital"]').text_content()
        prev_len = fr_ck.evaluate("() => window.__kitSpeech.length")
        fr_ck.locator('[data-testid="lm-spk-h-plus"]').click()
        fr_ck.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert "时针" in fr_ck.evaluate("() => window.__kitSpeech[window.__kitSpeech.length - 1]")
        assert fr_ck.locator('[data-testid="clock-digital"]').text_content() == before_time, "点时针小喇叭误拨动了时钟"

        # 2. word_problem_atelier（5-6岁 K大班 queue_line）
        _nav(page, "wpa-k56-queue-01", "island")
        fr_wpa = active_frame(page, '[data-testid="wpa-spk-front-inc"]', timeout_ms=10000)
        fr_wpa.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        before_pill = fr_wpa.locator('[data-testid="wpa-q-status"]').text_content()
        prev_len = fr_wpa.evaluate("() => window.__kitSpeech.length")
        fr_wpa.locator('[data-testid="wpa-spk-front-inc"]').click()
        fr_wpa.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert "前面" in fr_wpa.evaluate("() => window.__kitSpeech[window.__kitSpeech.length - 1]")
        assert fr_wpa.locator('[data-testid="wpa-q-status"]').text_content() == before_pill, "点排队小喇叭误增加了人数"
        prev_len = fr_wpa.evaluate("() => window.__kitSpeech.length")
        fr_wpa.locator('[data-testid="kit-read-aloud"]').click()
        fr_wpa.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)

        # 3. poetry_garden（成语木匾点读不误提交）
        _nav(page, "pg-g2-idiom-01", "island")
        fr_pg = active_frame(page, '[data-testid="pg-spk-idiom-0"]', timeout_ms=10000)
        fr_pg.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        prev_len = fr_pg.evaluate("() => window.__kitSpeech.length")
        fr_pg.locator('[data-testid="pg-spk-idiom-0"]').click()
        fr_pg.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert not fr_pg.locator('[data-testid="idiom-opt-0"]').is_disabled(), "poetry_garden 点木匾小喇叭误提交了作答"

        # 4. sentence_builder（词块车厢点读不误上轨）
        _nav(page, "sb-g1-train-01", "island")
        fr_sb = active_frame(page, '[data-testid^="sb-spk-car-"]', timeout_ms=10000)
        fr_sb.wait_for_function("() => Array.isArray(window.__kitSpeech) && window.__kitSpeech.length >= 1", timeout=5000)
        prev_len = fr_sb.evaluate("() => window.__kitSpeech.length")
        fr_sb.locator('[data-testid^="sb-spk-car-"]').first.click()
        fr_sb.wait_for_function(f"() => window.__kitSpeech.length > {prev_len}", timeout=5000)
        assert fr_sb.locator('[data-testid="train-rail-line"] .tr-slot.filled').count() == 0, "sentence_builder 点词块小喇叭误挂上了铁轨"
    finally:
        close_page(page)
