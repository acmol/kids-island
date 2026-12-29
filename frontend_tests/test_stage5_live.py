"""阶段 5（目标 #621 / 对齐 #699）真实线上站（https://kids-island.tonglu.ai/）端到端实测。

用法：
  KIDS_E2E_BASE_URL=https://kids-island.tonglu.ai \
  KIDS_E2E_LOGIN_FILE=/tmp/live-login.json \
  KIDS_E2E_LOGIN_ORIGIN=https://tonglu.ai \
  KIDS_E2E_TIMEOUT_SCALE=5 \
  KIDS_SHOTS_DIR=/workspace/artifacts/stage5-live \
  python -m pytest frontend_tests/test_stage5_live.py -v

安全纪律：
- 不直查数据库、不破坏 /data/kids.db；
- 护眼测试前记录当前每日时长与家长设置，测试结束后通过家长锁 API 恢复原值，避免遗留“1 分钟护眼锁屏”脏状态。
"""
from __future__ import annotations

import json
import os
import time
from urllib.parse import quote

import pytest

from conftest import (
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_parent_token_via_api,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)
from test_testenv_live import login_test_env, wait_eval

pytestmark = pytest.mark.skipif(not os.environ.get("KIDS_E2E_BASE_URL"), reason="未设置 KIDS_E2E_BASE_URL，跳过线上实测")


def test_stage5_live_full_loop(server, browser, shots_dir):
    assert server["external"], "请设置 KIDS_E2E_BASE_URL 指向线上站点"
    page = open_page(browser, server, 1024, 768, None)
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    orig_limit = None
    orig_difficulty = None
    orig_note = None
    pid = None
    try:
        login_test_env(page, server["base_url"])
        goto_ready(page, server["base_url"])
        for _ in range(360):
            if page.evaluate("document.fonts.check('16px KidsRound')"):
                break
            page.wait_for_timeout(200)
        assert_layout(page, 1024, 768, "线上阶段5横屏首页")

        # 0. 检查 /healthz 与 /bridge/status（确认已跑新版本镜像与 tonglu+director 适配层）
        hz = api_fetch(page, "GET", "/healthz")
        assert hz["status"] == 200 and hz["data"].get("bridge") == "ok", hz
        assert hz["data"].get("ai_provider") in ("tonglu", "director"), hz

        wait_eval(page, "window.__kidsIsland.getState().bridge.syncCount >= 1", 15000)
        wait_eval(page, "window.__kidsIsland.getState().voice.mode !== 'probing'", 15000)
        st0 = get_state(page)
        pid = st0["profileId"]
        assert 0 < st0["bridge"]["lastSnapshotBytes"] < 8192
        assert st0["bridge"]["screenshotCount"] == 0
        shot(page, shots_dir, "live-s5-01-home-bridge.png")

        # 备份原家长设置，防止测试结束遗留脏配置
        ptok0 = get_parent_token_via_api(page)
        rep0 = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report?parent_token={quote(ptok0)}")
        assert rep0["status"] == 200
        orig_limit = rep0["data"]["profile"]["daily_limit_minutes"]
        orig_difficulty = rep0["data"]["profile"]["difficulty"]
        orig_note = rep0["data"]["profile"]["parent_note"]

        # 若线上账号当前已处于护眼达标（restOpen），先临时放宽上限再测
        if st0.get("restOpen") or rep0["data"]["playtime"]["reached"]:
            safe_limit = max(60, int(rep0["data"]["playtime"]["used_seconds"] // 60) + 30)
            api_fetch(
                page,
                "PATCH",
                f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok0)}",
                {"daily_limit_minutes": min(180, safe_limit)},
            )
            goto_ready(page, server["base_url"])
            wait_eval(page, "window.__kidsIsland.getState().bridge.syncCount >= 1", 15000)
            st0 = get_state(page)

        bst = api_fetch(page, "GET", f"/api/profiles/{pid}/bridge/status")
        assert bst["status"] == 200 and bst["data"]["active_client_id"] == st0["bridge"]["clientId"]

        # 1. 人工选课 -> 黄金节点 ②（连错2次 + 停顿20s）-> 黄金节点 ①（答对过关）
        open_lesson(page, "island-count", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="choice-5"]', timeout_ms=25000)
        page.wait_for_timeout(400)
        wrong_r = api_fetch(
            page,
            "POST",
            f"/api/profiles/{pid}/events",
            {
                "event": "stage.wrong",
                "lesson_id": "island-count",
                "consecutive_wrong": 2,
                "selected": 3,
                "expected": 5,
                "client_id": st0["bridge"]["clientId"],
            },
        )
        assert wrong_r["status"] == 200 and len(wrong_r["data"]["event_ids"]) == 2
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('别着急')", 15000)
        shot(page, shots_dir, "live-s5-02-wrong-hint.png")

        page.evaluate("window.__kidsIsland.bridge.triggerIdle(22)")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('思考')", 15000)

        stars_before = get_state(page)["stars"]
        cel_before = get_state(page)["rewards"]["celebrateCount"]
        frame.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector("#reward-pop.show", timeout=15000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('星星')", 15000)
        assert get_state(page)["rewards"]["celebrateCount"] >= cel_before + 1
        assert get_state(page)["stars"] >= stars_before
        shot(page, shots_dir, "live-s5-03-complete-praise.png")

        # 2. 黄金节点 ③：开口说“我想换成挖掘机数数” -> 安全沙箱 AI 现场改题 + 真实答题记分
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        shot(page, shots_dir, "live-s5-04-talk-modal.png")
        page.click('[data-testid="quick-excavator"]')
        page.wait_for_selector('[data-testid="talk-layer"]', state="hidden")
        remix_frame = active_frame(page, '[data-testid="remix-stage"]', timeout_ms=25000)
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('挖掘机')", 15000)
        shot(page, shots_dir, "live-s5-05-remix-excavator.png")

        remix_frame.locator('[data-testid="remix-item-1"]').click()
        stars_pre_remix = get_state(page)["stars"]
        remix_frame.locator('[data-testid="choice-5"]').click()
        page.wait_for_timeout(1200)
        # 按目标 #714 统一默认清零安全阀：AI 现场改题局默认 0 星不直刷
        assert get_state(page)["stars"] == stars_pre_remix
        assert get_state(page)["gameSession"]["taintedByAi"] is True

        # 3. AI 快速导航（看彩虹图片）+ 按需单张截图
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page.click('[data-testid="quick-rainbow"]')
        page.wait_for_selector('[data-testid="image-stage"]', timeout=20000)
        shot(page, shots_dir, "live-s5-06-quick-nav-image.png")

        req_shot = api_fetch(
            page,
            "POST",
            "/api/agent/screenshot",
            {"profile_id": pid, "client_id": st0["bridge"]["clientId"], "reason": "live_verify"},
        )
        assert req_shot["status"] in (200, 429)
        if req_shot["status"] == 200:
            wait_eval(page, "window.__kidsIsland.getState().bridge.screenshotCount >= 1", 20000)
            latest_shot = api_fetch(page, "GET", f"/api/profiles/{pid}/bridge/screenshot/latest")
            assert latest_shot["status"] == 200 and latest_shot["data"]["mime"] == "image/jpeg"

        # 4. 竖屏布局核验
        page.set_viewport_size({"width": 768, "height": 1024})
        page.wait_for_timeout(450)
        assert_layout(page, 768, 1024, "线上阶段5竖屏")
        shot(page, shots_dir, "live-s5-07-portrait.png")

        # 5. 黄金节点 ④：护眼到点验证（切回横屏，临时调低每日上限触发一次，结束后立即恢复）
        page.set_viewport_size({"width": 1024, "height": 768})
        ptok1 = get_parent_token_via_api(page)
        assert api_fetch(page, "PATCH", f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok1)}", {"daily_limit_minutes": 1})["status"] == 200
        add_pt = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 60, "client_id": st0["bridge"]["clientId"]})
        assert add_pt["status"] == 200 and add_pt["data"]["reached"] is True
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=15000)
        shot(page, shots_dir, "live-s5-08-eyecare-rest.png")

        # 6. 验证 /api/agent/state 与诊断日志无敏感凭据泄露
        ag_st = api_fetch(page, "GET", "/api/agent/state")
        assert ag_st["status"] == 200 and "parent_token" not in json.dumps(ag_st["data"])
        logs = api_fetch(page, "GET", f"/api/profiles/{pid}/bridge/logs")
        assert logs["status"] == 200 and len(logs["data"]["logs"]) >= 3
        assert not page_errors, page_errors
    finally:
        # 无论成功或失败，恢复线上档案原始护眼时长（且保证不留在 1 分钟）
        if pid is not None:
            try:
                restore_limit = max(20, int(orig_limit or 20))
                ptok_end = get_parent_token_via_api(page)
                api_fetch(
                    page,
                    "PATCH",
                    f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok_end)}",
                    {
                        "daily_limit_minutes": restore_limit,
                        "difficulty": orig_difficulty or "normal",
                        "parent_note": orig_note if orig_note is not None else "",
                    },
                )
            except Exception as e:
                print("RESTORE_SETTINGS_WARN:", e)
        close_page(page)
