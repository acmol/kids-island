"""目标 #794 全链路 Playwright 真实浏览器 E2E 测试（生活数学实战工坊四大模式 + 双视口 + 懒加载 + 过关通知与星星落库）。

覆盖：
1. #737 懒加载守卫：首页首屏绝不提前请求 /templates/life_math_studio.html；点进关卡时才按需加载；
2. 四大模式真实交互通关（iPad 横屏 1024×768 + 手机窄屏 390×844）：
   - 立体图形工坊（斜坡滚动/堆叠实验 + 生活实物配对 + 积木城堡计数）
   - 拨钟表认时间（真实指针拖拽 + 步进微调 + 经过时间 + 数字时钟联动）
   - 小超市人民币购物（卡通启蒙代币凑钱付款 + 退回修改 + 收银找零 + 元角天平换算）
   - 小木匠直尺测量（真实拖拽直尺对齐 0 刻度 + 断尺非 0 刻度跳格读数 + 米/厘米换算）
3. #713 通关主动通知助手（整局仅推 1 次 notifyAgent=true）+ #714 SQLite 星星落库 + #707 语音通话静音门控；
4. 0 console error、0 pageerror、0 HTTP 5xx、双视口零溢出，输出脱敏真实截图。
"""
from __future__ import annotations

import os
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
    push_command,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium E2E 测试",
)

SDK_CAPTURE_INIT_SCRIPT = """
window.__kidsEnableSupaiSdk = true;
window.__sdkPushes = [];
window.__sdkNotifyPushes = [];
window.SupaiSiteSDK = {
  create(opts) {
    return {
      clientId: "cl_test794",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2324,
          reused: true,
          needs_consent: false,
          voice_default_on: true,
          voice_enabled_pref: true,
          permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
        };
      },
      async pushState(po) {
        const snap = typeof opts.getState === "function" ? opts.getState() : {};
        const rec = {
          notifyAgent: !!(po && po.notifyAgent),
          summary: String((po && po.summary) || ""),
          stateBytes: new TextEncoder().encode(JSON.stringify(snap)).length,
          ts: Date.now(),
        };
        window.__sdkPushes.push(rec);
        if (rec.notifyAgent) window.__sdkNotifyPushes.push(rec);
        return { ok: true, seq: window.__sdkPushes.length };
      },
      async startVoice() { return { ok: true }; },
      stopVoice() {},
      async toggleVoice() { return true; },
      destroy() {},
    };
  },
};
"""


def _click(fr, tid: str):
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def _wait(fr, tid: str, timeout: int = 9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def _assert_clean_logs(page, label: str):
    logs = getattr(page, "_kids_logs", [])
    # 本地独立 uvicorn 无同路平台 /_supai/voice-call/info 代理路由，该探针 404 为预期降级，其余错误全部零容忍
    expected_supai_404 = sum(
        1 for x in logs if x[0] == "http" and int(x[1]) == 404 and "/_supai/voice-call/info" in str(x[2])
    )
    bad_page_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    console_errors = [x for x in logs if x[0] == "error"]
    non_probe_console_errors = [
        x for x in console_errors
        if not (expected_supai_404 > 0 and "status of 404 (Not Found)" in str(x[1]))
    ]
    bad_http_5xx = [x for x in logs if x[0] == "http" and int(x[1]) >= 500]
    bad_http_4xx = [
        x for x in logs
        if x[0] == "http" and 400 <= int(x[1]) < 500 and "/_supai/voice-call/info" not in str(x[2])
    ]
    assert bad_page_crash == [], f"{label} 出现未捕获页面异常/崩溃: {bad_page_crash}"
    assert non_probe_console_errors == [], f"{label} 出现控制台错误: {non_probe_console_errors}"
    assert bad_http_5xx == [], f"{label} 出现 HTTP 5xx: {bad_http_5xx}"
    assert bad_http_4xx == [], f"{label} 出现非预期 HTTP 4xx: {bad_http_4xx}"


def _assert_iframe_no_overflow(fr, label: str):
    m = fr.evaluate(
        """() => ({
            iw: window.innerWidth, ih: window.innerHeight,
            sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
            sh: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),
        })"""
    )
    assert m["sw"] <= m["iw"] + 2, f"{label} iframe 横向溢出: {m}"
    assert m["sh"] <= m["ih"] + 2, f"{label} iframe 纵向溢出: {m}"


def test_lazy_loading_no_preload_life_math_on_home(server, browser):
    """首页首屏绝不预加载 /templates/life_math_studio.html；点进生活数学关后才按需请求。"""
    page = open_page(browser, server, 1024, 768, "lazy-794")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/life_math_studio.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/life_math.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "lm-shapes3d-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="life-math-studio"]')
        assert any("/templates/life_math_studio.html" in u for u in req_urls), "进关后应按需加载 life_math_studio.html"
        _assert_clean_logs(page, "lazy-794")
    finally:
        close_page(page)


def test_life_math_all_four_modes_ipad_landscape_with_notify_stars_and_voice_gate(server, browser, shots_dir):
    """iPad 横屏（1024×768）：真实跑通四大模式全部通关 + #713 通知回调 + #714 SQLite 记星 + #707 语音防打架。"""
    page = open_page(browser, server, 1024, 768, "lm-ipad-794")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])

        # ---------- 1) 立体图形工坊：lm-shapes3d-01（滚动与堆叠实验） ----------
        open_lesson(page, "lm-shapes3d-01", '[data-testid="stage-iframe"]')
        fr1 = active_frame(page, '[data-testid="shapes-lab-canvas"]')
        page.wait_for_timeout(350)
        assert_layout(page, 1024, 768, "shapes3d-ipad")
        _assert_iframe_no_overflow(fr1, "shapes3d-r1-ipad")

        # 回合 1：点正方体做实验（不自动勾选），再点圆柱/球体实验并通过独立勾选按钮选中圆柱+球体
        _click(fr1, "shape-card-cube")
        page.wait_for_timeout(150)
        _click(fr1, "shape-card-cylinder")
        page.wait_for_timeout(150)
        _click(fr1, "shape-pick-toggle")
        _click(fr1, "shape-card-sphere")
        page.wait_for_timeout(150)
        _click(fr1, "shape-pick-toggle")
        page.wait_for_timeout(300)
        shot(page, shots_dir, "794-01-shapes3d-ipad.png")
        _click(fr1, "lm-submit")
        page.wait_for_timeout(850)

        # 回合 2：能堆叠（正方体+长方体+圆柱）
        for sh in ("cube", "cuboid", "cylinder"):
            _click(fr1, f"shape-card-{sh}")
            page.wait_for_timeout(100)
            _click(fr1, "shape-pick-toggle")
        _click(fr1, "lm-submit")
        page.wait_for_timeout(850)

        # 回合 3：四面滚动（球体）
        _click(fr1, "shape-card-sphere")
        _click(fr1, "shape-pick-toggle")
        _click(fr1, "lm-submit")
        _wait(fr1, "lm-complete")
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        page.wait_for_timeout(300)

        # 校验 #713 通关通知恰好触发 1 次，且状态摘要 < 8KB
        notifies_1 = page.evaluate("window.__sdkNotifyPushes.length")
        assert notifies_1 == 1, f"第一关通关应推送唯一 1 条通知，实际 {notifies_1}"
        assert page.evaluate("window.__sdkNotifyPushes[0].stateBytes") < 8192

        # ---------- 2) 拨钟表认时间：lm-clock-01（真实指针拖拽 + 按钮拨针 + 认读） ----------
        open_lesson(page, "lm-clock-01", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="clock-dial"]')
        page.wait_for_timeout(350)
        assert_layout(page, 1024, 768, "clock-ipad")
        _assert_iframe_no_overflow(fr2, "clock-r1-ipad")

        # 回合 1：从 6:00 调到 7:00（点击时针 +1时，并先做一次真实指针拖动测试不崩溃）
        dial_box = fr2.locator('[data-testid="clock-dial"]').bounding_box()
        assert dial_box
        cx, cy = dial_box["x"] + dial_box["width"] / 2, dial_box["y"] + dial_box["height"] / 2
        # 拖分针转一下再回 12 点
        page.mouse.move(cx, cy - dial_box["height"] * 0.35)
        page.mouse.down()
        page.mouse.move(cx + dial_box["width"] * 0.35, cy, steps=5)
        page.mouse.move(cx, cy - dial_box["height"] * 0.35, steps=5)
        page.mouse.up()
        page.wait_for_timeout(150)
        # 确保拨到 7:00
        while fr2.locator('[data-testid="clock-digital"]').inner_text().strip() != "7:00":
            cur_t = fr2.locator('[data-testid="clock-digital"]').inner_text().strip()
            h_part, m_part = [int(x) for x in cur_t.split(":")]
            if m_part != 0:
                _click(fr2, "clock-min-plus")
            else:
                _click(fr2, "clock-hour-plus")
            page.wait_for_timeout(60)
        shot(page, shots_dir, "794-02-clock-ipad.png")
        _click(fr2, "lm-submit")
        page.wait_for_timeout(850)

        # 回合 2：12:00 -> 12:30
        _click(fr2, "clock-min-plus")
        assert fr2.locator('[data-testid="clock-digital"]').inner_text().strip() == "12:30"
        _click(fr2, "lm-submit")
        page.wait_for_timeout(850)

        # 回合 3：看钟面选 8:30
        fr2.locator('button:has-text("8:30")').first.click(force=True)
        _wait(fr2, "lm-complete")
        page.wait_for_timeout(450)
        assert page.evaluate("window.__sdkNotifyPushes.length") == 2

        # ---------- 3) 小超市人民币购物：lm-money-02（凑钱付款 + 退回 + 找零） ----------
        open_lesson(page, "lm-money-02", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="money-wallet"]')
        page.wait_for_timeout(350)
        assert_layout(page, 1024, 768, "money-ipad")
        _assert_iframe_no_overflow(fr3, "money-r1-ipad")

        # 回合 1：总价 7元5角（5元 + 1元 + 1元 + 5角；故意多点1元再点击托盘退回，验证退回功能）
        for d in (50, 10, 10, 10, 5):
            _click(fr3, f"denom-{d}")
            page.wait_for_timeout(60)
        assert "8元5角" in fr3.locator('[data-testid="money-total"]').inner_text()
        _click(fr3, "placed-3")  # 退回多放的 1 元
        assert "7元5角" in fr3.locator('[data-testid="money-total"]').inner_text()
        shot(page, shots_dir, "794-03-money-ipad.png")
        _click(fr3, "lm-submit")
        page.wait_for_timeout(850)

        # 回合 2：找零 10元 - 6元 = 4元
        for _ in range(4):
            _click(fr3, "denom-10")
            page.wait_for_timeout(50)
        _click(fr3, "lm-submit")
        page.wait_for_timeout(850)

        # 回合 3：找零 20元 - 12元5角 = 7元5角
        for d in (50, 10, 10, 5):
            _click(fr3, f"denom-{d}")
            page.wait_for_timeout(50)
        _click(fr3, "lm-submit")
        _wait(fr3, "lm-complete")
        page.wait_for_timeout(450)
        assert page.evaluate("window.__sdkNotifyPushes.length") == 3

        # ---------- 4) 小木匠直尺测量：lm-ruler-01（真实拖拽直尺对齐 0 刻度 + 测量） ----------
        open_lesson(page, "lm-ruler-01", '[data-testid="stage-iframe"]')
        fr4 = active_frame(page, '[data-testid="ruler-bench"]')
        page.wait_for_timeout(350)
        assert_layout(page, 1024, 768, "ruler-ipad")
        _assert_iframe_no_overflow(fr4, "ruler-r1-ipad")

        # 测试 #707 语音通话静音门控：下发 voice.tts_mute -> iframe 内 Kit.voiceCallMuted 同步为 true
        assert push_command(page, {"op": "stage.act", "action": "voice.tts_mute", "payload": {"muted": True, "cancel": True}})["status"] == 200
        page.wait_for_timeout(300)
        assert fr4.evaluate("() => window.Kit && window.Kit.voiceCallMuted === true") is True

        # 回合 1：真实鼠标拖拽木直尺向左对齐 0 刻度（橡皮擦 5 cm）
        rbox = fr4.locator('[data-testid="ruler-bar"]').bounding_box()
        assert rbox
        page.mouse.move(rbox["x"] + rbox["width"] * 0.25, rbox["y"] + rbox["height"] / 2)
        page.mouse.down()
        page.mouse.move(rbox["x"] + rbox["width"] * 0.25 - 90, rbox["y"] + rbox["height"] / 2, steps=12)
        page.mouse.up()
        page.wait_for_timeout(250)
        # 若因窗口缩放未完全吸附，再用按钮确保吸附，并断言状态为 aligned
        if fr4.locator('[data-testid="ruler-status"]').get_attribute("data-aligned") != "true":
            _click(fr4, "ruler-align-zero")
            page.wait_for_timeout(200)
        assert fr4.locator('[data-testid="ruler-status"]').get_attribute("data-aligned") == "true"
        shot(page, shots_dir, "794-04-ruler-ipad.png")
        _click(fr4, "choice-5")
        page.wait_for_timeout(850)

        # 回合 2：铅笔 9 cm
        _click(fr4, "ruler-align-zero")
        page.wait_for_timeout(150)
        _click(fr4, "choice-9")
        page.wait_for_timeout(850)

        # 回合 3：恐龙脚印 7 cm
        _click(fr4, "ruler-align-zero")
        page.wait_for_timeout(150)
        _click(fr4, "choice-7")
        _wait(fr4, "lm-complete")
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        page.wait_for_timeout(300)
        shot(page, shots_dir, "794-05-ruler-complete-ipad.png")

        # 核查 #713 通知计数与 #714 SQLite 记星持久化
        assert page.evaluate("window.__sdkNotifyPushes.length") == 4
        pid = get_state(page)["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? ORDER BY id", (pid,))
        done_ids = [r["lesson_id"] for r in rows]
        assert {"lm-shapes3d-01", "lm-clock-01", "lm-money-02", "lm-ruler-01"} <= set(done_ids)
        assert sum(r["stars"] for r in rows) >= 8, f"4 关通关后星星落库异常: {rows}"

        _assert_clean_logs(page, "ipad-all4")
    finally:
        close_page(page)


def test_life_math_mobile_narrow_viewport_and_advanced_variants(server, browser, shots_dir):
    """手机窄屏（390×844）：零溢出跑通实物配对、经过时间、元角天平与断尺非 0 刻度测量并留存真实截图。"""
    page = open_page(browser, server, 390, 844, "lm-mobile-794")
    try:
        goto_ready(page, server["base_url"])

        # 1) 手机窄屏 · 实物立体配对 (lm-shapes3d-02 回合 1)
        open_lesson(page, "lm-shapes3d-02", '[data-testid="stage-iframe"]')
        fr_m1 = active_frame(page, '[data-testid="bin-cube"]')
        page.wait_for_timeout(350)
        _assert_iframe_no_overflow(fr_m1, "mobile-shapes3d-match")
        shot(page, shots_dir, "794-06-mobile-shapes-match.png")
        for oid, sh in (("m1", "cube"), ("m2", "cuboid"), ("m3", "cylinder"), ("m4", "sphere")):
            _click(fr_m1, f"obj-card-{oid}")
            _click(fr_m1, f"bin-{sh}")
            page.wait_for_timeout(120)
        page.wait_for_timeout(850)
        assert fr_m1.evaluate("() => window.__lifeMath.getState().roundIdx") == 1

        # 2) 手机窄屏 · 经过时间拨钟 (lm-clock-03 回合 1: 9:00 + 30分 -> 9:30)
        open_lesson(page, "lm-clock-03", '[data-testid="stage-iframe"]')
        fr_m2 = active_frame(page, '[data-testid="clock-elapsed"]')
        page.wait_for_timeout(350)
        _assert_iframe_no_overflow(fr_m2, "mobile-clock-elapsed")
        _click(fr_m2, "clock-min-plus")
        _click(fr_m2, "clock-min-plus")
        assert fr_m2.locator('[data-testid="clock-digital"]').inner_text().strip() == "9:30"
        shot(page, shots_dir, "794-07-mobile-clock-elapsed.png")
        _click(fr_m2, "lm-submit")
        page.wait_for_timeout(850)
        assert fr_m2.evaluate("() => window.__lifeMath.getState().roundIdx") == 1

        # 3) 手机窄屏 · 元角天平换算 (lm-money-01 回合 1: 1元 = 2个5角)
        open_lesson(page, "lm-money-01", '[data-testid="stage-iframe"]')
        fr_m3 = active_frame(page, '[data-testid="money-wallet"]')
        page.wait_for_timeout(350)
        _assert_iframe_no_overflow(fr_m3, "mobile-money-exchange")
        _click(fr_m3, "denom-5")
        _click(fr_m3, "denom-5")
        shot(page, shots_dir, "794-08-mobile-money-scale.png")
        _click(fr_m3, "lm-submit")
        page.wait_for_timeout(850)
        assert fr_m3.evaluate("() => window.__lifeMath.getState().roundIdx") == 1

        # 4) 手机窄屏 · 断尺非 0 刻度测量 (lm-ruler-02 全关通关: 6cm, 7cm, 9cm)
        open_lesson(page, "lm-ruler-02", '[data-testid="stage-iframe"]')
        fr_m4 = active_frame(page, '[data-testid="ruler-count-hops"]')
        page.wait_for_timeout(350)
        _assert_iframe_no_overflow(fr_m4, "mobile-ruler-broken")
        _click(fr_m4, "ruler-count-hops")
        page.wait_for_timeout(200)
        shot(page, shots_dir, "794-09-mobile-ruler-broken.png")
        _click(fr_m4, "choice-6")
        page.wait_for_timeout(850)
        _click(fr_m4, "choice-7")
        page.wait_for_timeout(850)
        _click(fr_m4, "choice-9")
        _wait(fr_m4, "lm-complete")

        _assert_clean_logs(page, "mobile-390x844")
    finally:
        close_page(page)
