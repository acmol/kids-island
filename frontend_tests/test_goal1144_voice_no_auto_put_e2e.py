"""目标 #1144 回归与真实日志复现 E2E：
严禁语音通话听到数字/词就自动往盘子里放东西、连点「凑好啦」或误点答案。

覆盖真实线上日志（Task #3194，2027-01-01 09:57:30–10:01:06 UTC）：
1. count_bond（w03-math-compare / w05-math-bond）：
   - 念算式「3+几=5」「三加几等于五呀」、复述题面「已经有了 3 颗，再加几颗变成 5 颗？」、
     数数「一二三四五」、流式碎片「三」「四」「六」、家长吐槽句，全部 0 误放、0 误点「凑好啦」、0 记错；
   - 手动点篮子放 2 颗 + 点「凑好啦」100% 正常过关；显式 AI 指令 stage.act(voice_answer) 在给出清晰答案时仍可用，
     但在误传算式句时亦被防线拦截。
2. 全模板举一反三（flash_card 测验态 + pattern_strip）：
   - 被动 voice.transcript 绝不自动点汉字卡片/自动提交确认，也不因孩子朗读规律序列而自动填图；
   - 显式 AI stage.act(voice_answer) 仍正常工作。
3. 壳层与共享库双层防线：
   - VoiceCallClient.onTranscript 与 Kit.VoiceCall._onParent 双层拦截 isFinal=false 流式中间态；
   - Kit.voiceMatch.parseNumber 拒识算式/问句/多数字/长句/口语虚词，同时保留既有合法单数字单测。
"""
from __future__ import annotations

import pytest

from frontend_tests.conftest import (
    active_frame,
    api_fetch,
    assert_layout,
    close_page,
    get_state,
    goto_ready,
    open_page,
    push_command,
    shot,
    wait_eval,
    wait_until,
)


def _open_vcall_mock_page(browser, server, owner: str, width: int = 1024, height: int = 768):
    page = open_page(browser, server, width, height, owner)
    page.add_init_script(
        """
        window.__mockWsLog = { hellos: [], instances: [], last: null };
        class MockVoiceWS {
          constructor(url) {
            this.url = url;
            this.readyState = 0;
            this.bufferedAmount = 0;
            this.binaryType = "arraybuffer";
            window.__mockWsLog.instances.push(this);
            window.__mockWsLog.last = this;
            setTimeout(() => {
              this.readyState = 1;
              if (this.onopen) this.onopen({});
            }, 15);
          }
          send(data) {
            if (typeof data === "string") {
              try {
                const j = JSON.parse(data);
                if (j.type === "hello") {
                  window.__mockWsLog.hellos.push(j);
                  setTimeout(() => {
                    if (this.onmessage) {
                      this.onmessage({ data: JSON.stringify({ type: "ready", tts: { rate: 24000 } }) });
                    }
                  }, 15);
                }
              } catch (e) {}
            }
          }
          emitServer(obj) {
            if (this.onmessage) this.onmessage({ data: JSON.stringify(obj) });
          }
          close() {
            this.readyState = 3;
            if (this.onclose) this.onclose({});
          }
        }
        MockVoiceWS.OPEN = 1;
        window.__kidsCallMock = {
          getTicket: async () => ({ ticket: "mock-tk-1144", wsUrl: "wss://mock.local/vcall" }),
          WebSocket: MockVoiceWS,
        };
        """
    )
    return page


def _dispatch_stage_sync_marker(fr) -> None:
    """等待沙箱内 postMessage 队列被消费完（通过两次 rAF 确定性栅栏，不使用脆弱固定 sleep）。"""
    fr.evaluate(
        "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))"
    )


def test_parse_number_and_interim_transcript_guard_unit(server, browser):
    """单测：Kit.voiceMatch.parseNumber 拒识算式/问句/多数字/长句/口语虚词，且 Kit.VoiceCall 拦截 isFinal=false。"""
    page = open_page(browser, server, 1024, 768, "goal1144-unit")
    try:
        page.goto(server["base_url"] + "/templates/count_bond.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]")
        res = page.evaluate(
            """() => {
              const vm = window.Kit.voiceMatch;
              const validCases = [
                ["5", 5],
                ["五", 5],
                ["等于五", 5],
                ["是五", 5],
                ["一共有两只", 2],
                ["十一", 11],
                ["二十四", 24],
                ["七个吧", 7],
                ["溜", 6],
                ["酒", 9],
                ["答案是12个呀", 12],
                ["苹果", null]
              ].map(([inp, exp]) => ({ inp, exp, got: vm.parseNumber(inp) }));

              const rejectCases = [
                "3+几=5",
                "3+5",
                "5-2",
                "三加几等于五呀",
                "3 加几等于 5",
                "已经有了 3 颗，再加几颗变成 5 颗？",
                "这是几个？三加几等于五呀？ 三加几？",
                "3+2等于几呀？",
                "4减1等于几",
                "一二三四五",
                "一二三四五，五个",
                "不是配音的问题，人家小朋友念了一个3+几=5，结果你就把那个直接放了三个那东西进去。",
                "是不是他他笨？我觉得他怎么又是4呀？嗯，3+几=5呀？",
                "它有7个。我觉得我可以放这两个",
                "上面有一个，下面再加几个等于4个呀？",
                "是",
                "是的",
                "吧",
                "就"
              ].map((inp) => ({ inp, got: vm.parseNumber(inp) }));

              const received = [];
              window.Kit.VoiceCall.on("transcript", (ev) => received.push(ev));
              window.Kit.VoiceCall._onParent("voice.transcript", { transcript: "三", isFinal: false, source: "voice_call" });
              window.Kit.VoiceCall._onParent("voice.transcript", { transcript: "四", is_final: false, source: "voice_call" });
              window.Kit.VoiceCall._onParent("voice.transcript", { transcript: "五", final: false, source: "voice_call" });
              window.Kit.VoiceCall._onParent("voice.transcript", { transcript: "最终句", isFinal: true, source: "voice_call" });
              return { validCases, rejectCases, received };
            }"""
        )
        for c in res["validCases"]:
            assert c["got"] == c["exp"], f"合法单数字解析被破坏: {c}"
        for c in res["rejectCases"]:
            assert c["got"] is None, f"算式/问句/多数字/长句/口语虚词不应被解析为数字: {c}"
        assert [r.get("transcript") for r in res["received"]] == ["最终句"], (
            f"Kit.VoiceCall._onParent 必须过滤 isFinal=false 流式中间态，实际收到: {res['received']}"
        )
    finally:
        close_page(page)


def test_count_bond_w03_real_log_replay_no_auto_put_and_manual_play(server, browser, shots_dir):
    """真实日志回放（Task #3194，w03-math-compare）：
    孩子念「3+几=5」「三加几等于五呀」及流式数字片段绝不自动往盘子里放东西或连点「凑好啦」，
    且手动放 2 颗 + 点「凑好啦」正常过关。
    """
    if server["external"]:
        pytest.skip("本地真实服务测试")
    page = _open_vcall_mock_page(browser, server, "goal1144-w03-owner", 1024, 768)
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, '() => window.__kidsIsland.getState().voiceCall.status === "connected"')

        st = get_state(page)
        nav = api_fetch(
            page,
            "POST",
            "/api/agent/navigate",
            {"lesson_id": "w03-math-compare", "target_client_id": st.get("clientId")},
        )
        assert nav["status"] == 200, f"打开 w03-math-compare 失败: {nav}"
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        fr = active_frame(page, '[data-testid="count-bond"]')

        # 第 1 题（count：上面一排有几颗亮星星？答案 7）：先验证语音念数字不自动点选项
        fr.locator('[data-testid="choice-7"]').wait_for(state="visible")
        for line in ["一二三四五", "有六个。", "七", "上面一排有几颗亮星星？"]:
            page.evaluate(
                "(t) => window.__mockWsLog.last.emitServer({ type: 'transcript', text: t, is_final: true })",
                line,
            )
        _dispatch_stage_sync_marker(fr)
        assert fr.locator("#app").get_attribute("data-round") == "0", "count 题型收到语音数字不应自动点选过关"
        assert fr.evaluate("() => window.StageBridge._emitted.filter(e => e[0] === 'stage.wrong').length") == 0, (
            "count 题型收到语音数字不应触发误点答错"
        )

        # 手动点选正确答案 7 进入第 2 题（#1145 已将 w03-math-compare 第 2 题正向化为 add：2+3=5）
        fr.locator('[data-testid="choice-7"]').click()
        fr.locator('[data-testid="add-arena"]').wait_for(state="visible", timeout=8000)
        assert fr.locator("#app").get_attribute("data-round") == "1"

        # add 题型：语音念「3+2等于几呀？」「一二三四五，五颗」不误点答案，手动点 5 正常进入第 3 题并通关
        for line in ["3+2等于几呀？", "一二三四五，五颗。"]:
            page.evaluate(
                "(t) => window.__mockWsLog.last.emitServer({ type: 'transcript', text: t, is_final: true })",
                line,
            )
        _dispatch_stage_sync_marker(fr)
        assert fr.locator("#app").get_attribute("data-round") == "1", "add 题型被动语音不应自动点答案"
        fr.locator('[data-testid="choice-5"]').click()
        fr.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=8000)
        fr.locator('[data-testid="choice-5"]').click()
        fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)

        # 显式进入 w05-math-bond（bond 凑数题型：第 1 题已有 1 凑够 4 需放 3 个），完整回放 Task #3194 真实语音日志
        nav_bond = api_fetch(
            page,
            "POST",
            "/api/agent/navigate",
            {"lesson_id": "w05-math-bond", "target_client_id": st.get("clientId")},
        )
        assert nav_bond["status"] == 200, f"打开 w05-math-bond 失败: {nav_bond}"
        fr = active_frame(page, '[data-testid="plate-right"]')
        assert "凑够 4 个红苹果" in fr.locator('[data-testid="prompt"]').inner_text()

        # 清空已有事件记录，专注监测 bond 凑数期间的任何误放/误点
        fr.evaluate("() => { window.__bondCheckClicks = 0; const b = document.querySelector('[data-testid=\"bond-check\"]'); if (b) b.addEventListener('click', () => { window.__bondCheckClicks += 1; }, true); window.StageBridge._emitted.length = 0; }")

        # 完整回放 Task #3194 真实线上语音日志（含流式非终态 + 终态算式 + 家长投诉）
        real_utterances = [
            ("三", False),
            ("四", False),
            ("六", False),
            ("这是几个？三加几等于五呀？ 三加几？", True),
            ("已经有了 3 颗，再加几颗变成 5 颗？", True),
            ("不是配音的问题，人家小朋友念了一个3+几=5，结果你就把那个直接放了三个那东西进去。", True),
            ("是不是他他笨？我觉得他怎么又是4呀？嗯，3+几=5呀？3+ 这", True),
            ("一二三四五，五个。", True),
            ("3", True),
            ("三", True),
        ]
        for text, is_final in real_utterances:
            page.evaluate(
                "({t, f}) => window.__mockWsLog.last.emitServer({ type: 'transcript', text: t, is_final: f })",
                {"t": text, "f": is_final},
            )
            # 同时覆盖直接通过 stage.act('voice.transcript') 路径
            push_command(
                page,
                {"op": "stage.act", "action": "voice.transcript", "payload": {"transcript": text, "isFinal": is_final}},
            )
        _dispatch_stage_sync_marker(fr)

        snap = fr.evaluate(
            """() => ({
              rightItems: document.querySelectorAll('[data-testid="plate-right"] .item').length,
              basketItems: document.querySelectorAll('[data-testid="basket"] .item').length,
              eqText: (document.querySelector('[data-testid="eq"]') || {}).textContent || "",
              bondCheckClicks: window.__bondCheckClicks || 0,
              wrongs: window.StageBridge._emitted.filter(e => e[0] === "stage.wrong").length,
              round: document.getElementById("app").dataset.round
            })"""
        )
        shot(page, shots_dir, "1144-01-count-bond-after-voice-formula.png")
        assert snap["rightItems"] == 0, f"念算式/数字后盘子绝不能被自动放东西: {snap}"
        assert snap["bondCheckClicks"] == 0, f"念算式/数字后绝不能自动点「凑好啦」: {snap}"
        assert snap["wrongs"] == 0, f"念算式/数字后绝不能触发误判答错: {snap}"
        assert snap["round"] == "0" and "?" in snap["eqText"], f"题面等式应保持 1 + ? = 4 未被篡改: {snap}"

        # 防纵深：即便误通过 stage.act('voice_answer') 传入算式文本「3+几=5」，也应被拒识而不乱放
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"transcript": "3+几=5"}})
        _dispatch_stage_sync_marker(fr)
        assert fr.locator('[data-testid="plate-right"] .item').count() == 0, "voice_answer 收到算式句也不得乱放"

        # 手动正常游玩：点篮子放 3 个 -> 点「凑好啦」 -> 正确进入第 2 题，并校验横屏布局无溢出
        for _ in range(3):
            fr.locator('[data-testid="basket"] .item').nth(0).click()
        assert fr.locator('[data-testid="plate-right"] .item').count() == 3
        fr.locator('[data-testid="bond-check"]').click()
        fr.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=8000)
        assert fr.locator("#app").get_attribute("data-round") == "1"
        assert_layout(page, 1024, 768, "count_bond 修复后横屏")
        shot(page, shots_dir, "1144-02-count-bond-manual-clear.png")
    finally:
        close_page(page)


def test_flash_card_and_pattern_strip_passive_voice_no_auto_click(server, browser, shots_dir):
    """全模板举一反三：flash_card 测验态与 pattern_strip 收到被动语音转写时绝不自动点卡/填图，
    同时保留显式 AI stage.act(voice_answer) 能力与 .voice-cue 可见零碰撞。
    """
    if server["external"]:
        pytest.skip("本地真实服务测试")
    page = _open_vcall_mock_page(browser, server, "goal1144-sibling-tpl", 1024, 768)
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, '() => window.__kidsIsland.getState().voiceCall.status === "connected"')

        # 1. flash_card 测验态：孩子自言自语提到“月亮”或“太阳”，绝不自动点击卡片或触发答错
        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "flash_card",
                "args": {
                    "title": "识字防误触验证",
                    "phase": "quiz",
                    "cards": [
                        {"id": "sun", "glyph": "日", "say": "太阳", "meaning": "太阳"},
                        {"id": "moon", "glyph": "月", "say": "月亮", "meaning": "月亮"},
                    ],
                    "quiz": {"questions": [{"say": "太阳", "answers": ["sun"], "options": ["sun", "moon"]}]},
                },
            },
        )
        fr_fc = active_frame(page, '[data-testid="flash-card"]')
        fr_fc.locator('[data-testid="voice-cue"]').wait_for(state="visible")
        fr_fc.evaluate("() => { window.StageBridge._emitted.length = 0; }")

        for line in ["是月亮还是太阳呀？", "月亮", "太阳"]:
            page.evaluate(
                "(t) => window.__mockWsLog.last.emitServer({ type: 'transcript', text: t, is_final: true })",
                line,
            )
            push_command(
                page,
                {"op": "stage.act", "action": "voice.transcript", "payload": {"transcript": line, "isFinal": True}},
            )
        _dispatch_stage_sync_marker(fr_fc)
        assert fr_fc.locator('[data-testid="final"]').count() == 0, "flash_card 测验态被动语音不应自动点选项通关"
        assert fr_fc.evaluate("() => window.StageBridge._emitted.filter(e => e[0] === 'stage.wrong').length") == 0, (
            "flash_card 测验态被动语音提到干扰词不应自动误点答错"
        )

        # 显式 AI voice_answer 依然有效
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"transcript": "是太阳呀"}})
        fr_fc.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)

        # 2. pattern_strip：孩子按题面引导从左往右读序列“红色圆形、黄色星星、红色圆形”，绝不自动填图
        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "pattern_strip",
                "args": {
                    "title": "找规律防误触验证",
                    "rounds": [{"sequence": ["circle:red", "star:yellow", "circle:red", "star:yellow"], "blanks": [3]}],
                },
            },
        )
        fr_ps = active_frame(page, '[data-testid="pattern-strip"]')
        fr_ps.locator('[data-testid="voice-cue"]').wait_for(state="visible")
        fr_ps.evaluate("() => { window.StageBridge._emitted.length = 0; }")

        for line in ["红色圆形，黄色星星，红色圆形，问号是谁呢？", "圆形", "黄色的星星"]:
            page.evaluate(
                "(t) => window.__mockWsLog.last.emitServer({ type: 'transcript', text: t, is_final: true })",
                line,
            )
            push_command(
                page,
                {"op": "stage.act", "action": "voice.transcript", "payload": {"transcript": line, "isFinal": True}},
            )
        _dispatch_stage_sync_marker(fr_ps)
        assert fr_ps.locator("#main").get_attribute("data-filled") == "0", "pattern_strip 朗读序列时绝不应自动填图"
        assert fr_ps.evaluate("() => window.StageBridge._emitted.filter(e => e[0] === 'stage.wrong').length") == 0, (
            "pattern_strip 朗读序列时绝不应误点错误图案"
        )
        shot(page, shots_dir, "1144-03-pattern-strip-no-auto-fill.png")

        # 显式 AI voice_answer 依然有效
        push_command(page, {"op": "stage.act", "action": "voice_answer", "payload": {"transcript": "黄色的星星"}})
        fr_ps.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)
    finally:
        close_page(page)


def test_voice_call_ws_interim_transcript_dropped_before_stage(server, browser):
    """壳层防线：VoiceCallClient 收到 is_final=false 流式中间态时，绝不向舞台下发 voice.transcript。"""
    if server["external"]:
        pytest.skip("本地真实服务测试")
    page = _open_vcall_mock_page(browser, server, "goal1144-interim-guard", 1024, 768)
    try:
        goto_ready(page, server["base_url"])
        wait_eval(page, '() => window.__kidsIsland.getState().voiceCall.status === "connected"')

        push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "ai_theater",
                "args": {"title": "流式中间态拦截验证"},
            },
        )
        fr = active_frame(page, '[data-testid="ai-theater"]')
        fr.evaluate(
            """() => {
              window.__receivedTranscripts = [];
              window.Kit.VoiceCall.on("transcript", (ev) => window.__receivedTranscripts.push(ev));
            }"""
        )

        # 发送两条 is_final=false 流式中间态 + 一条 is_final=true 终态
        page.evaluate(
            """() => {
              window.__mockWsLog.last.emitServer({ type: "transcript", text: "三", is_final: false });
              window.__mockWsLog.last.emitServer({ type: "transcript", text: "三加几", is_final: false });
              window.__mockWsLog.last.emitServer({ type: "transcript", text: "让小熊开挖掘机", is_final: true });
            }"""
        )
        wait_until(
            lambda: fr.evaluate("() => (window.__receivedTranscripts || []).length >= 1"),
            page=page,
            desc="等待舞台收到终态 transcript",
        )
        _dispatch_stage_sync_marker(fr)
        got = fr.evaluate("() => window.__receivedTranscripts.map(x => ({ t: x.transcript, f: x.isFinal }))")
        assert got == [{"t": "让小熊开挖掘机", "f": True}], f"流式中间态未被壳层/Kit过滤，舞台收到了: {got}"
    finally:
        close_page(page)

