"""目标 #977 Playwright 双视口回归测试：修复 v66 活体巡检捕获的 5 项体验缺陷。

覆盖：
1. P1-2：从「已关麦 (disabled)」单击一次 #btn-call 立即清除 lsVcallDisabled 并一次建连；
   挂断后再单击重开同样一次生效；不破坏 #972 关麦态零站点助手消息外发防线；
2. P2-2：手机竖屏（390×844）与桌面（1280×800）进入 age-4-5 / w01-science-lab（brush_teeth），
   关麦态右下胶囊与所有实验按钮零遮挡、0 溢出且符合 #960 单行紧凑高度；
3. P2-3：关麦态底部字幕栏清晰对应本地自动语音（「自动语音播报」），绝不出现
   「正在叫醒小助手 / 小助手准备好了 / 正在准备语音」等站点助手误导文案；
4. P2-4：进课后顶栏提供清晰返回首页入口（#btn-home + ← 首页徽标，桌面+手机热区 ≥44×44px），
   点击直达首页每日三关与错题小怪兽；
5. P2-5：触发无麦错误 toast 与模拟 SDK 右下红色浮层时，家长看板保存状态完全无遮挡且顶层命中。
"""
from __future__ import annotations

import os
import re
import textwrap
import time

import pytest

from conftest import api_fetch, assert_layout, get_state, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #977 本地真实 uvicorn + Playwright 双视口回归实测",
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
        except Exception as e:
            last = e
        page.wait_for_timeout(80)
    raise AssertionError(f"wait_eval 超时({timeout_ms}ms): {expr[:120]} last={last}")


def _install_sdk_probe_977(page, *, init_off: bool = True, async_connect_ms: int = 120):
    init_off_js = "true" if init_off else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              if ({init_off_js}) {{
                window.localStorage.setItem("kids-island:call-enabled", "0");
                window.localStorage.setItem("kids-island:vcall-disabled", "1");
              }}
              window.__kidsEnableSupaiSdk = true;
              window.__p977 = {{
                startVoiceCalls: 0,
                stopVoiceCalls: 0,
                pushes: [],
                voiceActive: false,
                opts: null,
              }};
              window.SupaiSiteSDK = {{
                create(opts) {{
                  window.__p977.opts = opts;
                  return {{
                    clientId: "cli-977-e2e",
                    isVoiceActive: () => !!window.__p977.voiceActive,
                    async init() {{
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: {init_off_js} }});
                      }}
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100,
                        reused: true,
                        needs_consent: false,
                      }};
                    }},
                    async startVoice() {{
                      window.__p977.startVoiceCalls += 1;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "connecting", active: false, muted: false, explicitOff: false }});
                      }}
                      await new Promise((r) => setTimeout(r, {async_connect_ms}));
                      window.__p977.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true, state: "listening", active: true }};
                    }},
                    stopVoice() {{
                      window.__p977.stopVoiceCalls += 1;
                      window.__p977.voiceActive = false;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    async pushState(po) {{
                      window.__p977.pushes.push(po || {{}});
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
def test_goal977_p1_2_and_p2_3_single_click_reconnect_and_disabled_subtitle(
    server, browser, shots_dir, vp_tag, viewport
):
    """P1-2 + P2-3 + #972 防线：关麦态清晰文案，单击一次 #btn-call 即清标记并建连，挂断零消息后单击重开仍一次生效。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_977_p1_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    agent_posts: list[str] = []

    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    for pat in ("**/_supai/agent/state*", "**/_supai/agent/message*", "**/_supai/agent/events*", "**/_supai/agent/notify*"):
        page.route(pat, lambda r: (agent_posts.append(r.request.url), r.fulfill(status=200, content_type="application/json", body='{"ok":true}')))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_sdk_probe_977(page, init_off=True)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'connected'", 10000)

        # 1) 初始关麦态校验（P2-3 + #972）
        init_snap = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
              audioStatus: document.getElementById('audio-status')?.textContent?.trim(),
              lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
              lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
            })"""
        )
        assert init_snap["btnStatus"] == "disabled", init_snap
        assert init_snap["btnLabel"] == "通话已关", init_snap
        assert init_snap["pillLabel"] == "自动语音播报", f"关麦态不得误显助手状态: {init_snap}"
        for bad in ("正在叫醒小助手", "小助手准备好了", "正在准备语音"):
            assert bad not in init_snap["pillLabel"] and bad not in init_snap["audioStatus"], init_snap
        assert len(agent_posts) == 0
        shot(page, shots_dir, f"977-{vp_tag}-01-disabled-auto-voice-subtitle.png")

        # 2) P1-2：单击一次 #btn-call，立即清除 lsVcallDisabled 并一次建连进入 connected
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)
        on1 = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              btnLabel: document.getElementById('call-label')?.textContent?.trim(),
              pressed: document.getElementById('btn-call')?.getAttribute('aria-pressed'),
              lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
              lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
              startVoiceCalls: window.__p977.startVoiceCalls,
              pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
            })"""
        )
        assert on1["btnStatus"] == "connected" and on1["btnLabel"] == "通话中" and on1["pressed"] == "true", on1
        assert on1["lsCallEnabled"] == "1" and on1["lsVcallDisabled"] == "0", on1
        assert on1["startVoiceCalls"] == 1, on1
        assert on1["pillLabel"] == "小助手在线", on1

        # 3) 挂断 -> 回归关麦态并守住 #972 零站点助手消息外发防线
        page.evaluate("() => { window.__p977.pushes.length = 0; }")
        agent_posts.clear()
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 5000)
        off_snap = page.evaluate(
            """async () => {
              await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: "挂断后应被拦截" });
              return {
                btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
                lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
                lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
                pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
                pushes: window.__p977.pushes.length,
                voiceCallActive: window.__kidsIsland.getState().voiceCallActive,
              };
            }"""
        )
        assert off_snap["btnStatus"] == "disabled"
        assert off_snap["lsCallEnabled"] == "0" and off_snap["lsVcallDisabled"] == "1", off_snap
        assert off_snap["pillLabel"] == "自动语音播报", off_snap
        assert off_snap["pushes"] == 0 and len(agent_posts) == 0, off_snap
        assert off_snap["voiceCallActive"] is False

        # 4) 挂断后再次单击一次 #btn-call -> 同样一次直接重连成功
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)
        on2 = page.evaluate(
            """() => ({
              btnStatus: document.getElementById('btn-call')?.dataset.callStatus,
              lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
              lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
              startVoiceCalls: window.__p977.startVoiceCalls,
            })"""
        )
        assert on2["btnStatus"] == "connected" and on2["lsCallEnabled"] == "1" and on2["lsVcallDisabled"] == "0"
        assert on2["startVoiceCalls"] == 2, on2

        # 5) 专项验证 voiceCall.connect() 遇 delegated_to_sdk 时一次直连（不落回 standby），且 disconnect('disabled') 同步置 enabled=false
        delegated_res = page.evaluate(
            """async () => {
              const { VoiceCallClient } = await import('/js/voice-call-client.js');
              localStorage.setItem('kids-island:call-enabled', '0');
              localStorage.setItem('kids-island:vcall-disabled', '1');
              const vc = new VoiceCallClient({ clientId: 'test-977-del' });
              const initEnabled = vc.enabled;
              vc.disconnect('disabled', 'manual_off');
              const afterDiscEnabled = vc.enabled;
              const prevCalls = window.__p977.startVoiceCalls;
              // 模拟首次进入时 voiceOwned 尚未就绪，通过 toggle() 走 setEnabled(true) 一次唤醒
              const res = await vc.toggle();
              return {
                initEnabled,
                afterDiscEnabled,
                status: res.status,
                enabled: res.enabled,
                lsCallEnabled: localStorage.getItem('kids-island:call-enabled'),
                lsVcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
                deltaCalls: window.__p977.startVoiceCalls - prevCalls,
              };
            }"""
        )
        assert delegated_res["initEnabled"] is False, delegated_res
        assert delegated_res["afterDiscEnabled"] is False, delegated_res
        assert delegated_res["status"] == "connected" and delegated_res["enabled"] is True, delegated_res
        assert delegated_res["lsCallEnabled"] == "1" and delegated_res["lsVcallDisabled"] == "0", delegated_res
        assert delegated_res["deltaCalls"] == 1, delegated_res

        assert_layout(page, viewport["width"], viewport["height"], f"977-p1-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal977_p2_2_and_p2_4_science_lab_zero_overlap_and_home_entry(
    server, browser, shots_dir, vp_tag, viewport
):
    """P2-2 + P2-4：双视口 w01-science-lab 关麦胶囊零遮挡，且顶栏返回首页入口热区 ≥44px 并可一键回首页每日三关。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_977_lab_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'))
    page.route("**/_supai/sdk.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=""))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script("(() => { if (window.parent !== window) return; localStorage.setItem('kids-island:call-enabled','0'); localStorage.setItem('kids-island:vcall-disabled','1'); })();")

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        pid = get_state(page)["profileId"]

        # 进入 age-4-5 / w01-science-lab（刷牙大作战）
        nav = page.evaluate("() => window.__kidsIsland.navigateLocal({ pack_id: 'age-4-5', lesson_id: 'w01-science-lab' })")
        assert nav["status"] == 200
        page.wait_for_selector("iframe.stage-frame", timeout=10000)
        _wait_eval(page, "document.getElementById('stage-view')?.dataset.stageKind === 'template'", 8000)
        page.wait_for_timeout(800)

        # P2-2：核验 iframe 内关麦态胶囊与 4 个刷牙按钮零重叠、零溢出
        lab_frame = None
        for fr in page.frames:
            if fr != page.main_frame and fr.locator('[data-testid="lab-voice-cue"]').count() > 0:
                lab_frame = fr
                break
        assert lab_frame is not None, "未找到 science_lab iframe"

        metrics = lab_frame.evaluate(
            """() => {
              const vw = window.innerWidth;
              const ovfX = Math.max(document.documentElement.scrollWidth - vw, document.body ? document.body.scrollWidth - vw : 0);
              const bar = document.querySelector('.lab-bar')?.getBoundingClientRect();
              const cue = document.querySelector('[data-testid="lab-voice-cue"]');
              const cr = cue ? cue.getBoundingClientRect() : null;
              const btns = Array.from(document.querySelectorAll('.lab-actions .lbtn')).map((b) => {
                const br = b.getBoundingClientRect();
                const ix = cr ? Math.max(0, Math.min(br.right, cr.right) - Math.max(br.left, cr.left)) : 0;
                const iy = cr ? Math.max(0, Math.min(br.bottom, cr.bottom) - Math.max(br.top, cr.top)) : 0;
                return {
                  text: b.textContent.trim(),
                  left: Math.round(br.left),
                  right: Math.round(br.right),
                  top: Math.round(br.top),
                  bottom: Math.round(br.bottom),
                  overlapArea: Math.round(ix * iy),
                };
              });
              return {
                vw,
                ovfX: Math.round(ovfX),
                barH: bar ? Math.round(bar.height) : 0,
                cueText: cue ? cue.textContent.trim() : "",
                cueOff: cue ? cue.classList.contains("off") : false,
                cueRect: cr ? { l: Math.round(cr.left), r: Math.round(cr.right), t: Math.round(cr.top), b: Math.round(cr.bottom), w: Math.round(cr.width), h: Math.round(cr.height) } : null,
                btns,
              };
            }"""
        )
        assert metrics["cueOff"] is True, metrics
        assert metrics["cueText"] == "AI通话已关", metrics
        assert metrics["ovfX"] <= 2, f"[{vp_tag}] science_lab 水平溢出: {metrics}"
        assert len(metrics["btns"]) == 4, metrics
        for b in metrics["btns"]:
            assert b["overlapArea"] == 0, f"[{vp_tag}] 按钮与胶囊重叠: {b} vs {metrics['cueRect']}"
            assert b["right"] <= metrics["vw"] + 2, f"[{vp_tag}] 按钮越出右边界: {b}"
        assert metrics["cueRect"]["r"] <= metrics["vw"] + 2, metrics
        shot(page, shots_dir, f"977-{vp_tag}-02-science-lab-zero-overlap.png")

        # P2-4：验证顶栏返回首页入口可见且热区 ≥44×44px，点击后返回首页每日三关
        home_btn = page.locator('[data-testid="btn-home"]')
        home_chip = page.locator('[data-testid="brand-home-chip"]')
        assert home_btn.is_visible()
        assert home_chip.is_visible()
        box = home_btn.bounding_box()
        assert box and box["width"] >= 44 and box["height"] >= 44, f"[{vp_tag}] 回首页热区不足 44px: {box}"

        home_btn.click()
        _wait_eval(page, "document.getElementById('stage-view')?.dataset.stageKind === 'companion'", 5000)
        assert home_chip.is_hidden()
        assert page.locator('[data-testid="companion-stage"]').is_visible()
        shot(page, shots_dir, f"977-{vp_tag}-03-back-home-daily-quest.png")

        assert_layout(page, viewport["width"], viewport["height"], f"977-lab-home-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal977_p2_5_toast_does_not_occlude_parent_save_status(
    server, browser, shots_dir, vp_tag, viewport
):
    """P2-5：无麦错误 toast 与模拟 SDK 右下红浮层均不遮挡家长看板保存状态。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_977_p25_{vp_tag}"})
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

        # 解锁进入家长看板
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

        # 模拟平台 SDK 在右下角注入的红色无麦 toast（与 v66 线上图 02/05 一致）并保存学习偏好触发 #toast
        page.evaluate(
            """() => {
              const sdkToast = document.createElement('div');
              sdkToast.id = 'supai-voice-error-toast';
              sdkToast.className = 'supai-voice-toast';
              sdkToast.textContent = '未检测到可用麦克风，点击重试';
              Object.assign(sdkToast.style, {
                position: 'fixed', right: '16px', bottom: '16px', zIndex: '99999',
                padding: '10px 14px', borderRadius: '12px', background: '#d93025', color: '#fff', fontSize: '13px'
              });
              document.body.appendChild(sdkToast);
            }"""
        )
        page.click('[data-testid="parent-prefs-save"]')
        _wait_eval(page, "document.querySelector('[data-testid=\"parent-prefs-status\"]')?.textContent?.includes('已保存')", 6000)

        check = page.evaluate(
            """() => {
              const st = document.querySelector('[data-testid="parent-prefs-status"]');
              st.scrollIntoView({ block: 'center' });
              const sr = st.getBoundingClientRect();
              const toast = document.getElementById('toast');
              const tr = toast && !toast.hidden ? toast.getBoundingClientRect() : null;
              const ix = tr ? Math.max(0, Math.min(sr.right, tr.right) - Math.max(sr.left, tr.left)) : 0;
              const iy = tr ? Math.max(0, Math.min(sr.bottom, tr.bottom) - Math.max(sr.top, tr.top)) : 0;
              const sdkToast = document.getElementById('supai-voice-error-toast');
              const layer = document.getElementById('parent-layer');
              const hitEl = document.elementFromPoint(Math.min(window.innerWidth - 2, sr.right - 4), sr.top + sr.height / 2);
              return {
                parentOpenClass: document.body.classList.contains('parent-open'),
                toastOverlapArea: Math.round(ix * iy),
                toastPointerEvents: toast ? getComputedStyle(toast).pointerEvents : '',
                sdkToastZ: sdkToast ? Number(getComputedStyle(sdkToast).zIndex) : 0,
                layerZ: layer ? Number(getComputedStyle(layer).zIndex) : 0,
                hitInsideParent: !!(hitEl && hitEl.closest('#parent-layer')),
                hitIsSdkToast: !!(hitEl && hitEl.id === 'supai-voice-error-toast'),
              };
            }"""
        )
        assert check["parentOpenClass"] is True, check
        assert check["toastOverlapArea"] == 0, f"[{vp_tag}] #toast 不得遮挡保存状态: {check}"
        assert check["toastPointerEvents"] == "none", check
        assert check["sdkToastZ"] < check["layerZ"], f"[{vp_tag}] SDK 红浮层层级未压低于家长层: {check}"
        assert check["hitInsideParent"] is True and check["hitIsSdkToast"] is False, check
        shot(page, shots_dir, f"977-{vp_tag}-04-parent-save-no-toast-occlusion.png")

        # 关闭家长看板后恢复非 parent-open 状态
        page.click('[data-testid="close-parent"]')
        page.wait_for_selector('[data-testid="parent-layer"]', state="hidden", timeout=4000)
        assert page.evaluate("() => document.body.classList.contains('parent-open')") is False
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()
