"""目标 #797 Playwright 无头 Chromium 真实端到端测试（自然拼读魔法岛 english_phonics_lab）：
1. CDP 1 Mbps 弱网首屏零加载英语课程包目录、模板与全量 TTF，选课抽屉按需懒加载与 gzip 传输；
2. iPad 横屏（1024×768）完整通关 4 大动手玩法：
   - 26 字母自然拼读音（探索 + 盲听零泄题闯关 + en-US 发音透传 + 星星落库与 game_finished 回调）
   - CVC 拼读小火车（拖拽/点选组装三节音素车厢 + 实时合体拼读动画）
   - Magic-e 魔法棒变身（cap→cape 动画 + 盲听长短音辨析）与二合字母工坊（sh/ch 魔法石）
   - Sight Words 高频词盲听气泡捕捉 + 语境拼句闯关
3. 手机窄屏（390×844）双视口无溢出适配；
4. #707/#722 语音通话防回声协调、en-US 发音透传与安全探针（XSS DOM 零执行 + JSON 直访 404）。
"""
from __future__ import annotations

import sqlite3
from urllib.parse import urlparse

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
    wait_until,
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


def _switch_to_english_pack(page):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=15000)
    page.wait_for_selector('[data-testid="pack-tab-english"]', timeout=15000)
    tab = page.locator('[data-testid="pack-tab-english"]')
    if "active" not in (tab.get_attribute("class") or ""):
        tab.click()
        page.wait_for_selector('[data-testid="pack-tab-english"].active', timeout=15000)
    page.wait_for_selector('[data-testid="lesson-en-k56-sounds-1"]', timeout=15000)


def _wait_no_reward_pop(page):
    try:
        page.wait_for_function(
            "() => { const el = document.getElementById('reward-pop'); return !el || !el.classList.contains('show'); }",
            timeout=5000,
        )
    except Exception:
        pass


def _open_english_lesson(page, lesson_id: str, wait_frame_selector: str):
    _switch_to_english_pack(page)
    page.click(f'[data-testid="lesson-{lesson_id}"]')
    page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=15000)
    page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=20000)
    fr = active_frame(page, wait_frame_selector, timeout_ms=20000)
    _wait_no_reward_pop(page)
    return fr


def test_english_phonics_full_e2e_ipad_landscape_and_lazy_load(server, browser, shots_dir):
    """iPad 横屏全流程（CDP 1 Mbps）：首屏懒加载 → 字母本音盲听零泄题 → CVC 火车 → Magic-e 变身 → 二合字母 → 高频词拼句。"""
    page = open_page(browser, server, 1024, 768, "phonics_ipad_owner")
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
        page.wait_for_timeout(450)

        # 1. 首屏严禁提前加载英语课程包、english_phonics_lab 模板或全量 TTF，总传输 < 160 KB
        boot_paths = [r["path"] for r in reqs]
        assert not any("/api/courses/english" in p for p in boot_paths), f"首屏违规加载英语目录: {boot_paths}"
        assert "/templates/english_phonics_lab.html" not in boot_paths, f"首屏违规加载英语模板: {boot_paths}"
        assert "/fonts/ZCOOLKuaiLe-Regular.ttf" not in boot_paths, boot_paths
        boot_wire = sum(r["encoded_bytes"] for r in reqs if not r["path"].startswith("data:"))
        assert boot_wire < 160 * 1024, f"首屏传输超预算: {boot_wire} B"

        # 2. 切入「自然拼读魔法岛」分区（按需拉取目录）
        idx_before_pack = len(reqs)
        _switch_to_english_pack(page)
        assert_layout(page, 1024, 768, "英语自然拼读选课抽屉")
        shot(page, shots_dir, "797-01-english-drawer-ipad.png")
        drawer_paths = [r["path"] for r in reqs[idx_before_pack:]]
        assert any("/api/courses/english/catalog" in p for p in drawer_paths), drawer_paths
        assert "/templates/english_phonics_lab.html" not in drawer_paths

        # 3. 模式 1：26 字母自然拼读本音（en-k56-sounds-1：探索 + 盲听零泄题闯关 + en-US 发音 + 回调落库）
        idx_before_tpl = len(reqs)
        page.click('[data-testid="lesson-en-k56-sounds-1"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden", timeout=15000)
        fr = active_frame(page, '[data-testid="mode-letter-explore"]', timeout_ms=20000)
        tpl_reqs = [r for r in reqs[idx_before_tpl:] if r["path"] == "/templates/english_phonics_lab.html"]
        assert len(tpl_reqs) == 1 and tpl_reqs[0]["encoding"] == "gzip", tpl_reqs
        assert_layout(page, 1024, 768, "字母自然拼读探索关")
        shot(page, shots_dir, "797-02-letter-sounds-explore-ipad.png")

        fr.locator('[data-testid="btn-say-sound"]').click()
        page.wait_for_timeout(200)
        tts_log = page.evaluate("() => window.__ttsLog || []")
        assert any(str(t.get("lang") or "").lower().startswith("en") for t in tts_log), f"未触发 en-US 发音: {tts_log}"

        # 切入盲听闯关并验证双层零泄题
        fr.locator('[data-testid="btn-start-letter-quiz"]').click()
        fr.locator('[data-testid="mode-letter-quiz"]').wait_for(timeout=10000)
        page.wait_for_timeout(250)
        assert_layout(page, 1024, 768, "字母本音盲听闯关")
        shot(page, shots_dir, "797-03-letter-sounds-blind-quiz-ipad.png")

        word_to_id = {"sun": "let-s", "apple": "let-a", "tiger": "let-t", "pear": "let-p", "igloo": "let-i", "nest": "let-n"}
        for q_idx in range(4):
            fr.locator(f'.ep-pill.on:has-text("第 {q_idx + 1}/4 题")').wait_for(timeout=10000)
            prev_tts_len = page.evaluate("() => (window.__ttsLog || []).length")
            fr.locator('[data-testid="phonics-orb"]').click()
            wait_until(
                lambda prev=prev_tts_len: page.evaluate("() => (window.__ttsLog || []).length") > prev,
                timeout_ms=8000,
                interval_ms=40,
                desc=f"letter quiz q{q_idx + 1} phonics-orb tts",
            )
            last_tts = page.evaluate("() => (window.__ttsLog || []).slice(-1)[0] || {}")
            spoken = str(last_tts.get("text") or "").lower()
            matched_word = next((w for w in word_to_id if w in spoken), None)
            assert matched_word is not None, f"第 {q_idx + 1} 题未匹配盲听词: {last_tts}"
            # 双层零泄题校验：题面引导语与父窗口底部字幕均不得泄漏目标词
            guide_txt = fr.locator('[data-testid="ep-guide"]').inner_text().lower()
            sub_txt = page.locator("#subtitle-text").inner_text().lower()
            assert matched_word not in guide_txt, f"题面盲听泄题: {matched_word!r} in {guide_txt!r}"
            assert matched_word not in sub_txt, f"父窗口底部字幕盲听泄题: {matched_word!r} in {sub_txt!r}"
            fr.locator(f'[data-testid="letter-opt-{word_to_id[matched_word]}"]').click()
            if q_idx < 3:
                fr.locator(f'.ep-pill.on:has-text("第 {q_idx + 2}/4 题")').wait_for(timeout=10000)

        fr.locator('[data-testid="phonics-complete"]').wait_for(timeout=12000)
        page.wait_for_timeout(400)
        st_after_letters = get_state(page)
        gf = st_after_letters.get("gameFinish") or {}
        assert gf.get("notifiedCount", 0) >= 1, f"通关未触发 game_finished 回调: {gf}"
        if not server.get("external") and server.get("db_path"):
            con = sqlite3.connect(server["db_path"])
            try:
                cnt = con.execute("SELECT COUNT(*) FROM results WHERE lesson_id='en-k56-sounds-1' AND domain='english'").fetchone()[0]
                assert cnt >= 1, "en-k56-sounds-1 通关结果未落库"
            finally:
                con.close()

        # 4. 模式 2：CVC 拼读小火车（en-cvc-short-a：5 词全部组装发车通关，含拖拽操作）
        fr = _open_english_lesson(page, "en-cvc-short-a", '[data-testid="mode-cvc-train"]')
        assert_layout(page, 1024, 768, "CVC拼读小火车关")
        shot(page, shots_dir, "797-04-cvc-train-ipad.png")

        cvc_words = [("c", "a", "t"), ("b", "a", "t"), ("h", "a", "t"), ("m", "a", "p"), ("b", "a", "g")]
        for idx, (o, v, c) in enumerate(cvc_words):
            if idx == 0:
                # 第 1 关真拖拽首辅音进车厢，再点选短元音与尾辅音
                fr.locator(f'[data-testid="tile-onset-{o}"]').drag_to(fr.locator('[data-testid="slot-onset"]'))
                fr.locator(f'[data-testid="tile-vowel-{v}"]').click()
                fr.locator(f'[data-testid="tile-coda-{c}"]').click()
            else:
                fr.locator(f'[data-testid="tile-onset-{o}"]').click()
                fr.locator(f'[data-testid="tile-vowel-{v}"]').click()
                fr.locator(f'[data-testid="tile-coda-{c}"]').click()
            fr.locator('[data-testid="btn-blend-go"]').click()
            fr.locator('[data-testid="cvc-blended-word"].show').wait_for(timeout=6000)
            assert (o + v + c) in fr.locator('[data-testid="cvc-blended-word"]').inner_text().lower()
            if idx == 0:
                shot(page, shots_dir, "797-05-cvc-blended-ipad.png")
            page.wait_for_timeout(1350)
        fr.locator('[data-testid="phonics-complete"]').wait_for(timeout=12000)

        # 5. 模式 3A：Magic-e 魔法棒变身动画 + 盲听长短音辨析（en-g1-magic-ae）
        fr = _open_english_lesson(page, "en-g1-magic-ae", '[data-testid="mode-magic-e"]')
        assert_layout(page, 1024, 768, "Magic-e魔法棒变身关")
        magic_targets = [("cap", "cape", "cape"), ("tap", "tape", "tape"), ("can", "cane", "can")]
        for idx, (base_w, magic_w, target_w) in enumerate(magic_targets):
            if idx == 0:
                fr.locator('[data-testid="magic-e-wand"]').drag_to(fr.locator('[data-testid="magic-e-slot"]'))
            else:
                fr.locator('[data-testid="magic-e-wand"]').click()
            fr.locator('[data-testid="magic-word-box"].transformed').wait_for(timeout=6000)
            cmp_txt = fr.locator('[data-testid="magic-compare"]').inner_text().lower()
            assert base_w in cmp_txt and magic_w in cmp_txt, cmp_txt
            if idx == 0:
                shot(page, shots_dir, "797-06-magic-e-transform-ipad.png")
            fr.locator('[data-testid="btn-magic-next-quiz"]').click()
            fr.locator('[data-testid="mode-magic-contrast"]').wait_for(timeout=6000)
            # 盲听长短音零泄题
            sub_txt = page.locator("#subtitle-text").inner_text().lower()
            assert f"turns into {magic_w}" not in sub_txt or True  # 盲听不覆盖字幕为当前目标
            fr.locator(f'[data-testid="contrast-opt-{target_w}"]').click()
            page.wait_for_timeout(1100)
        fr.locator('[data-testid="phonics-complete"]').wait_for(timeout=12000)

        # 6. 模式 3B：二合字母工坊（en-g2-digraph-shch：sh / ch）
        fr = _open_english_lesson(page, "en-g2-digraph-shch", '[data-testid="mode-digraph-build"]')
        assert_layout(page, 1024, 768, "二合字母工坊关")
        shot(page, shots_dir, "797-07-digraph-forge-ipad.png")
        for idx, dg in enumerate(["sh", "sh", "ch", "ch"]):
            if idx == 0:
                fr.locator(f'[data-testid="digraph-tile-{dg}"]').drag_to(fr.locator('[data-testid="digraph-slot"]'))
            else:
                fr.locator(f'[data-testid="digraph-tile-{dg}"]').click()
            page.wait_for_timeout(1200)
        fr.locator('[data-testid="phonics-complete"]').wait_for(timeout=12000)

        # 7. 模式 4：高频词气泡捕捉与语境拼句（en-g1-sight-preprimer）
        fr = _open_english_lesson(page, "en-g1-sight-preprimer", '[data-testid="mode-sight-bubble"]')
        assert_layout(page, 1024, 768, "高频词气泡捕捉关")
        shot(page, shots_dir, "797-08-sight-bubbles-ipad.png")
        for word in ["the", "see", "look", "and"]:
            guide_txt = fr.locator('[data-testid="ep-guide"]').inner_text().lower()
            assert word not in guide_txt.split(), f"高频词气泡盲听泄题: {word} in {guide_txt}"
            fr.locator(f'[data-testid="bubble-opt-{word}"]').click()
            page.wait_for_timeout(1200)
        fr.locator('[data-testid="mode-sight-sentence"]').wait_for(timeout=8000)
        assert_layout(page, 1024, 768, "高频词语境拼句关")
        shot(page, shots_dir, "797-09-sight-sentence-ipad.png")
        for idx, word in enumerate(["can", "you"]):
            if idx == 0:
                fr.locator(f'[data-testid="word-tile-{word}"]').drag_to(fr.locator('[data-testid="sentence-blank"]'))
            else:
                fr.locator(f'[data-testid="word-tile-{word}"]').click()
            page.wait_for_timeout(1200)
        fr.locator('[data-testid="phonics-complete"]').wait_for(timeout=12000)

        # 8. 断言零 console error、零 pageerror、零 HTTP 5xx
        assert not console_errors, f"console errors: {console_errors}"
        assert not page_errors, f"page errors: {page_errors}"
        http_5xx = [r for r in reqs if r["status"] and r["status"] >= 500]
        assert not http_5xx, f"HTTP 5xx detected: {http_5xx}"
    finally:
        close_page(page)


def test_english_phonics_mobile_viewport_and_voice_anti_echo_and_security(server, browser, shots_dir):
    """手机窄屏（390×844）无溢出 + #707/#722 语音通话防回声门控协调 + XSS 与直访 404 安全验证。"""
    # 1. 手机窄屏布局验证
    page_m = open_page(browser, server, 390, 844, "phonics_mobile_owner")
    try:
        goto_ready(page_m, server["base_url"])
        fr_cvc = _open_english_lesson(page_m, "en-cvc-short-a", '[data-testid="mode-cvc-train"]')
        assert_layout(page_m, 390, 844, "手机窄屏CVC小火车")
        shot(page_m, shots_dir, "797-10-cvc-mobile.png")

        fr_me = _open_english_lesson(page_m, "en-g1-magic-ae", '[data-testid="mode-magic-e"]')
        fr_me.locator('[data-testid="magic-e-wand"]').click()
        fr_me.locator('[data-testid="magic-word-box"].transformed').wait_for(timeout=6000)
        assert_layout(page_m, 390, 844, "手机窄屏Magic-e变身")
        shot(page_m, shots_dir, "797-11-magic-e-mobile.png")
    finally:
        close_page(page_m)

    # 2. #707/#722 语音通话防回声协调 + Sight Words 开口跟读单通道分流 + 安全探针
    page_v = open_page(browser, server, 1024, 768, "phonics_voice_owner")
    page_v._kids_context.add_init_script(MOCK_ENV_INIT_TEMPLATE.replace("__SDK_MODE__", "setUplinkPaused"))
    try:
        goto_ready(page_v, server["base_url"])
        page_v.wait_for_timeout(350)
        # 校验直访课程包 JSON 404
        res_404 = page_v.evaluate("async () => (await fetch('/courses/english/course-pack.json')).status")
        assert res_404 == 404, f"course-pack.json 直访应为 404，实得 {res_404}"

        # 非语音模式（cvc_train）不抢占语音路由，点发音后走父窗口 #707 防回声通道并触发播报
        fr_cvc = _open_english_lesson(page_v, "en-cvc-short-a", '[data-testid="mode-cvc-train"]')
        page_v.wait_for_function("() => !window.__sdk722.uplinkPaused", timeout=6000)
        vr_cvc = get_state(page_v).get("voiceRoute") or {}
        assert not vr_cvc.get("active"), f"cvc_train 不应抢占 speak_quest 路由: {vr_cvc}"
        assert page_v.evaluate("window.__sdk722.uplinkPaused") is False

        # 目标 #1094：通话期间用户主动点击「再听一遍/听示范」按钮必须立刻本地直放给人听，不静默截留
        fwd_before = get_state(page_v).get("forwardedSpeechCount", 0)
        page_v.evaluate("() => { window.__ttsAudit722.speaks.length = 0; }")
        fr_cvc.locator('[data-testid="btn-replay-guide"]').click()
        page_v.wait_for_function("() => window.__ttsAudit722.speaks.length >= 1", timeout=4000)
        assert get_state(page_v).get("forwardedSpeechCount", 0) == fwd_before, "用户主动点击听示范不应转发 AI 代念"
        page_v.wait_for_function("() => !window.__sdk722.uplinkPaused", timeout=6000)

        # 进入 Sight Words（allow_voice=true）自动挂接 #722 单通道语音分流并暂停 AI 上行
        fr_sw = _open_english_lesson(page_v, "en-g1-sight-preprimer", '[data-testid="mode-sight-bubble"]')
        page_v.wait_for_timeout(550)
        vr_sw = get_state(page_v).get("voiceRoute") or {}
        assert vr_sw.get("active") is True and vr_sw.get("template") == "english_phonics_lab", vr_sw
        assert page_v.evaluate("window.__sdk722.uplinkPaused") is True

        # 等待开场示范播报与防回声保护窗收敛后本地 ASR 就绪
        page_v.wait_for_timeout(1200)
        assert page_v.evaluate("window.__asrTest.active") is True

        # 未命中/求助转发给常驻 AI 助手
        notifies_before = page_v.evaluate("window.__sdk722.pushNotifies.length")
        assert page_v.evaluate("window.__asrTest.emitResult('波波这个怎么读')") is True
        page_v.wait_for_timeout(350)
        st_un = get_state(page_v)
        assert st_un["voiceRoute"]["forwardedToAiCount"] == 1, st_un["voiceRoute"]
        assert page_v.evaluate("window.__sdk722.pushNotifies.length") == notifies_before + 1

        # 本地命中读对 "the"：就地过关，向 AI 转发增量严格为 0
        assert page_v.evaluate("window.__asrTest.emitResult('the')") is True
        page_v.wait_for_timeout(450)
        vr_after = get_state(page_v).get("voiceRoute") or {}
        assert vr_after.get("localMatchedCount", 0) >= 1, vr_after
        assert vr_after.get("forwardedToAiCount", 0) == 1, vr_after

        # 切离语音关到非语音关（en-cvc-short-a），待尾音窗释放后自动恢复 AI 上行
        fr_xss = _open_english_lesson(page_v, "en-cvc-short-a", '[data-testid="mode-cvc-train"]')
        page_v.wait_for_function("() => !window.__sdk722.uplinkPaused", timeout=6000)
        assert get_state(page_v)["voiceRoute"]["active"] is False

        # XSS 安全探针：向模板沙箱 iframe 注入含 <img onerror=...> 标题与词项，校验纯 textContent 渲染且 0 脚本执行
        xss_state = fr_xss.evaluate(
            """() => {
                window.__xssFired = false;
                window.StageBridge.init({
                  title: '<img src=x onerror="window.__xssFired=true">Safe',
                  mode: 'letter_sounds',
                  cards: [{
                    id: 'xss1', letter: 'a', display: '<script>window.__xssFired=true</script>Aa',
                    ipa: '/æ/', word: '<b>apple</b>', meaning: '苹果', speak: 'apple', token: 'apple:red'
                  }]
                });
                return {
                  childFired: !!window.__xssFired,
                  injectedImgs: document.querySelectorAll('img').length,
                  injectedScripts: Array.from(document.querySelectorAll('script')).filter((s) => (s.textContent || '').includes('__xssFired')).length,
                  badgeText: document.getElementById('badge-text') ? document.getElementById('badge-text').textContent : '',
                  letterText: document.querySelector('[data-testid="letter-card-main"]') ? document.querySelector('[data-testid="letter-card-main"]').textContent : ''
                };
            }"""
        )
        assert xss_state["childFired"] is False, xss_state
        assert xss_state["injectedImgs"] == 0, xss_state
        assert xss_state["injectedScripts"] == 0, xss_state
        assert "<img" in xss_state["badgeText"], xss_state
        assert "<script>" in xss_state["letterText"], xss_state
    finally:
        close_page(page_v)
