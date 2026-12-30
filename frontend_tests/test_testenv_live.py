"""测试环境（平台临时站）真实 E2E：设置 KIDS_E2E_BASE_URL 后运行，不直查数据库，全部走真实 HTTP API + 浏览器。

例：KIDS_E2E_BASE_URL=https://xxx.simishu.ai KIDS_SHOTS_DIR=/workspace/artifacts/testenv \
    python -m pytest frontend_tests/test_testenv_live.py -v
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import quote

import pytest

from conftest import (
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_parent_token_via_api,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)

pytestmark = pytest.mark.skipif(not os.environ.get("KIDS_E2E_BASE_URL"), reason="未设置 KIDS_E2E_BASE_URL，跳过测试环境实测")


def login_test_env(page, base_url):
    """测试环境私有站需要先登录测试账号；凭证从 KIDS_E2E_LOGIN_FILE 读取，不落仓库/日志。"""
    path = os.environ.get("KIDS_E2E_LOGIN_FILE")
    if not path:
        return
    with open(path, "r", encoding="utf-8") as fh:
        creds = json.load(fh)
    ctx = getattr(page, "_kids_context", None)
    req = ctx.request if ctx else page.request
    origin = os.environ.get("KIDS_E2E_LOGIN_ORIGIN", "https://test.simishu.ai").rstrip("/")
    if creds.get("ticket"):
        # 站点属主是管理员（宿主 Docker 站点要求），固定密码登录拒绝管理员，使用平台一次性票据建立真实会话
        resp = req.get(origin + "/web/auth/ticket", params={"t": creds["ticket"]}, max_redirects=0)
        assert resp.status == 302 and "supai_session" in (resp.headers.get("set-cookie") or ""), f"ticket login failed: HTTP {resp.status}"
        return
    resp = req.post(
        origin + "/web/auth/test-login",
        data=json.dumps({"account": creds["account"], "password": creds["password"]}),
        headers={"Content-Type": "application/json", "X-Requested-With": "supai-web", "Origin": origin},
    )
    assert resp.ok, f"test-login failed: HTTP {resp.status}"


def wait_eval(page, expr, timeout=8000):
    """平台站点 CSP 不允许 unsafe-eval，测试里的等待改用 page.evaluate 轮询。"""
    deadline = time.time() + timeout / 1000
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        page.wait_for_timeout(200)
    raise AssertionError(f"wait_eval timeout({timeout}ms): {expr[:80]} last={last}")


def wait_text(page, expected, timeout=6000):
    wait_eval(page, "window.__kidsIsland.getState().subtitle.text === " + json.dumps(expected, ensure_ascii=False), timeout)


def test_testenv_full_flow(server, browser, shots_dir):
    assert server["external"], "请设置 KIDS_E2E_BASE_URL 指向测试环境"
    page = open_page(browser, server, 1024, 768, None)
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        login_test_env(page, server["base_url"])
        goto_ready(page, server["base_url"])
        for _ in range(40):
            if page.evaluate("document.fonts.check('16px KidsRound')"):
                break
            page.wait_for_timeout(200)
        assert_layout(page, 1024, 768, "测试环境横屏首页")
        assert get_state(page)["stage"]["kind"] == "companion"
        shot(page, shots_dir, "testenv-01-landscape-home.png")
        st0 = get_state(page)
        pid = st0["profileId"]
        stars0 = st0["stars"]

        # 人工选课：template
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        shot(page, shots_dir, "testenv-02-landscape-lessons.png")
        page.click('[data-testid="lesson-island-count"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        frame = active_frame(page, '[data-testid="choice-5"]')
        page.wait_for_timeout(500)
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        shot(page, shots_dir, "testenv-03-landscape-template.png")
        # 字幕独立
        frame.evaluate("document.querySelectorAll('.item')[0].classList.add('lit'); window.__keep='1'")
        token_before = get_state(page)["stage"]["token"]
        custom = "测试环境：字幕独立更新，不重刷主舞台！"
        assert push_command(page, {"op": "subtitle.speak", "text": custom, "mood": "gentle"})["status"] == 200
        wait_text(page, custom)
        assert frame.evaluate("window.__keep") == "1" and frame.locator(".item.lit").count() == 1
        assert get_state(page)["stage"]["token"] == token_before
        shot(page, shots_dir, "testenv-04-landscape-subtitle-independent.png")
        # stage.act 局部联动（经真实代理 + 轮询兜底到达模板，不重载 iframe）
        ready_ts = frame.evaluate("window.__stageCountReady")
        assert push_command(page, {"op": "stage.act", "action": "highlight_steps", "payload": {"steps": [1, 2, 3]}})["status"] == 200
        lit = 0
        for _ in range(30):
            lit = frame.locator(".item.lit").count()
            if lit == 3:
                break
            page.wait_for_timeout(200)
        assert lit == 3, f"stage.act 高亮数量 {lit}"
        assert frame.evaluate("window.__stageCountReady") == ready_ts
        assert get_state(page)["stage"]["token"] == token_before
        shot(page, shots_dir, "testenv-04b-stage-act.png")
        # 答题记分
        frame.locator('[data-testid="choice-5"]').click()
        page.wait_for_selector("#reward-pop.show", timeout=6000)
        page.wait_for_timeout(250)
        shot(page, shots_dir, "testenv-05-landscape-reward.png")
        st1 = get_state(page)
        assert st1["stars"] == stars0 + 3, (st0["stars"], st1["stars"])
        assert st1["rewards"]["flyCount"] >= 3 and st1["rewards"]["confettiRuns"] >= 1

        # html（通过 stage.show kind=html 沙箱微课验证，不依赖已下线的 island-hanzi）
        live_html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>线上沙箱微课</title></head>
        <body style="margin:0;display:flex;align-items:center;justify-content:center;height:100vh;background:#fff8e6;font-family:sans-serif">
          <button type="button" data-testid="live-html-ok">点我通关</button>
          <script>
            document.querySelector('[data-testid="live-html-ok"]').addEventListener('click', function(){
              window.StageBridge.emit('lesson.result', {lesson_id: 'live-html-check', domain: 'literacy', score: 100, attempts: 1, wrong_count: 0, hints_used: 0, duration_sec: 2, wrong_details: []});
            });
            window.StageBridge.emit('stage.ready', {template: 'adhoc_html'});
          </script>
        </body></html>"""
        assert push_command(page, {"op": "stage.show", "kind": "html", "html": live_html, "caption": "线上沙箱微课"})["status"] == 200
        page.wait_for_selector('[data-testid="stage-iframe"][data-kind="html"]', timeout=10000)
        frame = active_frame(page, '[data-testid="live-html-ok"]')
        page.wait_for_timeout(400)
        shot(page, shots_dir, "testenv-06-landscape-html.png")
        frame.locator('[data-testid="live-html-ok"]').click()
        wait_eval(page, "window.__kidsIsland.getState().rewards.celebrateCount >= 2", 8000)
        page.wait_for_timeout(250)
        st2 = get_state(page)
        assert st2["stars"] >= st1["stars"], (st1["stars"], st2["stars"])

        # image + 课程音频 + 缩放 + 字幕独立
        open_lesson(page, "island-rainbow", '[data-testid="image-stage"]')
        wait_eval(page, "window.__kidsIsland.getState().subtitle.audioPlays >= 1", 10000)
        assert get_state(page)["subtitle"]["source"] == "audio_file"
        shot(page, shots_dir, "testenv-07-landscape-image.png")
        page.click('[data-testid="zoom-in"]')
        page.wait_for_timeout(280)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        page.evaluate("document.querySelector('[data-testid=stage-image]').__keep='1'")
        custom2 = "测试环境：图片不刷新，字幕单独换新。"
        assert push_command(page, {"op": "subtitle.speak", "text": custom2, "mood": "gentle"})["status"] == 200
        wait_text(page, custom2)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        assert page.evaluate("document.querySelector('[data-testid=stage-image]').__keep") == "1"

        # video：播放 + 静音避让
        open_lesson(page, "island-flower", '[data-testid="video-stage"]')
        wait_eval(page, "(() => { const v=document.querySelector('[data-testid=stage-video]'); return !!(v && v.readyState >= 2 && v.duration > 1); })()", 15000)
        if page.locator('[data-testid="stage-video"]').evaluate("v => v.paused"):
            page.click('[data-testid="video-bigplay"]')
        wait_eval(page, "(() => { const v=document.querySelector('[data-testid=stage-video]'); return !!(v && !v.paused && v.currentTime > 0.2); })()", 12000)
        stv = get_state(page)
        assert stv["stage"]["kind"] == "video" and stv["subtitle"]["videoPlaying"] is True and stv["subtitle"]["speaking"] is False
        page.wait_for_timeout(250)
        shot(page, shots_dir, "testenv-08-landscape-video.png")

        # companion
        open_lesson(page, "island-bobo", '[data-testid="companion-bobo"]')
        page.wait_for_timeout(450)
        page.click('[data-testid="companion-bobo"]')
        wait_eval(page, "window.__kidsIsland.getState().stage.bobo && window.__kidsIsland.getState().stage.bobo.state === 'happy'", 4000)
        page.wait_for_timeout(150)
        shot(page, shots_dir, "testenv-09-landscape-companion.png")

        # 换装：解锁并穿戴
        page.click('[data-testid="star-jar"]')
        page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])')
        page.wait_for_timeout(450)
        assert page.locator('[data-testid="outfit-space_helmet"]').get_attribute("data-unlocked") == "true"
        page.click('[data-testid="outfit-space_helmet"]')
        page.wait_for_timeout(300)
        assert get_state(page)["selectedOutfit"] == "space_helmet"
        shot(page, shots_dir, "testenv-10-landscape-dress.png")
        page.click('[data-testid="close-dress"]')
        page.wait_for_timeout(250)
        assert get_state(page)["stage"]["bobo"]["outfit"] == "space_helmet"

        # 家长锁 + 看板 + 设置
        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-question"]')
        wait_eval(page, "(() => { const e=document.querySelector('[data-testid=parent-question]'); return !!(e && e.textContent.includes('×')); })()", 8000)
        q = page.locator('[data-testid="parent-question"]').inner_text()
        a, b = [int(x) for x in re.findall(r"\d+", q)[:2]]
        page.fill('[data-testid="parent-answer"]', str(a * b))
        page.click('[data-testid="keypad-ok"]')
        page.wait_for_selector('[data-testid="kpi-stars"]', timeout=8000)
        page.wait_for_timeout(400)
        shot(page, shots_dir, "testenv-11-landscape-parent.png")
        token = get_parent_token_via_api(page)
        rep = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report?parent_token={quote(token)}")
        assert rep["status"] == 200
        rdata = rep["data"]
        assert page.locator('[data-testid="kpi-stars"] b').inner_text() == str(rdata["stats"]["summary"]["total_stars"])
        assert page.locator('[data-testid="kpi-results"] b').inner_text() == str(rdata["stats"]["summary"]["results"])
        assert rdata["stats"]["summary"]["total_stars"] == st2["stars"]
        # 保存护眼设置与叮嘱（切到「护眼与设置」Tab）
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-limit"]:visible', timeout=8000)
        page.fill('[data-testid="parent-limit"]', "30")
        page.fill('[data-testid="parent-note"]', "测试环境家长叮嘱：今天也要开开心心学本领！")
        page.click('[data-testid="parent-save"]')
        wait_eval(page, "(() => { const e=document.querySelector('[data-testid=parent-save-status]'); return !!(e && e.textContent.includes('已保存')); })()", 8000)
        shot(page, shots_dir, "testenv-12-landscape-parent-settings.png")
        token2 = get_parent_token_via_api(page)
        rep2 = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report?parent_token={quote(token2)}")
        assert rep2["data"]["profile"]["daily_limit_minutes"] == 30
        assert rep2["data"]["profile"]["parent_note"] == "测试环境家长叮嘱：今天也要开开心心学本领！"
        page.click('[data-testid="close-parent"]')
        page.wait_for_timeout(250)

        # 竖屏 768×1024：布局 + 四类舞台切换 + 截图
        page.set_viewport_size({"width": 768, "height": 1024})
        page.wait_for_timeout(500)
        assert_layout(page, 768, 1024, "测试环境竖屏")
        shot(page, shots_dir, "portrait-01-home.png")
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        shot(page, shots_dir, "portrait-02-lessons.png")
        page.click('[data-testid="lesson-island-count"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        frame = active_frame(page, '[data-testid="choice-5"]')
        page.wait_for_timeout(500)
        shot(page, shots_dir, "portrait-03-template.png")
        frame.evaluate("window.__keep='1'")
        tok = get_state(page)["stage"]["token"]
        subp = "竖屏：字幕独立更新，不重建主舞台。"
        assert push_command(page, {"op": "subtitle.speak", "text": subp, "mood": "happy"})["status"] == 200
        wait_text(page, subp)
        assert frame.evaluate("window.__keep") == "1" and get_state(page)["stage"]["token"] == tok
        open_lesson(page, "island-rainbow", '[data-testid="image-stage"]')
        page.wait_for_timeout(450)
        shot(page, shots_dir, "portrait-04-image.png")
        page.click('[data-testid="zoom-in"]')
        page.wait_for_timeout(250)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        open_lesson(page, "island-flower", '[data-testid="video-stage"]')
        wait_eval(page, "(() => { const v=document.querySelector('[data-testid=stage-video]'); return !!(v && v.readyState >= 2); })()", 15000)
        if page.locator('[data-testid="stage-video"]').evaluate("v => v.paused"):
            page.click('[data-testid="video-bigplay"]')
        wait_eval(page, "(() => { const v=document.querySelector('[data-testid=stage-video]'); return !!(v && !v.paused && v.currentTime > 0.2); })()", 12000)
        page.wait_for_timeout(200)
        shot(page, shots_dir, "portrait-05-video.png")
        open_lesson(page, "island-bobo", '[data-testid="companion-bobo"]')
        page.wait_for_timeout(450)
        shot(page, shots_dir, "portrait-06-companion.png")
        assert_layout(page, 768, 1024, "测试环境竖屏结束")
        shot(page, shots_dir, "portrait-07-companion-full.png")

        # 护眼休息：把上限设为 1 分钟，补足 60 秒，由前端真实心跳触发困倦休息界面
        token3 = get_parent_token_via_api(page)
        patch = api_fetch(page, "PATCH", f"/api/parent/profiles/{pid}/settings?parent_token={quote(token3)}", {"daily_limit_minutes": 1})
        assert patch["status"] == 200
        add = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 60})
        assert add["status"] == 200 and add["data"]["reached"] is True
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=15000)
        page.wait_for_timeout(350)
        assert page.locator("#rest-bobo .bobo").get_attribute("data-state") == "sleepy"
        shot(page, shots_dir, "testenv-13-rest.png")
        assert not page_errors, page_errors
    finally:
        close_page(page)
