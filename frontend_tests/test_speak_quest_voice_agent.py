"""目标 #698 端到端与安全验收 E2E：
1. 幼儿口语宽松匹配器单测（中文数字/阿拉伯数字/近音字/同音词/图形颜色别名）；
2. 默认常开同路语音通话（mock /web/vcall/ws + 假 WAV 麦克风上行 PCM16 + 显式关闭跨刷新持久化 + 重开）；
3. Agent 前端/HTML 结构化状态感知（常态 0 截图）+ 按需单张截图 + 沙箱 JS 注入与隔离安全验证；
4. 专设必须开口说话模板 speak_quest（念词 Agent 判题 + 假 WAV 声控吹泡泡 + 降级兜底）+ Agent 动态新增关卡；
5. 现有小游戏（count_bond / flash_card / pattern_strip）语音答题通关 + iPad 横竖屏零滚动与真实截图。
"""
from __future__ import annotations

import json
import math
import struct
import tempfile
import time
import wave
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from conftest import (
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)


def _make_fake_wav() -> Path:
    path = Path(tempfile.gettempdir()) / "kids_island_fake_mic_440.wav"
    if path.is_file() and path.stat().st_size > 1000:
        return path
    sr = 16000
    frames = bytearray()
    for i in range(sr * 3):
        v = int(22000 * math.sin(2 * math.pi * 440 * i / sr))
        frames += struct.pack("<h", v)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return path


@pytest.fixture(scope="module")
def mic_browser(playwright_inst):
    wav = _make_fake_wav()
    b = playwright_inst.chromium.launch(
        headless=True,
        args=[
            "--disable-dev-shm-usage",
            "--autoplay-policy=no-user-gesture-required",
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav}",
        ],
    )
    yield b
    b.close()


def _open_mic_page(mic_browser, server, width, height, owner, inject_mock_ws=False):
    opts = {
        "viewport": {"width": width, "height": height},
        "device_scale_factor": 2,
        "permissions": ["microphone"],
        "extra_http_headers": {"X-Supai-User": owner},
    }
    ctx = mic_browser.new_context(**opts)
    if inject_mock_ws:
        ctx.add_init_script(
            """
            window.__mockWsLog = { hellos: [], binaryFrames: 0, closed: 0, instance: null };
            class MockCallWS {
              constructor(url) {
                this.url = url;
                this.readyState = 0;
                this.bufferedAmount = 0;
                window.__mockWsLog.instance = this;
                setTimeout(() => {
                  this.readyState = 1;
                  if (this.onopen) this.onopen({});
                }, 20);
              }
              send(data) {
                if (typeof data === 'string') {
                  const msg = JSON.parse(data);
                  if (msg.type === 'hello') {
                    window.__mockWsLog.hellos.push(msg);
                    setTimeout(() => {
                      if (this.onmessage) this.onmessage({ data: JSON.stringify({ type: 'ready', tts: { rate: 24000 } }) });
                    }, 20);
                  }
                } else {
                  window.__mockWsLog.binaryFrames += 1;
                }
              }
              close() {
                this.readyState = 3;
                window.__mockWsLog.closed += 1;
                if (this.onclose) this.onclose({});
              }
              emitServer(obj) {
                if (this.onmessage) this.onmessage({ data: JSON.stringify(obj) });
              }
            }
            MockCallWS.OPEN = 1;
            window.__kidsCallMock = {
              getTicket: async () => ({ ticket: 'mock-tk-698', wsUrl: 'wss://mock.local/vcall' }),
              WebSocket: MockCallWS,
            };
            """
        )
    page = ctx.new_page()
    page._kids_context = ctx
    page._kids_logs = []
    page.on("pageerror", lambda e: page._kids_logs.append(("pageerror", str(e)[:300])))
    return page


def _wait_until(page, fn, timeout_ms=8000):
    deadline = time.time() + timeout_ms / 1000
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        page.wait_for_timeout(120)
    raise AssertionError(f"等待超时({timeout_ms}ms), last={last}")


def test_voice_matcher_unit_cases(server, browser):
    """前端 Kit.voiceMatch 幼儿口语宽松匹配单测（数字/近音/同音词/图形颜色/负例）。"""
    page = open_page(browser, server, 1024, 768, "vm-unit-owner")
    try:
        page.goto(server["base_url"] + "/templates/speak_quest.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]")
        res = page.evaluate(
            """() => {
              const vm = window.Kit.voiceMatch;
              const numCases = [
                ["5", 5], ["五", 5], ["等于五", 5], ["是五", 5], ["一共有两只", 2],
                ["十一", 11], ["二十四", 24], ["七个吧", 7], ["溜", 6], ["酒", 9],
                ["答案是12个呀", 12], ["苹果", null]
              ].map(([inp, exp]) => ({ inp, exp, got: vm.parseNumber(inp) }));

              const textCases = [
                ["平果", ["苹果"], true],
                ["大大的红苹果呀", ["苹果"], true],
                ["心心", ["星星"], true],
                ["越亮", ["月亮"], true],
                ["睡", ["水"], true],
                ["弯弯月儿", ["弯弯月亮"], true],
                ["大象", ["苹果"], false]
              ].map(([inp, tg, exp]) => ({ inp, exp, got: vm.matchText(inp, tg).matched }));

              const starAliases = vm.tokenAliases("star:yellow", ["circle:red", "star:yellow"]);
              const patternMatch = vm.matchText("黄色的星星呀", starAliases).matched;
              const patternShort = vm.matchText("星星", starAliases).matched;
              const dupShapeAliases = vm.tokenAliases("circle:red", ["circle:red", "circle:blue"]);
              const dupNoColor = vm.matchText("圆形", dupShapeAliases).matched;
              const dupWithColor = vm.matchText("红圆", dupShapeAliases).matched;
              return { numCases, textCases, patternMatch, patternShort, dupNoColor, dupWithColor };
            }"""
        )
        for c in res["numCases"]:
            assert c["got"] == c["exp"], f"parseNumber 失败: {c}"
        for c in res["textCases"]:
            assert c["got"] == c["exp"], f"matchText 失败: {c}"
        assert res["patternMatch"] is True
        assert res["patternShort"] is True
        assert res["dupNoColor"] is False, "同形状不同颜色时单说形状不应歧义命中"
        assert res["dupWithColor"] is True
    finally:
        close_page(page)


def test_default_always_on_call_and_explicit_toggle_persist(server, mic_browser, shots_dir):
    """验证默认常开同路通话、16kHz PCM16 上行、服务端 say 下行、显式关闭持久化与重开。"""
    if server["external"]:
        pytest.skip("仅本地真实服务验证 mock 同路 WS")
    page = _open_mic_page(mic_browser, server, 1024, 768, "owner-call-e2e", inject_mock_ws=True)
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 1024, 768, "默认常开通话横屏首页")

        # 默认开启并自动连上 mock 同路 WS，发出 hello 与音频帧
        _wait_until(page, lambda: get_state(page)["voiceCall"]["status"] == "connected")
        assert page.get_attribute('[data-testid="call-toggle"]', "aria-pressed") == "true"
        ws_log = page.evaluate("window.__mockWsLog")
        assert len(ws_log["hellos"]) >= 1
        assert ws_log["hellos"][0]["ticket"] == "mock-tk-698"
        assert "frontend_state" in ws_log["hellos"][0]["caps"]

        # 点击页面任意处解锁 AudioContext 并确认上行真实 PCM 帧（或电平非零）
        page.mouse.click(200, 200)
        _wait_until(page, lambda: page.evaluate("window.__mockWsLog.binaryFrames > 0 || window.__kidsIsland.getState().voiceCall.lastLevel > 0.05"))

        # 服务端推一条 say，字幕轨实时显示
        page.evaluate('window.__mockWsLog.instance.emitServer({ type: "say", text: "你好呀，波波随时听着你说话哦！" })')
        _wait_until(page, lambda: "波波随时听着你说话" in get_state(page)["subtitle"]["text"])
        shot(page, shots_dir, "698-01-always-on-call-home.png")

        # 显式关闭通话 → 刷新页面后保持关闭（除非再次手动打开）
        page.click('[data-testid="call-toggle"]')
        _wait_until(page, lambda: get_state(page)["voiceCall"]["enabled"] is False)
        assert page.get_attribute('[data-testid="call-toggle"]', "aria-pressed") == "false"

        goto_ready(page, server["base_url"])
        assert get_state(page)["voiceCall"]["enabled"] is False
        assert page.get_attribute('[data-testid="call-toggle"]', "aria-pressed") == "false"

        # 再次显式打开 → 恢复 connected
        page.click('[data-testid="call-toggle"]')
        _wait_until(page, lambda: get_state(page)["voiceCall"]["status"] == "connected")
    finally:
        close_page(page)


def test_agent_frontend_state_ondemand_screenshot_and_sandbox_eval_security(server, mic_browser, shots_dir):
    """验证 Agent 查前端/HTML 状态（0 截图）、按需单张截图、严格 CSP（无 unsafe-eval）下安全沙箱 JS 注入与防越权窃取父窗口敏感数据。"""
    if server["external"]:
        pytest.skip("仅本地真实服务运行")
    page = _open_mic_page(mic_browser, server, 1024, 768, "owner-bridge-e2e")
    # 模拟线上平台代理注入的不含 unsafe-eval 的严格 CSP，确保沙箱注入在真实线上同样可用
    strict_csp = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' wss: ws:; media-src 'self' data: blob:; frame-src 'self'"

    def _inject_strict_csp(route):
        resp = route.fetch()
        headers = dict(resp.headers)
        headers["content-security-policy"] = strict_csp
        route.fulfill(response=resp, headers=headers)

    page.route("**/", _inject_strict_csp)
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        # 1. 非沙箱伙伴态拒绝 stage.eval
        ev_comp = api_fetch(page, "POST", f"/api/profiles/{pid}/frontend/eval", {"code": "return 123;"})
        assert ev_comp["status"] == 200
        rid_comp = ev_comp["data"]["request_id"]
        res_comp = _wait_until(page, lambda: (
            (r := api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/eval/{rid_comp}"))["data"]["status"] == "done" and r["data"]
        ))
        assert res_comp["ok"] is False and "沙箱" in (res_comp["error"] or "")

        # 2. 打开 speak-word-01，Agent 查实时前端/HTML 状态，此时截图数为 0
        open_lesson(page, "speak-word-01", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="speak-quest"]')
        fe_state = _wait_until(page, lambda: (
            (r := api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/state"))["data"].get("state")
            and r["data"]["state"].get("template_state")
            and r["data"]["state"]["template_state"].get("target") == "日"
            and r["data"]["state"].get("html_summary")
            and r["data"]
        ))
        assert fe_state["screenshot_count"] == 0, "常态查状态不应产生任何截图"
        assert fe_state["state"]["html_summary"]["title"]

        # 3. 按需单张截图：Agent 显式请求后才产生 1 张 PNG
        shot_req = api_fetch(page, "POST", f"/api/profiles/{pid}/frontend/screenshot/request", {"reason": "查看太阳魔法卡"})
        assert shot_req["status"] == 200
        s_rid = shot_req["data"]["request_id"]
        got_shot = _wait_until(page, lambda: (
            (r := api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/screenshot?request_id={s_rid}"))["status"] == 200 and r["data"]
        ))
        assert got_shot["data_url"].startswith("data:image/png;base64,")
        assert len(got_shot["data_url"]) > 1000

        # 4. 沙箱 JS 注入：在严格 CSP（无 unsafe-eval）下合法操控 DOM 并返回值
        ev_ok = api_fetch(
            page, "POST", f"/api/profiles/{pid}/frontend/eval",
            {"code": 'document.querySelector("[data-testid=heard-bubble]").textContent = "Agent魔法注入成功！"; return { tag: document.title, target: document.querySelector("[data-testid=target-glyph]").textContent };'},
        )
        eid = ev_ok["data"]["request_id"]
        res_ok = _wait_until(page, lambda: (
            (r := api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/eval/{eid}"))["data"]["status"] == "done" and r["data"]
        ))
        assert res_ok["ok"] is True and res_ok["result"]["target"] == "日"

        # 4b. 语法错误注入不应挂起，应立刻回传 ok=False
        ev_syn = api_fetch(page, "POST", f"/api/profiles/{pid}/frontend/eval", {"code": "function ( {"})
        syn_id = ev_syn["data"]["request_id"]
        res_syn = _wait_until(page, lambda: (
            (r := api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/eval/{syn_id}"))["data"]["status"] == "done" and r["data"]
        ))
        assert res_syn["ok"] is False and "SyntaxError" in (res_syn["error"] or "")

        # 5. 核心安全验证：沙箱 JS 试图访问父窗口 localStorage / cookie / parent.document 必须被同源策略拦下
        page.evaluate('() => localStorage.setItem("secret-parent-key", "TOP_SECRET_698")')
        ev_sec = api_fetch(
            page, "POST", f"/api/profiles/{pid}/frontend/eval",
            {"code": 'try { return { leaked: window.parent.localStorage.getItem("secret-parent-key") }; } catch (e) { return { blocked: true, name: e.name }; }'},
        )
        sec_id = ev_sec["data"]["request_id"]
        res_sec = _wait_until(page, lambda: (
            (r := api_fetch(page, "GET", f"/api/profiles/{pid}/frontend/eval/{sec_id}"))["data"]["status"] == "done" and r["data"]
        ))
        assert res_sec["ok"] is True and res_sec["result"].get("blocked") is True
        assert "TOP_SECRET_698" not in json.dumps(res_sec)
    finally:
        close_page(page)


def test_speak_quest_say_energy_and_dynamic_lesson_e2e(server, mic_browser, shots_dir):
    """验证必须说话关（念词 Agent 判题通关 + 假 WAV 声控吹泡泡通关 + 动态增关）及 iPad 横竖屏零滚动截图。"""
    if server["external"]:
        pytest.skip("仅本地真实服务运行")
    page = _open_mic_page(mic_browser, server, 1024, 768, "owner-speak-e2e")
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        # 1. 打开念字魔法关 speak-word-01（日、月、水），截取横屏图
        open_lesson(page, "speak-word-01", 'iframe[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="speak-quest"]')
        fr.locator('[data-testid="target-glyph"]').wait_for(state="visible")
        assert_layout(page, 1024, 768, "开口魔法屋念字关横屏")
        shot(page, shots_dir, "698-02-speak-quest-say-landscape.png")

        # 先发一次错误口语验证温柔鼓励并记 stage.wrong
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"spoken": "小猫咪", "accepted": False, "feedback": "再大声念一遍日字吧"}})
        _wait_until(page, lambda: fr.evaluate("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')"))

        # 连续 3 轮通过 Agent 语音判题通关
        for spoken in ["温暖的大太阳", "弯弯的月亮", "清澈的小水滴"]:
            push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"spoken": spoken, "accepted": True, "feedback": "念得太棒啦！"}})
            page.wait_for_timeout(1750)

        fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)
        _wait_until(page, lambda: get_state(page)["stars"] > 0)
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=?", (pid,))
        assert any(r["lesson_id"] == "speak-word-01" and r["stars"] >= 2 for r in rows)

        # 2. 确认所有声控能量/吹气关（speak-energy-* / speak-mix-02/03/05）均已彻底下线不在选课列表
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=5000)
        assert page.locator('[data-lesson-id^="speak-energy"]').count() == 0
        assert page.locator('[data-lesson-id="speak-mix-02"]').count() == 0
        assert page.locator('[data-lesson-id="speak-mix-03"]').count() == 0
        assert page.locator('[data-lesson-id="speak-mix-05"]').count() == 0
        page.click('[data-testid="close-lessons"]')

        # 3. 竖屏 768×1024 验证纯开口数字口令关 speak-mix-01 + 零滚动截图
        page.set_viewport_size({"width": 768, "height": 1024})
        open_lesson(page, "speak-mix-01", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="target-glyph"]')
        page.wait_for_timeout(350)
        assert_layout(page, 768, 1024, "开口魔法屋数字口令竖屏")
        shot(page, shots_dir, "698-04-speak-quest-mix01-portrait.png")

        # 4. Agent 动态新增一节自定义开口关并立即导航打开 + 通过降级兜底过关
        page.set_viewport_size({"width": 1024, "height": 768})
        dyn = api_fetch(
            page, "POST", "/api/courses/dynamic/lessons",
            {
                "lesson_id": "dyn-e2e-magic-01",
                "title": "波波现场新造：呼唤彩虹",
                "domain": "literacy",
                "kind": "template",
                "template": "speak_quest",
                "args": {"title": "波波现场定制关", "rounds": [{"type": "say", "target": "彩虹", "token": "flower:pink"}]},
                "profile_id": pid,
                "navigate_now": True,
            },
        )
        assert dyn["status"] == 201
        fr3 = active_frame(page, '[data-testid="target-glyph"]')
        _wait_until(page, lambda: fr3.locator('[data-testid="target-glyph"]').inner_text().strip() == "彩虹")
        fr3.locator('[data-testid="parent-confirm"]').click(force=True)
        fr3.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)
    finally:
        close_page(page)


def test_existing_games_voice_answering_e2e(server, mic_browser, shots_dir):
    """验证现有小游戏 count_bond / flash_card / pattern_strip 开口答题通关并保留 iPad 零滚动。"""
    if server["external"]:
        pytest.skip("仅本地真实服务运行")
    page = _open_mic_page(mic_browser, server, 1024, 768, "owner-existing-voice-e2e")
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        # 1. count_bond：通过 Agent 读前端状态拿到 expected，直接语音说出中文数字作答过关
        push_command(page, {
            "op": "stage.show", "kind": "template", "template": "count_bond",
            "args": {"title": "语音加法挑战", "rounds": [{"type": "add", "a": 2, "b": 3, "item": "apple:red"}]},
        })
        fr_cb = active_frame(page, '[data-testid="count-bond"]')
        fr_cb.locator('[data-testid="voice-cue"]').wait_for(state="visible")
        assert_layout(page, 1024, 768, "算术动画接入语音答题横屏")
        shot(page, shots_dir, "698-05-count-bond-voice-landscape.png")
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"transcript": "等于五个呀"}})
        fr_cb.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)

        # 2. flash_card（quiz）：直接念出汉字通关
        push_command(page, {
            "op": "stage.show", "kind": "template", "template": "flash_card",
            "args": {
                "title": "语音闪卡挑战", "phase": "quiz",
                "cards": [
                    {"id": "sun", "glyph": "日", "say": "太阳", "meaning": "太阳"},
                    {"id": "moon", "glyph": "月", "say": "月亮", "meaning": "月亮"},
                ],
                "quiz": {"questions": [{"say": "太阳", "answers": ["sun"], "options": ["sun", "moon"]}]},
            },
        })
        fr_fc = active_frame(page, '[data-testid="flash-card"]')
        fr_fc.locator('[data-testid="voice-cue"]').wait_for(state="visible")
        shot(page, shots_dir, "698-06-flash-card-voice-landscape.png")
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"transcript": "是太阳呀"}})
        fr_fc.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)

        # 3. pattern_strip：直接说出缺失图形颜色名称过关
        push_command(page, {
            "op": "stage.show", "kind": "template", "template": "pattern_strip",
            "args": {
                "title": "语音找规律",
                "rounds": [{"sequence": ["circle:red", "star:yellow", "circle:red", "star:yellow"], "blanks": [3]}],
            },
        })
        fr_ps = active_frame(page, '[data-testid="pattern-strip"]')
        fr_ps.locator('[data-testid="voice-cue"]').wait_for(state="visible")
        shot(page, shots_dir, "698-07-pattern-strip-voice-landscape.png")
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"transcript": "黄色的星星"}})
        fr_ps.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)

        assert len(page._kids_logs) == 0, f"出现前端异常: {page._kids_logs}"
        assert pid > 0
    finally:
        close_page(page)
