"""目标 #812 回归与安全验证：启蒙岛前端语音开关在 SDK 建连/麦克风失败时不得误显“实时通话中”。

覆盖：
1. 前端模块级单元测试（真实 Chromium ES Module 运行 `SupaiSdkBridge` / `VoiceCallClient`）：
   - `SupaiSdkBridge.setVoiceEnabled(true)` 不再静默吞掉 `startVoice` 异常，返回真实成功/失败与错误原因；
   - `VoiceCallClient.setEnabled(true)` / `connect()` 仅在 SDK 真实进入 `listening`/`connected`/`speaking` 时显示 `connected`，
     在 `NotAllowedError` / `micError: true` / 建连失败时如实呈现 `denied` / `error` 状态与可读提示；
2. 无头 Playwright 双视口（390×844 手机端 + 1024×768 iPad 横屏）真实浏览器回归：
   - 模拟 `getUserMedia` 抛 `NotAllowedError` 与 SDK 建连失败、`onVoiceState({ state: "error" })` 映射、正常建连与重试恢复；
   - 断言 0 console error / 0 pageerror / 0 横向溢出，并产出双视口截图；
3. XSS / 安全校验：向 SDK 错误消息与 `vs.detail` 注入恶意 HTML/JS 负载时仅纯文本展示、零脚本执行、零敏感信息泄露。
"""
from __future__ import annotations

import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from frontend_tests.conftest import (
    REPO_ROOT,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    layout_metrics,
    open_page,
    shot,
)


def _build_sdk_mock_script(*, initial_mode: str = "off", fail_mode: str = "not_allowed") -> str:
    """生成贴近线上 /_supai/sdk.js 契约的测试桩，startVoice 真实调用 navigator.mediaDevices.getUserMedia。"""
    return f"""
(() => {{
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__g812 = {{
    opts: null,
    voiceActive: false,
    failMode: {fail_mode!r},
    startCalls: 0,
    stopCalls: 0,
    getUserMediaCalls: 0,
    emitVoice(st) {{
      this.voiceActive = !!(st && st.active && st.state !== "error");
      if (this.opts && typeof this.opts.onVoiceState === "function") {{
        this.opts.onVoiceState(st);
      }}
    }},
  }};

  // 真实拦截 navigator.mediaDevices.getUserMedia，按 failMode 抛 NotAllowedError 或返回模拟音轨
  const fakeMediaDevices = {{
    async getUserMedia(constraints) {{
      window.__g812.getUserMediaCalls += 1;
      const mode = window.__g812.failMode;
      if (mode === "not_allowed") {{
        const err = new DOMException("Permission denied by user", "NotAllowedError");
        throw err;
      }}
      if (mode === "not_found") {{
        throw new DOMException("Requested device not found", "NotFoundError");
      }}
      if (mode === "xss_error") {{
        const err = new DOMException('<img src=x onerror="window.__xss=1"> Permission denied', "NotAllowedError");
        throw err;
      }}
      return {{
        getTracks() {{ return [{{ stop() {{}} }}]; }},
      }};
    }},
  }};
  try {{
    Object.defineProperty(navigator, "mediaDevices", {{
      configurable: true,
      value: fakeMediaDevices,
    }});
  }} catch (e) {{
    navigator.mediaDevices = fakeMediaDevices;
  }}

  window.SupaiSiteSDK = {{
    create(opts) {{
      window.__g812.opts = opts;
      return {{
        clientId: "cl_812_test",
        isVoiceActive() {{ return window.__g812.voiceActive; }},
        async init() {{
          if ({initial_mode!r} === "listening") {{
            window.__g812.emitVoice({{ state: "listening", detail: "boot_ok", active: true, muted: false, explicitOff: false }});
          }} else {{
            window.__g812.emitVoice({{ state: "off", detail: "initial_off", active: false, muted: false, explicitOff: true }});
          }}
          return {{
            task_no: 2372,
            reused: true,
            needs_consent: false,
            voice_default_on: true,
            voice_enabled_pref: {initial_mode!r} === "listening",
            permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          }};
        }},
        async pushState(po) {{ return {{ ok: true, seq: 1, po }}; }},
        async startVoice() {{
          window.__g812.startCalls += 1;
          const mode = window.__g812.failMode;
          if (mode === "ws_error") {{
            window.__g812.emitVoice({{
              state: "error",
              detail: "语音 WebSocket 建连失败（502）",
              active: false,
              muted: false,
              explicitOff: false,
              micError: false,
            }});
            throw new Error("语音 WebSocket 建连失败（502）");
          }}
          if (mode === "silent_error_state") {{
            // 模拟 SDK 内部捕获异常不 reject，只发出 state: "error" 并返回 ok: false
            window.__g812.emitVoice({{
              state: "error",
              detail: "麦克风权限被拒绝",
              active: false,
              muted: false,
              explicitOff: false,
              micError: true,
            }});
            return {{ ok: false, micError: true, error: "麦克风权限被拒绝" }};
          }}
          // 走真实 getUserMedia 路径
          await navigator.mediaDevices.getUserMedia({{ audio: true }});
          window.__g812.emitVoice({{
            state: "listening",
            detail: "connected_ok",
            active: true,
            muted: false,
            explicitOff: false,
          }});
          return {{ ok: true }};
        }},
        stopVoice() {{
          window.__g812.stopCalls += 1;
          window.__g812.emitVoice({{
            state: "off",
            detail: "user_disabled",
            active: false,
            muted: false,
            explicitOff: true,
          }});
        }},
        async toggleVoice() {{
          if (window.__g812.voiceActive) {{ this.stopVoice(); return false; }}
          await this.startVoice();
          return true;
        }},
        destroy() {{}},
      }};
    }},
  }};
}})();
"""


@pytest.fixture(scope="module")
def g812_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-812-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="812-e2e-secret",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        tonglu_api_base="",
        bridge_screenshot_cooldown_sec=0,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "812 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _wait_eval(page, expr: str, timeout: int = 8000):
    deadline = time.time() + timeout / 1000
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as exc:
            last = exc
        page.wait_for_timeout(80)
    raise AssertionError(f"等待超时: {expr}, last={last}")


def _assert_zero_errors(console_errors: list[str], page_errors: list[str], label: str) -> None:
    assert console_errors == [], f"{label} 存在 console error: {console_errors}"
    assert page_errors == [], f"{label} 存在 pageerror: {page_errors}"


def test_goal812_frontend_unit_bridge_and_voice_call_client(g812_server, browser):
    """前端单元测试：直接导入 SupaiSdkBridge 与 VoiceCallClient，逐项验证异常透传与状态机映射。"""
    page = open_page(browser, g812_server, 1024, 768, "g812-unit-owner")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"enabled": false}'),
    )
    try:
        goto_ready(page, g812_server["base_url"])
        res = page.evaluate(
            """async () => {
              const { SupaiSdkBridge } = await import('/js/supai-sdk-bridge.js');
              const { VoiceCallClient } = await import('/js/voice-call-client.js');

              // 1) SupaiSdkBridge.setVoiceEnabled(true) 在 startVoice 抛 NotAllowedError 时必须返回失败而非吞错
              const emitted1 = [];
              const bridge1 = new SupaiSdkBridge({
                onVoiceState: (vs) => emitted1.push(vs),
              });
              bridge1.state.status = "connected";
              bridge1.state.voiceOwned = true;
              bridge1.sdk = {
                isVoiceActive: () => false,
                async startVoice() {
                  throw new DOMException("Permission denied", "NotAllowedError");
                },
                stopVoice() {},
              };
              const rDenied = await bridge1.setVoiceEnabled(true);

              // 2) SupaiSdkBridge.setVoiceEnabled(true) 在 startVoice 抛普通建连异常时返回 ok=false + error
              const bridge2 = new SupaiSdkBridge({});
              bridge2.state.status = "connected";
              bridge2.state.voiceOwned = true;
              bridge2.sdk = {
                isVoiceActive: () => false,
                async startVoice() {
                  throw new Error("ws_handshake_failed");
                },
                stopVoice() {},
              };
              const rWsErr = await bridge2.setVoiceEnabled(true);

              // 3) SupaiSdkBridge.setVoiceEnabled(true) 在 SDK 不抛错但内部发出 state=error & micError=true 时仍判失败
              let capturedOnVoice = null;
              window.__kidsEnableSupaiSdk = true;
              const savedSdk = window.SupaiSiteSDK;
              const savedOwned = window.__kidsSupaiSdkVoiceOwned;
              const savedBridge = window.__kidsSupaiSdk;
              try {
                window.SupaiSiteSDK = {
                  create(opts) {
                    capturedOnVoice = opts.onVoiceState;
                    return {
                      clientId: "u_sdk_3",
                      isVoiceActive: () => false,
                      async init() {
                        opts.onVoiceState({ state: "off", detail: "init_off", active: false, explicitOff: true });
                        return { task_no: 1, permissions: ["voice:call"] };
                      },
                      async startVoice() {
                        opts.onVoiceState({ state: "error", detail: "麦克风未授权", active: false, micError: true, explicitOff: false });
                        return { ok: false, micError: true };
                      },
                      stopVoice() {
                        opts.onVoiceState({ state: "off", detail: "user_disabled", active: false, explicitOff: true });
                      },
                    };
                  },
                };
                const bridge3 = new SupaiSdkBridge({});
                await bridge3.init();
                const rSilentMic = await bridge3.setVoiceEnabled(true);

                // 4) VoiceCallClient.setEnabled(true) 在 SDK 失败时不得硬写 connected / "与波波实时通话中"
                window.__kidsSupaiSdkVoiceOwned = true;
                window.__kidsSupaiSdk = bridge1;
                const vc1 = new VoiceCallClient({ clientId: "u_vc_1" });
                const vcDenied = await vc1.setEnabled(true);

                window.__kidsSupaiSdk = bridge2;
                const vc2 = new VoiceCallClient({ clientId: "u_vc_2" });
                const vcWsErr = await vc2.setEnabled(true);

                // connect() 在 SDK 处于 error 态时也不得覆盖为 connected
                vc2.enabled = true;
                await vc2.connect({ auto: true });
                const vcConnectAfterErr = vc2.getState();

                // 5) SDK 真实进入 listening 时 VoiceCallClient.setEnabled(true) 才进入 connected
                let okActive = false;
                let okOnVoice = null;
                window.SupaiSiteSDK = {
                  create(opts) {
                    okOnVoice = opts.onVoiceState;
                    return {
                      clientId: "u_sdk_ok",
                      isVoiceActive: () => okActive,
                      async init() {
                        opts.onVoiceState({ state: "off", detail: "init_off", active: false, explicitOff: true });
                        return { task_no: 2, permissions: ["voice:call"] };
                      },
                      async startVoice() {
                        okActive = true;
                        opts.onVoiceState({ state: "listening", detail: "ok", active: true, explicitOff: false });
                        return { ok: true };
                      },
                      stopVoice() {
                        okActive = false;
                        opts.onVoiceState({ state: "off", detail: "user_disabled", active: false, explicitOff: true });
                      },
                    };
                  },
                };
                const bridgeOk = new SupaiSdkBridge({});
                await bridgeOk.init();
                window.__kidsSupaiSdkVoiceOwned = true;
                window.__kidsSupaiSdk = bridgeOk;
                const vcOk = new VoiceCallClient({ clientId: "u_vc_ok" });
                const vcConnected = await vcOk.setEnabled(true);
                const vcDisabled = await vcOk.setEnabled(false);

                return {
                  rDenied,
                  emitted1Last: emitted1[emitted1.length - 1] || null,
                  rWsErr,
                  rSilentMic,
                  vcDenied,
                  vcWsErr,
                  vcConnectAfterErr,
                  vcConnected,
                  vcDisabled,
                };
              } finally {
                window.SupaiSiteSDK = savedSdk;
                window.__kidsSupaiSdkVoiceOwned = savedOwned;
                window.__kidsSupaiSdk = savedBridge;
              }
            }"""
        )

        # 断言 1：NotAllowedError 不被静默吞掉
        assert res["rDenied"].get("ok") is False, f"startVoice NotAllowedError 不应返回成功: {res['rDenied']}"
        assert res["rDenied"].get("voiceState") == "error", res["rDenied"]
        assert res["rDenied"].get("voiceActive") is False, res["rDenied"]
        assert res["rDenied"].get("micError") is True, res["rDenied"]
        assert res["rDenied"].get("error"), f"缺少可读错误原因: {res['rDenied']}"
        assert res["emitted1Last"] and res["emitted1Last"].get("state") == "error", res["emitted1Last"]

        # 断言 2：普通建连异常返回失败
        assert res["rWsErr"].get("ok") is False, res["rWsErr"]
        assert res["rWsErr"].get("voiceState") == "error", res["rWsErr"]
        assert res["rWsErr"].get("voiceActive") is False, res["rWsErr"]
        assert res["rWsErr"].get("micError") is False, res["rWsErr"]
        assert res["rWsErr"].get("error"), res["rWsErr"]

        # 断言 3：不抛异常但发出 error / micError 也返回失败
        assert res["rSilentMic"].get("ok") is False, res["rSilentMic"]
        assert res["rSilentMic"].get("voiceState") == "error", res["rSilentMic"]
        assert res["rSilentMic"].get("micError") is True, res["rSilentMic"]

        # 断言 4：VoiceCallClient 在失败时不误显 connected / “实时通话中”
        assert res["vcDenied"]["status"] == "denied", res["vcDenied"]
        assert res["vcDenied"]["active"] is False, res["vcDenied"]
        assert "实时通话中" not in res["vcDenied"]["reason"], res["vcDenied"]
        assert "麦克风" in res["vcDenied"]["reason"] or "权限" in res["vcDenied"]["reason"], res["vcDenied"]

        assert res["vcWsErr"]["status"] == "error", res["vcWsErr"]
        assert res["vcWsErr"]["active"] is False, res["vcWsErr"]
        assert "实时通话中" not in res["vcWsErr"]["reason"], res["vcWsErr"]

        assert res["vcConnectAfterErr"]["status"] != "connected", res["vcConnectAfterErr"]
        assert "实时通话中" not in res["vcConnectAfterErr"]["reason"], res["vcConnectAfterErr"]

        # 断言 5：正常进入 listening 后才进入 connected，关闭后进入 disabled
        assert res["vcConnected"]["status"] == "connected", res["vcConnected"]
        assert res["vcConnected"]["active"] is True, res["vcConnected"]
        assert res["vcDisabled"]["status"] == "disabled", res["vcDisabled"]
        assert res["vcDisabled"]["enabled"] is False, res["vcDisabled"]

        _assert_zero_errors(console_errors, page_errors, "前端单元测试")
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "width,height,tag,strict_layout",
    [
        (390, 844, "mobile-390x844", False),
        (1024, 768, "ipad-1024x768", True),
    ],
)
def test_goal812_dual_viewport_e2e_mic_denied_error_and_normal_connect(
    g812_server, browser, shots_dir, width, height, tag, strict_layout
):
    """双视口（390×844 手机端 + 1024×768 iPad 横屏）真实浏览器回归：拒权/建连失败不误显通话中，正常建连恢复通话中。"""
    page = open_page(browser, g812_server, width, height, f"g812-{tag}")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"enabled": true}'),
    )
    try:
        page.add_init_script(_build_sdk_mock_script(initial_mode="off", fail_mode="not_allowed"))
        goto_ready(page, g812_server["base_url"])
        _wait_eval(page, "window.__kidsSupaiSdkVoiceOwned === true", 6000)

        if strict_layout:
            assert_layout(page, width, height, f"{tag} 首页")
        else:
            m = layout_metrics(page)
            assert m["iw"] == width and m["ih"] == height, m
            assert m["scrollW"] <= width, f"{tag} 横向溢出: {m}"
            assert m["outside"] == [], f"{tag} 元素越界: {m['outside']}"

        # 场景 1：getUserMedia 抛出 NotAllowedError，点击「波波语音通话开关」
        page.click('[data-testid="call-toggle"]')
        _wait_eval(page, "window.__g812.getUserMediaCalls >= 1", 4000)
        page.wait_for_timeout(180)

        call_status = page.get_attribute('[data-testid="call-toggle"]', "data-call-status")
        call_classes = page.get_attribute('[data-testid="call-toggle"]', "class") or ""
        call_label = (page.locator("#call-label").text_content() or "").strip()
        call_title = page.get_attribute('[data-testid="call-toggle"]', "title") or ""
        call_pressed = page.get_attribute('[data-testid="call-toggle"]', "aria-pressed")
        toast_text = page.locator('[data-testid="toast"]').inner_text().strip()
        st = get_state(page)

        shot(page, shots_dir, f"812-{tag}-01-mic-denied.png")

        assert call_status == "denied", f"{tag} 期望 denied，实际 {call_status}（st={st['voiceCall']}）"
        assert "error" in call_classes.split() and "live" not in call_classes.split(), f"{tag} 按钮样式未进入错误态: {call_classes}"
        assert call_label == "通话受限", f"{tag} 拒权时标签应为“通话受限”，实际={call_label}"
        if strict_layout:
            assert page.locator("#call-label").inner_text().strip() == "通话受限"
        assert call_pressed == "false", f"{tag} 拒权时 aria-pressed 应为 false，实际={call_pressed}"
        assert "实时通话中" not in call_title, f"{tag} title 不得误显实时通话中: {call_title}"
        assert "实时通话中" not in toast_text, f"{tag} toast 不得误显实时通话中: {toast_text}"
        assert "麦克风" in call_title or "权限" in call_title, f"{tag} title 缺少拒权提示: {call_title}"
        assert "麦克风" in toast_text or "权限" in toast_text, f"{tag} toast 缺少拒权提示: {toast_text}"
        assert st["voiceCall"]["status"] == "denied"
        assert st["voiceCall"]["active"] is False
        assert st["subtitle"]["voiceCallMuted"] is False, "语音建连失败时不应静音常规播报"

        # 场景 2：SDK 异步发出 onVoiceState({ state: "error" })（非拒权建连错误），app.js 必须映射为 error 而非 standby
        page.evaluate(
            """() => {
              window.__g812.emitVoice({
                state: "error",
                detail: "语音网关暂时不可用",
                active: false,
                muted: false,
                explicitOff: false,
                micError: false,
              });
            }"""
        )
        page.wait_for_timeout(120)
        err_status = page.get_attribute('[data-testid="call-toggle"]', "data-call-status")
        err_label = (page.locator("#call-label").text_content() or "").strip()
        err_title = page.get_attribute('[data-testid="call-toggle"]', "title") or ""
        assert err_status == "error", f"{tag} SDK state=error 应映射为 error，实际={err_status}"
        assert err_status != "standby", f"{tag} SDK state=error 不得降级为 standby"
        assert err_label == "已离线", f"{tag} 错误态标签应为“已离线”，实际={err_label}"
        assert "语音网关暂时不可用" in err_title, f"{tag} 错误原因未透传: {err_title}"

        # 场景 3：模拟用户允许麦克风权限后重新点击开关 -> 正常建连进入 connected / “通话中”
        page.evaluate("window.__g812.failMode = 'ok'")
        page.click('[data-testid="call-toggle"]')
        _wait_eval(page, "document.querySelector('[data-testid=\"call-toggle\"]').dataset.callStatus === 'connected'", 4000)
        page.wait_for_timeout(150)

        ok_label = (page.locator("#call-label").text_content() or "").strip()
        ok_pressed = page.get_attribute('[data-testid="call-toggle"]', "aria-pressed")
        ok_classes = page.get_attribute('[data-testid="call-toggle"]', "class") or ""
        ok_st = get_state(page)
        assert ok_label == "通话中", f"{tag} 正常建连应显示“通话中”，实际={ok_label}"
        if strict_layout:
            assert page.locator("#call-label").inner_text().strip() == "通话中"
        assert "live" in ok_classes.split() and "error" not in ok_classes.split(), f"{tag} 建连样式异常: {ok_classes}"
        assert ok_pressed == "true", f"{tag} 正常建连 aria-pressed 应为 true"
        assert ok_st["voiceCall"]["status"] == "connected"
        assert ok_st["voiceCall"]["active"] is True

        # 验证正常建连后依然无横向溢出
        m_after = layout_metrics(page)
        assert m_after["scrollW"] <= width, f"{tag} 建连后横向溢出: {m_after}"
        assert m_after["outside"] == [], f"{tag} 建连后元素越界: {m_after['outside']}"
        shot(page, shots_dir, f"812-{tag}-02-connected.png")

        # 再次点击关闭 AI 通话 -> 进入 disabled / “通话已关”
        page.click('[data-testid="call-toggle"]')
        _wait_eval(page, "document.querySelector('[data-testid=\"call-toggle\"]').dataset.callStatus === 'disabled'", 4000)
        assert (page.locator("#call-label").text_content() or "").strip() == "通话已关"
        assert page.get_attribute('[data-testid="call-toggle"]', "aria-pressed") == "false"

        _assert_zero_errors(console_errors, page_errors, tag)
    finally:
        close_page(page)


def test_goal812_xss_and_security_validation(g812_server, browser):
    """安全校验：SDK 错误详情含恶意 HTML/JS 负载时仅按纯文本展示，0 脚本执行、0 凭据泄露。"""
    page = open_page(browser, g812_server, 390, 844, "g812-security")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"enabled": true}'),
    )
    try:
        page.add_init_script(_build_sdk_mock_script(initial_mode="off", fail_mode="xss_error"))
        goto_ready(page, g812_server["base_url"])
        _wait_eval(page, "window.__kidsSupaiSdkVoiceOwned === true", 6000)

        # 1. startVoice 抛含 XSS 负载的 NotAllowedError
        page.click('[data-testid="call-toggle"]')
        _wait_eval(page, "window.__g812.getUserMediaCalls >= 1", 4000)
        page.wait_for_timeout(150)

        # 2. 异步 onVoiceState 注入二次 XSS 负载
        page.evaluate(
            """() => {
              window.__g812.emitVoice({
                state: "error",
                detail: '"><svg onload="window.__xss=2">连接异常',
                active: false,
                explicitOff: false,
                micError: false,
              });
            }"""
        )
        page.wait_for_timeout(150)

        sec = page.evaluate(
            """() => {
              const toast = document.querySelector('[data-testid="toast"]');
              const btn = document.querySelector('[data-testid="call-toggle"]');
              const stJson = JSON.stringify(window.__kidsIsland.getState());
              return {
                xss: window.__xss === undefined ? null : window.__xss,
                toastChildEls: toast ? toast.querySelectorAll('img,svg,script').length : -1,
                btnInjectedEls: btn ? btn.querySelectorAll('img,script').length : -1,
                toastText: toast ? toast.textContent : "",
                btnTitle: btn ? btn.getAttribute("title") : "",
                leaksSecret: stJson.includes("812-e2e-secret") || stJson.includes("kids.db"),
              };
            }"""
        )

        assert sec["xss"] is None, f"发生 XSS 执行: {sec}"
        assert sec["toastChildEls"] == 0, f"toast 被注入 HTML 元素: {sec}"
        assert sec["btnInjectedEls"] == 0, f"btnCall 被注入 HTML 元素: {sec}"
        assert sec["leaksSecret"] is False, f"前端状态泄露后端敏感信息: {sec}"
        assert "连接异常" in sec["btnTitle"], sec

        _assert_zero_errors(console_errors, page_errors, "安全与 XSS 校验")
    finally:
        close_page(page)
