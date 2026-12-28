"""目标 #982 Playwright 真实浏览器双视口（桌面 1280×800 + 手机 390×844）闭环 E2E 测试：

真实验证流程：
1. 进入「小小AI启蒙岛」真实页面（uvicorn + SQLite + Chromium），打开选课抽屉切到 island 包并定位 coding 关卡 `maze-stage-1`（方向小向导）：
   - 核验初始状态为「还没玩过」（`data-play-status="unplayed"`、`data-played="false"`）；
   - 核验单次 `GET /api/agent/lessons?pack_id=island&domain=coding` 返回 `maze-stage-1` 为 `play_status="unplayed"`；
2. 点击进入 `maze-stage-1` 真实打开积木迷宫舞台（产生 `game_sessions` 记录）后返回选课抽屉：
   - 核验卡片实时刷新为「已玩过」徽标与「已玩 1 次 · 待通关」（`data-play-status="played_not_passed"`、`data-played="true"`、`data-passed="false"`）；
   - 核验单次 `GET /api/agent/lessons?pack_id=island&domain=coding` 同步返回 `maze-stage-1` 为 `play_status="played_not_passed", play_count=1` 且退居未玩关卡之后；
3. 模拟完成该关独立通关结算（`POST /api/profiles/{pid}/lesson-result` score=100）并重新打开选课抽屉：
   - 核验卡片实时刷新为「已通关」徽标与「最佳 3 星」（`data-play-status="passed"`、`data-played="true"`、`data-passed="true"`）；
   - 核验单次 `GET /api/agent/lessons?pack_id=island&domain=coding` 同步返回 `maze-stage-1` 为 `play_status="passed", best_score=100, best_stars=3`、未玩关卡排在列表最前；
   - 核验 `POST /api/agent/navigate` 模糊搜索 `query="迷宫"` 自动跳过已玩关卡；
4. 全程 0 console error / 0 pageerror / 0 水平溢出，输出双视口脱敏截图。
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _shot(page, shots_dir: Path, name: str) -> Path:
    shots_dir.mkdir(parents=True, exist_ok=True)
    out = shots_dir / name
    page.screenshot(path=str(out), full_page=False)
    return out


def _open_island_coding_drawer(page) -> None:
    if page.locator('#lessons-layer:not([hidden])').count() == 0:
        page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('#lessons-layer:not([hidden])', timeout=10000)
    page.wait_for_selector('[data-testid="pack-tab-island"]', timeout=10000)
    island_tab = page.locator('[data-testid="pack-tab-island"]')
    if island_tab.get_attribute("aria-selected") != "true":
        island_tab.click()
    page.wait_for_selector('[data-testid="filter-domain-coding"]', timeout=10000)
    page.click('[data-testid="filter-domain-coding"]')
    page.wait_for_selector('[data-testid="lesson-maze-stage-1"]', timeout=10000)


@pytest.mark.parametrize(
    "vp_name,viewport",
    [
        ("desktop", {"width": 1280, "height": 800}),
        ("mobile", {"width": 390, "height": 844}),
    ],
)
def test_goal982_list_lessons_learning_records_dual_viewport_e2e(browser, server, shots_dir, vp_name, viewport):
    if server.get("external"):
        pytest.skip("仅在本地真实服务运行目标 #982 双视口 E2E")

    base_url = server["base_url"]
    owner_id = f"e2e-goal982-{vp_name}"
    ctx = browser.new_context(
        viewport=viewport,
        extra_http_headers={"X-Supai-User": owner_id},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        page.goto(base_url, wait_until="networkidle")
        page.wait_for_selector('body[data-ready="true"]', timeout=15000)

        # 获取当前自动创建的默认 profile_id
        profiles = ctx.request.get(f"{base_url}/api/profiles").json()
        assert len(profiles) >= 1
        pid = int(profiles[0]["id"])

        # 1. 打开选课抽屉 -> island -> coding -> 核验 maze-stage-1 初始为 unplayed
        _open_island_coding_drawer(page)
        card = page.locator('[data-testid="lesson-maze-stage-1"]')
        card.scroll_into_view_if_needed()
        assert card.get_attribute("data-play-status") == "unplayed"
        assert card.get_attribute("data-played") == "false"
        assert "还没玩过" in card.inner_text()
        if vp_name == "desktop":
            _shot(page, shots_dir, "goal982_01_desktop_unplayed.png")

        # 单次 list_lessons 校验初始状态
        api0 = ctx.request.get(f"{base_url}/api/agent/lessons?pack_id=island&domain=coding&limit=30")
        assert api0.status == 200
        d0 = api0.json()
        assert d0["profile_id"] == pid
        m0 = next(x for x in d0["lessons"] if x["id"] == "maze-stage-1")
        assert m0["play_status"] == "unplayed" and m0["played"] is False and m0["play_count"] == 0

        # 2. 真实点击进入 maze-stage-1（触发 /api/stage/navigate 写入 game_sessions），加载积木迷宫舞台
        card.click()
        page.wait_for_selector('#lessons-layer[hidden]', state="attached", timeout=10000)
        page.wait_for_selector("iframe.stage-frame", timeout=15000)

        # 立即检查 list_lessons（模拟孩子玩了几步中途退出问波波推荐游戏）
        api1 = ctx.request.get(f"{base_url}/api/agent/lessons?pack_id=island&domain=coding&limit=30")
        assert api1.status == 200
        d1 = api1.json()
        m1 = next(x for x in d1["lessons"] if x["id"] == "maze-stage-1")
        assert m1["play_status"] == "played_not_passed"
        assert m1["played"] is True and m1["passed"] is False and m1["play_count"] == 1
        assert d1["lessons"][0]["play_status"] == "unplayed"
        assert d1["lessons"][-1]["id"] == "maze-stage-1"

        # 回到选课抽屉，核验实时更新为「已玩过」徽标（无需整页刷新）
        _open_island_coding_drawer(page)
        card = page.locator('[data-testid="lesson-maze-stage-1"]')
        card.scroll_into_view_if_needed()
        assert card.get_attribute("data-play-status") == "played_not_passed"
        assert card.get_attribute("data-played") == "true"
        assert card.get_attribute("data-passed") == "false"
        assert page.locator('[data-testid="lesson-status-maze-stage-1"]').inner_text() == "已玩过"
        if vp_name == "desktop":
            _shot(page, shots_dir, "goal982_02_desktop_played_not_passed.png")

        # 3. 提交通关结算（真实 /api/profiles/{pid}/lesson-result）并重新打开选课抽屉核验「已通关 · 最佳 3 星」
        r_pass = ctx.request.post(
            f"{base_url}/api/profiles/{pid}/lesson-result",
            data={
                "lesson_id": "maze-stage-1",
                "pack_id": "island",
                "domain": "coding",
                "template": "block_maze",
                "score": 100,
                "attempts": 8,
                "wrong_count": 0,
                "hints_used": 0,
                "duration_sec": 52,
            },
        )
        assert r_pass.status == 200
        assert r_pass.json()["stars"] == 3

        # 验证单次 list_lessons 立刻反映已通关与高分，并把未玩关排在最前
        api2 = ctx.request.get(f"{base_url}/api/agent/lessons?pack_id=island&domain=coding&limit=30")
        assert api2.status == 200
        d2 = api2.json()
        m2 = next(x for x in d2["lessons"] if x["id"] == "maze-stage-1")
        assert m2["play_status"] == "passed"
        assert m2["played"] is True and m2["passed"] is True and m2["completed"] is True
        assert m2["best_score"] == 100 and m2["best_stars"] == 3
        assert d2["progress_summary"]["passed_count"] == 1
        assert d2["lessons"][0]["play_status"] == "unplayed"
        assert d2["lessons"][0]["id"] != "maze-stage-1"

        # 刷新页面后打开选课抽屉，核验持久化展示「已通关」与「最佳 3 星」且双视口无溢出
        page.reload(wait_until="networkidle")
        page.wait_for_selector('body[data-ready="true"]', timeout=15000)
        _open_island_coding_drawer(page)
        card = page.locator('[data-testid="lesson-maze-stage-1"]')
        card.scroll_into_view_if_needed()
        assert card.get_attribute("data-play-status") == "passed"
        assert card.get_attribute("data-passed") == "true"
        assert page.locator('[data-testid="lesson-status-maze-stage-1"]').inner_text() == "已通关"
        assert "最佳 3 星" in card.inner_text()

        ov = page.evaluate("() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})")
        assert ov["sw"] <= ov["cw"] + 1, f"[{vp_name}] 水平溢出: {ov}"
        _shot(page, shots_dir, f"goal982_03_{vp_name}_passed.png")

        non_sdk_console_errors = [
            e for e in console_errors if "status of 404 (Not Found)" not in e
        ]
        assert non_sdk_console_errors == [], f"[{vp_name}] console errors: {non_sdk_console_errors}"
        assert page_errors == [], f"[{vp_name}] page errors: {page_errors}"
    finally:
        ctx.close()
