"""目标 #986 Playwright 端到端回归测试：
1. 当日满额（1850/1800s）冷启动不弹休眠、无 sleepy 闪屏、无误播、可直接选课游玩 + 多视口截图（iPad 横/竖屏 + 桌面）
2. 活跃游玩触发温和护眼提醒 + 无 20 秒硬锁死 + 一键「继续玩一会儿 (+15分钟)」落库续时 + 「返回首页」出口
3. 页面不可见 / 长时间无交互挂机 / 多标签页并发不虚增护眼时长
4. 家长看板护眼开关（关闭后不弹窗）与今日一键续时 (+15 分钟) 闭环 + 截图
"""
from __future__ import annotations

import re
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from conftest import (
    REPO_ROOT,
    api_fetch,
    assert_layout,
    close_page,
    get_parent_token_via_api,
    get_state,
    goto_ready,
    open_page,
    shot,
)


@pytest.fixture(scope="module")
def director_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-986-"))
    settings = Settings(
        db_path=tmp / "kids986.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-986-secret",
        allow_local_owner=True,
        ai_provider="director",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "director uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _install_flash_observer(page):
    """在首字节脚本执行前安装 MutationObserver，严抓冷启动期间任何一瞬间的 sleepy 闪屏或 rest-layer 闪烁。"""
    page.add_init_script("""
      window.__sleepyFlashLog = [];
      const check = () => {
        const rest = document.getElementById('rest-layer');
        if (rest && !rest.hidden) {
          window.__sleepyFlashLog.push({ type: 'rest_visible', t: performance.now() });
        }
        const comp = document.querySelector('[data-testid="companion-stage"]');
        if (comp && comp.dataset && comp.dataset.scene === 'sleepy') {
          window.__sleepyFlashLog.push({ type: 'stage_sleepy', t: performance.now() });
        }
      };
      const startObs = () => {
        check();
        const obs = new MutationObserver(check);
        obs.observe(document.documentElement, { attributes: true, childList: true, subtree: true });
      };
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', startObs, { once: true });
      } else {
        startObs();
      }
    """)


def test_cold_start_when_daily_limit_already_reached_no_sleepy_and_playable(director_server, browser, shots_dir):
    """AC-1：严格复现 1850/1800s 满额现场后冷启动，0 闪屏、0 拦门、0 误播，多视口可正常选课游玩。"""
    owner = "e2e-986-coldstart"
    setup_page = open_page(browser, director_server, 1024, 768, owner)
    try:
        goto_ready(setup_page, director_server["base_url"])
        pid = get_state(setup_page)["profileId"]
        ptok = get_parent_token_via_api(setup_page)
        assert api_fetch(
            setup_page,
            "PATCH",
            f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok)}",
            {"daily_limit_minutes": 30},
        )["status"] == 200
        # 复现 2026-12-28 23:14 现场：累计 950s + 900s = 1850s，触发后端 eyecare.reached
        for sec in (300, 300, 300, 50, 300, 300, 300):
            r = api_fetch(setup_page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": sec})
            assert r["status"] == 200
        pt = api_fetch(setup_page, "GET", f"/api/profiles/{pid}/playtime")["data"]
        assert pt["used_seconds"] == 1850 and pt["limit_seconds"] == 1800 and pt["reached"] is True
    finally:
        close_page(setup_page)

    # 全新冷启动页面（模拟隔一段时间重新打开启蒙岛）
    for label, w, h in (("ipad-landscape", 1024, 768), ("ipad-portrait", 768, 1024), ("desktop", 1280, 800)):
        page = open_page(browser, director_server, w, h, owner)
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        _install_flash_observer(page)
        try:
            goto_ready(page, director_server["base_url"])
            page.wait_for_timeout(700)
            st = get_state(page)
            flash_log = page.evaluate("() => window.__sleepyFlashLog || []")
            assert flash_log == [], f"{label} 冷启动出现 sleepy/rest 闪屏: {flash_log}"
            assert st["restOpen"] is False
            assert page.locator('[data-testid="rest-screen"]').is_hidden()
            assert st["stage"]["kind"] == "companion" and st["stage"]["scene"] != "sleepy"
            assert st["subtitle"]["mood"] != "sleepy"
            assert "明天再" not in (st["subtitle"].get("text") or "")
            assert st["playtime"]["reached"] is True and st["playtime"]["used_seconds"] >= 1850
            assert_layout(page, w, h, f"满额冷启动-{label}")
            shot(page, shots_dir, f"986-coldstart-{label}.png")

            # 在桌面端最后一轮额外验证：等待一个心跳周期（6.2s）仍不突然弹窗，且可直接选课进入游戏
            if label == "desktop":
                page.wait_for_timeout(6200)
                st_after_hb = get_state(page)
                assert st_after_hb["restOpen"] is False, "满额冷启动后首次心跳不应突然弹出休眠遮罩"
                page.click('[data-testid="open-lessons"]')
                page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=6000)
                page.click('[data-testid="lesson-island-count"]')
                page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
                assert get_state(page)["stage"]["kind"] == "template"
            assert not page_errors, page_errors
        finally:
            close_page(page)


def test_active_eyecare_gentle_reminder_and_instant_continue_or_home(director_server, browser, shots_dir):
    """AC-2：活跃游玩越过上限弹出温和护眼提醒，无 20 秒硬锁死，点击续时立即恢复游玩并落库，返回首页同样畅通。"""
    owner = "e2e-986-gentle"
    page = open_page(browser, director_server, 1024, 768, owner)
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, director_server["base_url"])
        pid = get_state(page)["profileId"]
        ptok = get_parent_token_via_api(page)
        assert api_fetch(
            page,
            "PATCH",
            f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok)}",
            {"daily_limit_minutes": 1},
        )["status"] == 200

        # 进入一门课程游玩，模拟活跃游玩中越过 1 分钟上限
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=6000)
        page.click('[data-testid="lesson-island-count"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)

        # 服务端越过上限，游玩中绝不弹全屏遮挡（目标 #1010 严禁局中切走/遮挡），仅轻提示并记 pendingEyecareReminder
        r = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 65})
        assert r["status"] == 200 and r["data"]["just_reached"] is True
        page.wait_for_function("() => window.__kidsIsland.getState().pendingEyecareReminder === true", timeout=8000)
        assert get_state(page)["restOpen"] is False
        assert get_state(page)["stage"]["kind"] == "template"

        # 玩家主动返回首页后，才温和展示护眼休息提醒（且不强锁，双按钮立即可点）
        page.click('[data-testid="btn-home"]')
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=10000)
        page.wait_for_timeout(300)

        # 断言：倒计时正常走动，且双按钮立即可点（无 20 秒硬锁死）
        cd1 = page.locator('[data-testid="rest-countdown"]').inner_text()
        assert re.search(r"休息倒计时 \d+ 秒", cd1), cd1
        assert page.locator('[data-testid="rest-continue"]').is_disabled() is False
        assert page.locator('[data-testid="rest-go-home"]').is_visible()
        assert_layout(page, 1024, 768, "横屏温和护眼弹窗")
        shot(page, shots_dir, "986-gentle-rest-landscape.png")

        # 同步检查竖屏温和护眼弹窗布局无溢出
        page.set_viewport_size({"width": 768, "height": 1024})
        page.wait_for_timeout(250)
        assert_layout(page, 768, 1024, "竖屏温和护眼弹窗")
        shot(page, shots_dir, "986-gentle-rest-portrait.png")
        page.set_viewport_size({"width": 1024, "height": 768})
        page.wait_for_timeout(150)

        # 点击「继续玩一会儿 (+15分钟)」：立即关闭弹窗，后端续时落库
        page.click('[data-testid="rest-continue"]')
        page.wait_for_selector('[data-testid="rest-screen"]', state="hidden", timeout=5000)
        page.wait_for_function("() => window.__kidsIsland.getState().playtime.reached === false", timeout=5000)
        st_after = get_state(page)
        assert st_after["restOpen"] is False
        assert st_after["playtime"]["reached"] is False
        assert st_after["playtime"]["remaining_seconds"] >= 890

        # 验证返回首页按钮出口：首页下再次越过新上限弹出提醒 -> 点「返回首页」回到正常首页
        page.evaluate("""() => {
          window.__kidsIsland.setPlaytimeTestConfig({ continuousRemindSec: 1 });
        }""")
        rem = st_after["playtime"]["remaining_seconds"]
        left = rem + 10
        while left > 0:
            chunk = min(300, left)
            api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": chunk})
            left -= chunk
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=10000)
        page.click('[data-testid="rest-go-home"]')
        page.wait_for_selector('[data-testid="rest-screen"]', state="hidden", timeout=5000)
        st_home = get_state(page)
        assert st_home["restOpen"] is False
        assert st_home["stage"]["kind"] == "companion" and st_home["stage"]["scene"] == "island"
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_background_idle_and_multi_tab_do_not_inflate_playtime(director_server, browser):
    """AC-3：无交互挂机暂停计时、页面不可见不累加、双 Tab 互斥租约不翻倍虚增。"""
    owner = "e2e-986-accuracy"
    ctx = browser.new_context(
        viewport={"width": 1024, "height": 768},
        extra_http_headers={"X-Supai-User": owner},
    )
    page_a = ctx.new_page()
    page_b = None
    try:
        goto_ready(page_a, director_server["base_url"])
        pid = get_state(page_a)["profileId"]

        # 1) 空闲挂机暂停计时：将空闲阈值设为 1000ms，把最近活跃时间回拨 5 秒，等待 6 秒确认 used_seconds 不涨
        page_a.evaluate("() => window.__kidsIsland.setPlaytimeTestConfig({ idleTimeoutMs: 1000, lastActiveAt: Date.now() - 5000 })")
        page_a.wait_for_timeout(1400)
        st_idle = get_state(page_a)
        assert st_idle["playtimeTracker"]["idlePaused"] is True
        used_before_idle = api_fetch(page_a, "GET", f"/api/profiles/{pid}/playtime")["data"]["used_seconds"]
        page_a.wait_for_timeout(5600)
        used_after_idle = api_fetch(page_a, "GET", f"/api/profiles/{pid}/playtime")["data"]["used_seconds"]
        assert used_after_idle == used_before_idle, f"挂机状态不应虚增时长: {used_before_idle} -> {used_after_idle}"

        # 2) 页面不可见暂停计时：模拟 visibilityState='hidden' 并触发 pointerdown 恢复活跃后验证 hidden 仍不累加
        page_a.evaluate("""() => {
          window.__kidsIsland.setPlaytimeTestConfig({ idleTimeoutMs: 60000, lastActiveAt: Date.now() });
          Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        used_before_hidden = api_fetch(page_a, "GET", f"/api/profiles/{pid}/playtime")["data"]["used_seconds"]
        page_a.wait_for_timeout(5600)
        used_after_hidden = api_fetch(page_a, "GET", f"/api/profiles/{pid}/playtime")["data"]["used_seconds"]
        assert used_after_hidden == used_before_hidden, f"后台不可见不应虚增时长: {used_before_hidden} -> {used_after_hidden}"

        # 恢复可见
        page_a.evaluate("""() => {
          Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
          document.dispatchEvent(new Event('visibilitychange'));
        }""")

        # 3) 双 Tab 同时打开同一档案：严格互斥租约（只有一个 Tab 持锁），6.5 秒内最多只累加约 1 份心跳（<=10s）
        page_b = ctx.new_page()
        goto_ready(page_b, director_server["base_url"])
        used_before_tabs = api_fetch(page_a, "GET", f"/api/profiles/{pid}/playtime")["data"]["used_seconds"]
        page_a.wait_for_timeout(6500)
        owner_a = get_state(page_a)["playtimeTracker"]["leaseOwner"]
        owner_b = get_state(page_b)["playtimeTracker"]["leaseOwner"]
        assert not (owner_a and owner_b), f"双 Tab 不可同时持有计时租约: A={owner_a}, B={owner_b}"
        assert owner_a or owner_b, "至少应有一个前台活跃 Tab 持有计时租约"
        used_after_tabs = api_fetch(page_a, "GET", f"/api/profiles/{pid}/playtime")["data"]["used_seconds"]
        delta = used_after_tabs - used_before_tabs
        assert 5 <= delta <= 10, f"双 Tab 6.5s 仅应按单 Tab 累加 5~10s，实测 delta={delta}"
    finally:
        if page_b:
            page_b.close()
        page_a.close()
        ctx.close()


def test_parent_dashboard_eyecare_toggle_and_quick_extend(director_server, browser, shots_dir):
    """AC-4：家长看板支持一键今日续时 (+15 分钟) 与关闭/开启护眼提醒，关闭后不弹窗。"""
    owner = "e2e-986-parent"
    page = open_page(browser, director_server, 1024, 768, owner)
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, director_server["base_url"])
        pid = get_state(page)["profileId"]

        # 打开家长看板并完成真实算术锁
        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])', timeout=6000)
        page.wait_for_function("document.querySelector('[data-testid=parent-question]').textContent.includes('×')", timeout=4000)
        q_text = page.locator('[data-testid="parent-question"]').inner_text()
        m = re.search(r"(\d+)\s*[×x*]\s*(\d+)", q_text)
        assert m, f"无法解析家长算术题: {q_text}"
        ans = int(m.group(1)) * int(m.group(2))
        page.fill('[data-testid="parent-answer"]', str(ans))
        page.click('[data-testid="keypad-ok"]')
        page.wait_for_selector('[data-testid="parent-tab-settings"]', timeout=8000)
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-eyecare-toggle"]:visible', timeout=8000)

        # 滚到护眼小约定区域截图
        page.locator('[data-testid="parent-settings-card"]').scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shot(page, shots_dir, "986-parent-eyecare-controls.png")

        # 1) 点击今日续时 +15 分钟
        limit_before = api_fetch(page, "GET", f"/api/profiles/{pid}/playtime")["data"]["limit_seconds"]
        page.click('[data-testid="parent-extend-15"]')
        page.wait_for_function(
            "(prev) => window.__kidsIsland.getState().playtime.limit_seconds >= prev + 900",
            arg=limit_before,
            timeout=6000,
        )
        limit_after = api_fetch(page, "GET", f"/api/profiles/{pid}/playtime")["data"]["limit_seconds"]
        assert limit_after == limit_before + 900

        # 2) 将上限设为 1 分钟并关闭护眼提醒，保存约定
        page.fill('[data-testid="parent-limit"]', "1")
        page.uncheck('[data-testid="parent-eyecare-toggle"]')
        page.click('[data-testid="parent-save"]')
        page.wait_for_function("() => window.__kidsIsland.getState().playtimeTracker.eyecareEnabled === false", timeout=6000)
        page.click('[data-testid="close-parent"]')

        # 上报超额时长，验证关闭护眼后绝不弹出 rest-screen
        r = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 180})
        assert r["status"] == 200 and r["data"]["reached"] is False
        page.wait_for_timeout(1200)
        assert get_state(page)["restOpen"] is False
        assert not page_errors, page_errors
    finally:
        close_page(page)
