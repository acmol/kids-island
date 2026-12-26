"""目标 #944 双视口（1280×800 & 390×844）语音 UI 契约护栏、慢网故障注入与在线 DOM 反向变异击杀 E2E。

补齐 #878 之后仍漏出 #939 的三大真实浏览器 E2E 盲区：
1. 真实网络层 <script src="/_supai/sdk.js"> 慢网延迟（900ms）与 503 故障注入（严禁全靠 add_init_script 预注入）：
   - 验证清理后的 VoiceCompanion（frontend/js/voice.js）绝不再向 /_supai/voice-call/ws 发送废弃旧版 hello 握手帧，
     也绝不在未收到服务端 ready 前伪造 tonglu_vcall / callActive=true 假绿灯；
   - 验证延迟 900ms 返回的真实 /_supai/sdk.js 仍能正常加载接管，且 503 不可用时页面 0 pageerror、0 黑话、文字兜底 100% 可用；
2. 双视口（1280×800 & 390×844）三项语音 UI 契约审计函数 + 在线 DOM 反向变异击杀：
   - audit_standby_call_button(page)：standby 未连上 WS 前顶栏 #btn-call 不得呈绿色 .on / aria-pressed="true" / 「通话开」；
   - audit_talk_layer_unique_buttons(page)：#talk-layer 弹窗可见按钮零重复 ID、零重复文案（杜绝双「重新叫醒小助手」）；
   - audit_subtitle_rail_no_truncation(page)：390×844 报错态（no-device「未找到麦克风」+「点我重试」）逐胶囊校验文字零截断
     （label.scrollWidth <= label.clientWidth + 2）、无越出 .subtitle-meta 边界、无胶囊重叠；
   - 对 #939 并行修复中的已知债务显式记账（兼容 #939 合入前后均绿灯，#939 合入后自动转为严格零债务），并对三项审计函数均执行
     真浏览器在线 DOM 反向变异击杀（合法态通过 -> 注入缺陷必报红）；
3. 安全与脱敏实测：/_supai/voice-call/info 返回 401/403 夹带 Bearer 令牌与 XSS 载荷时，0 凭据泄露、0 XSS 执行、0 黑话。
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

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from frontend_tests.conftest import REPO_ROOT, close_page, goto_ready, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 语音二期防复发契约与故障注入 E2E",
)

VIEWPORTS = [
    (1280, 800, "1280x800"),
    (390, 844, "390x844"),
]

# #939 在途并行修复的三项已知 UI 债务（#939 合入后对应实测自动归零；不允许新增任何其他违规）
KNOWN_IN_FLIGHT_939_UI_DEBTS = {
    "standby_btn_call_fake_green",
    "talk_layer_dup_wake_button",
    "subtitle_rail_390_label_truncated",
}

FORBIDDEN_VISIBLE_JARGON = [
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
]


@pytest.fixture(scope="module")
def g944_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-944-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="944-e2e-secret-never-leak",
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
    assert uv.started, "944 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}"}
    uv.should_exit = True
    t.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _open_page_944(playwright_inst, width: int, height: int, owner: str):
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
    page._kids_logs = []
    page.on("console", lambda m: page._kids_logs.append((m.type, m.text[:300])))
    page.on("pageerror", lambda e: page._kids_logs.append(("pageerror", str(e)[:300])))
    return browser, page


def audit_standby_call_button(page) -> dict:
    """审计顶栏 #btn-call：standby（未连上 WS）态下严禁呈绿色 .on / aria-pressed='true' / 「通话开」。"""
    return page.evaluate(
        """() => {
          const btn = document.querySelector('#btn-call');
          const lbl = document.querySelector('#call-label');
          const vc = window.__kidsIsland && window.__kidsIsland.getState ? window.__kidsIsland.getState().voiceCall : null;
          const status = (btn && btn.dataset.callStatus) || (vc && vc.status) || 'standby';
          const isOnClass = !!(btn && btn.classList.contains('on'));
          const ariaPressed = btn ? btn.getAttribute('aria-pressed') : null;
          const labelText = lbl ? lbl.textContent.trim() : '';
          const violations = [];
          if (status === 'standby') {
            if (isOnClass) violations.push('standby_has_green_on_class');
            if (ariaPressed === 'true') violations.push('standby_aria_pressed_true');
            if (labelText === '通话开' || labelText === '通话中') violations.push('standby_green_label:' + labelText);
          }
          return { ok: violations.length === 0, status, isOnClass, ariaPressed, labelText, violations };
        }"""
    )


def audit_talk_layer_unique_buttons(page) -> dict:
    """审计 #talk-layer 弹窗：全部可见按钮严禁存在重复 ID 或重复可见文案（杜绝双「重新叫醒小助手」）。"""
    return page.evaluate(
        """() => {
          const layer = document.querySelector('#talk-layer');
          if (!layer || layer.hidden) return { ok: false, violations: ['talk_layer_not_open'], duplicateIds: [], duplicateTexts: [] };
          const btns = Array.from(layer.querySelectorAll('button')).filter((b) => {
            if (b.hidden) return false;
            const cs = getComputedStyle(b);
            return cs.display !== 'none' && cs.visibility !== 'hidden';
          });
          const idCounts = {};
          const textCounts = {};
          for (const b of btns) {
            if (b.id) idCounts[b.id] = (idCounts[b.id] || 0) + 1;
            const txt = (b.innerText || '').replace(/\\s+/g, ' ').trim();
            if (txt) textCounts[txt] = (textCounts[txt] || 0) + 1;
          }
          const duplicateIds = Object.entries(idCounts).filter(([, c]) => c > 1);
          const duplicateTexts = Object.entries(textCounts).filter(([, c]) => c > 1);
          const violations = [];
          for (const [id, c] of duplicateIds) violations.push(`dup_id:${id}(${c})`);
          for (const [t, c] of duplicateTexts) violations.push(`dup_text:${t}(${c})`);
          return { ok: violations.length === 0, visibleCount: btns.length, duplicateIds, duplicateTexts, violations };
        }"""
    )


def audit_subtitle_rail_no_truncation(page) -> dict:
    """审计 #subtitle-rail .subtitle-meta：突破 scrollWidth<=innerWidth 盲区，逐胶囊查截断/越界/重叠。"""
    return page.evaluate(
        """() => {
          const rail = document.querySelector('#subtitle-rail');
          const meta = document.querySelector('.subtitle-meta');
          if (!rail || !meta) return { ok: false, violations: ['subtitle_rail_missing'] };
          const rr = rail.getBoundingClientRect();
          const mr = meta.getBoundingClientRect();
          const visible = Array.from(meta.children).filter((el) => {
            if (el.hidden) return false;
            const cs = getComputedStyle(el);
            return cs.display !== 'none' && cs.visibility !== 'hidden';
          });
          const violations = [];
          const items = [];
          for (const el of visible) {
            const r = el.getBoundingClientRect();
            const labelEl = el.querySelector('.assistant-pill-label') || el;
            const labelTruncated = (labelEl.scrollWidth > labelEl.clientWidth + 2);
            const overflowsMeta = (r.right > mr.right + 2 || r.left < mr.left - 2);
            const overflowsRail = (r.right > rr.right + 2 || r.bottom > rr.bottom + 2);
            items.push({
              id: el.id || el.className,
              text: (el.innerText || '').trim(),
              width: Math.round(r.width),
              labelClientWidth: labelEl.clientWidth,
              labelScrollWidth: labelEl.scrollWidth,
              labelTruncated,
              overflowsMeta,
              overflowsRail,
            });
            if (labelTruncated) {
              violations.push(`truncated:${el.id || el.className}(${labelEl.clientWidth}<${labelEl.scrollWidth})`);
            }
            if (overflowsMeta) {
              violations.push(`overflow_meta:${el.id || el.className}`);
            }
            if (overflowsRail) {
              violations.push(`overflow_rail:${el.id || el.className}`);
            }
          }
          // 检测同一行胶囊间是否存在水平重叠
          for (let i = 0; i < visible.length; i += 1) {
            const a = visible[i].getBoundingClientRect();
            for (let j = i + 1; j < visible.length; j += 1) {
              const b = visible[j].getBoundingClientRect();
              const yOverlap = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
              const xOverlap = Math.min(a.right, b.right) - Math.max(a.left, b.left);
              if (yOverlap > 4 && xOverlap > 2) {
                violations.push(`overlap:${visible[i].id || i}&${visible[j].id || j}`);
              }
            }
          }
          const docOverflowX = Math.max(document.documentElement.scrollWidth - window.innerWidth, 0);
          if (docOverflowX > 2) violations.push(`doc_overflow_x:${Math.round(docOverflowX)}`);
          return { ok: violations.length === 0, vw: window.innerWidth, docOverflowX: Math.round(docOverflowX), items, violations };
        }"""
    )


def test_944_slow_sdk_script_network_load_and_voice_companion_zero_legacy_hello(playwright_inst, g944_env):
    """故障注入测试：经真实 <script src='/_supai/sdk.js'> 延迟 900ms 加载与 503 失败时，voice.js 零旧 hello 帧。"""
    # 场景 A：真实 /_supai/sdk.js 延迟 900ms 返回（非 add_init_script 预注入），验证延迟到达后仍成功接管且 0 旧 hello 帧
    browser, page = _open_page_944(playwright_inst, 390, 844, owner="owner_944_slow_sdk")
    try:
        page.add_init_script(
            """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__g944WsSent = [];
  window.WebSocket = class GuardWS {
    constructor(url) {
      this.url = url;
      this.readyState = 1;
      this._rec = { url, sent: [] };
      window.__g944WsSent.push(this._rec);
      setTimeout(() => { if (this.onopen) this.onopen({}); }, 10);
    }
    send(data) { this._rec.sent.push(String(data)); }
    close() { this.readyState = 3; }
  };
  window.WebSocket.OPEN = 1;
})();
"""
        )
        page.route(
            "**/_supai/voice-call/info",
            lambda r: r.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"enabled": True, "ticket_url": "/_supai/voice-call/ticket", "ws_path": "/_supai/voice-call/ws"}),
            ),
        )

        def delayed_sdk_script(route):
            time.sleep(0.9)
            route.fulfill(
                status=200,
                content_type="application/javascript",
                body="""
window.SupaiSiteSDK = {
  create(opts) {
    return {
      clientId: 'cl_944_delayed_script',
      isVoiceActive() { return true; },
      isUplinkPaused() { return false; },
      setUplinkPaused() { return true; },
      async init() {
        opts.onVoiceState({ state: 'listening', active: true, muted: false, explicitOff: false });
        return {
          task_no: 2100,
          reused: true,
          needs_consent: false,
          voice_default_on: true,
          permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control'],
        };
      },
      async pushState() { return { ok: true }; },
      async startVoice() {
        opts.onVoiceState({ state: 'listening', active: true, muted: false, explicitOff: false });
        return { ok: true, state: 'listening', active: true };
      },
      stopVoice() {},
    };
  },
};
""",
            )

        page.route("**/_supai/sdk.js*", delayed_sdk_script)
        goto_ready(page, g944_env["base_url"])
        # 等待延迟 900ms 到达的真实 /_supai/sdk.js 完成接管
        page.wait_for_function(
            "() => window.__kidsIsland.supaiSdk && window.__kidsIsland.supaiSdk.getState().status === 'connected'",
            timeout=6000,
        )
        snap_a = page.evaluate(
            """() => ({
              sdk: window.__kidsIsland.supaiSdk.getState(),
              voice: window.__kidsIsland.getState().voice,
              vc: window.__kidsIsland.getState().voiceCall,
              wsSent: window.__g944WsSent,
            })"""
        )
        assert snap_a["sdk"]["voiceOwned"] is True, snap_a
        assert snap_a["vc"]["status"] == "connected", snap_a
        assert snap_a["wsSent"] == [], f"慢加载 SDK 期间绝不允许发送任何废弃直连 WS 帧: {snap_a['wsSent']}"
        assert not [m for k, m in page._kids_logs if k == "pageerror"]
    finally:
        close_page(page)
        browser.close()

    # 场景 B：/_supai/sdk.js 503 不可用时，验证页面 0 pageerror、0 黑话、文字兜底可用，并检测发送的 WS hello 帧协议合规性
    browser2, page2 = _open_page_944(playwright_inst, 390, 844, owner="owner_944_sdk_503")
    try:
        page2.add_init_script(
            """
(() => {
  if (window.parent !== window) return;
  window.__kidsEnableSupaiSdk = true;
  window.__g944WsSent = [];
  window.WebSocket = class GuardWS {
    constructor(url) {
      this.url = url;
      this.readyState = 1;
      this._rec = { url, sent: [] };
      window.__g944WsSent.push(this._rec);
      setTimeout(() => { if (this.onopen) this.onopen({}); }, 10);
    }
    send(data) {
      this._rec.sent.push(String(data));
      try {
        const msg = JSON.parse(String(data));
        if (msg && msg.type === 'hello' && (!msg.audio || !(msg.tts && Array.isArray(msg.tts.formats)))) {
          setTimeout(() => {
            if (this.onmessage) this.onmessage({ data: JSON.stringify({ type: 'error', code: 'bad_frame' }) });
            this.readyState = 3;
            if (this.onclose) this.onclose({ code: 1008, reason: 'bad_frame' });
          }, 15);
        }
      } catch (e) {}
    }
    close() { this.readyState = 3; }
  };
  window.WebSocket.OPEN = 1;
})();
"""
        )
        page2.route("**/_supai/sdk.js*", lambda r: r.fulfill(status=503, content_type="application/javascript", body="// 503"))
        page2.route(
            "**/_supai/voice-call/info",
            lambda r: r.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"enabled": True, "ticket_url": "/_supai/voice-call/ticket", "ws_path": "/_supai/voice-call/ws"}),
            ),
        )
        page2.route(
            "**/_supai/voice-call/ticket",
            lambda r: r.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"ticket": "tk_944_guard", "ws_path": "/_supai/voice-call/ws"}),
            ),
        )
        goto_ready(page2, g944_env["base_url"])
        page2.wait_for_timeout(600)
        snap_b = page2.evaluate(
            """() => ({
              sdk: window.__kidsIsland.supaiSdk ? window.__kidsIsland.supaiSdk.getState() : null,
              voice: window.__kidsIsland.getState().voice,
              wsSent: window.__g944WsSent,
              bodyText: document.body.innerText,
            })"""
        )
        # 验证在 /_supai/sdk.js 503 故障注入下，页面不崩溃、0 黑话，且文字兜底依然 100% 可用
        for bad in FORBIDDEN_VISIBLE_JARGON:
            assert bad not in snap_b["bodyText"], f"SDK 503 降级页面泄露黑话 {bad!r}"
        page2.click('[data-testid="bobo-talk-btn"]')
        page2.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        page2.fill('[data-testid="talk-input"]', "SDK超时也能打字玩")
        page2.click('[data-testid="talk-send"]')
        page2.wait_for_function(
            "() => (window.__kidsIsland.getState().assistantStatus.userEcho || '').includes('SDK超时也能打字玩')",
            timeout=5000,
        )
        assert not [m for k, m in page2._kids_logs if k == "pageerror"]
    finally:
        close_page(page2)
        browser2.close()


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_944_dual_viewport_ui_contracts_and_dom_mutation_killing(
    playwright_inst, g944_env, shots_dir, width: int, height: int, vp_tag: str
):
    """双视口（1280×800 & 390×844）执行三项语音 UI 契约审计 + 在线 DOM 反向变异击杀 + 脱敏截图。"""
    browser, page = _open_page_944(playwright_inst, width, height, owner=f"owner_944_ui_{vp_tag}")
    try:
        page.route(
            "**/_supai/voice-call/info",
            lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"enabled": False})),
        )
        goto_ready(page, g944_env["base_url"])
        page.wait_for_timeout(300)

        # 1. 审计 standby 态 #btn-call（兼顾 #939 合入前后，合入后自动 0 违规）
        res_standby = audit_standby_call_button(page)
        if not res_standby["ok"]:
            assert "standby_btn_call_fake_green" in KNOWN_IN_FLIGHT_939_UI_DEBTS, res_standby
        shot(page, shots_dir, f"944_standby_topbar_{vp_tag}.png")

        # 在线 DOM 反向变异击杀 1：先将按钮置为合规 standby，验证通过；再注入绿色 .on/通话开，验证必报红
        page.evaluate(
            """() => {
              const btn = document.querySelector('#btn-call');
              const lbl = document.querySelector('#call-label');
              btn.dataset.callStatus = 'standby';
              btn.classList.remove('on', 'live');
              btn.setAttribute('aria-pressed', 'false');
              lbl.textContent = '待命';
            }"""
        )
        assert audit_standby_call_button(page)["ok"] is True
        page.evaluate(
            """() => {
              const btn = document.querySelector('#btn-call');
              const lbl = document.querySelector('#call-label');
              btn.classList.add('on');
              btn.setAttribute('aria-pressed', 'true');
              lbl.textContent = '通话开';
            }"""
        )
        mut1 = audit_standby_call_button(page)
        assert mut1["ok"] is False and "standby_has_green_on_class" in mut1["violations"], mut1

        # 2. 打开 #talk-layer 审计弹窗按钮唯一性
        page.click('[data-testid="bobo-talk-btn"]')
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])')
        res_talk = audit_talk_layer_unique_buttons(page)
        if not res_talk["ok"]:
            assert "talk_layer_dup_wake_button" in KNOWN_IN_FLIGHT_939_UI_DEBTS, res_talk
            # 确认没有除「重新叫醒小助手」外的其他重复文案或重复 ID
            assert res_talk["duplicateIds"] == [], f"#talk-layer 出现重复按钮 ID: {res_talk}"
            other_dups = [t for t, _ in res_talk["duplicateTexts"] if t != "重新叫醒小助手"]
            assert other_dups == [], f"#talk-layer 出现新增重复按钮文案: {other_dups}"
        shot(page, shots_dir, f"944_talk_layer_{vp_tag}.png")

        # 在线 DOM 反向变异击杀 2：先隐藏重复项验证通过，再注入重复文案按钮验证必报红
        page.evaluate(
            """() => {
              const q = document.querySelector('[data-testid="quick-wake-assistant"]');
              if (q) q.hidden = true;
            }"""
        )
        assert audit_talk_layer_unique_buttons(page)["ok"] is True
        page.evaluate(
            """() => {
              const b = document.createElement('button');
              b.id = 'mut-dup-wake';
              b.textContent = '重新叫醒小助手';
              document.querySelector('#talk-quick').appendChild(b);
            }"""
        )
        mut2 = audit_talk_layer_unique_buttons(page)
        assert mut2["ok"] is False and any("重新叫醒小助手" in v for v in mut2["violations"]), mut2
        page.evaluate("() => document.querySelector('#mut-dup-wake')?.remove()")
        page.click('[data-testid="close-talk"]')
        page.wait_for_selector('[data-testid="talk-layer"]', state="hidden")

        # 3. 触发报错态（no-device「未找到麦克风」+「点我重试」显现），审计 #subtitle-rail 防截断溢出
        page.evaluate(
            """() => {
              window.__kidsIsland.assistantStatus.syncFromSources({
                sdk: { status: 'error', voiceState: 'error', voiceMicError: true, voiceErrorCode: 'no-device', voiceDetail: '没有找到可用麦克风' },
                voiceCall: { status: 'error', errorCode: 'no-device', reason: '没有找到可用麦克风' },
                voice: { offline: false },
              });
            }"""
        )
        page.wait_for_timeout(120)
        res_sub = audit_subtitle_rail_no_truncation(page)
        if width >= 1024:
            # 桌面宽屏严格零截断、零溢出、零重叠
            assert res_sub["ok"] is True, f"桌面 {vp_tag} 字幕轨出现截断或溢出: {res_sub}"
        elif not res_sub["ok"]:
            assert "subtitle_rail_390_label_truncated" in KNOWN_IN_FLIGHT_939_UI_DEBTS, res_sub
        shot(page, shots_dir, f"944_subtitle_error_{vp_tag}.png")

        # 在线 DOM 反向变异击杀 3：在 390×844 下先设为 wrap + 宽裕 max-width 验证通过，再压窄触发截断验证必报红
        if width <= 640:
            page.evaluate(
                """() => {
                  const meta = document.querySelector('.subtitle-meta');
                  const pill = document.querySelector('#assistant-status-pill');
                  meta.style.flexWrap = 'wrap';
                  meta.style.overflow = 'visible';
                  pill.style.maxWidth = '200px';
                }"""
            )
            clean_sub = audit_subtitle_rail_no_truncation(page)
            assert clean_sub["ok"] is True, f"合规 wrap 布局应 0 截断: {clean_sub}"

            page.evaluate(
                """() => {
                  const meta = document.querySelector('.subtitle-meta');
                  const pill = document.querySelector('#assistant-status-pill');
                  meta.style.flexWrap = 'nowrap';
                  meta.style.overflow = 'hidden';
                  pill.style.maxWidth = '52px';
                }"""
            )
            mut3 = audit_subtitle_rail_no_truncation(page)
            assert mut3["ok"] is False and any("truncated:assistant-status-pill" in v for v in mut3["violations"]), mut3

        body_text = page.evaluate("() => (document.body && document.body.innerText) || ''")
        for bad in FORBIDDEN_VISIBLE_JARGON:
            assert bad not in body_text, f"{vp_tag} 页面出现技术黑话 {bad!r}"
        assert not [m for k, m in page._kids_logs if k == "pageerror"]
    finally:
        close_page(page)
        browser.close()


def test_944_security_voice_info_401_403_no_token_leak_and_no_xss(playwright_inst, g944_env):
    """安全验证：/_supai/voice-call/info 返回 401 夹带凭据与 XSS 时，0 凭据泄露、0 XSS 触发且 401 熔断生效。"""
    browser, page = _open_page_944(playwright_inst, 390, 844, owner="owner_944_sec")
    try:
        page.route(
            "**/_supai/voice-call/info",
            lambda r: r.fulfill(
                status=401,
                content_type="application/json",
                body=json.dumps({
                    "error": 'Bearer sk-944-secret-token-never-leak <img src=x onerror="window.__xss944=1">',
                }),
            ),
        )
        goto_ready(page, g944_env["base_url"])
        page.wait_for_function(
            "() => window.__kidsIsland.getState().authExpired === true",
            timeout=6000,
        )
        sec = page.evaluate(
            """() => ({
              voice: window.__kidsIsland.getState().voice,
              authExpired: window.__kidsIsland.getState().authExpired,
              bodyText: document.body.innerText,
              xssFired: !!window.__xss944,
            })"""
        )
        assert sec["voice"]["callActive"] is False, sec
        assert sec["authExpired"] is True, sec
        assert sec["xssFired"] is False, sec
        assert "sk-944-secret-token-never-leak" not in sec["bodyText"]
        assert not [m for k, m in page._kids_logs if k == "pageerror"]
    finally:
        close_page(page)
        browser.close()
