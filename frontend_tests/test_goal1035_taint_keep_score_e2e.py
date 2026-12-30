"""目标 #1035 Playwright 浏览器端到端回归测试：
1. 场景一（未保分提示补全 + 事后保分即时翻转）：
   - 打开 block_maze (maze-g3-cond-01)，通过 SDK stage_eval 执行纯 CSS 样式调整；
   - 校验 stage_eval 返回值携带 score_tainted=true、tainted_by_ai=true、game_session_id、keep_score_available=true 与醒目 keep_score_hint；
   - 孩子独立 88 分（3/3 题）通关但未提前保分 -> 校验角标、Toast 与通关 3 选 1 结算卡完整说明未得星原因与纯调画面保分指引，截脱敏图；
   - 助手随后在切关前调用 keep_score_after_js_inject -> 校验 stars.sync 即时加星、角标与结算卡原地翻转为绿色正向保分提示，不残留未得星/魔法改题误导文案，截脱敏图；
2. 场景二（通关前预开启保分闭环）：
   - 切到 maze-g3-cond-02，执行纯 CSS stage_eval 后立刻调 keep_score_after_js_inject（通关前）；
   - 校验返回 armed=true / keep_score_armed、角标立即切换为绿色正向态；
   - 孩子独立 88 分（3/3 题）通关 -> 自动获得 2 颗星、播放庆祝动效、结算卡展示正向保分得星文案，截脱敏图；
3. 场景三（切关后误调 400 session_not_js_injected 清晰提示）：
   - 切到干净新关后不传 game_session_id 调 keep_score_after_js_inject -> 校验 400、明确原因与上一局 recent_js_injected_session 指针。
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
    def __init__(self, ts: float = 1_800_050_000.0):
        self._ts = ts

    def advance(self, seconds: float = 0.0) -> None:
        self._ts += seconds

    def __call__(self):
        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


@pytest.fixture(scope="module")
def server_1035():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-1035-"))
    clk = _Clock()
    settings = Settings(
        db_path=tmp / "kids1035.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-1035-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings, clock=clk)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=uv.run, daemon=True)
    th.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "clock": clk}
    uv.should_exit = True
    th.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def test_goal1035_stage_eval_hint_unkept_copy_and_keep_score_e2e(server_1035, browser, shots_dir):
    clk: _Clock = server_1035["clock"]
    page = open_page(browser, server_1035, 1024, 768, owner="e2e-user-1035")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        """
        window.__kidsEnableSupaiSdk = true;
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk1035Opts = opts;
            return {
              clientId: "sdk-1035-tab",
              async init() {
                if (opts.onVoiceState) opts.onVoiceState({ state: "listening", detail: "ok", active: true, muted: false, explicitOff: false });
                return { permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"], task_no: 1035, reused: true, voice_default_on: true, voice_enabled_pref: true };
              },
              async pushState() { return { ok: true }; },
              isVoiceActive() { return true; },
            };
          },
        };
        """
    )
    try:
        goto_ready(page, server_1035["base_url"])
        pid = get_state(page)["profileId"]

        # ---------- 场景一：maze-g3-cond-01 非纯样式 stage_eval → 未保分温和童语提示 → 通关后保分即时翻转 ----------
        nav1 = navigate_local(page, lesson_id="maze-g3-cond-01", pack_id="island")
        assert nav1["status"] == 200, nav1
        frame1 = active_frame(page, '[data-testid="run"]', timeout_ms=10000)

        eval1 = page.evaluate(
            """async () => await window.__sdk1035Opts.actions.stage_eval({
              code: "const p=document.getElementById('program'); if(p){p.dataset.g1035='1';} return {ok: !!p};"
            })"""
        )
        assert eval1["ok"] is True and eval1["ack"] is True, eval1
        assert eval1["readonly"] is False
        assert eval1["tainted_by_ai"] is True and eval1["score_tainted"] is True
        assert eval1["keep_score_available"] is True
        assert eval1["keep_score_armed"] is False
        assert eval1["keep_score_tool"] == "keep_score_after_js_inject"
        assert eval1["game_session_id"]
        assert "keep_score_after_js_inject" in (eval1["keep_score_hint"] or "")
        assert "纯样式" in (eval1["keep_score_hint"] or "")

        page.wait_for_selector('[data-testid="stage-taint-badge"].js-injected:not([hidden])', timeout=6000)
        badge_during = page.locator("#stage-taint-text").inner_text()
        assert "波波魔法改题中" in badge_during and "让波波留住星星" in badge_during, badge_during
        assert "JS 注入" not in badge_during and "sid=" not in badge_during, badge_during

        # 孩子独立 88 分（3/3 题型）通关（此时未保分）
        clk.advance(seconds=35)
        frame1.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 88, attempts: 4, wrong_count: 0, duration_sec: 35, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=8000)
        page.wait_for_selector('[data-testid="post-clear-star-notice"]', timeout=6000)
        assert get_state(page)["stars"] == 0

        badge_unkept = page.locator("#stage-taint-text").inner_text()
        assert "波波刚才帮你调了一下画面" in badge_unkept and "先不计星星" in badge_unkept, badge_unkept
        assert "AI 画面/题目调整" not in badge_unkept and "JS" not in badge_unkept and "sid=" not in badge_unkept, badge_unkept
        notice_unkept = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        assert "波波刚才帮你调了一下画面" in notice_unkept and "先不计星星" in notice_unkept and "留住这局星星" in notice_unkept, notice_unkept
        assert "AI 画面/题目调整" not in notice_unkept and "未开启保分" not in notice_unkept and "sid=" not in notice_unkept, notice_unkept
        assert_layout(page, 1024, 768, "#1035 未保分结算完整提示布局")
        shot(page, shots_dir, "goal1035_01_after_unkept_clear_ipad.png")

        # 助手在切关前调用 keep_score_after_js_inject -> stars.sync 即时加星并原地翻转提示文案
        ks1 = api_fetch(
            page,
            "POST",
            "/api/agent/stars/keep-score",
            {
                "profile_id": pid,
                "game_session_id": eval1["game_session_id"],
                "keep_score": 2,
                "ack": JS_INJECT_ACK,
                "difficulty_tier": "L2_practice",
                "domain": "coding",
                "skill_tag": "maze_g3_cond_01",
                "title": "条件判断迷宫 1",
                "reason": "仅调整代码区滚动高度样式，未改题未降难，孩子独立通关",
            },
        )
        assert ks1["status"] == 200 and ks1["data"]["awarded_stars"] == 2, ks1
        wait_eval(page, "window.__kidsIsland.getState().stars === 2", 8000)
        wait_eval(
            page,
            "document.querySelector('[data-testid=\"stage-taint-badge\"]').classList.contains('keep-scored')",
            6000,
        )
        badge_kept1 = page.locator("#stage-taint-text").inner_text()
        assert "波波帮你留住星星啦" in badge_kept1 and "没有获得星星" not in badge_kept1 and "魔法改题" not in badge_kept1, badge_kept1
        notice_kept1 = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        assert "波波已经帮你留住这局星星啦" in notice_kept1 and "先不计星星" not in notice_kept1, notice_kept1
        assert page.locator('[data-testid="demo-try-btn"]').is_hidden()
        shot(page, shots_dir, "goal1035_02_after_postclear_keep_score_ipad.png")

        # ---------- 场景二：maze-g3-cond-02 通关前预开启保分 → 孩子独立通关直接拿星 ----------
        clk.advance(seconds=120)
        old_tok = get_state(page)["stage"]["token"]
        nav2 = navigate_local(page, lesson_id="maze-g3-cond-02", pack_id="island")
        assert nav2["status"] == 200, nav2
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_tok}", 8000)
        frame2 = active_frame(page, '[data-testid="run"]', timeout_ms=10000)

        eval2 = page.evaluate(
            """async () => await window.__sdk1035Opts.actions.stage_eval({
              code: "const p=document.getElementById('program'); if(p){p.dataset.g1035b='1';} return {ok: !!p};"
            })"""
        )
        assert eval2["ok"] is True and eval2["score_tainted"] is True and eval2["game_session_id"], eval2
        page.wait_for_selector('[data-testid="stage-taint-badge"].js-injected:not([hidden])', timeout=6000)

        # 助手立即在通关前调用 keep_score_after_js_inject 预开启保分资格
        arm2 = api_fetch(
            page,
            "POST",
            "/api/agent/stars/keep-score",
            {
                "profile_id": pid,
                "game_session_id": eval2["game_session_id"],
                "keep_score": 2,
                "ack": JS_INJECT_ACK,
                "difficulty_tier": "L2_practice",
                "domain": "coding",
                "skill_tag": "maze_g3_cond_02",
                "title": "条件判断迷宫 2",
                "reason": "仅优化代码区高度便于查看，由孩子独立完成全部题目",
            },
        )
        assert arm2["status"] == 200 and arm2["data"]["armed"] is True and arm2["data"]["decision_status"] == "keep_score_armed", arm2
        wait_eval(
            page,
            "document.querySelector('[data-testid=\"stage-taint-badge\"]').classList.contains('keep-scored')",
            6000,
        )
        assert "独立通关正常赢星星" in page.locator("#stage-taint-text").inner_text()

        # 孩子独立 88 分通关 -> 自动获得 +2 颗星（总星 2 -> 4），正向结算无任何误导文案
        clk.advance(seconds=35)
        frame2.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 88, attempts: 3, wrong_count: 0, duration_sec: 35, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=8000)
        wait_eval(page, "window.__kidsIsland.getState().stars === 4", 8000)
        notice_kept2 = page.locator('[data-testid="post-clear-star-notice"]').inner_text()
        assert "波波已经帮你留住这局星星啦" in notice_kept2 and "获得 2 颗星星" in notice_kept2, notice_kept2
        assert "先不计星星" not in notice_kept2 and "魔法改题" not in notice_kept2
        pc_title2 = page.locator('[data-testid="post-clear-title"]').inner_text()
        assert "获得 2 颗星" in pc_title2, pc_title2
        assert_layout(page, 1024, 768, "#1035 预保分通关正常获星布局")
        shot(page, shots_dir, "goal1035_03_after_preclear_keep_score_ipad.png")

        # ---------- 场景三：切到干净新关后未传 game_session_id -> 400 附清晰原因与上一局指针 ----------
        clk.advance(seconds=120)
        old_tok3 = get_state(page)["stage"]["token"]
        navigate_local(page, lesson_id="w08-coding-classify", pack_id="age-4-5")
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_tok3}", 8000)
        frame3 = active_frame(page, '[data-testid="label-flyer"], button', timeout_ms=10000)
        eval3 = page.evaluate(
            """async () => await window.__sdk1035Opts.actions.stage_eval({
              code: "document.body.dataset.t1035='1'; return {ok:true};"
            })"""
        )
        assert eval3["score_tainted"] is True and eval3["game_session_id"]
        clk.advance(seconds=30)
        frame3.evaluate(
            "() => window.StageBridge.emit('lesson.result', { score: 100, attempts: 4, wrong_count: 0, duration_sec: 30, cleared: true })"
        )
        page.wait_for_selector('[data-testid="post-clear-panel"]', timeout=8000)

        old_tok4 = get_state(page)["stage"]["token"]
        navigate_local(page, lesson_id="w10-coding-stairs", pack_id="age-4-5")
        wait_eval(page, f"window.__kidsIsland.getState().stage.token > {old_tok4}", 8000)
        ks_err = api_fetch(
            page,
            "POST",
            "/api/agent/stars/keep-score",
            {
                "profile_id": pid,
                "keep_score": 2,
                "ack": JS_INJECT_ACK,
                "reason": "切关后忘记传原 game_session_id 的报错可读性验证",
            },
        )
        assert ks_err["status"] == 400, ks_err
        det = ks_err["data"]["detail"]
        assert det["error"] == "session_not_js_injected"
        assert det["recent_js_injected_session"]["session_id"] == eval3["game_session_id"]
        assert "game_session_id" in det["message"] and det["hint"]

        assert page_errors == [], page_errors
    finally:
        close_page(page)
