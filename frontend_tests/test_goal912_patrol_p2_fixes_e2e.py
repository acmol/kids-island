"""目标 #912：启蒙岛 12-26 活体巡检 3 项 P2 问题端到端回归测试（双视口 + 401 退避 + 字体 CORS 0 报错）。

覆盖：
1. P2-1：srcdoc 模板 iframe 在正常及字体预取超时/上游剥离 ACAO 场景下均 0 条控制台 CORS 报错，
   内联字体使用 data:font/woff2;base64 且不发起 opaque origin 'null' 远程字体请求；
2. P2-2：手机 390×844（小探险家 102 星）顶栏昵称无裁切、与右侧绿色通话按钮间距安全清晰（>=8px）、0px 溢出；
   冷启动早点「选课」（boot 尚未 ready 或 catalog 慢载）立即可见加载态并自动展开完整课程列表；
3. P2-3：过期会话返回 HTTP 401 时立即停止所有静默轮询（stage/events、playtime、bridge/sync、SSE、SDK 定时器），
   弹出温和的“登录已过期，点击刷新”提示并支持点击刷新，正常 200 态不占手机端任何空间。
"""
from __future__ import annotations

import sqlite3
import time

from frontend_tests.conftest import close_page, open_page


def _wait_ready(page, timeout_ms: int = 12000):
    page.wait_for_function("() => document.body.dataset.ready === 'true'", timeout=timeout_ms)


def _set_page_profile_102_stars(server: dict, page):
    """对齐线上 12-26 巡检档案：将当前页档案设为“小探险家 / 102 星”并刷新生效。"""
    if not server.get("db_path"):
        return
    pid = page.evaluate("() => window.__kidsIsland.getState().profileId")
    assert pid, "页面未初始化 profileId"
    conn = sqlite3.connect(server["db_path"])
    try:
        conn.execute("UPDATE profiles SET nickname = '小探险家', stars = 102 WHERE id = ?", (pid,))
        conn.commit()
    finally:
        conn.close()
    page.reload(wait_until="domcontentloaded")
    _wait_ready(page)
    page.wait_for_timeout(350)


def test_font_cors_zero_console_errors_and_srcdoc_isolation(browser, server, shots_dir):
    """P2-1：桌面 1280×800 与手机 390×844 打开模板均 0 条字体 CORS 报错，且预取超时时绝不向 /fonts 发 origin:null 请求。"""
    for vp_name, w, h in [("desktop", 1280, 800), ("mobile", 390, 844)]:
        page = open_page(browser, server, w, h, f"g912-font-normal-{vp_name}")
        try:
            console_errors: list[str] = []
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.goto(server["base_url"], wait_until="domcontentloaded")
            _wait_ready(page)
            page.locator('[data-testid="quick-play-card"]').first.click()
            page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
            page.wait_for_timeout(800)

            info = page.evaluate(
                """() => {
                    const f = document.querySelector('iframe[data-testid="stage-iframe"]');
                    const sd = f ? (f.srcdoc || '') : '';
                    return {
                        hasRemoteFontFace: /@font-face\\s*\\{[^}]*\\/fonts\\//i.test(sd),
                        hasWoff2DataUri: /data:font\\/woff2;base64,/i.test(sd),
                        shellFontEmbedded: window.__kidsIsland.getState().lazyLoad.shellFontEmbedded,
                    };
                }"""
            )
            assert info["hasRemoteFontFace"] is False, f"{vp_name} srcdoc 仍残留远程 /fonts/ @font-face: {info}"
            assert info["hasWoff2DataUri"] is True, f"{vp_name} 内联字体应为 data:font/woff2;base64: {info}"
            assert info["shellFontEmbedded"] is True
            cors_errs = [e for e in console_errors if "cors" in e.lower() or "kids-shell.woff2" in e.lower()]
            assert cors_errs == [], f"{vp_name} 出现字体 CORS 控制台报错: {cors_errs}"
            if vp_name == "desktop":
                page.screenshot(path=str(shots_dir / "g912_desktop_template_fixed.png"))
        finally:
            close_page(page)

    # 极端场景：字体预取超时失败 + 上游代理剥离 ACAO 时，srcdoc 仍必须剥离远程 /fonts/，0 次 origin:null 请求
    page = open_page(browser, server, 1280, 800, "g912-font-proxy-strip")
    try:
        console_errors: list[str] = []
        null_origin_font_reqs: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

        def handle_fonts(route):
            req = route.request
            if (req.headers.get("origin") or "").lower() == "null" or "srcdoc" in (req.frame.url or ""):
                null_origin_font_reqs.append(req.url)
            if req.resource_type == "fetch":
                route.abort("timedout")
                return
            resp = route.fetch()
            hdrs = {k: v for k, v in resp.headers.items() if k.lower() != "access-control-allow-origin"}
            hdrs["cache-control"] = "no-store"
            route.fulfill(status=resp.status, headers=hdrs, body=resp.body())

        page.route("**/fonts/**", handle_fonts)
        page.goto(server["base_url"], wait_until="domcontentloaded")
        _wait_ready(page)
        page.locator('[data-testid="quick-play-card"]').first.click()
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        page.wait_for_timeout(800)

        has_remote = page.evaluate(
            """() => /@font-face\\s*\\{[^}]*\\/fonts\\//i.test(
                document.querySelector('iframe[data-testid="stage-iframe"]').srcdoc || ''
            )"""
        )
        assert has_remote is False, "字体预取超时降级时，srcdoc 仍残留远程 /fonts/ @font-face（必然触发 CORS）"
        assert null_origin_font_reqs == [], f"沙箱 iframe (origin: null) 不应发起远程字体请求: {null_origin_font_reqs}"
        cors_errs = [e for e in console_errors if "cors" in e.lower()]
        assert cors_errs == [], f"出现 CORS 控制台报错: {cors_errs}"
    finally:
        close_page(page)


def test_mobile_390_topbar_clearance(browser, server, shots_dir):
    """P2-2A：390×844 与 1280×800（小探险家 102 星）顶栏间距安全无裁切、0px 横向溢出。"""
    for vp_name, w, h in [("mobile", 390, 844), ("desktop", 1280, 800)]:
        page = open_page(browser, server, w, h, f"g912-topbar-{vp_name}")
        try:
            page.goto(server["base_url"], wait_until="domcontentloaded")
            _wait_ready(page)
            _set_page_profile_102_stars(server, page)

            geom = page.evaluate(
                """() => {
                    const box = (sel) => {
                        const el = document.querySelector(sel);
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        return {
                            x: r.left,
                            right: r.right,
                            w: r.width,
                            h: r.height,
                            scrollW: el.scrollWidth,
                            clientW: el.clientWidth,
                            text: (el.innerText || '').trim(),
                        };
                    };
                    const authBanner = document.getElementById('auth-expired-banner');
                    return {
                        docOverflowX: document.documentElement.scrollWidth - window.innerWidth,
                        brand: box('.brand'),
                        brandCopy: box('.brand-copy'),
                        brandKid: box('#child-name'),
                        cornerActions: box('.corner-actions'),
                        btnCall: box('#btn-call'),
                        btnDress: box('#btn-dress'),
                        btnLessons: box('#btn-lessons'),
                        btnParent: box('#btn-parent'),
                        authBannerHidden: authBanner ? authBanner.hidden : true,
                    };
                }"""
            )
            page.screenshot(path=str(shots_dir / f"g912_home_{vp_name}.png"))
            assert geom["docOverflowX"] <= 1, f"{vp_name} 横向溢出: {geom}"
            assert geom["authBannerHidden"] is True, f"{vp_name} 正常 200 态不应展示过期提示条"
            assert geom["brandKid"]["right"] <= geom["brandCopy"]["right"] + 1, (
                f"{vp_name} 角色名小探险家溢出 brand-copy 被硬裁切: {geom['brandKid']} vs {geom['brandCopy']}"
            )
            kid_to_call_gap = geom["btnCall"]["x"] - geom["brandKid"]["right"]
            assert kid_to_call_gap >= 8, (
                f"{vp_name} 角色名与绿色通话按钮间距不足 ({kid_to_call_gap:.1f}px < 8px): {geom}"
            )
            brand_to_actions_gap = geom["cornerActions"]["x"] - geom["brand"]["right"]
            assert brand_to_actions_gap >= 6, (
                f"{vp_name} 品牌区与右侧按钮区间距不足 ({brand_to_actions_gap:.1f}px < 6px): {geom}"
            )
            for key in ("btnCall", "btnDress", "btnLessons", "btnParent"):
                assert geom[key]["w"] >= 43 and geom[key]["h"] >= 43, f"{vp_name} {key} 触控尺寸不足: {geom[key]}"
            assert "选课" in geom["btnLessons"]["text"], f"{vp_name} 缺少选课文字: {geom['btnLessons']}"
        finally:
            close_page(page)


def test_early_lessons_click_loading_and_queue(browser, server, shots_dir):
    """P2-2B：冷启动早点「选课」（catalog 慢载或 boot 未 ready）立即可见加载态并自动展开完整课程列表。"""
    # 1) 慢 catalog (1.2s) 场景下立即可见加载态，就绪后自动展现完整课程列表
    page = open_page(browser, server, 390, 844, "g912-early-lessons-slow-catalog")
    try:
        page.add_init_script(
            """
            const __origFetch = window.fetch.bind(window);
            window.fetch = async function(input, init) {
              const u = typeof input === 'string' ? input : (input && input.url) || '';
              if (/\\/api\\/courses\\/[^/]+\\/catalog/.test(u)) {
                await new Promise((r) => setTimeout(r, 1200));
              }
              return __origFetch(input, init);
            };
            """
        )
        page.goto(server["base_url"], wait_until="domcontentloaded")
        _wait_ready(page)
        page.click("#btn-lessons")
        page.wait_for_timeout(150)

        mid = page.evaluate(
            """() => {
                const btn = document.getElementById('btn-lessons');
                const toastEl = document.getElementById('toast');
                return {
                    btnBusy: btn.getAttribute('aria-busy'),
                    btnLoadingCls: btn.classList.contains('is-loading'),
                    btnText: (btn.innerText || '').trim(),
                    toastVisible: !!(toastEl && !toastEl.hidden),
                    toastText: toastEl ? (toastEl.textContent || '').trim() : '',
                };
            }"""
        )
        assert mid["btnBusy"] == "true" and mid["btnLoadingCls"] is True, f"冷启动早点选课按钮缺少加载态: {mid}"
        assert "加载中" in mid["btnText"], f"冷启动早点选课按钮文案未切换加载中: {mid}"
        assert mid["toastVisible"] is True and "加载课程" in mid["toastText"], (
            f"冷启动早点选课未立即显示加载轻提示: {mid}"
        )

        # 等待慢 catalog 返回后自动展开抽屉、渲染真实课程卡片并清除 loading 态
        page.wait_for_selector("#lessons-layer:not([hidden]) .lesson-card", timeout=8000)
        done = page.evaluate(
            """() => ({
                btnBusy: document.getElementById('btn-lessons').getAttribute('aria-busy'),
                btnLoadingCls: document.getElementById('btn-lessons').classList.contains('is-loading'),
                btnText: (document.getElementById('btn-lessons').innerText || '').trim(),
                cardCount: document.querySelectorAll('#lessons-layer .lesson-card').length,
            })"""
        )
        assert done["btnBusy"] != "true" and done["btnLoadingCls"] is False
        assert "选课" in done["btnText"]
        assert done["cardCount"] >= 5
        page.screenshot(path=str(shots_dir / "g912_mobile_lessons_opened.png"))
    finally:
        close_page(page)

    # 2) boot 尚未完成前早点「选课」：自动排队，待 ready 后自动弹出选课抽屉
    page = open_page(browser, server, 390, 844, "g912-early-lessons-before-ready")
    try:
        page.add_init_script(
            """
            const __origFetch = window.fetch.bind(window);
            window.fetch = async function(input, init) {
              const u = typeof input === 'string' ? input : (input && input.url) || '';
              if (/\\/api\\/courses(?:\\?|$)/.test(u)) {
                await new Promise((r) => setTimeout(r, 900));
              }
              return __origFetch(input, init);
            };
            """
        )
        page.goto(server["base_url"], wait_until="domcontentloaded")
        page.wait_for_selector("#btn-lessons", timeout=5000)
        # 在 boot 尚未完成时直接触发点击（模拟冷启动 2s 内早点）
        early_info = page.evaluate(
            """() => {
                const readyBefore = document.body.dataset.ready;
                document.getElementById('btn-lessons').click();
                return {
                    readyBefore,
                    busy: document.getElementById('btn-lessons').getAttribute('aria-busy'),
                };
            }"""
        )
        assert early_info["readyBefore"] != "true"
        assert early_info["busy"] == "true", f"boot 完成前早点选课未进入排队加载态: {early_info}"
        page.wait_for_selector("#lessons-layer:not([hidden]) .lesson-card", timeout=10000)
    finally:
        close_page(page)


def test_expired_session_401_stops_polling_and_shows_refresh_prompt(browser, server, shots_dir):
    """P2-3：会话过期遇 HTTP 401 后立即停止全部静默轮询（含 SDK 定时器/playtime/stage/bridge），并温和提示刷新。"""
    page = open_page(browser, server, 390, 844, "g912-auth-401-backoff")
    try:
        # 注入可观测的 mock SupaiSiteSDK：模拟真实平台 SDK 每 1200ms 轮询 /_supai/agent/commands
        page.add_init_script(
            """
            window.__kidsEnableSupaiSdk = true;
            window.__mockSdkDestroyed = false;
            window.__mockSdkTimer = null;
            window.SupaiSiteSDK = {
              create(opts) {
                return {
                  clientId: 'mock-sdk-401',
                  async init() {
                    window.__mockSdkTimer = setInterval(() => {
                      fetch('/_supai/agent/commands', { credentials: 'same-origin' }).catch(() => {});
                    }, 1200);
                    return { permissions: ['site_agent:control'], task_no: 2100, reused: true };
                  },
                  async pushState() {
                    const r = await fetch('/_supai/agent/state', { method: 'POST', credentials: 'same-origin' });
                    if (!r.ok) { const e = new Error('HTTP ' + r.status); e.status = r.status; throw e; }
                    return {};
                  },
                  destroy() {
                    window.__mockSdkDestroyed = true;
                    if (window.__mockSdkTimer) {
                      clearInterval(window.__mockSdkTimer);
                      window.__mockSdkTimer = null;
                    }
                  },
                };
              }
            };
            """
        )
        page.goto(server["base_url"], wait_until="domcontentloaded")
        _wait_ready(page)
        page.wait_for_function(
            "() => window.__kidsIsland.getState().supaiSdk && window.__kidsIsland.getState().supaiSdk.status === 'connected'",
            timeout=6000,
        )

        # 模拟登录态过期：所有 /api/** 与 /_supai/** 开始返回 HTTP 401
        hits_401: list[tuple[float, str, str]] = []
        t_expire = time.monotonic()

        def return_401(route):
            hits_401.append((round(time.monotonic() - t_expire, 2), route.request.method, route.request.url))
            route.fulfill(status=401, content_type="application/json", body='{"detail":"Unauthorized"}')

        page.route("**/api/**", return_401)
        page.route("**/_supai/**", return_401)

        # 等待触发首次 401（SDK 1.2s 轮询或 playtime）并持续观察 8 秒
        page.wait_for_selector('[data-testid="auth-expired-banner"]:not([hidden])', timeout=6000)
        count_after_trigger = len(hits_401)
        page.wait_for_timeout(6500)
        count_after_quiet = len(hits_401)

        # 触发过期后静默 6.5 秒内不得再发出任何 401 轮询请求
        assert count_after_quiet == count_after_trigger, (
            f"401 过期后仍有静默轮询继续打向服务端: before={count_after_trigger}, after={count_after_quiet}, hits={hits_401}"
        )
        assert count_after_quiet <= 6, f"401 触发收敛过慢: {hits_401}"

        st = page.evaluate(
            """() => {
                const banner = document.querySelector('[data-testid="auth-expired-banner"]');
                const btn = document.querySelector('[data-testid="auth-expired-refresh"]');
                const gs = window.__kidsIsland.getState();
                return {
                    authExpired: gs.authExpired,
                    sseConnected: gs.sseConnected,
                    sseDataset: document.body.dataset.sse,
                    mockSdkDestroyed: !!window.__mockSdkDestroyed,
                    bannerText: banner ? banner.innerText.trim() : '',
                    btnVisible: !!(btn && btn.offsetParent !== null),
                    docOverflowX: document.documentElement.scrollWidth - window.innerWidth,
                };
            }"""
        )
        assert st["authExpired"] is True
        assert st["sseConnected"] is False
        assert st["mockSdkDestroyed"] is True, "遇到 401 时必须销毁平台 SDK 定时器"
        assert "登录已过期" in st["bannerText"] and "刷新" in st["bannerText"]
        assert st["btnVisible"] is True
        assert st["docOverflowX"] <= 1

        page.screenshot(path=str(shots_dir / "g912_mobile_auth_401_prompt.png"))

        # 验证点击刷新按钮会触发页面刷新动作（用测试钩子拦截避免真实重载断开测试）
        clicked = page.evaluate(
            """() => {
                let reloaded = false;
                window.__kidsIsland.setReloadHandler(() => { reloaded = true; });
                document.querySelector('[data-testid="auth-expired-refresh"]').click();
                return reloaded;
            }"""
        )
        assert clicked is True, "点击刷新按钮未触发刷新处理器"
    finally:
        close_page(page)
