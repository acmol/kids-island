"""目标 #737 Playwright 1 Mbps 弱网首屏预算守卫与单课件按需懒加载 + 缓存命中 E2E 测试。"""
from __future__ import annotations

from urllib.parse import urlparse

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)


def _attach_network_recorder(page, throttle_1mbps: bool = True):
    cdp = page._kids_context.new_cdp_session(page)
    cdp.send("Network.enable")
    if throttle_1mbps:
        cdp.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": 60,
                "downloadThroughput": 125000,  # 1 Mbps
                "uploadThroughput": 125000,
            },
        )
    records: list[dict] = []
    by_id: dict[str, dict] = {}

    def on_req(params):
        rid = params["requestId"]
        url = params["request"]["url"]
        if url.startswith("data:"):
            path = url.split(",", 1)[0]
        else:
            p = urlparse(url)
            path = p.path + (f"?{p.query}" if p.query else "")
        rec = {
            "id": rid,
            "path": path,
            "method": params["request"]["method"],
            "type": params.get("type", "Other"),
            "status": None,
            "encoding": "",
            "cache_control": "",
            "from_disk_cache": False,
            "from_sw": False,
            "encoded_bytes": 0,
        }
        by_id[rid] = rec
        records.append(rec)

    def on_resp(params):
        rec = by_id.get(params["requestId"])
        if not rec:
            return
        resp = params["response"]
        hdrs = {k.lower(): v for k, v in (resp.get("headers") or {}).items()}
        rec["status"] = resp.get("status")
        rec["encoding"] = hdrs.get("content-encoding", "")
        rec["cache_control"] = hdrs.get("cache-control", "")
        rec["from_disk_cache"] = bool(resp.get("fromDiskCache"))
        rec["from_sw"] = bool(resp.get("fromServiceWorker"))
        rec["encoded_bytes"] = int(resp.get("encodedDataLength") or 0)

    def on_done(params):
        rec = by_id.get(params["requestId"])
        if not rec:
            return
        rec["encoded_bytes"] = max(rec["encoded_bytes"], int(params.get("encodedDataLength") or 0))

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_done)
    return records


def test_homepage_cold_boot_1mbps_budget_and_zero_course_assets(server, browser, shots_dir):
    """空缓存 + 1 Mbps 弱网首屏：严禁加载未进入课件素材，总传输字节低于预算阈值且字体快速就绪。"""
    page = open_page(browser, server, 1024, 768, "lazy_boot_owner")
    try:
        records = _attach_network_recorder(page, throttle_1mbps=True)
        goto_ready(page, server["base_url"])
        # 等待首页核心字体分片完成并静置 1.5s 核查无后台偷跑 prefetch
        for _ in range(40):
            if page.evaluate("document.fonts.check('16px KidsRound')"):
                break
            page.wait_for_timeout(150)
        page.wait_for_timeout(1500)

        assert_layout(page, 1024, 768, "弱网优化后首屏横屏")
        shot(page, shots_dir, "737-01-home-1mbps.png")

        boot_paths = [r["path"] for r in records]
        # 严禁在首屏请求任何具体课程课件素材、课程目录全量、玩法专用模块、整套大字体或大图标
        forbidden_prefixes = (
            "/templates/",
            "/courses/",
            "/media/",
            "/js/speak-voice-router.js",
            "/js/game-finish-bridge.js",
            "/fonts/ZCOOLKuaiLe-Regular.ttf",
            "/fonts/kids-ui.woff2",
            "/fonts/kids-cjk-",
            "/fonts/kids-courses",
            "/icons/icon-512.png",
            "/icons/icon-192.png",
        )
        leaked = [p for p in boot_paths if any(p.startswith(fp) for fp in forbidden_prefixes) or "/catalog" in p]
        assert leaked == [], f"首屏违规提前加载了非首屏/课件资源: {leaked}"

        # 核心字体分片已加载且体积可控
        assert any(p.startswith("/fonts/kids-shell.woff2") for p in boot_paths), f"未加载首页核心字体分片: {boot_paths}"

        # 首屏总传输字节预算守卫（改前 1837.5 KB，优化后必须 < 160 KB）
        total_wire_bytes = sum(r["encoded_bytes"] for r in records if not r["path"].startswith("data:"))
        assert total_wire_bytes < 160 * 1024, f"首屏传输超预算: {total_wire_bytes} B ({total_wire_bytes/1024:.1f} KB)"

        # 关键静态资源已开启 gzip 且入口打包产物带内容哈希与 immutable 长缓存（目标 #1012）
        app_js_reqs = [
            r for r in records
            if r["path"] == "/app.js" or (r["path"].startswith("/dist/app.") and r["path"].endswith(".js"))
        ]
        assert len(app_js_reqs) == 1, f"首屏入口 JS 应仅请求 1 次打包产物: {app_js_reqs}"
        assert app_js_reqs[0]["encoding"] == "gzip", f"入口 JS 未启用 gzip: {app_js_reqs}"
        if app_js_reqs[0]["path"].startswith("/dist/"):
            assert "immutable" in app_js_reqs[0]["cache_control"], f"哈希入口 JS 缺少 immutable 长缓存: {app_js_reqs[0]}"

        st = get_state(page)
        assert st["packId"] == "island"
        assert st["voiceRoute"]["active"] is False
        assert st["gameFinish"]["notifiedCount"] == 0
        assert st["lazyLoad"]["catalogLoaded"] is False
        assert st["lazyLoad"]["templateFetchCount"] == 0
        assert st["lazyLoad"]["loadedModules"] == []
    finally:
        close_page(page)


def test_on_demand_lesson_loading_and_reopen_cache_hit(server, browser, shots_dir):
    """点开选课才按需拉目录；进入单个课件才按需加载对应模板/媒体/模块；回切同一课件命中缓存零重下。"""
    page = open_page(browser, server, 1024, 768, "lazy_lesson_owner")
    try:
        records = _attach_network_recorder(page, throttle_1mbps=True)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(400)

        # 1. 打开选课抽屉 -> 按需拉取一次目录
        idx_before_drawer = len(records)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lesson-arith-add-01"]', timeout=10000)
        drawer_reqs = [r["path"] for r in records[idx_before_drawer:]]
        assert any("/api/courses/island/catalog" in p for p in drawer_reqs), f"打开选课未按需拉取目录: {drawer_reqs}"
        assert not any(p.startswith(("/templates/", "/courses/", "/media/")) for p in drawer_reqs), drawer_reqs
        shot(page, shots_dir, "737-02-drawer-lazy.png")

        # 2. 进入正式算术第 1 关（arith-add-01 -> count_bond.html）
        idx_before_l1 = len(records)
        page.click('[data-testid="lesson-arith-add-01"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=15000)
        active_frame(page, '[data-testid="count-bond"]', timeout_ms=15000)
        page.wait_for_timeout(300)
        l1_reqs = records[idx_before_l1:]
        l1_paths = [r["path"] for r in l1_reqs]
        assert any(p == "/templates/count_bond.html" for p in l1_paths), f"未按需加载 count_bond 模板: {l1_paths}"
        # 绝不预载其他未进入课件模板或媒体或语音路由模块
        for forbidden in (
            "/templates/block_maze.html",
            "/templates/speak_quest.html",
            "/courses/age-4-5/media/flower.mp4",
            "/courses/age-4-5/media/w04-hanzi-chart.svg",
            "/js/speak-voice-router.js",
            "/fonts/ZCOOLKuaiLe-Regular.ttf",
        ):
            assert forbidden not in l1_paths, f"进入 count_bond 时违规拉取无关课件素材: {forbidden}"
        shot(page, shots_dir, "737-03-lesson1-count.png")

        # 3. 切到图片关（w04-literacy-chart）-> 仅加载该关 SVG，不预载视频
        idx_before_l2 = len(records)
        open_lesson(page, "w04-literacy-chart", '[data-testid="stage-image"]')
        page.wait_for_timeout(300)
        l2_paths = [r["path"] for r in records[idx_before_l2:]]
        assert any(p == "/courses/age-4-5/media/w04-hanzi-chart.svg" for p in l2_paths), l2_paths
        assert not any("flower.mp4" in p or "flower.webm" in p for p in l2_paths), l2_paths

        # 4. 回切到 arith-add-01 -> 模板命中前端内存缓存，0 次 /templates/count_bond.html 网络请求
        idx_before_reopen = len(records)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.click('[data-testid="pack-tab-island"]')
        page.wait_for_selector('[data-testid="lesson-arith-add-01"]', timeout=10000)
        page.click('[data-testid="lesson-arith-add-01"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=15000)
        active_frame(page, '[data-testid="count-bond"]', timeout_ms=15000)
        reopen_paths = [r["path"] for r in records[idx_before_reopen:]]
        assert "/templates/count_bond.html" not in reopen_paths, f"回切已进入课件未命中缓存，重复下载模板: {reopen_paths}"
        st_reopen = get_state(page)
        assert st_reopen["lazyLoad"]["templateCacheHits"] >= 1, st_reopen["lazyLoad"]

        # 5. 进入 speak_quest（speak-word-01）-> 此时才按需加载 speak-voice-router.js 与 speak_quest.html
        idx_before_sq = len(records)
        open_lesson(page, "speak-word-01", '[data-testid="stage-iframe"]')
        page.wait_for_timeout(500)
        sq_paths = [r["path"] for r in records[idx_before_sq:]]
        assert "/templates/speak_quest.html" in sq_paths, sq_paths
        assert "/js/speak-voice-router.js" in sq_paths, f"进入 speak_quest 未按需加载 speak-voice-router.js: {sq_paths}"
        st_sq = get_state(page)
        assert "speak-voice-router" in st_sq["lazyLoad"]["loadedModules"], st_sq["lazyLoad"]
        shot(page, shots_dir, "737-04-speak-quest-lazy.png")
    finally:
        close_page(page)


def _open_lesson_slow(page, lesson_id: str, wait_selector: str, timeout_ms: int = 25000):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=timeout_ms)
    if page.locator(f'[data-testid="lesson-{lesson_id}"]').count() == 0:
        target_tab = "pack-tab-age-4-5" if lesson_id.startswith(("w0", "w1")) else "pack-tab-island"
        tab = page.locator(f'[data-testid="{target_tab}"]')
        if tab.count() > 0:
            tab.click()
    page.wait_for_selector(f'[data-testid="lesson-{lesson_id}"]', timeout=timeout_ms)
    page.click(f'[data-testid="lesson-{lesson_id}"]')
    page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=timeout_ms)
    page.wait_for_selector(wait_selector, timeout=timeout_ms)


def test_hanzi_magic_lazy_loading_no_full_ttf_and_cache_hit(server, browser, shots_dir):
    """回归守卫（#737/#702）：进入 hanzi_magic 课件绝不加载 1.5MB 全量 TTF，只按需加载 gzip 模板并回切命中缓存。"""
    page = open_page(browser, server, 1024, 768, "lazy_hanzi_owner")
    try:
        records = _attach_network_recorder(page, throttle_1mbps=True)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(400)

        # 1. 进入 hanzi-theater-nature（hanzi_magic 模板）
        idx_before = len(records)
        _open_lesson_slow(page, "hanzi-theater-nature", 'iframe[data-testid="stage-iframe"]', timeout_ms=25000)
        fr = active_frame(page, '[data-testid="theater-learn"]', timeout_ms=15000)
        fr.locator('[data-testid="magic-canvas"]').wait_for(timeout=10000)
        page.wait_for_timeout(500)
        hz_reqs = records[idx_before:]
        hz_paths = [r["path"] for r in hz_reqs]
        tpl_reqs = [r for r in hz_reqs if r["path"] == "/templates/hanzi_magic.html"]
        assert len(tpl_reqs) == 1, f"未按需加载 hanzi_magic.html: {hz_paths}"
        assert tpl_reqs[0]["encoding"] == "gzip", f"hanzi_magic.html 未启用 gzip: {tpl_reqs[0]}"
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in hz_paths, f"hanzi_magic 违规请求全量 1.5MB TTF: {hz_paths}"
        shot(page, shots_dir, "737-05-hanzi-magic-lazy.png")

        # 2. 切走再回切 hanzi-theater-nature -> 命中模板内存缓存，0 次模板网络请求
        _open_lesson_slow(page, "w04-literacy-chart", '[data-testid="stage-image"]', timeout_ms=20000)
        idx_reopen = len(records)
        _open_lesson_slow(page, "hanzi-theater-nature", 'iframe[data-testid="stage-iframe"]', timeout_ms=20000)
        active_frame(page, '[data-testid="theater-learn"]', timeout_ms=15000)
        reopen_paths = [r["path"] for r in records[idx_reopen:]]
        assert "/templates/hanzi_magic.html" not in reopen_paths, f"回切 hanzi_magic 未命中缓存: {reopen_paths}"
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in reopen_paths, f"回切 hanzi_magic 违规请求全量 TTF: {reopen_paths}"

        # 3. 直接访问 /templates/hanzi_magic.html 同样严禁请求 1.5MB 全量 TTF，仅使用 kids-shell.woff2
        idx_direct = len(records)
        page.goto(f"{server['base_url']}/templates/hanzi_magic.html", wait_until="domcontentloaded", timeout=20000)
        page.wait_for_selector('[data-testid="theater-learn"]', timeout=15000)
        for _ in range(30):
            if page.evaluate("document.fonts.check('16px KidsRound')"):
                break
            page.wait_for_timeout(150)
        page.wait_for_timeout(400)
        direct_paths = [r["path"] for r in records[idx_direct:]]
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in direct_paths, f"直访 hanzi_magic.html 违规请求全量 TTF: {direct_paths}"
        assert any(p == "/fonts/kids-shell.woff2" for p in direct_paths), f"直访 hanzi_magic.html 未使用 kids-shell.woff2: {direct_paths}"
    finally:
        close_page(page)
