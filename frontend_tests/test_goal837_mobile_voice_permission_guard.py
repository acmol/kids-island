"""目标 #837 移动端 390×844 Playwright 真实回归测试（含假麦克风 WAV 与真实 v39 403/策略拦截回放）。

覆盖：
1. 真实复现 2026-12-24 04:18Z 线上 v39 故障：
   - 主文档响应头 `Permissions-Policy: camera=(), microphone=(), ...`
   - `POST /_supai/agent/session` -> HTTP 403（site_agent:task 权限未生效）
   - `GET /_supai/voice-call/info` -> HTTP 403（voice:call 权限未生效）
   断言：
   - 顶部语音按钮绝不再伪装成绿灯「通话开」（aria-pressed="false"、class 含 error/denied 且不含 on/live、标签明确离线/受限）；
   - 首屏与点击重试均展示清晰可读错误提示（说明站点权限/麦克风受限），对话弹窗不再伪装“本地语音伴随模式”；
   - `window.__kidsIsland.getState().voiceDiag` 如实暴露脱敏诊断字段（sdkHttpStatus=403、voiceInfoHttpStatus=403、policyBlocked=true）；
   - 控制台打印 `[kids-island][voice-diag]` 可检索日志，0 console error / 0 pageerror，恶意 XSS 错误详情 0 执行、0 凭据泄露。
2. 恢复完整权限后的 390×844 手机视口真实假麦克风正常音量 WAV 验证：
   - 响应头 `Permissions-Policy: camera=(), microphone=(self), ...` + 4 项权限完整授权 + Chromium 真实假麦 WAV 输入；
   - 断言 SDK 自动建连进入 `connected`（按钮显示「通话中」/ `aria-pressed="true"`）、本地轻音效与 AudioArbiter 正常发声零叠音、0 横向溢出；
   - 产出脱敏前后对比截图（故障告警态 vs 恢复正常态）。
"""
from __future__ import annotations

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
    close_page,
    get_state,
    goto_ready,
    layout_metrics,
    shot,
)


def _write_normal_speech_wav(path: Path, *, duration_sec: float = 2.0, sample_rate: int = 16000) -> Path:
    """生成正常人声音量（RMS≈0.20）的 16kHz PCM16 WAV 供 Chromium 假麦克风真实采集。"""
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
def g837_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-837-e2e-"))
    wav_path = _write_normal_speech_wav(tmp / "kid-voice.wav")
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="837-e2e-secret-do-not-leak",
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
    assert uv.started, "837 uvicorn 未能在 6 秒内启动"
    yield {
        "base_url": f"http://127.0.0.1:{port}",
        "db_path": settings.db_path,
        "wav_path": wav_path,
    }
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_mobile_page_with_fake_mic(playwright_inst, server: dict, owner: str):
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=[
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={server['wav_path']}",
            "--autoplay-policy=no-user-gesture-required",
        ],
    )
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        extra_http_headers={"X-Supai-User": owner},
    )
    page = ctx.new_page()
    page.set_default_timeout(15000)
    return browser, page


def test_goal837_v39_403_and_mic_policy_blocked_never_shows_fake_green_on_mobile(playwright_inst, g837_server, shots_dir):
    """真实复现 2026-12-24 04:18Z 线上 v39 故障：双 403 + microphone=() 严禁伪装绿灯「通话开」，必须暴露诊断并防 XSS。"""
    browser, page = _open_mobile_page_with_fake_mic(playwright_inst, g837_server, "g837-v39-repro")
    console_errors: list[str] = []
    console_logs: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: (console_errors.append(m.text) if m.type == "error" else console_logs.append(m.text)))
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    def intercept_doc(route):
        resp = route.fetch()
        headers = dict(resp.headers)
        headers["permissions-policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), display-capture=()"
        route.fulfill(status=resp.status, headers=headers, body=resp.body())

    page.route(f"{g837_server['base_url']}/", intercept_doc)
    page.route(
        "**/_supai/agent/session",
        lambda r: r.fulfill(
            status=403,
            content_type="application/json",
            body='{"error":"Forbidden","detail":"<img src=x onerror=window.__xss837=1> 需要权限 site_agent:task"}',
        ),
    )
    page.route(
        "**/_supai/voice-call/info",
        lambda r: r.fulfill(
            status=403,
            content_type="application/json",
            body='{"error":"Forbidden","detail":"需要权限 voice:call"}',
        ),
    )

    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.SupaiSiteSDK = {
            create() {
              return {
                clientId: "cl_837_v39_repro",
                async init() {
                  const res = await fetch("/_supai/agent/session", { method: "POST" });
                  const data = await res.json().catch(() => ({}));
                  const err = new Error(data.detail || "Forbidden");
                  err.status = res.status;
                  throw err;
                },
              };
            },
          };
        })();
        """
    )

    try:
        goto_ready(page, g837_server["base_url"])
        page.wait_for_timeout(500)

        snap = page.evaluate(
            """() => {
              const btn = document.querySelector('[data-testid="call-toggle"]');
              const lbl = document.getElementById("call-label");
              const toastEl = document.getElementById("toast");
              const st = window.__kidsIsland.getState();
              return {
                btnClass: btn ? btn.className : "",
                btnStatus: btn ? btn.dataset.callStatus : "",
                btnPressed: btn ? btn.getAttribute("aria-pressed") : "",
                btnLabel: lbl ? lbl.textContent.trim() : "",
                btnTitle: btn ? btn.getAttribute("title") : "",
                toastHidden: toastEl ? toastEl.hidden : true,
                toastText: toastEl ? toastEl.textContent.trim() : "",
                voiceCall: st.voiceCall,
                voice: st.voice,
                supaiSdk: st.supaiSdk,
                voiceDiag: st.voiceDiag || null,
                xss: window.__xss837 === undefined ? null : window.__xss837,
                leaksSecret: JSON.stringify(st).includes("837-e2e-secret-do-not-leak"),
              };
            }"""
        )

        shot(page, shots_dir, "837-mobile-01-v39-403-error-state.png")

        # 1. 严禁再伪装绿灯「通话开」
        cls = set(snap["btnClass"].split())
        assert "on" not in cls and "live" not in cls, f"403/策略拦截下按钮仍亮绿灯: {snap}"
        assert "error" in cls, f"403/策略拦截下按钮未进入 error 样式: {snap}"
        assert snap["btnPressed"] == "false", f"403/策略拦截下 aria-pressed 必须为 false: {snap}"
        assert snap["btnLabel"] != "通话开" and snap["btnLabel"] != "通话中", f"按钮文案误导: {snap}"
        assert snap["voiceCall"]["enabled"] is False, f"voiceCall.enabled 不应为 true: {snap['voiceCall']}"
        assert snap["voiceCall"]["status"] in ("denied", "error"), f"状态不应停在 standby_policy: {snap['voiceCall']}"
        assert snap["voiceCall"]["errorCode"] in ("policy-blocked", "permission-403"), snap["voiceCall"]
        assert "403" in snap["btnTitle"] or "权限" in snap["btnTitle"] or "麦克风" in snap["btnTitle"], snap["btnTitle"]

        # 2. 对话弹窗不再伪装成正常“本地语音伴随模式”
        assert snap["voice"]["mode"] == "voice_error", f"voice.js 遇到 403 不应伪装 local_fallback: {snap['voice']}"
        page.click("#btn-bobo-talk")
        page.wait_for_timeout(150)
        talk_status = page.locator("#talk-vcall-status").inner_text().strip()
        assert "403" in talk_status or "权限" in talk_status, f"弹窗文案未提示权限错误: {talk_status}"
        page.click('#talk-layer button[data-close="talk-layer"]')
        page.wait_for_timeout(120)

        # 3. 再次点击顶部按钮重试时，应继续走重连并返回明确失败 toast（不切回绿灯）
        page.click('[data-testid="call-toggle"]')
        page.wait_for_timeout(350)
        after_retry = page.evaluate(
            """() => ({
              status: document.querySelector('[data-testid="call-toggle"]')?.dataset.callStatus,
              pressed: document.querySelector('[data-testid="call-toggle"]')?.getAttribute('aria-pressed'),
              label: document.getElementById('call-label')?.textContent?.trim(),
              toastText: document.getElementById('toast')?.textContent?.trim() || '',
            })"""
        )
        assert after_retry["status"] in ("denied", "error"), after_retry
        assert after_retry["pressed"] == "false", after_retry
        assert after_retry["label"] != "通话开", after_retry
        assert "权限" in after_retry["toastText"] or "403" in after_retry["toastText"], after_retry

        # 4. 结构化诊断状态与可检索日志
        assert snap["voiceDiag"] is not None, "缺少 voiceDiag 诊断摘要"
        assert snap["voiceDiag"]["sdkHttpStatus"] == 403, snap["voiceDiag"]
        assert snap["voiceDiag"]["voiceInfoHttpStatus"] == 403, snap["voiceDiag"]
        assert snap["voiceDiag"]["policyBlocked"] is True, snap["voiceDiag"]
        assert any("[kids-island][voice-diag]" in line for line in console_logs), f"缺少诊断日志: {console_logs[:10]}"

        # 5. 安全校验：XSS 0 执行、0 凭据泄露、0 横向溢出、除模拟 403 网络日志外 0 控制台报错与 0 未捕获异常
        assert snap["xss"] is None, "发生 XSS 执行"
        assert snap["leaksSecret"] is False, "前端状态泄露后端密钥"
        m = layout_metrics(page)
        assert m["scrollW"] <= 390, f"390x844 横向溢出: {m}"
        unexpected_console_errors = [e for e in console_errors if "status of 403" not in e]
        assert unexpected_console_errors == [] and page_errors == [], (
            f"存在非预期报错: console={unexpected_console_errors}, page={page_errors}"
        )
    finally:
        close_page(page)
        browser.close()


def test_goal837_restored_permissions_mobile_390x844_fake_mic_wav_voice_and_audio_ok(playwright_inst, g837_server, shots_dir):
    """恢复完整 #699 权限（microphone=(self) + 4 项权限）后，390×844 手机端假麦 WAV 正常建连、有声且音频仲裁零叠音。"""
    browser, page = _open_mobile_page_with_fake_mic(playwright_inst, g837_server, "g837-v40-healthy")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    def intercept_doc(route):
        resp = route.fetch()
        headers = dict(resp.headers)
        headers["permissions-policy"] = "camera=(), microphone=(self), geolocation=(), payment=(), usb=(), display-capture=()"
        route.fulfill(status=resp.status, headers=headers, body=resp.body())

    page.route(f"{g837_server['base_url']}/", intercept_doc)
    page.route(
        "**/_supai/voice-call/info",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body='{"enabled": true, "voice_default_on": true, "ws_path": "/_supai/voice-call/ws"}',
        ),
    )

    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          window.__g837Healthy = { micRms: 0, micTracks: 0, voiceActive: false, opts: null };
          window.SupaiSiteSDK = {
            create(opts) {
              window.__g837Healthy.opts = opts;
              return {
                clientId: "cl_837_v40_healthy",
                isVoiceActive() { return window.__g837Healthy.voiceActive; },
                async init() {
                  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                  window.__g837Healthy.micTracks = stream.getAudioTracks().length;
                  const AC = window.AudioContext || window.webkitAudioContext;
                  if (AC) {
                    const ctx = new AC();
                    const src = ctx.createMediaStreamSource(stream);
                    const an = ctx.createAnalyser();
                    an.fftSize = 256;
                    src.connect(an);
                    const buf = new Float32Array(an.fftSize);
                    setTimeout(() => {
                      an.getFloatTimeDomainData(buf);
                      let sum = 0;
                      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
                      window.__g837Healthy.micRms = Math.sqrt(sum / buf.length);
                      stream.getTracks().forEach((t) => t.stop());
                      ctx.close().catch(() => {});
                    }, 220);
                  }
                  window.__g837Healthy.voiceActive = true;
                  opts.onVoiceState({ state: "listening", detail: "v40_ok", active: true, muted: false, explicitOff: false });
                  return {
                    task_no: 2442,
                    reused: true,
                    needs_consent: false,
                    voice_default_on: true,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async pushState() { return { ok: true }; },
                async startVoice() {
                  window.__g837Healthy.voiceActive = true;
                  opts.onVoiceState({ state: "listening", detail: "v40_ok", active: true, explicitOff: false });
                  return { ok: true };
                },
                stopVoice() {
                  window.__g837Healthy.voiceActive = false;
                  opts.onVoiceState({ state: "off", detail: "user_off", active: false, explicitOff: true });
                },
              };
            },
          };
        })();
        """
    )

    try:
        goto_ready(page, g837_server["base_url"])
        page.wait_for_timeout(600)

        # 触发一次真实用户点击（解锁 AudioContext 并播放轻音效与本地示范音）
        page.click("#btn-bobo-talk")
        page.wait_for_timeout(120)
        page.click('#talk-layer button[data-close="talk-layer"]')
        page.wait_for_timeout(150)

        res = page.evaluate(
            """() => {
              const btn = document.querySelector('[data-testid="call-toggle"]');
              const lbl = document.getElementById("call-label");
              const st = window.__kidsIsland.getState();
              return {
                btnStatus: btn ? btn.dataset.callStatus : "",
                btnPressed: btn ? btn.getAttribute("aria-pressed") : "",
                btnLabel: lbl ? lbl.textContent.trim() : "",
                micTracks: window.__g837Healthy.micTracks,
                micRms: window.__g837Healthy.micRms,
                sfxPlays: st.sfxPlays,
                voiceCall: st.voiceCall,
                voice: st.voice,
                voiceDiag: st.voiceDiag || null,
                overlapViolations: st.audioArbiter ? st.audioArbiter.metrics.overlapViolations : -1,
              };
            }"""
        )

        shot(page, shots_dir, "837-mobile-02-v40-healthy-connected.png")

        assert res["btnStatus"] == "connected", res
        assert res["btnPressed"] == "true", res
        assert res["btnLabel"] == "通话中", res
        assert res["micTracks"] >= 1, f"假麦克风未成功采集音轨: {res}"
        assert res["micRms"] > 0.01, f"假麦克风 WAV 能量异常过低: {res}"
        assert res["sfxPlays"] >= 1, f"轻音效未播放: {res}"
        assert res["voice"]["mode"] == "tonglu_vcall", res["voice"]
        assert res["voiceDiag"] is not None and res["voiceDiag"]["sdkHttpStatus"] == 200, res["voiceDiag"]
        assert res["overlapViolations"] == 0, res
        m = layout_metrics(page)
        assert m["scrollW"] <= 390, f"390x844 横向溢出: {m}"
        assert console_errors == [] and page_errors == [], f"存在报错: console={console_errors}, page={page_errors}"
    finally:
        close_page(page)
        browser.close()
