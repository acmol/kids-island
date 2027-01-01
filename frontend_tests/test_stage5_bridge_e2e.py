"""阶段 5（目标 #621 / 对齐 #699）Playwright 真实浏览器端到端测试。

启动独立真实 uvicorn（KIDS_AI_PROVIDER=tonglu + KIDS_AI_FALLBACK=director）+ 真实 SQLite + Chromium，验证：
1. 定期/切页静默同步（<8KB、client_id、visibility、不打断孩子游玩）；
2. 4 类黄金节点端到端闭环（过关收尾、连错≥2次与停顿≥20s、孩子开口导航与“换成挖掘机”现场改题并记分、护眼到点）；
3. 按需单张压缩截图（平时 0 截图，Agent 显式请求后单次抓拍上传，绝不暴露家长锁）；
4. 同路常开语音通话适配（模拟 #699 授权默认开启与显式开关 + 未上线 404 自动降级 + 断网人工可玩）；
5. 安全沙箱边界（sandbox="allow-scripts" 无 allow-same-origin）与 iPad 横竖屏（1024×768 / 768×1024）布局红线。
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_parent_token_via_api,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地阶段 5 专属 AI 导演服务测试；线上站使用 test_stage5_live.py",
)


@pytest.fixture(scope="module")
def stage5_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-s5-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="s5-e2e-parent-secret",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        tonglu_api_base="",  # 触发真实同路适配层优雅降级到本地 AI 导演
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
    assert uv.started, "stage5 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def wait_eval(page, expr, timeout=8000):
    deadline = time.time() + timeout / 1000
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        page.wait_for_timeout(150)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:100]} last={last}")


def test_stage5_full_golden_triggers_remix_screenshot_and_layout(stage5_server, browser, shots_dir):
    page = open_page(browser, stage5_server, 1024, 768, "s5-kid-1")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, stage5_server["base_url"])
        assert_layout(page, 1024, 768, "阶段5横屏首页")

        # 1. 启动自动静默同步 + 未部署 #699 时语音通话自动降级 local_fallback（不打断首页）
        wait_eval(page, "window.__kidsIsland.getState().bridge.syncCount >= 1", 6000)
        wait_eval(page, "window.__kidsIsland.getState().voice.mode === 'local_fallback'", 6000)
        st0 = get_state(page)
        pid = st0["profileId"]
        assert st0["bridge"]["lastSnapshotBytes"] > 0 and st0["bridge"]["lastSnapshotBytes"] < 8192
        assert st0["bridge"]["screenshotCount"] == 0  # 日常绝不自动截图
        assert st0["stage"]["kind"] == "companion"
        shot(page, shots_dir, "s5-01-landscape-home-bridge.png")

        # 服务端 bridge/status 可看到活跃 client_id 与 tonglu 降级诊断
        bst = api_fetch(page, "GET", f"/api/profiles/{pid}/bridge/status")
        assert bst["status"] == 200
        assert bst["data"]["active_client_id"] == st0["bridge"]["clientId"]
        assert bst["data"]["tonglu"]["provider"] == "tonglu"
        assert bst["data"]["tonglu"]["mode"] in ("fallback", "fallback_unconfigured")

        # 2. 切课静默同步 + 黄金节点 ②a（连错 2 次 -> 温柔引导 + stage.act 高亮）& ②b（停顿 20s -> 温柔提示）
        open_lesson(page, "w01-math-count", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="choice-2"]')
        wait_eval(page, "window.__kidsIsland.getState().bridge.syncCount >= 2", 6000)
        token_before = get_state(page)["stage"]["token"]

        # 触发连错 2 次（通过真实舞台事件上报，模拟孩子连点错 2 次）
        wrong_resp = api_fetch(
            page,
            "POST",
            f"/api/profiles/{pid}/events",
            {
                "event": "stage.wrong",
                "lesson_id": "w01-math-count",
                "consecutive_wrong": 2,
                "selected": 3,
                "expected": 2,
                "client_id": st0["bridge"]["clientId"],
            },
        )
        assert wrong_resp["status"] == 200 and len(wrong_resp["data"]["event_ids"]) == 2
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('别着急')", 6000)
        # 验证 stage.act("highlight_steps") 确实亮起了模板内元素且未重建 iframe
        wait_eval(page, "window.__kidsIsland.getState().stage.token === " + str(token_before), 3000)
        lit = 0
        for _ in range(30):
            lit = frame.locator(".item.lit").count()
            if lit >= 2:
                break
            page.wait_for_timeout(150)
        assert lit >= 2, f"连错触发 stage.act 未点亮元素: {lit}"
        shot(page, shots_dir, "s5-02-golden-wrong-hint.png")

        # 触发停顿 ≥ 20 秒卡壳（黄金节点 ②b）
        page.evaluate("window.__kidsIsland.bridge.triggerIdle(22)")
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('思考')", 6000)
        shot(page, shots_dir, "s5-03-golden-idle-hint.png")

        # 3. 黄金节点 ①：答对过关收尾 -> 星星入库 + AI 夸奖字幕
        stars_before = get_state(page)["stars"]
        frame.locator('[data-testid="choice-2"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame.locator('[data-testid="choice-4"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector("#reward-pop.show", timeout=6000)
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('星星')", 6000)
        assert get_state(page)["stars"] == stars_before + 3
        shot(page, shots_dir, "s5-04-golden-complete.png")

        # 4. 黄金节点 ③：孩子主动开口（点底部和波波说话按钮 -> 快捷口令“换成挖掘机数数”）
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        shot(page, shots_dir, "s5-05-talk-modal.png")
        page.click('[data-testid="quick-excavator"]')
        page.wait_for_selector('[data-testid="talk-layer"]', state="hidden")
        # 等待 AI 现场生成的安全沙箱挖掘机微关卡渲染
        remix_frame = active_frame(page, '[data-testid="remix-stage"]', timeout_ms=10000)
        # 安全红线验证：iframe 严格 sandbox="allow-scripts" 且绝无 allow-same-origin
        sandbox_attr = page.get_attribute('[data-testid="stage-iframe"]', "sandbox")
        assert sandbox_attr == "allow-scripts", f"沙箱属性违规: {sandbox_attr}"
        wait_eval(page, "window.__kidsIsland.getState().subtitle.text.includes('挖掘机')", 6000)
        shot(page, shots_dir, "s5-06-ai-remix-excavator.png")

        # 在 AI 现场改题生成的挖掘机微关卡里真实点数并答对：
        # 按目标 #714 默认清零安全阀，AI 改题/自定义 HTML 局默认 0 星（不直刷加星），须助手显式调用 award_stars + 专属 ack 才入账
        remix_frame.locator('[data-testid="remix-item-1"]').click()
        remix_frame.locator('[data-testid="remix-item-2"]').click()
        stars_pre_remix = get_state(page)["stars"]
        remix_frame.locator('[data-testid="choice-5"]').click()
        page.wait_for_timeout(800)
        st_post_remix = get_state(page)
        assert st_post_remix["stars"] == stars_pre_remix, f"AI 改题游戏默认应 0 星不直刷: {st_post_remix['stars']} vs {stars_pre_remix}"
        assert st_post_remix["gameSession"]["taintedByAi"] is True
        shot(page, shots_dir, "s5-07-ai-remix-scored.png")

        # 5. AI 快速导航：通过语音浮层说“看彩虹图片” -> 秒切 image 舞台
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page.click('[data-testid="quick-rainbow"]')
        page.wait_for_selector('[data-testid="image-stage"]', timeout=8000)
        assert get_state(page)["stage"]["kind"] == "image"
        shot(page, shots_dir, "s5-08-ai-quick-nav-image.png")

        # 6. 按需单张压缩截图闭环：仅在 Agent 显式请求后触发抓拍
        assert get_state(page)["bridge"]["screenshotCount"] == 0
        req_shot = api_fetch(page, "POST", "/api/agent/screenshot", {"profile_id": pid, "reason": "e2e_verify"})
        assert req_shot["status"] == 200
        wait_eval(page, "window.__kidsIsland.getState().bridge.screenshotCount === 1", 8000)
        latest_shot = api_fetch(page, "GET", f"/api/profiles/{pid}/bridge/screenshot/latest")
        assert latest_shot["status"] == 200
        assert latest_shot["data"]["mime"] == "image/jpeg"
        assert latest_shot["data"]["size_bytes"] < 200 * 1024
        assert latest_shot["data"]["data_url"].startswith("data:image/jpeg;base64,")

        # 7. 竖屏 768×1024 布局核验（确认新增底部语音伴随按钮零溢出、主舞台保持 75%-85%）
        page.set_viewport_size({"width": 768, "height": 1024})
        page.wait_for_timeout(350)
        assert_layout(page, 768, 1024, "阶段5竖屏")
        shot(page, shots_dir, "s5-09-portrait-layout.png")

        # 8. 黄金节点 ④：护眼到点 -> 局中不切屏/不弹全屏遮挡（目标 #1010），仅困倦字幕与轻提示；回首页后温和展示护眼休息界面
        page.set_viewport_size({"width": 1024, "height": 768})
        ptok = get_parent_token_via_api(page)
        assert api_fetch(page, "PATCH", f"/api/parent/profiles/{pid}/settings?parent_token={quote(ptok)}", {"daily_limit_minutes": 1})["status"] == 200
        add_pt = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 60, "client_id": st0["bridge"]["clientId"]})
        assert add_pt["status"] == 200 and add_pt["data"]["just_reached"] is True
        wait_eval(page, "window.__kidsIsland.getState().subtitle.mood === 'sleepy'", 6000)
        wait_eval(page, "window.__kidsIsland.getState().pendingEyecareReminder === true", 6000)
        assert get_state(page)["restOpen"] is False
        assert get_state(page)["stage"]["kind"] == "image"
        page.click('[data-testid="btn-home"]')
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=8000)
        shot(page, shots_dir, "s5-10-golden-eyecare-sleepy.png")

        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_stage5_voice_call_toggle_and_offline_graceful_fallback(stage5_server, browser, shots_dir):
    """验证 #699 语音通话授权（默认开启/显式关闭重开）与断网离线优雅降级为人工可玩。"""
    page = open_page(browser, stage5_server, 1024, 768, "s5-kid-voice")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        # 模拟平台 #699 已开放 /_supai/voice-call/info（ticket 故意 503 验证异常降级；再验证用户显式关闭开关）
        page.route(
            "**/_supai/voice-call/info",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"enabled": True, "ticket_url": "/_supai/voice-call/ticket", "ws_url": "/_supai/voice-call/ws"}),
            ),
        )
        page.route(
            "**/_supai/voice-call/ticket",
            lambda route: route.fulfill(status=503, content_type="application/json", body='{"detail":"ws busy"}'),
        )
        goto_ready(page, stage5_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().voice.platformSupported === true", 6000)
        # ticket 失败后平滑降级为 local_fallback，无崩溃
        assert get_state(page)["voice"]["mode"] == "local_fallback"

        # 打开浮层验证“关闭常开通话”显式开关可切换并持久化
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page.click('[data-testid="vcall-toggle"]')
        wait_eval(page, "window.__kidsIsland.getState().voice.mode === 'user_off'", 4000)
        assert page.locator('[data-testid="vcall-toggle"]').inner_text() == "开启 AI 通话"
        page.click('[data-testid="close-talk"]')

        # 先进入一节互动课，然后模拟浏览器断网（offline），验证离线降级无崩溃且页面继续可交互
        open_lesson(page, "w01-math-count", '[data-testid="stage-iframe"]')
        page._kids_context.set_offline(True)
        page.evaluate("window.dispatchEvent(new Event('offline'))")
        wait_eval(page, "window.__kidsIsland.getState().voice.mode === 'offline'", 4000)
        # 离线状态下打开选课抽屉、在已加载的模板里依然可正常点击互动，绝不崩溃
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        shot(page, shots_dir, "s5-11-offline-fallback-playable.png")
        page.click('[data-testid="close-lessons"]')
        # 恢复在线
        page._kids_context.set_offline(False)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_stage5_supai_sdk_699_integration(stage5_server, browser):
    """验证 #699 通用平台 SDK（/_supai/sdk.js）接入：常驻会话、白名单操控动作与家长私密标记。"""
    page = open_page(browser, stage5_server, 1024, 768, "s5-kid-sdk")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        # 注入与线上 /_supai/sdk.js 契约一致的轻量 Stub，验证 SupaiSdkBridge 全链路装配
        page.add_init_script(
            """
            window.__kidsEnableSupaiSdk = true;
            window.__sdkCapture = { createdOpts: null, voiceOn: true };
            window.SupaiSiteSDK = {
              create(opts) {
                window.__sdkCapture.createdOpts = opts;
                return {
                  clientId: "cl_test699",
                  async init() {
                    if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                    return {
                      task_no: 777,
                      reused: false,
                      needs_consent: false,
                      voice_default_on: true,
                      voice_enabled_pref: true,
                      permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                    };
                  },
                  async pushState(po) { return { ok: true, seq: 1, po }; },
                  async startVoice() {
                    window.__sdkCapture.voiceOn = true;
                    if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                    return { ok: true };
                  },
                  stopVoice() {
                    window.__sdkCapture.voiceOn = false;
                    if (opts.onVoiceState) opts.onVoiceState({ state: "off", detail: "user_disabled", active: false, muted: false, explicitOff: true });
                  },
                  async toggleVoice() {
                    if (window.__sdkCapture.voiceOn) { this.stopVoice(); return false; }
                    await this.startVoice(); return true;
                  },
                  destroy() {},
                };
              },
            };
            """
        )
        goto_ready(page, stage5_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        st = get_state(page)
        assert st["supaiSdk"]["taskNo"] == 777
        assert st["supaiSdk"]["voiceOwned"] is True
        # 家长锁与家长看板必须标注 data-supai-private，确保平台 SDK 采集 DOM 时彻底剥离
        assert page.get_attribute("#parent-lock-layer", "data-supai-private") == "1"
        assert page.get_attribute("#parent-layer", "data-supai-private") == "1"

        # 触发平台 SDK 注册动作：open_lesson -> 切换至互动数数课
        res_open = page.evaluate("window.__sdkCapture.createdOpts.actions.open_lesson({ lesson_id: 'w01-math-count', pack_id: 'age-4-5' })")
        assert res_open["ok"] is True
        active_frame(page, '[data-testid="choice-2"]', timeout_ms=8000)

        # 触发平台 SDK 注册动作：remix_lesson -> 安全沙箱挖掘机改题
        res_remix = page.evaluate("window.__sdkCapture.createdOpts.actions.remix_lesson({ request: '换成挖掘机数数' })")
        assert res_remix["ok"] is True
        active_frame(page, '[data-testid="remix-stage"]', timeout_ms=8000)
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"

        # 验证按需截图回调返回合法脱敏 JPEG data_url
        shot_res = page.evaluate("window.__sdkCapture.createdOpts.onScreenshot({ maxWidth: 640, quality: 0.65 })")
        assert shot_res["ok"] is True and shot_res["mime_type"] == "image/jpeg" and shot_res["data_url"].startswith("data:image/jpeg;base64,")
        assert not page_errors, page_errors
    finally:
        close_page(page)
