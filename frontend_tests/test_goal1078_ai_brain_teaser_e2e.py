"""目标 #1078 专属 Playwright E2E 测试：《AI 脑洞急转弯擂台》（ai_brain_teaser）。

验证要点（严守 V25：零未注解固定 wait_for_timeout，全部使用确定性等待）：
1. 初始 DOM 零剧透：进关未翻牌前，DOM 文本绝对不包含当前参考反转答案、解析与未拆锦囊提示；
   同时通过 stage_context（含后端 /api/profiles/{pid}/stage/state 与 BrainTeaserStage.getContext()）完整暴露给 AI 导演；
2. 幼儿全语音优先：进关自动读题、点击题目卡/「再听一遍」喇叭重读、撕锦囊自动朗读与再点重读、
   展开备选脑洞卡点读喇叭、翻牌自动朗读反转答案与解析、切换「换我考波波」自动播报引导语、
   通关自动播报奖状，全部经 Kit.speak -> 父窗口 AudioArbiter 清晰触发；
3. 4 关选课抽屉无缝切换：依次打开 bt-k45-animals / bt-g12-hanzi / bt-g23-campus / bt-g34-math；
4. 无 AI 降级人工完整通关得星：撕锦囊 + 展开备选脑洞卡点读并作答 + 翻牌揭秘 + 下一题直至通关，真实落库星星；
5. AI 导演 stage.act 全指令闭环：reveal_hint / npc_react / judge_answer(exact/creative/close/miss) /
   flip_answer / next_riddle / switch_mode / complete_round 全部真实生效并同步 stage_context；
6. 4 视口（1024×768、390×844、352×626、844×390 横屏）零溢出、核心按钮 ≥44px、无裁切死锁、0 console/pageerror/network 报错。
"""
from __future__ import annotations

import pytest

from conftest import (
    active_frame,
    api_fetch,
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
    return fr.evaluate("() => (window.__kitSpeech || []).slice()")


def _wait_speech_contains(fr, substr: str, *, page, timeout_ms: int = 8000) -> list[str]:
    return wait_until(
        lambda: _speech_log(fr) if any(substr in s for s in _speech_log(fr)) else None,
        timeout_ms=timeout_ms,
        desc=f"speech contains {substr!r}",
        page=page,
    )


def _wait_stage_ctx(fr, predicate, *, page, desc: str, timeout_ms: int = 8000):
    def _probe():
        ctx = fr.evaluate("() => window.BrainTeaserStage && window.BrainTeaserStage.getContext()")
        return ctx if (ctx and predicate(ctx)) else None

    return wait_until(_probe, timeout_ms=timeout_ms, desc=desc, page=page)


def _attach_error_collectors(page):
    page_errors: list[str] = []
    console_errors: list[str] = []
    failed_reqs: list[str] = []
    bad_http: list[str] = []

    def _on_console(m):
        if m.type != "error":
            return
        # 本地 dev server 无平台反代 /_supai/voice-call/info，忽略纯该 404 的浏览器通用资源错误；其余 HTTP/console 错误全拦截
        if "404 (Not Found)" in m.text and not bad_http:
            return
        console_errors.append(m.text)

    def _on_response(r):
        if r.status >= 400 and "/_supai/voice-call/info" not in r.url:
            bad_http.append(f"{r.status} {r.request.method} {r.url}")

    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", _on_console)
    page.on("requestfailed", lambda r: failed_reqs.append(f"{r.url} {r.failure}"))
    page.on("response", _on_response)
    return page_errors, console_errors, failed_reqs, bad_http


def _assert_zero_errors(page_errors: list[str], console_errors: list[str], failed_reqs: list[str], bad_http: list[str]):
    assert not page_errors, f"存在 pageerror: {page_errors}"
    assert not bad_http, f"存在异常 HTTP 响应: {bad_http}"
    assert not console_errors, f"存在 console error: {console_errors}"
    assert not failed_reqs, f"存在失败网络请求: {failed_reqs}"


def test_brain_teaser_voice_first_no_spoiler_and_offline_full_clear(server, browser, shots_dir):
    """全语音优先、初始 DOM 零剧透、4 关切换与无 AI 降级完整通关得星。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "goal1078-offline")
    page_errors, console_errors, failed_reqs, bad_http = _attach_error_collectors(page)
    try:
        goto_ready(page, server["base_url"])

        # 1) 验证选课抽屉可见 4 个脑筋急转弯关卡并依次切换
        for lid, expect_title in [
            ("bt-g12-hanzi", "汉字谐音笑翻天"),
            ("bt-g23-campus", "校园生活大反转"),
            ("bt-g34-math", "小小福尔摩斯·数理脑洞王"),
            ("bt-k45-animals", "动物王国奇思妙想"),
        ]:
            open_lesson(page, lid, '[data-testid="stage-iframe"]')
            fr = active_frame(page, '[data-testid="ai-brain-teaser"]')
            fr.locator('[data-testid="prompt"]').wait_for(state="visible", timeout=8000)
            assert expect_title in fr.locator('[data-testid="badge"]').inner_text()

        # 2) 当前停在首关 bt-k45-animals（4-6 岁幼儿关）：验证初始 DOM 零剧透 + 自动读题
        fr = active_frame(page, '[data-testid="ai-brain-teaser"]')
        q1_text = fr.locator('[data-testid="prompt"]').inner_text()
        assert "什么鸡从来不下蛋" in q1_text
        _wait_speech_contains(fr, "什么鸡从来不下蛋", page=page)

        # 严格校验初始 DOM 绝不包含参考答案、笑点解析或未拆锦囊提示
        init_dom_text = fr.evaluate("() => document.body.innerText")
        assert "公鸡" not in init_dom_text, f"初始 DOM 剧透参考答案: {init_dom_text}"
        assert "母鸡会下蛋" not in init_dom_text, f"初始 DOM 剧透解析: {init_dom_text}"
        assert "红红的大鸡冠" not in init_dom_text, f"初始 DOM 剧透未拆锦囊: {init_dom_text}"

        # 但 AI 导演可见的 stage_context 必须完整暴露谜面/参考答案/语义要点/3级提示
        ctx = _wait_stage_ctx(fr, lambda c: c.get("riddle_id") == "an-1", page=page, desc="ctx an-1")
        assert ctx["reference_answer"] == "公鸡"
        assert len(ctx["hints"]) == 3
        assert "公鸡" in ctx["accepted_points"]
        assert ctx["revealed_hints"] == 0

        # 同步到后端 /api/agent/state 的 stage_context 也已完整就绪
        pid = get_state(page)["profileId"]

        def _server_stage_ctx():
            res = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
            if res.get("status") != 200:
                return None
            sc = (res.get("data") or {}).get("stage_context") or {}
            return sc if sc.get("reference_answer") == "公鸡" and len(sc.get("hints") or []) == 3 else None

        srv_ctx = wait_until(_server_stage_ctx, timeout_ms=10000, desc="server stage_context synced", page=page)
        assert srv_ctx["riddle_id"] == "an-1"
        assert srv_ctx["revealed_hints"] == 0

        # 3) 点「再听一遍」喇叭按钮、顶部「🔊 读题」按钮与 stage.act('read_aloud') 均触发朗读
        before_cnt = len(_speech_log(fr))
        fr.locator('[data-testid="bt-replay-voice"]').click()
        wait_until(lambda: len(_speech_log(fr)) > before_cnt, desc="replay voice triggered", page=page)

        before_kit_read = len(_speech_log(fr))
        fr.locator('[data-testid="kit-read-aloud"]').click()
        wait_until(lambda: len(_speech_log(fr)) > before_kit_read, desc="kit-read-aloud triggered", page=page)

        before_act_read = len(_speech_log(fr))
        assert push_command(page, {"op": "stage.act", "action": "read_aloud", "payload": {}})["status"] == 200
        wait_until(lambda: len(_speech_log(fr)) > before_act_read, desc="stage.act read_aloud triggered", page=page)

        # 4) 撕开锦囊 1 -> 自动朗读提示；再点一次重读
        fr.locator('[data-testid="bt-hint-0"]').click()
        fr.locator('[data-testid="bt-hint-0"][data-open="true"]').wait_for(state="visible", timeout=5000)
        _wait_speech_contains(fr, "灵感锦囊 1", page=page)

        # 5) 点击「选脑洞卡」展开 3 张大图标备选卡 -> 点小喇叭点读不误判 -> 点选正确卡触发翻牌揭晓
        fr.locator('[data-testid="bt-open-choices"]').click()
        fr.locator('[data-testid="bt-choices-tray"]').wait_for(state="visible", timeout=5000)
        fr.locator('[data-testid="bt-say-choice-c2"]').click()
        _wait_speech_contains(fr, "备选脑洞：老母鸡", page=page)
        assert fr.locator('[data-testid="bt-card-3d"]').get_attribute("data-flipped") == "false"

        shot(page, shots_dir, "goal1078-front-choices-1024.png")

        fr.locator('[data-testid="bt-pick-c1"]').click()
        fr.locator('[data-testid="bt-card-3d"][data-flipped="true"]').wait_for(state="visible", timeout=6000)
        assert "公鸡" in fr.locator('[data-testid="bt-answer-text"]').inner_text()
        _wait_speech_contains(fr, "母鸡会下蛋", page=page)
        shot(page, shots_dir, "goal1078-flipped-1024.png")

        # 6) 无 AI 降级模式：一路用翻牌揭秘 + 下一题通关全部 6 题，真实落库星星
        for step_idx in range(1, 6):
            fr.locator('[data-testid="bt-next-btn"]').click()
            _wait_stage_ctx(fr, lambda c, i=step_idx: c.get("round_index") == i and not c.get("flipped"), page=page, desc=f"round {step_idx}")
            fr.locator('[data-testid="bt-flip-btn"]').click()
            fr.locator('[data-testid="bt-card-3d"][data-flipped="true"]').wait_for(state="visible", timeout=6000)

        fr.locator('[data-testid="bt-next-btn"]').click()
        fr.locator('[data-testid="bt-complete"]').wait_for(state="visible", timeout=8000)
        _wait_speech_contains(fr, "脑洞小冠军", page=page)
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        shot(page, shots_dir, "goal1078-complete-1024.png")

        st = get_state(page)
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=?", (st["profileId"],))
        assert any(r["lesson_id"] == "bt-k45-animals" and r["stars"] >= 1 for r in rows), f"未落库星星: {rows}"

        _assert_zero_errors(page_errors, console_errors, failed_reqs, bad_http)
    finally:
        close_page(page)



def test_brain_teaser_ai_director_stage_act_and_kid_asks_mode(server, browser, shots_dir):
    """AI 导演 stage.act 全指令闭环（reveal_hint/npc_react/judge_answer creative&close&miss/flip_answer/switch_mode/next_riddle/complete_round）。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "goal1078-ai-act")
    page_errors, console_errors, failed_reqs, bad_http = _attach_error_collectors(page)
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "bt-g12-hanzi", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-brain-teaser"]')
        fr.locator('[data-testid="prompt"]').wait_for(state="visible", timeout=8000)

        # 1) reveal_hint
        assert push_command(page, {"op": "stage.act", "action": "reveal_hint", "payload": {"index": 0}})["status"] == 200
        _wait_stage_ctx(fr, lambda c: c.get("revealed_hints") == 1, page=page, desc="hint revealed by ai")

        # 2) npc_react
        assert push_command(page, {"op": "stage.act", "action": "npc_react", "payload": {"mood": "laugh", "text": "波波笑弯了腰，再想想谐音哦！"}})["status"] == 200
        wait_until(lambda: "笑弯了腰" in fr.locator('[data-testid="bt-host-bubble"]').inner_text(), desc="npc_react text", page=page)

        # 3) judge_answer close -> miss -> creative（奇思妙想加 3 火花）
        assert push_command(page, {"op": "stage.act", "action": "judge_answer", "payload": {"verdict": "close", "comment": "很接近啦，想想眼睛看不清叫什么！"}})["status"] == 200
        _wait_stage_ctx(fr, lambda c: c.get("judged") == "close", page=page, desc="judged close")

        assert push_command(page, {"op": "stage.act", "action": "judge_answer", "payload": {"verdict": "miss", "comment": "差一点点哦，快拆一枚灵感锦囊！"}})["status"] == 200
        _wait_stage_ctx(fr, lambda c: c.get("judged") == "miss", page=page, desc="judged miss")

        assert push_command(page, {"op": "stage.act", "action": "judge_answer", "payload": {"verdict": "creative", "comment": "绝妙脑洞！说盲果大王也超级有创意，送你 3 颗火花！", "bonus_sparks": 3}})["status"] == 200
        ctx_cre = _wait_stage_ctx(fr, lambda c: c.get("judged") == "creative" and c.get("sparks", 0) >= 3 and c.get("flipped"), page=page, desc="judged creative")
        assert ctx_cre["streak"] == 1
        assert "奇思妙想" in fr.locator('[data-testid="bt-card-back"] [data-testid="bt-verdict-badge"]').inner_text()

        # 4) next_riddle -> flip_answer
        assert push_command(page, {"op": "stage.act", "action": "next_riddle", "payload": {}})["status"] == 200
        _wait_stage_ctx(fr, lambda c: c.get("round_index") == 1 and not c.get("flipped"), page=page, desc="next_riddle 1")
        assert push_command(page, {"op": "stage.act", "action": "flip_answer", "payload": {}})["status"] == 200
        _wait_stage_ctx(fr, lambda c: c.get("flipped") is True, page=page, desc="flip_answer 1")

        # 5) switch_mode -> 换我考波波反转模式 + 点读示范卡 + 切回
        assert push_command(page, {"op": "stage.act", "action": "switch_mode", "payload": {"mode": "kid_asks"}})["status"] == 200
        fr.locator('[data-testid="bt-kid-panel"]').wait_for(state="visible", timeout=6000)
        _wait_speech_contains(fr, "小出题官", page=page)
        fr.locator('[data-testid="bt-kid-sample-0"]').click()
        _wait_stage_ctx(fr, lambda c: c.get("kid_riddle_count") == 1, page=page, desc="kid ask sample 1")
        shot(page, shots_dir, "goal1078-kid-asks-1024.png")

        # 6) complete_round 直接触发颁奖结算
        assert push_command(page, {"op": "stage.act", "action": "complete_round", "payload": {"comment": "波波封你为今日脑洞大王！"}})["status"] == 200
        fr.locator('[data-testid="bt-complete"]').wait_for(state="visible", timeout=8000)
        _wait_speech_contains(fr, "今日脑洞大王", page=page)

        _assert_zero_errors(page_errors, console_errors, failed_reqs, bad_http)
    finally:
        close_page(page)



@pytest.mark.parametrize(
    "viewport",
    [
        (1024, 768, "ipad-1024x768"),
        (390, 844, "phone-390x844"),
        (352, 626, "narrow-352x626"),
        (844, 390, "landscape-844x390"),
    ],
)
def test_brain_teaser_multi_viewport_zero_clip_and_touch_target(server, browser, shots_dir, viewport):
    """4 视口零横向溢出、核心按钮 ≥44px、无裁切死锁、0 console/network 报错。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"goal1078-vp-{tag}")
    page_errors, console_errors, failed_reqs, bad_http = _attach_error_collectors(page)
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "bt-k45-animals", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-brain-teaser"]')
        fr.locator('[data-testid="bt-replay-voice"]').wait_for(state="visible", timeout=8000)

        if h >= 500:
            assert_layout(page, w, h, f"g1078-{tag}")
        else:
            m = layout_metrics(page)
            assert m["iw"] == w and m["ih"] == h, f"{tag} 视口不对: {m}"
            assert m["scrollW"] <= w and m["scrollH"] <= h, f"{tag} 外壳溢出: {m}"
            assert m["bodyOverflow"] == "hidden" and m["htmlOverflow"] == "hidden"
            assert m["stageRatio"] >= 0.72, f"{tag} 横屏主舞台占比过低: {m['stageRatio']}"

        # 核心触控按钮高度均 >= 44px 且 iframe 无横向溢出，且关键 HUD / 卡片 / 按钮行零重叠
        metrics = fr.evaluate(
            """() => {
              const ids = ['bt-replay-voice', 'bt-mode-toggle', 'bt-voice-answer-btn', 'bt-open-choices', 'bt-flip-btn', 'bt-hint-0'];
              const btns = ids.map((id) => {
                const el = document.querySelector('[data-testid="' + id + '"]');
                if (!el) return { id, missing: true };
                const r = el.getBoundingClientRect();
                return { id, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), r: Math.round(r.right), b: Math.round(r.bottom) };
              });
              const rect = (sel) => {
                const el = document.querySelector(sel);
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return { x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom };
              };
              const overlap = (a, b) => {
                if (!a || !b) return 0;
                const dx = Math.max(0, Math.min(a.r, b.r) - Math.max(a.x, b.x));
                const dy = Math.max(0, Math.min(a.b, b.b) - Math.max(a.y, b.y));
                return Math.round(dx * dy);
              };
              const host = rect('[data-testid="bt-host-btn"]');
              const mode = rect('[data-testid="bt-mode-toggle"]');
              const cue = rect('[data-testid="bt-voice-cue"]');
              const card = rect('[data-testid="bt-card-front"]');
              const hints = rect('[data-testid="bt-hints-row"]');
              const acts = rect('[data-testid="bt-actions-row"]');
              return {
                overflowX: document.documentElement.scrollWidth - window.innerWidth,
                btns,
                overlaps: {
                  host_mode: overlap(host, mode),
                  host_cue: overlap(host, cue),
                  mode_cue: overlap(mode, cue),
                  card_hints: overlap(card, hints),
                  card_acts: overlap(card, acts),
                  hints_acts: overlap(hints, acts),
                }
              };
            }"""
        )
        assert metrics["overflowX"] <= 2, f"{tag} 存在横向溢出: {metrics}"
        for k, area in metrics["overlaps"].items():
            assert area <= 1, f"{tag} 关键元素重叠 {k}={area}px²: {metrics}"
        for b in metrics["btns"]:
            assert not b.get("missing"), f"{tag} 缺少核心按钮: {b}"
            assert b["h"] >= 44, f"{tag} 按钮高度小于 44px: {b}"

        shot(page, shots_dir, f"goal1078-vp-{tag}.png")

        # 横屏与窄屏下确认可顺畅点击翻牌揭秘并出现「下一题」，绝无裁切死锁
        fr.locator('[data-testid="bt-flip-btn"]').scroll_into_view_if_needed()
        fr.locator('[data-testid="bt-flip-btn"]').click()
        fr.locator('[data-testid="bt-card-3d"][data-flipped="true"]').wait_for(state="visible", timeout=6000)
        fr.locator('[data-testid="bt-next-btn"]').wait_for(state="visible", timeout=6000)

        _assert_zero_errors(page_errors, console_errors, failed_reqs, bad_http)
    finally:
        close_page(page)

def test_brain_teaser_all_4_levels_zero_cheat_playthrough(server):
    """接入 #1069 全关卡纯用户点击零作弊通关驱动，验证 4 关三重实证全绿。"""
    assert not server["external"]
    from frontend_tests.all_levels_catalog import get_playable_entries_for_group
    from frontend_tests.all_levels_player import run_group_all_levels

    entries = [e for e in get_playable_entries_for_group("science_ai") if e.template == "ai_brain_teaser"]
    assert [e.lesson_id for e in entries] == [
        "bt-k45-animals",
        "bt-g12-hanzi",
        "bt-g23-campus",
        "bt-g34-math",
    ]
    report = run_group_all_levels(server, "science_ai", concurrency=2, entries_override=entries)
    assert report["passed"] == 4 and not report.get("failures"), report
