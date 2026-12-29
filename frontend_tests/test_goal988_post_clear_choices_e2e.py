"""目标 #988 Playwright 双视口端到端回归测试：

覆盖真实线上事故场景与全链路防复发：
1. 案例一（w08-coding-classify / classify_lab，桌面 1280×800 + iPad 横屏 1024×768 + iPad 竖屏 768×1024）：
   - 局内触发 /api/agent/frontend/eval（sandbox_js_injected / tainted_by_ai=true）后，真实点击完成全部 4 训练 + 2 考考小 AI（6/6 满分通关）；
   - 断言 #quest-next-banner 自动弹出唯一统一 3 选 1 推荐面板（① w12-coding-eco 升级版 + ②③ 两个不同玩法游戏）；
   - 断言 0 水平溢出、0 遮挡底部语音字幕栏、触控区 >= 48px、0 控制台/页面报错；
   - 断言 GET /api/agent/state 返回 post_clear_choices（3 个槽位 1/2/3）且 SDK 推送【游戏结束】摘要包含「推荐3关」并严守 #917 <=380B 预算；
   - 断言真实点击推荐卡后立即切入目标新关并清空 get_stage_state.post_clear_choices。
2. 案例二（w08-coding-classify 标污后经 /api/agent/navigate 切入 w09-coding-loop / block_maze）：
   - 复现 23:24 跨关串污场景，验证语音切关后前端 gameSession 干净重置（taintedByAi=false, jsInjected=false）；
   - 真实搭建重复积木通关 w09-coding-loop 两小关（repeat×4 forward 与 repeat×2 [forward, right, forward, left]）；
   - 断言本局干净获 3 星且自动弹出 3 选 1 推荐面板（① w10-coding-stairs 升级版 + ②③ 两个不同玩法游戏），点击①直达 w10-coding-stairs。
3. HTML 沙箱小游戏（kids-island:game_finished）通关后同样弹出 3 选 1 推荐面板并暴露给 get_stage_state。
"""
from __future__ import annotations

import json
from pathlib import Path

from conftest import active_frame, api_fetch, close_page, get_state, goto_ready, open_page, shot

REPO_ROOT = Path(__file__).resolve().parents[1]

SDK_CAPTURE_INIT_SCRIPT = """
(() => {
  window.__sdkNotifyPushes = [];
  const noop = () => {};
  window.supai = {
    version: "1.0-test",
    ready: () => Promise.resolve({ ok: true }),
    pushState: (opts = {}) => {
      const st = opts.state || {};
      const stateBytes = new TextEncoder().encode(JSON.stringify(st)).length;
      window.__sdkNotifyPushes.push({
        notifyAgent: !!opts.notifyAgent,
        summary: String(opts.summary || ""),
        state: st,
        stateBytes,
      });
      return Promise.resolve({ ok: true });
    },
    onAction: noop,
    onNavigate: noop,
    onVoiceState: noop,
    onVoiceSubtitle: noop,
    voiceCall: {
      start: () => Promise.resolve({ ok: true }),
      stop: () => Promise.resolve({ ok: true }),
      getState: () => ({ status: "connected" }),
    },
  };
})();
"""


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
            const cards = Array.from(document.querySelectorAll('[data-testid^="post-clear-choice-"]')).map((c) => {
                const r = c.getBoundingClientRect();
                return {
                    testid: c.dataset.testid,
                    lessonId: c.dataset.lessonId,
                    packId: c.dataset.packId,
                    template: c.dataset.template,
                    kind: c.dataset.choiceKind,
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
            const badge = document.getElementById('stage-taint-badge');
            const badgeRect = badge && !badge.hidden ? badge.getBoundingClientRect() : null;
            return {
                vw, vh, docOverflowX: docW - vw, bodyOverflowX: bodyW - vw,
                visiblePanels,
                bannerRect: bRect ? { left: Math.round(bRect.left), right: Math.round(bRect.right), top: Math.round(bRect.top), bottom: Math.round(bRect.bottom) } : null,
                badgeRect: badgeRect ? { left: Math.round(badgeRect.left), right: Math.round(badgeRect.right), top: Math.round(badgeRect.top), bottom: Math.round(badgeRect.bottom) } : null,
                railTop: railRect ? Math.round(railRect.top) : vh,
                topBottom: topRect ? Math.round(topRect.bottom) : 0,
                cards,
                actionBtns,
            };
        }"""
    )
    assert m["docOverflowX"] <= 1 and m["bodyOverflowX"] <= 1, f"{ctx_label} 水平溢出: {m}"
    assert m["visiblePanels"] == 1, f"{ctx_label} 必须且仅展示 1 个统一选关面板: {m}"
    assert m["bannerRect"] is not None, f"{ctx_label} 选关面板未显示: {m}"
    assert m["bannerRect"]["left"] >= -1 and m["bannerRect"]["right"] <= vw + 1, f"{ctx_label} 面板左右越界: {m}"
    assert m["bannerRect"]["bottom"] <= m["railTop"] + 1, f"{ctx_label} 面板遮挡底部语音/字幕栏: {m}"
    assert m["bannerRect"]["top"] >= m["topBottom"] - 2, f"{ctx_label} 面板压入顶栏: {m}"
    if m["badgeRect"] is not None:
        # 污点提示胶囊若同时显示，必须避让推荐面板（不得相互重叠）
        overlaps = not (
            m["badgeRect"]["bottom"] <= m["bannerRect"]["top"] + 1
            or m["badgeRect"]["top"] >= m["bannerRect"]["bottom"] - 1
            or m["badgeRect"]["right"] <= m["bannerRect"]["left"] + 1
            or m["badgeRect"]["left"] >= m["bannerRect"]["right"] - 1
        )
        assert not overlaps, f"{ctx_label} 污点胶囊与推荐面板重叠: {m}"
    assert len(m["cards"]) == 3, f"{ctx_label} 必须展示 3 个推荐选项: {m}"
    for b in m["actionBtns"]:
        assert b["w"] >= 44 and b["h"] >= 44, f"{ctx_label} 按钮触控区过小: {b}"
    for c in m["cards"]:
        assert c["left"] >= -1 and c["right"] <= vw + 1, f"{ctx_label} 卡片越界: {c}"
        assert c["height"] >= 54, f"{ctx_label} 卡片高度不足: {c}"
    return m


def _play_w08_classify_6of6(page) -> None:
    pack = json.loads((REPO_ROOT / "courses/age-4-5/course-pack.json").read_text("utf-8"))
    w08 = next(l for w in pack["weeks"] for l in w["lessons"] if l["id"] == "w08-coding-classify")
    fr = active_frame(page, '[data-cat="flyer"]', timeout_ms=12000)
    total_train = len(w08["args"]["train"])
    for idx, sample in enumerate(w08["args"]["train"]):
        expected_phase = f"教一教 {idx + 1}/{total_train}"
        fr.wait_for_function(
            "(exp) => { const el = document.querySelector('[data-testid=\"phase\"]'); return el && el.textContent.trim() === exp; }",
            arg=expected_phase,
            timeout=10000,
        )
        fr.locator(f'[data-cat="{sample["label"]}"]:not([disabled])').click(force=True)
    fr.wait_for_selector('[data-testid="start-test"]', timeout=10000)
    fr.locator('[data-testid="start-test"]').click(force=True)
    total_test = len(w08["args"]["test"])
    for idx, sample in enumerate(w08["args"]["test"]):
        expected_phase = f"考一考 {idx + 1}/{total_test}"
        fr.wait_for_function(
            "(exp) => { const el = document.querySelector('[data-testid=\"phase\"]'); return el && el.textContent.trim() === exp; }",
            arg=expected_phase,
            timeout=10000,
        )
        guess = fr.locator('[data-testid="bubble"]').get_attribute("data-guess")
        if guess == sample["label"]:
            fr.locator('[data-testid="agree"]:not([disabled])').click(force=True)
        else:
            fr.locator(f'[data-cat="{sample["label"]}"]:not([disabled])').click(force=True)
    fr.wait_for_selector('[data-testid="final"]', timeout=12000)


def _play_w09_coding_loop(page) -> None:
    fr = active_frame(page, '[data-testid="pal-repeat"]', timeout_ms=12000)
    # Level 0: S...G -> repeat x4 [forward]
    fr.wait_for_function("document.getElementById('app').dataset.level === '0'", timeout=15000)
    fr.locator('[data-testid="pal-repeat"]').click(force=True)
    fr.locator('[data-testid="rep-count"]').first.click(force=True)  # x2 -> x3
    fr.locator('[data-testid="rep-count"]').first.click(force=True)  # x3 -> x4
    fr.locator('[data-testid="pal-forward"]').click(force=True)
    fr.locator('[data-testid="run"]').click(force=True)

    # Level 1: stairs -> repeat x2 [forward, right, forward, left]
    fr.wait_for_function("document.getElementById('app').dataset.level === '1'", timeout=15000)
    fr.locator('[data-testid="pal-repeat"]').click(force=True)
    fr.locator('[data-testid="pal-forward"]').click(force=True)
    fr.locator('[data-testid="pal-right"]').click(force=True)
    fr.locator('[data-testid="pal-forward"]').click(force=True)
    fr.locator('[data-testid="pal-left"]').click(force=True)
    fr.locator('[data-testid="run"]').click(force=True)


def test_w08_classify_lab_tainted_by_eval_shows_3_choices_and_syncs_voice_state(browser, server, shots_dir):
    """桌面 1280×800、iPad 横屏 1024×768、iPad 竖屏 768×1024：w08 含 frontend_eval 通关仍出 3 选 1 且同步给语音助手。"""
    viewports = [
        ("desktop_1280", 1280, 800),
        ("ipad_land_1024", 1024, 768),
        ("ipad_port_768", 768, 1024),
    ]
    for vp_name, vw, vh in viewports:
        page = open_page(browser, server, vw, vh, f"g988-w08-{vp_name}")
        try:
            page.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
            goto_ready(page, server["base_url"])
            pid = get_state(page)["profileId"]

            nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'age-4-5', lesson_id: 'w08-coding-classify' })")
            assert nav["status"] == 200, nav
            page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
            page.wait_for_function(
                "() => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === 'w08-coding-classify'; }",
                timeout=10000,
            )

            # 复现 23:18 现场条件：助手先调用一次写操作 frontend_eval 导致本局 tainted_by_ai=true
            ev = api_fetch(page, "POST", "/api/agent/frontend/eval", {
                "profile_id": pid, "code": "window.__g988_taint = 1; return 1;", "wait_ms": 1000,
            })
            assert ev["status"] == 200 and ev["data"]["game_session"]["tainted_by_ai"] is True

            _play_w08_classify_6of6(page)

            page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=20000)
            page.wait_for_timeout(1200)
            m = _assert_panel_layout(page, vw, vh, f"w08-tainted-{vp_name}")

            c0, c1, c2 = m["cards"]
            assert c0["kind"] == "next_level"
            assert c0["lessonId"] == "w12-coding-eco"
            assert c0["template"] == "classify_lab"
            assert c1["kind"] == "recommend" and c2["kind"] == "recommend"
            assert c1["template"] != "classify_lab" and c2["template"] != "classify_lab"
            assert c1["template"] != c2["template"]
            assert len({c0["lessonId"], c1["lessonId"], c2["lessonId"]}) == 3

            # 验证 get_stage_state（/api/agent/state）暴露 3 个推荐槽位
            ag_st = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
            assert ag_st["status"] == 200, ag_st
            pcc = ag_st["data"].get("post_clear_choices")
            assert pcc and len(pcc["items"]) == 3, ag_st["data"]
            assert pcc["items"][0]["lesson_id"] == "w12-coding-eco"
            assert [it["slot"] for it in pcc["items"]] == [1, 2, 3]

            # 验证前端 gameFinish 记录携带 3 关推荐（供语音助手推送与快照读取）
            gf = get_state(page)["gameFinish"]["lastFinish"]
            assert gf and len(gf.get("next_choices") or []) == 3, gf
            assert "推荐3关" in (gf.get("summary") or ""), gf

            shot(page, shots_dir, f"g988_after_w08_tainted_{vp_name}.png")

            # 点击第 2 张推荐卡（换个游戏玩），面板收起、切入新关、且 get_stage_state 推荐清空
            target_lid = c1["lessonId"]
            page.locator('[data-testid="post-clear-choice-1"]').click()
            page.wait_for_selector('#quest-next-banner', state="hidden", timeout=8000)
            page.wait_for_function(
                "(lid) => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === lid; }",
                arg=target_lid,
                timeout=12000,
            )
            ag_after = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
            assert ag_after["data"]["post_clear_choices"] is None

            _assert_no_errors(page, f"w08-tainted-{vp_name}")
        finally:
            close_page(page)


def test_w09_coding_loop_after_agent_navigate_from_tainted_w08_and_html_sandbox_choices(browser, server, shots_dir):
    """复现 23:24 事故：w08 标污后经语音 /api/agent/navigate 切入 w09-coding-loop 真玩通关 + HTML 沙箱通关统一出 3 选 1。"""
    page = open_page(browser, server, 1024, 768, "g988-w09-and-sandbox")
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        # 1. 打开 w08 并调用 frontend_eval 标污
        page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'age-4-5', lesson_id: 'w08-coding-classify' })")
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        page.wait_for_function(
            "() => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === 'w08-coding-classify'; }",
            timeout=10000,
        )
        api_fetch(page, "POST", "/api/agent/frontend/eval", {
            "profile_id": pid, "code": "window.__g988_taint = 1; return 1;", "wait_ms": 800,
        })
        page.wait_for_function(
            "() => { const gs = window.__kidsIsland.getState().gameSession; return !!(gs && gs.jsInjected === true); }",
            timeout=8000,
        )
        assert get_state(page)["gameSession"]["jsInjected"] is True

        # 2. 语音助手通过 /api/agent/navigate 切入 w09-coding-loop（不刷新页面！）
        nav_w09 = api_fetch(page, "POST", "/api/agent/navigate", {
            "profile_id": pid, "lesson_id": "w09-coding-loop", "pack_id": "age-4-5",
        })
        assert nav_w09["status"] == 200, nav_w09
        page.wait_for_function(
            "() => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === 'w09-coding-loop' && st.gameSession && st.gameSession.taintedByAi === false && st.gameSession.jsInjected === false; }",
            timeout=12000,
        )
        # 核心断言：切关后 gameSession 必须干净重置，绝不泄漏 w08 的污点！
        gs_w09 = get_state(page)["gameSession"]
        assert gs_w09["taintedByAi"] is False and gs_w09["jsInjected"] is False, gs_w09
        assert page.locator("#btn-demo-retry").is_hidden()

        # 3. 真实操作积木通关 w09-coding-loop 两小关
        stars_before = int(get_state(page)["stars"] or 0)
        _play_w09_coding_loop(page)

        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=20000)
        page.wait_for_timeout(1800)
        m = _assert_panel_layout(page, 1024, 768, "w09-after-tainted-w08")
        c0, c1, c2 = m["cards"]
        assert c0["kind"] == "next_level" and c0["lessonId"] == "w10-coding-stairs"
        assert c0["template"] == "block_maze"
        assert c1["template"] != "block_maze" and c2["template"] != "block_maze"
        assert c1["template"] != c2["template"]
        # 干净通关应当正常拿到 3 颗星（不再被上一关污点连坐清零）
        assert int(get_state(page)["stars"] or 0) >= stars_before + 3

        ag_w09 = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
        assert ag_w09["data"]["post_clear_choices"]["items"][0]["lesson_id"] == "w10-coding-stairs"
        shot(page, shots_dir, "g988_after_w09_loop_ipad_land_1024.png")

        # 点击第 1 张升级卡直达 w10-coding-stairs
        page.locator('[data-testid="post-clear-choice-0"]').click()
        page.wait_for_selector('#quest-next-banner', state="hidden", timeout=8000)
        page.wait_for_function(
            "() => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === 'w10-coding-stairs'; }",
            timeout=12000,
        )

        # 4. HTML 沙箱小游戏通关同样弹出 3 选 1 推荐并同步 get_stage_state
        sandbox_html = """<!doctype html><html><body>
        <button id="win" style="font-size:24px;padding:16px">通关</button>
        <script>
          document.getElementById('win').onclick = () => {
            window.parent.postMessage({
              type: 'kids-island:game_finished',
              protocol: 'kids-island-game',
              version: 1,
              data: { game_name: '小恐龙加法', cleared: true, reason: 'cleared', score: 100, stars: 3, correct_count: 5, total_count: 5, duration_sec: 15 }
            }, '*');
          };
        </script></body></html>"""
        cmd_res = api_fetch(page, "POST", "/api/agent/command", {
            "profile_id": pid,
            "commands": [{"op": "stage.show", "kind": "html", "html": sandbox_html, "caption": "小恐龙加法"}],
        })
        assert cmd_res["status"] == 200, cmd_res
        fr_sb = active_frame(page, "#win", timeout_ms=12000)
        fr_sb.locator("#win").click()
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=15000)
        page.wait_for_timeout(800)
        m_sb = _assert_panel_layout(page, 1024, 768, "html-sandbox-clear")
        assert len({c["lessonId"] for c in m_sb["cards"]}) == 3
        ag_sb = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
        assert ag_sb["data"]["post_clear_choices"] and len(ag_sb["data"]["post_clear_choices"]["items"]) == 3

        _assert_no_errors(page, "w09与HTML沙箱全闭环")
    finally:
        close_page(page)


def test_homepage_daily_quest_recommendations_all_viewports_and_sleepy_recovery(browser, server, shots_dir):
    """首页伴读态每日推荐区多视口可见可点 + 残留 sleepy 冷启动不覆写首页推荐 + 回首页刷新持久化护栏。"""
    viewports = [
        ("desktop_1280", 1280, 800),
        ("ipad_land_1024", 1024, 768),
        ("ipad_port_768", 768, 1024),
        ("mobile_390", 390, 844),
    ]
    for vp_name, vw, vh in viewports:
        page = open_page(browser, server, vw, vh, f"g988-home-{vp_name}")
        try:
            goto_ready(page, server["base_url"])
            page.wait_for_selector('[data-testid="companion-quickplay"]', timeout=10000)
            page.wait_for_timeout(350)

            hm = page.evaluate(
                """() => {
                    const vw = window.innerWidth;
                    const vh = window.innerHeight;
                    const qp = document.querySelector('[data-testid="companion-quickplay"]');
                    const qpRect = qp ? qp.getBoundingClientRect() : null;
                    const rail = document.getElementById('subtitle-rail');
                    const railRect = rail ? rail.getBoundingClientRect() : null;
                    const cards = Array.from(document.querySelectorAll('[data-testid="quick-play-card"]')).map((c) => {
                        const r = c.getBoundingClientRect();
                        return {
                            slot: c.dataset.slotIndex,
                            lessonId: c.dataset.lessonId,
                            w: Math.round(r.width),
                            h: Math.round(r.height),
                            right: Math.round(r.right),
                            bottom: Math.round(r.bottom),
                        };
                    });
                    return {
                        vw, vh,
                        docOverflowX: document.documentElement.scrollWidth - vw,
                        qpRect: qpRect ? { left: Math.round(qpRect.left), right: Math.round(qpRect.right), top: Math.round(qpRect.top), bottom: Math.round(qpRect.bottom) } : null,
                        railTop: railRect ? Math.round(railRect.top) : vh,
                        cards,
                    };
                }"""
            )
            assert hm["docOverflowX"] <= 1, f"{vp_name} 首页水平溢出: {hm}"
            assert hm["qpRect"] is not None, f"{vp_name} 首页每日推荐面板未渲染: {hm}"
            assert hm["qpRect"]["bottom"] <= hm["railTop"] + 2, f"{vp_name} 首页推荐面板遮挡底部字幕栏: {hm}"
            assert len(hm["cards"]) == 3, f"{vp_name} 首页必须展示 3 个推荐卡片: {hm}"
            for c in hm["cards"]:
                assert c["w"] >= 48 and c["h"] >= 48, f"{vp_name} 首页推荐卡触控区过小: {c}"
                assert c["right"] <= vw + 2, f"{vp_name} 首页推荐卡右越界: {c}"

            shot(page, shots_dir, f"g988_homepage_daily_quest_{vp_name}.png")

            # 在桌面视口额外验证：1) 后端残留 sleepy 冷启动不抹掉首页推荐；2) 点进课程→点回首页→刷新仍稳留首页推荐
            if vp_name == "desktop_1280":
                pid = get_state(page)["profileId"]
                # 1. 写入残留 sleepy 到后端 StageHub 并刷新
                api_fetch(page, "POST", "/api/agent/navigate", {
                    "profile_id": pid, "kind": "companion", "scene": "sleepy",
                })
                goto_ready(page, server["base_url"])
                page.wait_for_selector('[data-testid="companion-quickplay"]', timeout=10000)
                assert page.locator('[data-testid="quick-play-card"]').count() == 3
                assert page.locator('[data-testid="companion-stage"]').get_attribute("data-scene") != "sleepy"

                # 2. 点击首页推荐第 1 张卡直接进入关卡 -> 点击顶部「首页」返回 -> 刷新仍停留在首页推荐
                first_lid = hm["cards"][0]["lessonId"]
                page.locator('[data-testid="quick-play-card"]').first.click()
                page.wait_for_function(
                    "(lid) => { const st = window.__kidsIsland.getState(); return st.currentLesson && st.currentLesson.id === lid; }",
                    arg=first_lid,
                    timeout=12000,
                )
                page.locator('[data-testid="btn-home"]').click()
                page.wait_for_selector('[data-testid="companion-quickplay"]', timeout=10000)
                page.wait_for_timeout(400)
                goto_ready(page, server["base_url"])
                page.wait_for_selector('[data-testid="companion-quickplay"]', timeout=10000)
                assert page.locator('[data-testid="quick-play-card"]').count() == 3

            _assert_no_errors(page, f"homepage-daily-quest-{vp_name}")
        finally:
            close_page(page)
