"""目标 #1077 全链路 Playwright E2E 测试：《跨时空情境对话屋》（ai_roleplay_world）。

覆盖：
1. 选课抽屉可见全部 4 个跨学科情境关卡（伦敦魔法面包店、星际小老板杂货铺、穿越唐朝和李白对诗、白垩纪恐龙探险营地）；
2. 5 岁不识字幼儿全语音闭环：进关自动播报开场白、每步互动自动播报、大号「再听一遍」重读、商品/文物/短语卡/救生圈点哪读哪（面包店核验英文点读）；
3. 无 AI 完整降级通关：4 关均可纯点击完成全部任务闭环、弹出结算卡并真实落库星星；
4. 完整 AI 协议实证：/api/agent/state 暴露丰富 stage_context，stage.act 8 类核心指令（serve_item/show_bill/give_coins/show_artifact/show_lifeline/npc_mood/advance_goal/complete_mission）与 voice.transcript 实时驱动舞台并落库；
5. 四视口（1024×768、390×844、352×626、844×390）一号红线零裁切、核心按钮 ≥44px、0 console error / pageerror / 4xx-5xx。
"""
from __future__ import annotations

import pytest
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


def _wait_speech_grows(fr, prev_len: int, timeout: int = 8000) -> list[str]:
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


def _assert_theater_hud_no_overlap(fr, label: str):
    """核验 rp-theater 内角色标牌与语音提示胶囊（roleplay-voice-cue）零重叠且不越界裁切。"""
    geo = fr.evaluate(
        """() => {
            const rect = (sel) => {
                const el = document.querySelector(sel);
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom};
            };
            const overlap = (a, b) => {
                if (!a || !b) return 0;
                const dx = Math.max(0, Math.min(a.r, b.r) - Math.max(a.x, b.x));
                const dy = Math.max(0, Math.min(a.b, b.b) - Math.max(a.y, b.y));
                return dx * dy;
            };
            const tag = rect('[data-testid="rp-npc-tag"]');
            const vc = rect('#rp-vc-slot');
            const cue = rect('[data-testid="roleplay-voice-cue"]');
            const scene = rect('.rp-scene-wrap');
            const bubble = rect('[data-testid="rp-npc-bubble"]');
            return {
                tag, vc, cue, scene, bubble,
                tag_vc_overlap: overlap(tag, vc),
                tag_cue_overlap: overlap(tag, cue),
                tag_bubble_overlap: overlap(tag, bubble),
                vc_bubble_overlap: overlap(vc, bubble),
            };
        }"""
    )
    assert geo["tag"] and geo["vc"] and geo["cue"] and geo["scene"], f"{label}: theater HUD 元素缺失: {geo}"
    assert geo["tag_vc_overlap"] == 0, f"{label}: rp-npc-tag 与 #rp-vc-slot 重叠 {geo['tag_vc_overlap']:.1f}px²: {geo}"
    assert geo["tag_cue_overlap"] == 0, f"{label}: rp-npc-tag 与 roleplay-voice-cue 重叠 {geo['tag_cue_overlap']:.1f}px²: {geo}"
    assert geo["tag_bubble_overlap"] == 0, f"{label}: rp-npc-tag 与对话气泡重叠: {geo}"
    assert geo["vc_bubble_overlap"] == 0, f"{label}: 语音提示胶囊与对话气泡重叠: {geo}"
    scene = geo["scene"]
    for name in ("tag", "vc", "cue"):
        box = geo[name]
        assert box["x"] >= scene["x"] - 1.5 and box["r"] <= scene["r"] + 1.5, (
            f"{label}: {name} 横向越出 scene-wrap ({box} vs {scene})"
        )
        assert box["y"] >= scene["y"] - 1.5 and box["b"] <= scene["b"] + 1.5, (
            f"{label}: {name} 纵向越出 scene-wrap ({box} vs {scene})"
        )


def _assert_core_buttons_accessible(page, fr, vw: int, vh: int, label: str):
    """核验核心按钮均可见、≥43.5px 且不被视口裁切。"""
    iframe_box = page.locator('[data-testid="stage-iframe"]').bounding_box()
    assert iframe_box is not None, f"{label}: stage-iframe 不可见"
    for tid in ("rp-replay-voice", "rp-goal-btn", "rp-lifeline-btn", "rp-finish", "rp-toggle-helper"):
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


def test_four_scenarios_voice_first_and_no_ai_offline_clear(server, browser, shots_dir):
    """遍历 4 个跨学科情境关：核验全语音自动播报/点读/救生圈与无 AI 完整降级通关落库。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "rp-offline-4")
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

        # 1) 《伦敦魔法面包店》：自动开场播报 + 点大号重读 + 点救生圈英文发音 + 点可颂/牛奶/谢谢通关
        open_lesson(page, "rp-london-bakery", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-roleplay-world"]')
        expect(fr.locator('[data-testid="rp-npc-bubble"]')).to_contain_text("London Magic Bakery")
        speeches = _wait_speech_grows(fr, 0)
        assert any("London Magic Bakery" in s or "伦敦魔法面包店" in s for s in speeches), f"进关应自动播报开场白: {speeches}"

        # 点击大号「再听一遍」喇叭按钮触发重读
        prev = len(_speech_log(fr))
        fr.locator('[data-testid="rp-replay-voice"]').click()
        speeches = _wait_speech_grows(fr, prev)
        assert len(speeches) > prev

        # 打开「语音救生圈」，点第一张英文词卡听发音并推进上菜
        prev = len(_speech_log(fr))
        fr.locator('[data-testid="rp-lifeline-btn"]').click()
        expect(fr.locator('[data-testid="rp-lifeline-drawer"]')).to_have_class("rp-lifeline-drawer open")
        shot(page, shots_dir, "rp-bakery-lifeline-1024x768.png")
        speeches = _wait_speech_grows(fr, prev)
        assert any("语音救生圈" in s for s in speeches)

        prev = len(_speech_log(fr))
        fr.locator('[data-testid="rp-ll-card-0"]').click()
        speeches = _wait_speech_grows(fr, prev)
        assert any("croissant" in s.lower() for s in speeches), f"英语救生圈点击应朗读英文: {speeches}"
        expect(fr.locator('[data-testid="rp-tray-item-croissant"]')).to_be_visible()

        # 点货架上的热牛奶（点哪读哪 + 上托盘 + 出账单），再点谢谢卡，点领星星通关
        fr.locator('[data-testid="rp-item-milk"]').click()
        expect(fr.locator('[data-testid="rp-tray-item-milk"]')).to_be_visible()
        expect(fr.locator('[data-testid="rp-bill-box"]')).to_be_visible()
        fr.locator('[data-testid="rp-reply-3"]').click()
        expect(fr.locator('[data-testid="rp-finish"]')).to_be_enabled()
        shot(page, shots_dir, "rp-bakery-ready-1024x768.png")
        fr.locator('[data-testid="rp-finish"]').click()
        expect(fr.locator('[data-testid="roleplay-complete"]')).to_be_visible()
        expect(page.locator("#reward-pop")).to_have_class("reward-pop show", timeout=10000)

        # 2) 《星际小老板的杂货铺》：摆星光苹果(2) + 月亮果汁(3) + 投硬币找零 5 星币通关
        open_lesson(page, "rp-star-market", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="ai-roleplay-world"]')
        expect(fr2.locator('[data-testid="rp-bill-box"]')).to_be_visible()
        _wait_speech_grows(fr2, 0)
        fr2.locator('[data-testid="rp-item-star_apple"]').click()
        fr2.locator('[data-testid="rp-item-moon_juice"]').click()
        expect(fr2.locator('[data-testid="rp-tray-total"]')).to_contain_text("合计 5 星币")
        prev = len(_speech_log(fr2))
        fr2.locator('[data-testid="rp-coin-2"]').click()
        _wait_speech_grows(fr2, prev)
        fr2.locator('[data-testid="rp-coin-2"]').click()
        fr2.locator('[data-testid="rp-coin-1"]').click()
        expect(fr2.locator('[data-testid="rp-finish"]')).to_be_enabled()
        shot(page, shots_dir, "rp-market-change-1024x768.png")
        fr2.locator('[data-testid="rp-finish"]').click()
        expect(fr2.locator('[data-testid="roleplay-complete"]')).to_be_visible()

        # 3) 《穿越唐朝：和李白对诗聊天》：接诗 + 解锁 3 张盛唐文物明信片通关
        open_lesson(page, "rp-tang-libai", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="ai-roleplay-world"]')
        expect(fr3.locator('[data-testid="rp-artifact-list"]')).to_be_visible()
        _wait_speech_grows(fr3, 0)
        fr3.locator('[data-testid="rp-reply-0"]').click()
        fr3.locator('[data-testid="rp-reply-1"]').click()
        fr3.locator('[data-testid="rp-reply-2"]').click()
        expect(fr3.locator('[data-testid="rp-artifact-count"]')).to_contain_text("已集齐 3/3")
        expect(fr3.locator('[data-testid="rp-finish"]')).to_be_enabled()
        shot(page, shots_dir, "rp-tang-libai-1024x768.png")
        fr3.locator('[data-testid="rp-finish"]').click()
        expect(fr3.locator('[data-testid="roleplay-complete"]')).to_be_visible()

        # 4) 《白垩纪连线：恐龙探险营地》：点击提问卡 + 解锁 3 张发光化石明信片通关
        open_lesson(page, "rp-dino-camp", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="ai-roleplay-world"]')
        expect(fr4.locator('[data-testid="rp-artifact-list"]')).to_be_visible()
        _wait_speech_grows(fr4, 0)
        fr4.locator('[data-testid="rp-artifact-trex_tooth"]').click()
        fr4.locator('[data-testid="rp-artifact-triceratops_horn"]').click()
        fr4.locator('[data-testid="rp-artifact-dino_egg"]').click()
        expect(fr4.locator('[data-testid="rp-artifact-count"]')).to_contain_text("已集齐 3/3")
        expect(fr4.locator('[data-testid="rp-finish"]')).to_be_enabled()
        shot(page, shots_dir, "rp-dino-camp-1024x768.png")
        fr4.locator('[data-testid="rp-finish"]').click()
        expect(fr4.locator('[data-testid="roleplay-complete"]')).to_be_visible()

        # 核验 SQLite 真实落库 4 关通关星星（等待第 4 关异步 POST 落库完成，杜绝竞态）
        rows = wait_until(
            lambda: (
                r
                if len(
                    r := db_rows(
                        server["db_path"],
                        "SELECT lesson_id, stars FROM results WHERE lesson_id LIKE 'rp-%' ORDER BY lesson_id",
                    )
                )
                == 4
                else None
            ),
            timeout_ms=10000,
            interval_ms=80,
            desc="4 rp-* results persisted in sqlite",
        )
        assert len(rows) == 4, f"应落库全部 4 关 rp-* 通关记录: {rows}"
        assert not console_errors, f"console errors: {console_errors}"
        assert not page_errors, f"page errors: {page_errors}"
        assert not bad_responses, f"4xx/5xx responses: {bad_responses}"
    finally:
        close_page(page)


def test_ai_stage_context_and_all_stage_act_commands(server, browser, shots_dir):
    """验证 /api/agent/state 暴露完整 stage_context 及 8 类 stage.act 与 voice.transcript 实时驱动。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "rp-ai-act")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "rp-london-bakery", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-roleplay-world"]')
        _wait_speech_grows(fr, 0)

        # 1) 轮询后端 /api/agent/state 确认 stage_context 已上报完整角色人设、菜单与 supported_actions
        ctx = {}
        for _ in range(40):
            res = page.evaluate("""async () => {
                const r = await fetch('/api/agent/state');
                return r.ok ? await r.json() : {};
            }""")
            sc = res.get("stage_context") or {}
            if sc.get("template") == "ai_roleplay_world" and sc.get("role_persona"):
                ctx = sc
                break
            fr.locator("body").evaluate("() => new Promise(r => setTimeout(r, 80))")
        assert ctx.get("scenario") == "bakery", f"stage_context 未上报 scenario=bakery: {ctx}"
        assert ctx.get("role_persona", {}).get("name") == "面包师佩佩"
        assert ctx.get("language_mode") == "bilingual_en"
        assert "serve_item" in (ctx.get("supported_actions") or [])
        assert "complete_mission" in (ctx.get("supported_actions") or [])

        # 2) voice.transcript 语音转写直达舞台
        assert push_command(page, {"op": "stage.act", "action": "voice.transcript", "payload": {"transcript": "I want one croissant please"}})["status"] == 200
        expect(fr.locator('[data-testid="rp-tray-item-croissant"]')).to_be_visible(timeout=8000)

        # 3) serve_item：AI 临场端出菜单外的“莓果魔法华夫饼”
        assert push_command(
            page,
            {
                "op": "stage.act",
                "action": "serve_item",
                "payload": {"item_id": "berry_waffle", "name": "莓果华夫饼", "en": "Berry Waffle", "icon": "cake", "price": 5, "qty": 1, "say": "Ding-dong! Fresh Berry Waffle!"},
            },
        )["status"] == 200
        expect(fr.locator('[data-testid="rp-tray-item-berry_waffle"]')).to_be_visible(timeout=8000)

        # 4) show_bill + give_coins：AI 亮出账单并投币找零
        assert push_command(
            page,
            {"op": "stage.act", "action": "show_bill", "payload": {"total": 8, "customer_paid": 10, "target_change": 2}},
        )["status"] == 200
        expect(fr.locator('[data-testid="rp-bill-summary"]')).to_contain_text("找零目标 2", timeout=8000)

        assert push_command(page, {"op": "stage.act", "action": "give_coins", "payload": {"amount": 2}})["status"] == 200
        expect(fr.locator('[data-testid="rp-bill-summary"]')).to_contain_text("已放 2", timeout=8000)

        # 5) show_artifact：AI 现场赠送“伦敦魔法勋章”明信片
        assert push_command(
            page,
            {
                "op": "stage.act",
                "action": "show_artifact",
                "payload": {"artifact_id": "london_badge", "title": "伦敦烘焙勋章", "badge": "AI 惊喜", "icon": "sparkle", "fact": "奖励最棒的小小英语点单明星！"},
            },
        )["status"] == 200
        expect(fr.locator('[data-testid="rp-artifact-london_badge"]')).to_be_visible(timeout=8000)

        # 6) show_lifeline：AI 动态降难下发定制语音救生圈词卡
        assert push_command(
            page,
            {
                "op": "stage.act",
                "action": "show_lifeline",
                "payload": {
                    "open": True,
                    "cards": [{"id": "ai-ll-1", "text": "Thank you, Pepe!", "sub": "谢谢佩佩！", "icon": "heart", "speak_lang": "en-US"}],
                },
            },
        )["status"] == 200
        expect(fr.locator('[data-testid="rp-lifeline-drawer"]')).to_have_class("rp-lifeline-drawer open", timeout=8000)
        expect(fr.locator('[data-testid="rp-ll-card-0"]')).to_contain_text("Thank you, Pepe!")
        shot(page, shots_dir, "rp-ai-act-lifeline-1024x768.png")

        # 7) npc_mood + advance_goal + complete_mission
        assert push_command(
            page,
            {"op": "stage.act", "action": "npc_mood", "payload": {"mood": "proud", "say": "Superstar!", "cn": "你是最棒的小小英语明星！"}},
        )["status"] == 200
        expect(fr.locator('[data-testid="rp-theater"]')).to_have_attribute("data-mood", "proud", timeout=8000)

        assert push_command(page, {"op": "stage.act", "action": "advance_goal", "payload": {"step": 3}})["status"] == 200
        prev_sp = len(_speech_log(fr))
        assert push_command(page, {"op": "stage.act", "action": "read_aloud", "payload": {}})["status"] == 200
        _wait_speech_grows(fr, prev_sp)
        assert push_command(
            page,
            {"op": "stage.act", "action": "complete_mission", "payload": {"summary": "AI 伙伴佩佩为你颁发光荣英语星星！"}},
        )["status"] == 200
        expect(fr.locator('[data-testid="roleplay-complete"]')).to_be_visible(timeout=8000)
        expect(fr.locator('[data-testid="roleplay-complete"]')).to_contain_text("光荣英语星星")
        assert not page_errors, f"page errors: {page_errors}"
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "viewport",
    [
        (1024, 768, "ipad-1024x768"),
        (390, 844, "mobile-390x844"),
        (352, 626, "narrow-352x626"),
        (844, 390, "landscape-844x390"),
    ],
)
def test_multi_viewport_layout_zero_clip_and_touch_targets(server, browser, shots_dir, viewport):
    """四视口一号红线核验：零溢出、核心按钮 ≥44px、无裁切死锁、0 报错。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"rp-vp-{tag}")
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
        open_lesson(page, "rp-london-bakery", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-roleplay-world"]')
        expect(fr.locator('[data-testid="rp-npc-bubble"]')).to_be_visible(timeout=8000)
        if h >= 500:
            assert_layout(page, w, h, f"rp-{tag}")
        else:
            m = layout_metrics(page)
            assert m["scrollW"] <= w and m["scrollH"] <= h and m["stageRatio"] >= 0.72, f"rp-{tag} 横屏异常: {m}"
        _assert_core_buttons_accessible(page, fr, w, h, f"rp-{tag}")
        _assert_theater_hud_no_overlap(fr, f"rp-{tag}")
        shot(page, shots_dir, f"rp-viewport-{tag}.png")

        # 切到算账杂货铺确认满载硬币台同样零裁切
        open_lesson(page, "rp-star-market", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="ai-roleplay-world"]')
        expect(fr2.locator('[data-testid="rp-coin-5"]')).to_be_visible(timeout=8000)
        if h >= 500:
            assert_layout(page, w, h, f"rp-market-{tag}")
        else:
            m2 = layout_metrics(page)
            assert m2["scrollW"] <= w and m2["scrollH"] <= h and m2["stageRatio"] >= 0.72, f"rp-market-{tag} 横屏异常: {m2}"
        _assert_core_buttons_accessible(page, fr2, w, h, f"rp-market-{tag}")
        _assert_theater_hud_no_overlap(fr2, f"rp-market-{tag}")

        assert not console_errors, f"{tag} console errors: {console_errors}"
        assert not page_errors, f"{tag} page errors: {page_errors}"
        assert not bad_responses, f"{tag} 4xx/5xx responses: {bad_responses}"
    finally:
        close_page(page)
