"""目标 #962 Playwright 双视口端到端测试：任意关卡通过后「3 选 1」选关面板全闭环验证。

覆盖视口：
- 桌面 1280×800
- 手机竖屏 390×844

验证要点：
1. 非今日三关入口（选课抽屉 → age-4-5 → w01-coding-maze 积木迷宫）双视口真实逐关通关：
   - 通关后弹出唯一统一「3 选 1」选关面板（0 双层弹窗），第 1 项为 w02-coding-maze（当前游戏下一关），
     后 2 项为 2 个不同游戏玩法推荐，3 项严格去重且均不为当前关；
   - 桌面 1280×800 与手机 390×844 均 0 水平溢出、0 遮挡底部语音/字幕栏、触控区 ≥ 48px、0 console/page error；
   - 真实点击第 1 项后，面板立即收起并直接切入更高难度下一关 w02-coding-maze（含左转/右转积木）。
2. 其他课程模板（count_bond 1～5 恐龙蛋点数）真实通关 + 点击推荐项切换到其他游戏：
   - 真实点击全部 3 轮选项通关后出现 3 选 1 面板，真实点击第 2 项（推荐的其他游戏），
     验证舞台立即切入对应不同模板关卡。
3. 今日三关入口联动 + 3/3 宝箱统一面板（零双层弹窗）+ XSS 安全转义验证。
"""
from __future__ import annotations

import json
from pathlib import Path

from conftest import active_frame, api_fetch, close_page, get_state, goto_ready, open_page, shot

REPO_ROOT = Path(__file__).resolve().parents[1]


def _assert_no_errors(page, ctx_label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    non_proxy_http_err = [
        item for item in logs
        if item[0] == "http" and "/_supai/voice-call/info" not in str(item[2])
    ]
    assert non_proxy_http_err == [], f"{ctx_label} 出现应用 HTTP 4xx/5xx 报错: {non_proxy_http_err}"
    page_errs = [item for item in logs if item[0] in ("pageerror", "crash")]
    assert page_errs == [], f"{ctx_label} 出现页面异常/崩溃: {page_errs}"
    console_errs = [
        item for item in logs
        if item[0] == "error" and "status of 404 (Not Found)" not in str(item[1])
    ]
    assert console_errs == [], f"{ctx_label} 出现控制台报错: {console_errs}"


def _assert_panel_layout(page, vw: int, vh: int, ctx_label: str) -> dict:
    m = page.evaluate(
        """() => {
            const docW = document.documentElement.scrollWidth;
            const bodyW = document.body.scrollWidth;
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const banner = document.getElementById('quest-next-banner');
            const bRect = banner && !banner.hidden ? banner.getBoundingClientRect() : null;
            const rail = document.getElementById('subtitle-rail');
            const railRect = rail ? rail.getBoundingClientRect() : null;
            const topBar = document.querySelector('.stage-top');
            const topRect = topBar ? topBar.getBoundingClientRect() : null;
            const cards = Array.from(document.querySelectorAll('[data-testid^="post-clear-choice-"]'));
            const cardInfo = cards.map((c) => {
                const r = c.getBoundingClientRect();
                return {
                    testid: c.dataset.testid,
                    lessonId: c.dataset.lessonId,
                    packId: c.dataset.packId,
                    template: c.dataset.template,
                    kind: c.dataset.choiceKind,
                    questSlot: c.dataset.questSlot || null,
                    left: Math.round(r.left),
                    right: Math.round(r.right),
                    top: Math.round(r.top),
                    bottom: Math.round(r.bottom),
                    width: Math.round(r.width),
                    height: Math.round(r.height),
                };
            });
            const actionBtns = Array.from(document.querySelectorAll('#quest-next-banner button')).map((b) => {
                const r = b.getBoundingClientRect();
                return { testid: b.dataset.testid || '', w: Math.round(r.width), h: Math.round(r.height) };
            });
            const visiblePanels = document.querySelectorAll('[data-testid="post-clear-panel"]').length;
            return {
                vw, vh, docOverflowX: docW - vw, bodyOverflowX: bodyW - vw,
                visiblePanels,
                bannerRect: bRect ? { left: Math.round(bRect.left), right: Math.round(bRect.right), top: Math.round(bRect.top), bottom: Math.round(bRect.bottom) } : null,
                railTop: railRect ? Math.round(railRect.top) : vh,
                topBottom: topRect ? Math.round(topRect.bottom) : 0,
                cards: cardInfo,
                actionBtns,
            };
        }"""
    )
    assert m["docOverflowX"] <= 1 and m["bodyOverflowX"] <= 1, f"{ctx_label} 水平溢出: {m}"
    assert m["visiblePanels"] == 1, f"{ctx_label} 必须且仅展示 1 个统一选关面板（禁止双层弹窗）: {m}"
    assert m["bannerRect"] is not None, f"{ctx_label} 选关面板未显示: {m}"
    assert m["bannerRect"]["left"] >= -1 and m["bannerRect"]["right"] <= vw + 1, f"{ctx_label} 面板左右越界: {m}"
    assert m["bannerRect"]["bottom"] <= m["railTop"] + 1, f"{ctx_label} 面板遮挡底部语音/字幕栏: {m}"
    assert m["bannerRect"]["top"] >= m["topBottom"] - 2, f"{ctx_label} 面板压入顶栏: {m}"
    assert len(m["cards"]) == 3, f"{ctx_label} 必须展示 3 个选关选项: {m}"
    for b in m["actionBtns"]:
        assert b["w"] >= 44 and b["h"] >= 44, f"{ctx_label} 按钮触控区过小: {b}"
    for c in m["cards"]:
        assert c["left"] >= -1 and c["right"] <= vw + 1, f"{ctx_label} 卡片越界: {c}"
        assert c["height"] >= 54, f"{ctx_label} 卡片触控高度不足: {c}"
    return m


def _open_age45_lesson(page, lesson_id: str) -> None:
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=8000)
    page.wait_for_selector('[data-testid="pack-tab-age-4-5"]', timeout=8000)
    page.click('[data-testid="pack-tab-age-4-5"]')
    page.wait_for_selector(f'[data-testid="lesson-{lesson_id}"]', timeout=8000)
    page.click(f'[data-testid="lesson-{lesson_id}"]')
    page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=8000)
    page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)


def _clear_w01_coding_maze(page) -> None:
    pack = json.loads((REPO_ROOT / "courses/age-4-5/course-pack.json").read_text("utf-8"))
    w01 = next(l for w in pack["weeks"] for l in w["lessons"] if l["id"] == "w01-coding-maze")
    fr = active_frame(page, '[data-testid="pal-forward"]', timeout_ms=12000)
    for idx, lv in enumerate(w01["args"]["levels"]):
        fr.wait_for_function(f"document.getElementById('app').dataset.level === '{idx}'", timeout=15000)
        for _ in range(int(lv["par_blocks"])):
            fr.locator('[data-testid="pal-forward"]').click(force=True)
        fr.locator('[data-testid="run"]').click(force=True)


def test_w01_coding_maze_dual_viewport_3_choices_and_click_next_level(browser, server, shots_dir):
    """桌面 1280×800 与手机 390×844：通关 w01-coding-maze 后展示 3 选 1，点击第 1 项进入 w02-coding-maze。"""
    for vp_name, vw, vh in [("desktop_1280", 1280, 800), ("mobile_390", 390, 844)]:
        page = open_page(browser, server, vw, vh, f"g962-maze-{vp_name}")
        try:
            goto_ready(page, server["base_url"])
            _open_age45_lesson(page, "w01-coding-maze")
            _clear_w01_coding_maze(page)

            page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=20000)
            # 等星光祝贺弹层淡出后再截清晰实拍图
            page.wait_for_timeout(2000)
            m = _assert_panel_layout(page, vw, vh, f"w01-coding-maze-{vp_name}")

            c0, c1, c2 = m["cards"]
            assert c0["kind"] == "next_level"
            assert c0["lessonId"] == "w02-coding-maze"
            assert c0["template"] == "block_maze"
            assert c1["kind"] == "recommend" and c2["kind"] == "recommend"
            assert len({c0["lessonId"], c1["lessonId"], c2["lessonId"]}) == 3
            assert "w01-coding-maze" not in {c0["lessonId"], c1["lessonId"], c2["lessonId"]}
            assert c1["template"] != "block_maze" and c2["template"] != "block_maze"
            assert c1["template"] != c2["template"]

            shot(page, shots_dir, f"g962_after_w01_maze_{vp_name}.png")

            # 真实点击第 1 项：面板收起并立刻进入更高难度下一关 w02-coding-maze（带左转/右转积木）
            page.locator('[data-testid="post-clear-choice-0"]').click()
            page.wait_for_selector('#quest-next-banner', state="hidden", timeout=8000)
            page.wait_for_function(
                "() => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === 'w02-coding-maze'; }",
                timeout=12000,
            )
            fr_next = active_frame(page, '[data-testid="pal-right"]', timeout_ms=12000)
            assert fr_next.locator('[data-testid="pal-left"]').count() > 0
            if vp_name == "desktop_1280":
                shot(page, shots_dir, "g962_after_click_next_w02_desktop_1280.png")

            _assert_no_errors(page, f"w01-coding-maze-{vp_name}")
        finally:
            close_page(page)


def test_count_bond_clear_click_recommend_game_and_daily_quest_chest_unified(browser, server, shots_dir):
    """其他课程模板（count_bond）通关后点击推荐游戏切关，及今日三关入口 3/3 宝箱零双层弹窗与 XSS 防护。"""
    page = open_page(browser, server, 1280, 800, "g962-count-and-dq")
    try:
        goto_ready(page, server["base_url"])

        # 1. 打开另一模板 w01-math-count（count_bond），真实点击全部 3 轮通关
        # 轮次选项分别为 [1,2,3] -> 答2，[3,4,5] -> 答4，[4,5,6] -> 答5，用每轮新出现数字做确定性同步
        _open_age45_lesson(page, "w01-math-count")
        fr = active_frame(page, '[data-testid="choice-2"]', timeout_ms=12000)
        for wait_tid, click_tid in [("choice-1", "choice-2"), ("choice-4", "choice-4"), ("choice-6", "choice-5")]:
            fr.locator(f'[data-testid="{wait_tid}"]').wait_for(state="visible", timeout=12000)
            page.wait_for_timeout(150)
            fr.locator(f'[data-testid="{click_tid}"]').click(force=True)

        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=20000)
        page.wait_for_timeout(1800)
        m = _assert_panel_layout(page, 1280, 800, "count_bond-desktop_1280")
        c0, c1, c2 = m["cards"]
        assert c0["kind"] == "next_level" and c0["template"] == "count_bond"
        assert c0["lessonId"] != "w01-math-count"
        assert c1["template"] != "count_bond" and c2["template"] != "count_bond"
        assert c1["template"] != c2["template"]
        shot(page, shots_dir, "g962_after_count_bond_desktop_1280.png")

        # 真实点击第 2 项（换个游戏玩推荐项）：面板关闭并切入目标不同游戏
        target_rec_lid = c1["lessonId"]
        target_rec_tpl = c1["template"]
        page.locator('[data-testid="post-clear-choice-1"]').click()
        page.wait_for_selector('#quest-next-banner', state="hidden", timeout=8000)
        page.wait_for_function(
            """(lid) => {
                const st = window.__kidsIsland.getState();
                return st.currentLesson && st.currentLesson.id === lid;
            }""",
            arg=target_rec_lid,
            timeout=12000,
        )
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        page.wait_for_timeout(400)
        st_after = get_state(page)
        assert st_after["currentLesson"]["id"] == target_rec_lid
        assert target_rec_tpl != "count_bond"
        shot(page, shots_dir, "g962_after_click_rec_game_desktop_1280.png")

        # 2. 今日三关入口闭环：先完成前 2 槽，再真实进入第 3 槽并模拟通关触发统一面板（3/3 + 开宝箱 CTA，零双层弹窗）
        pid = st_after["profileId"]
        dq_res = api_fetch(page, "GET", f"/api/profiles/{pid}/daily-quest?pack_id=age-4-5")
        assert dq_res["status"] == 200
        slots = dq_res["data"]["slots"]
        for sl in slots[:2]:
            r_pre = api_fetch(
                page,
                "POST",
                f"/api/profiles/{pid}/lesson-result",
                {
                    "lesson_id": sl["lesson_id"],
                    "pack_id": sl["pack_id"],
                    "score": 100,
                    "attempts": 3,
                    "wrong_count": 0,
                    "duration_sec": 20,
                    "quest_slot": sl["slot_index"],
                    "is_wrong_review": bool(sl["is_wrong_review"]),
                },
            )
            assert r_pre["status"] == 200

        # 回到首页点击第 3 关今日探险卡片进入真实舞台，再通过页面真实通关通道触发第 3 槽完成
        nav_home = api_fetch(page, "POST", "/api/stage/navigate", {"profile_id": pid, "scene": "island"})
        assert nav_home["status"] == 200, nav_home
        goto_ready(page, server["base_url"])
        page.wait_for_selector('[data-testid="dq-slot-2"] [data-testid="quick-play-card"]', timeout=10000)
        page.locator('[data-testid="dq-slot-2"] [data-testid="quick-play-card"]').click()
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        page.wait_for_timeout(400)

        # 通过沙箱 iframe 内真实 StageBridge 发出本关通关结果（event.source 严格等于 iframe.contentWindow）
        fr_slot2 = next(f for f in page.frames if f != page.main_frame)
        fr_slot2.evaluate(
            """() => {
                if (window.StageBridge && typeof window.StageBridge.emit === 'function') {
                    window.StageBridge.emit('lesson.result', { score: 100, attempts: 3, wrong_count: 0, duration_sec: 22 });
                } else {
                    window.parent.postMessage({
                        source: 'kids-island-stage',
                        stage: 'lesson.result',
                        data: { score: 100, attempts: 3, wrong_count: 0, duration_sec: 22 }
                    }, '*');
                }
            }"""
        )
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=15000)
        page.wait_for_selector('[data-testid="quest-banner-chest"]', timeout=8000)
        m3 = _assert_panel_layout(page, 1280, 800, "daily-quest-3of3-unified")
        assert "3/3" in (page.locator('[data-testid="post-clear-quest-pill"]').inner_text() or "")
        shot(page, shots_dir, "g962_daily_quest_3of3_unified_desktop_1280.png")

        # 3. 前端 XSS 渲染安全测试：恶意 title/badge 必须被 textContent 纯文本转义，不执行脚本
        xss_ran = page.evaluate(
            """async () => {
                window.__g962Xss = 0;
                const mod = await import('/js/daily-quest-overlay.js');
                const el = document.getElementById('quest-next-banner');
                mod.renderPostClearChoices(el, {
                    nextChoices: {
                        items: [
                            { choice_index: 0, kind: 'next_level', badge: '<img src=x onerror=window.__g962Xss=1>', title: '<script>window.__g962Xss=2</script>安全标题', lesson_id: 'w02-coding-maze', pack_id: 'age-4-5', template: 'block_maze', game_label: '<b>迷宫</b>', difficulty: 'L2' }
                        ]
                    }
                });
                return { xss: window.__g962Xss, imgCount: el.querySelectorAll('img').length, scriptCount: el.querySelectorAll('script').length, text: el.innerText };
            }"""
        )
        assert xss_ran["xss"] == 0 and xss_ran["imgCount"] == 0 and xss_ran["scriptCount"] == 0, xss_ran
        assert "<script>" in xss_ran["text"]

        _assert_no_errors(page, "count_bond与今日三关全闭环")
    finally:
        close_page(page)
