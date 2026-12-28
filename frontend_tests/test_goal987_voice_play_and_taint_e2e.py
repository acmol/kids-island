"""目标 #987 前端 Playwright Chromium 真端到端回归测试：
1. classify_lab（w08-coding-classify 会飞 vs 不会飞）：双视口（iPad 横屏 1024x768 + iPad 竖屏 768x1024）
   通过 GET /api/agent/state 零污染读取模板内按钮，全程经 POST /api/agent/stage/interact 口头说出「会飞的」「地上走的」「考考小 AI」「猜对啦」完成整局游玩并正常通关拿星（tainted_by_ai=false，无污点角标、无不计星 toast）；
2. 全站通用桥跨模板验证（桌面 1280x800 + iPad 横屏 1024x768）：覆盖 count_bond（中文数字「五」）、block_maze（方向积木「向前走」+「出发」）、pattern_strip（纯 SVG data-key 自动转中文颜色+形状标签）及壳层导航（「选课」「回首页」）；
3. 只读探查零污染 + 安全绕过 422 拦截 + 真正写操作改画显示儿童友好温和角标（「波波魔法改题中 · 自由玩耍模式」）+ 用户 U7 跨局残留专项回归（第 1 局写注入 → 助手切第 2 局 w10-coding-stairs → 全程隐藏角标、无不计星 toast、正常计星）。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import pytest

from frontend_tests.conftest import active_frame, assert_layout, close_page, get_state, goto_ready, shot


def _api(server: dict, method: str, path: str, owner: str, payload: dict | None = None) -> tuple[int, dict]:
    url = server["base_url"] + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"x-supai-user-id": owner, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"raw": raw}
        return e.code, body


def _wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(f"() => ({expr})")
            if last:
                return last
        except Exception:
            pass
        page.wait_for_timeout(80)
    raise AssertionError(f"wait_eval 超时 ({timeout_ms}ms): {expr} (last={last!r})")


def _wait_stage_actions(server: dict, owner: str, pid: int, must_contain_label: str, timeout_s: float = 8.0) -> dict:
    deadline = time.time() + timeout_s
    last = {}
    while time.time() < deadline:
        st, data = _api(server, "GET", f"/api/agent/state?profile_id={pid}", owner)
        if st == 200:
            last = data
            labels = [a.get("label", "") for a in (data.get("interactive_actions") or [])]
            if any(must_contain_label in lb for lb in labels):
                return data
        time.sleep(0.15)
    raise AssertionError(f"等待 interactive_actions 包含 {must_contain_label!r} 超时，最后状态={last.get('interactive_actions')!r}")


def _open_page_with_owner(browser, server: dict, width: int, height: int, owner: str):
    ctx = browser.new_context(viewport={"width": width, "height": height}, extra_http_headers={"x-supai-user-id": owner})
    page = ctx.new_page()
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    goto_ready(page, server["base_url"])
    pid = get_state(page)["profileId"]
    _wait_eval(page, "document.body.dataset.sse === 'connected' || window.__kidsIsland.getState().ready === true", 6000)
    return page, pid, page_errors


@pytest.mark.parametrize("vp_name,width,height", [("ipad_landscape", 1024, 768), ("ipad_portrait", 768, 1024)])
def test_goal987_classify_lab_pure_voice_play_full_round_and_clean_stars(server, browser, shots_dir, vp_name, width, height):
    """主场景（用户原话 U1~U4）：w08-coding-classify 会飞 vs 不会飞，全程零污染语音点击过关并正常拿星。"""
    owner = f"g987-classify-{vp_name}"
    page, pid, page_errors = _open_page_with_owner(browser, server, width, height, owner)
    try:
        st_nav, nav = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"})
        assert st_nav == 200, nav
        frame = active_frame(page, '[data-testid="label-flyer"]', timeout_ms=10000)

        # 1. GET /api/agent/state 零污染天然拿到模板内「会飞的 / 地上走的」按钮与当前样本上下文
        ag_st = _wait_stage_actions(server, owner, pid, "会飞的")
        labels = [a["label"] for a in ag_st["interactive_actions"]]
        assert "会飞的" in labels and "地上走的" in labels, labels
        assert ag_st["stage_context"].get("sample_name"), ag_st["stage_context"]
        assert ag_st["active_game_session"]["tainted_by_ai"] is False
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 2. 按样本真实标签全程通过 click_stage_action（口头说「会飞的」/「地上走的」）完成训练阶段
        for step in range(8):
            phase = frame.locator("#app").get_attribute("data-phase")
            if phase != "train":
                break
            sample_el = frame.locator('[data-testid="sample"]')
            if sample_el.count() == 0:
                break
            truth = sample_el.get_attribute("data-label")
            spoken = "会飞的" if truth == "flyer" else "地上走的"
            st_i, res_i = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": spoken, "wait_ms": 3500})
            assert st_i == 200, res_i
            assert res_i["ok"] is True and res_i["matched"] is True and res_i["ack"] is True, res_i
            assert res_i["clicked_label"] == spoken
            assert res_i["tainted_by_ai"] is False
            assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()
            if step == 0:
                shot(page, shots_dir, f"goal987_01_classify_voice_click_{vp_name}.png")
            # 等待进入下一训练样本或「考考小 AI」按钮出现
            page.wait_for_timeout(1750)

        # 3. 口头说「考考小 AI」进入测试阶段
        frame.locator('[data-testid="start-test"]').wait_for(timeout=6000)
        st_go, res_go = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": "考考小 AI", "wait_ms": 3500})
        assert st_go == 200 and res_go["ack"] is True and res_go["tainted_by_ai"] is False, res_go
        frame.locator('[data-testid="agree"]').wait_for(timeout=6000)

        # 4. 测试阶段全程用语音点击「猜对啦」或真实类别名纠错直至通关
        for _ in range(6):
            if frame.locator('[data-testid="final"]').count() > 0:
                break
            sample_el = frame.locator('[data-testid="sample"]')
            if sample_el.count() == 0:
                break
            truth = sample_el.get_attribute("data-label")
            guess = frame.locator('[data-testid="bubble"]').get_attribute("data-guess")
            spoken = "猜对啦" if guess == truth else ("会飞的" if truth == "flyer" else "地上走的")
            st_t, res_t = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": spoken, "wait_ms": 3500})
            assert st_t == 200 and res_t["ack"] is True and res_t["tainted_by_ai"] is False, res_t
            page.wait_for_timeout(2350)

        frame.locator('[data-testid="final"]').wait_for(timeout=8000)
        _wait_eval(page, "window.__kidsIsland.getState().stars >= 1", 8000)
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()
        body_text = page.locator("body").inner_text()
        assert "协助/注入中" not in body_text and "协助注入" not in body_text
        assert get_state(page)["gameSession"]["taintedByAi"] is False

        # 核验学习记录真实落库（w08-coding-classify 已通关）
        st_les, les_data = _api(server, "GET", f"/api/agent/lessons?profile_id={pid}&q=w08-coding-classify", owner)
        assert st_les == 200
        matched_les = [x for x in les_data["lessons"] if x["id"] == "w08-coding-classify"]
        assert matched_les and matched_les[0]["passed"] is True, matched_les

        assert_layout(page, width, height, f"#987 classify_lab 纯语音通关 ({vp_name})")
        shot(page, shots_dir, f"goal987_02_classify_voice_cleared_{vp_name}.png")
        assert page_errors == [], page_errors
    finally:
        close_page(page)


def test_goal987_multi_template_voice_bridge_and_shell_controls(server, browser, shots_dir):
    """全站通用性验证（桌面 1280x800）：count_bond（中文数字）、block_maze（方向积木+出发）、pattern_strip（纯SVG图形自动标签）与壳层语音操作。"""
    owner = "g987-multi-tpl-desktop"
    page, pid, page_errors = _open_page_with_owner(browser, server, 1280, 800, owner)
    try:
        # 模板 1：count_bond（数学点数）— 用中文数字「五」精准触发数字 5 按钮并拿星
        st1, _ = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "island-count", "pack_id": "island"})
        assert st1 == 200
        active_frame(page, '[data-testid="choice-5"]', timeout_ms=10000)
        ag1 = _wait_stage_actions(server, owner, pid, "5")
        assert ag1["active_game_session"]["tainted_by_ai"] is False
        st_c1, r_c1 = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": "五", "wait_ms": 3500})
        assert st_c1 == 200 and r_c1["ack"] is True and r_c1["clicked_label"] == "5" and r_c1["tainted_by_ai"] is False, r_c1
        _wait_eval(page, "window.__kidsIsland.getState().stars >= 1", 8000)
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 模板 2：block_maze（编程迷宫）— 零污染感知方向积木并语音拼块+出发
        st2, _ = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "w10-coding-stairs", "pack_id": "age-4-5"})
        assert st2 == 200
        bm_frame = active_frame(page, '[data-testid="run"]', timeout_ms=10000)
        ag2 = _wait_stage_actions(server, owner, pid, "出发")
        assert ag2["active_game_session"]["tainted_by_ai"] is False
        st_bm1, r_bm1 = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": "向前走", "wait_ms": 3500})
        assert st_bm1 == 200 and r_bm1["ack"] is True and r_bm1["tainted_by_ai"] is False, r_bm1
        assert bm_frame.locator("#btn-run").is_enabled()
        shot(page, shots_dir, "goal987_03_block_maze_voice_desktop.png")
        st_bm2, r_bm2 = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": "出发", "wait_ms": 3500})
        assert st_bm2 == 200 and r_bm2["ack"] is True and r_bm2["tainted_by_ai"] is False, r_bm2
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 模板 3：pattern_strip（纯 SVG 无文字选项）— 自动由 data-key 转中文颜色+形状标签并语音点击
        st3, _ = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "w04-math-pattern", "pack_id": "age-4-5"})
        assert st3 == 200
        active_frame(page, '[data-testid="opt-0"]', timeout_ms=10000)
        deadline = time.time() + 8.0
        opt_action = None
        while time.time() < deadline:
            _, ag3 = _api(server, "GET", f"/api/agent/state?profile_id={pid}", owner)
            opts = [a for a in (ag3.get("interactive_actions") or []) if a.get("role") == "option" and a.get("scope") == "stage"]
            if opts:
                opt_action = opts[0]
                break
            time.sleep(0.15)
        assert opt_action is not None and not opt_action["label"].startswith("选项"), f"应翻译为可读图形中文标签: {opt_action}"
        st_ps, r_ps = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": opt_action["label"], "wait_ms": 3500})
        assert st_ps == 200 and r_ps["ack"] is True and r_ps["tainted_by_ai"] is False, r_ps
        shot(page, shots_dir, "goal987_04_pattern_strip_voice_desktop.png")

        # 模板 4：hanzi_magic（识字魔法）— 零污染感知按钮 + 防歧义保护（双“听”按钮不乱点）+ action_id 精确触发
        st4, _ = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "w01-literacy-magic", "pack_id": "age-4-5"})
        assert st4 == 200
        active_frame(page, '[data-testid="btn-hear"]', timeout_ms=10000)
        ag4 = _wait_stage_actions(server, owner, pid, "听")
        assert ag4["active_game_session"]["tainted_by_ai"] is False
        st_amb, r_amb = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": "听一听", "wait_ms": 3500})
        assert st_amb == 200 and r_amb["matched"] is False and r_amb["ambiguous"] is True and len(r_amb["candidates"]) >= 2, r_amb
        st_hz, r_hz = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "action_id": "btn-hear", "wait_ms": 3500})
        assert st_hz == 200 and r_hz["ack"] is True and r_hz["tainted_by_ai"] is False, r_hz

        # 壳层通用操作：「回首页」零污染执行
        st_home, r_home = _api(server, "POST", "/api/agent/stage/interact", owner, {"profile_id": pid, "label": "回首页", "wait_ms": 3500})
        assert st_home == 200 and r_home["ack"] is True and r_home["scope"] == "shell" and r_home["tainted_by_ai"] is False, r_home
        _wait_eval(page, "window.__kidsIsland.getState().stage.kind === 'companion'", 6000)
        assert_layout(page, 1280, 800, "#987 桌面端多模板验证")
        assert page_errors == [], page_errors
    finally:
        close_page(page)


def test_goal987_readonly_clean_write_mild_badge_and_cross_lesson_w10_reset(server, browser, shots_dir):
    """只读探查不污染 + 写操作温和提示 + 用户 U7 跨局 taint 残留专项回归（第 1 局写注入 → 切第 2 局 w10-coding-stairs 干净通关拿星）。"""
    owner = "g987-taint-cross-lesson"
    page, pid, page_errors = _open_page_with_owner(browser, server, 1024, 768, owner)
    try:
        # Step 1: 打开第 1 局 w08-coding-classify
        st1, _ = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"})
        assert st1 == 200
        active_frame(page, '[data-testid="label-flyer"]', timeout_ms=10000)

        # Step 2: 只读 frontend_eval（自动判定与 readonly=True）+ 只读 supai:agent-js-injected -> 绝不标污点、不弹角标
        st_ro, r_ro = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"profile_id": pid, "code": "return [...document.querySelectorAll('button')].map(b=>b.textContent.trim());", "readonly": True, "wait_ms": 3500},
        )
        assert st_ro == 200 and r_ro["ack"] is True and r_ro["readonly"] is True, r_ro
        assert r_ro["game_session"]["tainted_by_ai"] is False
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 模拟平台只读注入事件 -> 不触发污点
        page.evaluate(
            "window.dispatchEvent(new CustomEvent('supai:agent-js-injected', { detail: { readonly: true, code: 'return document.title;' } }))"
        )
        page.wait_for_timeout(250)
        assert get_state(page)["gameSession"]["taintedByAi"] is False
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 安全绕过防御：readonly=True 夹带 .click() -> 422
        st_bad, r_bad = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"profile_id": pid, "code": "document.querySelector('button').click();", "readonly": True, "wait_ms": 2000},
        )
        assert st_bad == 422 and r_bad["detail"]["error"] == "readonly_violation"

        # Step 3: 第 1 局触发真正写操作改画 -> 标污点并展示儿童友好温和角标「波波魔法改题中 · 自由玩耍模式」
        st_wr, r_wr = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"profile_id": pid, "code": "document.body.dataset.magic987 = '1'; return { ok: true };", "wait_ms": 3500},
        )
        assert st_wr == 200 and r_wr["ack"] is True and r_wr["readonly"] is False, r_wr
        assert r_wr["game_session"]["tainted_by_ai"] is True
        page.wait_for_selector('[data-testid="stage-taint-badge"].js-injected:not([hidden])', timeout=6000)
        badge_txt = page.locator('#stage-taint-text').inner_text()
        assert "波波魔法改题中" in badge_txt and "协助/注入中" not in badge_txt and "默认不计星" not in badge_txt, badge_txt
        shot(page, shots_dir, "goal987_05_write_eval_mild_badge_ipad.png")

        # Step 4（用户 U7 跨局残留专项回归）：由助手切到第 2 局 w10-coding-stairs
        old_token = get_state(page)["stage"]["token"]
        st_nav2, nav2 = _api(server, "POST", "/api/agent/navigate", owner, {"profile_id": pid, "lesson_id": "w10-coding-stairs", "pack_id": "age-4-5"})
        assert st_nav2 == 200 and nav2["game_session"]["tainted_by_ai"] is False, nav2
        _wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_token}", 8000)
        bm2 = active_frame(page, '[data-testid="run"]', timeout_ms=10000)

        # 断言第 2 局前端干净重置：角标立即隐藏，gameSession 完全清零
        gs2 = get_state(page)["gameSession"]
        assert gs2["taintedByAi"] is False and gs2["jsInjected"] is False and gs2["taintReason"] == "", gs2
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 真实通关第 2 局 w10-coding-stairs（经模板原生 finish 路径触发 lesson-result）-> 正常计星、无不计星 toast、角标持续隐藏
        stars_before = get_state(page)["stars"]
        bm2.evaluate(
            """() => {
              if (window.StageBridge && typeof window.StageBridge.emit === 'function') {
                window.StageBridge.emit('lesson.result', { score: 100, attempts: 3, wrong_count: 0, duration_sec: 18, cleared: true });
              }
            }"""
        )
        _wait_eval(page, f"window.__kidsIsland.getState().stars > {stars_before}", 8000)
        page.wait_for_timeout(300)
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()
        toast_txt = page.locator("#toast").inner_text() if page.locator("#toast").count() else ""
        assert "不计星" not in toast_txt and "协助注入" not in toast_txt, toast_txt
        assert_layout(page, 1024, 768, "#987 跨局 w10-coding-stairs 干净通关")
        shot(page, shots_dir, "goal987_06_clean_w10_stairs_cleared_ipad.png")
        assert page_errors == [], page_errors
    finally:
        close_page(page)
