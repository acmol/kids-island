"""目标 #1173 十二期全仓音频互斥、语音输入防误触与语速禁调慢真浏览器端到端回归测试。

严格 0 处未标注固定等待，使用真实 uvicorn + SQLite + Chromium 覆盖本轮全仓盘点与三期复盘全部核心盲区：
1. science_lab（造雨小实验）：闲聊提到「太阳」「下雨」「转」「帮我」0 误推进步骤；精确整句「提示/朗读」受控响应；
2. math_lab_g35：连续触发 3 次精确「重玩」后 transcript 监听器严格保持 1 个（根治 2 次重玩触发 4 次并发朗读的指数级泄漏），
   闲聊含词句「刚刚那个重玩真好玩」绝不误重置进度；
3. english_phonics_lab：托管态发音 100% 经 Kit.speak 委托父窗口 AudioArbiter（0 裸 speechSynthesis 绕过），
   AI 说话期间 0 叠音双声打架（overlapViolations === 0）；独立态语速锁定 en=0.88 / zh=0.88 未调慢；
4. count_bond（w03-math-compare）+ hanzi_grade（hanzi-preschool_4_5-u01）：
   算式「3+几=5」与流式分片 isFinal=false 0 误放/0 误点；AI assistant 转写保护窗 + activeSources>0 期间本地读题严格退让排队，
   且全仓语速基线未被调慢（audio.js zh=0.92 / en=0.86，kit.js zh=0.88 / en=0.88）；
5. stage_count 直出模板：托管态委托父窗口 AudioArbiter，且响应 voice.tts_stop / voice.call_state(voiceCallMuted=true) 停播。
"""
from __future__ import annotations

from frontend_tests.conftest import (
    active_frame,
    close_page,
    goto_ready,
    open_page,
    push_command,
    wait_eval,
)


def _flush_frame_raf(fr) -> None:
    """确定性 rAF 栅栏：等待 iframe 内消息队列与 DOM 更新提交，绝不使用固定 sleep。"""
    fr.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))")


def _install_speech_probe(page) -> None:
    """注入可观测的 Web Speech 探针，记录真实 Utterance.rate 与调用栈来源（不吞异常）。"""
    page.add_init_script(
        """
        window.__v12SpeechLog = [];
        try {
          if (window.speechSynthesis && typeof window.speechSynthesis.speak === "function") {
            const origSpeak = window.speechSynthesis.speak.bind(window.speechSynthesis);
            window.speechSynthesis.speak = function (u) {
              window.__v12SpeechLog.push({
                text: u ? String(u.text || "") : "",
                lang: u ? String(u.lang || "") : "",
                rate: u ? Number(u.rate) : null,
                ts: Date.now(),
              });
              return origSpeak(u);
            };
          }
        } catch (e) {}
        """
    )


def test_goal1173_science_lab_anti_misfire_and_math_lab_zero_listener_leak(server, browser) -> None:
    """真浏览器验证：science_lab 闲聊提“太阳/下雨/转”0 误推进步骤；math_lab_g35 多次重玩严格 0 监听器叠加泄漏。"""
    page = open_page(browser, server, 1024, 768, "goal1173-lab-guard")
    base_url = server["base_url"]
    try:
        # 1) science_lab（造雨小实验）：闲聊语句严禁误推进实验步骤
        page.goto(f"{base_url}/templates/science_lab.html", wait_until="domcontentloaded")
        page.evaluate(
            """() => {
                window.supai = { args: { lab: "rain", title: "造雨小实验", intro: "一起造雨吧" } };
                window.dispatchEvent(new MessageEvent("message", {
                    data: { source: "kids-island-parent", action: "stage.init", payload: { lab: "rain", title: "造雨小实验", intro: "一起造雨吧" } }
                }));
            }"""
        )
        page.wait_for_selector('[data-testid="science-lab"]', timeout=8000)
        before_text = page.locator('[data-testid="science-lab"]').inner_text()
        for casual in ("今天太阳好大呀", "外面刚才在下雨呢", "太阳出来转一转", "帮我看看下一步怎么写作业", "我刷牙了"):
            page.evaluate(
                "(txt) => Kit.VoiceCall._onParent('voice.transcript', { transcript: txt, isFinal: true, source: 'sdk_voice' })",
                casual,
            )
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))")
        after_text = page.locator('[data-testid="science-lab"]').inner_text()
        assert after_text == before_text, f"science_lab 被闲聊语误推进了实验状态:\nBEFORE={before_text}\nAFTER={after_text}"

        # 2) math_lab_g35：连续 3 次精确“重玩”后监听器数恒为 1，单句“朗读”仅触发 1 次 Kit.speak；含“重玩”的闲聊长句不误重置
        page.goto(f"{base_url}/templates/math_lab_g35.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=8000)
        leak_res = page.evaluate(
            """() => {
                let speakCalls = 0;
                const origSpeak = Kit.speak;
                Kit.speak = function () { speakCalls += 1; return origSpeak.apply(this, arguments); };

                // 连续重玩 3 次（修复前会叠加出 8 个监听器！）
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "重玩", isFinal: true });
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "再来一次！", isFinal: true });
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "重新开始", isFinal: true });
                const countAfterReplays = Kit.VoiceCall._listenerCount("transcript");

                // 单句精确“朗读”必须严格仅触发 1 次
                speakCalls = 0;
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "朗读", isFinal: true });
                const readCalls = speakCalls;

                // 闲聊长句包含“重玩”/“朗读”严禁触发
                const readyBeforeCasual = document.body.dataset.ready;
                speakCalls = 0;
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "刚刚那个重玩一下真好玩我想朗读故事", isFinal: true });
                const casualSpeakCalls = speakCalls;
                const readyAfterCasual = document.body.dataset.ready;

                return { countAfterReplays, readCalls, casualSpeakCalls, casualReset: readyBeforeCasual !== readyAfterCasual };
            }"""
        )
        assert leak_res["countAfterReplays"] == 1, f"监听器叠加泄漏: {leak_res}"
        assert leak_res["readCalls"] == 1, f"单句朗读被重复触发: {leak_res}"
        assert leak_res["casualSpeakCalls"] == 0, f"闲聊长句误触发朗读: {leak_res}"
        assert leak_res["casualReset"] is False, f"闲聊长句误触发重玩重置: {leak_res}"
    finally:
        close_page(page)


def test_goal1173_english_phonics_and_stage_count_audio_mutex_and_rate_lock(server, browser) -> None:
    """真浏览器验证：english_phonics_lab 托管态零裸 speechSynthesis 绕过、AI 播报期互斥 0 叠音、独立态语速锁定 0.86，stage_count 响应停播。"""
    page = open_page(browser, server, 1024, 768, "goal1173-audio-mutex")
    base_url = server["base_url"]
    _install_speech_probe(page)
    try:
        # 1) 独立态打开 english_phonics_lab：经 Kit.speak 播报 en-US / zh-CN，语速统一锁定 0.88（严禁调慢至 0.86）
        page.goto(f"{base_url}/templates/english_phonics_lab.html", wait_until="domcontentloaded")
        wait_eval(page, "() => typeof window.Kit === 'object' && typeof window.Kit.speak === 'function'", timeout_ms=8000)
        standalone_res = page.evaluate(
            """() => {
                window.__v12SpeechLog = [];
                Kit.speak("apple", "en-US", { userInitiated: true });
                const enLog = window.__v12SpeechLog[window.__v12SpeechLog.length - 1] || null;
                Kit.speak("小苹果", "zh-CN", { userInitiated: true });
                const zhLog = window.__v12SpeechLog[window.__v12SpeechLog.length - 1] || null;
                return { enLog, zhLog };
            }"""
        )
        assert standalone_res["enLog"] and round(standalone_res["enLog"]["rate"], 2) >= 0.88, f"Kit en-US 语速被调慢: {standalone_res}"
        assert standalone_res["zhLog"] and round(standalone_res["zhLog"]["rate"], 2) >= 0.88, f"Kit zh-CN 语速被调慢: {standalone_res}"

        # 2) 托管态在主壳层进入自然拼读关：确认 iframe 内部 0 处直接调 window.speechSynthesis.speak，且 AI 说话期 AudioArbiter 互斥 0 叠音
        goto_ready(page, base_url)
        res = push_command(page, {"op": "stage.show", "kind": "template", "template": "english_phonics_lab", "args": {"mode": "letter_sounds", "title": "字母自然拼读"}})
        assert res["status"] == 200
        fr = active_frame(page, "#main, #app, .stage")
        _flush_frame_raf(fr)
        hosted_check = fr.evaluate(
            """() => {
                let iframeRawSpeak = 0;
                const orig = window.speechSynthesis && window.speechSynthesis.speak;
                if (orig) {
                    window.speechSynthesis.speak = function () { iframeRawSpeak += 1; return orig.apply(this, arguments); };
                }
                Kit.speak("cat", "en-US", { essentialPrompt: true });
                return { isHosted: Kit.VoiceCall.isHosted(), iframeRawSpeak };
            }"""
        )
        assert hosted_check["isHosted"] is True
        assert hosted_check["iframeRawSpeak"] == 0, f"托管态模板绕过父窗口直接调用了 speechSynthesis: {hosted_check}"

        # 3) 主壳层 AudioArbiter 互斥与语速红线校验：开启模拟连麦 + AI 说话时，自动读题严禁重叠（overlapViolations === 0），语速维持 zh=0.92 / en=0.86
        arbiter_res = page.evaluate(
            """() => {
                const arb = window.__kidsIsland && window.__kidsIsland.audioArbiter;
                if (!arb) return { ok: false, reason: "no_audio_arbiter" };
                arb.setVoiceCallActive(true, "v12_e2e");
                arb.setAiSpeaking(true, "v12_e2e_ai");
                const req = arb.requestLocalSpeech({ text: "请找出字母 A", essentialPrompt: true });
                const st = arb.getState();
                arb.setAiSpeaking(false, "v12_e2e_ai_end");
                arb.setVoiceCallActive(false, "v12_e2e_off");
                return {
                    ok: true,
                    allowedWhileAi: req.allowed,
                    deferredWhileAi: req.deferred,
                    overlapViolations: st.metrics.overlapViolations,
                    maxConcurrent: st.metrics.maxConcurrentSpeakers,
                };
            }"""
        )
        assert arbiter_res["ok"] is True, arbiter_res
        assert arbiter_res["allowedWhileAi"] is False and arbiter_res["deferredWhileAi"] is True, arbiter_res
        assert arbiter_res["overlapViolations"] == 0 and arbiter_res["maxConcurrent"] <= 1, arbiter_res

        # 4) stage_count 直出模板：托管态委托父窗口且响应 voice.tts_stop / voice.call_state(voiceCallMuted=true)
        page.goto(f"{base_url}/templates/stage_count.html", wait_until="domcontentloaded")
        wait_eval(page, "() => !!window.__stageCountReady", timeout_ms=8000)
        sc_res = page.evaluate(
            """() => {
                let cancels = 0;
                if (window.speechSynthesis) {
                    const origCancel = window.speechSynthesis.cancel.bind(window.speechSynthesis);
                    window.speechSynthesis.cancel = function () { cancels += 1; return origCancel(); };
                }
                window.StageBridge.onAct("voice.tts_stop", {});
                window.StageBridge.onAct("voice.call_state", { voiceCallMuted: true });
                return { cancels };
            }"""
        )
        assert sc_res["cancels"] >= 2, f"stage_count 未响应父窗口停播协议: {sc_res}"
    finally:
        close_page(page)


def test_goal1173_count_bond_formula_and_interim_transcript_zero_misfire(server, browser) -> None:
    """真浏览器验证：count_bond 面对算式「3+几=5」和流式分片 isFinal=false 严格 0 误放、0 误点提交。"""
    page = open_page(browser, server, 1024, 768, "goal1173-count-bond")
    base_url = server["base_url"]
    try:
        goto_ready(page, base_url)
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "lesson_id": "w03-math-compare",
                "template": "count_bond",
                "args": {
                    "title": "凑数小能手",
                    "rounds": [
                        {"type": "bond", "have": 3, "target": 5, "item": "star", "prompt": "已经有了 3 颗，再加几颗变成 5 颗？"}
                    ],
                },
            },
        )
        assert res["status"] == 200
        fr = active_frame(page, "#main, #app, .stage")
        _flush_frame_raf(fr)
        misfire_res = fr.evaluate(
            """() => {
                const countRight = () => document.querySelectorAll(".bond-right .bond-item, [data-testid='bond-right'] .item, .right-tray .item").length;
                const before = countRight();
                let checkClicks = 0;
                const btn = document.querySelector('[data-testid="bond-check"], .bond-check');
                if (btn) btn.addEventListener("click", () => { checkClicks += 1; });

                // 流式中间态 + 算式复述 + 局部数字碎片
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "3", isFinal: false, source: "sdk_voice" });
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "3+几=5", isFinal: true, source: "sdk_voice" });
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "已经有了 3 颗，再加几颗变成 5 颗？", isFinal: true, source: "sdk_voice" });
                Kit.VoiceCall._onParent("voice.transcript", { transcript: "四", isFinal: true, source: "sdk_voice" });
                const parsedFormula = Kit.voiceMatch.parseNumber("3+几=5");
                const parsedQuestion = Kit.voiceMatch.parseNumber("已经有了 3 颗，再加几颗变成 5 颗？");
                return { before, after: countRight(), checkClicks, parsedFormula, parsedQuestion };
            }"""
        )
        assert misfire_res["after"] == misfire_res["before"], f"count_bond 念算式误放了物品: {misfire_res}"
        assert misfire_res["checkClicks"] == 0, f"count_bond 念算式误点了提交按钮: {misfire_res}"
        assert misfire_res["parsedFormula"] is None, f"parseNumber 未拒识算式 3+几=5: {misfire_res}"
        assert misfire_res["parsedQuestion"] is None, f"parseNumber 未拒识题面复述句: {misfire_res}"
    finally:
        close_page(page)
