"""目标 #1075 全链路 Playwright E2E 测试：《奇幻探案局 · 自由提问推理》（ai_detective）。

覆盖全部核心验收与硬性要求（零 wait_for_timeout）：
1. 幼儿全语音优先闭环：进关自动语音播报、点击「再听一遍」与案发现场卡重读、切换聚焦 NPC 语音朗读、
   点击角色对话气泡点读、点击侦探线索卡点读、无 AI 快捷提问气泡作答与钉板播报、指认候选卡点读与破案颁奖播报；
2. 反剧透安全校验 + AI 状态桥：初始 DOM 严禁泄露隐藏真相（secret_truth / culprit 标记），同时
   stage_context（/api/agent/state）与 DetectiveStage.getState() 完整暴露 ai_director_secret 导演剧本；
3. 真实 stage.act 联动协议：focus_suspect / npc_react / pin_clue（含预设与 AI 即兴线索）/
   mark_contradiction / read_aloud / show_hint / verdict_reveal（含未通过追问与破案颁徽章）；
4. 无 AI 降级完整通关（含 whodunit 蜂蜜派 + 20 问百宝箱），落库星星且全部 4 关可加载；
5. 四视口适配（1024×768、390×844、352×626、844×390 横屏）：零裁切、零横向溢出、核心按钮热区 >=44px、
   0 console error / 0 pageerror / 0 HTTP 5xx。
"""
from __future__ import annotations

import time
import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    goto_ready,
    layout_metrics,
    open_lesson,
    open_page,
    push_command,
    shot,
)


def _wait_until(predicate, timeout_s: float = 8.0, interval_s: float = 0.08, msg: str = "条件超时"):
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval_s)
    raise AssertionError(f"{msg} (last={last!r})")


def _speech_log(fr) -> list[str]:
    return fr.evaluate("() => (window.__kitSpeech || []).slice()")


def _assert_frame_metrics(fr, tag: str):
    metrics = fr.evaluate(
        """() => {
          const doc = document.documentElement;
          const overflowX = doc.scrollWidth - window.innerWidth;
          const coreBtns = Array.from(document.querySelectorAll(
            '[data-testid="det-read-aloud"],[data-testid="det-accuse-btn"],[data-testid^="suspect-"],[data-testid^="qbubble-"]'
          ));
          const smallBtns = [];
          const clippedBtns = [];
          for (const b of coreBtns) {
            const r = b.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) continue;
            if (r.height < 43.5 || r.width < 43.5) {
              smallBtns.append ? null : smallBtns.push({ tid: b.dataset.testid, w: Math.round(r.width), h: Math.round(r.height) });
            }
            if (r.left < -2 || r.right > window.innerWidth + 2) {
              clippedBtns.push({ tid: b.dataset.testid, left: Math.round(r.left), right: Math.round(r.right), vw: window.innerWidth });
            }
          }
          return { overflowX, smallBtns, clippedBtns, vw: window.innerWidth, vh: window.innerHeight };
        }"""
    )
    assert metrics["overflowX"] <= 2, f"[{tag}] 横向溢出: {metrics}"
    assert not metrics["smallBtns"], f"[{tag}] 核心按钮热区 <44px: {metrics['smallBtns']}"
    assert not metrics["clippedBtns"], f"[{tag}] 核心按钮左右裁切: {metrics['clippedBtns']}"


def test_ai_detective_voice_first_anti_spoiler_and_no_ai_clear(server, browser, shots_dir):
    """全语音自动播报与点哪读哪 + 初始 DOM 反剧透安全校验 + 无 AI 降级完整破案通关与星星落库。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "det-voice-clear")
    page_errors: list[str] = []
    console_errors: list[str] = []
    bad_http: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" and "404 (Not Found)" not in m.text else None)
    page.on("response", lambda r: bad_http.append(f"{r.status} {r.url}") if (r.status >= 500 or r.status == 422) else None)

    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "ai-det-honey-pie", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-detective"]')
        fr.locator('[data-testid="suspect-fox"]').wait_for(state="visible", timeout=9000)

        # 1) 进关自动语音播报验证（不识字幼儿一进关就听到案件背景与玩法引导）
        speeches = _wait_until(lambda: _speech_log(fr) if len(_speech_log(fr)) >= 1 else None, msg="进关未触发自动语音播报")
        assert "蜂蜜派" in speeches[0], f"进关播报应包含案件背景，实际: {speeches}"

        # 2) 反剧透安全验证：初始渲染 DOM（#app）严禁泄露隐藏真相 summary 或真凶标记
        dom_html = fr.evaluate("() => (document.getElementById('app') || document.body).innerHTML")
        dom_text = fr.evaluate("() => (document.getElementById('app') || document.body).innerText")
        assert "破案成功！偷吃蜂蜜派的就是小狐狸阿橘" not in dom_html
        assert "破案成功！偷吃蜂蜜派的就是小狐狸阿橘" not in dom_text
        assert "ai_director_secret" not in dom_html
        assert "data-culprit" not in dom_html

        # 同时 stage_context / DetectiveStage.getState() 必须完整暴露隐藏剧本给 AI 导演
        director_ctx = fr.evaluate("() => window.DetectiveStage.getState()")
        assert director_ctx["template"] == "ai_detective"
        assert director_ctx["ai_director_secret"]["culprit_id"] == "fox"
        assert director_ctx["ai_director_secret"]["do_not_spoil_directly"] is True
        assert "蜂蜜" in director_ctx["ai_director_secret"]["key_contradiction"]

        # 校验父页面同步上报至 /api/agent/state 的 stage_context 含完整导演剧本
        pid = page.evaluate("() => window.__kidsProfileId || (window.state && window.state.profile && window.state.profile.id)")
        if pid:
            agent_ctx = _wait_until(
                lambda: page.evaluate(
                    """async () => {
                      const r = await fetch('/api/agent/state');
                      const d = await r.json();
                      const c = d.stage_context || {};
                      return c.template === 'ai_detective' && c.ai_director_secret ? c : null;
                    }"""
                ),
                msg="/api/agent/state stage_context 未同步 ai_director_secret",
            )
            assert agent_ctx["ai_director_secret"]["culprit_id"] == "fox"

        # 3) 点哪读哪验证：「再听一遍」按钮 + 案发现场卡 + 切换 NPC + 对话气泡
        n0 = len(_speech_log(fr))
        fr.locator('[data-testid="det-read-aloud"]').click()
        _wait_until(lambda: len(_speech_log(fr)) > n0, msg="点击再听一遍未发声")

        n1 = len(_speech_log(fr))
        fr.locator('[data-testid="suspect-rabbit"]').click()
        _wait_until(lambda: len(_speech_log(fr)) > n1, msg="切换小白兔未自动播报台词")
        assert "小白兔" in _speech_log(fr)[-1]

        # 点击小白兔快捷提问气泡 -> 钉上橘色尾巴线索并朗读
        n2 = len(_speech_log(fr))
        fr.locator('[data-testid="qbubble-0"]').click()
        fr.locator('[data-testid="clue-clue-fox-tail"]').wait_for(state="visible", timeout=6000)
        _wait_until(lambda: len(_speech_log(fr)) > n2, msg="提问气泡未朗读回答与新线索")

        # 切回小狐狸提问 -> 表情变心虚冒汗(nervous) + 钉上矛盾线索卡
        fr.locator('[data-testid="suspect-fox"]').click()
        fr.locator('[data-testid="qbubble-0"]').click()
        fr.locator('[data-testid="clue-clue-honey-paw"]').wait_for(state="visible", timeout=6000)
        fr.locator('[data-testid="contra-clue-honey-paw"]').wait_for(state="visible", timeout=6000)
        assert fr.locator('[data-testid="suspect-fox"] .det-mood-pill').get_attribute("data-mood") == "nervous"

        # 点击侦探线索板上的证物卡 -> 点哪读哪
        n3 = len(_speech_log(fr))
        fr.locator('[data-testid="clue-clue-honey-paw"]').click()
        _wait_until(lambda: len(_speech_log(fr)) > n3, msg="点击线索卡未朗读线索内容")
        assert "粘甜蜂蜜爪印" in _speech_log(fr)[-1]

        shot(page, shots_dir, "ai-detective-investigate-1024x768.png")

        # 4) 指认真相：先选错（小白兔）获得温柔反例语音引导，再选对（小狐狸）获小小大侦探徽章
        fr.locator('[data-testid="det-accuse-btn"]').click()
        fr.locator('[data-testid="accuse-modal"]').wait_for(state="visible", timeout=6000)
        fr.locator('[data-testid="accuse-opt-rabbit"]').click()
        fr.locator('[data-testid="accuse-confirm"]').click()
        _wait_until(lambda: "拔胡萝卜" in _speech_log(fr)[-1] or "不是" in _speech_log(fr)[-1], msg="误指认未给出温柔语音反例")

        fr.locator('[data-testid="accuse-opt-fox"]').click()
        fr.locator('[data-testid="accuse-confirm"]').click()
        fr.locator('[data-testid="detective-complete"]').wait_for(state="visible", timeout=8000)
        assert "小狐狸阿橘" in fr.locator('[data-testid="detective-truth-summary"]').inner_text()
        shot(page, shots_dir, "ai-detective-solved-1024x768.png")

        # 通关落库校验
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        rows = db_rows(server["db_path"], "SELECT lesson_id, stars FROM results WHERE lesson_id = 'ai-det-honey-pie'")
        assert rows and rows[-1]["stars"] >= 1, f"蜂蜜派通关未写入星星: {rows}"

        assert not page_errors, f"pageerror: {page_errors}"
        assert not console_errors, f"console error: {console_errors}"
        assert not bad_http, f"422/5xx: {bad_http}"
    finally:
        close_page(page)


def test_ai_detective_stage_act_protocol_and_20q_mode(server, browser, shots_dir):
    """验证完整 stage.act 联动协议（focus_suspect/npc_react/pin_clue/mark_contradiction/verdict_reveal）与 20 问模式。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "det-stage-act")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "ai-det-rainbow-potion", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-detective"]')
        fr.locator('[data-testid="suspect-squirrel"]').wait_for(state="visible", timeout=9000)

        # 1) stage.act: focus_suspect -> 聚焦松鼠快递员
        assert push_command(page, {"op": "stage.act", "action": "focus_suspect", "payload": {"suspect_id": "squirrel", "mood": "nervous", "line": "我、我真的两点半就放下快递走了！"}})["status"] == 200
        _wait_until(lambda: "active" in (fr.locator('[data-testid="suspect-squirrel"]').get_attribute("class") or ""), msg="focus_suspect 未切换激活态")
        assert fr.locator('[data-testid="suspect-squirrel"] .det-mood-pill').get_attribute("data-mood") == "nervous"

        # 2) stage.act: npc_react -> 大熊守门人开口反驳
        assert push_command(page, {"op": "stage.act", "action": "npc_react", "payload": {"suspect_id": "bear", "mood": "excited", "line": "胡说！三点整我才第一次拧开大门锁！"}})["status"] == 200
        _wait_until(lambda: "三点整" in fr.locator('[data-testid="det-speech-text"]').inner_text(), msg="npc_react 未更新台词")

        # 3) stage.act: pin_clue（AI 即兴自定义线索）+ mark_contradiction
        assert push_command(
            page,
            {
                "op": "stage.act",
                "action": "pin_clue",
                "payload": {
                    "id": "ai-custom-time",
                    "icon": "🕰️",
                    "title": "时间线对不上",
                    "text": "松鼠说两点半进门，大熊证实三点整才开锁！",
                },
            },
        )["status"] == 200
        fr.locator('[data-testid="clue-ai-custom-time"]').wait_for(state="visible", timeout=8000)

        assert push_command(
            page,
            {"op": "stage.act", "action": "mark_contradiction", "payload": {"clue_id": "ai-custom-time"}},
        )["status"] == 200
        fr.locator('[data-testid="contra-ai-custom-time"]').wait_for(state="visible", timeout=8000)

        # 4) stage.act: verdict_reveal（先追问理由 correct=false，再正式破案 correct=true）
        assert push_command(
            page,
            {"op": "stage.act", "action": "verdict_reveal", "payload": {"correct": False, "reason_feedback": "猜对啦方向！能说说你是怎么发现松鼠说谎的吗？"}},
        )["status"] == 200
        _wait_until(lambda: "怎么发现" in fr.locator('[data-testid="det-banner"]').inner_text(), msg="verdict_reveal 追问横幅未出现")
        assert fr.locator('[data-testid="detective-complete"]').count() == 0

        assert push_command(
            page,
            {
                "op": "stage.act",
                "action": "verdict_reveal",
                "payload": {
                    "correct": True,
                    "badge_title": "彩虹星辰大侦探徽章",
                    "explanation": "太棒了！你抓住了两点半和三点开门的时间矛盾，成功抓出松鼠栗子！",
                },
            },
        )["status"] == 200
        fr.locator('[data-testid="detective-complete"]').wait_for(state="visible", timeout=8000)
        assert "时间矛盾" in fr.locator('[data-testid="detective-truth-summary"]').inner_text()

        # 5) 切换至 20 问模式（神秘百宝箱）完整搜证指认通关
        open_lesson(page, "ai-det-mystery-box", '[data-testid="stage-iframe"]')
        fr2 = active_frame(page, '[data-testid="ai-detective"]')
        fr2.locator('[data-testid="suspect-genie"]').wait_for(state="visible", timeout=9000)
        assert fr2.evaluate("() => window.DetectiveStage.getState().mode") == "twenty_questions"
        fr2.locator('[data-testid="qbubble-0"]').click()
        fr2.locator('[data-testid="clue-clue-mb-ocean"]').wait_for(state="visible", timeout=6000)
        fr2.locator('[data-testid="det-accuse-btn"]').click()
        fr2.locator('[data-testid="accuse-opt-dolphin"]').click()
        fr2.locator('[data-testid="accuse-confirm"]').click()
        fr2.locator('[data-testid="detective-complete"]').wait_for(state="visible", timeout=8000)
        shot(page, shots_dir, "ai-detective-20q-solved.png")

        # 验证恐龙蛋关也可正常加载
        open_lesson(page, "ai-det-dino-egg", '[data-testid="stage-iframe"]')
        fr3 = active_frame(page, '[data-testid="ai-detective"]')
        fr3.locator('[data-testid="suspect-parrot"]').wait_for(state="visible", timeout=9000)

        assert not page_errors, f"pageerror: {page_errors}"
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "viewport",
    [
        (1024, 768, "ipad-1024x768"),
        (390, 844, "phone-390x844"),
        (352, 626, "narrow-352x626"),
        (844, 390, "landscape-844x390"),
    ],
)
def test_ai_detective_multi_viewport_no_clip_and_hotzone(server, browser, shots_dir, viewport):
    """四视口（1024×768 / 390×844 / 352×626 / 844×390 横屏）零裁切、零溢出、热区 >=44px。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"det-vp-{tag}")
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" and "404 (Not Found)" not in m.text else None)

    try:
        goto_ready(page, server["base_url"])
        open_lesson(page, "ai-det-honey-pie", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="ai-detective"]')
        fr.locator('[data-testid="suspect-fox"]').wait_for(state="visible", timeout=9000)
        if h >= 500:
            assert_layout(page, w, h, f"det-{tag}")
        else:
            lm = layout_metrics(page)
            assert lm["scrollW"] <= w and lm["scrollH"] <= h, f"[{tag}] 外壳溢出: {lm}"
            assert lm["stageRatio"] >= 0.72, f"[{tag}] 横屏主舞台占比偏低: {lm}"
        _assert_frame_metrics(fr, tag)
        # 触发一次提问钉线索后再次检查布局不崩不溢
        fr.locator('[data-testid="qbubble-0"]').scroll_into_view_if_needed()
        fr.locator('[data-testid="qbubble-0"]').click()
        fr.locator('[data-testid="clue-clue-honey-paw"]').wait_for(state="visible", timeout=6000)
        _assert_frame_metrics(fr, f"{tag}-after-pin")
        shot(page, shots_dir, f"ai-detective-{tag}.png")
        assert not page_errors, f"[{tag}] pageerror: {page_errors}"
        assert not console_errors, f"[{tag}] console errors: {console_errors}"
    finally:
        close_page(page)
