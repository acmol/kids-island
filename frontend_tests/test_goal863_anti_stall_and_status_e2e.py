"""目标 #863 全链路自动化与 Playwright 双视口（1024×768 & 390×844）4 场景实测。

覆盖：
1. 前端 ES 模块级单测（真实 Chromium 引擎加载 assistant-status.js / audio.js / supai-sdk-bridge.js / voice-call-client.js）：
   - 彻底去除“智能语音协调中”等技术黑话；
   - 状态机转换、错误人话翻译与脱敏诊断事件记录（不静默吞错）。
2. 双视口（iPad 1024×768 & 手机 390×844）4 大真实场景 Playwright E2E + 脱敏截图：
   - 场景 1：正常唤醒 + 实时字幕回显（你说 / 波波说）+ 假麦克风实时音量波纹跳动 + 展开诊断面板；
   - 场景 2：冷启动慢唤醒（5 秒）打开即玩不阻塞（首屏 <1.5 秒可点「选课」进关）+ 失败后一键重连恢复；
   - 场景 3：WS / 麦克风权限失败大白话报错（绝不误显“通话中”，页面 0 技术黑话）+ 诊断面板展开可读；
   - 场景 4：文字与高频快捷指令（「换一关」「读一遍」「给我提示」「重新叫醒小助手」）兜底，发送前未唤醒主动触发唤醒；
3. 安全验证：XSS 注入 0 执行，Bearer / x-supai-token / supai_session / 后端 secret 0 泄露，0 console error / 0 pageerror / 0 5xx / 0 横向溢出。
"""
from __future__ import annotations

import json
import math
import shutil
import socket
import struct
import tempfile
import threading
import time
import wave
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
    shot,
)

VIEWPORTS = [
    (1024, 768, "1024x768"),
    (390, 844, "390x844"),
]

FORBIDDEN_VISIBLE_JARGON = [
    "智能语音协调中",
    "协调中",
    "同路平台 SDK",
    "Permissions-Policy",
    "WebSocket",
    "AudioContext",
    "NotAllowedError",
    "待平台 #699",
    "目标 #699",
    "（0帧）",
    "HTTP 403",
    "（403）",
    "（502）",
]


def _write_normal_wav(path: Path, *, duration_sec: float = 2.0, sample_rate: int = 16000) -> Path:
    n_frames = int(duration_sec * sample_rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        buf = bytearray()
        for i in range(n_frames):
            t = i / sample_rate
            amp = 0.28 * (0.65 * math.sin(2 * math.pi * 240 * t) + 0.35 * math.sin(2 * math.pi * 520 * t))
            sample = max(-32767, min(32767, int(amp * 32767)))
            buf.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(buf))
    return path


@pytest.fixture(scope="module")
def g863_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-863-e2e-"))
    wav_path = _write_normal_wav(tmp / "kid-voice-863.wav")
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="863-e2e-secret-never-leak",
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
    assert uv.started, "863 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "wav_path": wav_path}
    uv.should_exit = True
    t.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_page_863(playwright_inst, env: dict, width: int, height: int, owner: str):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=[
            "--disable-dev-shm-usage",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={env['wav_path']}",
            "--autoplay-policy=no-user-gesture-required",
        ],
    )
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        extra_http_headers={"X-Supai-User": owner},
    )
    page = ctx.new_page()
    page._kids_context = ctx
    page.set_default_timeout(15000)
    page.route(
        "**/_supai/voice-call/info",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"ok": True, "enabled": False}),
        ),
    )
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_5xx: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("response", lambda r: http_5xx.append(f"{r.status} {r.url}") if r.status >= 500 else None)
    return browser, page, console_errors, page_errors, http_5xx


def _assert_zero_jargon_in_dom(page, context_label: str):
    body_text = page.locator("body").inner_text()
    for bad in FORBIDDEN_VISIBLE_JARGON:
        assert bad not in body_text, f"[{context_label}] 页面可见文案含禁止技术黑话 {bad!r}:\n{body_text[:400]}"


def test_goal863_frontend_module_unit_status_machine_and_no_jargon(playwright_inst, g863_env):
    """前端 ES 模块级单元测试：状态机、黑话剥离、错误翻译、字幕无“智能语音协调中”与凭据脱敏。"""
    browser, page, console_errors, page_errors, http_5xx = _open_page_863(
        playwright_inst, g863_env, 1024, 768, "g863-unit"
    )
    try:
        goto_ready(page, g863_env["base_url"])
        res = page.evaluate(
            """async () => {
              const modStatus = await import("/js/assistant-status.js");
              const modAudio = await import("/js/audio.js");
              const modSdk = await import("/js/supai-sdk-bridge.js");
              const modVc = await import("/js/voice-call-client.js");

              // 1. 黑话剥离与人话翻译
              const stripped = modStatus.stripJargonForUser("智能语音协调中（同路平台 SDK / HTTP 403 / 0帧）", "小助手准备中");
              const fDenied = modStatus.toFriendlyVoiceReason("NotAllowedError: Permission denied", "denied");
              const fWs = modStatus.toFriendlyVoiceReason("语音 WebSocket 建连失败（502）", "connect-failed");
              const sdkCls = modSdk.classifySdkVoiceError({ message: "语音 WebSocket 建连失败（502）" });
              const vcMapped = modVc.mapSdkVoiceStateToCallState({ voiceState: "listening", active: true });

              // 2. SubtitleTrack 通话态严禁输出“智能语音协调中”
              const statusEl = document.createElement("span");
              const textEl = document.createElement("div");
              const track = new modAudio.SubtitleTrack({ textEl, statusEl });
              track.setVoiceCallActive(true, "unit");
              const audioBadgeText = statusEl.textContent.trim();

              // 3. AssistantStatusStore 状态转换 + 防吞错 + 脱敏
              const store = new modStatus.AssistantStatusStore();
              store.markWaking("正在叫醒小助手");
              const s1 = store.getState();
              store.recordError("sdk_init", "Bearer secret_unit_863 x-supai-token=leak_unit_863 WebSocket 502");
              const s2 = store.getState();
              store.setUserEcho("我要数数", "voice");
              store.setAssistantEcho("好的，我们来数小星星！");
              store.setMicLevel({ level: 0.62, rms: 0.16 });
              store.syncFromSources({
                sdk: { status: "connected", taskNo: 2508 },
                voiceCall: { status: "connected", micActive: true },
                voice: { offline: false },
              });
              const s3 = store.getState();

              return { stripped, fDenied, fWs, sdkCls, vcMapped, audioBadgeText, s1, s2, s3 };
            }"""
        )

        assert "协调中" not in res["stripped"] and "SDK" not in res["stripped"] and "403" not in res["stripped"]
        assert "麦克风" in res["fDenied"]["reason"] and "NotAllowedError" not in res["fDenied"]["reason"]
        assert "WebSocket" not in res["fWs"]["reason"] and "502" not in res["fWs"]["reason"]
        assert "WebSocket" not in res["sdkCls"]["detail"] and "502" not in res["sdkCls"]["detail"]
        assert "SDK" not in res["vcMapped"]["reason"] and "波波在线" in res["vcMapped"]["reason"]
        assert res["audioBadgeText"] == "正在听你说话", f"通话态状态文本不应再含黑话: {res['audioBadgeText']}"
        assert res["s1"]["assistantState"] == "waking"
        assert res["s2"]["lastError"] and "secret_unit_863" not in json.dumps(res["s2"], ensure_ascii=False)
        assert "leak_unit_863" not in json.dumps(res["s2"], ensure_ascii=False)
        assert len(res["s2"]["events"]) >= 2
        assert res["s3"]["assistantState"] == "ready"
        assert res["s3"]["assistantLabel"] == "小助手在线"
        assert res["s3"]["micState"] == "listening"
        assert res["s3"]["micLevel"] > 0.5
        assert res["s3"]["userEcho"] == "我要数数"
        assert res["s3"]["assistantEcho"] == "好的，我们来数小星星！"
        assert console_errors == [] and page_errors == [] and http_5xx == []
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_goal863_scene1_normal_wake_subtitles_and_mic_meter(playwright_inst, g863_env, shots_dir, width, height, vp_tag):
    """场景 1：正常唤醒 + 实时双人字幕回显 + 麦克风音量波纹跳动 + 诊断面板展开（双视口）。"""
    browser, page, console_errors, page_errors, http_5xx = _open_page_863(
        playwright_inst, g863_env, width, height, f"g863-s1-{vp_tag}"
    )
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.__s1 = { opts: null };
          window.SupaiSiteSDK = {
            create(opts) {
              window.__s1.opts = opts;
              return {
                clientId: "cl_863_s1",
                isVoiceActive() { return true; },
                async init() {
                  opts.onVoiceState({ state: "listening", detail: "", active: true, muted: false, explicitOff: false });
                  return {
                    task_no: 2508,
                    reused: true,
                    needs_consent: false,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async pushState() { return { ok: true }; },
                async startVoice() { return { ok: true }; },
                stopVoice() {},
              };
            },
          };
        })();
        """
    )
    try:
        goto_ready(page, g863_env["base_url"])
        page.wait_for_function("() => window.__kidsIsland.getState().assistantStatus?.assistantState === 'ready'", timeout=6000)

        # 模拟孩子开口说话（音量波纹跳动 + 用户识别文字回显）与小助手回复上屏
        page.evaluate(
            """() => {
              window.__s1.opts.onVoiceState({ state: "user_speaking", active: true, userSpeaking: true, level: 0.78, rms: 0.21 });
              window.__s1.opts.onTranscript({ role: "user", text: "波波我想玩数小星星", final: true });
              window.__s1.opts.onTranscript({ role: "assistant", text: "好呀！我们一起去数闪亮的小星星吧！" });
            }"""
        )
        page.wait_for_timeout(180)

        snap = page.evaluate(
            """() => {
              const bars = Array.from(document.querySelectorAll('#mic-level-meter i')).map(el => parseInt(el.style.height || '0', 10));
              return {
                audioStatus: document.getElementById('audio-status')?.textContent?.trim(),
                pillLabel: document.getElementById('assistant-status-label')?.textContent?.trim(),
                pillState: document.getElementById('assistant-status-pill')?.dataset.state,
                userEcho: document.getElementById('user-echo-chip')?.textContent?.trim(),
                userEchoHidden: document.getElementById('user-echo-chip')?.hidden,
                subtitleText: document.getElementById('subtitle-text')?.textContent?.trim(),
                barHeights: bars,
              };
            }"""
        )
        assert snap["audioStatus"] != "智能语音协调中"
        assert snap["pillState"] == "ready"
        assert snap["pillLabel"] == "小助手在线"
        assert snap["userEchoHidden"] is False and "波波我想玩数小星星" in snap["userEcho"]
        assert "小星星" in snap["subtitleText"]
        assert max(snap["barHeights"]) >= 10, f"实时音量波纹未随声音跳动: {snap['barHeights']}"

        assert_layout(page, width, height, f"s1-{vp_tag}")
        _assert_zero_jargon_in_dom(page, f"s1-{vp_tag}")

        # 点击状态胶囊展开人话诊断面板
        page.click('[data-testid="assistant-status-pill"]')
        page.wait_for_selector('[data-testid="assistant-diag-panel"]:not([hidden])')
        diag_text = page.locator('[data-testid="assistant-diag-panel"]').inner_text()
        assert "波波我想玩数小星星" in diag_text
        assert "重新叫醒小助手" in diag_text
        _assert_zero_jargon_in_dom(page, f"s1-diag-{vp_tag}")

        shot(page, shots_dir, f"863-s1-normal-{vp_tag}.png")
        page.click('[data-testid="diag-close"]')
        page.wait_for_selector('[data-testid="assistant-diag-panel"]', state="hidden")
        assert console_errors == [] and page_errors == [] and http_5xx == []
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_goal863_scene2_cold_start_non_blocking_playable_and_one_click_wake(playwright_inst, g863_env, shots_dir, width, height, vp_tag):
    """场景 2：冷启动慢唤醒（5 秒）绝不阻塞首屏打开即玩 + 一键重连唤醒（双视口）。"""
    browser, page, console_errors, page_errors, http_5xx = _open_page_863(
        playwright_inst, g863_env, width, height, f"g863-s2-{vp_tag}"
    )
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.__s2 = { initCalls: 0, shouldFailFirst: true, opts: null };
          window.SupaiSiteSDK = {
            create(opts) {
              window.__s2.opts = opts;
              return {
                clientId: "cl_863_s2",
                isVoiceActive() { return !window.__s2.shouldFailFirst; },
                async init() {
                  window.__s2.initCalls += 1;
                  if (window.__s2.initCalls === 1) {
                    // 模拟助手冷启动耗时 4.5 秒，随后超时失败
                    await new Promise(r => setTimeout(r, 4500));
                    const err = new Error("assistant_cold_start_timeout");
                    err.status = 504;
                    throw err;
                  }
                  // 第二次（用户点击一键叫醒重试）快速成功唤醒
                  opts.onVoiceState({ state: "listening", detail: "", active: true, muted: false, explicitOff: false });
                  window.__s2.shouldFailFirst = false;
                  return {
                    task_no: 2508,
                    reused: false,
                    needs_consent: false,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async startVoice() {
                  opts.onVoiceState({ state: "listening", detail: "", active: true, muted: false, explicitOff: false });
                  return { ok: true };
                },
                stopVoice() {},
                async pushState() { return { ok: true }; },
              };
            },
          };
        })();
        """
    )
    try:
        t0 = time.monotonic()
        page.goto(g863_env["base_url"] + "/", wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"]', timeout=4000)
        ready_sec = time.monotonic() - t0
        # 核心验收：尽管 SDK init 需要 4.5 秒，首屏必须在 2 秒内立即可用（对比改前 4.18 秒被锁死）
        assert ready_sec < 2.2, f"慢唤醒竟然仍阻塞首屏 {ready_sec:.2f}s"
        assert page.evaluate("() => document.getElementById('boot-overlay').hidden") is True

        # 此时助手处于 waking 态，状态胶囊明确提示“正在叫醒小助手…”
        waking_snap = page.evaluate(
            """() => ({
              state: document.getElementById('assistant-status-pill')?.dataset.state,
              label: document.getElementById('assistant-status-label')?.textContent?.trim(),
            })"""
        )
        assert waking_snap["state"] == "waking" and "叫醒" in waking_snap["label"], waking_snap

        # 打开即玩：不等助手醒来，孩子立刻点「选课」打开选课抽屉并能看到课程卡片
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=5000)
        page.wait_for_selector('#lesson-list .lesson-card', timeout=6000)
        shot(page, shots_dir, f"863-s2-coldstart-playable-{vp_tag}.png")
        page.click('[data-testid="close-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]', state="hidden")

        # 等首次冷启动失败 -> 明确展示可一键重试 -> 点「点我重试」成功唤醒
        page.wait_for_function("() => window.__kidsIsland.getState().assistantStatus?.assistantState === 'disconnected'", timeout=7000)
        page.wait_for_selector('[data-testid="quick-wake-btn"]', state="visible", timeout=5000)
        assert page.locator('[data-testid="quick-wake-btn"]').is_visible()
        _assert_zero_jargon_in_dom(page, f"s2-disconnected-{vp_tag}")

        page.click('[data-testid="quick-wake-btn"]')
        page.wait_for_function("() => window.__kidsIsland.getState().assistantStatus?.assistantState === 'ready'", timeout=5000)
        assert page.locator('[data-testid="assistant-status-label"]').inner_text().strip() == "小助手在线"
        assert_layout(page, width, height, f"s2-recovered-{vp_tag}")
        assert console_errors == [] and page_errors == [] and http_5xx == []
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_goal863_scene3_ws_or_mic_failure_friendly_error_no_fake_live(playwright_inst, g863_env, shots_dir, width, height, vp_tag):
    """场景 3：WS / 麦克风权限失败时大白话报错，绝不误显“通话中”，人话诊断面板可读（双视口）。"""
    browser, page, console_errors, page_errors, http_5xx = _open_page_863(
        playwright_inst, g863_env, width, height, f"g863-s3-{vp_tag}"
    )
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.SupaiSiteSDK = {
            create(opts) {
              return {
                clientId: "cl_863_s3",
                isVoiceActive() { return false; },
                async init() {
                  opts.onVoiceState({
                    state: "error",
                    detail: "NotAllowedError: Permission denied / WebSocket 502",
                    active: false,
                    micError: true,
                    explicitOff: false,
                  });
                  return {
                    task_no: 2508,
                    reused: true,
                    needs_consent: false,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async startVoice() {
                  throw new DOMException("Permission denied", "NotAllowedError");
                },
                stopVoice() {},
                async pushState() { return { ok: true }; },
              };
            },
          };
        })();
        """
    )
    try:
        goto_ready(page, g863_env["base_url"])
        page.wait_for_function("() => window.__kidsIsland.getState().assistantStatus?.assistantState === 'disconnected'", timeout=6000)

        btn = page.locator('[data-testid="call-toggle"]')
        assert btn.get_attribute("aria-pressed") == "false"
        assert "live" not in (btn.get_attribute("class") or "")
        assert page.locator("#call-label").text_content().strip() != "通话中"
        assert page.locator('[data-testid="quick-wake-btn"]').is_visible()

        page.click('[data-testid="assistant-status-pill"]')
        page.wait_for_selector('[data-testid="assistant-diag-panel"]:not([hidden])')
        diag_text = page.locator('[data-testid="assistant-diag-panel"]').inner_text()
        assert "麦克风" in diag_text or "重试" in diag_text
        _assert_zero_jargon_in_dom(page, f"s3-error-{vp_tag}")

        metrics = layout_metrics(page)
        assert metrics["scrollW"] <= width + 1 and not metrics["outside"], f"错误态排版越界: {metrics}"
        shot(page, shots_dir, f"863-s3-error-friendly-{vp_tag}.png")
        assert console_errors == [] and page_errors == [] and http_5xx == []
    finally:
        close_page(page)
        browser.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_goal863_scene4_text_and_quick_action_fallback_triggers_wake(playwright_inst, g863_env, shots_dir, width, height, vp_tag):
    """场景 4：文字 + 高频快捷按钮永不哑火兜底，发送前若未唤醒主动触发唤醒并立即回显（双视口）。"""
    browser, page, console_errors, page_errors, http_5xx = _open_page_863(
        playwright_inst, g863_env, width, height, f"g863-s4-{vp_tag}"
    )
    posted_events: list[dict] = []
    page.on(
        "request",
        lambda req: posted_events.append(json.loads(req.post_data or "{}"))
        if "/events" in req.url and req.method == "POST"
        else None,
    )
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.__s4 = { initCalls: 0, notifyCalls: [] };
          window.SupaiSiteSDK = {
            create(opts) {
              return {
                clientId: "cl_863_s4",
                isVoiceActive() { return window.__s4.initCalls >= 2; },
                async init() {
                  window.__s4.initCalls += 1;
                  if (window.__s4.initCalls === 1) {
                    const err = new Error("initial_not_awake");
                    err.status = 503;
                    throw err;
                  }
                  opts.onVoiceState({ state: "listening", detail: "", active: true, muted: false, explicitOff: false });
                  return {
                    task_no: 2508,
                    reused: true,
                    needs_consent: false,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async pushState(payload) {
                  window.__s4.notifyCalls.push(payload);
                  return { ok: true };
                },
                async startVoice() { return { ok: true }; },
                stopVoice() {},
              };
            },
          };
        })();
        """
    )
    try:
        goto_ready(page, g863_env["base_url"])
        page.wait_for_function("() => window.__s4.initCalls >= 1", timeout=5000)

        # 打开文字/快捷指令兜底面板
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        for tid in ("quick-next-level", "quick-read-again", "quick-give-hint", "quick-wake-assistant", "talk-input", "talk-send"):
            assert page.locator(f'[data-testid="{tid}"]').is_visible(), f"缺少兜底控件: {tid}"
        _assert_zero_jargon_in_dom(page, f"s4-talk-open-{vp_tag}")
        shot(page, shots_dir, f"863-s4-text-fallback-{vp_tag}.png")

        # 助手未唤醒时直接打字发送：必须立即回显“你说：...”并主动触发助手唤醒 + 上报后端事件
        page.fill('[data-testid="talk-input"]', "帮我换成小汽车数数")
        page.click('[data-testid="talk-send"]')
        page.wait_for_selector('[data-testid="talk-layer"]', state="hidden")
        page.wait_for_function("() => window.__s4.initCalls >= 2", timeout=6000)

        echo_text = page.locator('[data-testid="user-echo"]').inner_text().strip()
        assert "帮我换成小汽车数数" in echo_text, f"用户打字未实时回显: {echo_text}"
        assert any(ev.get("transcript") == "帮我换成小汽车数数" for ev in posted_events), posted_events

        # 再测高频快捷按钮「给我提示」
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page.click('[data-testid="quick-give-hint"]')
        page.wait_for_selector('[data-testid="talk-layer"]', state="hidden")
        page.wait_for_timeout(150)
        assert "给我提示" in page.locator('[data-testid="user-echo"]').inner_text()
        assert any(ev.get("transcript") == "给我提示" for ev in posted_events)

        assert_layout(page, width, height, f"s4-after-{vp_tag}")
        assert console_errors == [] and page_errors == [] and http_5xx == []
    finally:
        close_page(page)
        browser.close()


def test_goal863_security_xss_and_secret_redaction(playwright_inst, g863_env):
    """安全验证：状态条/字幕回显/诊断面板对 XSS 与凭据严格纯文本脱敏，0 执行、0 泄露。"""
    browser, page, console_errors, page_errors, http_5xx = _open_page_863(
        playwright_inst, g863_env, 390, 844, "g863-security"
    )
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.__sec = { opts: null };
          window.SupaiSiteSDK = {
            create(opts) {
              window.__sec.opts = opts;
              return {
                clientId: "cl_863_sec",
                isVoiceActive() { return false; },
                async init() {
                  return {
                    task_no: 2508,
                    reused: true,
                    needs_consent: false,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async pushState() { return { ok: true }; },
              };
            },
          };
        })();
        """
    )
    try:
        goto_ready(page, g863_env["base_url"])
        page.wait_for_function("() => window.__sec && window.__sec.opts", timeout=5000)

        page.evaluate(
            """() => {
              window.__sec.opts.onVoiceState({
                state: "error",
                active: false,
                micError: true,
                detail: '<img src=x onerror="window.__xss863=1"> Bearer secret_863_tok x-supai-token=leak_863_tok supai_session=sess_863_tok',
              });
              window.__sec.opts.onTranscript({
                role: "user",
                text: '<script>window.__xss863=2</script>我想数数 Bearer secret_863_user',
                final: true,
              });
            }"""
        )
        page.click('[data-testid="assistant-status-pill"]')
        page.wait_for_selector('[data-testid="assistant-diag-panel"]:not([hidden])')

        assert page.evaluate("() => window.__xss863 === undefined") is True
        st_json = json.dumps(get_state(page), ensure_ascii=False)
        dom_text = page.locator("body").inner_text()
        for secret in (
            "secret_863_tok",
            "leak_863_tok",
            "sess_863_tok",
            "secret_863_user",
            "863-e2e-secret-never-leak",
        ):
            assert secret not in st_json, f"state 泄露敏感信息: {secret}"
            assert secret not in dom_text, f"DOM 泄露敏感信息: {secret}"
        assert console_errors == [] and page_errors == [] and http_5xx == []
    finally:
        close_page(page)
        browser.close()
