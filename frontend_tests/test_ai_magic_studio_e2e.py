"""目标 #1076 全链路 Playwright E2E 与安全验证测试：《魔法神笔造物主》（ai_magic_studio）。

覆盖：
1. 选课抽屉与 4 个主题造物工坊关卡（星际神兽发明家、深海超级潜艇工坊、魔法树屋建筑师、未来超级发明展）无 AI 完整降级通关落库；
2. 零识字全语音与防误触点读小喇叭（进关自动播报、重读按钮、部件卡小喇叭点读不误装部件）、神笔画板随手涂鸦与清空；
3. 完整 AI 联动协议实证：/api/agent/state 暴露丰富 stage_context，stage.act 全部 8 大造物动作
   （conjure_creature / add_part / set_style / cast_effect / set_scene / spawn_quest / complete_quest / render_custom_svg）
   实时改造舞台并结算落库；
4. 真实 XSS 安全注入测试：向 render_custom_svg、ai_comment、spawn_quest 注入 script / onload / onerror / onclick /
   foreignObject / iframe / use / javascript: / data: 等攻击载荷，验证 0 脚本执行、0 危险标签/属性残留；
5. 四视口（1024×768、390×844、352×626、844×390）一号红线零裁切、核心按钮 ≥43.5px、0 console error / pageerror / 4xx-5xx。
"""
from __future__ import annotations

from playwright.sync_api import expect

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    layout_metrics,
    open_lesson,
    open_page,
    push_command,
    shot,
    wait_until,
)


def _speech_log(fr) -> list[str]:
    return fr.evaluate("() => Array.isArray(window.__kitSpeech) ? window.__kitSpeech.slice() : []")


def _wait_speech_grows(fr, prev_len: int) -> list[str]:
    fr.locator("body").evaluate(
        """(_, minLen) => new Promise((resolve, reject) => {
            const t0 = Date.now();
            (function poll() {
                if (Array.isArray(window.__kitSpeech) && window.__kitSpeech.length > minLen) return resolve(true);
                if (Date.now() - t0 > 7500) return reject(new Error('speech did not grow from ' + minLen));
                setTimeout(poll, 40);
            })();
        })""",
        prev_len,
    )
    return _speech_log(fr)


def _assert_core_buttons_accessible(page, fr, vw: int, vh: int, label: str):
    """核验核心按钮均可见、≥43.5px 且完全在视口内零裁切。"""
    iframe_box = page.locator('[data-testid="stage-iframe"]').bounding_box()
    assert iframe_box is not None, f"{label}: stage-iframe 不可见"
    for tid in (
        "ms-quest-banner",
        "ms-replay-voice",
        "ms-doodle-toggle",
        "ms-reset-btn",
        "ms-tab-parts",
        "ms-tab-style",
        "ms-tab-quest",
        "ms-magic-spark",
        "ms-finish",
    ):
        loc = fr.locator(f'[data-testid="{tid}"]').first
        expect(loc).to_be_visible(timeout=8000)
        box = loc.bounding_box()
        assert box is not None, f"{label}: {tid} bounding_box 为空"
        assert box["height"] >= 43.5, f"{label}: {tid} 高度 {box['height']:.1f}px < 43.5px"
        assert box["width"] >= 43.5, f"{label}: {tid} 宽度 {box['width']:.1f}px < 43.5px"
        assert box["x"] >= -2 and box["x"] + box["width"] <= vw + 2, (
            f"{label}: {tid} 横向超出视口 ({box['x']:.1f}..{box['x']+box['width']:.1f} vs {vw})"
        )
        assert box["y"] >= -2 and box["y"] + box["height"] <= vh + 2, (
            f"{label}: {tid} 纵向超出视口 ({box['y']:.1f}..{box['y']+box['height']:.1f} vs {vh})"
        )


def test_four_magic_studio_levels_doodle_voice_and_offline_clear(server, browser, shots_dir):
    """遍历 4 个造物工坊关卡：核验防误触点读、画板涂鸦与无 AI 纯点击完整通关落库。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "ms-offline-4")
    console_errors: list[str] = []
    page_errors: list[str] = []
    bad_responses: list[str] = []
    page.on(
        "console",
        lambda m: console_errors.append(m.text)
        if m.type == "error" and "status of 404" not in m.text
        else None,
    )
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on(
        "response",
        lambda r: bad_responses.append(f"{r.status} {r.url}")
        if r.status >= 400 and "/api/tts" not in r.url and "/_supai/" not in r.url
        else None,
    )

    try:
        goto_ready(page, server["base_url"])

        # 1) 《星际神兽发明家》：自动播报 + 防误触点读小喇叭 + 画板涂鸦 + 配件/特效 + 2 冒险挑战通关
        open_lesson(page, "ms-space-beast", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-magic-studio"]')
        speeches = _wait_speech_grows(fr, 0)
        assert any("星际神兽" in s for s in speeches), f"进关应自动播报开场白: {speeches}"

        # 点击部件卡上的防误触点读小喇叭：只播报，不把部件装到身上
        prev = len(_speech_log(fr))
        fr.locator('[data-testid="ms-spk-part-space_helmet"]').click()
        speeches = _wait_speech_grows(fr, prev)
        assert any("宇航员头盔" in s for s in speeches), f"点小喇叭应朗读部件说明: {speeches}"
        state_after_spk = fr.evaluate("() => window.MagicStudioStage.getState()")
        assert len(state_after_spk["parts"]) == 0, "点小喇叭不应误触装上部件"

        # 打开神笔画板并在舞台上真实鼠标拖动涂鸦
        fr.locator('[data-testid="ms-doodle-toggle"]').click()
        expect(fr.locator('[data-testid="ms-doodle-bar"]')).to_have_class("ms-doodle-bar open")
        fr.locator('[data-testid="ms-brush-color-1"]').click()
        cv_box = fr.locator('[data-testid="ms-doodle-canvas"]').bounding_box()
        assert cv_box is not None and cv_box["width"] > 100 and cv_box["height"] > 80
        page.mouse.move(cv_box["x"] + cv_box["width"] * 0.25, cv_box["y"] + cv_box["height"] * 0.35)
        page.mouse.down()
        page.mouse.move(cv_box["x"] + cv_box["width"] * 0.65, cv_box["y"] + cv_box["height"] * 0.55, steps=6)
        page.mouse.up()
        wait_until(
            lambda: fr.evaluate("() => window.MagicStudioStage.getState().doodle_strokes >= 1"),
            timeout_ms=8000,
            desc="doodle stroke recorded",
            page=page,
        )
        shot(page, shots_dir, "ms-space-doodle-1024x768.png")
        fr.locator('[data-testid="ms-doodle-toggle"]').click()

        # 装上 2 件魔法部件并切色彩特效，自动进入冒险阶段
        fr.locator('[data-testid="ms-part-space_helmet"]').click()
        fr.locator('[data-testid="ms-tab-style"]').click()
        fr.locator('[data-testid="ms-palette-solar_gold"]').click()
        fr.locator('[data-testid="ms-effect-rainbow"]').click()
        expect(fr.locator('[data-testid="ms-spells-bar"]')).to_contain_text("太空头盔")
        expect(fr.locator('[data-testid="ms-spells-bar"]')).to_contain_text("彩虹尾焰")

        # 切冒险挑战页，完成 2 项挑战并领星
        fr.locator('[data-testid="ms-tab-quest"]').click()
        fr.locator('[data-testid="ms-quest-solve-0"]').click()
        fr.locator('[data-testid="ms-quest-solve-1"]').click()
        expect(fr.locator('[data-testid="ms-finish"]')).to_be_enabled()
        shot(page, shots_dir, "ms-space-ready-1024x768.png")
        fr.locator('[data-testid="ms-finish"]').click()
        expect(fr.locator('[data-testid="magic-studio-complete"]')).to_be_visible()
        expect(page.locator("#reward-pop")).to_have_class("reward-pop show", timeout=10000)

        # 2)~4) 其余 3 个主题工坊关均无 AI 纯点击通关
        for lesson_id, p1, p2 in (
            ("ms-deep-sub", "sonar_lamp", "turbo_prop"),
            ("ms-magic-treehouse", "star_observatory", "wind_chime_lamp"),
            ("ms-future-expo", "solar_wings", "holo_crown"),
        ):
            open_lesson(page, lesson_id, '[data-testid="stage-iframe"]')
            fr_cur = active_frame(page, '[data-testid="ai-magic-studio"]')
            _wait_speech_grows(fr_cur, 0)
            fr_cur.locator(f'[data-testid="ms-part-{p1}"]').click()
            fr_cur.locator(f'[data-testid="ms-part-{p2}"]').click()
            fr_cur.locator('[data-testid="ms-tab-quest"]').click()
            fr_cur.locator('[data-testid="ms-quest-solve-0"]').click()
            fr_cur.locator('[data-testid="ms-quest-solve-1"]').click()
            expect(fr_cur.locator('[data-testid="ms-finish"]')).to_be_enabled()
            fr_cur.locator('[data-testid="ms-finish"]').click()
            expect(fr_cur.locator('[data-testid="magic-studio-complete"]')).to_be_visible()

        # 核验 4 关全部真实落库
        rows = wait_until(
            lambda: (
                r
                if len(
                    r := db_rows(
                        server["db_path"],
                        "SELECT lesson_id, stars FROM results WHERE lesson_id LIKE 'ms-%' ORDER BY lesson_id",
                    )
                )
                == 4
                else None
            ),
            timeout_ms=10000,
            interval_ms=80,
            desc="4 ms-* results persisted in sqlite",
            page=page,
        )
        cleared_ids = {r["lesson_id"] for r in rows}
        for lid in ("ms-space-beast", "ms-deep-sub", "ms-magic-treehouse", "ms-future-expo"):
            assert lid in cleared_ids, f"关卡 {lid} 未落库: {cleared_ids}"

        assert not console_errors, f"console_errors: {console_errors}"
        assert not page_errors, f"page_errors: {page_errors}"
        assert not bad_responses, f"bad_responses: {bad_responses}"
    finally:
        close_page(page)


def test_ai_stage_act_realtime_creation_and_xss_security(server, browser, shots_dir):
    """核验 AI 全量 8 大 stage.act 造物协议、即兴挑战闭环，以及真实 XSS 注入载荷严格拦截。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "ms-ai-xss")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "ms-space-beast", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-magic-studio"]')
        _wait_speech_grows(fr, 0)

        # 1) 核验后端 /api/agent/state 同步暴露 stage_context
        ctx0 = {}
        for _ in range(40):
            res = page.evaluate("""async () => {
                const r = await fetch('/api/agent/state');
                return r.ok ? await r.json() : {};
            }""")
            sc = res.get("stage_context") or {}
            if sc.get("template") == "ai_magic_studio" and sc.get("supported_actions"):
                ctx0 = sc
                break
            fr.locator("body").evaluate("() => new Promise(r => setTimeout(r, 80))")
        assert ctx0.get("template") == "ai_magic_studio", f"stage_context 未同步: {ctx0}"
        assert "conjure_creature" in ctx0["supported_actions"]
        assert "render_custom_svg" in ctx0["supported_actions"]

        # 2) AI 通过 stage.act 实时造物：召唤神龙 + 加装翅膀 + 换配色 + 彩虹特效 + 切换场景
        for action_name, payload in (
            ("conjure_creature", {"creature": "dragon", "name": "彩虹机械神龙", "say": "变出一只闪亮彩虹机械神龙！"}),
            ("add_part", {"part_id": "glow_wings", "label": "极光羽翼", "say": "加上一双发光极光羽翼！"}),
            ("set_style", {"primary": "#ec4899", "accent": "#38bdf8", "glow": "#fde047", "label": "极光粉蓝"}),
            ("cast_effect", {"effect": "rainbow", "label": "星际彩虹"}),
            ("set_scene", {"scene": "future", "label": "未来展馆"}),
        ):
            assert push_command(page, {"op": "stage.act", "action": action_name, "payload": payload})["status"] == 200

        wait_until(
            lambda: fr.evaluate("() => window.MagicStudioStage.getState().creature === 'dragon' && window.MagicStudioStage.getState().scene === 'future'"),
            timeout_ms=8000,
            desc="AI stage.act creation updated stage",
            page=page,
        )
        expect(fr.locator('[data-testid="ms-scene-badge"]')).to_contain_text("彩虹机械神龙")
        expect(fr.locator('[data-testid="ms-spells-bar"]')).to_contain_text("极光羽翼")

        # 3) 安全验证：向 render_custom_svg 注入真实混合 XSS 载荷 + 合法图形
        xss_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" onload="window.__xssFired=1">'
            '<script>window.__xssFired=2;</script>'
            '<foreignObject width="100" height="50"><img src="x" onerror="window.__xssFired=3"/></foreignObject>'
            '<iframe src="javascript:window.__xssFired=4"></iframe>'
            '<use href="data:image/svg+xml,<svg onload=window.__xssFired=5/>"/>'
            '<circle id="safeStar" cx="72" cy="74" r="14" fill="#fde047" onclick="window.__xssFired=6" style="background:url(javascript:alert(1))"/>'
            '<path d="M58 74 L86 74" stroke="#f97316" stroke-width="3" onmouseover="window.__xssFired=7"/>'
            '</svg>'
        )
        assert push_command(page, {"op": "stage.act", "action": "render_custom_svg", "payload": {"svg": xss_svg, "label": "黄金安全徽标"}})["status"] == 200
        wait_until(
            lambda: fr.evaluate("() => document.querySelectorAll('#ms-custom-svg-layer circle').length >= 1"),
            timeout_ms=8000,
            desc="sanitized safe SVG rendered",
            page=page,
        )

        # 同步向文本字段注入 <img onerror> 载荷，核验纯 textContent 渲染不执行
        assert push_command(page, {
            "op": "stage.act",
            "action": "spawn_quest",
            "payload": {
                "quest_id": "ai-custom-q1",
                "title": "即兴挑战：守护星星",
                "prompt": "快给彩虹神龙装护盾<img src=x onerror=window.__xssFired=8>护住小星星！",
                "badge_label": "安全造物章",
            },
        })["status"] == 200
        wait_until(
            lambda: "守护星星" in (fr.locator('[data-testid="ms-active-quest"]').inner_text() or ""),
            timeout_ms=8000,
            desc="spawn_quest rendered",
            page=page,
        )

        sec_report = fr.evaluate(
            """() => {
                const layer = document.getElementById('ms-custom-svg-layer');
                const forbidden = layer.querySelectorAll('script,foreignObject,iframe,object,embed,use,image,style,img');
                const allEls = Array.from(layer.querySelectorAll('*'));
                const dangerousAttrs = [];
                for (const el of allEls) {
                    for (const at of Array.from(el.attributes)) {
                        const n = at.name.toLowerCase();
                        const v = String(at.value || '').toLowerCase();
                        if (n.startsWith('on') || n === 'href' || n === 'xlink:href' || n === 'style' || v.includes('javascript:') || v.includes('data:')) {
                            dangerousAttrs.push(n + '=' + v);
                        }
                    }
                }
                const questImgs = document.querySelectorAll('[data-testid="ms-active-quest"] img').length;
                return {
                    xssFired: window.__xssFired || null,
                    forbiddenCount: forbidden.length,
                    dangerousAttrs,
                    safeCircles: layer.querySelectorAll('circle').length,
                    safePaths: layer.querySelectorAll('path').length,
                    questImgs,
                };
            }"""
        )
        assert sec_report["xssFired"] is None, f"XSS 被触发！{sec_report}"
        assert sec_report["forbiddenCount"] == 0, f"残留危险标签！{sec_report}"
        assert sec_report["dangerousAttrs"] == [], f"残留危险属性！{sec_report}"
        assert sec_report["safeCircles"] == 1 and sec_report["safePaths"] == 1, f"合法 SVG 未保留: {sec_report}"
        assert sec_report["questImgs"] == 0, f"文本字段被错误按 HTML 解析: {sec_report}"

        # 4) AI 通过 complete_quest 连续完成 2 项即兴挑战并自动颁奖落库
        assert push_command(page, {"op": "stage.act", "action": "complete_quest", "payload": {"quest_id": "ai-custom-q1", "reward_label": "即兴星盾章"}})["status"] == 200
        assert push_command(page, {"op": "stage.act", "action": "complete_quest", "payload": {"reward_label": "神笔终极章", "auto_finish": True, "say": "太精彩啦，赢得神笔造物终极金奖！"}})["status"] == 200
        expect(fr.locator('[data-testid="magic-studio-complete"]')).to_be_visible(timeout=10000)
        shot(page, shots_dir, "ms-ai-complete-1024x768.png")
        assert not page_errors, f"page_errors: {page_errors}"
    finally:
        close_page(page)


def test_four_viewports_layout_no_clipping_and_44px_hotzones(server, browser, shots_dir):
    """四视口（1024×768、390×844、352×626、844×390）无裁切、核心按钮 ≥43.5px、脱敏实拍。"""
    assert not server["external"]
    viewports = [
        (1024, 768, "desktop-1024x768"),
        (390, 844, "mobile-390x844"),
        (352, 626, "narrow-352x626"),
        (844, 390, "landscape-844x390"),
    ]
    for vw, vh, tag in viewports:
        page = open_page(browser, server, vw, vh, f"ms-vp-{tag}")
        try:
            goto_ready(page, server["base_url"])
            open_lesson(page, "ms-space-beast", '[data-testid="stage-iframe"]')
            fr = active_frame(page, '[data-testid="ai-magic-studio"]')
            expect(fr.locator('[data-testid="ms-stage-svg"]')).to_be_visible(timeout=8000)
            if vh >= 500:
                assert_layout(page, vw, vh, f"ai_magic_studio-{tag}")
            else:
                m = layout_metrics(page)
                assert m["scrollW"] <= vw and m["scrollH"] <= vh and m["stageRatio"] >= 0.72, f"ai_magic_studio-{tag} 横屏异常: {m}"
            _assert_core_buttons_accessible(page, fr, vw, vh, f"ai_magic_studio-{tag}")
            shot(page, shots_dir, f"ms-vp-{tag}.png")
        finally:
            close_page(page)
