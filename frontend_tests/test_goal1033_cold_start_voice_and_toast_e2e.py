"""目标 #1033 Playwright 双视口回归 E2E：关麦冷启动顶栏状态一致性与通关配饰 Toast 避让三选一。

覆盖两项核心验收标准（均在 iPad 1024×768 与手机 390×844 双视口真实 uvicorn + Chromium 下实测）：
1. 问题 1（显式关麦冷启动/刷新顶栏一致显示「已关麦」）：
   - 1a) 保持本端显式关麦（kids-island:call-enabled="0", kids-island:vcall-disabled="1"），
         托管站点 SupaiSiteSDK.init() 未主动发送 explicitOff:true 时冷启动进入首页、刷新及进入关卡，
         顶栏 #btn-call（#call-label）必须始终显示「已关麦」（data-call-status="disabled", aria-pressed="false"），
         与关卡内语音状态（voice.mode="user_off" / 自动语音播报）一致，绝不落入「准备中」(standby)；
   - 1b) 回归边界：未关麦（默认开麦）冷启动仍自动拉起语音建连直达 connected（「通话中」），
         且显式关麦状态下用户单击 #btn-call 可正常一键开启直达 connected。
2. 问题 2（3 星通关解锁新配饰 Toast 避让 #quest-next-banner 零遮挡）：
   - 进入真实关卡 island-tpl-flash 并经 iframe StageBridge 走完真实 3 星通关结算解锁配饰，
     在 #quest-next-banner 与 #toast 同屏显示窗口内：
     - #toast 避让至顶部安全区（位于 .stage-top 下方且与顶栏交集面积 === 0）；
     - #toast 与 #quest-next-banner 整体及全部 3 张推荐卡（post-clear-choice-0/1/2）及其 CTA 动作按钮
       bounding box 交集面积严格为 0；
     - #toast 完整落于视口内且 overflowX === 0；
     - 关闭 #quest-next-banner 后再次触发 toast 恢复正常底部定位。
"""
from __future__ import annotations

import os
import textwrap

import pytest

from conftest import assert_layout, shot, wait_eval, wait_until

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1033 本地真实 uvicorn + Playwright 双视口回归实测",
)

VIEWPORTS = [
    ("ipad", {"width": 1024, "height": 768}),
    ("mobile", {"width": 390, "height": 844}),
]


def _intersect_area(a: dict, b: dict) -> float:
    x1 = max(a["left"], b["left"])
    y1 = max(a["top"], b["top"])
    x2 = min(a["right"], b["right"])
    y2 = min(a["bottom"], b["bottom"])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    return round((x2 - x1) * (y2 - y1), 2)


def _install_sdk_mock(page, *, explicit_off_pref: bool):
    pref_js = (
        'window.localStorage.setItem("kids-island:call-enabled", "0");'
        'window.localStorage.setItem("kids-island:vcall-disabled", "1");'
        if explicit_off_pref
        else (
            'window.localStorage.removeItem("kids-island:call-enabled");'
            'window.localStorage.removeItem("kids-island:vcall-disabled");'
        )
    )
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              if (!window.sessionStorage.getItem("__g1033_seeded")) {{
                window.sessionStorage.setItem("__g1033_seeded", "1");
                {pref_js}
              }}
              window.__kidsEnableSupaiSdk = true;
              window.__g1033 = {{ initCalls: 0, startVoiceCalls: 0, voiceActive: false }};
              window.SupaiSiteSDK = {{
                create(opts) {{
                  return {{
                    clientId: "cli-1033-e2e",
                    isVoiceActive: () => !!window.__g1033.voiceActive,
                    async init() {{
                      window.__g1033.initCalls += 1;
                      // 复现正式站冷启动特征：返回 permissions 但不主动推送 explicitOff:true
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2800,
                        reused: true,
                        needs_consent: false,
                        voice_default_on: true,
                      }};
                    }},
                    async startVoice() {{
                      window.__g1033.startVoiceCalls += 1;
                      window.__g1033.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true, state: "listening", active: true }};
                    }},
                    stopVoice() {{
                      window.__g1033.voiceActive = false;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    async pushState() {{ return {{ ok: true }}; }},
                    destroy() {{}},
                  }};
                }},
              }};
            }})();
            """
        )
    )


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal1033_issue1_cold_start_muted_shows_disabled_not_standby(
    server, browser, shots_dir, vp_tag, viewport
):
    """问题 1 双视口回归：显式关麦冷启动/刷新/进关卡，顶栏一致显示「已关麦」且绝不落入 standby。"""
    ctx = browser.new_context(
        viewport=viewport,
        device_scale_factor=2,
        extra_http_headers={"X-Supai-User": f"e2e_1033_p1_{vp_tag}"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'),
    )
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_sdk_mock(page, explicit_off_pref=True)

    try:
        # 1) 首次冷启动进入首页
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(
            page,
            "document.body.dataset.ready === 'true'"
            " && window.__kidsIsland.getState().supaiSdk.status === 'connected'"
            " && window.__kidsSupaiSdkVoiceOwned === true"
            " && window.__kidsIsland.getState().voiceCall?.status === 'disabled'",
            10000,
        )
        # 负向观察窗口：确保异步 voiceCall.init() / voice.start() 完成后不会闪回 standby
        page.wait_for_timeout(350)  # negative-window: 确认冷启动异步回调不会把 disabled 冲回 standby
        snap_home = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              ariaPressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
              pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
              sdkExplicitOff: !!window.__kidsIsland.getState().supaiSdk?.voiceExplicitOff,
              voiceMode: window.__kidsIsland.getState().voice?.mode,
              startVoiceCalls: window.__g1033.startVoiceCalls,
            })"""
        )
        assert snap_home["btnStatus"] == "disabled", f"[{vp_tag}] 首页冷启动顶栏不得为 standby: {snap_home}"
        assert snap_home["btnLabel"] == "通话已关", snap_home
        assert snap_home["ariaPressed"] == "false", snap_home
        assert snap_home["sdkExplicitOff"] is True, snap_home
        assert snap_home["voiceMode"] == "user_off", snap_home
        assert snap_home["pillLabel"] == "自动语音播报", snap_home
        assert snap_home["startVoiceCalls"] == 0, snap_home
        shot(page, shots_dir, f"1033-{vp_tag}-issue1-home-disabled.png")

        # 2) 页面刷新（reload）后保持「已关麦」一致
        page.reload(wait_until="domcontentloaded")
        wait_eval(
            page,
            "document.body.dataset.ready === 'true'"
            " && window.__kidsIsland.getState().supaiSdk.status === 'connected'"
            " && window.__kidsSupaiSdkVoiceOwned === true",
            10000,
        )
        page.wait_for_timeout(300)  # negative-window: 确认刷新后异步预热不覆盖已关麦状态
        snap_reload = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              voiceMode: window.__kidsIsland.getState().voice?.mode,
              sdkExplicitOff: !!window.__kidsIsland.getState().supaiSdk?.voiceExplicitOff,
            })"""
        )
        assert snap_reload["btnStatus"] == "disabled" and snap_reload["btnLabel"] == "通话已关", snap_reload
        assert snap_reload["voiceMode"] == "user_off" and snap_reload["sdkExplicitOff"] is True, snap_reload

        # 3) 进入关卡后，顶栏与关卡内状态依然一致为「已关麦」
        page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'w01-literacy-flash', pack_id: 'age-4-5' })")
        wait_eval(page, "document.querySelector('iframe[data-testid=\"stage-iframe\"]') !== null", 10000)
        snap_lesson = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              voiceMode: window.__kidsIsland.getState().voice?.mode,
            })"""
        )
        assert snap_lesson["btnStatus"] == "disabled" and snap_lesson["btnLabel"] == "通话已关", snap_lesson
        assert snap_lesson["voiceMode"] == "user_off", snap_lesson

        # 4) 用户主动单击顶栏按钮可一键重新开麦直达 connected
        page.click("#btn-call")
        wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 6000)
        snap_reopen = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
              lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
              startVoiceCalls: window.__g1033.startVoiceCalls,
            })"""
        )
        assert snap_reopen["btnStatus"] == "connected" and snap_reopen["btnLabel"] == "通话中", snap_reopen
        assert snap_reopen["lsCallEnabled"] == "1" and snap_reopen["lsVcallDisabled"] == "0", snap_reopen
        assert snap_reopen["startVoiceCalls"] == 1, snap_reopen

        assert_layout(page, viewport["width"], viewport["height"], f"1033-p1-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal1033_issue1_default_voice_on_not_regressed(server, browser):
    """问题 1 边界回归：未关麦（默认开麦）冷启动不被误判为 disabled，仍正常自动开启通话。"""
    ctx = browser.new_context(
        viewport={"width": 1024, "height": 768},
        extra_http_headers={"X-Supai-User": "e2e_1033_default_on"},
    )
    page = ctx.new_page()
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'),
    )
    _install_sdk_mock(page, explicit_off_pref=False)
    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(
            page,
            "document.body.dataset.ready === 'true' && document.getElementById('btn-call')?.dataset.callStatus === 'connected'",
            10000,
        )
        snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              sdkExplicitOff: !!window.__kidsIsland.getState().supaiSdk?.voiceExplicitOff,
              startVoiceCalls: window.__g1033.startVoiceCalls,
            })"""
        )
        assert snap["btnStatus"] == "connected" and snap["btnLabel"] == "通话中", snap
        assert snap["sdkExplicitOff"] is False and snap["startVoiceCalls"] == 1, snap
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal1033_issue2_outfit_toast_avoids_post_clear_banner_zero_overlap(
    server, browser, shots_dir, vp_tag, viewport
):
    """问题 2 双视口回归：3 星通关解锁配饰 Toast 避让至顶部安全区，与三选一全部 3 张卡片零重叠。"""
    ctx = browser.new_context(
        viewport=viewport,
        device_scale_factor=2,
        extra_http_headers={"X-Supai-User": f"e2e_1033_p2_{vp_tag}"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.localStorage.setItem("kids-island:call-enabled", "0");
          window.localStorage.setItem("kids-island:vcall-disabled", "1");
        })();
        """
    )

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(page, "document.body.dataset.ready === 'true'", 10000)

        # 进入真实关卡 island-tpl-flash
        page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'w01-literacy-flash', pack_id: 'age-4-5' })")
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)

        def _ready_stage_frame():
            el = page.locator('iframe[data-testid="stage-iframe"]').element_handle()
            if not el:
                return None
            fr = el.content_frame()
            if not fr:
                return None
            return fr if fr.evaluate("() => document.readyState === 'complete'") else None

        frame = wait_until(_ready_stage_frame, timeout_ms=10000, desc="stage iframe loaded", page=page)
        frame.evaluate(
            """() => {
              const payload = {
                lesson_id: "w01-literacy-flash",
                score: 100,
                attempts: 4,
                wrong_count: 0,
                hints_used: 0,
                duration_sec: 12,
                cleared: true,
              };
              if (window.StageBridge && typeof window.StageBridge.emit === "function") {
                window.StageBridge.emit("lesson.result", payload);
              } else {
                window.parent.postMessage({ source: "kids-island-stage", stage: "lesson.result", data: payload }, "*");
              }
            }"""
        )

        wait_eval(
            page,
            """() => {
              const b = document.getElementById('quest-next-banner');
              const t = document.getElementById('toast');
              return !!(b && !b.hidden && b.querySelectorAll('.pc-card').length === 3 && t && !t.hidden);
            }""",
            10000,
        )
        metrics = page.evaluate(
            """() => {
              const rect = (el) => {
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {
                  left: Math.round(r.left * 10) / 10,
                  top: Math.round(r.top * 10) / 10,
                  right: Math.round(r.right * 10) / 10,
                  bottom: Math.round(r.bottom * 10) / 10,
                  width: Math.round(r.width * 10) / 10,
                  height: Math.round(r.height * 10) / 10,
                };
              };
              const toast = document.getElementById('toast');
              const banner = document.getElementById('quest-next-banner');
              const topBar = document.querySelector('.stage-top');
              const cards = Array.from(banner.querySelectorAll('.pc-card')).map((c, idx) => ({
                idx,
                testid: c.dataset.testid,
                rect: rect(c),
                ctaRect: rect(c.querySelector('.pc-card-cta')),
              }));
              return {
                toastText: toast.textContent.trim(),
                toastRect: rect(toast),
                bannerRect: rect(banner),
                topBarRect: rect(topBar),
                cards,
                overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
              };
            }"""
        )

        toast_r = metrics["toastRect"]
        banner_r = metrics["bannerRect"]
        top_r = metrics["topBarRect"]
        assert "解锁新配饰" in metrics["toastText"], metrics
        assert len(metrics["cards"]) == 3, metrics
        # 1. Toast 完整落在视口内、位于顶栏下方安全区且不与顶栏重叠
        assert toast_r["left"] >= 0 and toast_r["right"] <= viewport["width"], (vp_tag, toast_r)
        assert toast_r["top"] >= top_r["bottom"], f"[{vp_tag}] Toast 不得压住顶栏: toast={toast_r}, topBar={top_r}"
        assert _intersect_area(toast_r, top_r) == 0.0, (vp_tag, toast_r, top_r)
        # 2. Toast 与三选一面板及全部 3 张推荐卡和 CTA 按钮交集面积严格为 0
        assert _intersect_area(toast_r, banner_r) == 0.0, (vp_tag, toast_r, banner_r)
        for card in metrics["cards"]:
            assert _intersect_area(toast_r, card["rect"]) == 0.0, f"[{vp_tag}] Toast 遮挡卡片 {card['idx']}: {toast_r} vs {card['rect']}"
            if card["ctaRect"]:
                assert _intersect_area(toast_r, card["ctaRect"]) == 0.0, f"[{vp_tag}] Toast 遮挡按钮 {card['idx']}"
        assert metrics["overflowX"] == 0, metrics

        shot(page, shots_dir, f"1033-{vp_tag}-issue2-toast-above-post-clear.png")

        # 3. 关闭三选一面板后，.toast 自动恢复正常底部安全定位
        page.click('[data-testid="post-clear-close"]')
        wait_eval(page, "document.getElementById('quest-next-banner')?.hidden === true", 4000)
        restored = page.evaluate(
            """() => {
              const t = document.getElementById('toast');
              t.textContent = '普通提示测试';
              t.hidden = false;
              const r = t.getBoundingClientRect();
              return { top: Math.round(r.top * 10) / 10, bottom: Math.round(r.bottom * 10) / 10 };
            }"""
        )
        assert restored["top"] > viewport["height"] * 0.6, f"[{vp_tag}] 关闭三选一后 Toast 应恢复底部定位: {restored}"

        assert_layout(page, viewport["width"], viewport["height"], f"1033-p2-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()
