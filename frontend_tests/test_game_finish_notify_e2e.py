"""目标 #713 Playwright 真实浏览器端到端与安全测试。

启动独立真实 uvicorn + SQLite + Chromium，验证：
1. 内置游戏通关后通过 #699 SupaiSiteSDK 主动推送唯一一条极简结构化通知（notifyAgent=true），
   游玩中途答错/单步交互不推送，同局重复触发 lesson.result 幂等防重；
2. AI 通过 stage_command (kind=html) 现场生成的「小熊森林数数」沙箱小游戏：
   - game_progress 仅限流静默更新前端状态，永不触发 notifyAgent=true；
   - game_finished（原生 postMessage 与 window.KidsGame.finish 两种方式）正确转发为唯一通知并更新前端/后端状态；
   - 全套安全拦截：主窗伪造来源、第三方 iframe 伪造来源、>4KB 超大 payload、非法协议/版本/nonce、
     同局重复提交、短窗换 run_id 高频刷屏、敏感 Token 脱敏。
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
from conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    close_page,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + Chromium E2E 测试",
)


SDK_CAPTURE_INIT_SCRIPT = """
window.__kidsEnableSupaiSdk = true;
window.__sdkPushes = [];
window.__sdkNotifyPushes = [];
window.__sdkCapture = { createdOpts: null };
window.SupaiSiteSDK = {
  create(opts) {
    window.__sdkCapture.createdOpts = opts;
    return {
      clientId: "cl_test713",
      async init() {
        if (opts.onVoiceState) {
          opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
        }
        return {
          task_no: 2107,
          reused: true,
          needs_consent: false,
          voice_default_on: true,
          voice_enabled_pref: true,
          permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
        };
      },
      async pushState(po) {
        const snap = typeof opts.getState === "function" ? opts.getState() : {};
        const rec = {
          notifyAgent: !!(po && po.notifyAgent),
          summary: String((po && po.summary) || ""),
          state: JSON.parse(JSON.stringify(snap)),
          stateBytes: new TextEncoder().encode(JSON.stringify(snap)).length,
          ts: Date.now(),
        };
        window.__sdkPushes.push(rec);
        if (rec.notifyAgent) window.__sdkNotifyPushes.push(rec);
        return { ok: true, seq: window.__sdkPushes.length };
      },
      async startVoice() { return { ok: true }; },
      stopVoice() {},
      async toggleVoice() { return true; },
      destroy() {},
    };
  },
};
"""


BEAR_COUNTING_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>小熊森林数数</title>
<style>
  *{box-sizing:border-box;user-select:none}
  html,body{margin:0;width:100%;height:100%;overflow:hidden;font-family:"KidsRound","PingFang SC",sans-serif;
    background:linear-gradient(180deg,#fff7df 0%,#d9f4d9 100%);color:#4a3423}
  .wrap{height:100dvh;display:flex;flex-direction:column;align-items:center;justify-content:space-between;padding:18px;gap:12px}
  .badge{padding:8px 22px;border-radius:999px;background:#fffdf6;border:3px solid #ffd36e;box-shadow:0 4px 0 #d9a74b;font-size:24px;font-weight:700}
  .forest{flex:1;width:100%;max-width:780px;display:flex;align-items:center;justify-content:center;gap:28px;
    background:rgba(255,255,255,.76);border-radius:28px;box-shadow:0 6px 0 #c9ddb8}
  .bear{width:120px;height:124px;border:0;border-radius:26px;background:#fff4dc;box-shadow:0 6px 0 #d9a74b;
    cursor:pointer;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;transition:transform .15s}
  .bear svg{width:72px;height:72px;display:block}
  .bear.lit{background:#ffe598;transform:translateY(-6px) scale(1.06);box-shadow:0 0 0 5px #ff9f45,0 6px 0 #d97734}
  .bear span{font-size:16px;color:#7a4a24;font-weight:700}
  .status{font-size:20px;background:#fff9e4;padding:8px 20px;border-radius:999px;box-shadow:0 3px 0 #e0be7d}
  .choices{display:flex;gap:18px}
  .choice{min-width:92px;min-height:70px;border:0;border-radius:24px;font-size:36px;font-weight:700;color:#fff;
    background:linear-gradient(180deg,#ffbe5c,#ef7f3a);box-shadow:0 6px 0 #c45c1b;cursor:pointer}
  .choice.ok{background:linear-gradient(180deg,#9fe58a,#54c26b);box-shadow:0 6px 0 #2f8742}
</style>
</head>
<body>
<div class="wrap" data-testid="bear-game">
  <div class="badge" data-testid="bear-title">小熊森林数数（AI 现场小游戏）</div>
  <div class="forest">
    <button type="button" class="bear" data-testid="bear-1"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="28" cy="28" r="14" fill="#c68642" stroke="#8a5624" stroke-width="4"/><circle cx="72" cy="28" r="14" fill="#c68642" stroke="#8a5624" stroke-width="4"/><circle cx="50" cy="54" r="32" fill="#d89b56" stroke="#8a5624" stroke-width="4"/><ellipse cx="50" cy="64" rx="16" ry="12" fill="#fff0d1"/><circle cx="38" cy="48" r="4.5" fill="#3a2616"/><circle cx="62" cy="48" r="4.5" fill="#3a2616"/><ellipse cx="50" cy="59" rx="5.5" ry="4" fill="#4a2e18"/></svg><span>小熊 1</span></button>
    <button type="button" class="bear" data-testid="bear-2"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="28" cy="28" r="14" fill="#c68642" stroke="#8a5624" stroke-width="4"/><circle cx="72" cy="28" r="14" fill="#c68642" stroke="#8a5624" stroke-width="4"/><circle cx="50" cy="54" r="32" fill="#d89b56" stroke="#8a5624" stroke-width="4"/><ellipse cx="50" cy="64" rx="16" ry="12" fill="#fff0d1"/><circle cx="38" cy="48" r="4.5" fill="#3a2616"/><circle cx="62" cy="48" r="4.5" fill="#3a2616"/><ellipse cx="50" cy="59" rx="5.5" ry="4" fill="#4a2e18"/></svg><span>小熊 2</span></button>
    <button type="button" class="bear" data-testid="bear-3"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="28" cy="28" r="14" fill="#c68642" stroke="#8a5624" stroke-width="4"/><circle cx="72" cy="28" r="14" fill="#c68642" stroke="#8a5624" stroke-width="4"/><circle cx="50" cy="54" r="32" fill="#d89b56" stroke="#8a5624" stroke-width="4"/><ellipse cx="50" cy="64" rx="16" ry="12" fill="#fff0d1"/><circle cx="38" cy="48" r="4.5" fill="#3a2616"/><circle cx="62" cy="48" r="4.5" fill="#3a2616"/><ellipse cx="50" cy="59" rx="5.5" ry="4" fill="#4a2e18"/></svg><span>小熊 3</span></button>
  </div>
  <div class="status" id="status" data-testid="bear-status">点一点森林里的小熊数一数，有几只小熊？</div>
  <div class="choices">
    <button type="button" class="choice" data-testid="bear-choice-2">2</button>
    <button type="button" class="choice" data-testid="bear-choice-3">3</button>
    <button type="button" class="choice" data-testid="bear-choice-4">4</button>
  </div>
</div>
<script>
(function () {
  var counted = 0;
  var statusEl = document.getElementById("status");
  [1, 2, 3].forEach(function (idx) {
    var b = document.querySelector('[data-testid="bear-' + idx + '"]');
    b.addEventListener("click", function () {
      if (!b.classList.contains("lit")) {
        b.classList.add("lit");
        counted += 1;
        statusEl.textContent = "已经数到 " + counted + " 只小熊啦！";
        window.parent.postMessage({
          type: "kids-island:game_progress",
          protocol: "kids-island-game",
          version: 1,
          data: { game_name: "小熊森林数数", step: counted, total_steps: 3, correct_count: counted }
        }, "*");
      }
    });
  });
  document.querySelector('[data-testid="bear-choice-3"]').addEventListener("click", function (ev) {
    ev.currentTarget.classList.add("ok");
    statusEl.textContent = "答对啦！森林里一共有 3 只小熊，已通知波波！";
    window.parent.postMessage({
      type: "kids-island:game_finished",
      protocol: "kids-island-game",
      version: 1,
      data: {
        game_name: "小熊森林数数",
        run_id: "bear-1",
        cleared: true,
        reason: "cleared",
        score: 100,
        stars: 3,
        correct_count: 3,
        total_count: 3,
        wrong_count: 0,
        duration_sec: 12,
        note: "Bearer leakedToken123456 太棒啦"
      }
    }, "*");
  });
})();
</script>
</body>
</html>"""


HONEY_GAME_HTML = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>小熊摘蜂蜜</title></head>
<body style="margin:0;display:flex;align-items:center;justify-content:center;height:100dvh;background:#fff6d9;font-family:sans-serif">
  <button id="finish-honey" data-testid="finish-honey" style="padding:20px 36px;font-size:28px;border-radius:20px;border:0;background:#ff9f45;color:#fff">完成摘蜂蜜</button>
  <script>
    document.getElementById("finish-honey").addEventListener("click", function () {
      window.KidsGame.finish({
        game_name: "小熊摘蜂蜜",
        cleared: true,
        score: 95,
        stars: 3,
        correct_count: 4,
        total_count: 4,
        duration_sec: 15
      });
    });
  </script>
</body>
</html>"""


@pytest.fixture(scope="module")
def notify_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-713-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="713-e2e-parent-secret",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        tonglu_api_base="",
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
    assert uv.started, "713 uvicorn 未能在 6 秒内启动"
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
        page.wait_for_timeout(120)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:120]} last={last}")


def test_builtin_game_finish_notifies_assistant_once_and_dedupes(notify_server, browser, shots_dir):
    """内置游戏通关触发唯一一次助手通知（中途答错不推送），同局重复提交幂等拦截。"""
    page = open_page(browser, notify_server, 1024, 768, "kid-713-builtin")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
        goto_ready(page, notify_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)

        # 1. 打开内置正式游戏 w01-math-count（count_bond，3 轮点数：2 / 4 / 5）
        open_lesson(page, "w01-math-count", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="choice-2"]')
        # 目标 #917：语音在线切关会静默字幕并推送【切换关卡】建议话术（可沉默），但游戏结束通知严格为 0
        # negative-window: 确认切关后 200ms 内不会误发【游戏结束】通知
        page.wait_for_timeout(200)
        assert page.evaluate("window.__sdkNotifyPushes.filter(p => p.summary.includes('【游戏结束】')).length") == 0

        # 游玩中途点错一次：严禁主动通知助手（克制推送原则，通知总数不得增加）
        pushes_before_wrong = page.evaluate("window.__sdkNotifyPushes.length")
        frame.locator('[data-testid="choice-1"]').click()
        # negative-window: 确认答错后 350ms 内不会主动外发通知
        page.wait_for_timeout(350)
        assert page.evaluate("window.__sdkNotifyPushes.length") == pushes_before_wrong

        # 依次点正确答案 2 / 4 / 5 通关 -> 应当立刻向常驻助手推送唯一一条【游戏结束】结构化通知
        frame.locator('[data-testid="choice-2"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame.locator('[data-testid="choice-4"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame.locator('[data-testid="choice-5"]').click()
        wait_eval(page, "window.__sdkNotifyPushes.filter(p => p.summary.includes('【游戏结束】')).length === 1", 8000)
        page.wait_for_selector("#reward-pop.show", timeout=6000)
        shot(page, shots_dir, "gf-01-builtin-finish-notified.png")

        pushes = page.evaluate("window.__sdkNotifyPushes.filter(p => p.summary.includes('【游戏结束】'))")
        assert len(pushes) == 1
        p0 = pushes[0]
        assert p0["notifyAgent"] is True
        assert p0["stateBytes"] <= 380  # 目标 #917 极简 SDK Push 预算（零截断）
        assert "【游戏结束】" in p0["summary"]
        assert "内置小游戏" in p0["summary"]
        assert "已通关" in p0["summary"]
        assert "得分" in p0["summary"] and "颗星" in p0["summary"]
        assert p0["state"]["lesson_id"] == "w01-math-count"
        assert "last_game_finish" not in p0["state"]  # 低频战绩对象不再塞入每句 SDK Push，改由 Pull API 拉取
        gf_after = get_state(page)["gameFinish"]["lastFinish"]
        assert gf_after["source_type"] == "builtin"
        assert gf_after["lesson_id"] == "w01-math-count"
        assert gf_after["cleared"] is True
        assert gf_after["stars"] >= 1

        # 同一局在沙箱内故意连发 2 次重复 lesson.result -> 必须幂等防重
        frame.evaluate(
            """() => {
              window.StageBridge.emit("lesson.result", { score: 82, attempts: 2, wrong_count: 1, duration_sec: 5 });
              window.StageBridge.emit("lesson.result", { score: 82, attempts: 2, wrong_count: 1, duration_sec: 5 });
            }"""
        )
        # negative-window: 确认重复 lesson.result 在 400ms 窗口内被幂等拦截，不再新增通知
        page.wait_for_timeout(400)
        assert page.evaluate("window.__sdkNotifyPushes.filter(p => p.summary.includes('【游戏结束】')).length") == 1
        gf_state = get_state(page)["gameFinish"]
        assert gf_state["notifiedCount"] == 1
        assert gf_state["sdkDeliveredCount"] == 1
        assert gf_state["dedupedCount"] >= 2

        # 2. 切到第二款内置游戏（w02-math-count）验证另一出口同样触发通知
        open_lesson(page, "w02-math-count", '[data-testid="stage-iframe"]')
        star_frame = active_frame(page, '[data-testid="count-bond"][data-round="0"]')
        star_frame.evaluate("() => window.StageBridge.emit('lesson.result', { score: 100, attempts: 3, wrong_count: 0, duration_sec: 12 })")
        wait_eval(page, "window.__sdkNotifyPushes.filter(p => p.summary.includes('【游戏结束】')).length === 2", 6000)
        p1 = page.evaluate("window.__sdkNotifyPushes.filter(p => p.summary.includes('【游戏结束】'))[1]")
        assert "内置小游戏" in p1["summary"]
        assert p1["state"]["lesson_id"] == "w02-math-count"
        assert get_state(page)["gameFinish"]["lastFinish"]["lesson_id"] == "w02-math-count"

        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_html_sandbox_postmessage_protocol_and_security_guards(notify_server, browser, shots_dir):
    """AI 现场 HTML 小游戏标准 postMessage 协议、克制进度推送与全量安全拦截实测。"""
    page = open_page(browser, notify_server, 1024, 768, "kid-713-html")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        page.add_init_script(SDK_CAPTURE_INIT_SCRIPT)
        goto_ready(page, notify_server["base_url"])
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'", 6000)
        pid = get_state(page)["profileId"]

        # 1. 通过真实 stage_command（/api/agent/command）下发 stage_kind=html 小熊森林数数小游戏
        cmd_resp = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "command": {
                    "op": "stage.show",
                    "kind": "html",
                    "caption": "小熊森林数数",
                    "html": BEAR_COUNTING_HTML,
                },
            },
        )
        assert cmd_resp["status"] == 200, cmd_resp
        bear_frame = active_frame(page, '[data-testid="bear-game"]', timeout_ms=8000)
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"

        # 2. 连续点击 3 只小熊（触发 3 次 game_progress）：
        #    只允许静默限流写入本地快照，绝不触发 notifyAgent=true！
        bear_frame.evaluate(
            """() => {
              document.querySelector('[data-testid="bear-1"]').click();
              document.querySelector('[data-testid="bear-2"]').click();
              document.querySelector('[data-testid="bear-3"]').click();
            }"""
        )
        # negative-window: 确认 3 次 game_progress 在 350ms 窗口内绝不触发 notifyAgent=true
        page.wait_for_timeout(350)
        assert page.evaluate("window.__sdkNotifyPushes.length") == 0
        gf_mid = get_state(page)["gameFinish"]
        assert gf_mid["progressCount"] == 1  # 同毫秒连发 3 次，后 2 次被 1000ms 静默节流
        assert gf_mid["throttledCount"] >= 2
        assert gf_mid["currentProgress"]["game_name"] == "小熊森林数数"

        # 3. 点选正确答案 3 通关 -> 触发唯一一条 game_finished 通知 + 敏感词脱敏 + 后端状态同步
        bear_frame.locator('[data-testid="bear-choice-3"]').click()
        wait_eval(page, "window.__sdkNotifyPushes.length === 1", 6000)
        shot(page, shots_dir, "gf-02-html-bear-game-notified.png")

        p0 = page.evaluate("window.__sdkNotifyPushes[0]")
        assert p0["notifyAgent"] is True
        assert p0["stateBytes"] <= 380  # 目标 #917 极简 SDK Push 预算（零截断）
        assert "小熊森林数数" in p0["summary"]
        assert "AI现场小游戏" in p0["summary"]
        assert "已通关" in p0["summary"]
        assert "得分100分" in p0["summary"]
        assert "获3颗星" in p0["summary"]
        assert "答对3/3题" in p0["summary"]
        assert "耗时12秒" in p0["summary"]
        assert "leakedToken123456" not in p0["summary"]
        assert "[已脱敏]" in p0["summary"]
        assert "last_game_finish" not in p0["state"]  # 完整战绩已下沉至后端 Pull API /api/agent/state
        fin0 = get_state(page)["gameFinish"]["lastFinish"]
        assert fin0["source_type"] == "html_sandbox"
        assert fin0["game_name"] == "小熊森林数数"
        assert fin0["run_id"] == "bear-1"
        assert fin0["correct_count"] == 3 and fin0["total_count"] == 3

        # 确定性轮询等待防抖静默同步落库后端 /api/agent/state（替代脆弱固定 450ms 等待）
        deadline_sync = time.time() + 6.0
        ag_st = None
        while time.time() < deadline_sync:
            ag_st = api_fetch(page, "GET", f"/api/agent/state?profile_id={pid}")
            if (
                ag_st["status"] == 200
                and ((ag_st["data"].get("frontend_snapshot") or {}).get("last_game_finish") or {}).get("game_name") == "小熊森林数数"
            ):
                break
            page.wait_for_timeout(100)
        assert ag_st is not None and ag_st["status"] == 200
        assert ag_st["data"]["frontend_snapshot"]["last_game_finish"]["game_name"] == "小熊森林数数"

        # 4. 安全边界负向验证（全部必须被拦截，notifyAgent 推送次数保持严格为 1）
        # (a) 主窗口伪造 postMessage（event.source === window）
        page.evaluate(
            """() => {
              window.postMessage({
                type: "kids-island:game_finished",
                protocol: "kids-island-game",
                version: 1,
                data: { game_name: "伪造主窗", run_id: "forged-top", score: 100 }
              }, "*");
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.lastRejectReason === 'source_mismatch'", 3000)

        # (b) 第三方/非活跃 iframe 伪造 postMessage
        page.evaluate(
            """() => {
              const evil = document.createElement("iframe");
              evil.style.display = "none";
              evil.setAttribute("sandbox", "allow-scripts");
              evil.srcdoc = `<script>window.parent.postMessage({type:"kids-island:game_finished",protocol:"kids-island-game",version:1,data:{game_name:"伪造第三方iframe",run_id:"forged-iframe"}},"*");<\\/script>`;
              document.body.appendChild(evil);
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.rejectedCount >= 2", 4000)

        # (c) 超大 payload（>4096 字节）
        bear_frame.evaluate(
            """() => {
              window.parent.postMessage({
                type: "kids-island:game_finished",
                protocol: "kids-island-game",
                version: 1,
                data: { game_name: "超大包攻击", run_id: "huge-1", note: "A".repeat(5000) }
              }, "*");
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.lastRejectReason === 'payload_too_large'", 3000)

        # (d) 非法 protocol / 非法 version / 错误 nonce
        bear_frame.evaluate(
            """() => {
              window.parent.postMessage({ type: "kids-island:game_finished", protocol: "evil", version: 1, data: { run_id: "bad-proto" } }, "*");
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.lastRejectReason === 'invalid_protocol'", 3000)

        bear_frame.evaluate(
            """() => {
              window.parent.postMessage({ type: "kids-island:game_finished", protocol: "kids-island-game", version: 99, data: { run_id: "bad-ver" } }, "*");
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.lastRejectReason === 'invalid_version'", 3000)

        bear_frame.evaluate(
            """() => {
              window.parent.postMessage({ type: "kids-island:game_finished", protocol: "kids-island-game", version: 1, nonce: "wrong-nonce", data: { run_id: "bad-nonce" } }, "*");
            }"""
        )
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.lastRejectReason === 'invalid_nonce'", 3000)

        # (e) 同局重复提交相同 run_id=bear-1 -> 幂等去重
        dedup_before = get_state(page)["gameFinish"]["dedupedCount"]
        bear_frame.evaluate(
            """() => {
              window.parent.postMessage({
                type: "kids-island:game_finished",
                protocol: "kids-island-game",
                version: 1,
                data: { game_name: "小熊森林数数", run_id: "bear-1", cleared: true, score: 100 }
              }, "*");
            }"""
        )
        wait_eval(page, f"window.__kidsIsland.getState().gameFinish.dedupedCount >= {dedup_before + 1}", 3000)

        # (f) 短时间换不同 run_id 高频刷屏 -> 限流拦截（确定性等待异步 game-sessions/finish 回包到达 notifyFinish）
        throttled_before = get_state(page)["gameFinish"]["throttledCount"]
        bear_frame.evaluate(
            """() => {
              for (var i = 1; i <= 3; i++) {
                window.parent.postMessage({
                  type: "kids-island:game_finished",
                  protocol: "kids-island-game",
                  version: 1,
                  data: { game_name: "刷屏测试", run_id: "spam-" + i, cleared: true }
                }, "*");
              }
            }"""
        )
        # 无论是否已过 1200ms 冷却，连续 3 条里至少后 2 条必然被 rate_limited 拦截
        wait_eval(page, f"window.__kidsIsland.getState().gameFinish.throttledCount >= {throttled_before + 2}", 6000)
        wait_eval(page, "window.__kidsIsland.getState().gameFinish.lastRejectReason === 'rate_limited'", 3000)
        gf_after_spam = get_state(page)["gameFinish"]
        assert gf_after_spam["throttledCount"] >= throttled_before + 2
        assert gf_after_spam["lastRejectReason"] == "rate_limited"
        # 验证刷屏至多不会超过允许的 1 条（若测试耗时恰好超过 1200ms 则允许第 1 条新 run_id，后 2 条全拦）
        notify_count_pre_honey = page.evaluate("window.__sdkNotifyPushes.length")
        assert notify_count_pre_honey in (1, 2)

        # 5. 验证宿主注入的 window.KidsGame.finish() 零门槛助手接口及自身防重
        cmd_resp2 = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "command": {
                    "op": "stage.show",
                    "kind": "html",
                    "caption": "小熊摘蜂蜜",
                    "html": HONEY_GAME_HTML,
                },
            },
        )
        assert cmd_resp2["status"] == 200
        honey_frame = active_frame(page, '[data-testid="finish-honey"]', timeout_ms=8000)
        # 连点两次完成按钮，验证沙箱端 + 宿主端双重幂等防重
        honey_frame.locator('[data-testid="finish-honey"]').click()
        honey_frame.locator('[data-testid="finish-honey"]').click()
        wait_eval(page, f"window.__sdkNotifyPushes.length === {notify_count_pre_honey + 1}", 6000)
        # negative-window: 确认连点两次完成按钮后 300ms 内不会产生第 2 条重复推送
        page.wait_for_timeout(300)
        assert page.evaluate("window.__sdkNotifyPushes.length") == notify_count_pre_honey + 1
        last_push = page.evaluate("window.__sdkNotifyPushes[window.__sdkNotifyPushes.length - 1]")
        assert "小熊摘蜂蜜" in last_push["summary"]
        assert "得分95分" in last_push["summary"]
        assert "答对4/4题" in last_push["summary"]

        assert not page_errors, page_errors
    finally:
        close_page(page)
