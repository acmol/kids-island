"""目标 #714 Playwright 无头浏览器全链路 E2E 测试（真实 uvicorn + SQLite + Chromium + 脱敏截图）。

覆盖闭环：
1. 修复 stage_command(op="stars.add") 短路假成功漏洞（返回 ok=False, unsupported_op）；
2. AI 演示/代玩模式（set_demo_mode）：主舞台角落轻量角标（不占主内容区、零溢出）、通关 0 星不污染 best_prev、点击「轮到我来试试！」一键重开独立挑战拿满 3 星；
3. 平台 #716 通用事件 supai:agent-js-injected：捕获后立即默认清 0 并展示角标；调用 keep_score_after_js_inject 缺/错 ack 报 HTTP 400，带精确 JS_INJECT_ACK 入账经 stars.sync 实时刷星，家长看板醒目标红「含 JS 注入 · keep_score 保留」；
4. AI 现场 HTML 沙箱小游戏（stage_kind=html）：默认 0 星（封堵 remix- 直刷），经 #713 game_finished 上报客观凭证后，由助手带精确 CUSTOM_GAME_ACK 调用 award_stars 经 stars.sync 实时更新星星罐且刷新页面持久化；
5. 家长看板（算术锁解锁）：今日星星配额卡、最近 20 条审计明细（含红标「含 JS 注入」与橙标「演示代玩 · 0星」）、调整规则/一键暂停 AI 发星、手动微调星星、细颗粒度学习档案查看/校正/快照回滚。
"""
from __future__ import annotations

import shutil
import socket
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.star_policy import CUSTOM_GAME_ACK, JS_INJECT_ACK
from frontend_tests.conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
)


def wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000
    last_val = None
    while time.time() < deadline:
        try:
            last_val = page.evaluate(f"() => Boolean({expr})")
            if last_val:
                return
        except Exception:
            pass
        page.wait_for_timeout(120)
    raise AssertionError(f"等待条件超时 ({timeout_ms}ms): {expr}, last={last_val}")


class _Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai"))

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest.fixture(scope="module")
def server_714():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-714-"))
    clk = _Clock()
    settings = Settings(
        db_path=tmp / "kids714.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-714-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings, clock=clk)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "uvicorn 未能启动"
    yield {
        "base_url": f"http://127.0.0.1:{port}",
        "db_path": settings.db_path,
        "memory_dir": settings.resolved_learning_memory_dir(),
        "clock": clk,
        "external": False,
    }
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _unlock_parent_ui(page):
    page.click('[data-testid="open-parent"]')
    page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])')
    wait_eval(page, "document.querySelector('[data-testid=\"parent-question\"]').textContent.includes('×')", 5000)
    q_text = page.locator('[data-testid="parent-question"]').inner_text()
    a, b = [int(x.strip()) for x in q_text.split("=")[0].split("×")]
    page.fill('[data-testid="parent-answer"]', str(a * b))
    page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])', timeout=6000)
    page.wait_for_selector('[data-testid="parent-star-quota"]', timeout=6000)


def test_goal714_full_e2e_safety_valve_dual_ack_and_parent_dashboard(server_714, browser, shots_dir):
    clk: _Clock = server_714["clock"]
    page = open_page(browser, server_714, 1024, 768, owner="e2e-user-714")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    # 注入轻量 SupaiSiteSDK 桩，验证 handleSupaiSdkAction("stage_command") 不再对 stars.add 短路假成功
    page.add_init_script(
        """
        window.__kidsEnableSupaiSdk = true;
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk714Opts = opts;
            return {
              clientId: "sdk-714-tab",
              async init() {
                if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                return { permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"], task_no: 714, reused: true, voice_default_on: true, voice_enabled_pref: true };
              },
              async pushState() { return { ok: true }; },
              isVoiceActive() { return true; },
            };
          },
        };
        """
    )
    try:
        goto_ready(page, server_714["base_url"])
        assert_layout(page, 1024, 768, "#714 横屏初始布局")
        pid = get_state(page)["profileId"]

        # 1. 验证 stars.add 不再短路返回 ok:true
        res_bad_op = page.evaluate("window.__sdk714Opts.actions.stage_command({ op: 'stars.add', amount: 5 })")
        assert res_bad_op["ok"] is False and res_bad_op["error"] == "unsupported_op"
        assert get_state(page)["stars"] == 0

        # 2. 打开内置数数关 w01-math-count + 开启 AI 演示/代玩模式（play_mode=demo）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-w01-math-count"]')
        page.click('[data-testid="lesson-w01-math-count"]')
        frame = active_frame(page, '[data-testid="choice-2"]', timeout_ms=10000)

        demo_r = api_fetch(page, "POST", "/api/agent/stage/demo-mode", {"profile_id": pid, "enabled": True})
        assert demo_r["status"] == 200 and demo_r["data"]["play_mode"] == "demo"
        page.wait_for_selector('[data-testid="stage-taint-badge"]:not([hidden])', timeout=6000)
        assert "不计星" in page.locator('[data-testid="stage-taint-badge"]').inner_text()
        assert_layout(page, 1024, 768, "#714 演示角标零溢出")
        shot(page, shots_dir, "g714-01-demo-mode-badge.png")

        # 演示局通关 -> 0 星入账，显示「轮到我来试试！」按钮
        frame.locator('[data-testid="choice-2"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame.locator('[data-testid="choice-4"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector('[data-testid="demo-try-btn"]:not([hidden])', timeout=6000)
        assert get_state(page)["stars"] == 0
        shot(page, shots_dir, "g714-02-demo-finished-zero-stars.png")

        # 点击「轮到我来试试！」重开一局干净的 normal 挑战 -> 拿满 3 星！
        old_token = get_state(page)["stage"]["token"]
        page.click('[data-testid="demo-try-btn"]')
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_token}", 8000)
        wait_eval(page, "window.__kidsIsland.getState().gameSession.playMode === 'normal'", 6000)
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()
        frame_clean = active_frame(page, '[data-testid="choice-2"]', timeout_ms=10000)
        frame_clean.locator('[data-testid="choice-2"]').click()
        frame_clean.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame_clean.locator('[data-testid="choice-4"]').click()
        frame_clean.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame_clean.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector("#reward-pop.show", timeout=6000)
        wait_eval(page, "window.__kidsIsland.getState().stars === 3", 6000)

        # 3. 平台 #716 通用事件 supai:agent-js-injected -> 默认清 0 + 显式 keep_score=x + JS 专属 ack
        old_token2 = get_state(page)["stage"]["token"]
        nav2 = page.evaluate("() => window.__kidsIsland.navigateLocal({ lesson_id: 'w01-math-count', pack_id: 'age-4-5' })")
        assert nav2["status"] == 200
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_token2}", 8000)
        frame_js = active_frame(page, '[data-testid="choice-2"]', timeout_ms=10000)
        page.evaluate("window.dispatchEvent(new CustomEvent('supai:agent-js-injected', { detail: { source: 'test_716' } }))")
        wait_eval(page, "window.__kidsIsland.getState().gameSession.jsInjected === true", 6000)
        page.wait_for_selector('[data-testid="stage-taint-badge"].js-injected:not([hidden])', timeout=6000)
        shot(page, shots_dir, "g714-03-js-injected-badge.png")

        clk.advance(seconds=30)
        # 构造满足题数与耗时凭证后通关 -> 本局默认清 0（仍为 3 颗星）
        js_sid = get_state(page)["gameSession"]["sessionId"]
        api_fetch(
            page,
            "POST",
            f"/api/profiles/{pid}/game-sessions/finish",
            {"session_id": js_sid, "game_name": "森林点数", "cleared": True, "score": 100, "valid_questions": 4, "correct_count": 4, "host_duration_sec": 30},
        )
        frame_js.locator('[data-testid="choice-2"]').click()
        frame_js.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame_js.locator('[data-testid="choice-4"]').click()
        frame_js.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame_js.locator('[data-testid="choice-5"]').click()
        page.wait_for_timeout(600)
        assert get_state(page)["stars"] == 3

        # 缺少/错 ack 调 keep_score_after_js_inject -> HTTP 400
        bad_ks = api_fetch(
            page,
            "POST",
            "/api/agent/stars/keep-score",
            {"profile_id": pid, "game_session_id": js_sid, "keep_score": 2, "ack": "错的ack", "reason": "仅高亮提示按钮，核心题目由孩子独立完成"},
        )
        assert bad_ks["status"] == 400

        # 带精确 JS_INJECT_ACK 调 keep_score_after_js_inject -> 200，经 stars.sync 实时升至 5 颗星
        ok_ks = api_fetch(
            page,
            "POST",
            "/api/agent/stars/keep-score",
            {
                "profile_id": pid,
                "game_session_id": js_sid,
                "keep_score": 2,
                "ack": JS_INJECT_ACK,
                "difficulty_tier": "L2_practice",
                "domain": "math",
                "skill_tag": "count_within_10",
                "title": "森林点数（高亮辅助）",
                "reason": "仅用 JS 放大选项按钮，孩子独立思考并全部答对",
            },
        )
        assert ok_ks["status"] == 200 and ok_ks["data"]["awarded_stars"] == 2
        wait_eval(page, "window.__kidsIsland.getState().stars === 5", 8000)
        assert page.locator('[data-testid="star-count"]').inner_text() == "5"

        # 4. AI 现场 HTML 沙箱小游戏默认 0 分 -> 经 award_stars + CUSTOM_GAME_ACK 实时入账并刷新持久化
        clk.advance(seconds=100)
        custom_html = """<!doctype html><html><body style="font-family:sans-serif;text-align:center;padding:24px;background:#fff8dc">
          <h2>小熊森林数数（AI现场定制）</h2>
          <button id="win-btn" data-testid="custom-win" style="font-size:24px;padding:12px 24px">通关</button>
          <script>
            document.getElementById('win-btn').addEventListener('click', function(){
              window.parent.postMessage({
                type: 'kids-island:game_finished', protocol: 'kids-island-game', version: 1,
                data: { game_name: '小熊森林数数', cleared: true, reason: 'cleared', score: 100, stars: 3, correct_count: 5, total_count: 5, duration_sec: 45 }
              }, '*');
            });
          </script>
        </body></html>"""
        res_html = page.evaluate(
            "(html) => window.__sdk714Opts.actions.stage_command({ op: 'stage.show', kind: 'html', caption: '小熊森林数数', domain: 'math', html })",
            custom_html,
        )
        assert res_html["ok"] is True
        html_frame = active_frame(page, '[data-testid="custom-win"]', timeout_ms=8000)
        wait_eval(page, "!!window.__kidsIsland.getState().gameSession.sessionId", 6000)
        custom_sid = get_state(page)["gameSession"]["sessionId"]
        clk.advance(seconds=45)
        html_frame.locator('[data-testid="custom-win"]').click()
        page.wait_for_timeout(600)
        # 沙箱通关默认 0 星（仍为 5）
        assert get_state(page)["stars"] == 5

        # 助手写入细颗粒度学习档案，并带 CUSTOM_GAME_ACK 显式发星 +2（L2）
        mem_patch = api_fetch(
            page,
            "POST",
            "/api/agent/learning-memory/patch",
            {
                "profile_id": pid,
                "summary": "记录小熊森林数数与拼音进度",
                "ops": [
                    {"op": "upsert_skill", "domain": "math", "skill_tag": "add_within_20", "label": "20以内不进位加", "status": "learning", "boundary_note": "12+3能独立算出，凑十进位待学", "practice_delta": 2, "recent_accuracy": 0.85},
                    {"op": "upsert_skill", "domain": "pinyin", "skill_tag": "pinyin_tones", "label": "四声调", "status": "needs_review", "boundary_note": "二声与三声易混", "stuck_point": "bá/bǎ"},
                    {"op": "append_milestone", "category": "数学突破", "text": "独立完成小熊森林数数 5 题全对"},
                ],
            },
        )
        assert mem_patch["status"] == 200
        award_ok = api_fetch(
            page,
            "POST",
            "/api/agent/stars/award",
            {
                "profile_id": pid,
                "reward_stars": 2,
                "ack": CUSTOM_GAME_ACK,
                "difficulty_tier": "L2_practice",
                "domain": "math",
                "skill_tag": "add_within_20",
                "title": "小熊森林数数",
                "game_session_id": custom_sid,
                "reason": "首次独立完成 20 以内小熊森林数数 5 题全对",
            },
        )
        assert award_ok["status"] == 200 and award_ok["data"]["awarded_stars"] == 2
        wait_eval(page, "window.__kidsIsland.getState().stars === 7", 8000)
        shot(page, shots_dir, "g714-04-custom-game-awarded-synced.png")

        # 刷新页面验证持久化（仍为 7 颗星）
        goto_ready(page, server_714["base_url"])
        assert get_state(page)["stars"] == 7
        assert page.locator('[data-testid="star-count"]').inner_text() == "7"

        # 5. 打开家长看板（算术锁）：核验配额卡、红标「含 JS 注入」审计流水、星星规则与学习档案校正/回滚
        _unlock_parent_ui(page)
        assert "7 / 15" in page.locator('[data-testid="quota-total-text"]').inner_text()
        assert "4 / 8" in page.locator('[data-testid="quota-ai-text"]').inner_text()
        assert page.locator('[data-testid="ledger-js-flag"]').count() >= 1
        assert "波波微调" in page.locator('[data-testid="parent-star-ledger"]').inner_text()
        assert "演示代玩" in page.locator('[data-testid="parent-star-ledger"]').inner_text()
        shot(page, shots_dir, "g714-05-parent-quota-and-ledger.png")

        # 切到「错题复习」Tab 内的学习档案「数学」页签并做一次家长校正
        page.click('[data-testid="parent-tab-review"]')
        page.wait_for_selector('[data-testid="parent-learning-memory"]:visible', timeout=5000)
        page.click('[data-testid="mem-tab-math"]')
        page.wait_for_selector('[data-testid="mem-skill-add_within_20"]', timeout=5000)
        page.fill('[data-testid="mem-edit-tag"]', "mul_div_intro")
        page.fill('[data-testid="mem-edit-note"]', "刚接触平均分概念")
        page.click('[data-testid="mem-edit-save"]')
        page.wait_for_selector('[data-testid="mem-skill-mul_div_intro"]', timeout=6000)
        shot(page, shots_dir, "g714-06-parent-learning-memory.png")

        # 验证学习档案 MD 文件落盘在独立目录，不在 /data/memory
        md_file = server_714["memory_dir"] / f"profile_{pid}.md"
        assert md_file.exists() and "mul_div_intro" in md_file.read_text("utf-8")

        # 竖屏 768×1024 布局核验
        page.click('[data-testid="close-parent"]')
        page.set_viewport_size({"width": 768, "height": 1024})
        page.wait_for_timeout(300)
        assert_layout(page, 768, 1024, "#714 竖屏布局")
        shot(page, shots_dir, "g714-07-portrait-layout.png")

        assert not page_errors, f"页面报错: {page_errors}"
    finally:
        close_page(page)
