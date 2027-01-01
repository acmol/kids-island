"""目标 #1177 十三期 CI / E2E 回归稳定性与现网资源错误防复发真浏览器回归套件：
1. 双视口（iPad 1024×768 + Mobile 390×844）冷启动零用户手势首屏 + 5 类关键页面遍历：
   覆盖自动播放被拒（NotAllowedError）+ 切关音频打断场景，严格断言 0 第一方 console error、
   0 pageerror、0 net::ERR_FILE_NOT_FOUND 与 0 失败的一方资源请求（绝不屏蔽控制台日志、不加盲等）；
2. 本轮全仓深挖根治的两处 #1039 同构模板定时全量重绘竞态确定性回归：
   - english_reader（er-g5-01 story_order）：排错顺序后 650ms 内点重排并重新选卡，旧定时器取消、
     DOM 零销毁、已选卡片零清空且正常排对通关；
   - hanzi_magic（hanzi-blocks-huiyi blocks）：拼错积木后 850ms 内拼对新字，旧定时器取消、
     已融合槽位零清空、DOM 零销毁；且不继续操作时 850ms 后正常自动清空错误槽位；
3. SpeakVoiceRouter 冷却窗与互斥不变式 5 场景真浏览器矩阵压力回归：
   覆盖 endDemoSpeak + syncVoiceCallConnection/updateStageState、setAssistantSpeaking(true/false)、
   requestLocalCapture 主动解冻、localOnly 与 AI 通话互斥、以及 destroy 定时器零泄漏。
"""
from __future__ import annotations

import math
import os
import struct

import pytest

from conftest import shot, wait_eval
from test_goal1153_ai_call_vs_local_mic_e2e import _install_sdk_and_asr_mocks, _nav_lesson

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1177 本地真实 uvicorn + Playwright 回归守卫",
)

VIEWPORTS = [
    ("ipad", {"width": 1024, "height": 768}),
    ("mobile", {"width": 390, "height": 844}),
]

COLD_START_LESSONS = (
    ("er-g5-01", "island"),
    ("mlg-g3-frac-01", "island"),
    ("hanzi-blocks-huiyi", "island"),
    ("arith-add-01", "island"),
    ("maze-stage-1", "island"),
)


def _tiny_wav_bytes(duration_sec: float = 0.35, sr: int = 8000) -> bytes:
    n = max(1, int(sr * duration_sec))
    samples = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / sr))) for i in range(n))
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


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal1177_cold_start_no_gesture_zero_console_and_resource_errors(
    server, browser, shots_dir, vp_tag, viewport
):
    """冷启动零用户手势双视口 + NotAllowedError + 5 类关键页面遍历：0 第一方控制台/资源错误。"""
    ctx = browser.new_context(
        viewport=viewport,
        extra_http_headers={"X-Supai-User": f"e2e_1177_cold_{vp_tag}"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[tuple[str, str, str]] = []
    http_errors: list[tuple[int, str]] = []
    base_url = server["base_url"]

    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on(
        "requestfailed",
        lambda r: failed_requests.append((r.url, r.resource_type, str(r.failure or "")))
        if (r.url.startswith(base_url) or r.url.startswith("blob:"))
        else None,
    )
    page.on(
        "response",
        lambda r: http_errors.append((r.status, r.url))
        if (r.url.startswith(base_url) and r.status >= 400 and "/_supai/" not in r.url)
        else None,
    )

    wav = _tiny_wav_bytes()
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'))
    page.route("**/api/tts", lambda r: r.fulfill(status=200, content_type="audio/wav", body=wav))

    # 全程无用户手势：模拟真实 Chromium 自动播放门禁拒绝 play() 抛出 NotAllowedError
    page.add_init_script(
        """
        (() => {
          const origPlay = HTMLMediaElement.prototype.play;
          HTMLMediaElement.prototype.play = function (...args) {
            return Promise.reject(
              new DOMException("play() failed because the user didn't interact with the document first.", "NotAllowedError")
            );
          };
          window.__g1177OrigPlay = origPlay;
        })();
        """
    )

    try:
        # 1) 零手势冷启动首页并触发平台 TTS 自动播报路径（验证 NotAllowedError 后 0 ERR_FILE_NOT_FOUND）
        page.goto(base_url + "/", wait_until="load")
        wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        page.evaluate(
            """() => {
              window.__kidsIsland.subtitle.setPlatformTtsEnabled(true);
              window.__kidsIsland.subtitle.speak(
                { text: "欢迎来到小小AI启蒙岛，今天一起探索吧！", mood: "happy" },
                { local: true }
              );
            }"""
        )
        wait_eval(page, "window.__kidsIsland.subtitle.getState().ttsUnavailableCount >= 1", 6000)
        shot(page, shots_dir, f"1177-cold-start-{vp_tag}-home.png")

        # 2) 无手势连续切换 5 类关键页面并触发自动读题与切关中断，确认零 console error / 零资源错误
        for lesson_id, pack_id in COLD_START_LESSONS:
            page.evaluate(
                "([lid, pid]) => window.__kidsIsland.navigateLocal({ lesson_id: lid, pack_id: pid })",
                [lesson_id, pack_id],
            )
            wait_eval(
                page,
                f"window.__kidsIsland.getState().currentLesson?.id === '{lesson_id}'"
                " && document.querySelector('iframe[data-testid=\"stage-iframe\"]') !== null",
                10000,
            )
            page.frame_locator('iframe[data-testid="stage-iframe"]').locator("body").wait_for(state="visible", timeout=10000)
            prev_cnt = page.evaluate("() => window.__kidsIsland.subtitle.getState().ttsUnavailableCount")
            page.evaluate(
                """(lid) => {
                  window.__kidsIsland.subtitle.speak(
                    { text: `正在加载关卡 ${lid} 的引导语音`, mood: "happy" },
                    { local: true }
                  );
                }""",
                lesson_id,
            )
            wait_eval(page, f"window.__kidsIsland.subtitle.getState().ttsUnavailableCount > {prev_cnt}", 6000)

        page.wait_for_timeout(250)  # negative-window: 观察切关后延迟微任务/媒体加载器不产生迟到的 ERR_FILE_NOT_FOUND

        assert not any("ERR_FILE_NOT_FOUND" in c for c in console_errors), console_errors
        assert console_errors == [], f"[{vp_tag}] 冷启动无手势出现第一方 console error: {console_errors}"
        assert page_errors == [], f"[{vp_tag}] 冷启动无手势出现未捕获 pageerror: {page_errors}"
        assert failed_requests == [], f"[{vp_tag}] 冷启动无手势出现一方/blob 失败请求: {failed_requests}"
        assert http_errors == [], f"[{vp_tag}] 冷启动无手势出现一方 HTTP >= 400 错误: {http_errors}"
    finally:
        ctx.close()


def test_goal1177_template_stale_timer_redraw_race_guard(server, browser, shots_dir):
    """回归守卫：english_reader story_order（650ms）与 hanzi_magic blocks（850ms）过期定时器绝不销毁 DOM 或清空新输入。"""
    ctx = browser.new_context(
        viewport={"width": 1024, "height": 768},
        extra_http_headers={"X-Supai-User": "e2e_1177_timer_race"},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'))

    try:
        page.goto(server["base_url"] + "/", wait_until="load")
        wait_eval(page, "document.body.dataset.ready === 'true'", 10000)

        # ---- 场景 1: english_reader er-g5-01 story_order（650ms 定时器防竞态）----
        page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'er-g5-01', pack_id: 'island' })")
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        fr_er = page.frame_locator('iframe[data-testid="stage-iframe"]')
        fr_er.locator("#tab-tasks").click()
        fr_er.locator('[data-testid="er-fill-opt-launch"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-task-story_order"]').wait_for(state="visible", timeout=5000)

        # 排错顺序触发 650ms 自动重排，立即点重排并新选 c1
        fr_er.locator('[data-testid="er-order-card-c2"]').click()
        fr_er.locator('[data-testid="er-order-card-c3"]').click()
        fr_er.locator('[data-testid="er-order-card-c1"]').click()
        fr_er.locator('[data-testid="er-order-reset"]').click()
        fr_er.locator('[data-testid="er-order-card-c1"]').click()

        frame_er = page.locator('iframe[data-testid="stage-iframe"]').element_handle().content_frame()
        before_er = frame_er.evaluate(
            """() => {
              window.__g1177ErBtn = document.querySelector('[data-testid="er-order-card-c2"]');
              return {
                slot0Filled: document.querySelector('[data-testid="er-order-slot-0"]').classList.contains('filled'),
                c1Disabled: document.querySelector('[data-testid="er-order-card-c1"]').disabled,
              };
            }"""
        )
        assert before_er == {"slot0Filled": True, "c1Disabled": True}, before_er

        page.wait_for_timeout(850)  # negative-window: 跨过 650ms 原定时窗口，确认过期定时器已取消不破坏 DOM/状态
        after_er = frame_er.evaluate(
            """() => {
              const cur = document.querySelector('[data-testid="er-order-card-c2"]');
              return {
                oldBtnDetached: window.__g1177ErBtn ? !window.__g1177ErBtn.isConnected : null,
                sameNode: window.__g1177ErBtn === cur,
                slot0Filled: document.querySelector('[data-testid="er-order-slot-0"]').classList.contains('filled'),
                c1Disabled: document.querySelector('[data-testid="er-order-card-c1"]').disabled,
              };
            }"""
        )
        assert after_er == {
            "oldBtnDetached": False,
            "sameNode": True,
            "slot0Filled": True,
            "c1Disabled": True,
        }, f"english_reader 过期 650ms 定时器破坏了 DOM 或清空了用户新选择: {after_er}"

        # 继续完成剩余两张卡片，验证交互未受损
        fr_er.locator('[data-testid="er-order-card-c2"]').click()
        fr_er.locator('[data-testid="er-order-card-c3"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').wait_for(state="visible", timeout=4000)
        shot(page, shots_dir, "1177-english-reader-order-no-race.png")

        # ---- 场景 2: hanzi_magic hanzi-blocks-huiyi blocks（850ms 定时器自动复位 + 不破坏拼合成功）----
        page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'hanzi-blocks-huiyi', pack_id: 'island' })")
        wait_eval(
            page,
            "window.__kidsIsland.getState().currentLesson?.id === 'hanzi-blocks-huiyi'"
            " && document.querySelector('iframe[data-testid=\"stage-iframe\"]') !== null",
            10000,
        )
        page.frame_locator('iframe[data-testid="stage-iframe"]').locator(".bk-brick").first.wait_for(state="visible", timeout=10000)
        frame_hm = page.locator('iframe[data-testid="stage-iframe"]').element_handle().content_frame()

        # 2a) 拼错一对积木后不操作，确认 850ms 后正常自动清空错误槽位
        frame_hm.locator('.bk-brick[data-ch="木"]').first.click()
        frame_hm.locator('.bk-brick[data-ch="目"]').first.click()
        frame_hm.wait_for_function(
            """() => {
              const slots = Array.from(document.querySelectorAll('.bk-slot')).map(s => s.textContent.trim());
              return slots.length === 2 && slots[0].includes('?') && slots[1].includes('?');
            }""",
            timeout=3000,
        )

        # 2b) 再次拼错触发 850ms 定时器，但在 850ms 内立即改放「手」拼成正确新字「看」（['手','目']）
        frame_hm.locator('.bk-brick[data-ch="木"]').first.click()
        frame_hm.locator('.bk-brick[data-ch="目"]').first.click()
        frame_hm.locator('.bk-brick[data-ch="手"]').first.click()
        before_hm = frame_hm.evaluate(
            """() => {
              window.__g1177HmBtn = document.querySelector('[data-testid="btn-next-recipe"]');
              return {
                fused: document.querySelector('[data-testid="fused-result"]')?.textContent?.trim(),
                hasNext: !!window.__g1177HmBtn,
              };
            }"""
        )
        assert before_hm["fused"] == "看" and before_hm["hasNext"] is True, before_hm

        page.wait_for_timeout(1000)  # negative-window: 跨过 850ms 错误复位窗口，确认已融合新字与按钮 DOM 未被清空销毁
        after_hm = frame_hm.evaluate(
            """() => {
              const cur = document.querySelector('[data-testid="btn-next-recipe"]');
              return {
                oldBtnDetached: window.__g1177HmBtn ? !window.__g1177HmBtn.isConnected : null,
                sameNode: window.__g1177HmBtn === cur,
                fused: document.querySelector('[data-testid="fused-result"]')?.textContent?.trim(),
                slots: Array.from(document.querySelectorAll('.bk-slot')).map(s => s.textContent.trim()),
              };
            }"""
        )
        assert after_hm["oldBtnDetached"] is False and after_hm["sameNode"] is True, after_hm
        assert after_hm["fused"] == "看" and after_hm["slots"] == ["1手", "2目"], after_hm
        shot(page, shots_dir, "1177-hanzi-magic-blocks-no-race.png")

        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal1177_voice_router_cooldown_matrix_invariants(server, browser):
    """SpeakVoiceRouter 冷却窗与互斥不变式 5 场景真浏览器矩阵验证。"""
    ctx = browser.new_context(
        viewport={"width": 1024, "height": 768},
        extra_http_headers={"X-Supai-User": "e2e_1177_vr_matrix"},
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

        # 进入 english_reader speak_echo 拉起真实 SpeakVoiceRouter
        fr_er = _nav_lesson(page, "er-g1-01", "island")
        fr_er.locator("#tab-tasks").click()
        fr_er.locator('[data-testid="er-fill-opt-sunny"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-match-opt-m1"]').click()
        fr_er.locator('[data-testid="er-task-next"]:not([disabled])').click()
        fr_er.locator('[data-testid="er-speak-mic"]').wait_for(state="visible", timeout=6000)
        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.asrActive); })()",
            6000,
        )

        # 矩阵 1：endDemoSpeak 冷却窗内同步连调 syncVoiceCallConnection + updateStageState 严禁拉起 asrActive
        m1 = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              vr.endDemoSpeak(180);
              vr.syncVoiceCallConnection("web_tts_end");
              vr.updateStageState({ round_type: "say" });
              const st = vr.getState();
              return { asrActive: st.asrActive, shouldRun: vr._shouldRunLocalAsr(), rem: st.echoGuardRemainingMs, armed: st.localCaptureActive };
            }"""
        )
        assert m1["asrActive"] is False and m1["shouldRun"] is False and m1["rem"] > 0 and m1["armed"] is True, m1

        # 矩阵 2：冷却窗内用户主动点击麦克风 requestLocalCapture 立即解冻并恢复 asrActive
        m2 = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              vr.requestLocalCapture("stage_mic_tap");
              const st = vr.getState();
              return { asrActive: st.asrActive, rem: st.echoGuardRemainingMs };
            }"""
        )
        assert m2["asrActive"] is True and m2["rem"] == 0, m2

        # 矩阵 3：setAssistantSpeaking(true -> false, 180) 冷却窗内严禁拉起 asrActive，过期后自动收敛恢复
        m3_during = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              vr.setAssistantSpeaking(true);
              const duringSpeak = { asrActive: vr.asrActive, shouldRun: vr._shouldRunLocalAsr() };
              vr.setAssistantSpeaking(false, 180);
              vr.syncVoiceCallConnection("assistant_end_race");
              vr.updateStageState({ round_type: "say" });
              const st = vr.getState();
              return { duringSpeak, asrActive: st.asrActive, shouldRun: vr._shouldRunLocalAsr(), rem: st.echoGuardRemainingMs };
            }"""
        )
        assert m3_during["duringSpeak"] == {"asrActive": False, "shouldRun": False}, m3_during
        assert m3_during["asrActive"] is False and m3_during["shouldRun"] is False and m3_during["rem"] > 0, m3_during

        wait_eval(
            page,
            "(() => { const vr = window.__kidsIsland.voiceRouter; return !!(vr && vr.active && vr.asrActive && vr.getState().echoGuardRemainingMs === 0); })()",
            4000,
        )

        # 矩阵 4：localOnly 与 AI 通话激活严格互斥
        m4 = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              const origLocalOnly = vr.localOnly;
              const origCallActive = vr.isVoiceCallActive;
              try {
                vr.localOnly = true;
                vr.isVoiceCallActive = () => true;
                vr.syncVoiceCallConnection("local_only_mutex_check");
                return { asrActive: vr.asrActive, shouldRun: vr._shouldRunLocalAsr() };
              } finally {
                vr.localOnly = origLocalOnly;
                vr.isVoiceCallActive = origCallActive;
              }
            }"""
        )
        assert m4 == {"asrActive": False, "shouldRun": False}, m4

        # 矩阵 5：冷却窗内 destroy() 清理全部定时器后，超过冷却时长绝不幽灵复活 asrActive
        page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              vr.endDemoSpeak(150);
              vr.setAssistantSpeaking(true);
              vr.setAssistantSpeaking(false, 150);
              vr.destroy();
            }"""
        )
        page.wait_for_timeout(260)  # negative-window: 跨过 150ms 冷却窗确认 destroy() 后无幽灵定时器拉起 asrActive
        m5 = page.evaluate(
            """() => {
              const vr = window.__kidsIsland.voiceRouter;
              return { active: vr.active, asrActive: vr.asrActive, demoTimer: !!vr._demoCooldownTimer, asstTimer: !!vr._assistantCooldownTimer };
            }"""
        )
        assert m5 == {"active": False, "asrActive": False, "demoTimer": False, "asstTimer": False}, m5
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()
