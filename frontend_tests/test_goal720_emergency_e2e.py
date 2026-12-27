"""目标 #720 全量 Playwright E2E 回归测试（真实 uvicorn + director AI + SQLite + Chromium）：
1. 选课抽屉与首页零旧版 island-hanzi-* 且零全部声控能量/吹气/大声喊关（speak-energy-* / speak-mix-02/03/05）；
2. 连错 3 次与 5 次绝不自动切走当前关卡（director 模式下无 stage.show）；
3. open_lesson 从 speak-word-02 切到 speak-word-03 后 lesson_id/lesson_title 实时同步，且答错与通关记账精准落到 speak-word-03；
4. add_level 契约修复（lesson_id + navigate_now + 兼容 open_now 别名与默认 domain）；
5. navigate_stage 路由修复与未知模板 422 错误透传（绝不静默回退 companion/default）；
6. 字幕与状态快照防御性剥离 [say] / 【say】 前缀；
7. 收敛 600ms /stage/events 轮询风暴（SSE 连通 0 轮询；断连降级退避 3–5s；状态上报去重）；
8. stage.show(kind="html") 在语音通话活跃态下零断连、零 reload、零销毁 SDK。
"""
from __future__ import annotations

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
from frontend_tests.conftest import (
    REPO_ROOT,
    active_frame,
    api_fetch,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)

SDK_MOCK_SCRIPT = """
window.__kidsEnableSupaiSdk = true;
window.__sdkOpts = null;
window.__sdkStopCount = 0;
window.__sdkDestroyCount = 0;
window.__unloadFired = false;
window.addEventListener("beforeunload", () => { window.__unloadFired = true; });
window.addEventListener("pagehide", () => { window.__unloadFired = true; });
window.SupaiSiteSDK = {
  create(opts) {
    window.__sdkOpts = opts;
    return {
      clientId: "sdk-e2e-720",
      async init() {
        opts.onVoiceState && opts.onVoiceState({ state: "listening", active: true, muted: false, explicitOff: false });
        return {
          permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
          task_no: 2100,
          reused: true,
        };
      },
      isVoiceActive() { return true; },
      async pushState() { return { ok: true }; },
      async startVoice() {},
      stopVoice() { window.__sdkStopCount += 1; },
      setMuted() {},
      destroy() { window.__sdkDestroyCount += 1; },
    };
  },
};
"""


@pytest.fixture(scope="module")
def director_server():
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-720-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-720-secret",
        allow_local_owner=True,
        ai_provider="director",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=uv.run, daemon=True)
    th.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "uvicorn director server failed to start"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    th.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


def _wait_eval(page, expr: str, timeout_ms: int = 6000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        last = page.evaluate(f"() => ({expr})")
        if last:
            return last
        page.wait_for_timeout(120)
    raise AssertionError(f"wait_eval timeout for {expr!r}, last={last!r}")


def test_goal720_retired_lessons_absent_and_wrong_never_auto_switches(director_server, browser, shots_dir):
    """P0：选课抽屉零旧版汉字找朋友与零声控能量关；连错 3 次/5 次绝不自动切走当前关卡。"""
    page = open_page(browser, director_server, 1024, 768, "owner-720-p0")
    try:
        page.add_init_script(SDK_MOCK_SCRIPT)
        goto_ready(page, director_server["base_url"])

        # 1. 打开选课抽屉：断言零 island-hanzi*、零 speak-energy*、零 speak-mix-02/03/05
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=5000)
        ids = page.evaluate("() => Array.from(document.querySelectorAll('[data-lesson-id]')).map(el => el.dataset.lessonId)")
        titles = page.evaluate("() => Array.from(document.querySelectorAll('.lesson-title')).map(el => el.textContent)")
        assert not any(i.startswith("island-hanzi") for i in ids), ids
        assert not any(i.startswith("speak-energy") for i in ids), ids
        assert {"speak-mix-02", "speak-mix-03", "speak-mix-05"}.isdisjoint(set(ids)), ids
        assert not any("汉字找朋友" in t or "吹大彩虹泡泡" in t or "吹转七彩小风车" in t or "瞌睡小熊" in t for t in titles), titles
        assert {"speak-word-01", "speak-word-02", "speak-word-03", "speak-mix-01", "speak-mix-04"} <= set(ids)
        shot(page, shots_dir, "720-01-drawer-cleaned.png")
        page.click('[data-testid="close-lessons"]')

        # 2. 进入 maze-stage-6，连续触发 3 次和 5 次 stage.wrong -> 舞台 token 与 lesson_id 保持不变，绝不切到 remix-dino-3
        open_lesson(page, "maze-stage-6", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, 'body')
        page.wait_for_timeout(300)
        st_before = get_state(page)
        assert st_before["currentLesson"]["id"] == "maze-stage-6"
        token_before = st_before["stage"]["token"]
        pid = st_before["profileId"]

        for wrong_n in (1, 2, 3, 4, 5):
            r = api_fetch(
                page,
                "POST",
                f"/api/profiles/{pid}/events",
                {"event": "stage.wrong", "lesson_id": "maze-stage-6", "consecutive_wrong": wrong_n, "selected": "left", "expected": "right"},
            )
            assert r["status"] == 200
        page.wait_for_timeout(500)
        st_after = get_state(page)
        assert st_after["stage"]["token"] == token_before, f"连错后舞台被切走: {st_before['stage']} -> {st_after['stage']}"
        assert st_after["stage"]["kind"] == "template" and st_after["stage"]["template"] == "block_maze"
        assert st_after["currentLesson"]["id"] == "maze-stage-6"
        shot(page, shots_dir, "720-02-maze-no-autoswitch.png")
    finally:
        close_page(page)


def test_goal720_open_lesson_accounting_contracts_say_and_voice_safety(director_server, browser, shots_dir):
    """P0+P1：open_lesson 切关精准记账、add_level/navigate_stage 契约、[say] 清洗、stage.show(html) 零断连。"""
    page = open_page(browser, director_server, 1024, 768, "owner-720-contracts")
    try:
        page.add_init_script(SDK_MOCK_SCRIPT)
        goto_ready(page, director_server["base_url"])
        _wait_eval(page, "window.__kidsIsland.getState().supaiSdk.status === 'connected'")
        pid = get_state(page)["profileId"]

        # 1. 先从 UI 打开第 2 关 speak-word-02
        open_lesson(page, "speak-word-02", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, '[data-testid="target-glyph"]')
        st2 = page.evaluate("() => window.__sdkOpts.getState()")
        assert st2["lesson_id"] == "speak-word-02"
        assert "鱼·花·星" in st2["lesson_title"]

        # 2. 通过 SDK open_lesson 切到第 3 关 speak-word-03 -> 状态与标题必须立刻同步为第 3 关
        res_open3 = page.evaluate("async () => await window.__sdkOpts.actions.open_lesson({lesson_id: 'speak-word-03'})")
        assert res_open3["ok"] is True and res_open3["lesson_id"] == "speak-word-03"
        _wait_eval(page, "window.__sdkOpts.getState().lesson_id === 'speak-word-03'")
        st3 = page.evaluate("() => window.__sdkOpts.getState()")
        assert st3["lesson_id"] == "speak-word-03"
        assert "苹果·树叶·白云" in st3["lesson_title"]
        fr3 = active_frame(page, '[data-testid="target-glyph"]')
        _wait_eval(page, "document.querySelector('iframe[data-testid=\"stage-iframe\"]') != null")
        shot(page, shots_dir, "720-03-open-lesson-synced.png")

        # 第 3 关通关结算 -> SQLite results 必须精准记账到 speak-word-03，绝不误记到 speak-word-02
        for spoken in ("红苹果", "绿树叶", "软白云"):
            push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"spoken": spoken, "accepted": True, "feedback": "太棒啦！"}})
            page.wait_for_timeout(1700)
        fr3.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)
        _wait_eval(page, "window.__kidsIsland.getState().stars > 0", 6000)
        rows = db_rows(director_server["db_path"], "SELECT lesson_id, stars FROM results WHERE profile_id=? ORDER BY id", (pid,))
        assert rows and rows[-1]["lesson_id"] == "speak-word-03", f"错记账: {rows}"
        assert all(r["lesson_id"] != "speak-word-02" for r in rows), rows

        # 3. N-03 add_level 动作契约（显式 lesson_id + navigate_now，以及兼容旧 open_now 别名与缺省 lesson_id）
        add_ok = page.evaluate(
            """async () => await window.__sdkOpts.actions.add_level({
                lesson_id: 'dyn-e2e-720-a',
                title: '波波自定义数数',
                kind: 'template',
                template: 'count_bond',
                domain: 'math',
                args: {title: '自定义数数', rounds: [{target: 4, choices: [3, 4, 5]}]},
                navigate_now: true
            })"""
        )
        assert add_ok["ok"] is True and add_ok["lesson_id"] == "dyn-e2e-720-a"
        _wait_eval(page, "window.__sdkOpts.getState().lesson_id === 'dyn-e2e-720-a'")

        add_alias = page.evaluate(
            """async () => await window.__sdkOpts.actions.add_level({
                title: '旧别名兼容关',
                kind: 'template',
                template: 'speak_quest',
                domain: 'logic',
                args: {rounds: [{type: 'say', target: '彩虹'}]},
                open_now: true
            })"""
        )
        assert add_alias["ok"] is True and add_alias["lesson_id"].startswith("dyn-")
        _wait_eval(page, f"window.__sdkOpts.getState().lesson_id === {add_alias['lesson_id']!r}")

        # 4. N-04 navigate_stage 未知模板返回 422 + available_templates，绝不静默回退 companion/default
        stage_before_bad = get_state(page)["stage"]
        bad_nav = page.evaluate("async () => await window.__sdkOpts.actions.navigate_stage({kind: 'template', template: 'counting'})")
        assert bad_nav["ok"] is False and bad_nav["status"] == 422
        assert "count_bond" in bad_nav["detail"]["available_templates"]
        assert get_state(page)["stage"]["token"] == stage_before_bad["token"]
        assert get_state(page)["stage"]["kind"] != "companion"

        # 合法 template 与 query 导航正常生效
        good_nav = page.evaluate("async () => await window.__sdkOpts.actions.navigate_stage({kind: 'template', template: 'count_bond'})")
        assert good_nav["ok"] is True
        _wait_eval(page, "window.__kidsIsland.getState().stage.template === 'count_bond'")

        q_nav = page.evaluate("async () => await window.__sdkOpts.actions.navigate_stage({query: '迷宫'})")
        assert q_nav["ok"] is True
        _wait_eval(page, "window.__kidsIsland.getState().stage.template === 'block_maze'")

        # 5. N-10 字幕与后端状态快照防御性剥离 [say] / 【say】（且 #950 通话活跃态仅 Agent say 可写底部字幕）
        page.evaluate("() => window.__sdkOpts.onTranscript({role: 'assistant', text: '[say]小朋友你好呀！'})")
        assert page.locator('[data-testid="subtitle-text"]').inner_text().strip() == "小朋友你好呀！"
        assert page.evaluate("() => window.__kidsIsland.getState().subtitle.text") == "小朋友你好呀！"
        assert "subtitle_text" not in page.evaluate("() => window.__sdkOpts.getState()")

        page.evaluate("() => window.__sdkOpts.onTranscript({role: 'assistant', text: '[say] 【say】我们一起继续冒险吧！'})")
        _wait_eval(page, "document.querySelector('[data-testid=\"subtitle-text\"]').textContent.includes('一起继续冒险吧')")
        sub_txt = page.locator('[data-testid="subtitle-text"]').inner_text().strip()
        assert "[say]" not in sub_txt and "【say】" not in sub_txt
        # 通话活跃态下后端机器 subtitle.speak 不得覆写 Agent say 字幕（#950）
        push_command(page, {"op": "subtitle.speak", "text": "机器提示不应覆盖Agent字幕", "mood": "happy"})
        page.wait_for_timeout(200)
        assert page.locator('[data-testid="subtitle-text"]').inner_text().strip() == sub_txt
        shot(page, shots_dir, "720-04-subtitle-clean.png")

        # 6. P0 排查回归：语音通话活跃态下连续 3 次 stage.show(kind="html") 零断连、零 reload、零销毁 SDK
        for idx in range(3):
            res_html = page.evaluate(
                f"""async () => await window.__sdkOpts.actions.stage_command({{
                    op: 'stage.show',
                    kind: 'html',
                    caption: '安全沙箱微课 #{idx + 1}',
                    html: '<!doctype html><html><body><h1 data-testid="h-idx">HTML微课 {idx + 1}</h1></body></html>'
                }})"""
            )
            assert res_html["ok"] is True
            page.wait_for_timeout(250)
        voice_check = page.evaluate(
            "() => ({stop: window.__sdkStopCount, destroy: window.__sdkDestroyCount, unload: window.__unloadFired, voiceActive: window.__kidsSupaiSdk.getState().voiceActive, stageKind: window.__kidsIsland.getState().stage.kind})"
        )
        assert voice_check == {"stop": 0, "destroy": 0, "unload": False, "voiceActive": True, "stageKind": "html"}
    finally:
        close_page(page)


def test_goal720_polling_storm_eliminated_and_fallback_backoff(director_server, browser):
    """P1 #712 N-08：SSE 连通期间 0 次 /stage/events 短轮询；SSE 失败降级时退避至 3–5s；状态上报去重。"""
    # Part A: SSE 连通 -> 3.5 秒内 0 次短轮询
    page = open_page(browser, director_server, 1024, 768, "owner-720-sse")
    try:
        poll_hits = []
        page.on("request", lambda req: poll_hits.append(time.time()) if "/stage/events" in req.url else None)
        goto_ready(page, director_server["base_url"])
        _wait_eval(page, "document.body.dataset.sse === 'connected'", 5000)
        before = len(poll_hits)
        page.wait_for_timeout(3500)
        after = len(poll_hits)
        assert after - before == 0, f"SSE 已连通不应再短轮询，实际 3.5s 内发出 {after - before} 次"
        st = get_state(page)
        assert st["sseConnected"] is True and st["pollCount"] == 0

        # SSE 实时推送无需轮询仍可即时到达
        push_command(page, {"op": "subtitle.speak", "text": "SSE 直达零轮询验证", "mood": "happy"})
        _wait_eval(page, "document.querySelector('[data-testid=\"subtitle-text\"]').textContent.includes('SSE 直达零轮询验证')", 3000)
        assert len(poll_hits) - before == 0

        # 状态上报去重生效
        rep_before = get_state(page)["stateReportCount"]
        page.evaluate("() => { window.dispatchEvent(new Event('visibilitychange')); document.dispatchEvent(new Event('visibilitychange')); }")
        page.wait_for_timeout(350)
        st_rep = get_state(page)
        assert st_rep["stateReportDeduped"] >= 1
        assert st_rep["stateReportCount"] - rep_before <= 1
    finally:
        close_page(page)

    # Part B: SSE 被阻断降级 -> 退避至 3–5s（5.5 秒内仅 1–2 次，绝非 600ms 9 次）
    page2 = open_page(browser, director_server, 1024, 768, "owner-720-fallback")
    try:
        page2.route("**/stage/stream*", lambda route: route.abort())
        fb_hits = []
        page2.on("request", lambda req: fb_hits.append(time.time()) if "/stage/events" in req.url else None)
        goto_ready(page2, director_server["base_url"])
        c0 = len(fb_hits)
        page2.wait_for_timeout(5500)
        c1 = len(fb_hits)
        delta = c1 - c0
        assert 1 <= delta <= 2, f"降级轮询应退避至 3–5s（5.5s 内 1~2 次），实际 {delta} 次"
    finally:
        close_page(page2)
