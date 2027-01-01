"""目标 #1166 真浏览器回归 E2E：
1. 根治现网平台 TTS（platform-tts.js + audio.js）在无用户手势自动播放拦截（NotAllowedError）
   或连续切段播报时因提前 URL.revokeObjectURL 触发 Chromium `net::ERR_FILE_NOT_FOUND` 资源错误；
2. 根治 SpeakVoiceRouter `_shouldRunLocalAsr()` 遗漏 `echoGuardUntil` 校验导致
   `endDemoSpeak(120)` 后 `syncVoiceCallConnection("web_tts_end")` 立刻违背硬不变式拉起 `asrActive=true`、
   使 `english_reader` `speak_echo` 静默丢弃转写（CI shard 4/8 `test_goal1153` 超时）的问题；
3. 安全边界回归：阻断 `file://` / `javascript:` 恶意 `audio_url` 注入，0 `ERR_FILE_NOT_FOUND`、0 脚本执行。
"""
from __future__ import annotations

import math
import os
import struct

import pytest

from conftest import wait_eval
from test_goal1153_ai_call_vs_local_mic_e2e import _install_sdk_and_asr_mocks, _nav_lesson

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1166 本地真实 uvicorn + Playwright 回归验证",
)


def _tiny_wav_bytes(duration_sec: float = 0.4, sr: int = 8000) -> bytes:
    n = max(1, int(sr * duration_sec))
    samples = b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * i / sr))) for i in range(n))
    hdr = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(samples),
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sr,
        sr * 2,
        2,
        16,
        b"data",
        len(samples),
    )
    return hdr + samples


def test_goal1166_platform_tts_autoplay_not_allowed_zero_err_file_not_found(server, browser):
    """复现并防退化：无用户手势自动播放拦截 NotAllowedError 与连续切段时 0 `net::ERR_FILE_NOT_FOUND`。"""
    ctx = browser.new_context(
        viewport={"width": 1280, "height": 800},
        extra_http_headers={"X-Supai-User": "e2e_1166_blob"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    req_failed: list[tuple[str, str, str]] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("requestfailed", lambda r: req_failed.append((r.url, r.resource_type, str(r.failure or ""))))
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    wav = _tiny_wav_bytes()
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'))
    page.route("**/api/tts", lambda r: r.fulfill(status=200, content_type="audio/wav", body=wav))

    # 真实还原无手势页面中 Chromium 拦截 HTMLMediaElement.play() 返回 NotAllowedError 的路径
    page.add_init_script(
        """
        (() => {
          window.__g1166BlockPlay = true;
          const origPlay = HTMLMediaElement.prototype.play;
          HTMLMediaElement.prototype.play = function (...args) {
            if (window.__g1166BlockPlay) {
              return Promise.reject(
                new DOMException("play() failed because the user didn't interact with the document first.", "NotAllowedError")
              );
            }
            return origPlay.apply(this, args);
          };
        })();
        """
    )

    try:
        page.goto(server["base_url"] + "/", wait_until="load")
        wait_eval(page, "document.body.dataset.ready === 'true'", 10000)

        # 1) 连续两次自动播放命中 NotAllowedError -> _handleTtsUnavailable -> _finish()
        for idx in range(2):
            prev_unavail = page.evaluate("() => window.__kidsIsland.subtitle.getState().ttsUnavailableCount")
            page.evaluate(
                """(i) => {
                  window.__kidsIsland.subtitle.setPlatformTtsEnabled(true);
                  window.__kidsIsland.subtitle.speak(
                    { text: `小朋友你好呀，第${i + 1}次欢迎来到启蒙岛！`, mood: "happy" },
                    { local: true }
                  );
                }""",
                idx,
            )
            wait_eval(
                page,
                f"window.__kidsIsland.subtitle.getState().ttsUnavailableCount > {prev_unavail}",
                6000,
            )

        st = page.evaluate("() => window.__kidsIsland.subtitle.getState()")
        assert st["ttsError"] == "play_NotAllowedError", st
        assert st["autoplayRetryPending"] is True, st

        # 2) 解除自动播放拦截后连续切段播报，确保共享 <audio> 切 blob URL 也不产生 ERR_FILE_NOT_FOUND
        page.evaluate(
            """() => {
              window.__g1166BlockPlay = false;
              window.__kidsIsland.subtitle.speak({ text: "第一段测试播报内容！第二段紧接着播报！", mood: "happy" }, { local: true });
            }"""
        )
        wait_eval(
            page,
            "window.__kidsIsland.subtitle.getState().platformTtsPlays >= 1",
            6000,
        )
        # 播报中途立即切到新播报，验证 _teardownPlaybackOnly + _playChunkBlob 零 blob 竞态
        page.evaluate(
            """() => {
              window.__kidsIsland.subtitle.speak({ text: "切换到新的一句朗读！", mood: "happy" }, { local: true });
            }"""
        )
        wait_eval(
            page,
            "window.__kidsIsland.subtitle.getState().lastTtsEvent === 'platform_tts_ended'",
            6000,
        )

        blob_failures = [x for x in req_failed if x[0].startswith("blob:") or "ERR_FILE_NOT_FOUND" in x[2]]
        file_not_found_console = [c for c in console_errors if "ERR_FILE_NOT_FOUND" in c]
        assert blob_failures == [], f"检测到 blob 资源加载失败: {blob_failures}"
        assert file_not_found_console == [], f"控制台仍出现 ERR_FILE_NOT_FOUND: {file_not_found_console}"
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal1166_voice_router_echo_guard_invariant_never_drops_speech(server, browser):
    """复现并防退化：endDemoSpeak 冷却窗内绝不提前置 asrActive=true，避免 english_reader 静默丢字超时。"""
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        extra_http_headers={"X-Supai-User": "e2e_1166_echo"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    page.route("**/_supai/sdk.js*", lambda r: r.fulfill(status=200, content_type="application/javascript", body=""))
    _install_sdk_and_asr_mocks(page)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(
            page,
            "document.body.dataset.ready === 'true' && document.getElementById('btn-call')?.dataset.callStatus === 'connected'",
            10000,
        )
        page.click("#btn-call")
        wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 5000)

        fr_er = _nav_lesson(page, "er-g1-01", "island")
        fr_er.locator("#tab-tasks").click()
        fr_er.locator('[data-testid="er-fill-opt-sunny"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-match-opt-m1"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-speak-mic"]').wait_for(state="visible", timeout=6000)
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.template === 'english_reader' && vr.asrActive); })()",
            6000,
        )

        # 直接复现 app.js handleLocalSpeechLifecycle('end', immediateRelease=true) 序列：
        # endDemoSpeak(180) 后紧跟 syncVoiceCallConnection('web_tts_end') 与 updateStageState()
        during_guard = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              vr.endDemoSpeak(180);
              vr.syncVoiceCallConnection("web_tts_end");
              vr.updateStageState({ round_type: "say" });
              return {
                asrActive: vr.asrActive,
                echoDelta: vr.echoGuardUntil - Date.now(),
                shouldRun: vr._shouldRunLocalAsr(),
              };
            }"""
        )
        assert during_guard["echoDelta"] > 0, during_guard
        assert during_guard["shouldRun"] is False, f"冷却窗内 _shouldRunLocalAsr() 不应返回 true: {during_guard}"
        assert during_guard["asrActive"] is False, f"违背硬不变式：冷却窗内 asrActive 被提前置为 true: {during_guard}"

        # 等待冷却窗自然结束，验证 ASR 自动恢复且 echoGuardUntil 已过期、识别零丢字通关
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.asrActive); })()",
            4000,
        )
        after_guard = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              return { asrActive: vr.asrActive, echoDelta: vr.echoGuardUntil - Date.now(), echoSuppressed: vr.echoSuppressedCount };
            }"""
        )
        assert after_guard["asrActive"] is True and after_guard["echoDelta"] <= 0, after_guard

        target_en = fr_er.locator('[data-testid="er-speak-target"]').inner_text().strip()
        assert page.evaluate("(t) => window.__g1153.emitSpeech(t, true)", target_en) is True
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').wait_for(state="visible", timeout=4000)
        assert page.evaluate("() => window.__kidsIsland.voiceRouter.echoSuppressedCount") == 0
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal1166_security_blocks_file_and_javascript_audio_url(server, browser):
    """安全验证：拒绝 file:// 与 javascript: 恶意 audio_url 注入，0 ERR_FILE_NOT_FOUND、0 XSS 执行。"""
    ctx = browser.new_context(
        viewport={"width": 1024, "height": 768},
        extra_http_headers={"X-Supai-User": "e2e_1166_sec"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    req_failed: list[tuple[str, str]] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("requestfailed", lambda r: req_failed.append((r.url, str(r.failure or ""))))
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'))

    try:
        page.goto(server["base_url"] + "/", wait_until="load")
        wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        page.evaluate(
            """() => {
              window.__xss1166 = false;
              window.__kidsIsland.subtitle.speak(
                { text: "安全校验", audio_url: "file:///etc/passwd", mood: "happy" },
                { local: true }
              );
              window.__kidsIsland.subtitle.speak(
                { text: "安全校验2", audio_url: "javascript:window.__xss1166=true", mood: "happy" },
                { local: true }
              );
            }"""
        )
        wait_eval(page, "window.__kidsIsland.subtitle.getState().ttsCalls >= 1", 4000)
        assert page.evaluate("() => window.__xss1166") is False
        assert not any("file://" in u or "ERR_FILE_NOT_FOUND" in f for u, f in req_failed), req_failed
        assert not any("ERR_FILE_NOT_FOUND" in c for c in console_errors), console_errors
    finally:
        ctx.close()
