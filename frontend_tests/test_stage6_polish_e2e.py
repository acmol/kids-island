"""目标 #623 阶段 6 Playwright 无头浏览器全链路 E2E：
- iPad 横屏 (1024×768) / iPad 竖屏 (820×1180) / 桌面 (1280×800) 热区 ≥48px、零溢出、防误触
- 1 Mbps 弱网首屏按需懒加载审计（首屏 0 课件请求，进课才拉取对应素材）
- 升级版科普图解 SVG & 两部原创儿歌/火箭短片真播、视频避让与四路音频混音平衡
- 家长统计看板五大深化模块闭环（周度趋势、64字热力图、错题一键复练、周日无屏幕亲子卡打卡、家长叮嘱直达 AI 导演）
- 双浏览器上下文多设备登录态/星星/换装同步
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _shot(page, shots_dir: Path, name: str) -> Path:
    shots_dir.mkdir(parents=True, exist_ok=True)
    out = shots_dir / name
    page.screenshot(path=str(out), full_page=False)
    return out


def _unlock_parent(page) -> None:
    page.click('[data-testid="open-parent"]')
    page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])')
    page.wait_for_function(
        "() => (document.querySelector('[data-testid=\"parent-question\"]')?.textContent || '').includes('×')"
    )
    q = page.locator('[data-testid="parent-question"]').inner_text()
    a, b = [int(x.strip()) for x in q.split("=")[0].split("×")]
    page.fill('[data-testid="parent-answer"]', str(a * b))
    page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])')
    page.wait_for_selector('[data-testid="parent-tabs"]')
    # 等待弹窗 popIn(scale .92->1, 240ms) 入场动画完全结束，避免在缩放中间帧测量 48px 热区产生子像素抖动
    page.wait_for_function(
        "() => { const s = document.querySelector('#parent-layer .sheet'); return !s || !s.getAnimations || s.getAnimations().every(a => a.playState !== 'running'); }",
        timeout=5000,
    )


def _assert_all_buttons_touch_friendly(page, context_label: str) -> None:
    small = page.evaluate("""() => {
        const out = [];
        for (const el of document.querySelectorAll('button, [role=button]')) {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) continue;
            if (r.width < 48 || r.height < 48) {
                out.push({
                    cls: el.className,
                    testid: el.getAttribute('data-testid'),
                    w: Math.round(r.width),
                    h: Math.round(r.height),
                    text: (el.textContent || '').trim().slice(0, 16)
                });
            }
        }
        return out;
    }""")
    assert small == [], f"[{context_label}] 存在小于 48px 的可点击热区: {small}"


def test_ipad_desktop_touch_targets_weak_network_and_media_polish(browser, server, shots_dir):
    server_url = server["base_url"]
    if server.get("external"):
        pytest.skip("仅本地服务执行完整弱网与热区扫描；线上实测见 test_stage6_live")
    # 1. iPad 横屏 + 1Mbps 弱网按需懒加载验证（独立属主隔离，避免与同 session 其他测试共享档案）
    ctx_land = browser.new_context(
        viewport={"width": 1024, "height": 768},
        has_touch=True,
        device_scale_factor=2,
        extra_http_headers={"X-Supai-User": "stage6-media-owner"},
    )
    page = ctx_land.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    cdp = ctx_land.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", {
        "offline": False,
        "latency": 60,
        "downloadThroughput": 128 * 1024,  # 1 Mbps
        "uploadThroughput": 64 * 1024,
    })

    reqs: list[tuple[str, int, str]] = []
    page.on("response", lambda r: reqs.append((r.url.replace(server_url, ""), r.status, r.headers.get("cache-control", ""))))

    page.goto(server_url, wait_until="networkidle")
    page.wait_for_selector('body[data-ready="true"]', timeout=20000)

    # 断言首屏严禁加载任何课程媒体或模板课件
    initial_course_media = [u for u, _, _ in reqs if u.startswith("/courses/") or u.startswith("/templates/")]
    assert initial_course_media == [], f"首屏不应预加载课程素材: {initial_course_media}"

    # 断言无溢出 & 首页热区 ≥48px
    ov = page.evaluate("() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight})")
    assert ov["sw"] <= ov["cw"] and ov["sh"] <= ov["ch"], f"iPad 横屏溢出: {ov}"
    _assert_all_buttons_touch_friendly(page, "ipad_landscape_home")
    _shot(page, shots_dir, "01_ipad_landscape_home.png")

    # 取消弱网限速以加速后续媒体与交互验证
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})

    # 打开选课抽屉并切换到 12 周课程包，断言全部筛选按钮 ≥48px
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
    page.click('[data-testid="pack-tab-age-4-5"]')
    page.wait_for_selector('[data-testid="lesson-w01-science-lab"]')
    _assert_all_buttons_touch_friendly(page, "ipad_landscape_lessons")

    # 2. 按需打开新版动手科普实验（刷牙大作战）
    before_n = len(reqs)
    page.click('[data-testid="lesson-w01-science-lab"]')
    page.wait_for_selector('[data-testid="stage-iframe"]')
    new_reqs = reqs[before_n:]
    lab_reqs = [(u, st, cc) for u, st, cc in new_reqs if "science_lab.html" in u]
    assert lab_reqs and lab_reqs[0][1] == 200, f"动手科普实验未按需加载: {new_reqs}"
    _shot(page, shots_dir, "02_ipad_science_lab_brush_teeth.png")

    # 3. 按需打开原创《习惯儿歌：巴氏刷牙歌》短片，验证非 auto 预加载、仅按需加载当前视频、真播、旁白静音与四路混音降音
    before_vid_n = len(reqs)
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lesson-w01-science-video"]')
    page.click('[data-testid="lesson-w01-science-video"]')
    page.wait_for_selector('[data-testid="stage-video"]')
    assert page.locator('[data-testid="stage-video"]').get_attribute("data-preload") in {"none", "metadata"}
    page.wait_for_function("() => { const v = document.querySelector('[data-testid=\"stage-video\"]'); return v && v.readyState >= 2 && v.videoWidth > 0; }", timeout=15000)
    if page.evaluate("() => document.querySelector('[data-testid=\"stage-video\"]').paused"):
        page.click('[data-testid="video-bigplay"]')
    page.wait_for_function("() => { const v = document.querySelector('[data-testid=\"stage-video\"]'); return v && !v.paused; }", timeout=15000)
    vid_reqs = [u for u, _, _ in reqs[before_vid_n:] if u.endswith((".mp4", ".webm"))]
    assert any("brush-teeth-song" in u for u in vid_reqs), f"未按需加载刷牙短片: {vid_reqs}"
    assert not any("rocket-launch" in u or "flower" in u for u in vid_reqs), f"不应加载未进入的其他视频: {vid_reqs}"
    st_playing = page.evaluate("() => window.__kidsIsland.getState()")
    assert st_playing["stage"]["videoPlaying"] is True
    assert st_playing["subtitle"]["videoPlaying"] is True
    assert st_playing["sfxMix"]["mixGain"] <= 0.35, f"视频播放期音效未自动降音: {st_playing['sfxMix']}"
    _shot(page, shots_dir, "03_ipad_video_brush_teeth_playing.png")

    # 切离视频到火箭升空科普短片，验证切换平滑真播
    page.click('[data-testid="open-lessons"]')
    page.click('[data-testid="filter-week-12"]')
    page.wait_for_selector('[data-testid="lesson-w12-science-video"]')
    page.click('[data-testid="lesson-w12-science-video"]')
    page.wait_for_selector('[data-testid="stage-video"]')
    page.wait_for_function("() => { const v = document.querySelector('[data-testid=\"stage-video\"]'); return v && v.readyState >= 2 && v.videoWidth > 0; }", timeout=15000)
    if page.evaluate("() => document.querySelector('[data-testid=\"stage-video\"]').paused"):
        page.click('[data-testid="video-bigplay"]')
    page.wait_for_function("() => { const v = document.querySelector('[data-testid=\"stage-video\"]'); return v && !v.paused; }", timeout=15000)
    _shot(page, shots_dir, "04_ipad_video_rocket_launch.png")

    # 切离视频回到动手科普实验，验证视频完全释放且混音恢复 1.0
    page.click('[data-testid="open-lessons"]')
    page.click('[data-testid="lesson-w12-science-lab"]')
    page.wait_for_selector('[data-testid="stage-iframe"]')
    st_after_vid = page.evaluate("() => window.__kidsIsland.getState()")
    assert st_after_vid["stage"]["videoPlaying"] is False
    assert st_after_vid["subtitle"]["videoPlaying"] is False
    assert st_after_vid["sfxMix"]["duckReasons"]["video"] is False

    # 通过 5 次毫秒级连续触发顶栏换装按钮验证防误触节流不崩溃、不叠层
    page.evaluate("""() => {
        const btn = document.querySelector('[data-testid="star-jar"]');
        for (let i = 0; i < 5; i++) btn.click();
    }""")
    page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])')
    page.click('[data-testid="close-dress"]')
    assert errors == [], f"前端存在未捕获错误: {errors}"
    ctx_land.close()

    # 4. iPad 竖屏 (820×1180) 与桌面端 (1280×800) 视口零溢出与热区核验
    for name, vp, touch in [
        ("ipad_portrait", {"width": 820, "height": 1180}, True),
        ("desktop", {"width": 1280, "height": 800}, False),
    ]:
        ctx = browser.new_context(
            viewport=vp,
            has_touch=touch,
            device_scale_factor=2 if touch else 1,
            extra_http_headers={"X-Supai-User": f"stage6-vp-{name}"},
        )
        p2 = ctx.new_page()
        p2.goto(server_url, wait_until="networkidle")
        p2.wait_for_selector('body[data-ready="true"]', timeout=20000)
        ov2 = p2.evaluate("() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight})")
        assert ov2["sw"] <= ov2["cw"] and ov2["sh"] <= ov2["ch"], f"{name} 溢出: {ov2}"
        _assert_all_buttons_touch_friendly(p2, f"{name}_home")
        if name == "ipad_portrait":
            _shot(p2, shots_dir, "05_ipad_portrait_home.png")
        ctx.close()


def test_parent_dashboard_deepening_and_multi_device_sync(browser, server, shots_dir):
    server_url = server["base_url"]
    if server.get("external"):
        pytest.skip("仅本地隔离数据库执行写数据家长看板全闭环")
    # 设备 A（iPad 横屏）与设备 B（桌面端）同属主并发会话（使用独立隔离属主，不受其他测试每日配额/数据干扰）
    sync_owner = {"X-Supai-User": "stage6-sync-owner"}
    ctx_a = browser.new_context(viewport={"width": 1024, "height": 768}, has_touch=True, device_scale_factor=2, extra_http_headers=sync_owner)
    ctx_b = browser.new_context(viewport={"width": 1280, "height": 800}, has_touch=False, device_scale_factor=1, extra_http_headers=sync_owner)
    page_a = ctx_a.new_page()
    page_b = ctx_b.new_page()

    page_a.goto(server_url, wait_until="networkidle")
    page_a.wait_for_selector('body[data-ready="true"]', timeout=20000)
    pid = page_a.evaluate("() => window.__kidsIsland.getState().profileId")

    page_b.goto(server_url, wait_until="networkidle")
    page_b.wait_for_selector('body[data-ready="true"]', timeout=20000)

    # 通过真实后端接口写入 2 条游玩记录：1) w01 识字课 3 星（点亮 6 字） 2) w01 数数课带 1 条错题 + 上报 90 秒游玩时长
    page_a.evaluate(f"""async () => {{
        await fetch('/api/profiles/{pid}/playtime', {{
            method: 'POST', headers: {{'Content-Type': 'application/json'}},
            body: JSON.stringify({{seconds: 90, client_id: 'ipad-a'}})
        }});
        await fetch('/api/profiles/{pid}/lesson-result', {{
            method: 'POST', headers: {{'Content-Type': 'application/json'}},
            body: JSON.stringify({{
                lesson_id: 'w01-literacy-flash', pack_id: 'age-4-5', domain: 'literacy',
                score: 100, attempts: 4, wrong_count: 0, hints_used: 0, duration_sec: 45
            }})
        }});
        await fetch('/api/profiles/{pid}/lesson-result', {{
            method: 'POST', headers: {{'Content-Type': 'application/json'}},
            body: JSON.stringify({{
                lesson_id: 'w01-math-count', pack_id: 'age-4-5', domain: 'math',
                score: 60, attempts: 4, wrong_count: 2, hints_used: 1, duration_sec: 55,
                wrong_details: [{{selected: 3, expected: 4}}]
            }})
        }});
    }}""")

    # 设备 A 刷新档案并给波波戴上太空盔（3 星解锁），验证设备 B 同步一致
    page_a.evaluate("() => window.__kidsIsland.syncNow()")
    page_a.wait_for_function("() => (window.__kidsIsland.getState().stars || 0) >= 4")
    page_a.click('[data-testid="star-jar"]')
    page_a.wait_for_selector('[data-testid="outfit-space_helmet"]:not([disabled])')
    page_a.click('[data-testid="outfit-space_helmet"]')
    page_a.click('[data-testid="close-dress"]')

    # 设备 B 执行前台同步（模拟切回前台），断言星星数与波波配饰与设备 A 100% 一致
    page_b.evaluate("() => window.__kidsIsland.syncNow()")
    page_b.wait_for_function("() => window.__kidsIsland.getState().selectedOutfit === 'space_helmet'")
    st_a = page_a.evaluate("() => window.__kidsIsland.getState()")
    st_b = page_b.evaluate("() => window.__kidsIsland.getState()")
    assert st_b["stars"] == st_a["stars"] and st_b["stars"] >= 4
    assert st_b["selectedOutfit"] == "space_helmet"

    # 在设备 A 解锁家长看板，逐项验证五大深化模块与数据库 100% 一致
    _unlock_parent(page_a)
    _assert_all_buttons_touch_friendly(page_a, "parent_dashboard")
    assert page_a.locator('[data-testid="kpi-stars"] b').inner_text() == str(st_a["stars"])
    assert page_a.locator('[data-testid="kpi-hanzi"] b').inner_text() == "6"
    assert page_a.locator('[data-testid="kpi-wrong"] b').inner_text() == "1"

    # 1) 周度趋势图 SVG + 切换最近 7 天
    assert page_a.locator('[data-testid="weekly-trend-svg"]').is_visible()
    assert "本周闯关" in page_a.locator('[data-testid="weekly-trend-summary"]').inner_text()
    _shot(page_a, shots_dir, "06_parent_dashboard_trend_heatmap.png")
    page_a.click('[data-testid="trend-tab-daily"]')
    assert page_a.locator('[data-testid="daily-chart"]').is_visible()
    page_a.click('[data-testid="trend-tab-weekly"]')

    # 2) 64 字热力图完整 64 格 + 已点亮「日」字为 level=3 + 点击弹出详情（「错题复习」Tab）
    page_a.click('[data-testid="parent-tab-review"]')
    page_a.wait_for_selector('[data-testid="hanzi-heatmap-grid"]:visible', timeout=5000)
    assert page_a.locator('[data-testid="hanzi-heatmap-grid"] .hanzi-cell').count() == 64
    assert page_a.locator('[data-testid="hanzi-cell-日"]').get_attribute("data-level") == "3"
    assert page_a.locator('[data-testid="hanzi-cell-鸟"]').get_attribute("data-level") == "0"
    page_a.click('[data-testid="hanzi-cell-日"]')
    assert "熟练掌握" in page_a.locator('[data-testid="hanzi-detail"]').inner_text()
    page_a.locator('[data-testid="hanzi-heatmap-card"]').scroll_into_view_if_needed()
    _shot(page_a, shots_dir, "06b_parent_dashboard_hanzi_heatmap.png")

    # 3) 每周日无屏幕亲子实操卡打卡并刷新持久化（「成长与课程」Tab）
    page_a.click('[data-testid="parent-tab-growth"]')
    page_a.wait_for_selector('[data-testid="sunday-toggle-btn"]:visible', timeout=5000)
    page_a.locator('[data-testid="sunday-toggle-btn"]').scroll_into_view_if_needed()
    page_a.click('[data-testid="sunday-toggle-btn"]')
    page_a.wait_for_function("() => document.querySelector('[data-testid=\"sunday-progress\"]')?.textContent?.includes('1/12')")
    _shot(page_a, shots_dir, "07_parent_dashboard_wrong_sunday_note.png")

    # 4) 家长叮嘱同步波波 + 即时轻声转达验证（「护眼与设置」Tab）
    page_a.click('[data-testid="parent-tab-settings"]')
    page_a.wait_for_selector('[data-testid="parent-note"]:visible', timeout=5000)
    note_text = "今天表现真棒，玩完一起去公园散步"
    page_a.fill('[data-testid="parent-note"]', note_text)
    page_a.click('[data-testid="parent-save"]')
    page_a.wait_for_function("() => (document.querySelector('[data-testid=\"director-sync-status\"]')?.textContent || '').includes('已直达波波')")
    page_a.click('[data-testid="deliver-note-btn"]')
    page_a.wait_for_function(f"() => (document.querySelector('[data-testid=\"subtitle-text\"]')?.textContent || '').includes('{note_text[:10]}')", timeout=10000)

    # 5) 错题一键复练入口（「错题复习」Tab）：点击后关闭家长看板并直接跳回 w01-math-count 关卡
    page_a.click('[data-testid="parent-tab-review"]')
    page_a.wait_for_selector('[data-testid="retry-weak-w01-math-count"]:visible', timeout=5000)
    page_a.locator('[data-testid="retry-weak-w01-math-count"]').scroll_into_view_if_needed()
    page_a.click('[data-testid="retry-weak-w01-math-count"]')
    page_a.wait_for_selector('[data-testid="parent-layer"]', state="hidden")
    page_a.wait_for_selector('[data-testid="stage-iframe"]')
    cur_les = page_a.evaluate("() => window.__kidsIsland.getState().currentLesson")
    assert cur_les and cur_les["id"] == "w01-math-count", f"一键复练未跳回目标关卡: {cur_les}"
    _shot(page_a, shots_dir, "08_retry_lesson_launched.png")

    ctx_a.close()
    ctx_b.close()
