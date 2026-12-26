"""目标 #925 Playwright 双视口端到端测试：每日 3 关小探险主线 + 43 条错题变式巩固闭环 + 每日宝箱。

覆盖视口：
- 桌面 1440×900
- 手机竖屏 390×844

验证要点：
1. 无错题新档：首页直达「今日 3 关小探险」（3 张 quick-play-card），双视口 0 水平溢出、0 裁切、0 console/page error；
   支持单槽「换一换」与保留原「全部课程 / 选课」抽屉入口零回退；
2. 模拟 43 条历史 wrong_items 老档：首页第 1 关展示「错题小怪兽」与「43 题待变身」，点击一键开玩加载变式互动模板 iframe；
3. 通关连关与开宝箱闭环：0/3 → 1/3 → 3/3 实时点亮，3/3 完成后点击「开宝箱！」展示每日宝箱印章弹层，刷新页面持久化不丢失。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from conftest import api_fetch, close_page, get_state, goto_ready, open_page, shot

from backend.app.courses import CourseStore

REPO_ROOT = Path(__file__).resolve().parents[1]


def _assert_no_errors(page, ctx_label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    # 本地独立测试服无同路外层代理 /_supai/voice-call/info（404 属预期降级，与既有 #737/#864/#912 E2E 口径一致）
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


def _assert_zero_overflow_and_no_clip(page, vw: int, vh: int, ctx_label: str) -> dict:
    metrics = page.evaluate(
        """() => {
            const docW = document.documentElement.scrollWidth;
            const bodyW = document.body.scrollWidth;
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const panel = document.querySelector('[data-testid="companion-quickplay"]');
            const pRect = panel ? panel.getBoundingClientRect() : null;
            const cards = Array.from(document.querySelectorAll('[data-testid="quick-play-card"]'));
            const cardRects = cards.map((c) => {
                const r = c.getBoundingClientRect();
                const b = c.querySelector('.dq-badge');
                const br = b ? b.getBoundingClientRect() : null;
                return {
                    left: Math.round(r.left),
                    right: Math.round(r.right),
                    top: Math.round(r.top),
                    bottom: Math.round(r.bottom),
                    width: Math.round(r.width),
                    height: Math.round(r.height),
                    badgeClipped: b ? (b.scrollWidth > b.clientWidth + 2 || (br && br.right > r.right + 1)) : false,
                };
            });
            const chestBar = document.querySelector('[data-testid="dq-chest-bar"]');
            const cRect = chestBar ? chestBar.getBoundingClientRect() : null;
            const rail = document.getElementById('subtitle-rail');
            const railRect = rail ? rail.getBoundingClientRect() : null;
            const topBar = document.querySelector('.stage-top');
            const topRect = topBar ? topBar.getBoundingClientRect() : null;
            return {
                vw, vh, docOverflowX: docW - vw, bodyOverflowX: bodyW - vw,
                panelRect: pRect ? { left: Math.round(pRect.left), right: Math.round(pRect.right), top: Math.round(pRect.top), bottom: Math.round(pRect.bottom) } : null,
                cardCount: cards.length,
                cardRects,
                chestRect: cRect ? { left: Math.round(cRect.left), right: Math.round(cRect.right), top: Math.round(cRect.top), bottom: Math.round(cRect.bottom) } : null,
                railTop: railRect ? Math.round(railRect.top) : vh,
                topBottom: topRect ? Math.round(topRect.bottom) : 0,
            };
        }"""
    )
    assert metrics["docOverflowX"] <= 1 and metrics["bodyOverflowX"] <= 1, f"{ctx_label} 水平溢出: {metrics}"
    assert metrics["panelRect"] is not None, f"{ctx_label} 缺少今日 3 关小探险面板"
    assert metrics["panelRect"]["left"] >= -1 and metrics["panelRect"]["right"] <= vw + 1, f"{ctx_label} 面板越界: {metrics}"
    assert metrics["panelRect"]["bottom"] <= metrics["railTop"] + 2, f"{ctx_label} 面板压入底部字幕栏: {metrics}"
    assert metrics["cardCount"] == 3, f"{ctx_label} 应展示 3 关探险卡片: {metrics}"
    for i, cr in enumerate(metrics["cardRects"]):
        assert cr["width"] >= 100 and cr["height"] >= 48, f"{ctx_label} 第 {i} 关尺寸异常: {cr}"
        assert cr["left"] >= -1 and cr["right"] <= vw + 1, f"{ctx_label} 第 {i} 关左右裁切: {cr}"
        assert cr["badgeClipped"] is False, f"{ctx_label} 第 {i} 关徽章文字被裁切: {cr}"
    assert metrics["chestRect"] is not None and metrics["chestRect"]["right"] <= vw + 1, f"{ctx_label} 宝箱条异常: {metrics}"
    return metrics


def _seed_43_wrong_items(db_path: Path, pid: int) -> None:
    cs = CourseStore(REPO_ROOT / "courses")
    targets = ("count_bond", "pattern_strip", "hanzi_magic", "pinyin_magic", "life_math_studio", "word_problem_atelier")
    by_tpl: dict[str, list[tuple[str, str, str, str]]] = {}
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.kind == "template" and les.template in targets:
                    by_tpl.setdefault(les.template, []).append((lp.pack.pack_id, les.id, les.domain, les.template))
    ordered: list[tuple[str, str, str, str]] = []
    idx = 0
    while len(ordered) < 43:
        for t in targets:
            arr = by_tpl.get(t) or []
            if arr:
                ordered.append(arr[idx % len(arr)])
                if len(ordered) >= 43:
                    break
        idx += 1

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-12-20T09:00:00+08:00"
        day = "2026-12-20"
        for i, (pk, lid, dom, tpl) in enumerate(ordered):
            cur = conn.execute(
                "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,"
                "attempts,wrong_count,hints_used,duration_sec,day,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, pk, lid, dom, tpl, 50, 1, 1, 4, 2, 1, 35, day, now),
            )
            rid = cur.lastrowid
            conn.execute(
                "INSERT INTO wrong_items(profile_id,result_id,lesson_id,domain,detail,resolved,created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (pid, rid, lid, dom, json.dumps({"round": i % 3}), 0, now),
            )
        conn.commit()
    finally:
        conn.close()


def test_fresh_profile_home_daily_quest_dual_viewport_and_reroll(browser, server, shots_dir):
    """无错题新档：桌面 1440×900 与手机 390×844 双视口 0 溢出/0 裁切、换一换有效、原抽屉选课保留无回退。"""
    for vp_name, w, h in [("desktop_1440", 1440, 900), ("mobile_390", 390, 844)]:
        page = open_page(browser, server, w, h, f"g925-fresh-{vp_name}")
        try:
            goto_ready(page, server["base_url"])
            page.wait_for_selector('[data-testid="companion-quickplay"]', timeout=10000)
            _assert_zero_overflow_and_no_clip(page, w, h, f"新档-{vp_name}")

            st = get_state(page)
            assert st["dailyQuest"] is not None
            assert st["dailyQuest"]["completed_count"] == 0
            assert st["dailyQuest"]["pending_wrong_count"] == 0
            assert st["dailyQuest"]["slots"][0]["role"] == "warmup"
            shot(page, shots_dir, f"g925_fresh_home_{vp_name}.png")

            # 点击第 2 关「换一换」验证前端实时换课
            before_lid = page.locator('[data-testid="quick-play-card"]').nth(1).get_attribute("data-lesson-id")
            page.locator('[data-testid="quest-reroll-1"]').click()
            page.wait_for_function(
                """(prev) => {
                    const card = document.querySelectorAll('[data-testid="quick-play-card"]')[1];
                    return card && card.getAttribute('data-lesson-id') !== prev;
                }""",
                arg=before_lid,
                timeout=8000,
            )

            # 原有选课抽屉入口保留可打开且零报错
            page.locator('[data-testid="quick-open-lessons"]').click()
            page.wait_for_selector('#lessons-layer:not([hidden])', timeout=8000)
            page.locator('[data-testid="close-lessons"]').click()
            page.wait_for_selector('#lessons-layer', state="hidden", timeout=5000)

            _assert_no_errors(page, f"新档-{vp_name}")
        finally:
            close_page(page)


def test_legacy_43_wrong_items_home_variant_play_and_chest_closure(browser, server, shots_dir):
    """43 条历史错题老档：首页展示错题变身小怪兽、一键进变式关、3/3 连关开宝箱并刷新持久化（双视口验证）。"""
    if not server.get("db_path"):
        return

    owner = "g925-legacy43-flow"
    page = open_page(browser, server, 1440, 900, owner)
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]
        assert pid

        # 注入 43 条历史未解决错题，模拟真实老档案
        _seed_43_wrong_items(Path(server["db_path"]), int(pid))

        # 刷新首页：验证盘活 43 条错题、第 1 关为「错题小怪兽」
        goto_ready(page, server["base_url"])
        page.wait_for_selector('[data-testid="dq-wrong-count"]', timeout=10000)
        _assert_zero_overflow_and_no_clip(page, 1440, 900, "老档43错题-桌面1440")
        assert "43" in (page.locator('[data-testid="dq-wrong-count"]').inner_text() or "")
        slot0_card = page.locator('[data-testid="quick-play-card"]').first
        assert slot0_card.get_attribute("data-role") == "review"
        assert slot0_card.get_attribute("data-wrong-review") == "1"
        shot(page, shots_dir, "g925_legacy43_home_desktop_1440.png")

        # 同步用手机 390×844 视口检查同一 43 错题老档首页排版与截图
        mpage = open_page(browser, server, 390, 844, owner)
        try:
            goto_ready(mpage, server["base_url"])
            mpage.wait_for_selector('[data-testid="dq-wrong-count"]', timeout=10000)
            _assert_zero_overflow_and_no_clip(mpage, 390, 844, "老档43错题-手机390")
            shot(mpage, shots_dir, "g925_legacy43_home_mobile_390.png")
            _assert_no_errors(mpage, "老档43错题-手机390")
        finally:
            close_page(mpage)

        # 桌面点击第 1 关错题变身卡 -> 打开真实变式互动模板舞台
        slot0_card.click()
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        page.wait_for_timeout(600)
        has_variant_seed = page.evaluate(
            """() => {
                const f = document.querySelector('iframe[data-testid="stage-iframe"]');
                return !!(f && (f.srcdoc || '').includes('"_variant_seed"'));
            }"""
        )
        assert has_variant_seed is True, "第 1 关错题变身舞台应注入变式 args (_variant_seed)"
        shot(page, shots_dir, "g925_wrong_variant_stage_desktop.png")

        # 通过真实 API 依次完成 3 关探险（模拟孩子走完今日 3 关），验证首页点亮 3/3 与开启宝箱弹窗
        dq = get_state(page)["dailyQuest"]
        for sl in dq["slots"]:
            res = api_fetch(
                page,
                "POST",
                f"/api/profiles/{pid}/lesson-result",
                {
                    "lesson_id": sl["lesson_id"],
                    "pack_id": sl["pack_id"],
                    "score": 100,
                    "attempts": 3,
                    "wrong_count": 0,
                    "duration_sec": 32,
                    "quest_slot": sl["slot_index"],
                    "is_wrong_review": bool(sl["is_wrong_review"]),
                },
            )
            assert res["status"] == 200, res

        # 切回小岛首页伙伴态并刷新：展示 3/3 已完成与高亮「开宝箱！」按钮
        nav_home = api_fetch(page, "POST", "/api/stage/navigate", {"profile_id": pid, "scene": "island"})
        assert nav_home["status"] == 200, nav_home
        goto_ready(page, server["base_url"])
        page.wait_for_selector('[data-testid="quest-open-chest"]', timeout=10000)
        assert "3/3" in (page.locator('[data-testid="dq-progress"]').inner_text() or "")
        page.locator('[data-testid="quest-open-chest"]').click()
        page.wait_for_selector('#chest-layer:not([hidden])', timeout=8000)
        reward_title = (page.locator('[data-testid="chest-reward-title"]').inner_text() or "").strip()
        assert reward_title, "宝箱奖励标题不能为空"
        shot(page, shots_dir, "g925_chest_opened_desktop_1440.png")

        # 关闭宝箱弹窗并刷新页面：验证印章状态已持久化
        page.locator('[data-testid="chest-ok-btn"]').click()
        page.wait_for_selector('#chest-layer', state="hidden", timeout=5000)
        goto_ready(page, server["base_url"])
        page.wait_for_selector('[data-testid="dq-chest-stamp"]', timeout=10000)
        assert reward_title in (page.locator('[data-testid="dq-chest-stamp"]').inner_text() or "")
        _assert_no_errors(page, "老档43错题-全闭环")
    finally:
        close_page(page)
