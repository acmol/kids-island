"""目标 #985 Playwright 双视口回归测试：修复 v68 活体巡检捕获的 2 项前端边界缺陷。

覆盖：
1. P1-1（冷启动单击 #btn-call 竞态）：
   - 1a) 冷启动 sdkStatus="loading"（sdk.init 异步延迟）期间从「已关麦」单击一次 #btn-call，
         界面立即呈现清晰过渡态（connecting），sdk.init 完成后自动补发 1 次真实语音建连
         直达 connected（「通话中」），绝不落回 standby（「准备中」），且零重入（startVoiceCalls === 1）；
   - 1b) 初始化期间再次点击 #btn-call 取消关麦，立即清除 pendingVoiceStart 并恢复 disabled，
         sdk.init 完成后保持「已关麦 / 自动语音播报」，startVoiceCalls === 0，守住 #972 零站点助手消息外发；
   - 1c) 初始化期间单击开启后 sdk.init() 失败（500 / 403），妥善清除 pendingVoiceStart 并复位为 error，
         绝不卡死在 connecting / standby；恢复可用后再次单击可正常建连。
2. P2-2（双视口视觉遮挡）：
   - ① 桌面（1280×800）与手机竖屏（390×844）打开家长看板解锁并保存偏好时，顶部 #toast 完整落于视口与家长层可见安全区内，
       不被 .parent-sheet 圆角顶边裁切半遮（straddlesSheetTopEdge=False），不遮挡标题栏按钮，
       且与「已保存并生效」状态文字几何零重叠（max_overlap_area=0）、overflowX=0；
   - ② 双视口首页进入语音连接慢过渡态（slow_connect）时，提示条（#toast）与伙伴波波头顶气泡
       （[data-testid="companion-hint"]）几何零重叠（max_overlap_area=0），且与顶栏/底部字幕轨零重叠、overflowX=0。
"""
from __future__ import annotations

import os
import re
import textwrap
import time

import pytest

from conftest import assert_layout, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #985 本地真实 uvicorn + Playwright 双视口回归实测",
)

VIEWPORTS = [
    ("desktop", {"width": 1280, "height": 800}),
    ("mobile", {"width": 390, "height": 844}),
]


def _wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as exc:
            last = exc
        page.wait_for_timeout(60)
    raise AssertionError(f"wait_eval 超时({timeout_ms}ms): {expr[:140]} last={last}")


def _install_cold_start_sdk_mock(
    page,
    *,
    init_delay_ms: int = 700,
    fail_first_status: int | None = None,
    connect_delay_ms: int = 100,
):
    fail_js = "null" if fail_first_status is None else str(int(fail_first_status))
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              window.localStorage.setItem("kids-island:call-enabled", "0");
              window.localStorage.setItem("kids-island:vcall-disabled", "1");
              window.__kidsEnableSupaiSdk = true;
              window.__p985 = {{
                initCalls: 0,
                startVoiceCalls: 0,
                stopVoiceCalls: 0,
                pushes: [],
                voiceActive: false,
                failFirstStatus: {fail_js},
                seenStates: [],
              }};
              window.SupaiSiteSDK = {{
                create(opts) {{
                  return {{
                    clientId: "cli-985-e2e",
                    isVoiceActive: () => !!window.__p985.voiceActive,
                    async init() {{
                      window.__p985.initCalls += 1;
                      const callNo = window.__p985.initCalls;
                      await new Promise((r) => setTimeout(r, {init_delay_ms}));
                      if (callNo === 1 && window.__p985.failFirstStatus !== null) {{
                        const err = new Error("mock_sdk_init_failed_" + window.__p985.failFirstStatus);
                        err.status = window.__p985.failFirstStatus;
                        throw err;
                      }}
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: false }});
                      }}
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100,
                        reused: true,
                        needs_consent: false,
                      }};
                    }},
                    async startVoice() {{
                      window.__p985.startVoiceCalls += 1;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "connecting", active: false, muted: false, explicitOff: false }});
                      }}
                      await new Promise((r) => setTimeout(r, {connect_delay_ms}));
                      window.__p985.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true, state: "listening", active: true }};
                    }},
                    stopVoice() {{
                      window.__p985.stopVoiceCalls += 1;
                      window.__p985.voiceActive = false;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    async pushState(po) {{
                      window.__p985.pushes.push(po || {{}});
                      return {{ ok: true }};
                    }},
                    destroy() {{}},
                  }};
                }},
              }};
            }})();
            """
        )
    )


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal985_p1_1_cold_start_single_click_auto_connects(
    server, browser, shots_dir, vp_tag, viewport
):
    """P1-1a：冷启动 sdkStatus=loading 期间从关麦单击一次 #btn-call，init 完成后自动补发建连直达通话中。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_985_p1a_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_cold_start_sdk_mock(page, init_delay_ms=750, fail_first_status=None)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(
            page,
            "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'loading'",
            10000,
        )

        # 记录期间按钮状态流转，严禁出现落回 standby
        page.evaluate(
            """() => {
              const btn = document.getElementById('btn-call');
              window.__p985.seenStates = [btn?.dataset.callStatus || ''];
              const mo = new MutationObserver(() => {
                const st = btn?.dataset.callStatus || '';
                const arr = window.__p985.seenStates;
                if (arr[arr.length - 1] !== st) arr.push(st);
              });
              if (btn) mo.observe(btn, { attributes: true, attributeFilter: ['data-call-status'] });
            }"""
        )

        # 在 sdkStatus="loading" 期间仅单击 1 次 #btn-call
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connecting'", 2000)

        # 无需二次点击，等待 sdk.init() 完成后自动补发并直达 connected
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 6000)
        snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              pressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
              pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
              sdkStatus: window.__kidsIsland.getState().supaiSdk.status,
              pendingVoiceStart: !!window.__kidsIsland.getState().supaiSdk.pendingVoiceStart,
              lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
              lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
              startVoiceCalls: window.__p985.startVoiceCalls,
              seenStates: window.__p985.seenStates,
            })"""
        )
        assert snap["btnStatus"] == "connected" and snap["btnLabel"] == "通话中" and snap["pressed"] == "true", snap
        assert snap["pillLabel"] == "小助手在线", snap
        assert snap["sdkStatus"] == "connected" and snap["pendingVoiceStart"] is False, snap
        assert snap["lsCallEnabled"] == "1" and snap["lsVcallDisabled"] == "0", snap
        assert snap["startVoiceCalls"] == 1, f"[{vp_tag}] 自动补发建连必须恰好调用 1 次 startVoice: {snap}"
        assert "standby" not in snap["seenStates"], f"[{vp_tag}] 冷启动点击开启后不得闪退回 standby: {snap}"

        shot(page, shots_dir, f"985-{vp_tag}-p1-1-cold-start-connected.png")
        assert_layout(page, viewport["width"], viewport["height"], f"985-p1a-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal985_p1_1_cold_start_cancel_and_init_failure_boundaries(server, browser):
    """P1-1b & 1c：初始化期间再次点击取消能清除 pendingVoiceStart 且零外发；sdk.init 失败时复位且支持重试。"""
    # 1) 初始化期间取消分支（含 #972 零外发验证）
    ctx1 = browser.new_context(viewport={"width": 1280, "height": 800}, extra_http_headers={"X-Supai-User": "e2e_985_p1b"})
    page1 = ctx1.new_page()
    agent_posts: list[str] = []
    page1.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    for pat in ("**/_supai/agent/state*", "**/_supai/agent/message*", "**/_supai/agent/events*", "**/_supai/agent/notify*"):
        page1.route(pat, lambda r: (agent_posts.append(r.request.url), r.fulfill(status=200, content_type="application/json", body='{"ok":true}')))
    _install_cold_start_sdk_mock(page1, init_delay_ms=850, fail_first_status=None)

    try:
        page1.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(
            page1,
            "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'loading'",
            10000,
        )
        # 第 1 次点击进入 connecting (pendingVoiceStart=true)
        page1.click("#btn-call")
        _wait_eval(page1, "document.getElementById('btn-call')?.dataset.callStatus === 'connecting'", 2000)
        assert page1.evaluate("() => !!window.__kidsIsland.getState().supaiSdk.pendingVoiceStart") is True

        # init 尚未完成前第 2 次点击取消关麦
        page1.click("#btn-call")
        _wait_eval(page1, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 2000)

        # 等 sdk.init() 完成后再静置 400ms，确认不会误拉起通话且零外发
        _wait_eval(page1, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 5000)
        page1.wait_for_timeout(400)
        cancel_snap = page1.evaluate(
            """async () => {
              await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: "冷启动取消后不得外发" });
              return {
                btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
                btnLabel: document.getElementById('call-label')?.textContent?.trim(),
                pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
                pendingVoiceStart: !!window.__kidsIsland.getState().supaiSdk.pendingVoiceStart,
                lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
                lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
                startVoiceCalls: window.__p985.startVoiceCalls,
                pushes: window.__p985.pushes.length,
              };
            }"""
        )
        assert cancel_snap["btnStatus"] == "disabled" and cancel_snap["btnLabel"] == "通话已关", cancel_snap
        assert cancel_snap["pillLabel"] == "自动语音播报", cancel_snap
        assert cancel_snap["pendingVoiceStart"] is False, cancel_snap
        assert cancel_snap["lsCallEnabled"] == "0" and cancel_snap["lsVcallDisabled"] == "1", cancel_snap
        assert cancel_snap["startVoiceCalls"] == 0, f"取消后 init 完成绝不能误拉起语音: {cancel_snap}"
        assert cancel_snap["pushes"] == 0 and len(agent_posts) == 0, cancel_snap
    finally:
        ctx1.close()

    # 2) sdk.init() 失败边界（首次 500 / 403 -> 清除 pending 并复位为 error，随后重试一次连上）
    for fail_code in (500, 403):
        ctx2 = browser.new_context(
            viewport={"width": 1280, "height": 800},
            extra_http_headers={"X-Supai-User": f"e2e_985_p1c_{fail_code}"},
        )
        page2 = ctx2.new_page()
        page2.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
        _install_cold_start_sdk_mock(page2, init_delay_ms=550, fail_first_status=fail_code)
        try:
            page2.goto(server["base_url"] + "/", wait_until="domcontentloaded")
            _wait_eval(
                page2,
                "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'loading'",
                10000,
            )
            page2.click("#btn-call")
            _wait_eval(page2, "document.getElementById('btn-call')?.dataset.callStatus === 'connecting'", 2000)

            # sdk.init() 失败后不能卡死在 connecting / standby，必须清 pending 并进入 error
            _wait_eval(page2, "document.getElementById('btn-call')?.dataset.callStatus === 'error'", 5000)
            err_snap = page2.evaluate(
                """() => ({
                  btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
                  sdkStatus: window.__kidsIsland.getState().supaiSdk.status,
                  pendingVoiceStart: !!window.__kidsIsland.getState().supaiSdk.pendingVoiceStart,
                  startVoiceCalls: window.__p985.startVoiceCalls,
                })"""
            )
            assert err_snap["btnStatus"] == "error", err_snap
            assert err_snap["pendingVoiceStart"] is False, err_snap
            assert err_snap["startVoiceCalls"] == 0, err_snap

            # 恢复可用后再次单击 #btn-call，应能重新初始化并 1 次连上
            page2.click("#btn-call")
            _wait_eval(page2, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 6000)
            retry_snap = page2.evaluate("() => ({ startVoiceCalls: window.__p985.startVoiceCalls, initCalls: window.__p985.initCalls })")
            assert retry_snap["startVoiceCalls"] == 1 and retry_snap["initCalls"] == 2, retry_snap
        finally:
            ctx2.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal985_p2_2_parent_toast_safe_area_no_clip_no_overlap(
    server, browser, shots_dir, vp_tag, viewport
):
    """P2-2 ①：双视口家长看板解锁并保存偏好时，#toast 完整落于安全区、不被圆角顶边半遮且与保存状态零重叠。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_985_p21_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'))
    page.route("**/_supai/sdk.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=""))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 10000)

        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])', timeout=5000)
        _wait_eval(page, "!document.getElementById('parent-question').textContent.includes('正在出题')", 5000)
        q_text = page.locator("#parent-question").inner_text()
        nums = [int(x) for x in re.findall(r"\d+", q_text)]
        ans = nums[0] * nums[1] if ("×" in q_text or "*" in q_text) else (nums[0] + nums[1] if "+" in q_text else nums[0] - nums[1])
        page.fill("#parent-answer", str(ans))
        page.press("#parent-answer", "Enter")
        page.wait_for_selector('[data-testid="parent-tab-growth"]', timeout=8000)
        page.click('[data-testid="parent-tab-growth"]')
        page.wait_for_selector('[data-testid="parent-learning-prefs-card"]:visible', timeout=8000)

        page.click('[data-testid="parent-prefs-save"]')
        _wait_eval(page, "document.querySelector('[data-testid=\"parent-prefs-status\"]')?.textContent?.includes('已保存')", 6000)
        page.wait_for_timeout(240)

        metrics = page.evaluate(
            """() => {
              const vw = window.innerWidth, vh = window.innerHeight;
              const st = document.querySelector('[data-testid="parent-prefs-status"]');
              st.scrollIntoView({ block: 'center' });
              const sr = st.getBoundingClientRect();
              const sheet = document.querySelector('#parent-layer .parent-sheet');
              const shr = sheet ? sheet.getBoundingClientRect() : null;
              const head = document.querySelector('#parent-layer .sheet-head');
              const hdr = head ? head.getBoundingClientRect() : null;
              const toast = document.getElementById('toast');
              const tr = toast && !toast.hidden ? toast.getBoundingClientRect() : null;
              const cs = toast ? getComputedStyle(toast) : null;
              const layer = document.getElementById('parent-layer');
              const overlap = (a, b) => {
                if (!a || !b) return 0;
                const ix = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
                const iy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
                return Math.round(ix * iy);
              };
              const rr = (r) => r ? {
                l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom),
                w: Math.round(r.width), h: Math.round(r.height)
              } : null;
              const horizWithSheet = !!(tr && shr && (Math.min(tr.right, shr.right) - Math.max(tr.left, shr.left)) > 0);
              const straddlesSheetTopEdge = !!(tr && shr && horizWithSheet && tr.top < shr.top + 8 && tr.bottom > shr.top - 2);
              const straddlesSheetLeftEdge = !!(tr && shr && (Math.min(tr.bottom, shr.bottom) - Math.max(tr.top, shr.top)) > 0 && tr.left < shr.left && tr.right > shr.left);
              const inViewport = !!(tr && tr.left >= 0 && tr.top >= 0 && tr.right <= vw + 1 && tr.bottom <= vh + 1);
              const insideSheetSafe = !!(tr && shr && hdr && tr.left >= shr.left + 4 && tr.right <= shr.right - 4 && tr.top >= hdr.bottom - 2 && tr.bottom <= shr.bottom - 4);
              const ovfX = Math.max(document.documentElement.scrollWidth - vw, document.body ? document.body.scrollWidth - vw : 0);
              const hitEl = document.elementFromPoint(Math.min(vw - 2, sr.left + sr.width / 2), sr.top + sr.height / 2);
              return {
                vw, vh, ovfX: Math.round(ovfX),
                toastVisible: !!(toast && !toast.hidden),
                toastText: toast ? toast.textContent.trim() : '',
                toastZ: cs ? Number(cs.zIndex) : 0,
                layerZ: layer ? Number(getComputedStyle(layer).zIndex) : 0,
                toastPointerEvents: cs ? cs.pointerEvents : '',
                toastRect: rr(tr),
                sheetRect: rr(shr),
                headRect: rr(hdr),
                statusRect: rr(sr),
                overlapStatus: overlap(tr, sr),
                overlapHead: overlap(tr, hdr),
                overlapSheet: overlap(tr, shr),
                straddlesSheetTopEdge,
                straddlesSheetLeftEdge,
                inViewport,
                insideSheetSafe,
                hitInsideParent: !!(hitEl && hitEl.closest('#parent-layer')),
              };
            }"""
        )
        assert metrics["toastVisible"] is True, metrics
        assert metrics["inViewport"] is True, f"[{vp_tag}] #toast 超出视口: {metrics}"
        assert metrics["straddlesSheetTopEdge"] is False, f"[{vp_tag}] #toast 骑跨家长层圆角顶边被半遮: {metrics}"
        assert metrics["straddlesSheetLeftEdge"] is False, f"[{vp_tag}] #toast 骑跨家长层左边缘: {metrics}"
        assert metrics["overlapStatus"] == 0, f"[{vp_tag}] #toast 与保存状态文字重叠: {metrics}"
        assert metrics["overlapHead"] == 0, f"[{vp_tag}] #toast 遮挡家长看板标题栏: {metrics}"
        assert metrics["toastZ"] > metrics["layerZ"], metrics
        assert metrics["toastPointerEvents"] == "none", metrics
        assert metrics["hitInsideParent"] is True, metrics
        assert metrics["ovfX"] == 0, metrics
        if vp_tag == "mobile":
            assert metrics["insideSheetSafe"] is True, f"[mobile] #toast 未完整落于家长层可见安全区内: {metrics}"
        else:
            assert metrics["overlapSheet"] == 0, f"[desktop] #toast 应落在左侧安全区与家长抽屉零重叠: {metrics}"

        shot(page, shots_dir, f"985-{vp_tag}-p2-2-parent-toast-safe.png")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal985_p2_2_slow_connect_banner_zero_overlap_with_bobo_bubble(
    server, browser, shots_dir, vp_tag, viewport
):
    """P2-2 ②：双视口首页进入 slow_connect 过渡态时，提示条与波波头顶气泡几何零重叠且 overflowX=0。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_985_p22_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        textwrap.dedent(
            """
            (() => {
              if (window.parent !== window) return;
              localStorage.setItem("kids-island:call-enabled", "1");
              localStorage.setItem("kids-island:vcall-disabled", "0");
              window.__kidsEnableSupaiSdk = true;
              window.__kidsVoiceDiagConfig = { connectWarnMs: 280, pollMs: 100 };
              window.SupaiSiteSDK = {
                create(opts) {
                  return {
                    clientId: "cli-985-slow",
                    isVoiceActive: () => false,
                    async init() {
                      if (opts.onVoiceState) {
                        opts.onVoiceState({ state: "connecting", active: false, muted: false, explicitOff: false });
                      }
                      return {
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100, reused: true, needs_consent: false,
                      };
                    },
                    async startVoice() { return { ok: true, pending: true, state: "connecting" }; },
                    stopVoice() {},
                    async pushState() { return { ok: true }; },
                    destroy() {},
                  };
                },
              };
            })();
            """
        )
    )

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(
            page,
            "document.body.dataset.ready === 'true' && document.getElementById('btn-call')?.dataset.callStatus === 'slow_connect'",
            10000,
        )
        _wait_eval(page, "document.getElementById('toast') && !document.getElementById('toast').hidden", 4000)
        page.wait_for_timeout(240)

        metrics = page.evaluate(
            """() => {
              const vw = window.innerWidth, vh = window.innerHeight;
              const toast = document.getElementById('toast');
              const hint = document.querySelector('[data-testid="companion-hint"]');
              const topBar = document.querySelector('.stage-top');
              const rail = document.getElementById('subtitle-rail');
              const tr = toast && !toast.hidden ? toast.getBoundingClientRect() : null;
              const hr = hint ? hint.getBoundingClientRect() : null;
              const tbr = topBar ? topBar.getBoundingClientRect() : null;
              const rr = rail ? rail.getBoundingClientRect() : null;
              const overlap = (a, b) => {
                if (!a || !b) return 0;
                const ix = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
                const iy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
                return Math.round(ix * iy);
              };
              const rectObj = (r) => r ? {
                l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom),
                w: Math.round(r.width), h: Math.round(r.height)
              } : null;
              const ovfX = Math.max(document.documentElement.scrollWidth - vw, document.body ? document.body.scrollWidth - vw : 0);
              return {
                vw, vh, ovfX: Math.round(ovfX),
                toastVisible: !!(toast && !toast.hidden),
                toastText: toast ? toast.textContent.trim() : '',
                toastPointerEvents: toast ? getComputedStyle(toast).pointerEvents : '',
                toastRect: rectObj(tr),
                hintRect: rectObj(hr),
                topBarRect: rectObj(tbr),
                subtitleRailRect: rectObj(rr),
                overlapHint: overlap(tr, hr),
                overlapTopBar: overlap(tr, tbr),
                overlapSubtitleRail: overlap(tr, rr),
                inViewport: !!(tr && tr.left >= 0 && tr.top >= 0 && tr.right <= vw + 1 && tr.bottom <= vh + 1),
              };
            }"""
        )
        assert metrics["toastVisible"] is True and "连接较慢" in metrics["toastText"], metrics
        assert metrics["inViewport"] is True, f"[{vp_tag}] slow_connect 提示条越出视口: {metrics}"
        assert metrics["overlapHint"] == 0, f"[{vp_tag}] 慢连提示条压盖波波头顶气泡: {metrics}"
        assert metrics["overlapTopBar"] == 0, f"[{vp_tag}] 慢连提示条压盖顶栏: {metrics}"
        assert metrics["overlapSubtitleRail"] == 0, f"[{vp_tag}] 慢连提示条压盖底部字幕轨: {metrics}"
        assert metrics["toastPointerEvents"] == "none", metrics
        assert metrics["ovfX"] == 0, metrics

        shot(page, shots_dir, f"985-{vp_tag}-p2-2-slow-connect-no-overlap.png")
        assert_layout(page, viewport["width"], viewport["height"], f"985-p22-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()
