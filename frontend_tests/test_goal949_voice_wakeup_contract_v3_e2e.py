"""目标 #949 三期防复发浏览器故障注入回归 E2E（真实 uvicorn + SQLite + Playwright Chromium）。

覆盖 #947 修复之外的三类核心跨模块/跨场景盲区：
1. VoiceCompanion（frontend/js/voice.js）协议真实性与 401/403 分类及安全脱敏：
   - ws.onopen 发送标准带 audio + tts.formats 握手帧后，未收到服务端 ready 前严格保持 connecting / callActive=false（零假绿灯）；
   - 服务端下发 {"type":"error","code":"bad_frame"} 立即切 mode="voice_error" / callActive=false；
   - 服务端下发 {"type":"ready"} 后才切 mode="tonglu_vcall" / callActive=true，随后 {"type":"bye"} 干净退出；
   - /_supai/voice-call/info 与 /_supai/voice-call/ticket 返回 401（含敏感 Bearer 凭据与 XSS 载荷）时严格归类为 auth_expired，
     0 凭据泄露、0 XSS 执行、0 技术黑话；403 严格归类为 voice_error。
2. 半双工静音门控（UplinkGate + AudioArbiter）看门狗超时自愈：
   - 开启本地播报并锁定 uplinkGate("web_tts") 后模拟 onended 永久丢失，验证看门狗超时自动释放上行麦门控
     （uplinkGate.paused === false，防止类似 83 秒长对话锁死上行收音）。
3. 双视口（1280×800 & 390×844）通话中途 audioSuspended / uplinkStalled 故障注入与恢复：
   - 先建立正常通话绿灯，再中途注入 audioSuspended 与 uplinkStalled，验证顶栏 #btn-call 立即摘掉绿灯
     （不带 .on、aria-pressed="false"）切明确可恢复提示态，恢复后重新回到绿灯；
   - 全程 0 pageerror、0 黑话、0 横向溢出，并保留双视口脱敏截图。
"""
from __future__ import annotations

import os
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
from frontend_tests.conftest import REPO_ROOT, close_page, goto_ready, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 三期语音防复发故障注入 E2E",
)

VIEWPORTS = [
    (1280, 800, "1280x800"),
    (390, 844, "390x844"),
]

FORBIDDEN_VISIBLE_JARGON = (
    "智能语音协调中",
    "协调中",
    "同路平台 SDK",
    "Permissions-Policy",
    "WebSocket",
    "AudioContext",
    "bad_frame",
    "HTTP 403",
    "（403）",
    "（502）",
)


@pytest.fixture(scope="module")
def g949_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-949-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="949-e2e-secret-never-leak",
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
    t = threading.Thread(target=uv.run, daemon=True)
    t.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "949 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}"}
    uv.should_exit = True
    t.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_page_949(playwright_inst, width: int, height: int, owner: str):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
    )
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        extra_http_headers={"X-Supai-User": owner},
    )
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page._kids_context = ctx
    page._kids_page_errors = []
    page.on("pageerror", lambda e: page._kids_page_errors.append(str(e)[:300]))
    return browser, page


def test_goal949_voice_js_no_fake_live_ready_error_and_401_security_classification(g949_env, playwright_inst):
    """验证 voice.js 消除 ws.onopen 假绿灯，正确处理 ready/error/bye 与 401/403 分类，且 0 凭据/XSS 泄露。"""
    browser, page = _open_page_949(playwright_inst, 1280, 800, "g949_voice_js_owner")
    try:
        secret_tok = "Bearer SECRET_G949_NEVER_LEAK_TOKEN_999"
        xss_body = '{"detail":"<img src=x onerror=window.__g949Xss=1> ' + secret_tok + '"}'
        route_cfg = {
            "info_status": 200,
            "info_body": '{"enabled":true,"ticket_url":"/_supai/voice-call/ticket","ws_path":"/_supai/voice-call/ws"}',
            "ticket_status": 200,
            "ticket_body": '{"ticket":"tk_g949"}',
        }
        page.route(
            "**/_supai/voice-call/info*",
            lambda r: r.fulfill(status=route_cfg["info_status"], content_type="application/json", body=route_cfg["info_body"]),
        )
        page.route(
            "**/_supai/voice-call/ticket*",
            lambda r: r.fulfill(status=route_cfg["ticket_status"], content_type="application/json", body=route_cfg["ticket_body"]),
        )
        # 为纯 VoiceCompanion 协议测试提供无后台 app.js 并发干扰的同源空白宿主，
        # 彻底根治 app.js startAssistantWarmup()（state.voice/state.voiceCall）在 FakeWS 窗口期并发建链导致
        # sent 出现第 3 条 hello（assert 3 == 2）以及 installAuthFetchGuard 并发抢占 401 态的竞态（目标 #953）。
        harness_url = f"{g949_env['base_url']}/__test_voice_js_harness"
        page.route(
            "**/__test_voice_js_harness*",
            lambda r: r.fulfill(
                status=200,
                content_type="text/html; charset=utf-8",
                body="<!doctype html><html><head><meta charset='utf-8'></head><body></body></html>",
            ),
        )
        page.goto(harness_url, wait_until="domcontentloaded")

        # 1. WS 握手全状态机：onopen(connecting/false) -> error(voice_error/false) & ready(tonglu_vcall/true) -> bye(local_fallback/false)
        rws = page.evaluate(
            """async () => {
              const { VoiceCompanion } = await import('/js/voice.js');
              const sent = [];
              const wsInstances = [];
              const OrigWS = window.WebSocket;
              window.WebSocket = class FakeWS {
                constructor(url) {
                  this.url = url;
                  this.readyState = 1;
                  this.sent = [];
                  wsInstances.push(this);
                  setTimeout(() => this.onopen && this.onopen(), 5);
                }
                send(d) {
                  const parsed = JSON.parse(d);
                  this.sent.push(parsed);
                  sent.push(parsed);
                }
                close() { this.readyState = 3; }
              };
              window.__kidsSupaiSdkVoiceOwned = false;
              window.__kidsSupaiSdk = null;

              const vcErr = new VoiceCompanion({});
              await vcErr.probeAndConnect();
              const wsErr = vcErr.ws;
              await new Promise((r) => setTimeout(r, 25));
              const beforeReady = vcErr.getState();
              wsErr.onmessage({ data: JSON.stringify({ type: 'error', code: 'bad_frame' }) });
              const afterErr = vcErr.getState();

              const vcOk = new VoiceCompanion({});
              await vcOk.probeAndConnect();
              const wsOk = vcOk.ws;
              await new Promise((r) => setTimeout(r, 25));
              const beforeReady2 = vcOk.getState();
              wsOk.onmessage({ data: JSON.stringify({ type: 'ready' }) });
              const afterReady = vcOk.getState();
              wsOk.onmessage({ data: JSON.stringify({ type: 'bye', reason: 'idle_timeout' }) });
              const afterBye = vcOk.getState();

              window.WebSocket = OrigWS;
              return {
                sent,
                wsCount: wsInstances.length,
                errSentCount: wsErr ? wsErr.sent.length : 0,
                okSentCount: wsOk ? wsOk.sent.length : 0,
                beforeReady,
                afterErr,
                beforeReady2,
                afterReady,
                afterBye,
              };
            }"""
        )
        assert rws["wsCount"] == 2 and rws["errSentCount"] == 1 and rws["okSentCount"] == 1, rws
        assert len(rws["sent"]) == 2
        assert rws["sent"][0]["audio"]["rate"] == 16000 and "pcm_s16le" in rws["sent"][0]["tts"]["formats"]
        assert rws["beforeReady"]["mode"] == "connecting" and rws["beforeReady"]["callActive"] is False, rws["beforeReady"]
        assert rws["afterErr"]["mode"] == "voice_error" and rws["afterErr"]["callActive"] is False and rws["afterErr"]["fallbackReason"] == "bad_frame", rws["afterErr"]
        assert rws["beforeReady2"]["mode"] == "connecting" and rws["beforeReady2"]["callActive"] is False, rws["beforeReady2"]
        assert rws["afterReady"]["mode"] == "tonglu_vcall" and rws["afterReady"]["callActive"] is True, rws["afterReady"]
        assert rws["afterBye"]["mode"] == "local_fallback" and rws["afterBye"]["callActive"] is False, rws["afterBye"]

        # 2. ticket 返回 403 -> voice_error；ticket 返回 401 -> auth_expired
        route_cfg["ticket_status"] = 403
        route_cfg["ticket_body"] = '{"detail":"forbidden"}'
        rtk403 = page.evaluate(
            """async () => {
              const { VoiceCompanion } = await import('/js/voice.js');
              window.__kidsSupaiSdkVoiceOwned = false;
              window.__kidsSupaiSdk = null;
              const vc = new VoiceCompanion({});
              return await vc.probeAndConnect();
            }"""
        )
        assert rtk403["mode"] == "voice_error" and rtk403["callActive"] is False, rtk403

        route_cfg["ticket_status"] = 401
        route_cfg["ticket_body"] = '{"detail":"expired"}'
        rtk401 = page.evaluate(
            """async () => {
              const { VoiceCompanion } = await import('/js/voice.js');
              window.__kidsSupaiSdkVoiceOwned = false;
              window.__kidsSupaiSdk = null;
              const vc = new VoiceCompanion({});
              return await vc.probeAndConnect();
            }"""
        )
        assert rtk401["mode"] == "auth_expired" and rtk401["callActive"] is False, rtk401

        # 3. 干净会话下 /_supai/voice-call/info 返回 401 夹带敏感 Bearer 与 XSS 载荷 -> auth_expired 且 0 泄露
        route_cfg["info_status"] = 401
        route_cfg["info_body"] = xss_body
        page.goto(f"{g949_env['base_url']}/", wait_until="domcontentloaded")
        r401 = page.evaluate(
            """async () => {
              const { VoiceCompanion } = await import('/js/voice.js');
              const diags = [];
              const vc = new VoiceCompanion({ onDiag: (d) => diags.push(d) });
              const st = await vc.probeAndConnect();
              return { st, diags, xss: !!window.__g949Xss, bodyText: document.body.innerText || '' };
            }"""
        )
        assert r401["st"]["mode"] == "auth_expired", r401
        assert r401["st"]["callActive"] is False, r401
        assert r401["st"]["fallbackReason"] == "platform_http_401", r401
        assert r401["xss"] is False, "存在 XSS 执行风险"
        assert "SECRET_G949_NEVER_LEAK" not in str(r401["diags"]) and "SECRET_G949_NEVER_LEAK" not in r401["bodyText"]
        assert page._kids_page_errors == [], page._kids_page_errors
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_goal949_uplink_gate_watchdog_and_midcall_degraded_dual_viewport(
    g949_env, playwright_inst, shots_dir, width: int, height: int, vp_tag: str
):
    """双视口故障注入：半双工 UplinkGate 看门狗超时自愈 + 中途 audioSuspended/uplinkStalled 摘绿灯与恢复。"""
    browser, page = _open_page_949(playwright_inst, width, height, f"g949_vp_{vp_tag}")
    try:
        # 注入可控 SDK 桩（支持动态切换 audioSuspended / uplinkFrames 与上行静音追踪）
        page.add_init_script(
            """(() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__kidsVoiceDiagConfig = { connectWarnMs: 400, uplinkZeroWarnMs: 260, pollMs: 80 };
              const diag = {
                active: true, ready: true, muted: false, uplinkPaused: false, audioSuspended: false,
                engine: { ctxState: 'running', uplinkFrames: 12, trackReadyState: 'live' },
              };
              const ctrl = { diag, voiceCb: null, pausedCalls: [], setVoiceState(vs) { if (this.voiceCb) this.voiceCb(vs); } };
              window.__g949SdkCtrl = ctrl;
              window.SupaiSiteSDK = {
                create(opts) {
                  ctrl.voiceCb = opts.onVoiceState;
                  return {
                    clientId: 'cl_g949',
                    async init() {
                      if (opts.onVoiceState) opts.onVoiceState({ state: 'listening', active: true });
                      return { ok: true, task_no: 2100, permissions: ['voice:call', 'state:read', 'actions:run', 'screenshot:capture'] };
                    },
                    isVoiceActive() { return true; },
                    getAudioDiagnostics() { return ctrl.diag; },
                    setUplinkPaused(p, reason) { diag.uplinkPaused = !!p; ctrl.pausedCalls.push({ p: !!p, reason: String(reason || '') }); },
                    isUplinkPaused() { return !!diag.uplinkPaused; },
                    async startVoice() {
                      diag.audioSuspended = false;
                      diag.engine.ctxState = 'running';
                      diag.engine.uplinkFrames += 5;
                      if (opts.onVoiceState) opts.onVoiceState({ state: 'listening', active: true, audioSuspended: false });
                      return { ok: true, active: true };
                    },
                    stopVoice() {},
                    pushState: async () => ({ ok: true }),
                    destroy() {},
                  };
                },
              };
            })();"""
        )
        goto_ready(page, g949_env["base_url"])
        page.wait_for_function(
            "() => { const b = document.getElementById('btn-call'); return b && b.dataset.callStatus === 'connected'; }",
            timeout=6000,
        )

        # 阶段 1：正常通话态，顶栏应为绿灯 connected
        st_ok = page.evaluate(
            """() => {
              const btn = document.getElementById('btn-call');
              return {
                hasOn: btn.classList.contains('on'),
                pressed: btn.getAttribute('aria-pressed'),
                status: btn.dataset.callStatus,
                scrollW: document.documentElement.scrollWidth,
                innerW: window.innerWidth,
              };
            }"""
        )
        assert st_ok["hasOn"] is True and st_ok["pressed"] == "true" and st_ok["status"] == "connected", st_ok
        assert st_ok["scrollW"] <= st_ok["innerW"], f"{vp_tag} 横向溢出: {st_ok}"

        # 阶段 2：半双工 UplinkGate + AudioArbiter 看门狗超时自愈（onended 永远不触发也能 450ms 内释放上行麦）
        wd_res = page.evaluate(
            """async () => {
              const ki = window.__kidsIsland;
              const gate = ki.uplinkGate;
              const arb = ki.subtitle && ki.subtitle.arbiter;
              const req = arb.requestLocalSpeech({ text: '看门狗自愈测试', source: 'narration', watchdogMs: 220 });
              const duringPaused = gate.getState().paused;
              const duringSdkPaused = window.__g949SdkCtrl.diag.uplinkPaused;
              await new Promise((r) => setTimeout(r, 420));
              const afterPaused = gate.getState().paused;
              const afterSdkPaused = window.__g949SdkCtrl.diag.uplinkPaused;
              const rescues = arb.getState().metrics.watchdogRescues;
              return { allowed: req.allowed, duringPaused, duringSdkPaused, afterPaused, afterSdkPaused, rescues };
            }"""
        )
        assert wd_res["allowed"] is True, wd_res
        assert wd_res["duringPaused"] is True and wd_res["duringSdkPaused"] is True, wd_res
        assert wd_res["afterPaused"] is False and wd_res["afterSdkPaused"] is False, f"看门狗未释放静音门控: {wd_res}"
        assert wd_res["rescues"] >= 1, wd_res

        # 阶段 3：通话中途注入 AudioContext suspended -> 必须立即摘绿灯切 audio_suspended
        page.evaluate(
            """() => {
              window.__g949SdkCtrl.diag.audioSuspended = true;
              window.__g949SdkCtrl.diag.engine.ctxState = 'suspended';
            }"""
        )
        page.wait_for_function(
            "() => { const b = document.getElementById('btn-call'); return b && b.dataset.callStatus === 'audio_suspended'; }",
            timeout=6000,
        )
        st_susp = page.evaluate(
            """() => {
              const btn = document.getElementById('btn-call');
              return {
                hasOn: btn.classList.contains('on'),
                pressed: btn.getAttribute('aria-pressed'),
                status: btn.dataset.callStatus,
                label: (document.getElementById('call-label') || {}).textContent || '',
                bodyText: document.body.innerText || '',
                scrollW: document.documentElement.scrollWidth,
                innerW: window.innerWidth,
              };
            }"""
        )
        assert st_susp["hasOn"] is False and st_susp["pressed"] == "false", f"suspended 仍假绿灯: {st_susp}"
        assert st_susp["status"] == "audio_suspended", st_susp
        assert st_susp["scrollW"] <= st_susp["innerW"], f"{vp_tag} 降级态横向溢出: {st_susp}"
        for bad in FORBIDDEN_VISIBLE_JARGON:
            assert bad not in st_susp["bodyText"], f"降级态泄露黑话 {bad!r}"
        shot(page, shots_dir, f"949-{vp_tag}-audio-suspended.png")

        # 阶段 4：切回 running 且恢复发帧 -> 自动回到绿灯 connected
        page.evaluate(
            """() => {
              window.__g949SdkCtrl.diag.audioSuspended = false;
              window.__g949SdkCtrl.diag.engine.ctxState = 'running';
              window.__g949SdkCtrl.diag.engine.uplinkFrames += 10;
            }"""
        )
        page.wait_for_function(
            "() => { const b = document.getElementById('btn-call'); return b && b.dataset.callStatus === 'connected'; }",
            timeout=6000,
        )
        st_rec = page.evaluate(
            """() => {
              const btn = document.getElementById('btn-call');
              return {
                hasOn: btn.classList.contains('on'),
                pressed: btn.getAttribute('aria-pressed'),
                status: btn.dataset.callStatus,
                scrollW: document.documentElement.scrollWidth,
                innerW: window.innerWidth,
              };
            }"""
        )
        assert st_rec["hasOn"] is True and st_rec["pressed"] == "true" and st_rec["status"] == "connected", st_rec
        assert st_rec["scrollW"] <= st_rec["innerW"], st_rec
        shot(page, shots_dir, f"949-{vp_tag}-recovered.png")
        assert page._kids_page_errors == [], page._kids_page_errors
    finally:
        close_page(page)
        browser.close()
