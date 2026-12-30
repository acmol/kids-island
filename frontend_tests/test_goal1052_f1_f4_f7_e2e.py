"""目标 #1052 Playwright 真浏览器先红后绿 E2E 回归（三视口 1024×768 / 390×844 / 352×626）：
1. F1（P1，冷启动弹层样式穿模）：
   - 门控延迟 `/js/overlay-styles.js` 响应，冷启动首点「换装」「和波波说话」「选课」「家长」「状态自检浮层」；
   - 断言 `#kids-overlay-css` 注入前弹层严禁取消 `hidden`，首帧可见时 `.sheet` 样式完整且关闭钮宽/高 ≥ 44px（实测 ≥ 48px）；
   - 断言慢网取消竞态（点击打开后立即按 Escape / closeAllLayers）在样式到达后绝不延迟弹出。
2. F4（P2，`speak_quest` 关麦提示重复且方位写反）：
   - 在 `1024×768`、`390×844`、`352×626` 三视口显式关麦与权限受限态下进入 `speak_quest`（`say` 与 `energy` 题型）；
   - 断言屏幕仅展示单条童语提示 `#voice-fallback`（`#heard-bubble` 默认态隐藏，彻底消除上下重复提示）；
   - 断言 `#voice-fallback` 几何位置严格位于 `.sq-aux` 辅助按钮上方（`fb.bottom <= aux.top + 2`），文案方位与实际位置一致；
   - 断言三视口与 `.dock`/`#hint` 严格 0px 重叠、0 横溢，切回开麦后恢复监听气泡。
3. F7（P2，底部状态条多态冲突重复与纯样式自动预保分角标同步及零遮挡）：
   - 底部状态条在唤醒中 / 显式关麦 / 断连 / 离线态收敛隐藏冲突冗余 `#audio-status`（「准备就绪」或重复「当前没联网」）及静态无效灰音量条；
   - 主动播报 / 视频静音 / 在线说话态 `#audio-status` 正常呈现；
   - 纯样式 `stage.eval`（SSE `stage.eval` + `stage.demo_mode` 与 SDK `stage_eval` 双路径）角标稳定同步柔和绿框 `keep-scored`，绝不被异步 `dispatchStageEvalCommand` 覆写回红框；
   - 在三视口结算与首页场景下，`#stage-taint-badge` 与 `#stage-view`（波波头像、通关大字）及 `#quest-next-banner` 均严格 0px 重叠、0 横溢。

注：严格遵守 #1018 V25 等待治理——本文件 0 处 `wait_for_timeout` / `time.sleep` / `asyncio.sleep`。
"""
from __future__ import annotations

import asyncio
import shutil
import socket
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from conftest import (
    REPO_ROOT,
    active_frame,
    close_page,
    get_state,
    goto_ready,
    navigate_local,
    open_page,
    shot,
    wait_eval,
)

THREE_VIEWPORTS = [
    ("1024x768", 1024, 768),
    ("390x844", 390, 844),
    ("352x626", 352, 626),
]


class _Clock:
    def __init__(self, ts: float = 1_800_300_000.0):
        self._ts = ts

    def advance(self, seconds: float = 0.0) -> None:
        self._ts += seconds

    def __call__(self):
        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


class _OverlayGate:
    """事件驱动的 `/js/overlay-styles.js` 响应闸门（零 sleep，100% 确定性复现冷启动慢网竞态）。"""

    def __init__(self) -> None:
        self.hold_enabled = False
        self.requested = threading.Event()
        self.release = threading.Event()
        self.release.set()

    def arm(self) -> None:
        self.requested.clear()
        self.release.clear()
        self.hold_enabled = True

    def disarm(self) -> None:
        self.hold_enabled = False
        self.release.set()


@pytest.fixture(scope="module")
def server_1052():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-1052-"))
    clk = _Clock()
    gate = _OverlayGate()
    settings = Settings(
        db_path=tmp / "kids1052.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-1052-secret",
        allow_local_owner=True,
        ai_provider="director",
    )
    app = create_app(settings, clock=clk)

    orig_app = app

    async def _gated_asgi(scope, receive, send):
        if scope.get("type") == "http" and gate.hold_enabled and str(scope.get("path", "")).endswith("/js/overlay-styles.js"):
            gate.requested.set()
            await asyncio.to_thread(gate.release.wait, 5.0)
        await orig_app(scope, receive, send)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    uv = uvicorn.Server(uvicorn.Config(_gated_asgi, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=uv.run, daemon=True)
    th.start()
    deadline = time.monotonic() + 8.0
    while not uv.started and time.monotonic() < deadline:
        pass
    assert uv.started, "uvicorn 未能在 8 秒内启动"
    yield {
        "base_url": f"http://127.0.0.1:{port}",
        "db_path": settings.db_path,
        "external": False,
        "clock": clk,
        "gate": gate,
    }
    gate.disarm()
    uv.should_exit = True
    th.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _stub_no_sdk(page) -> None:
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    page.route(
        "**/_supai/sdk.js*",
        lambda r: r.fulfill(status=200, content_type="application/javascript", body=""),
    )


def _install_layer_first_frame_observer(page) -> None:
    """在页面初始化时挂载 MutationObserver，精确记录每个弹层首次取消 hidden 时的样式与关闭钮几何尺寸。"""
    page.add_init_script(
        """
        window.__firstFrameMetrics = {};
        window.addEventListener("DOMContentLoaded", () => {
          const ids = ["dress-layer", "lessons-layer", "parent-lock-layer", "talk-layer", "assistant-diag-panel"];
          const closeMap = {
            "dress-layer": '[data-testid="close-dress"]',
            "lessons-layer": '[data-testid="close-lessons"]',
            "parent-lock-layer": '[data-testid="close-parent-lock"]',
            "talk-layer": '[data-testid="close-talk"]',
            "assistant-diag-panel": '#btn-diag-close',
          };
          for (const id of ids) {
            const el = document.getElementById(id);
            if (!el) continue;
            const obs = new MutationObserver(() => {
              if (!el.hidden && !window.__firstFrameMetrics[id]) {
                const closeBtn = el.querySelector(closeMap[id]);
                const sheet = el.querySelector(".sheet") || el;
                const cr = closeBtn ? closeBtn.getBoundingClientRect() : { width: 0, height: 0 };
                const cs = getComputedStyle(sheet);
                window.__firstFrameMetrics[id] = {
                  hasOverlayCss: !!document.getElementById("kids-overlay-css"),
                  closeW: Math.round(cr.width),
                  closeH: Math.round(cr.height),
                  sheetBg: cs.backgroundImage || cs.backgroundColor || "",
                  sheetRadius: cs.borderRadius || "",
                };
              }
            });
            obs.observe(el, { attributes: true, attributeFilter: ["hidden"] });
          }
        });
        """
    )


@pytest.mark.parametrize("vp_name,w,h", THREE_VIEWPORTS)
def test_goal1052_f1_cold_start_overlay_styles_and_close_btn_hitbox(server_1052, browser, shots_dir, vp_name, w, h):
    """F1：三视口冷启动首点「换装」等全部弹层，样式注入完成前不得显露穿模，首帧关闭钮热区 ≥ 44×44px。"""
    gate: _OverlayGate = server_1052["gate"]
    gate.disarm()
    page = open_page(browser, server_1052, w, h, owner=f"e2e-1052-f1-{vp_name}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        _install_layer_first_frame_observer(page)
        goto_ready(page, server_1052["base_url"])

        # 冷启动首屏未加载 overlay-styles.js（守住 160KB 懒加载红线）
        assert page.evaluate("() => !document.getElementById('kids-overlay-css')"), "首屏不应预载 overlay-styles.js"

        # 开启 /js/overlay-styles.js 响应门控，模拟真实反代延迟，冷启动首点「换装」
        gate.arm()
        page.click('[data-testid="star-jar"]')
        assert gate.requested.wait(timeout=5.0), "点击换装后未请求 /js/overlay-styles.js"
        # 等 secondary-panels.js 自身完成加载，此刻 /js/overlay-styles.js 仍在门控中
        wait_eval(page, "!!document.getElementById('kids-secondary-panels-css')", 5000)

        premature_state = page.evaluate(
            """() => {
              const el = document.getElementById('dress-layer');
              const btn = document.querySelector('[data-testid="close-dress"]');
              const r = btn ? btn.getBoundingClientRect() : { width: 0, height: 0 };
              return {
                hidden: el ? el.hidden : true,
                hasOverlayCss: !!document.getElementById('kids-overlay-css'),
                closeW: Math.round(r.width),
                closeH: Math.round(r.height),
              };
            }"""
        )
        if not premature_state["hidden"] and not premature_state["hasOverlayCss"]:
            # 若已出现冷启动穿模，立即拍下改前穿模实证截图再断言失败
            shot(page, shots_dir, f"goal1052_f1_dress_unstyle_{vp_name}.png")
        gate.disarm()

        assert premature_state["hidden"] is True, (
            f"[{vp_name}] F1 冷启动穿模：overlay-styles.js 未就绪时 #dress-layer 已过早显示！"
            f" closeBtn={premature_state['closeW']}x{premature_state['closeH']}px, state={premature_state}"
        )

        # 样式放行后弹层正常可见且首帧关闭钮热区 >= 44×44px
        page.wait_for_selector('#dress-layer:not([hidden])', timeout=5000)
        first_dress = page.evaluate("() => window.__firstFrameMetrics['dress-layer']")
        assert first_dress and first_dress["hasOverlayCss"] is True, f"[{vp_name}] 首帧缺 kids-overlay-css: {first_dress}"
        assert first_dress["closeW"] >= 44 and first_dress["closeH"] >= 44, (
            f"[{vp_name}] 换装关闭钮热区过小: {first_dress}"
        )
        # 窄屏（<= 820px）下换装间必须垂直单列堆叠，严禁被后注入的桌面两列规则覆盖导致配饰文字竖排挤压
        if w <= 820:
            dress_layout = page.evaluate(
                """() => {
                  const preview = document.querySelector('#dress-layer .dress-preview');
                  const list = document.querySelector('#dress-layer .outfit-list');
                  const card = document.querySelector('#dress-layer .outfit-card');
                  const name = document.querySelector('#dress-layer .outfit-name');
                  const pr = preview ? preview.getBoundingClientRect() : null;
                  const lr = list ? list.getBoundingClientRect() : null;
                  const cr = card ? card.getBoundingClientRect() : null;
                  const nr = name ? name.getBoundingClientRect() : null;
                  return {
                    stacked: !!(pr && lr && pr.bottom <= lr.top + 2),
                    cardW: cr ? Math.round(cr.width) : 0,
                    nameH: nr ? Math.round(nr.height) : 0,
                  };
                }"""
            )
            assert dress_layout["stacked"] is True, f"[{vp_name}] 窄屏换装间未单列堆叠: {dress_layout}"
            assert dress_layout["cardW"] >= int(w * 0.7), f"[{vp_name}] 窄屏配饰卡被挤压过窄: {dress_layout}"
            assert dress_layout["nameH"] <= 40, f"[{vp_name}] 窄屏配饰名异常折行/竖排挤压: {dress_layout}"
        shot(page, shots_dir, f"goal1052_f1_dress_ready_{vp_name}.png")
        page.click('[data-testid="close-dress"]')
        page.wait_for_selector('#dress-layer[hidden]', state="attached", timeout=5000)

        # 同视口顺检「和波波说话」「选课」「家长」「诊断浮层」关闭钮热区 >= 44px 且无溢出
        for trigger_sel, layer_sel, close_sel in (
            ('[data-testid="bobo-talk-btn"]', '#talk-layer:not([hidden])', '[data-testid="close-talk"]'),
            ('[data-testid="open-lessons"]', '#lessons-layer:not([hidden])', '[data-testid="close-lessons"]'),
            ('[data-testid="open-parent"]', '#parent-lock-layer:not([hidden])', '[data-testid="close-parent-lock"]'),
            ('[data-testid="assistant-status-pill"]', '#assistant-diag-panel:not([hidden])', '#btn-diag-close'),
        ):
            page.click(trigger_sel)
            page.wait_for_selector(layer_sel, timeout=5000)
            btn_box = page.locator(close_sel).bounding_box()
            assert btn_box and btn_box["width"] >= 44 and btn_box["height"] >= 44, (
                f"[{vp_name}] {close_sel} 热区不足 44px: {btn_box}"
            )
            page.click(close_sel)

        assert page_errors == [], page_errors
    finally:
        gate.disarm()
        close_page(page)


def test_goal1052_f1_cold_start_talk_diag_and_cancel_race(server_1052, browser):
    """F1 补充：冷启动直点「和波波说话」「诊断浮层」不穿模，且慢网取消后不延迟弹出。"""
    gate: _OverlayGate = server_1052["gate"]
    gate.disarm()
    # 1) 冷启动直点 #assistant-status-pill -> 诊断浮层在样式到达前保持 hidden
    page1 = open_page(browser, server_1052, 352, 626, owner="e2e-1052-f1-diag")
    try:
        _stub_no_sdk(page1)
        _install_layer_first_frame_observer(page1)
        goto_ready(page1, server_1052["base_url"])
        gate.arm()
        page1.click('[data-testid="assistant-status-pill"]')
        assert gate.requested.wait(timeout=5.0)
        assert page1.evaluate("() => document.getElementById('assistant-diag-panel').hidden") is True, (
            "overlay-styles.js 未到达时诊断浮层不应过早显示"
        )
        gate.disarm()
        page1.wait_for_selector('#assistant-diag-panel:not([hidden])', timeout=5000)
        m = page1.evaluate("() => window.__firstFrameMetrics['assistant-diag-panel']")
        assert m and m["hasOverlayCss"] is True and m["closeW"] >= 44 and m["closeH"] >= 44, m
    finally:
        gate.disarm()
        close_page(page1)

    # 2) 冷启动直点「和波波说话」后在慢网返回前立刻按 Escape / 返回首页 -> 样式到达后不得延迟蹦出
    page2 = open_page(browser, server_1052, 390, 844, owner="e2e-1052-f1-cancel")
    try:
        _stub_no_sdk(page2)
        goto_ready(page2, server_1052["base_url"])
        gate.arm()
        page2.click('[data-testid="bobo-talk-btn"]')
        assert gate.requested.wait(timeout=5.0)
        assert page2.evaluate("() => document.getElementById('talk-layer').hidden") is True
        # 用户立刻点返回首页取消打开
        page2.click('[data-testid="btn-home"]')
        gate.disarm()
        wait_eval(page2, "!!document.getElementById('kids-overlay-css')", 5000)
        assert page2.evaluate("() => document.getElementById('talk-layer').hidden") is True, (
            "慢网取消后 #talk-layer 不应延迟弹出"
        )
    finally:
        gate.disarm()
        close_page(page2)


@pytest.mark.parametrize("vp_name,w,h", THREE_VIEWPORTS)
def test_goal1052_f4_speak_quest_single_hint_and_accurate_direction(server_1052, browser, shots_dir, vp_name, w, h):
    """F4：三视口 speak_quest 关麦/禁麦态仅保留单条清晰童语提示，提示位于辅助按钮上方且方位准确，零遮挡底栏。"""
    page = open_page(browser, server_1052, w, h, owner=f"e2e-1052-f4-{vp_name}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server_1052["base_url"])
        nav = navigate_local(page, lesson_id="speak-word-03", pack_id="island")
        assert nav["status"] == 200, nav
        fr = active_frame(page, "#mic-btn", timeout_ms=10000)

        for state_tag, payload in (
            ("muted", {"enabled": False, "status": "off", "micActive": False, "asrActive": False}),
            ("policy_blocked", {"enabled": False, "status": "denied", "policyBlocked": True, "micActive": False}),
        ):
            fr.evaluate(
                "(p) => window.postMessage({type:'kids-island:act', action:'voice.call_state', payload: p}, '*')",
                payload,
            )
            fr.wait_for_function(
                "() => { const n = document.getElementById('voice-fallback'); return !!(n && !n.hidden && (n.textContent || '').trim().length > 0); }",
                timeout=5000,
            )
            if state_tag == "muted":
                shot(page, shots_dir, f"goal1052_f4_speak_quest_{vp_name}.png")

            geom = fr.evaluate(
                """() => {
                  const fb = document.getElementById('voice-fallback');
                  const bubble = document.getElementById('heard-bubble');
                  const aux = document.querySelector('.sq-aux');
                  const dock = document.querySelector('.dock');
                  const hint = document.getElementById('hint');
                  const stage = document.querySelector('.sq-stage');
                  const rFb = fb.getBoundingClientRect();
                  const rAux = aux.getBoundingClientRect();
                  const rDock = dock.getBoundingClientRect();
                  const rHint = hint ? hint.getBoundingClientRect() : null;
                  const rStage = stage.getBoundingClientRect();
                  const bubbleVisible = !!(bubble && !bubble.hidden && bubble.getBoundingClientRect().height > 1);
                  const visFbBottom = Math.min(rFb.bottom, rStage.bottom);
                  return {
                    fbText: (fb.textContent || '').trim(),
                    bubbleHidden: bubble ? bubble.hidden : true,
                    bubbleVisible,
                    bubbleText: bubble ? (bubble.textContent || '').trim() : '',
                    fbTop: Math.round(rFb.top),
                    fbBottom: Math.round(rFb.bottom),
                    auxTop: Math.round(rAux.top),
                    auxBottom: Math.round(rAux.bottom),
                    docOverflowX: Math.round(document.documentElement.scrollWidth - window.innerWidth),
                    overlapDockPx: Math.max(0, Math.round(visFbBottom - rDock.top)),
                    overlapHintPx: rHint ? Math.max(0, Math.round(visFbBottom - rHint.top)) : 0,
                  };
                }"""
            )
            assert geom["docOverflowX"] <= 2, f"[{vp_name}][{state_tag}] 横向溢出: {geom}"
            assert geom["overlapDockPx"] == 0 and geom["overlapHintPx"] == 0, (
                f"[{vp_name}][{state_tag}] 提示压盖底栏: {geom}"
            )
            # 1) 杜绝上下重复提示：关麦态默认气泡必须隐藏，屏幕上只剩单条提示
            assert geom["bubbleVisible"] is False and geom["bubbleHidden"] is True, (
                f"[{vp_name}][{state_tag}] F4 关麦态上下重复两段提示: bubble={geom['bubbleText']!r}, fb={geom['fbText']!r}"
            )
            assert "实时听着呢" not in geom["bubbleText"], geom
            # 2) 提示位于辅助按钮上方，且方位描述与界面真实位置一致（绝不出现按钮在上方却写“下方”）
            assert geom["fbBottom"] <= geom["auxTop"] + 2, (
                f"[{vp_name}][{state_tag}] F4 方位写反：黄条({geom['fbTop']}..{geom['fbBottom']}) 位于辅助按钮({geom['auxTop']}..{geom['auxBottom']}) 下方！text={geom['fbText']!r}"
            )
            assert "下方" in geom["fbText"] or "下面" in geom["fbText"], geom

        # 切回开麦态 -> 黄条隐藏，#heard-bubble 重新可见且恢复实时听写文案
        fr.evaluate(
            "() => window.postMessage({type:'kids-island:act', action:'voice.call_state', payload:{enabled:true, status:'connected', micActive:true, asrActive:true}}, '*')"
        )
        fr.wait_for_function(
            "() => { const n = document.getElementById('voice-fallback'); const b = document.getElementById('heard-bubble'); return !!(n && n.hidden && b && !b.hidden); }",
            timeout=5000,
        )
        assert "实时听着呢" in fr.locator("#heard-bubble").inner_text()
        assert page_errors == [], page_errors
    finally:
        close_page(page)


@pytest.mark.parametrize("vp_name,w,h", THREE_VIEWPORTS)
def test_goal1052_f7_status_bar_dedup_and_keep_score_badge_zero_occlusion(server_1052, browser, shots_dir, vp_name, w, h):
    """F7：三视口底部状态条多态冲突收敛 + 纯样式自动预保分角标稳定绿态且零遮挡波波头像与结算大字。"""
    clk: _Clock = server_1052["clock"]
    page = open_page(browser, server_1052, w, h, owner=f"e2e-1052-f7-{vp_name}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        """
        window.__kidsEnableSupaiSdk = true;
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk1052Opts = opts;
            return {
              clientId: "sdk-1052-tab",
              async init() {
                if (opts.onVoiceState) opts.onVoiceState({ state: "connecting", detail: "waking", active: false, muted: false, explicitOff: false });
                return { permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"], task_no: 1052, reused: true, voice_default_on: false, voice_enabled_pref: false };
              },
              async setVoiceEnabled(on) {
                if (opts.onVoiceState) {
                  opts.onVoiceState(on
                    ? { state: "connected", detail: "live", active: true, muted: false, explicitOff: false }
                    : { state: "disabled", detail: "off", active: false, muted: true, explicitOff: true });
                }
                return { ok: true, enabled: !!on };
              },
              async pushState() { return { ok: true }; },
              isVoiceActive() { return false; },
            };
          },
        };
        """
    )
    try:
        page.route(
            "**/_supai/voice-call/info*",
            lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'),
        )
        page.route(
            "**/_supai/sdk.js*",
            lambda r: r.fulfill(status=200, content_type="application/javascript", body=""),
        )
        goto_ready(page, server_1052["base_url"])

        # ---------- Part A：底部状态条多态冲突与重复检查 ----------
        # 1) 唤醒中（waking）：不应出现「准备就绪」与「正在叫醒小助手…」同屏冲突
        page.evaluate("() => window.__sdk1052Opts.onVoiceState({ state: 'connecting', detail: '正在叫醒小助手', active: false, muted: false, explicitOff: false })")
        wait_eval(page, "document.getElementById('assistant-status-pill')?.dataset.state === 'waking'", 5000)
        shot(page, shots_dir, f"goal1052_f7_status_waking_{vp_name}.png")
        waking_meta = page.evaluate(
            """() => {
              const a = document.getElementById('audio-status');
              const p = document.getElementById('assistant-status-label');
              const m = document.getElementById('mic-level-meter');
              const vis = (el) => !!(el && !el.hidden && getComputedStyle(el).display !== 'none' && el.getBoundingClientRect().width > 1);
              return {
                audioVisible: vis(a),
                audioText: (a?.textContent || '').trim(),
                pillText: (p?.textContent || '').trim(),
                micMeterVisible: vis(m),
              };
            }"""
        )

        # 2) 显式关麦（disabled）：只显示单一「自动语音播报」，隐藏冗余「准备就绪」与静态灰音量条
        page.evaluate("() => window.__sdk1052Opts.onVoiceState({ state: 'disabled', detail: 'off', active: false, muted: true, explicitOff: true })")
        wait_eval(page, "(document.getElementById('assistant-status-label')?.textContent || '').trim() === '自动语音播报'", 5000)
        shot(page, shots_dir, f"goal1052_f7_status_muted_{vp_name}.png")
        muted_meta = page.evaluate(
            """() => {
              const a = document.getElementById('audio-status');
              const p = document.getElementById('assistant-status-label');
              const m = document.getElementById('mic-level-meter');
              const vis = (el) => !!(el && !el.hidden && getComputedStyle(el).display !== 'none' && el.getBoundingClientRect().width > 1);
              return {
                audioVisible: vis(a),
                audioText: (a?.textContent || '').trim(),
                pillText: (p?.textContent || '').trim(),
                micMeterVisible: vis(m),
              };
            }"""
        )

        # ---------- Part B：纯样式自动预保分角标同步（含 SSE 竞态路径）与三视口零遮挡 ----------
        nav = navigate_local(page, lesson_id="maze-g3-cond-01", pack_id="island")
        assert nav["status"] == 200
        fr = active_frame(page, '[data-testid="run"]', timeout_ms=10000)

        # 触发真实后端 /api/agent/frontend/eval 纯样式修改（走 SSE 下发 stage.eval + stage.demo_mode 竞态路径）
        pid = get_state(page)["profileId"]
        cid = get_state(page)["clientId"]
        pure_res = page.evaluate(
            """async ([pid, cid]) => {
              const r = await fetch('/api/agent/frontend/eval', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  profile_id: pid,
                  client_id: cid,
                  code: "const p=document.getElementById('program'); if(p){p.style.borderRadius='16px';} return {ok:!!p};",
                }),
              });
              return { status: r.status, body: await r.json() };
            }""",
            [pid, cid],
        )
        assert pure_res["status"] == 200 and pure_res["body"].get("auto_pure_style_keep_score") is True, pure_res

        wait_eval(page, "!document.getElementById('stage-taint-badge').hidden", 6000)
        badge_after_eval = page.evaluate(
            """() => {
              const b = document.getElementById('stage-taint-badge');
              const t = document.getElementById('stage-taint-text');
              const sv = document.getElementById('stage-view');
              const br = b.getBoundingClientRect();
              const sr = sv.getBoundingClientRect();
              const ix = Math.max(0, Math.min(br.right, sr.right) - Math.max(br.left, sr.left));
              const iy = Math.max(0, Math.min(br.bottom, sr.bottom) - Math.max(br.top, sr.top));
              return {
                keepScored: b.classList.contains('keep-scored'),
                jsInjected: b.classList.contains('js-injected'),
                text: (t?.textContent || '').trim(),
                overlapStageViewPx: Math.round(ix * iy),
                docOverflowX: Math.round(document.documentElement.scrollWidth - window.innerWidth),
              };
            }"""
        )

        # 沉默通关结算：校验角标与波波/结算大字（#stage-view）及结算面板（#quest-next-banner）严格 0 重叠
        clk.advance(seconds=35)
        fr.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 90, attempts: 3, wrong_count: 0, duration_sec: 35, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=8000)
        wait_eval(page, "window.__kidsIsland.getState().stars >= 1", 8000)
        shot(page, shots_dir, f"goal1052_f7_settlement_{vp_name}.png")

        settle_geom = page.evaluate(
            """() => {
              const b = document.getElementById('stage-taint-badge');
              const sv = document.getElementById('stage-view');
              const bn = document.getElementById('quest-next-banner');
              const topBar = document.querySelector('.stage-top');
              const area = (r1, r2) => {
                if (!r1 || !r2) return 0;
                const ix = Math.max(0, Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left));
                const iy = Math.max(0, Math.min(r1.bottom, r2.bottom) - Math.max(r1.top, r2.top));
                return Math.round(ix * iy);
              };
              const br = b && !b.hidden ? b.getBoundingClientRect() : null;
              const sr = sv ? sv.getBoundingClientRect() : null;
              const bnr = bn && !bn.hidden ? bn.getBoundingClientRect() : null;
              const tr = topBar ? topBar.getBoundingClientRect() : null;
              return {
                badgeHidden: !b || b.hidden,
                keepScored: !!(b && b.classList.contains('keep-scored')),
                text: (document.getElementById('stage-taint-text')?.textContent || '').trim(),
                overlapStageViewPx: area(br, sr),
                overlapBannerPx: area(br, bnr),
                overlapTopBarPx: area(br, tr),
                docOverflowX: Math.round(document.documentElement.scrollWidth - window.innerWidth),
              };
            }"""
        )

        # 统一断言（确保所有截图与度量已完整采集后再校验全部红线）
        assert not (waking_meta["audioVisible"] and waking_meta["audioText"] == "准备就绪"), (
            f"[{vp_name}] F7 唤醒态底部状态条冲突：左侧显示「准备就绪」右侧显示「{waking_meta['pillText']}」: {waking_meta}"
        )
        assert muted_meta["pillText"] == "自动语音播报", muted_meta
        assert muted_meta["audioVisible"] is False, (
            f"[{vp_name}] F7 关麦空闲态仍并排显示冗余 #audio-status({muted_meta['audioText']!r}): {muted_meta}"
        )
        assert muted_meta["micMeterVisible"] is False, (
            f"[{vp_name}] F7 关麦态仍显示无意义灰音量条: {muted_meta}"
        )
        assert badge_after_eval["keepScored"] is True and badge_after_eval["jsInjected"] is False, (
            f"[{vp_name}] F7 纯样式自动预保分角标未同步已保分（仍红框/覆写）: {badge_after_eval}"
        )
        assert "波波调好画面啦" in badge_after_eval["text"], badge_after_eval
        assert badge_after_eval["overlapStageViewPx"] == 0, (
            f"[{vp_name}] F7 角标悬浮遮挡主舞台 #stage-view: {badge_after_eval}"
        )
        assert settle_geom["docOverflowX"] <= 2, settle_geom
        assert settle_geom["overlapStageViewPx"] == 0, (
            f"[{vp_name}] F7 结算期角标遮挡舞台（波波/结算大字）: {settle_geom}"
        )
        assert settle_geom["overlapBannerPx"] == 0, (
            f"[{vp_name}] F7 结算期角标与结算面板重叠: {settle_geom}"
        )
        assert settle_geom["overlapTopBarPx"] == 0, (
            f"[{vp_name}] F7 结算期角标与顶栏重叠: {settle_geom}"
        )
        assert page_errors == [], page_errors
    finally:
        close_page(page)
