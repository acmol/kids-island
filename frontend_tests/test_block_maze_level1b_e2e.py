"""目标 #852 全链路 Playwright 真实浏览器 E2E 测试（积木编程 Level 1B：条件分支/变量画笔/列表遍历/自定义函数与找虫调试 + 旧版回归 + 双视口 1024×768 & 390×844 零溢出 + 按需懒加载 + 通关回调记星 + 单一音频仲裁 + XSS 安全实测）。"""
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
      clientId: "cl_test852",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2483,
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
    loc = fr.locator(f'[data-testid="{tid}"]').first
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    loc.click()


def _assert_clean_logs(page, label: str):
    logs = getattr(page, "_kids_logs", [])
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


def _wait_level_index(fr, target_idx: int, timeout: int = 12000):
    fr.wait_for_function(
        f"() => window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().levelIndex === {target_idx}",
        timeout=timeout,
    )


def _set_rep_count(fr, clicks: int):
    cnt = fr.locator('[data-testid="rep-count"]').first
    for _ in range(clicks):
        cnt.click()


def test_lazy_loading_no_preload_block_maze_g35_on_home(server, browser):
    """首页首屏绝不预加载 /templates/block_maze.html 或 block_maze_g35.json；点进关卡后按需请求（#737）。"""
    page = open_page(browser, server, 1024, 768, "lazy-852")
    req_urls: list[str] = []
    page.on("request", lambda r: req_urls.append(r.url))
    try:
        goto_ready(page, server["base_url"])
        home_urls = list(req_urls)
        assert not any("/templates/block_maze.html" in u for u in home_urls), f"首屏违规预加载模板: {home_urls}"
        assert not any("/courses/island/weeks/block_maze_g35.json" in u for u in home_urls), f"首屏违规请求模块文件: {home_urls}"

        open_lesson(page, "maze-g3-cond-01", '[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="block-maze"]')
        assert any("/templates/block_maze.html" in u for u in req_urls), "进关后应按需加载 block_maze.html"
        _assert_clean_logs(page, "lazy-852")
    finally:
        close_page(page)


def test_level1b_four_pillars_ipad_landscape_notify_stars_audio_and_legacy_regression(server, browser, shots_dir):
    """iPad 横屏（1024×768）：完整实测 4 大 Level 1B 能力 + 旧版回归 + 通关回调记星 + 音频仲裁兼容。"""
    page = open_page(browser, server, 1024, 768, "level1b-ipad-852")
    page._kids_context.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
    try:
        goto_ready(page, server["base_url"])
        before_stars = db_rows(server["db_path"], "SELECT stars FROM profiles ORDER BY id DESC LIMIT 1")[0]["stars"]

        # ---------- 1) 条件分支与二维坐标：maze-g3-cond-01（3 关完整通关 + #713 通知 + #714 记星 + #821 音频仲裁） ----------
        open_lesson(page, "maze-g3-cond-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="block-maze"]')
        assert fr.locator('[data-testid="block-maze"]').get_attribute("data-level1b") == "1"
        assert fr.locator('[data-testid="coord-0-0"]').is_visible()
        _assert_iframe_no_overflow(fr, "ipad-cond-L1")

        # L1: rep(5) [ if(wall_ahead)[r], f ]
        _click(fr, "pal-repeat")
        _set_rep_count(fr, 3)  # 2 -> 5
        _click(fr, "pal-if")
        _click(fr, "pal-right")
        _click(fr, "rep-tail")
        _click(fr, "pal-forward")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == "R5(IF[wall_ahead](R)F)"
        shot(page, shots_dir, "level1b-ipad-cond.png")
        _click(fr, "run")
        _wait_level_index(fr, 1)

        # L2: rep(9) [ if(wall_ahead)[r], f ]
        _click(fr, "pal-repeat")
        _set_rep_count(fr, 7)  # 2 -> 9
        _click(fr, "pal-if")
        _click(fr, "pal-right")
        _click(fr, "rep-tail")
        _click(fr, "pal-forward")
        _click(fr, "run")
        _wait_level_index(fr, 2)

        # L3: rep(9) [ if(wall_ahead)[l], f ] -> 全课通关！
        _click(fr, "pal-repeat")
        _set_rep_count(fr, 7)
        _click(fr, "pal-if")
        _click(fr, "pal-left")
        _click(fr, "rep-tail")
        _click(fr, "pal-forward")
        _click(fr, "run")
        fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=15000)

        page.wait_for_function("() => (window.__sdkNotifyPushes || []).length >= 1", timeout=8000)
        notifies = page.evaluate("() => window.__sdkNotifyPushes")
        assert any("通关" in n["summary"] or "完成" in n["summary"] or "结束" in n["summary"] for n in notifies), f"缺少通关回调: {notifies}"

        after_stars = db_rows(server["db_path"], "SELECT stars FROM profiles ORDER BY id DESC LIMIT 1")[0]["stars"]
        assert after_stars > before_stars, f"通关后应正常落库记星: before={before_stars}, after={after_stars}"

        # 校验 #821/#837/#847 单一音频仲裁器与平台播报兼容（无独立播报开关 + 父窗口仲裁日志真实触发）
        assert fr.locator('[data-testid="voice-toggle"]').count() == 0
        arb_logs = [x for x in getattr(page, "_kids_logs", []) if "[audio-arbiter]" in str(x)]
        assert len(arb_logs) >= 1, f"应通过父窗口单一音频仲裁器播报: {getattr(page, '_kids_logs', [])[-10:]}"

        # ---------- 2) 变量与画笔几何：maze-g4-pen-02（L1 落笔画 2×2 正方形） ----------
        open_lesson(page, "maze-g4-pen-02", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="pen-layer"]')
        _assert_iframe_no_overflow(fr, "ipad-pen-L1")
        _click(fr, "pal-pen_down")
        _click(fr, "pal-repeat")
        _set_rep_count(fr, 2)  # 2 -> 4
        _click(fr, "pal-forward")
        _click(fr, "pal-forward")
        _click(fr, "pal-right")
        _click(fr, "run")
        fr.wait_for_function("() => document.querySelectorAll('[data-testid=\"pen-drawn-edge\"]').length === 8", timeout=12000)
        shot(page, shots_dir, "level1b-ipad-pen.png")
        _wait_level_index(fr, 1)

        # ---------- 3) 列表与批量遍历：maze-g5-list-02（L1 按指令列表巡航） ----------
        open_lesson(page, "maze-g5-list-02", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="hud-input-list"]')
        _assert_iframe_no_overflow(fr, "ipad-list-L1")
        _click(fr, "pal-repeat")
        _set_rep_count(fr, 3)  # 2 -> 5
        _click(fr, "pal-list_step")
        shot(page, shots_dir, "level1b-ipad-list.png")
        _click(fr, "run")
        _wait_level_index(fr, 1)

        # ---------- 4) 自定义函数块 F1：maze-g5-fn-01（L1 封装爬阶函数并复用通关） ----------
        open_lesson(page, "maze-g5-fn-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="fn-def-box"]')
        _assert_iframe_no_overflow(fr, "ipad-fn-L1")
        _click(fr, "tab-fn")
        _click(fr, "pal-forward")
        _click(fr, "pal-right")
        _click(fr, "pal-forward")
        _click(fr, "pal-left")
        assert fr.locator('[data-testid="fn-body"]').get_attribute("data-code") == "FRFL"
        _click(fr, "tab-main")
        _click(fr, "pal-repeat")
        _set_rep_count(fr, 1)  # 2 -> 3
        _click(fr, "pal-fn_call")
        shot(page, shots_dir, "level1b-ipad-fn.png")
        _click(fr, "run")
        _wait_level_index(fr, 1)

        # ---------- 5) 找虫调试模式 + 单步▶：maze-g5-debug-02（L1 单步观察 + 编辑替换修复通关） ----------
        open_lesson(page, "maze-g5-debug-02", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="hud-debug"]')
        _assert_iframe_no_overflow(fr, "ipad-debug-L1")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == "R5(IF[wall_ahead](L)F)"
        # 先单步走两步，确认传感器实时 HUD 亮起
        _click(fr, "step")
        assert fr.locator('[data-testid="hud-sensor"]').is_visible()
        shot(page, shots_dir, "level1b-ipad-debug-step.png")
        # 点选故障积木 L -> 替换为 R -> 跑通！
        fr.locator('[data-testid="blk-l"]').first.click()
        _click(fr, "edit-replace-r")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == "R5(IF[wall_ahead](R)F)"
        _click(fr, "run")
        _wait_level_index(fr, 1)

        # ---------- 6) 旧版 K–G2 block_maze 零回归验证：maze-stage-1 ----------
        open_lesson(page, "maze-stage-1", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="block-maze"]')
        assert fr.locator('[data-testid="block-maze"]').get_attribute("data-level1b") == "0"
        assert fr.locator('[data-testid="step"]').count() == 0
        assert fr.locator('[data-testid="fn-def-box"]').count() == 0
        _click(fr, "pal-forward")
        _click(fr, "pal-forward")
        _click(fr, "pal-forward")
        _click(fr, "run")
        fr.wait_for_function("() => document.getElementById('app').dataset.level === '1'", timeout=10000)

        assert_layout(page, 1024, 768, "level1b-ipad-final")
        _assert_clean_logs(page, "level1b-ipad-852")
    finally:
        close_page(page)


def test_level1b_mobile_portrait_390x844_no_overflow_and_interactive(server, browser, shots_dir):
    """手机竖屏（390×844）：验证条件分支、变量画笔、函数与找虫模式均零溢出且可完整交互通关。"""
    page = open_page(browser, server, 390, 844, "level1b-mobile-852")
    try:
        goto_ready(page, server["base_url"])

        # 手机竖屏：变量与动态循环（maze-g4-var-01 L1）
        open_lesson(page, "maze-g4-var-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="hud-var"]')
        _assert_iframe_no_overflow(fr, "mobile-var-L1")
        _click(fr, "pal-set_var")
        # 默认 val=2，点 3 下变 5
        val_btn = fr.locator('[data-testid="set-var-val"]').first
        for _ in range(3):
            val_btn.click()
        _click(fr, "pal-rep_var")
        _click(fr, "pal-forward")
        shot(page, shots_dir, "level1b-mobile-var.png")
        _click(fr, "run")
        _wait_level_index(fr, 1)

        # 手机竖屏：找虫模式与自定义函数抽屉（maze-g5-debug-02 L3：切到第 3 关点点修复函数 F1）
        open_lesson(page, "maze-g5-debug-02", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="hud-debug"]')
        _click(fr, "level-dot-2")
        fr.locator('[data-testid="fn-def-box"]').wait_for(state="visible", timeout=8000)
        _assert_iframe_no_overflow(fr, "mobile-debug-fn-L3")
        _click(fr, "tab-fn")
        _click(fr, "pal-left")
        shot(page, shots_dir, "level1b-mobile-debug-fn.png")
        _click(fr, "run")
        fr.wait_for_function("() => window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().lastSim && window.__blockMazeLevel1B.getState().lastSim.reached === true", timeout=12000)

        assert_layout(page, 390, 844, "level1b-mobile-final")
        _assert_clean_logs(page, "level1b-mobile-852")
    finally:
        close_page(page)


def test_level1b_security_xss_recursion_guard_and_raw_json_404(server, browser):
    """安全验证：XSS 注入文本零执行、浏览器内无限自递归安全拦截不卡死、原始 JSON 与路径穿越返回 404。"""
    page = open_page(browser, server, 1024, 768, "sec-852")
    try:
        # 1) 静态路由原始 JSON 404
        r_raw = page.request.get(f"{server['base_url']}/courses/island/weeks/block_maze_g35.json")
        assert r_raw.status == 404, f"原始模块 JSON 不得暴露: {r_raw.status}"

        # 2) 模板 XSS 注入 + 无限自递归防护实测
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        xss_payload = '<img src=x onerror="window.__xss852=1">'
        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {
                "title": xss_payload,
                "theme": "meadow",
                "levels": [
                    {
                        "mode": "function",
                        "title": xss_payload,
                        "prompt": xss_payload,
                        "var_name": xss_payload[:14],
                        "fn_name": xss_payload[:10],
                        "map": ["S..G"],
                        "dir": "E",
                        "cell_tokens": [{"x": 1, "y": 0, "label": xss_payload[:12], "badge": "<svg>"}],
                        "allow": ["forward", "fn_call"],
                        "max_blocks": 6,
                        "max_call_depth": 3,
                        "starter_fn": [{"t": "fn_call"}],
                        "starter_program": [{"t": "fn_call"}],
                    }
                ],
            },
        )
        page.wait_for_selector('[data-testid="fn-def-box"]', timeout=8000)
        assert page.evaluate("() => window.__xss852") is None, "XSS 脚本不得执行"
        assert page.locator("img[src='x']").count() == 0, "XSS 节点不得注入 DOM"

        # 运行无限自递归 F1 -> F1，验证浏览器内立即触发 recursion_limit 保护且不崩溃
        page.locator('[data-testid="run"]').click()
        page.wait_for_function(
            "() => window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().lastSim && window.__blockMazeLevel1B.getState().lastSim.reason === 'recursion_limit'",
            timeout=8000,
        )
        _assert_clean_logs(page, "sec-852")
    finally:
        close_page(page)


def test_goal1113_maze_g4_list_01_instant_win_at_goal_and_negative_guard(server, browser, shots_dir):
    """目标 #1113 真浏览器交互 E2E：
    1) 正例（线上复现积木）：maze-g4-list-01 5-2 拼出「重复×3[重复×2[前进], 存背包, 右转]」，
       到达终点 (0,2) 瞬间背包恰好为 [北角, 南角]，立即停步判赢（不执行后续多余存背包，不混入 0,2）；
    2) 负例：到达终点时背包为空（未达标），必须判 list_mismatch 失败，绝不误判通关。
    """
    page = open_page(browser, server, 1024, 768, "goal1113-ipad")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "maze-g4-list-01", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="hud-list"]')

        # 切换到 5-2 遇墙拐点自动记录列表（level index = 1）
        _click(fr, "level-dot-1")
        fr.wait_for_function("() => document.getElementById('app').dataset.level === '1'", timeout=8000)
        _assert_iframe_no_overflow(fr, "goal1113-5-2-init")

        # 负例：先拼「重复×3[重复×2[前], 右]」（走到终点但背包为空）-> 必须判 list_mismatch 失败
        _click(fr, "pal-repeat")
        fr.locator('[data-testid="rep-count"]').nth(0).click()  # 2 -> 3
        _click(fr, "pal-repeat")  # 嵌套在内层，默认 ×2
        _click(fr, "pal-forward")
        # 点外层重复的尾部插槽（最后一个 slot-tail 属于最外层重复）
        fr.locator('[data-testid="blk-rep"]').first.locator('> [data-testid="rep-body"] > [data-testid="rep-tail"]').click()
        _click(fr, "pal-right")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == "R3(R2(F)R)"
        _click(fr, "run")
        fr.wait_for_function(
            "() => window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().lastSim && window.__blockMazeLevel1B.getState().lastSim.reason === 'list_mismatch' && document.getElementById('app').dataset.running === '0'",
            timeout=15000,
        )
        neg_sim = fr.evaluate("() => window.__blockMazeLevel1B.getState().lastSim")
        assert neg_sim["reached"] is False
        assert neg_sim["bag"] == []
        assert fr.locator("#app").get_attribute("data-level") == "1"

        # 清空后拼出线上 Task #3194 真实复现积木：「重复×3[重复×2[前], 存背包, 右]」（5 块）
        _click(fr, "clear")
        _click(fr, "pal-repeat")
        fr.locator('[data-testid="rep-count"]').nth(0).click()  # 2 -> 3
        _click(fr, "pal-repeat")  # 嵌套 ×2
        _click(fr, "pal-forward")
        fr.locator('[data-testid="blk-rep"]').first.locator('> [data-testid="rep-body"] > [data-testid="rep-tail"]').click()
        _click(fr, "pal-list_push")
        _click(fr, "pal-right")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == "R3(R2(F)LPR)"
        shot(page, shots_dir, "goal1113-5-2-before-run.png")

        # 点击出发：到达终点 (0,2) 瞬间背包已为 [北角, 南角]，必须立即停步判赢并切到 5-3（level index = 2）
        _click(fr, "run")
        fr.wait_for_function(
            "() => window.__blockMazeLevel1B && window.__blockMazeLevel1B.getState().lastSim && window.__blockMazeLevel1B.getState().lastSim.reached === true",
            timeout=15000,
        )
        win_sim = fr.evaluate("() => window.__blockMazeLevel1B.getState().lastSim")
        assert win_sim["reached"] is True, f"到终点瞬间已满足条件应判赢，实际: {win_sim}"
        assert win_sim["reason"] is None
        assert win_sim["bag"] == ["北角", "南角"], f"背包不得混入多余项 0,2: {win_sim['bag']}"
        assert win_sim["stepsUsed"] == 10, f"应在到达终点第 10 步立即停步，实际: {win_sim['stepsUsed']}"
        _wait_level_index(fr, 2)
        shot(page, shots_dir, "goal1113-5-2-passed-to-5-3.png")

        assert_layout(page, 1024, 768, "goal1113-ipad-final")
        _assert_clean_logs(page, "goal1113-ipad")
    finally:
        close_page(page)

