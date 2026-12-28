"""目标 #795：100 以内数感进退位与竖式小棒工坊（G-P0-03）Playwright 真浏览器端到端实测。

覆盖：
1. iPad 横屏 1024×768 主舞台全流程：
   - 首屏无违规全量加载 /templates/count_bond.html（#737），0 console error / 0 pageerror / 0 5xx；
   - 既有 count_bond 关卡（island-tpl-count-bond）无回归通关；
   - 新 100 以内位值小棒满十捆绑/拆捆与读数关（pv100-num-01）完整通关（含未捆绑拒收校验）；
   - 新 100 以内两位数进位加竖式关（pv100-add100-02）凑十捆一捆联动进位小 1 + 忘加进位错因捕获 + 完整通关；
   - 新 100 以内两位数退位减竖式关（pv100-sub100-02）拆捆借十联动退位借位点 + 整十退位 70-36 + 完整通关；
   - 新两位数加减混合两步竖式关（pv100-chain-02）与趣味竖式谜关（pv100-puzzle-01）完整通关；
   - 触发 #713 SupaiSiteSDK.pushState(notifyAgent=true) 主动通关通知与 #714 星星激励/错题本真实落库；
2. 手机窄屏 390×844 与 iPad 竖屏 768×1024 真实视口零溢出、交互与脱敏截图；
3. 核心校验逻辑 window.__countBondLogic 契约与 XSS 安全验证。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)

SDK_CAPTURE_SCRIPT = """
window.__kidsEnableSupaiSdk = true;
window.__sdkNotifyPushes = [];
window.SupaiSiteSDK = {
  create(opts) {
    return {
      clientId: "cl_test795",
      isVoiceActive() { return true; },
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2325,
          reused: true,
          needs_consent: false,
          voice_default_on: true,
          voice_enabled_pref: true,
          permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
        };
      },
      async pushState(po) {
        const snap = typeof opts.getState === "function" ? opts.getState() : {};
        if (po && po.notifyAgent) {
          window.__sdkNotifyPushes.push({
            summary: String(po.summary || ""),
            state: JSON.parse(JSON.stringify(snap)),
          });
        }
        return { ok: true };
      },
      async startVoice() { return { ok: true }; },
      stopVoice() {},
      async toggleVoice() { return false; },
      destroy() {},
    };
  },
};
"""


def _click(fr, tid: str):
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def _wait_vis(fr, tid: str, timeout: int = 10000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def _assert_frame_no_overflow(fr, label: str = ""):
    m = fr.evaluate(
        "() => ({sw: document.documentElement.scrollWidth, sh: document.documentElement.scrollHeight, iw: innerWidth, ih: innerHeight})"
    )
    assert m["sw"] <= m["iw"] + 2 and m["sh"] <= m["ih"] + 2, f"{label} 模板内部溢出: {m}"


def _assert_no_overlap(fr, sel_a: str, sel_b: str, label: str = ""):
    boxes = fr.evaluate(
        """([a, b]) => {
          const ea = document.querySelector(a), eb = document.querySelector(b);
          if (!ea || !eb) return null;
          const ra = ea.getBoundingClientRect(), rb = eb.getBoundingClientRect();
          return {a: {t: ra.top, b: ra.bottom, l: ra.left, r: ra.right}, b: {t: rb.top, b: rb.bottom, l: rb.left, r: rb.right}};
        }""",
        [sel_a, sel_b],
    )
    assert boxes is not None, f"{label} 缺少元素: {sel_a} / {sel_b}"
    a, b = boxes["a"], boxes["b"]
    horiz = min(a["r"], b["r"]) - max(a["l"], b["l"])
    vert = min(a["b"], b["b"]) - max(a["t"], b["t"])
    assert not (horiz > 2 and vert > 2), f"{label} 元素发生遮挡重叠({sel_a} vs {sel_b}): {boxes}"


def _wait_reward_clear(page):
    """等待上一关星星庆祝弹窗自动退场，确保截图无遮挡。"""
    try:
        page.wait_for_function("!document.querySelector('#reward-pop.show')", timeout=4500)
    except Exception:
        pass
    page.wait_for_timeout(150)


def _mock_local_voice_probe(page):
    """本地 uvicorn 无平台反代 /_supai/voice-call/info，拦截返回未启用避免干扰 0 console error 断言。"""
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )


def _fill_two_digit(fr, num: int):
    """按竖式规范：默认焦点在个位，先填个位自动跳十位，再点检查。"""
    ones = num % 10
    _click(fr, f"pad-{ones}")
    if num >= 10:
        tens = num // 10
        _click(fr, f"pad-{tens}")
    _click(fr, "v-check")


def test_place_value_100_landscape_full_playthrough_and_notify(server, browser, shots_dir):
    """iPad 横屏 1024×768：首屏懒加载、既有 count_bond 无回归、位值/进位加/退位减/连算/竖式谜全通关与落库通知。"""
    page = open_page(browser, server, 1024, 768, "pv100-land")
    console_errors: list[str] = []
    page_errors: list[str] = []
    server_5xx: list[str] = []
    requested_urls: list[str] = []

    page.add_init_script(SDK_CAPTURE_SCRIPT)
    _mock_local_voice_probe(page)
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("response", lambda r: server_5xx.append(f"{r.status} {r.url}") if r.status >= 500 else None)
    page.on("request", lambda req: requested_urls.append(req.url))

    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 1024, 768, "横屏首页")

        # #737 懒加载守卫：首屏绝不预载 count_bond.html
        assert not any("/templates/count_bond.html" in u for u in requested_urls), (
            f"首屏违规预加载 count_bond.html: {requested_urls}"
        )

        # 选课抽屉核对全部 14 节 pv100 关 + 既有 28 节 arith 关全部可见
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        assert page.locator('[data-testid^="lesson-pv100-"]').count() == 14
        assert page.locator('[data-testid^="lesson-arith-"]').count() == 28
        page.locator('[data-testid="lesson-pv100-num-01"]').scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shot(page, shots_dir, "pv100-00-catalog-land.png")
        page.click('[data-testid="close-lessons"]')

        # 1) 既有 count_bond 关卡无回归：island-tpl-count-bond (4, 7, bond 6-2=4)
        open_lesson(page, "island-tpl-count-bond", '[data-testid="stage-iframe"]')
        fr_old = active_frame(page, '[data-testid="count-bond"][data-round="0"]')
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        _click(fr_old, "choice-4")
        fr_old.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _click(fr_old, "choice-7")
        fr_old.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        for idx in range(4):
            fr_old.locator('[data-testid="basket"] .item').first.click(force=True)
        _click(fr_old, "bond-check")
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 1", timeout=20000)

        # 2) 新 100 以内位值小棒关：pv100-num-01（满十捆绑、未捆绑拒收校验、读数）
        _wait_reward_clear(page)
        open_lesson(page, "pv100-num-01", '[data-testid="stage-iframe"]')
        fr_pv = active_frame(page, '[data-testid="pv-stage"][data-mode="build"]')
        _assert_frame_no_overflow(fr_pv, "land-pv-build")
        # Round 0: init 0捆12根 -> 先加 2 根到 14 根但不捆直接提交，应拒绝（不进入下一回合）
        _click(fr_pv, "pv-add-one")
        _click(fr_pv, "pv-add-one")
        _click(fr_pv, "pv-check")
        page.wait_for_timeout(350)
        assert fr_pv.locator('[data-testid="count-bond"]').get_attribute("data-round") == "0"
        # 点满十捆一捆 -> 1捆4根
        _click(fr_pv, "pv-bundle")
        assert fr_pv.locator('[data-testid="pv-stage"]').get_attribute("data-tens") == "1"
        assert fr_pv.locator('[data-testid="pv-stage"]').get_attribute("data-ones") == "4"
        page.wait_for_timeout(1200)
        shot(page, shots_dir, "pv100-01-place-value-bundle-land.png")
        _click(fr_pv, "pv-check")
        # Round 1: init 1捆11根 -> 满十捆一捆变 2捆1根 -> 加 2 根变 23
        fr_pv.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _click(fr_pv, "pv-bundle")
        _click(fr_pv, "pv-add-one")
        _click(fr_pv, "pv-add-one")
        _click(fr_pv, "pv-check")
        # Round 2: read 35
        fr_pv.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        _assert_frame_no_overflow(fr_pv, "land-pv-read")
        _click(fr_pv, "choice-35")
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 2", timeout=20000)

        # 3) 新 100 以内两位数进位加竖式关：pv100-add100-02 (27+15=42, 38+26=64, 49+34=83)
        _wait_reward_clear(page)
        open_lesson(page, "pv100-add100-02", '[data-testid="stage-iframe"]')
        fr_add = active_frame(page, '[data-testid="vadd-stage"]')
        _assert_frame_no_overflow(fr_add, "land-vadd")
        # 点「凑十捆一捆（进位 +1）」验证小棒进位与竖式进位小 1 实时同步
        _click(fr_add, "btn-carry-bundle")
        assert fr_add.locator('[data-testid="sticks-panel"]').get_attribute("data-carried") == "1"
        assert fr_add.locator('[data-testid="carry-mark"]').get_attribute("data-active") == "1"
        shot(page, shots_dir, "pv100-02-vertical-add-carry-land.png")
        # 故意错答 32（忘加进位 1），验证进入错题本再改填 42 过关
        _fill_two_digit(fr_add, 32)
        page.wait_for_timeout(300)
        _click(fr_add, "ans-tens")
        _click(fr_add, "pad-4")
        _click(fr_add, "v-check")
        # Round 1: 38+26=64
        fr_add.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _fill_two_digit(fr_add, 64)
        # Round 2: 49+34=83
        fr_add.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        _fill_two_digit(fr_add, 83)
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 3", timeout=20000)

        # 4) 新 100 以内两位数退位减竖式关：pv100-sub100-02 (42-17=25, 53-28=25, 70-36=34)
        _wait_reward_clear(page)
        open_lesson(page, "pv100-sub100-02", '[data-testid="stage-iframe"]')
        fr_sub = active_frame(page, '[data-testid="vsub-stage"]')
        _assert_frame_no_overflow(fr_sub, "land-vsub")
        _click(fr_sub, "btn-borrow-unbundle")
        assert fr_sub.locator('[data-testid="sticks-panel"]').get_attribute("data-borrowed") == "1"
        assert fr_sub.locator('[data-testid="borrow-dot"]').get_attribute("data-active") == "1"
        shot(page, shots_dir, "pv100-03-vertical-sub-borrow-land.png")
        _fill_two_digit(fr_sub, 25)
        # Round 1: 53-28=25
        fr_sub.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _fill_two_digit(fr_sub, 25)
        # Round 2: 整十退位 70-36=34
        fr_sub.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        _click(fr_sub, "btn-borrow-unbundle")
        assert fr_sub.locator('[data-testid="borrow-dot"]').get_attribute("data-active") == "1"
        _fill_two_digit(fr_sub, 34)
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 4", timeout=20000)

        # 5) 新趣味竖式谜关：pv100-puzzle-01 (27+36=63, 52-18=34, 48+35=83)
        _wait_reward_clear(page)
        open_lesson(page, "pv100-puzzle-01", '[data-testid="stage-iframe"]')
        fr_puz = active_frame(page, '[data-testid="vpuzzle-stage"]')
        _assert_frame_no_overflow(fr_puz, "land-vpuzzle")
        _click(fr_puz, "btn-puzzle-hint")
        assert fr_puz.locator('[data-testid="carry-mark"]').get_attribute("data-active") == "1"
        # Round 0: blanks=["a_ones","b_tens"] -> 7, 3
        _click(fr_puz, "pad-7")
        _click(fr_puz, "pad-3")
        shot(page, shots_dir, "pv100-04-vertical-puzzle-land.png")
        _click(fr_puz, "v-check")
        # Round 1: 52-18=34, blanks=["a_ones","b_tens"] -> 2, 1
        fr_puz.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _click(fr_puz, "pad-2")
        _click(fr_puz, "pad-1")
        _click(fr_puz, "v-check")
        # Round 2: 48+35=83, blanks=["a_tens","b_ones"] -> 先个位 b_ones=5，再十位 a_tens=4
        fr_puz.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        _click(fr_puz, "pad-5")
        _click(fr_puz, "pad-4")
        _click(fr_puz, "v-check")
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 5", timeout=20000)

        # 6) 新两位数加减混合两步竖式关：pv100-chain-02 (45+28-19=54, 71-26+18=63, 54-18+29=65)
        _wait_reward_clear(page)
        open_lesson(page, "pv100-chain-02", '[data-testid="stage-iframe"]')
        fr_ch = active_frame(page, '[data-testid="vchain-stage"]')
        _assert_frame_no_overflow(fr_ch, "land-vchain")
        # Round 0: step1 45+28=73 -> step2 73-19=54
        _fill_two_digit(fr_ch, 73)
        fr_ch.wait_for_function("document.querySelector('[data-testid=\"vchain-stage\"]').dataset.step === '2'", timeout=6000)
        shot(page, shots_dir, "pv100-05-vertical-chain-land.png")
        _fill_two_digit(fr_ch, 54)
        # Round 1: 71-26=45 -> 45+18=63
        fr_ch.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _fill_two_digit(fr_ch, 45)
        fr_ch.wait_for_function("document.querySelector('[data-testid=\"vchain-stage\"]').dataset.step === '2'", timeout=6000)
        _fill_two_digit(fr_ch, 63)
        # Round 2: 54-18=36 -> 36+29=65
        fr_ch.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        _fill_two_digit(fr_ch, 36)
        fr_ch.wait_for_function("document.querySelector('[data-testid=\"vchain-stage\"]').dataset.step === '2'", timeout=6000)
        _fill_two_digit(fr_ch, 65)
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 6", timeout=20000)

        # 核对真实 SQLite 落库、错题本与 #713 通关主动通知
        st = get_state(page)
        pid = st["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars, wrong_count FROM results WHERE profile_id=? ORDER BY id", (pid,))
        done_ids = [r["lesson_id"] for r in rows]
        assert done_ids == [
            "island-tpl-count-bond",
            "pv100-num-01",
            "pv100-add100-02",
            "pv100-sub100-02",
            "pv100-puzzle-01",
            "pv100-chain-02",
        ]
        assert st["stars"] >= 10
        wb = db_rows(server["db_path"], "SELECT lesson_id, detail FROM wrong_items WHERE profile_id=?", (pid,))
        assert any(w["lesson_id"] == "pv100-add100-02" and json.loads(w["detail"]).get("reason") == "forgot_carry" for w in wb)

        notify_pushes = page.evaluate("window.__sdkNotifyPushes")
        assert len(notify_pushes) >= 5, f"#713 通关主动通知次数不足: {len(notify_pushes)}"
        assert any("pv100-puzzle-01" in json.dumps(p, ensure_ascii=False) or "竖式谜" in p["summary"] for p in notify_pushes)

        assert console_errors == [], f"存在 console error: {console_errors}"
        assert page_errors == [], f"存在未捕获异常: {page_errors}"
        assert server_5xx == [], f"存在 5xx 响应: {server_5xx}"
    finally:
        close_page(page)


def test_place_value_100_mobile_and_ipad_portrait_zero_overflow(server, browser, shots_dir):
    """手机窄屏 390×844 与 iPad 竖屏 768×1024 真实视口交互、零溢出与高清脱敏截图。"""
    # A. 手机窄屏 390×844
    page = open_page(browser, server, 390, 844, "pv100-mobile")
    _mock_local_voice_probe(page)
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])

        # 进位加竖式关在 390×844 手机屏下点凑十捆绑 + 零溢出 + 零遮挡
        open_lesson(page, "pv100-add100-02", '[data-testid="stage-iframe"]')
        fr_m1 = active_frame(page, '[data-testid="vadd-stage"]')
        page.wait_for_timeout(300)
        _click(fr_m1, "btn-carry-bundle")
        _assert_frame_no_overflow(fr_m1, "mobile-390x844-vadd")
        _assert_no_overlap(fr_m1, ".ops-bar", '[data-testid="sticks-panel"]', "mobile-vadd-ops-sticks")
        _assert_no_overlap(fr_m1, '[data-testid="vertical-board"]', '[data-testid="numpad"]', "mobile-vadd-board-pad")
        shot(page, shots_dir, "pv100-06-mobile-vertical-add.png")

        # 退位减竖式关在 390×844 手机屏下点拆捆借十 + 零溢出 + 零遮挡
        open_lesson(page, "pv100-sub100-02", '[data-testid="stage-iframe"]')
        fr_m2 = active_frame(page, '[data-testid="vsub-stage"]')
        page.wait_for_timeout(300)
        _click(fr_m2, "btn-borrow-unbundle")
        _assert_frame_no_overflow(fr_m2, "mobile-390x844-vsub")
        _assert_no_overlap(fr_m2, ".ops-bar", '[data-testid="sticks-panel"]', "mobile-vsub-ops-sticks")
        _assert_no_overlap(fr_m2, '[data-testid="vertical-board"]', '[data-testid="numpad"]', "mobile-vsub-board-pad")
        shot(page, shots_dir, "pv100-07-mobile-vertical-sub.png")

        # 竖式谜在 390×844 手机屏下零溢出 + 零遮挡
        open_lesson(page, "pv100-puzzle-01", '[data-testid="stage-iframe"]')
        fr_m3 = active_frame(page, '[data-testid="vpuzzle-stage"]')
        page.wait_for_timeout(300)
        _assert_frame_no_overflow(fr_m3, "mobile-390x844-vpuzzle")
        _assert_no_overlap(fr_m3, '[data-testid="vertical-board"]', '[data-testid="numpad"]', "mobile-vpuzzle-board-pad")

        assert console_errors == [] and page_errors == []
    finally:
        close_page(page)

    # B. iPad 竖屏 768×1024：比大小通关 + 零溢出
    page2 = open_page(browser, server, 768, 1024, "pv100-ipad-port")
    p2_errors: list[str] = []
    page2.on("pageerror", lambda e: p2_errors.append(str(e)))
    try:
        goto_ready(page2, server["base_url"])
        open_lesson(page2, "pv100-num-03", '[data-testid="stage-iframe"]')
        fr_cmp = active_frame(page2, '[data-testid="pv-stage"][data-mode="compare"]')
        page2.wait_for_timeout(300)
        assert_layout(page2, 768, 1024, "iPad 竖屏比大小")
        _assert_frame_no_overflow(fr_cmp, "ipad-portrait-compare")
        shot(page2, shots_dir, "pv100-08-ipad-portrait-compare.png")
        _click(fr_cmp, "cmp-gt")  # 42 > 38
        fr_cmp.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        _click(fr_cmp, "cmp-lt")  # 54 < 59
        fr_cmp.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        _click(fr_cmp, "cmp-eq")  # 67 = 67
        page2.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 1", timeout=20000)
        assert p2_errors == []
    finally:
        close_page(page2)


def test_place_value_100_logic_contract_and_xss_safety(server, browser):
    """验证核心进退位/竖式谜校验函数契约（用于反向变异守卫）与 XSS 注入纯文本防护。"""
    page = open_page(browser, server, 1024, 768, "pv100-logic-xss")
    try:
        page.goto(f"{server['base_url']}/templates/count_bond.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)

        # 1. 核心进退位与竖式谜纯逻辑校验
        res = page.evaluate("""() => {
          const L = window.__countBondLogic;
          return {
            pv_ok: L.checkPlaceValue(3, 4, 34, true),
            pv_unbundled: L.checkPlaceValue(2, 14, 34, true),
            add_ok: L.checkVerticalAdd(27, 15, "4", "2"),
            add_forgot_carry: L.checkVerticalAdd(27, 15, "3", "2"),
            sub_ok: L.checkVerticalSub(42, 17, "2", "5"),
            sub_forgot_borrow: L.checkVerticalSub(42, 17, "3", "5"),
            sub_zero_tens_ok: L.checkVerticalSub(13, 5, "", "8"),
            puz_ok: L.checkVerticalPuzzle("+", 27, 36, ["a_ones", "b_tens"], {a_ones: "7", b_tens: "3"}),
            puz_wrong: L.checkVerticalPuzzle("+", 27, 36, ["a_ones", "b_tens"], {a_ones: "7", b_tens: "4"}),
            puz_lead_zero: L.checkVerticalPuzzle("+", 27, 36, ["a_tens", "b_ones"], {a_tens: "0", b_ones: "6"}),
          };
        }""")
        assert res["pv_ok"]["ok"] is True
        assert res["pv_unbundled"]["ok"] is False and res["pv_unbundled"]["reason"] == "need_bundle"
        assert res["add_ok"]["ok"] is True and res["add_ok"]["carry"] == 1
        assert res["add_forgot_carry"]["ok"] is False and res["add_forgot_carry"]["reason"] == "forgot_carry"
        assert res["sub_ok"]["ok"] is True and res["sub_ok"]["borrow"] == 1
        assert res["sub_forgot_borrow"]["ok"] is False and res["sub_forgot_borrow"]["reason"] == "forgot_borrow"
        assert res["sub_zero_tens_ok"]["ok"] is True
        assert res["puz_ok"]["ok"] is True
        assert res["puz_wrong"]["ok"] is False
        assert res["puz_lead_zero"]["ok"] is False and res["puz_lead_zero"]["reason"] == "leading_zero"

        # 2. XSS 注入安全校验（title / prompt / hint）
        evil = '<img src=x onerror="window.__pv100Xss=1">竖式谜'
        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {
                "title": evil[:30],
                "rounds": [
                    {
                        "type": "vertical_puzzle",
                        "mode": "mystery",
                        "op": "+",
                        "a": 27,
                        "b": 36,
                        "blanks": ["a_ones", "b_tens"],
                        "prompt": evil,
                        "hint": evil,
                    }
                ],
            },
        )
        page.wait_for_timeout(350)
        assert page.locator("img").count() == 0
        assert page.evaluate("window.__pv100Xss") is None
        assert page.locator('[data-testid="prompt"]').inner_text() == evil
    finally:
        close_page(page)
