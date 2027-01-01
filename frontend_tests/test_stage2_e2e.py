"""阶段 2 验收 E2E：真实 FastAPI + SQLite + Chromium。

覆盖：iPad 横屏 1024×768 / 竖屏 768×1024 全流程、四类正交主舞台、字幕独立不重刷、
真实答题落库与星星动效、换装配饰、算术锁家长看板与设置、护眼休息、刷新恢复、安全边界。
"""
from __future__ import annotations

import json
import re
import time

from conftest import (
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    db_rows,
    get_parent_token_via_api,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)


def wait_text(page, expected, timeout=6000):
    page.wait_for_function(
        "(expected) => window.__kidsIsland.getState().subtitle.text === expected",
        arg=expected,
        timeout=timeout,
    )


def wait_celebrate(page, n, timeout=6000):
    page.wait_for_function(
        "(n) => window.__kidsIsland.getState().rewards.celebrateCount >= n",
        arg=n,
        timeout=timeout,
    )


def tts_texts(page):
    return [item.get("text") for item in page.evaluate("window.__ttsLog || []")]


def test_landscape_full_flow(server, browser, shots_dir):
    assert not server["external"], "该用例需要本地独立数据库；测试环境请用 test_testenv_live.py"
    owner = "e2e-landscape"
    page = open_page(browser, server, 1024, 768, owner)
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 1024, 768, "横屏首页")
        assert get_state(page)["stage"]["kind"] == "companion"
        shot(page, shots_dir, "01-landscape-home.png")

        # 选课抽屉
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        assert page.locator(".lesson-card").count() >= 13  # 至少含 7 门阶段 2 课 + 6 门阶段 3 通用模板课（兼容模块化扩充关卡）
        shot(page, shots_dir, "02-landscape-lessons.png")

        # 1) template 主舞台（w01-math-count：正式 1～5 点数第 1 关，3 轮：2/4/5）
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-w01-math-count"]')
        page.click('[data-testid="lesson-w01-math-count"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        frame = active_frame(page, "[data-testid='choice-2']")
        page.wait_for_timeout(500)
        st = get_state(page)
        assert st["stage"]["kind"] == "template" and st["stage"]["template"] == "count_bond"
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        assert frame.locator(".item").count() == 2
        shot(page, shots_dir, "03-landscape-template.png")

        # 字幕独立更新：同一 iframe、同一 token、内部进度不变
        frame.evaluate("document.querySelectorAll('.item')[0].classList.add('lit'); window.__stageMarker = 'keep';")
        token_before = st["stage"]["token"]
        tts_before = len(tts_texts(page))
        resp = push_command(page, {"op": "subtitle.speak", "text": "字幕独立更新：我们一起来数蛋蛋吧！", "mood": "gentle"})
        assert resp["status"] == 200
        custom = "字幕独立更新：我们一起来数蛋蛋吧！"
        wait_text(page, custom)
        st2 = get_state(page)
        assert st2["stage"]["token"] == token_before
        assert frame.evaluate("window.__stageMarker") == "keep"
        assert frame.locator(".item.lit").count() == 1
        assert get_state(page)["subtitle"]["mood"] == "gentle"
        tts_log = page.evaluate("window.__ttsLog || []")
        assert len(tts_log) > tts_before and any(x.get("text") == custom and "zh" in (x.get("lang") or "").lower() for x in tts_log), tts_log
        shot(page, shots_dir, "04-landscape-subtitle-independent.png")

        # stage.act 局部联动：高亮 2 个蛋，不重载 iframe
        resp = push_command(page, {"op": "stage.act", "action": "highlight_steps", "payload": {"steps": [1, 2]}})
        assert resp["status"] == 200
        page.wait_for_timeout(1200)
        assert frame.locator(".item.lit").count() == 2
        assert get_state(page)["stage"]["token"] == token_before
        shot(page, shots_dir, "05-landscape-stage-act.png")

        # 答题（3 轮全对 = 100 分 3 星）→ 落库 + 星星飞罐 + 礼花
        frame.locator('[data-testid="choice-2"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame.locator('[data-testid="choice-4"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame.locator('[data-testid="choice-5"]').click()
        try:
            page.wait_for_selector("#reward-pop.show", timeout=6000)
        except Exception:
            print("REWARD_DEBUG state=", get_state(page))
            print("REWARD_DEBUG emitted=", frame.evaluate("window.StageBridge && window.StageBridge._emitted"))
            print("REWARD_DEBUG correct=", frame.evaluate("document.querySelectorAll('.choice.correct').length"))
            print("REWARD_DEBUG logs=", getattr(page, "_kids_logs", [])[-15:])
            print("REWARD_DEBUG msgs=", page.evaluate("window.__msgLog"))
            raise
        page.wait_for_timeout(260)
        st = get_state(page)
        page.wait_for_function("document.querySelector('#toast') && document.querySelector('#toast').textContent.includes('太空盔')", timeout=4000)
        shot(page, shots_dir, "06-landscape-reward.png")
        pid = st["profileId"]
        assert st["stars"] == 3
        assert st["rewards"]["flyCount"] >= 3 and st["rewards"]["confettiRuns"] >= 1 and st["rewards"]["popVisible"]
        assert "space_helmet" in st["unlockedOutfits"]
        assert page.locator('[data-testid="star-count"]').inner_text() == "3"
        rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars, stars_awarded, wrong_count FROM results WHERE profile_id=? ORDER BY id", (pid,))
        # 注：此前调用了 stage.act(highlight_steps) 计 1 次引导提示（count_bond 记 96 分，仍为 0 错 3 星）
        assert rows == [{"lesson_id": "w01-math-count", "score": 96, "stars": 3, "stars_awarded": 3, "wrong_count": 0}]
        prof = db_rows(server["db_path"], "SELECT stars, unlocked_outfits FROM profiles WHERE id=?", (pid,))[0]
        assert prof["stars"] == 3 and "space_helmet" in json.loads(prof["unlocked_outfits"])

        # 2) html 主舞台：通过 stage.show(kind=html) 推安全沙箱微课，答错一次再答对（score 82 → 2 星，验证 wrong_count / 识字记账）
        html_stage_doc = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>沙箱互动微课</title></head>
        <body style="margin:0;display:flex;flex-direction:column;align-items:center;justify-content:center;height:100vh;gap:14px;background:#fff8e6;font-family:sans-serif">
          <div data-testid="html-prompt">点一点星星通关</div>
          <div>
            <button type="button" data-testid="html-wrong">干扰项</button>
            <button type="button" data-testid="html-right">正确项</button>
          </div>
          <script>
            var wrong = 0;
            document.querySelector('[data-testid="html-wrong"]').addEventListener('click', function(){
              wrong += 1;
              window.StageBridge.emit('stage.wrong', {selected: 'x', expected: 'ok', consecutive_wrong: wrong});
            });
            document.querySelector('[data-testid="html-right"]').addEventListener('click', function(){
              window.StageBridge.emit('lesson.result', {lesson_id: 'adhoc-stage2-html', domain: 'literacy', score: 82, attempts: wrong + 1, wrong_count: wrong, hints_used: 0, duration_sec: 3, learned_chars: ['山', '日', '月'], wrong_details: []});
            });
            window.StageBridge.emit('stage.ready', {template: 'adhoc_html'});
          </script>
        </body></html>"""
        assert push_command(page, {"op": "stage.show", "kind": "html", "html": html_stage_doc, "caption": "沙箱互动微课"})["status"] == 200
        page.wait_for_selector('[data-testid="stage-iframe"][data-kind="html"]', timeout=6000)
        frame = active_frame(page, '[data-testid="html-right"]')
        page.wait_for_timeout(350)
        assert get_state(page)["stage"]["kind"] == "html"
        shot(page, shots_dir, "07-landscape-html.png")
        frame.locator('[data-testid="html-wrong"]').click()
        page.wait_for_timeout(300)
        frame.locator('[data-testid="html-right"]').click()
        page.wait_for_timeout(500)
        shot(page, shots_dir, "08-landscape-html-reward.png")
        # 目标 #714 默认清零安全阀：AI/自定义 HTML 沙箱默认 0 星且不污染识字与统计
        st_html = get_state(page)
        assert st_html["stars"] == 3 and st_html["gameSession"]["taintedByAi"] is True
        rows_html = db_rows(server["db_path"], "SELECT lesson_id, score, stars, stars_awarded, wrong_count, tainted_by_ai FROM results WHERE profile_id=? ORDER BY id", (pid,))
        assert rows_html[-1] == {"lesson_id": "ai-custom-html", "score": 82, "stars": 2, "stars_awarded": 0, "wrong_count": 1, "tainted_by_ai": 1}

        # 再通过真实内置识字课结算（score 82, wrong 1 → +2 星至 5 星、识字 3 字），供后续换装间与家长看板全量核验
        lit_res = api_fetch(page, "POST", f"/api/profiles/{pid}/lesson-result", {
            "lesson_id": "sample-literacy-1", "pack_id": "sample", "domain": "literacy", "template": "flash_card",
            "score": 82, "attempts": 2, "wrong_count": 1, "hints_used": 0, "duration_sec": 12,
            "learned_chars": ["山", "日", "月"], "wrong_details": [],
        })
        assert lit_res["status"] == 200 and lit_res["data"]["stars_awarded"] == 2 and lit_res["data"]["total_stars"] == 5
        assert push_command(page, {"op": "stars.sync", "awarded": 2, "total_stars": 5, "daily_earned": 5, "daily_limit": 15, "new_outfits": lit_res["data"]["new_outfits"]})["status"] == 200
        page.wait_for_function("window.__kidsIsland.getState().stars === 5", timeout=6000)
        hanzi = db_rows(server["db_path"], "SELECT hanzi FROM known_hanzi WHERE profile_id=? ORDER BY hanzi", (pid,))
        assert [r["hanzi"] for r in hanzi] == ["山", "日", "月"]

        # 3) image 主舞台 + 课程 audio_url 真实播放 + 缩放 + 独立字幕
        open_lesson(page, "w04-literacy-chart", '[data-testid="image-stage"]')
        assert push_command(page, {"op": "subtitle.speak", "text": "欢迎来到启蒙岛看象形字图卡！", "audio_url": "/courses/island/audio/welcome.wav", "mood": "happy"})["status"] == 200
        page.wait_for_function("window.__kidsIsland.getState().subtitle.audioPlays >= 1", timeout=5000)
        st = get_state(page)
        assert st["stage"]["kind"] == "image"
        assert st["subtitle"]["source"] == "audio_file" and st["subtitle"]["mode"] == "audio"
        audio_calls = page.evaluate("window.__audioCalls || []")
        assert any("/courses/island/audio/welcome.wav" in c["src"] for c in audio_calls), audio_calls
        page.wait_for_timeout(200)
        shot(page, shots_dir, "09-landscape-image.png")
        page.click('[data-testid="zoom-in"]')
        page.wait_for_timeout(280)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        page.evaluate("document.querySelector('[data-testid=stage-image]').__imgMark = 'keep'")
        token_before = st["stage"]["token"]
        tts_before = len(tts_texts(page))
        custom2 = "图片不刷新，字幕单独换新。"
        assert push_command(page, {"op": "subtitle.speak", "text": custom2, "mood": "gentle"})["status"] == 200
        wait_text(page, custom2)
        page.wait_for_timeout(200)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        assert page.evaluate("document.querySelector('[data-testid=stage-image]').__imgMark") == "keep"
        assert get_state(page)["stage"]["token"] == token_before
        assert custom2 in tts_texts(page)[tts_before:] or any(x.get("text") == custom2 for x in page.evaluate("window.__ttsLog"))
        shot(page, shots_dir, "10-landscape-image-subtitle.png")

        # 4) video 主舞台：真实播放；播放时自动静音旁白；字幕更新不打断视频
        open_lesson(page, "w01-science-video", '[data-testid="video-stage"]')
        video = page.locator('[data-testid="stage-video"]')
        page.wait_for_function("() => { const v=document.querySelector('[data-testid=stage-video]'); return v && v.readyState >= 2 && v.duration > 1; }", timeout=8000)
        if video.evaluate("v => v.paused"):
            page.click('[data-testid="video-bigplay"]')
        page.wait_for_function("() => { const v=document.querySelector('[data-testid=stage-video]'); return v && !v.paused && v.currentTime > 0.25; }", timeout=6000)
        st = get_state(page)
        assert st["stage"]["kind"] == "video" and st["subtitle"]["videoPlaying"] is True
        assert st["subtitle"]["speaking"] is False
        assert page.locator('[data-testid="audio-status"]').inner_text().find("旁白静音") >= 0
        video_custom = "视频里的小花慢慢开放，我们安安静静看一会儿吧。"
        t_before = video.evaluate("v => v.currentTime")
        assert push_command(page, {"op": "subtitle.speak", "text": video_custom, "mood": "calm"})["status"] == 200
        wait_text(page, video_custom)
        page.wait_for_timeout(450)
        vnow = video.evaluate("v => ({paused: v.paused, ct: v.currentTime})")
        assert not vnow["paused"] and vnow["ct"] > t_before
        st = get_state(page)
        assert st["subtitle"]["videoPlaying"] is True and st["subtitle"]["speaking"] is False and st["subtitle"]["mode"] == "video-muted"
        shot(page, shots_dir, "11-landscape-video.png")
        tts_before = len(tts_texts(page))
        page.click('[data-testid="video-toggle"]')
        page.wait_for_timeout(350)
        assert video.evaluate("v => v.paused")
        assert get_state(page)["subtitle"]["videoPlaying"] is False
        page.wait_for_timeout(400)
        assert any(x.get("text") == video_custom for x in page.evaluate("window.__ttsLog")[tts_before:]) or any(
            x.get("text") == video_custom for x in page.evaluate("window.__ttsLog")
        )

        # 5) companion 主舞台：波波呼吸/点击开心
        assert push_command(page, {"op": "stage.show", "kind": "companion", "scene": "dino_valley"})["status"] == 200
        page.wait_for_selector('[data-testid="companion-bobo"]', timeout=10000)
        page.wait_for_timeout(500)
        st = get_state(page)
        assert st["stage"]["kind"] == "companion" and st["stage"]["scene"] == "dino_valley"
        assert st["stage"]["bobo"]["state"] == "idle"
        page.click('[data-testid="companion-bobo"]')
        page.wait_for_function("window.__kidsIsland.getState().stage.bobo.state === 'happy'", timeout=2500)
        page.wait_for_timeout(150)
        shot(page, shots_dir, "12-landscape-companion.png")

        # 星星换装间：解锁判断 + 穿戴同步到主舞台波波
        page.click('[data-testid="star-jar"]')
        page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])')
        page.wait_for_timeout(450)
        unlocked = {e.get_attribute("data-outfit-id"): e.get_attribute("data-unlocked") for e in page.locator(".outfit-card").all()}
        assert unlocked == {
            "none": "true", "dino_hat": "true", "space_helmet": "true",
            "magic_hat": "true", "doctor_glasses": "true", "crown": "false",
        }, unlocked
        shot(page, shots_dir, "13-landscape-dress.png")
        page.click('[data-testid="outfit-space_helmet"]')
        page.wait_for_timeout(320)
        assert get_state(page)["selectedOutfit"] == "space_helmet"
        assert "太空盔" in page.locator('[data-testid="dress-current"]').inner_text()
        assert page.locator('[data-testid="dress-preview"] .bobo').get_attribute("class").find("outfit-space_helmet") >= 0
        shot(page, shots_dir, "14-landscape-dress-equipped.png")
        page.click('[data-testid="close-dress"]')
        page.wait_for_timeout(250)
        assert get_state(page)["stage"]["bobo"]["outfit"] == "space_helmet"

        # 家长算术锁：答错拒绝 → 答对进入
        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-question"]')
        page.wait_for_function("document.querySelector('[data-testid=parent-question]').textContent.includes('×')", timeout=4000)
        question = page.locator('[data-testid="parent-question"]').inner_text()
        for digit in ("9", "9", "9"):
            page.click(f'[data-testid="keypad-{digit}"]')
        page.click('[data-testid="keypad-ok"]')
        page.wait_for_function("document.querySelector('[data-testid=parent-error]').textContent.includes('答案不对')", timeout=4000)
        assert page.locator('[data-testid="parent-lock-layer"]').is_visible()
        shot(page, shots_dir, "15-landscape-parent-lock.png")
        a, b = [int(x) for x in re.findall(r"\d+", question)[:2]]
        page.fill('[data-testid="parent-answer"]', str(a * b))
        page.click('[data-testid="keypad-ok"]')
        page.wait_for_selector('[data-testid="kpi-stars"]', timeout=8000)
        page.wait_for_timeout(350)
        shot(page, shots_dir, "16-landscape-parent.png")
        assert page.locator('[data-testid="kpi-stars"] b').inner_text() == "5"
        assert page.locator('[data-testid="kpi-results"] b').inner_text() == "2"
        assert page.locator('[data-testid="kpi-cleared"] b').inner_text() == "2"
        assert page.locator('[data-testid="kpi-hanzi"] b').inner_text() == "3"
        # 后端 API 真实统计与界面一致
        token = get_parent_token_via_api(page)
        rep = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report", token=token)
        assert rep["status"] == 200
        rdata = rep["data"]
        assert rdata["stats"]["summary"]["total_stars"] == 5
        assert rdata["stats"]["summary"]["results"] == 2
        assert rdata["stats"]["summary"]["lessons_cleared"] == 2
        assert rdata["stats"]["summary"]["known_hanzi"] == 3
        doms = {d["domain"]: d for d in rdata["stats"]["domains"]}
        assert abs(doms["math"]["accuracy"] - 0.96) < 0.001 and doms["literacy"]["accuracy"] == 0.82
        assert abs(float(cell_accuracy(page, "math")) - 0.96) < 0.001
        assert abs(float(cell_accuracy(page, "literacy")) - 0.82) < 0.001
        today = rdata["playtime"]["day"]
        daily_today = [d for d in rdata["stats"]["daily"] if d["day"] == today][0]["play_seconds"]
        dom_daily = int(page.locator(f'[data-testid="daily-{today}"]').get_attribute("data-play-seconds"))
        # 心跳每 5 秒可能让刚拉取的 API 比面板渲染时多 5 秒，允许这一次心跳的差值
        assert 0 <= daily_today - dom_daily <= 10, (dom_daily, daily_today)
        # 令牌只在内存，不落入 Web Storage / cookie
        leak = page.evaluate(
            """(tok) => ({
                ls: Object.entries(localStorage).map(([k, v]) => k + '=' + v).join(';'),
                ss: Object.entries(sessionStorage).map(([k, v]) => k + '=' + v).join(';'),
                cookie: document.cookie,
                state: JSON.stringify(window.__kidsIsland.getState()),
            })""",
            token,
        )
        assert token not in leak["ls"] and token not in leak["ss"] and token not in leak["cookie"] and token not in leak["state"]

        # 护眼时长与家长叮嘱保存（切到「护眼与设置」Tab）
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-limit"]:visible', timeout=5000)
        page.fill('[data-testid="parent-limit"]', "1")
        page.select_option('[data-testid="parent-difficulty"]', "easy")
        page.fill('[data-testid="parent-note"]', "今天真棒，记得多喝水！")
        page.click('[data-testid="parent-save"]')
        page.wait_for_function("document.querySelector('[data-testid=parent-save-status]').textContent.includes('已保存')", timeout=5000)
        shot(page, shots_dir, "17-landscape-parent-settings.png")
        token2 = get_parent_token_via_api(page)
        rep2 = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report", token=token2)
        assert rep2["data"]["profile"]["daily_limit_minutes"] == 1
        assert rep2["data"]["profile"]["difficulty"] == "easy"
        assert rep2["data"]["profile"]["parent_note"] == "今天真棒，记得多喝水！"
        prof = db_rows(server["db_path"], "SELECT daily_limit_minutes, difficulty, parent_note FROM profiles WHERE id=?", (pid,))[0]
        assert prof == {"daily_limit_minutes": 1, "difficulty": "easy", "parent_note": "今天真棒，记得多喝水！"}
        page.click('[data-testid="close-parent"]')
        page.wait_for_timeout(250)

        # 护眼到点：服务端累计 60 秒 + 前端真实心跳越过 1 分钟上限 → 弹出困倦休息界面
        add = api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 60})
        assert add["status"] == 200 and add["data"]["reached"] is True
        page.wait_for_selector('[data-testid="rest-screen"]:not([hidden])', timeout=15000)
        page.wait_for_timeout(350)
        st = get_state(page)
        assert st["restOpen"] is True
        assert st["stage"]["kind"] == "companion" and st["stage"]["scene"] == "dino_valley"
        assert page.locator("#rest-bobo .bobo").get_attribute("data-state") == "sleepy"
        countdown1 = page.locator('[data-testid="rest-countdown"]').inner_text()
        assert re.search(r"休息倒计时 \d+ 秒", countdown1)
        shot(page, shots_dir, "18-landscape-rest.png")
        page.wait_for_timeout(1200)
        countdown2 = page.locator('[data-testid="rest-countdown"]').inner_text()
        assert countdown1 != countdown2
        box = page.locator('[data-testid="rest-screen"]').bounding_box()
        assert box["width"] >= 1024 and box["height"] >= 768
        assert_layout(page, 1024, 768, "横屏休息层")
        assert not page_errors, page_errors
    finally:
        close_page(page)


def cell_accuracy(page, domain):
    return page.locator(f'[data-testid="domain-{domain}"]').get_attribute("data-accuracy")


def test_portrait_full_flow(server, browser, shots_dir):
    assert not server["external"], "该用例需要本地独立数据库；测试环境请用 test_testenv_live.py"
    owner = "e2e-portrait"
    page = open_page(browser, server, 768, 1024, owner)
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 768, 1024, "竖屏首页")
        shot(page, shots_dir, "portrait-01-home.png")

        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        shot(page, shots_dir, "portrait-02-lessons.png")

        # template（w01-math-count）→ 全对 3 星
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-w01-math-count"]')
        page.click('[data-testid="lesson-w01-math-count"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        frame = active_frame(page, '[data-testid="choice-2"]')
        page.wait_for_timeout(500)
        assert get_state(page)["stage"]["template"] == "count_bond"
        shot(page, shots_dir, "portrait-03-template.png")
        frame.evaluate("window.__mark = 'keep'")
        token_before = get_state(page)["stage"]["token"]
        sub = "竖屏里字幕也能独立更新，不动小星星游戏。"
        assert push_command(page, {"op": "subtitle.speak", "text": sub, "mood": "happy"})["status"] == 200
        wait_text(page, sub)
        assert frame.evaluate("window.__mark") == "keep" and get_state(page)["stage"]["token"] == token_before
        frame.locator('[data-testid="choice-2"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame.locator('[data-testid="choice-4"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame.locator('[data-testid="choice-5"]').click()
        wait_celebrate(page, 1)
        page.wait_for_timeout(260)
        shot(page, shots_dir, "portrait-04-reward.png")
        st = get_state(page)
        pid = st["profileId"]
        assert st["stars"] == 3
        rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars FROM results WHERE profile_id=? ORDER BY id", (pid,))
        assert rows == [{"lesson_id": "w01-math-count", "score": 100, "stars": 3}]

        # html 主舞台
        portrait_html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>竖屏沙箱微课</title></head>
        <body style="margin:0;display:flex;align-items:center;justify-content:center;height:100vh;background:#fff8e6;font-family:sans-serif">
          <button type="button" data-testid="portrait-html-go">完成竖屏微课</button>
          <script>
            document.querySelector('[data-testid="portrait-html-go"]').addEventListener('click', function(){
              window.StageBridge.emit('lesson.result', {lesson_id: 'adhoc-portrait-html', domain: 'literacy', score: 100, attempts: 1, wrong_count: 0, hints_used: 0, duration_sec: 2, learned_chars: ['山', '日', '月'], wrong_details: []});
            });
            window.StageBridge.emit('stage.ready', {template: 'adhoc_html'});
          </script>
        </body></html>"""
        assert push_command(page, {"op": "stage.show", "kind": "html", "html": portrait_html, "caption": "竖屏沙箱微课"})["status"] == 200
        page.wait_for_selector('[data-testid="stage-iframe"][data-kind="html"]', timeout=6000)
        frame = active_frame(page, '[data-testid="portrait-html-go"]')
        page.wait_for_timeout(350)
        shot(page, shots_dir, "portrait-05-html.png")
        frame.locator('[data-testid="portrait-html-go"]').click()
        page.wait_for_timeout(500)
        # 目标 #714 默认清零安全阀：自定义 HTML 沙箱默认 0 星不直刷
        assert get_state(page)["stars"] == 3 and get_state(page)["gameSession"]["taintedByAi"] is True
        # 再通过真实内置识字课结算（+3 星至 6 星、识字 3 字），用于后续 6 星解锁小皇冠配饰与家长看板核验
        lit_p = api_fetch(page, "POST", f"/api/profiles/{pid}/lesson-result", {
            "lesson_id": "sample-literacy-1", "pack_id": "sample", "domain": "literacy", "template": "flash_card",
            "score": 100, "attempts": 1, "wrong_count": 0, "hints_used": 0, "duration_sec": 12,
            "learned_chars": ["山", "日", "月"], "wrong_details": [],
        })
        assert lit_p["status"] == 200 and lit_p["data"]["stars_awarded"] == 3 and lit_p["data"]["total_stars"] == 6
        assert push_command(page, {"op": "stars.sync", "awarded": 3, "total_stars": 6, "daily_earned": 6, "daily_limit": 15, "new_outfits": lit_p["data"]["new_outfits"]})["status"] == 200
        page.wait_for_function("window.__kidsIsland.getState().stars === 6", timeout=6000)
        assert get_state(page)["stars"] == 6

        # image 主舞台
        open_lesson(page, "w04-literacy-chart", '[data-testid="image-stage"]')
        page.wait_for_timeout(450)
        shot(page, shots_dir, "portrait-06-image.png")
        page.click('[data-testid="zoom-in"]')
        page.wait_for_timeout(280)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        page.evaluate("document.querySelector('[data-testid=stage-image]').__mark = 'keep'")
        sub2 = "竖屏图片上换一句新字幕。"
        assert push_command(page, {"op": "subtitle.speak", "text": sub2, "mood": "gentle"})["status"] == 200
        wait_text(page, sub2)
        assert page.get_attribute('[data-testid="image-stage"]', "data-zoom") == "1.40"
        assert page.evaluate("document.querySelector('[data-testid=stage-image]').__mark") == "keep"

        # video 主舞台
        open_lesson(page, "w01-science-video", '[data-testid="video-stage"]')
        page.wait_for_function("() => { const v=document.querySelector('[data-testid=stage-video]'); return v && v.readyState >= 2 && v.duration > 1; }", timeout=8000)
        if page.locator('[data-testid="stage-video"]').evaluate("v => v.paused"):
            page.click('[data-testid="video-bigplay"]')
        page.wait_for_function("() => { const v=document.querySelector('[data-testid=stage-video]'); return v && !v.paused && v.currentTime > 0.2; }", timeout=6000)
        st = get_state(page)
        assert st["stage"]["kind"] == "video" and st["subtitle"]["videoPlaying"] is True and st["subtitle"]["speaking"] is False
        shot(page, shots_dir, "portrait-07-video.png")

        # companion 主舞台 + 点击反应
        assert push_command(page, {"op": "stage.show", "kind": "companion", "scene": "dino_valley"})["status"] == 200
        page.wait_for_selector('[data-testid="companion-bobo"]', timeout=10000)
        page.wait_for_timeout(450)
        shot(page, shots_dir, "portrait-08-companion.png")
        page.click('[data-testid="companion-bobo"]')
        page.wait_for_function("window.__kidsIsland.getState().stage.bobo.state === 'happy'", timeout=2500)

        # 6 颗星解锁全部 5 个配饰：给小皇冠并同步主舞台
        page.click('[data-testid="star-jar"]')
        page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])')
        page.wait_for_timeout(450)
        unlocked = {e.get_attribute("data-outfit-id"): e.get_attribute("data-unlocked") for e in page.locator(".outfit-card").all()}
        assert all(v == "true" for v in unlocked.values()), unlocked
        page.click('[data-testid="outfit-crown"]')
        page.wait_for_timeout(320)
        assert get_state(page)["selectedOutfit"] == "crown"
        shot(page, shots_dir, "portrait-09-dress-crown.png")
        page.click('[data-testid="close-dress"]')
        page.wait_for_timeout(250)
        assert get_state(page)["stage"]["bobo"]["outfit"] == "crown"

        # 家长看板（算术锁 + 真实统计 + 保存）
        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-question"]')
        page.wait_for_function("document.querySelector('[data-testid=parent-question]').textContent.includes('×')", timeout=4000)
        q = page.locator('[data-testid="parent-question"]').inner_text()
        a, b = [int(x) for x in re.findall(r"\d+", q)[:2]]
        for ch in str(a * b):
            page.click(f'[data-testid="keypad-{ch}"]')
        page.click('[data-testid="keypad-ok"]')
        page.wait_for_selector('[data-testid="kpi-stars"]', timeout=8000)
        page.wait_for_timeout(350)
        assert page.locator('[data-testid="kpi-stars"] b').inner_text() == "6"
        assert page.locator('[data-testid="kpi-results"] b').inner_text() == "2"
        assert page.locator('[data-testid="kpi-cleared"] b').inner_text() == "2"
        assert page.locator('[data-testid="kpi-hanzi"] b').inner_text() == "3"
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-limit"]:visible', timeout=5000)
        page.fill('[data-testid="parent-limit"]', "30")
        page.fill('[data-testid="parent-note"]', "竖屏测试叮嘱：吃完饭再玩哦")
        page.click('[data-testid="parent-save"]')
        page.wait_for_function("document.querySelector('[data-testid=parent-save-status]').textContent.includes('已保存')", timeout=5000)
        shot(page, shots_dir, "portrait-10-parent.png")
        token = get_parent_token_via_api(page)
        rep = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report", token=token)
        assert rep["data"]["profile"]["daily_limit_minutes"] == 30
        assert rep["data"]["profile"]["parent_note"] == "竖屏测试叮嘱：吃完饭再玩哦"
        page.click('[data-testid="close-parent"]')
        page.wait_for_timeout(250)
        assert_layout(page, 768, 1024, "竖屏结束状态")
        rows = db_rows(server["db_path"], "SELECT COUNT(*) AS n FROM results WHERE profile_id=? AND tainted_by_ai=0", (pid,))[0]
        assert rows["n"] == 2
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_polling_fallback_without_sse(server, browser, shots_dir):
    """平台站点代理会缓冲 SSE：即使 SSE 完全不可用，轮询 /stage/events 也必须送达字幕与 stage.act。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "e2e-polling")
    page.route("**/api/profiles/*/stage/stream*", lambda route: route.abort())
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "w01-math-count", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="choice-2"]')
        page.wait_for_timeout(300)
        frame.evaluate("window.__mark = 'keep'")
        token_before = get_state(page)["stage"]["token"]
        custom = "轮询兜底：没有 SSE 也能更新字幕。"
        assert push_command(page, {"op": "subtitle.speak", "text": custom, "mood": "gentle"})["status"] == 200
        wait_text(page, custom, timeout=6500)
        assert frame.evaluate("window.__mark") == "keep" and get_state(page)["stage"]["token"] == token_before
        assert push_command(page, {"op": "stage.act", "action": "highlight_steps", "payload": {"steps": [1, 2]}})["status"] == 200
        deadline = time.time() + 6.5
        while time.time() < deadline and frame.locator(".item.lit").count() < 2:
            page.wait_for_timeout(200)
        assert frame.locator(".item.lit").count() == 2
        assert get_state(page)["stage"]["token"] == token_before
    finally:
        close_page(page)


def test_reload_restores_stage_profile_and_outfit(server, browser, shots_dir):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "e2e-reload")
    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "w01-math-count", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="choice-2"]')
        frame.locator('[data-testid="choice-2"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        frame.locator('[data-testid="choice-4"]').click()
        frame.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        frame.locator('[data-testid="choice-5"]').click()
        wait_celebrate(page, 1)
        st = get_state(page)
        pid = st["profileId"]
        assert st["stars"] == 3
        page.click('[data-testid="star-jar"]')
        page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        page.click('[data-testid="outfit-space_helmet"]')
        page.wait_for_timeout(250)
        page.click('[data-testid="close-dress"]')
        page.wait_for_timeout(200)

        open_lesson(page, "w04-literacy-chart", '[data-testid="image-stage"]')
        page.wait_for_timeout(350)
        saved_subtitle = "记住这一句彩虹字幕，刷新后还在。"
        assert push_command(page, {"op": "subtitle.speak", "text": saved_subtitle, "mood": "gentle"})["status"] == 200
        wait_text(page, saved_subtitle)
        page.wait_for_timeout(200)

        page.reload(wait_until="domcontentloaded", timeout=20000)
        page.wait_for_selector('body[data-ready="true"]', timeout=20000)
        page.wait_for_selector('[data-testid="image-stage"]', timeout=10000)
        wait_text(page, saved_subtitle)
        page.wait_for_timeout(400)
        st = get_state(page)
        assert st["stars"] == 3
        assert st["selectedOutfit"] == "space_helmet"
        assert st["stage"]["kind"] == "image"
        assert page.locator('[data-testid="star-count"]').inner_text() == "3"
        shot(page, shots_dir, "reload-restored.png")
        page.click('[data-testid="star-jar"]')
        page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])')
        page.wait_for_timeout(350)
        assert page.locator('[data-testid="outfit-space_helmet"]').get_attribute("data-equipped") == "true"
        assert "outfit-space_helmet" in page.locator('[data-testid="dress-preview"] .bobo').get_attribute("class")
        rows = db_rows(server["db_path"], "SELECT score, stars FROM results WHERE profile_id=?", (pid,))
        assert rows == [{"score": 100, "stars": 3}]
        # PWA：刷新后仍由 Service Worker 接管应用外壳
        page.wait_for_function("!!(navigator.serviceWorker && navigator.serviceWorker.controller)", timeout=8000)
    finally:
        close_page(page)


def test_security_sandbox_and_injection(server, browser, shots_dir):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "e2e-security")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        # 1) 模板 iframe 沙箱：只有 allow-scripts，没有 allow-same-origin
        open_lesson(page, "w01-math-count", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="choice-2"]')
        sandbox = page.get_attribute('[data-testid="stage-iframe"]', "sandbox")
        assert sandbox == "allow-scripts", sandbox
        parent_doc = frame.evaluate("(() => { try { return parent.document.title; } catch (e) { return 'blocked:' + e.name; } })()")
        assert parent_doc.startswith("blocked:") and "SecurityError" in parent_doc, parent_doc
        parent_storage = frame.evaluate("(() => { try { return parent.localStorage.length; } catch (e) { return 'blocked:' + e.name; } })()")
        assert str(parent_storage).startswith("blocked:"), parent_storage
        bad_fetch = frame.evaluate("""async () => {
            try { const r = await fetch('/api/profiles'); return 'read:' + r.status + ':' + (await r.text()).slice(0, 20); }
            catch (e) { return 'blocked:' + e.name; }
        }""")
        assert bad_fetch.startswith("blocked:"), bad_fetch

        # 2) 注入恶意 HTML 指令：脚本可在沙箱内运行，但不能触碰父页面
        evil = (
            "<h1 id='evil-title'>沙箱内标题</h1>"
            "<script>try{parent.__stageXss=1}catch(e){document.title='blocked-'+e.name}</script>"
            "<img src='x' onerror=\"try{parent.__stageXss=2}catch(e){}\">"
        )
        assert push_command(page, {"op": "stage.show", "kind": "html", "html": evil})["status"] == 200
        evil_frame = active_frame(page, "#evil-title")
        evil_frame.wait_for_timeout(300)
        assert "SecurityError" in evil_frame.evaluate("document.title")
        assert page.evaluate("window.__stageXss") is None
        assert page.locator('[data-testid="child-name"]').inner_text() == "小探险家"

        # 3) 字幕 HTML 注入被当纯文本渲染
        raw = "<img src=x onerror=\"window.__subXss=1\"> 你好呀"
        assert push_command(page, {"op": "subtitle.speak", "text": raw})["status"] == 200
        wait_text(page, raw)
        assert page.locator('[data-testid="subtitle-text"] img').count() == 0
        assert page.evaluate("window.__subXss") is None
        assert page.locator('[data-testid="subtitle-text"]').inner_text() == raw

        # 4) 非法媒体地址被拒绝（不执行 javascript:）
        assert push_command(page, {"op": "stage.show", "kind": "image", "src": "javascript:window.parent.__imgXss=1"})["status"] == 200
        page.wait_for_selector('[data-testid="stage-error"]', timeout=5000)
        assert page.evaluate("window.__imgXss") is None

        # 5) 家长看板未解锁 / 答错一律 403
        st = get_state(page)
        pid = st["profileId"]
        r = api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report")
        assert r["status"] == 403
        ch = api_fetch(page, "POST", "/api/parent/challenge")
        assert ch["status"] == 200
        a, b = [int(x) for x in ch["data"]["question"].split("=")[0].split("×")]
        wrong = api_fetch(page, "POST", "/api/parent/unlock", {"challenge": ch["data"]["challenge"], "answer": a * b + 1})
        assert wrong["status"] == 403
        right = api_fetch(page, "POST", "/api/parent/unlock", {"challenge": ch["data"]["challenge"], "answer": a * b})
        assert right["status"] == 200
        token = right["data"]["parent_token"]
        assert api_fetch(page, "GET", f"/api/parent/profiles/{pid}/report", token=token)["status"] == 200
        leak = page.evaluate(
            """(tok) => ({
                ls: JSON.stringify(localStorage), ss: JSON.stringify(sessionStorage),
                cookie: document.cookie, state: JSON.stringify(window.__kidsIsland.getState()),
            })""",
            token,
        )
        assert token not in leak["ls"] and token not in leak["ss"] and token not in leak["cookie"] and token not in leak["state"]

        # 6) 家长叮嘱存储型 XSS：落库后回显仍为纯文本
        xss_note = "<img src=x onerror=\"window.__noteXss=1\">记得多喝水"
        patched = api_fetch(page, "PATCH", f"/api/parent/profiles/{pid}/settings", {"parent_note": xss_note}, token=token)
        assert patched["status"] == 200
        page.click('[data-testid="open-parent"]')
        page.wait_for_selector('[data-testid="parent-question"]')
        page.wait_for_function("document.querySelector('[data-testid=parent-question]').textContent.includes('×')", timeout=4000)
        q = page.locator('[data-testid="parent-question"]').inner_text()
        nums = [int(x) for x in re.findall(r"\d+", q)[:2]]
        page.fill('[data-testid="parent-answer"]', str(nums[0] * nums[1]))
        page.click('[data-testid="keypad-ok"]')
        page.wait_for_selector('[data-testid="parent-tab-settings"]', timeout=8000)
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-note"]:visible', timeout=8000)
        page.wait_for_timeout(300)
        assert page.locator("#parent-body img").count() == 0
        assert page.locator('[data-testid="parent-note"]').input_value() == xss_note
        assert page.evaluate("window.__noteXss") is None
        shot(page, shots_dir, "security-parent-note-text.png")
        assert not page_errors, page_errors
    finally:
        close_page(page)


def test_layout_all_target_viewports(server, browser, shots_dir):
    assert not server["external"]
    for w, h in [(1024, 768), (1180, 820), (768, 1024), (1280, 800)]:
        page = open_page(browser, server, w, h, f"e2e-layout-{w}x{h}", device_scale_factor=1)
        try:
            goto_ready(page, server["base_url"])
            m = assert_layout(page, w, h, f"{w}x{h}")
            assert 0.80 <= m["stageRatio"] <= 0.94
            assert 0.04 <= m["railRatio"] <= 0.14
            if w == 1024:
                manifest = page.evaluate("fetch('/manifest.webmanifest').then(r => r.json())")
                assert manifest["display"] == "standalone" and manifest["name"] == "小小AI启蒙岛"
                assert any(i["sizes"] == "192x192" for i in manifest["icons"]) and any(i["sizes"] == "512x512" for i in manifest["icons"])
                sw = page.evaluate("navigator.serviceWorker.ready.then(r => ({active: !!r.active, scope: r.scope}))")
                assert sw["active"], sw
            if (w, h) == (1180, 820):
                shot(page, shots_dir, f"layout-{w}x{h}.png")
        finally:
            close_page(page)
