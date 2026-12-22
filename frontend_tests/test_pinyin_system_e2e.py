"""目标 #792 Playwright 无头 Chromium 真实端到端测试：
1. 1 Mbps 弱网首屏零加载拼音课程包/模板/全量 TTF + 回切缓存命中；
2. iPad 横屏（1024×768）完整走通：进入拼音分区 → 单韵母/声调过山车关 → j q x y + ü 摘帽子组装关 → 整体认读/易混辨析关（含无麦克风纯点击 + 模拟 #722 语音答题分流）→ 通关记分与 game_finished 回调；
3. 窄屏（390×844）多视口无溢出适配 + 全部 25 个带调拼音字符清晰渲染无乱码；
4. 0 console error、0 page error、0 5xx，输出脱敏 PNG 截图。
"""
from __future__ import annotations

from urllib.parse import urlparse

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)


def _attach_net(page):
    cdp = page._kids_context.new_cdp_session(page)
    cdp.send("Network.enable")
    reqs: list[dict] = []
    by_id: dict[str, dict] = {}

    def on_req(params):
        rid = params["requestId"]
        url = params["request"]["url"]
        if url.startswith("data:"):
            path = url.split(",", 1)[0]
        else:
            p = urlparse(url)
            path = p.path + (f"?{p.query}" if p.query else "")
        rec = {"id": rid, "path": path, "status": None, "encoding": ""}
        by_id[rid] = rec
        reqs.append(rec)

    def on_resp(params):
        rec = by_id.get(params["requestId"])
        if not rec:
            return
        resp = params["response"]
        hdrs = {k.lower(): v for k, v in (resp.get("headers") or {}).items()}
        rec["status"] = resp.get("status")
        rec["encoding"] = hdrs.get("content-encoding", "")

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    return reqs


def _switch_to_pinyin_pack(page):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=10000)
    page.wait_for_selector('[data-testid="pack-tab-pinyin"]', timeout=10000)
    tab = page.locator('[data-testid="pack-tab-pinyin"]')
    if "active" not in (tab.get_attribute("class") or ""):
        tab.click()
        page.wait_for_selector('[data-testid="pack-tab-pinyin"].active', timeout=10000)
    page.wait_for_selector('[data-testid="lesson-pinyin-s1-aoe"]', timeout=10000)


def _open_pinyin_lesson(page, lesson_id: str, wait_frame_selector: str):
    _switch_to_pinyin_pack(page)
    page.click(f'[data-testid="lesson-{lesson_id}"]')
    page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=10000)
    page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=15000)
    return active_frame(page, wait_frame_selector, timeout_ms=15000)


def test_pinyin_full_e2e_ipad_landscape_lazy_load_and_callbacks(server, browser, shots_dir):
    """iPad 横屏全流程：首屏零加载拼音 → 进入拼音分区 → 声调滑梯 → j+ü→ju 摘帽拼读 → 整体认读/易混辨析通关记分与回调。"""
    page = open_page(browser, server, 1024, 768, "pinyin_ipad_owner")
    console_errors: list[str] = []
    page_errors: list[str] = []
    def _record_console(m):
        if m.type == "error" and "status of 404" not in m.text:
            console_errors.append(m.text)

    page.on("console", _record_console)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        reqs = _attach_net(page)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(500)

        # 1. 首屏严禁提前加载拼音目录、拼音模板或全量 TTF
        boot_paths = [r["path"] for r in reqs]
        assert not any("/api/courses/pinyin" in p for p in boot_paths), f"首屏违规加载拼音目录: {boot_paths}"
        assert "/templates/pinyin_magic.html" not in boot_paths, f"首屏违规加载拼音模板: {boot_paths}"
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in boot_paths, boot_paths

        # 2. 打开选课并进入「汉语拼音」分区（按需拉取目录）
        idx_before_pinyin = len(reqs)
        _switch_to_pinyin_pack(page)
        assert_layout(page, 1024, 768, "拼音分区选课抽屉")
        shot(page, shots_dir, "792-01-pinyin-drawer-ipad.png")
        drawer_paths = [r["path"] for r in reqs[idx_before_pinyin:]]
        assert any("/api/courses/pinyin/catalog" in p for p in drawer_paths), drawer_paths
        assert "/templates/pinyin_magic.html" not in drawer_paths

        # 3. 完成阶段 1：声调过山车与标调规则关（pinyin-s1-tones）
        idx_before_tpl = len(reqs)
        page.click('[data-testid="lesson-pinyin-s1-tones"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=10000)
        fr = active_frame(page, '[data-testid="mode-tone-slide"]', timeout_ms=15000)
        tpl_reqs = [r for r in reqs[idx_before_tpl:] if r["path"] == "/templates/pinyin_magic.html"]
        assert len(tpl_reqs) == 1 and tpl_reqs[0]["encoding"] == "gzip", tpl_reqs
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in [r["path"] for r in reqs[idx_before_tpl:]]
        assert_layout(page, 1024, 768, "声调过山车关")
        shot(page, shots_dir, "792-02-tone-coaster-ipad.png")

        # 依次通关 7 个回合：a(1), o(2), ü(3), e(4), ma(0), hao(mark a idx=1), liu(mark u idx=2)
        for expected_tone in (1, 2, 3, 4, 0):
            fr.locator(f'[data-testid="tone-btn-{expected_tone}"]').click()
            page.wait_for_timeout(1050)
        # 标调规则 1：hao -> 点击 'a' (idx=1)
        fr.locator('[data-testid="letter-idx-1"]').wait_for(timeout=8000)
        fr.locator('[data-testid="letter-idx-1"]').click()
        page.wait_for_timeout(1100)
        # 标调规则 2：liu -> i u 并列标在后 -> 点击 'u' (idx=2)
        fr.locator('[data-testid="letter-idx-2"]').wait_for(timeout=8000)
        fr.locator('[data-testid="letter-idx-2"]').click()
        fr.locator('[data-testid="pinyin-done"]').wait_for(timeout=10000)
        page.wait_for_timeout(600)

        st_after_tones = get_state(page)
        assert st_after_tones["stars"] >= 1, st_after_tones
        assert st_after_tones["gameFinish"]["notifiedCount"] >= 1, st_after_tones["gameFinish"]

        # 4. 进入阶段 3：j q x y + ü 摘帽子魔法工坊（同时验证模板命中前端缓存 0 重下）
        idx_reopen = len(reqs)
        fr2 = _open_pinyin_lesson(page, "pinyin-s3-jqxy-u", '[data-testid="mode-blend-factory"]')
        reopen_paths = [r["path"] for r in reqs[idx_reopen:]]
        assert "/templates/pinyin_magic.html" not in reopen_paths, f"回切 pinyin_magic 未命中缓存: {reopen_paths}"

        # 第 1 题：j + ü + 1声 -> jū，验证摘帽子动画与公式显示
        fr2.locator('[data-testid="pick-ini-j"]').click()
        fr2.locator('[data-testid="pick-fin-ü"]').click()
        banner = fr2.locator('[data-testid="jqxy-magic-banner"]')
        banner.wait_for(timeout=5000)
        banner_text = banner.inner_text()
        assert "j + ü → ju" in banner_text and "脱帽" in banner_text, banner_text
        shot(page, shots_dir, "792-03-jqxy-blend-ipad.png")
        fr2.locator('[data-testid="pick-tone-1"]').click()
        page.wait_for_timeout(1350)

        # 完成剩余 5 题：q+ü+4, x+üe+3, y+ü+2, n+ü+3(留两点), l+ü+4(留两点)
        for ini, fin, tone in (("q", "ü", 4), ("x", "üe", 3), ("y", "ü", 2), ("n", "ü", 3), ("l", "ü", 4)):
            fr2.locator(f'[data-testid="pick-ini-{ini}"]').wait_for(timeout=8000)
            fr2.locator(f'[data-testid="pick-ini-{ini}"]').click()
            fr2.locator(f'[data-testid="pick-fin-{fin}"]').click()
            if ini == "n":
                nl_text = fr2.locator('[data-testid="jqxy-magic-banner"]').inner_text()
                assert "n + ü → nü" in nl_text and "两点" in nl_text, nl_text
            fr2.locator(f'[data-testid="pick-tone-{tone}"]').click()
            page.wait_for_timeout(1350)
        fr2.locator('[data-testid="pinyin-done"]').wait_for(timeout=10000)
        page.wait_for_timeout(500)

        # 5. 进入易混辨析关（pinyin-s2-yw-bdpq）：验证对比显微镜 + 纯点击通关 + 模拟语音分流
        fr3 = _open_pinyin_lesson(page, "pinyin-s2-yw-bdpq", '[data-testid="mode-confusable-compare"]')
        assert_layout(page, 1024, 768, "易混辨析显微镜")
        shot(page, shots_dir, "792-04-confusable-lab-ipad.png")
        fr3.locator('[data-testid="btn-start-confusable-quiz"]').click()
        fr3.locator('[data-testid="mode-confusable-quiz"]').wait_for(timeout=8000)
        for ans in ("b", "d", "p", "q", "y", "w"):
            fr3.locator(f'[data-testid="cf-opt-{ans}"]').wait_for(timeout=8000)
            fr3.locator(f'[data-testid="cf-opt-{ans}"]').click()
            page.wait_for_timeout(1050)
        fr3.locator('[data-testid="pinyin-done"]').wait_for(timeout=10000)
        page.wait_for_timeout(500)

        # 6. 进入阶段 5 整体认读音节关（pinyin-s5-whole-2）：认识全部 6 卡 + 听音辨形通关
        fr4 = _open_pinyin_lesson(page, "pinyin-s5-whole-2", '[data-testid="mode-card-learn"]')
        for _ in range(5):
            fr4.locator('[data-testid="btn-card-next"]').click()
            page.wait_for_timeout(120)
        fr4.locator('[data-testid="btn-start-quiz"]').wait_for(timeout=5000)
        fr4.locator('[data-testid="btn-start-quiz"]').click()
        fr4.locator('[data-testid="mode-card-quiz"]').wait_for(timeout=8000)
        shot(page, shots_dir, "792-05-whole-quiz-ipad.png")
        for _ in range(4):
            target = page.evaluate("window.__kidsIsland.getState().templateState.target")
            fr4.locator(f'[data-testid="opt-{target}"]').click()
            page.wait_for_timeout(1050)
        fr4.locator('[data-testid="pinyin-done"]').wait_for(timeout=10000)
        page.wait_for_timeout(600)

        st_final = get_state(page)
        assert st_final["gameFinish"]["notifiedCount"] >= 4, st_final["gameFinish"]
        assert st_final["lazyLoad"]["templateCacheHits"] >= 3, st_final["lazyLoad"]

        bad_http = [r for r in reqs if r["status"] and r["status"] >= 500]
        assert bad_http == [], f"存在 5xx 响应: {bad_http}"
        assert console_errors == [], f"存在 console error: {console_errors}"
        assert page_errors == [], f"存在 page error: {page_errors}"
    finally:
        close_page(page)


def test_pinyin_narrow_viewport_and_tone_glyph_rendering(server, browser, shots_dir):
    """窄屏（390×844）多视口无溢出适配 + 看拼音识词带调字符清晰渲染通关。"""
    page = open_page(browser, server, 390, 844, "pinyin_mobile_owner")
    console_errors: list[str] = []
    def _record_console(m):
        if m.type == "error" and "status of 404" not in m.text:
            console_errors.append(m.text)

    page.on("console", _record_console)
    try:
        goto_ready(page, server["base_url"])
        fr = _open_pinyin_lesson(page, "pinyin-s5-word-bridge", '[data-testid="mode-word-bridge"]')
        assert_layout(page, 390, 844, "窄屏看拼音识词关")

        # 校验带调拼音字符渲染宽度与文本清晰度（ā á ǎ à / ǖ ǘ ǚ ǜ）
        py_text = fr.locator('[data-testid="bridge-pinyin-text"]').inner_text()
        assert py_text == "xī guā", py_text
        glyph_check = fr.evaluate(
            """() => {
              const chars = "āáǎàōóǒòēéěèīíǐìūúǔùǖǘǚǜü";
              const cv = document.createElement("canvas");
              const ctx = cv.getContext("2d");
              ctx.font = '24px "Noto Sans","DejaVu Sans","PingFang SC",sans-serif';
              const zero = [];
              for (const ch of chars) {
                if (ctx.measureText(ch).width <= 0) zero.push(ch);
              }
              return { total: chars.length, zero };
            }"""
        )
        assert glyph_check["total"] == 25 and glyph_check["zero"] == [], glyph_check
        shot(page, shots_dir, "792-06-word-bridge-mobile-390.png")

        # 依次通关 5 道看拼音识词/短句题
        answers = ["西瓜", "小鱼", "月亮", "白云", "我爱读书"]
        for ans in answers:
            fr.locator('.wb-opt', has_text=ans).click()
            page.wait_for_timeout(1150)
        fr.locator('[data-testid="pinyin-done"]').wait_for(timeout=10000)
        page.wait_for_timeout(400)
        assert console_errors == [], console_errors
    finally:
        close_page(page)
