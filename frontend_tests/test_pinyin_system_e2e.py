"""目标 #792 Playwright 无头 Chromium 真实端到端测试：
1. 1 Mbps 弱网（CDP 限速）首屏零加载拼音课程包/模板/全量 TTF + 回切缓存命中；
2. iPad 横屏（1024×768）完整走通：进入拼音分区 → 声调滑梯与标调规则 → j q x y + ü 摘帽拼读工厂 → 易混辨析无麦克风纯点击通关 → 整体认读盲听零泄题验证 → 通关记分与 game_finished 回调；
3. 窄屏（390×844）多视口无溢出适配 + 全部 25 个带调拼音字符清晰渲染无乱码；
4. #707 语音通话防回声门控 + #722 pinyin_magic confusable_lab 单通道语音分流（对比阶段不抢占 AI 上行、进入闯关按需启用、未命中转发 AI、命中 0 发 AI、离关自动恢复）。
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
from test_speak_quest_voice_routing import MOCK_ENV_INIT_TEMPLATE


def _attach_net(page, throttle_1mbps: bool = False):
    cdp = page._kids_context.new_cdp_session(page)
    cdp.send("Network.enable")
    if throttle_1mbps:
        cdp.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": 60,
                "downloadThroughput": 125000,
                "uploadThroughput": 125000,
            },
        )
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
        rec = {"id": rid, "path": path, "status": None, "encoding": "", "encoded_bytes": 0}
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
        rec["encoded_bytes"] = int(resp.get("encodedDataLength") or 0)

    def on_done(params):
        rec = by_id.get(params["requestId"])
        if not rec:
            return
        rec["encoded_bytes"] = max(rec["encoded_bytes"], int(params.get("encodedDataLength") or 0))

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_done)
    return reqs


def _switch_to_pinyin_pack(page):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=15000)
    page.wait_for_selector('[data-testid="pack-tab-pinyin"]', timeout=15000)
    tab = page.locator('[data-testid="pack-tab-pinyin"]')
    if "active" not in (tab.get_attribute("class") or ""):
        tab.click()
        page.wait_for_selector('[data-testid="pack-tab-pinyin"].active', timeout=15000)
    page.wait_for_selector('[data-testid="lesson-pinyin-s1-aoe"]', timeout=15000)


def _open_pinyin_lesson(page, lesson_id: str, wait_frame_selector: str):
    _switch_to_pinyin_pack(page)
    page.click(f'[data-testid="lesson-{lesson_id}"]')
    page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=15000)
    page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=20000)
    return active_frame(page, wait_frame_selector, timeout_ms=20000)


def test_pinyin_full_e2e_ipad_landscape_lazy_load_and_callbacks(server, browser, shots_dir):
    """iPad 横屏全流程（CDP 1 Mbps）：首屏零加载拼音 → 声调滑梯 → j+ü→ju 摘帽拼读 → 易混辨析 → 整体认读盲听零泄题与通关回调。"""
    page = open_page(browser, server, 1024, 768, "pinyin_ipad_owner")
    console_errors: list[str] = []
    page_errors: list[str] = []

    def _record_console(m):
        if m.type == "error" and "status of 404" not in m.text:
            console_errors.append(m.text)

    page.on("console", _record_console)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        reqs = _attach_net(page, throttle_1mbps=True)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(500)

        # 1. 1 Mbps 弱网首屏严禁提前加载拼音目录、拼音模板或全量 TTF，且总传输 < 160 KB
        boot_paths = [r["path"] for r in reqs]
        assert not any("/api/courses/pinyin" in p for p in boot_paths), f"首屏违规加载拼音目录: {boot_paths}"
        assert "/templates/pinyin_magic.html" not in boot_paths, f"首屏违规加载拼音模板: {boot_paths}"
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in boot_paths, boot_paths
        boot_wire = sum(r["encoded_bytes"] for r in reqs if not r["path"].startswith("data:"))
        assert boot_wire < 160 * 1024, f"首屏传输超预算: {boot_wire} B"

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
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=15000)
        fr = active_frame(page, '[data-testid="mode-tone-slide"]', timeout_ms=20000)
        tpl_reqs = [r for r in reqs[idx_before_tpl:] if r["path"] == "/templates/pinyin_magic.html"]
        assert len(tpl_reqs) == 1 and tpl_reqs[0]["encoding"] == "gzip", tpl_reqs
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in [r["path"] for r in reqs[idx_before_tpl:]]
        assert_layout(page, 1024, 768, "声调过山车关")
        shot(page, shots_dir, "792-02-tone-coaster-ipad.png")

        # 依次通关 7 个回合：a(1), o(2), ü(3), e(4), ma(0), hao(mark a idx=1), liu(mark u idx=2)
        for expected_tone in (1, 2, 3, 4, 0):
            fr.locator(f'[data-testid="tone-btn-{expected_tone}"]').click()
            page.wait_for_timeout(1050)
        fr.locator('[data-testid="letter-idx-1"]').wait_for(timeout=8000)
        fr.locator('[data-testid="letter-idx-1"]').click()
        page.wait_for_timeout(1100)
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
        # 等待上一关奖励浮窗消退，避免遮挡下一关截图
        page.wait_for_timeout(2400)

        # 5. 进入易混辨析关（pinyin-s2-yw-bdpq）：验证对比显微镜无遮挡全貌 + 无麦克风纯点击通关
        fr3 = _open_pinyin_lesson(page, "pinyin-s2-yw-bdpq", '[data-testid="mode-confusable-compare"]')
        page.wait_for_selector('#reward-pop[aria-hidden="true"]', timeout=8000)
        page.wait_for_timeout(350)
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

        # 6. 进入阶段 5 整体认读音节关（pinyin-s5-whole-2）：认识全部 6 卡 + 听音辨形盲听零泄题校验
        fr4 = _open_pinyin_lesson(page, "pinyin-s5-whole-2", '[data-testid="mode-card-learn"]')
        for _ in range(5):
            fr4.locator('[data-testid="btn-card-next"]').click()
            page.wait_for_timeout(120)
        fr4.locator('[data-testid="btn-start-quiz"]').wait_for(timeout=5000)
        fr4.locator('[data-testid="btn-start-quiz"]').click()
        fr4.locator('[data-testid="mode-card-quiz"]').wait_for(timeout=8000)
        page.wait_for_timeout(300)

        # 盲听零泄题断言：父窗口底部字幕严禁出现当前目标答案拼音或对应词
        first_target = page.evaluate("window.__kidsIsland.getState().templateState.target")
        sub_text = page.locator("#subtitle-text").inner_text()
        assert first_target and first_target.lower() not in sub_text.lower(), f"盲听题底部字幕泄题({first_target}): {sub_text}"
        shot(page, shots_dir, "792-05-whole-quiz-ipad.png")

        for _ in range(4):
            target = page.evaluate("window.__kidsIsland.getState().templateState.target")
            cur_sub = page.locator("#subtitle-text").inner_text()
            assert target and target.lower() not in cur_sub.lower(), f"盲听题字幕泄题({target}): {cur_sub}"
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

        answers = ["西瓜", "小鱼", "月亮", "白云", "我爱读书"]
        for ans in answers:
            fr.locator('.wb-opt', has_text=ans).click()
            page.wait_for_timeout(1150)
        fr.locator('[data-testid="pinyin-done"]').wait_for(timeout=10000)
        page.wait_for_timeout(400)
        assert console_errors == [], console_errors
    finally:
        close_page(page)


def test_pinyin_voice_routing_722_and_echo_gate_707_e2e(server, browser):
    """实测 #707 语音通话防回声通道与 #722 pinyin_magic confusable_lab 单通道语音分流闭环。"""
    page = open_page(browser, server, 1024, 768, "pinyin_voice_owner")
    page._kids_context.add_init_script(MOCK_ENV_INIT_TEMPLATE.replace("__SDK_MODE__", "setUplinkPaused"))
    try:
        reqs = _attach_net(page, throttle_1mbps=False)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(400)

        # 1. 进入 confusable_lab 的对比显微镜阶段（phase="compare"）：进关导语播完后自动释放上行，绝不提前抢占 AI 语音上行（无语音黑洞）
        fr = _open_pinyin_lesson(page, "pinyin-s2-yw-bdpq", '[data-testid="mode-confusable-compare"]')
        page.wait_for_function(
            "() => !window.__kidsIsland.getState().localSpeech.speaking && window.__sdk722.uplinkPaused === false",
            timeout=4000,
        )
        st_cmp = get_state(page)
        assert st_cmp["voiceRoute"]["active"] is False, st_cmp["voiceRoute"]
        assert st_cmp["voiceRoute"]["uplinkPaused"] is False, st_cmp["voiceRoute"]
        assert page.evaluate("window.__sdk722.uplinkPaused") is False

        # 2. 目标 #1094：通话激活期间，点击显微镜卡片发音由页面立刻本地直放标准普通话拼音（不转给 AI 乱读裸字母）
        fwd_before = get_state(page).get("forwardedSpeechCount", 0)
        page.evaluate("() => { window.__ttsAudit722.speaks.length = 0; }")
        fr.locator('[data-testid="pair-b"]').click()
        page.wait_for_function("() => window.__ttsAudit722.speaks.length >= 1", timeout=4000)
        spoken_b = page.evaluate("() => window.__ttsAudit722.speaks[0] || ''")
        assert "玻" in spoken_b and "b" not in spoken_b.lower(), f"拼音发音应走标准普通话呼读且不含裸拉丁字母: {spoken_b!r}"
        assert get_state(page).get("forwardedSpeechCount", 0) == fwd_before, "用户点击拼音卡不应转发给 AI 代念"
        page.wait_for_function("() => !window.__kidsIsland.getState().localSpeech.speaking && window.__sdk722.uplinkPaused === false", timeout=6000)

        # 3. 点击「我分清啦！开始闯关 →」进入 phase="quiz"：按需加载 speak-voice-router.js 并暂停 AI 上行
        fr.locator('[data-testid="btn-start-confusable-quiz"]').click()
        fr.locator('[data-testid="mode-confusable-quiz"]').wait_for(timeout=8000)
        page.wait_for_timeout(600)
        assert any(r["path"] == "/js/speak-voice-router.js" for r in reqs), "进入拼音语音闯关未按需加载 speak-voice-router.js"
        st_quiz = get_state(page)
        assert st_quiz["voiceRoute"]["active"] is True, st_quiz["voiceRoute"]
        assert st_quiz["voiceRoute"]["uplinkPaused"] is True, st_quiz["voiceRoute"]
        assert page.evaluate("window.__sdk722.uplinkPaused") is True

        # 等待开场题目示范播音与回声保护窗收敛后，本地 ASR 恢复就绪
        page.wait_for_timeout(1200)
        assert page.evaluate("window.__asrTest.active") is True

        # 4. #722 未命中/求助转发给常驻 AI 助手（带拼音目标上下文）
        notifies_before = page.evaluate("window.__sdk722.pushNotifies.length")
        emitted_bad = page.evaluate("window.__asrTest.emitResult('波波这个怎么读呀')")
        assert emitted_bad is True
        page.wait_for_timeout(350)
        st_unmatched = get_state(page)
        assert st_unmatched["voiceRoute"]["forwardedToAiCount"] == 1, st_unmatched["voiceRoute"]
        notifies = page.evaluate("window.__sdk722.pushNotifies")
        assert len(notifies) == notifies_before + 1
        assert "语音答题未命中/求助" in notifies[-1]["summary"] and "菠萝" in notifies[-1]["summary"], notifies[-1]

        # 5. #722 本地命中读对：就地过关，向 AI 转发增量严格为 0
        emitted_ok = page.evaluate("window.__asrTest.emitResult('菠萝')")
        assert emitted_ok is True
        page.wait_for_timeout(450)
        st_matched = get_state(page)
        assert st_matched["voiceRoute"]["localMatchedCount"] >= 1, st_matched["voiceRoute"]
        assert st_matched["voiceRoute"]["forwardedToAiCount"] == 1, f"命中答案不应转发 AI: {st_matched['voiceRoute']}"

        # 6. 离开拼音语音关（切到非语音关 pinyin-s1-aoe）：待新关开场防回声尾音窗释放后自动恢复 AI 上行
        _open_pinyin_lesson(page, "pinyin-s1-aoe", '[data-testid="mode-card-learn"]')
        page.wait_for_function("() => !window.__sdk722.uplinkPaused", timeout=6000)
        st_exit = get_state(page)
        assert st_exit["voiceRoute"]["active"] is False, st_exit["voiceRoute"]
        assert st_exit["voiceRoute"]["uplinkPaused"] is False, st_exit["voiceRoute"]
        assert page.evaluate("window.__sdk722.uplinkPaused") is False
    finally:
        close_page(page)
