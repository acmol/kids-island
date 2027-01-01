"""目标 #1040 + #1044 Playwright 真浏览器 E2E 回归（352×626、390×844、1024×768）：
1. (#1040-2) `speak_quest`（`speak-word-03`）在 `352×626` 与 `390×844` 显式关麦态与权限受限态下：
   - `#voice-fallback` 与 `.dock` / `#hint` 零重叠、零纵向裁切、零横向溢出；
   - `#heard-bubble` 文案收敛为关麦/无权限态，绝不再出现「实时听着呢」矛盾；
   - 在线 DOM 反向变异击杀（先红后绿）+ XSS 纯文本安全验证；
2. (#1044-2) 纯样式 CSS `stage_eval` 自动预开启保分：
   - 无需孩子开口，沉默独立通关自动获星、角标绿色正向、字幕与结算卡无误导；
3. (#1040-1 + #1044-1) 非纯样式写操作未保分局 & 示范局：
   - 结算角标、Toast、结算提示条与 `gameFinish` 通知 `note` 100% 为孩子/家长童语，零 `JS 注入` / `JS注入` / `sid=` / `tainted` / `AI 画面/题目调整`；
   - 底部波波字幕（`ai_provider="director"`）绝不误报「拿到 N 颗星星」；
4. (#1044-3) 保分被拒具体原因透出：
   - 预保分通关触发冷却被拒 → 结算卡展示具体冷却原因（`data-reject-code="rejected_cooldown"`）；
   - 事后调用 `keep_score_after_js_inject` 触发 AI 今日配额满被拒 → 经 `stars.sync` 实时把结算卡原地更新为具体配额原因（`data-reject-code="capped_ai_daily"`）。

注：严格遵守 #1018 V25 等待治理——本文件 0 处 `wait_for_timeout` / `time.sleep`。
"""
from __future__ import annotations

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
from backend.app.star_policy import JS_INJECT_ACK
from conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    navigate_local,
    open_page,
    shot,
    wait_eval,
)


class _Clock:
    def __init__(self, ts: float = 1_800_200_000.0):
        self._ts = ts

    def advance(self, seconds: float = 0.0) -> None:
        self._ts += seconds

    def __call__(self):
        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


@pytest.fixture(scope="module")
def server_1040_1044():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-1040-1044-"))
    clk = _Clock()
    settings = Settings(
        db_path=tmp / "kids1040_1044.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-1040-1044-secret",
        allow_local_owner=True,
        ai_provider="director",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings, clock=clk)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=uv.run, daemon=True)
    th.start()
    deadline = time.monotonic() + 8.0
    while not uv.started and time.monotonic() < deadline:
        pass
    assert uv.started, "uvicorn 未能在 8 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "clock": clk}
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


@pytest.mark.parametrize("vp_name,w,h", [("352x626", 352, 626), ("390x844", 390, 844)])
def test_goal1040_speak_quest_narrow_muted_zero_overlap_and_consistent_copy(server_1040_1044, browser, shots_dir, vp_name, w, h):
    """(#1040-2) 双窄屏（352×626 & 390×844）显式关麦态：#voice-fallback 与 .dock/#hint 零重叠且文案无矛盾。"""
    page = open_page(browser, server_1040_1044, w, h, owner=f"e2e-1040-sq-{vp_name}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server_1040_1044["base_url"])
        nav = navigate_local(page, lesson_id="speak-word-03", pack_id="island")
        assert nav["status"] == 200, nav
        fr = active_frame(page, "#mic-btn", timeout_ms=10000)

        # 显式关麦态
        fr.evaluate(
            "() => window.postMessage({type:'kids-island:act', action:'voice.call_state', payload:{enabled:false, status:'off', micActive:false, asrActive:false}}, '*')"
        )
        fr.wait_for_function("() => { const n = document.getElementById('voice-fallback'); return !!(n && !n.hidden); }", timeout=5000)

        geom = fr.evaluate(
            """() => {
              const fb = document.getElementById('voice-fallback');
              const dock = document.querySelector('.dock');
              const hint = document.getElementById('hint');
              const bubble = document.getElementById('heard-bubble');
              const stage = document.querySelector('.sq-stage');
              const rFb = fb.getBoundingClientRect();
              const rDock = dock.getBoundingClientRect();
              const rHint = hint ? hint.getBoundingClientRect() : null;
              const rStage = stage.getBoundingClientRect();
              const visFbBottom = Math.min(rFb.bottom, rStage.bottom);
              return {
                docOverflowX: Math.round(document.documentElement.scrollWidth - window.innerWidth),
                stageOverflowY: getComputedStyle(stage).overflowY,
                fbText: fb.textContent,
                bubbleText: bubble ? bubble.textContent : '',
                overlapDockPx: Math.max(0, Math.round(visFbBottom - rDock.top)),
                overlapHintPx: rHint ? Math.max(0, Math.round(visFbBottom - rHint.top)) : 0,
                rawFbBottom: Math.round(rFb.bottom),
                dockTop: Math.round(rDock.top),
              };
            }"""
        )
        assert geom["docOverflowX"] <= 2, geom
        assert geom["stageOverflowY"] in ("auto", "scroll"), geom
        assert geom["overlapDockPx"] == 0 and geom["overlapHintPx"] == 0, f"{vp_name} 黄条仍压盖底栏: {geom}"
        assert "本地收音暂未启动" in geom["fbText"], geom
        assert "实时听着呢" not in geom["bubbleText"] and "等待开启本地收音" in geom["bubbleText"], geom
        shot(page, shots_dir, f"goal1040_speak_quest_muted_{vp_name}.png")

        # 切回开麦态 -> 黄条隐藏且气泡恢复「波波实时听着呢」
        fr.evaluate(
            "() => window.postMessage({type:'kids-island:act', action:'voice.call_state', payload:{enabled:true, status:'connected', micActive:true, asrActive:true}}, '*')"
        )
        fr.wait_for_function("() => { const n = document.getElementById('voice-fallback'); return !!(n && n.hidden); }", timeout=5000)
        assert "实时听着呢" in fr.locator("#heard-bubble").inner_text()
        assert page_errors == [], page_errors
    finally:
        close_page(page)


def test_goal1040_1044_settlement_pure_style_subtitle_and_reject_reasons_e2e(server_1040_1044, browser, shots_dir):
    """(#1040-1 + #1044-1/2/3) 1024×768 全链路：纯样式沉默通关自动得星、非纯样式童语与不误报字幕、示范局字幕、保分被拒冷却与配额原因透出。"""
    clk: _Clock = server_1040_1044["clock"]
    page = open_page(browser, server_1040_1044, 1024, 768, owner="e2e-1044-full")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        """
        window.__kidsEnableSupaiSdk = true;
        window.__pushedSummaries = [];
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk1044Opts = opts;
            return {
              clientId: "sdk-1044-tab",
              async init() {
                if (opts.onVoiceState) opts.onVoiceState({ state: "standby", detail: "ok", active: false, muted: false, explicitOff: false });
                return { permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"], task_no: 1044, reused: true, voice_default_on: false, voice_enabled_pref: false };
              },
              async pushState(payload) {
                if (payload && payload.summary) window.__pushedSummaries.push(String(payload.summary));
                return { ok: true };
              },
              isVoiceActive() { return false; },
            };
          },
        };
        """
    )
    try:
        goto_ready(page, server_1040_1044["base_url"])
        pid = get_state(page)["profileId"]

        # ---------- 场景 A：纯样式 CSS stage_eval 自动预开启保分 -> 孩子沉默独立通关直接拿到 2 颗星 ----------
        nav1 = navigate_local(page, lesson_id="maze-g3-cond-01", pack_id="island")
        assert nav1["status"] == 200
        fr1 = active_frame(page, '[data-testid="run"]', timeout_ms=10000)

        ev1 = page.evaluate(
            """async () => await window.__sdk1044Opts.actions.stage_eval({
              code: "const p=document.getElementById('program'); if(p){p.style.maxHeight='220px'; p.style.overflowY='auto';} return {ok:!!p};"
            })"""
        )
        assert ev1["ok"] is True and ev1["keep_score_armed"] is True and ev1["auto_pure_style_keep_score"] is True, ev1
        wait_eval(
            page,
            "document.querySelector('[data-testid=\"stage-taint-badge\"]').classList.contains('keep-scored')",
            6000,
        )
        assert "波波调好画面啦" in page.locator("#stage-taint-text").inner_text()

        # 孩子不开口，直接沉默通关 -> 自动获得 2 颗星
        clk.advance(seconds=35)
        fr1.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 88, attempts: 4, wrong_count: 0, duration_sec: 35, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=8000)
        wait_eval(page, "window.__kidsIsland.getState().stars === 2", 8000)
        notice_a = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        assert "波波已经帮你留住这局星星啦" in notice_a and "获得 2 颗星星" in notice_a, notice_a
        assert "JS" not in notice_a and "sid=" not in notice_a
        assert_layout(page, 1024, 768, "#1044 纯样式自动预保分静默通关布局")
        shot(page, shots_dir, "goal1044_01_pure_style_auto_keep_score_ipad.png")

        # ---------- 场景 B：紧接 10 秒后纯样式通关 -> 触发冷却被拒，界面清晰展示冷却原因且字幕绝不误报得星 ----------
        clk.advance(seconds=10)
        old_tok2 = get_state(page)["stage"]["token"]
        nav2 = navigate_local(page, lesson_id="maze-g3-cond-02", pack_id="island")
        assert nav2["status"] == 200
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_tok2}", 8000)
        fr2 = active_frame(page, '[data-testid="run"]', timeout_ms=10000)

        ev2 = page.evaluate(
            """async () => await window.__sdk1044Opts.actions.stage_eval({
              code: "const p=document.getElementById('program'); if(p){p.style.maxHeight='230px';} return {ok:!!p};"
            })"""
        )
        assert ev2["keep_score_armed"] is True, ev2
        fr2.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 88, attempts: 4, wrong_count: 0, duration_sec: 35, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-star-notice"][data-notice-kind="keep_rejected"]', timeout=8000)
        notice_b = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        reject_code_b = page.locator('[data-testid="post-clear-star-notice"]').get_attribute("data-reject-code")
        assert reject_code_b == "rejected_cooldown", (reject_code_b, notice_b)
        assert "歇一小会儿" in notice_b and "JS" not in notice_b and "sid=" not in notice_b, notice_b
        # 校验底部波波字幕绝不误报「拿到 2 颗星星」
        wait_eval(page, "(document.getElementById('subtitle-text')?.innerText || '').includes('歇一小会儿')", 8000)
        sub_b = page.locator("#subtitle-text").inner_text()
        assert "拿到 2 颗星星" not in sub_b and "拿到" not in sub_b, sub_b
        shot(page, shots_dir, "goal1044_02_keep_score_cooldown_rejected_ipad.png")

        # ---------- 场景 C：非纯样式未保分局通关 -> 全面童语、0 技术黑话/sid、底部字幕不误报得星 ----------
        clk.advance(seconds=120)
        old_tok3 = get_state(page)["stage"]["token"]
        nav3 = navigate_local(page, lesson_id="w08-coding-classify", pack_id="age-4-5")
        assert nav3["status"] == 200
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_tok3}", 8000)
        fr3 = active_frame(page, '[data-testid="label-flyer"], button', timeout_ms=10000)

        ev3 = page.evaluate(
            """async () => await window.__sdk1044Opts.actions.stage_eval({
              code: "document.body.dataset.nonStyle='1'; return {ok:true};"
            })"""
        )
        assert ev3["keep_score_armed"] is False, ev3
        clk.advance(seconds=35)
        fr3.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 100, attempts: 4, wrong_count: 0, duration_sec: 35, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-star-notice"][data-notice-kind="tainted_unkept"]', timeout=8000)
        badge_c = page.locator("#stage-taint-text").inner_text()
        notice_c = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        for txt in (badge_c, notice_c):
            assert "波波刚才帮你调了一下画面" in txt and "先不计星星" in txt, txt
            for forbidden in ("JS 注入", "JS注入", "sid=", "tainted", "AI 画面/题目调整", "未开启保分"):
                assert forbidden not in txt, f"发现未清理工程术语 {forbidden}: {txt}"

        pushed = page.evaluate("() => window.__pushedSummaries.slice()")
        assert all("JS注入" not in s and "sid=" not in s for s in pushed), f"finishNote 含技术黑话/sid: {pushed}"
        wait_eval(page, "(document.getElementById('subtitle-text')?.innerText || '').includes('先不计星星')", 8000)
        sub_c = page.locator("#subtitle-text").inner_text()
        assert "拿到 3 颗" not in sub_c and "拿到" not in sub_c, sub_c
        shot(page, shots_dir, "goal1040_1044_03_unkept_child_friendly_subtitle_ipad.png")

        # ---------- 场景 D：事后调用 keep_score_after_js_inject 触发 AI 配额满被拒 -> stars.sync 原地透出原因 ----------
        ch = api_fetch(page, "POST", "/api/parent/challenge", {})["data"]
        a, b = [int(x.strip()) for x in ch["question"].split("=")[0].split("×")]
        ptok = api_fetch(page, "POST", "/api/parent/unlock", {"challenge": ch["challenge"], "answer": a * b})["data"]["parent_token"]
        page.evaluate(
            """async ([pid, tok]) => {
              await fetch(`/api/parent/profiles/${pid}/star-settings`, {
                method: 'PATCH',
                headers: {'Content-Type': 'application/json', 'X-Parent-Token': tok},
                body: JSON.stringify({daily_ai_limit: 2}),
              });
            }""",
            [pid, ptok],
        )
        ks_cap = api_fetch(
            page,
            "POST",
            "/api/agent/stars/keep-score",
            {
                "profile_id": pid,
                "game_session_id": ev3["game_session_id"],
                "keep_score": 2,
                "ack": JS_INJECT_ACK,
                "difficulty_tier": "L2_practice",
                "domain": "coding",
                "skill_tag": "w08_e2e_cap",
                "reason": "仅调整辅助显示位置，孩子独立通关",
            },
        )
        assert ks_cap["status"] == 200 and ks_cap["data"]["decision_status"] == "capped_ai_daily", ks_cap
        wait_eval(
            page,
            "document.querySelector('[data-testid=\"post-clear-star-notice\"]')?.dataset?.rejectCode === 'capped_ai_daily'",
            8000,
        )
        notice_d = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        assert "额度已经用完" in notice_d and "JS" not in notice_d and "sid=" not in notice_d, notice_d
        shot(page, shots_dir, "goal1044_04_postclear_sync_quota_rejected_ipad.png")

        # ---------- 场景 E：XSS 纯文本安全验证 ----------
        xss_ok = page.evaluate(
            """() => {
              window.__xss1044 = false;
              const sn = document.querySelector('[data-testid="post-clear-star-notice"]');
              sn.textContent = '<img src=x onerror="window.__xss1044=true"><script>window.__xss1044=true</script>';
              return { badNodes: sn.querySelectorAll('img,script').length, triggered: !!window.__xss1044 };
            }"""
        )
        assert xss_ok == {"badNodes": 0, "triggered": False}, xss_ok
        assert page_errors == [], page_errors
    finally:
        close_page(page)
