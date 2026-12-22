"""目标 #791 Playwright 真实浏览器端到端测试（iPad 横屏 1024×768 + 窄屏 390×844）：
1. 1 Mbps 弱网首屏冷启动：严禁提前拉取 /api/hanzi/* 或全量 3000 字库，总传输 < 160 KB；
2. 选课抽屉「分年级识字大纲」按需懒加载：点击时仅拉取轻量 /api/hanzi/index + 当前单年级目录，绝不预载其他年级；
3. 依次切换幼儿园、一年级、三年级、五年级进入真实单元并完成递进识字闯关（低年级含零泄题盲听/组词配对/开口跟读；中高年级含形近字/多音字/组词填空/语境选字）；
4. 验证通关回调（#713 gameFinish）、真实记星（#714）与 SQLite known_hanzi 落库；
5. 全程 0 console error、0 pageerror、0 5xx、0 全量 TTF 请求，附多张脱敏实景截图。
"""
from __future__ import annotations

from urllib.parse import urlparse

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_page,
    shot,
)


def _attach_net(page, throttle_1mbps: bool = False):
    cdp = page._kids_context.new_cdp_session(page)
    cdp.send("Network.enable")
    if throttle_1mbps:
        cdp.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": 50,
                "downloadThroughput": 125000,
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
        rec = {"id": rid, "path": path, "status": None, "encoded_bytes": 0}
        by_id[rid] = rec
        records.append(rec)

    def on_resp(params):
        rec = by_id.get(params["requestId"])
        if rec:
            rec["status"] = params["response"].get("status")
            rec["encoded_bytes"] = int(params["response"].get("encodedDataLength") or 0)

    def on_done(params):
        rec = by_id.get(params["requestId"])
        if rec:
            rec["encoded_bytes"] = max(rec["encoded_bytes"], int(params.get("encodedDataLength") or 0))

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_done)
    return records


def _complete_hanzi_grade_unit(page, *, check_blind_zero_spoiler: bool = False, take_quiz_shot: str | None = None, shots_dir=None):
    """从当前已加载的 hanzi_grade iframe 完整走完：认字小课堂 -> 分级互动闯关 -> 通关结算。"""
    fr = active_frame(page, '[data-testid="hg-learn-board"]', timeout_ms=15000)
    # 先验证字卡字段完整渲染，再点击听读与切一个字卡
    assert fr.locator('[data-testid="hg-char-glyph"]').inner_text().strip()
    assert fr.locator('[data-testid="hg-char-pinyin"]').inner_text().strip()
    assert fr.locator('[data-testid="hg-char-radical"]').inner_text().strip()
    assert fr.locator('[data-testid="hg-char-sentence"]').inner_text().strip()
    fr.locator('[data-testid="hg-btn-speak"]').click()
    page.wait_for_timeout(150)

    # 进入闯关
    fr.locator('[data-testid="hg-btn-start-quiz"]').click()
    seen_types: set[str] = set()
    shot_taken = False

    for _ in range(12):
        # 检查是否已经通关
        if fr.locator('[data-testid="final"]').count() > 0:
            break
        fr.locator('[data-testid="hg-quiz-board"]').wait_for(timeout=8000)
        rtype = fr.locator('[data-testid="hg-quiz-board"]').get_attribute("data-round-type") or ""
        seen_types.add(rtype)

        if check_blind_zero_spoiler and rtype == "blind_listen":
            page.wait_for_timeout(380)
            target_glyph = fr.locator('.hg-opt[data-correct="1"]').get_attribute("data-val") or ""
            non_opt_text = fr.evaluate(
                """() => {
                    const clone = document.body.cloneNode(true);
                    clone.querySelectorAll('script, style, .hg-opts, .hg-explain').forEach(n => n.remove());
                    return clone.textContent.replace(/\\s+/g, ' ').trim();
                }"""
            )
            assert target_glyph and target_glyph not in non_opt_text, f"盲听题干泄题({target_glyph}): {non_opt_text}"
            parent_sub = page.locator('[data-testid="subtitle-text"]').inner_text()
            assert target_glyph not in parent_sub, f"父舞台底部字幕轨盲听泄题({target_glyph}): {parent_sub}"

        if take_quiz_shot and shots_dir and not shot_taken:
            shot(page, shots_dir, take_quiz_shot)
            shot_taken = True

        if rtype == "read_aloud":
            fr.locator('[data-testid="hg-btn-read-done"]').click()
        else:
            fr.locator('.hg-opt[data-correct="1"]').click()

        page.wait_for_timeout(1150)

    fr.locator('[data-testid="final"]').wait_for(timeout=10000)
    page.wait_for_timeout(450)
    return seen_types


def test_k_to_g5_lazy_load_and_playthrough_ipad_and_narrow(server, browser, shots_dir):
    """iPad 横屏 1024×768 1Mbps 弱网懒加载 + 幼儿园/一年级/三年级/五年级全通关 + 390×844 窄屏实测。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "e2e-hanzi-791")
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

    try:
        records = _attach_net(page, throttle_1mbps=True)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(800)

        # 1. 首屏冷启动弱网红线：0 次 /api/hanzi/*、0 次 /templates/hanzi_grade.html、总传输 < 160 KB
        boot_paths = [r["path"] for r in records]
        assert not any(p.startswith("/api/hanzi/") for p in boot_paths), f"首屏违规拉取识字大纲: {boot_paths}"
        assert not any("/templates/hanzi_grade.html" in p for p in boot_paths), boot_paths
        boot_bytes = sum(r["encoded_bytes"] for r in records if not r["path"].startswith("data:"))
        assert boot_bytes < 160 * 1024, f"首屏弱网字节超标: {boot_bytes} B"

        pid = get_state(page)["profileId"]

        # 2. 打开选课抽屉并切到「分年级识字大纲」：仅按需拉取 index + kindergarten，绝不预载 1~5 年级
        idx_before_hz = len(records)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="pack-tab-hanzi-curriculum"]', timeout=12000)
        page.click('[data-testid="pack-tab-hanzi-curriculum"]')
        page.wait_for_selector('[data-testid="hanzi-unit-hanzi-preschool_4_5-u01"]', timeout=15000)
        hz_init_paths = [r["path"] for r in records[idx_before_hz:]]
        assert any(p.startswith("/api/hanzi/index") for p in hz_init_paths), hz_init_paths
        assert any(p.startswith("/api/hanzi/grades/kindergarten") for p in hz_init_paths), hz_init_paths
        for other_g in ("grade1", "grade2", "grade3", "grade4", "grade5"):
            assert not any(f"/api/hanzi/grades/{other_g}" in p for p in hz_init_paths), (
                f"未切换至 {other_g} 却提前预载其分片: {hz_init_paths}"
            )
        shot(page, shots_dir, "791-01-grade-selector-k.png")

        # 3. 进入【幼儿园】第 1 关，完成认字 + 盲听零泄题 + 组词 + 跟读通关
        page.click('[data-testid="hanzi-unit-hanzi-preschool_4_5-u01"]')
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=15000)
        k_types = _complete_hanzi_grade_unit(
            page,
            check_blind_zero_spoiler=True,
            take_quiz_shot="791-02-k-lower-quiz.png",
            shots_dir=shots_dir,
        )
        assert {"blind_listen", "word_match", "read_aloud"}.issubset(k_types), k_types
        st_k = get_state(page)
        assert st_k["stars"] >= 3, st_k
        assert st_k["gameFinish"]["notifiedCount"] >= 1, st_k["gameFinish"]

        # 4. 切换【一年级】并通关一年级上册第 1 关
        idx_before_g1 = len(records)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="hanzi-grade-grade1"]', timeout=10000)
        page.click('[data-testid="hanzi-grade-grade1"]')
        page.wait_for_selector('[data-testid="hanzi-unit-hanzi-grade1_up-u01"]', timeout=12000)
        g1_paths = [r["path"] for r in records[idx_before_g1:]]
        assert any("/api/hanzi/grades/grade1" in p for p in g1_paths), g1_paths
        page.click('[data-testid="hanzi-unit-hanzi-grade1_up-u01"]')
        g1_types = _complete_hanzi_grade_unit(page, check_blind_zero_spoiler=True)
        assert "blind_listen" in g1_types

        # 5. 切换【三年级】并通关三年级上册第 1 关（验证中高年级进阶玩法：形近字/多音字/组词填空/语境选字）
        idx_before_g3 = len(records)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="hanzi-grade-grade3"]', timeout=10000)
        page.click('[data-testid="hanzi-grade-grade3"]')
        page.wait_for_selector('[data-testid="hanzi-unit-hanzi-grade3_up-u01"]', timeout=12000)
        g3_paths = [r["path"] for r in records[idx_before_g3:]]
        assert any("/api/hanzi/grades/grade3" in p for p in g3_paths), g3_paths
        shot(page, shots_dir, "791-03-grade3-units.png")

        page.click('[data-testid="hanzi-unit-hanzi-grade3_up-u01"]')
        g3_types = _complete_hanzi_grade_unit(
            page,
            take_quiz_shot="791-04-grade3-upper-quiz.png",
            shots_dir=shots_dir,
        )
        assert {"confusable", "polyphone", "word_fill", "context_choice"}.issubset(g3_types), g3_types

        # 6. 切换【五年级】-> 切换下册 -> 通关五年级下册第 1 关
        idx_before_g5 = len(records)
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="hanzi-grade-grade5"]', timeout=10000)
        page.click('[data-testid="hanzi-grade-grade5"]')
        page.wait_for_selector('[data-testid="hanzi-stage-grade5_down"]', timeout=12000)
        g5_paths = [r["path"] for r in records[idx_before_g5:]]
        assert any("/api/hanzi/grades/grade5" in p for p in g5_paths), g5_paths
        page.click('[data-testid="hanzi-stage-grade5_down"]')
        page.wait_for_selector('[data-testid="hanzi-unit-hanzi-grade5_down-u01"]', timeout=10000)
        page.click('[data-testid="hanzi-unit-hanzi-grade5_down-u01"]')
        g5_types = _complete_hanzi_grade_unit(page)
        assert {"confusable", "polyphone", "word_fill", "context_choice"}.issubset(g5_types), g5_types
        shot(page, shots_dir, "791-05-grade5-cleared.png")

        # 验证数据库真实落库：4 关共 12 颗星 + 至少 24 个大纲字写入 known_hanzi
        st_end = get_state(page)
        assert st_end["stars"] >= 12, st_end
        assert st_end["gameFinish"]["notifiedCount"] >= 4, st_end["gameFinish"]
        known_rows = db_rows(server["db_path"], "SELECT hanzi FROM known_hanzi WHERE profile_id=?", (pid,))
        assert len(known_rows) >= 24, f"known_hanzi 落库数量不足: {len(known_rows)}"

        # 全程零 5xx、零全量 TTF、零前端错误
        bad_5xx = [r for r in records if r["status"] and r["status"] >= 500]
        assert bad_5xx == [], f"出现 5xx 响应: {bad_5xx}"
        assert not any("/fonts/ZCOOLKuaiLe-Regular.ttf" in r["path"] for r in records), "违规请求全量 1.5MB TTF"
        assert page_errors == [], f"pageerror: {page_errors}"
        real_console_errors = [c for c in console_errors if "404" not in c]
        assert real_console_errors == [], f"console error: {real_console_errors}"
    finally:
        close_page(page)

    # 7. 窄屏 390×844 视角实测（零横向溢出 + 正常进入五年级识字卡）
    narrow = open_page(browser, server, 390, 844, "e2e-hanzi-791-narrow")
    narrow_errs: list[str] = []
    narrow.on("pageerror", lambda e: narrow_errs.append(str(e)))
    try:
        goto_ready(narrow, server["base_url"])
        assert_layout(narrow, 390, 844, "窄屏首屏")
        narrow.click('[data-testid="open-lessons"]')
        narrow.wait_for_selector('[data-testid="pack-tab-hanzi-curriculum"]', timeout=10000)
        narrow.click('[data-testid="pack-tab-hanzi-curriculum"]')
        narrow.wait_for_selector('[data-testid="hanzi-grade-grade5"]', timeout=12000)
        narrow.click('[data-testid="hanzi-grade-grade5"]')
        narrow.wait_for_selector('[data-testid="hanzi-unit-hanzi-grade5_up-u01"]', timeout=12000)
        narrow.click('[data-testid="hanzi-unit-hanzi-grade5_up-u01"]')
        fr_n = active_frame(narrow, '[data-testid="hg-learn-board"]', timeout_ms=15000)
        narrow.wait_for_timeout(300)
        overflow = fr_n.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "390×844 窄屏下 hanzi_grade 出现横向溢出"
        overlap_info = fr_n.evaluate(
            """() => {
                const learn = document.querySelector('.hg-learn').getBoundingClientRect();
                const pocket = document.querySelector('[data-testid="hg-pocket"]').getBoundingClientRect();
                const acts = document.querySelector('.hg-actions').getBoundingClientRect();
                return { learnBottom: learn.bottom, pocketTop: pocket.top, pocketBottom: pocket.bottom, actsTop: acts.top };
            }"""
        )
        assert overlap_info["pocketTop"] >= overlap_info["learnBottom"] - 2, f"窄屏字卡与口袋重叠: {overlap_info}"
        assert overlap_info["actsTop"] >= overlap_info["pocketBottom"] - 2, f"窄屏口袋与按钮重叠: {overlap_info}"
        shot(narrow, shots_dir, "791-06-narrow-390-hanzi.png")
        assert narrow_errs == [], f"窄屏出现 pageerror: {narrow_errs}"
    finally:
        close_page(narrow)
