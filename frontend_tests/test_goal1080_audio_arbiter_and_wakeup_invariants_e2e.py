"""目标 #1080 真浏览器 Playwright E2E 守卫：统一音频仲裁不变量（I1~I8）压力测试、违例捕获与双视口切关/字幕纯度实测。

严格遵守 V25 / V35 等待治理红线：0 处 wait_for_timeout / time.sleep，全量采用确定性状态等待。
"""
from __future__ import annotations

import os
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1080 本地真实 uvicorn + SQLite + Chromium 回归守卫",
)


def _stub_no_sdk(page) -> None:
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    page.route(
        "**/_supai/sdk.js*",
        lambda r: r.fulfill(status=200, content_type="application/javascript", body=""),
    )


def _nav_template(page, pack_id: str, lesson_id: str, expected_tpl: str, ready_selector: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    res = page.evaluate(
        "async ([pk, lid]) => await window.__kidsIsland.navigateLocal({pack_id: pk, lesson_id: lid})",
        [pack_id, lesson_id],
    )
    assert res and res.get("ok"), f"navigateLocal 失败: {pack_id}/{lesson_id} -> {res}"
    page.wait_for_function(
        """([tok, tpl]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return !!(sv && sv.dataset.stageToken !== tok && f && f.dataset.template === tpl);
        }""",
        arg=[prev_tok, expected_tpl],
        timeout=15000,
    )
    fr = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
    assert fr is not None
    fr.wait_for_selector(ready_selector, timeout=12000)
    return fr


def test_goal1080_arbiter_invariants_stress_and_mutation_catch(browser, server):
    """在真实 Chromium 中校验 I1~I8 正常全转移 0 违例、全 8 条反向变异必拦截，并实证抓捕切关延迟队列诈尸竞态。"""
    page = open_page(browser, server, 1024, 768, "g1080-invariants-unit")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        result = page.evaluate(
            """async () => {
                const { AudioArbiter } = await import('/js/audio-arbiter.js');
                const {
                    AUDIO_ARBITER_INVARIANTS,
                    evaluateAudioArbiterInvariants,
                    assertAudioArbiterInvariants,
                    createArbiterTransitionProbe,
                } = await import('/js/audio-arbiter-invariants.js');

                // 1) 正常全转移压力序列（覆盖本地播报 -> 用户打断 -> 释放 -> AI 打断 -> 视频抢占 -> 通话关闭 -> 恢复）
                const arb = new AudioArbiter({ deferredDelayMs: 5 });
                const probe = createArbiterTransitionProbe(arb);
                const d1 = arb.requestLocalSpeech({ text: '请数一数有几个苹果', essentialPrompt: true });
                arb.setVoiceCallActive(true, 'call_on');
                arb.setUserSpeaking(true, 'user_vad');
                arb.setUserSpeaking(false, 'user_end');
                arb.requestLocalSpeech({ text: '第二题开始啦', essentialPrompt: true });
                arb.setAiSpeaking(true, 'ai_reply');
                arb.setAiSpeaking(false, 'ai_done');
                arb.setVideoPlaying(true, 'video_start');
                arb.setVideoPlaying(false, 'video_end');
                arb.setVoiceCallActive(false, 'call_off');
                const d2 = arb.requestLocalSpeech({ text: '关麦后本地恢复读题' });
                arb.finishLocalSpeech(d2.token, 'ended');
                probe.sample('stage_switch', { stageSwitch: true });
                const cleanOk = probe.assertClean();
                const summary = probe.getSummary();
                probe.detach();
                arb.destroy();

                // 2) 全 8 条不变量（I1~I8）逐条反向变异击杀
                const mutations = {
                    I1_SINGLE_ACTIVE_SPEAKER: evaluateAudioArbiterInvariants({
                        activeChannel: 'ai',
                        activeSpeakerCount: 2,
                        aiSpeaking: true,
                        localSpeaking: true,
                        metrics: { overlapViolations: 1 },
                    }),
                    I2_PRIORITY_DOMINANCE: evaluateAudioArbiterInvariants({
                        activeChannel: 'local',
                        activeSpeakerCount: 1,
                        userSpeaking: true,
                        aiSpeaking: false,
                        localSpeaking: false,
                    }),
                    I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK: evaluateAudioArbiterInvariants(
                        { voiceCallActive: false, aiSpeaking: true, activeChannel: 'ai', activeSpeakerCount: 1 },
                        { voiceCallActive: false, agentSayOnly: true, source: 'none', text: '' }
                    ),
                    I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED: evaluateAudioArbiterInvariants({
                        videoPlaying: true,
                        localSpeaking: true,
                        hasDeferredPrompt: true,
                        activeChannel: 'local',
                        activeSpeakerCount: 1,
                    }),
                    I5_AGENT_SAY_ONLY_CHANNEL_PURITY: evaluateAudioArbiterInvariants(
                        { voiceCallActive: true, activeChannel: 'none', activeSpeakerCount: 0 },
                        { voiceCallActive: true, agentSayOnly: true, source: 'local', text: '机器覆盖字幕' }
                    ),
                    I6_STAGE_SWITCH_ZERO_RESIDUAL: evaluateAudioArbiterInvariants(
                        { voiceCallActive: false, localSpeaking: false, hasDeferredPrompt: true, activeChannel: 'none', activeSpeakerCount: 0 },
                        { voiceCallActive: false, agentSayOnly: false, source: 'local', text: '旧关残留题目', pending: null },
                        { event: 'stage_switch', previousLessonText: '旧关残留题目' }
                    ),
                    I7_LOCAL_SPEECH_CONSISTENCY: evaluateAudioArbiterInvariants({
                        localSpeaking: false,
                        activeChannel: 'none',
                        activeSpeakerCount: 0,
                        localSpeech: { speaking: true, currentText: '卡住未清理' },
                    }),
                    I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK: evaluateAudioArbiterInvariants(
                        {
                            localSpeaking: false,
                            activeChannel: 'none',
                            activeSpeakerCount: 0,
                            localSpeech: { speaking: false, currentText: '', lastSpokenText: 'Bearer sk-secret-token-999' },
                        },
                        { source: 'agent_say', text: '[say] 残留标签且含 supai_session=abc123' }
                    ),
                };

                let assertThrew = false;
                try {
                    assertAudioArbiterInvariants({
                        activeChannel: 'local',
                        activeSpeakerCount: 2,
                        aiSpeaking: true,
                        localSpeaking: true,
                    });
                } catch (err) {
                    assertThrew = Array.isArray(err.violations) && err.violations.length >= 1;
                }

                // 3) 实证抓捕真实 AudioArbiter 切关后 _deferredPrompt 诈尸残留隐患
                const realArb = new AudioArbiter({ deferredDelayMs: 50 });
                realArb.setVoiceCallActive(true, 'call_on');
                realArb.setAiSpeaking(true, 'ai_on');
                realArb.requestLocalSpeech({ text: '关卡A旧题延迟入队', essentialPrompt: true, userInitiated: false });
                realArb.stopLocalSpeech('stage_switch');
                const realSwitchAudit = evaluateAudioArbiterInvariants(realArb.getState(), null, { event: 'stage_switch' });
                realArb.destroy();

                return {
                    invariantsCount: AUDIO_ARBITER_INVARIANTS.length,
                    d1Allowed: d1.allowed,
                    cleanOk,
                    steps: summary.steps,
                    violationCount: summary.violationCount,
                    assertThrew,
                    mutationHits: Object.fromEntries(
                        Object.entries(mutations).map(([k, v]) => [k, { ok: v.ok, ids: v.violations.map((x) => x.id) }])
                    ),
                    realSwitchAuditOk: realSwitchAudit.ok,
                    realSwitchAuditIds: realSwitchAudit.violations.map((x) => x.id),
                };
            }"""
        )

        assert result["invariantsCount"] == 8
        assert result["d1Allowed"] is True
        assert result["cleanOk"] is True
        assert result["steps"] >= 10
        assert result["violationCount"] == 0
        assert result["assertThrew"] is True

        # 断言 I1~I8 全部 8 条反向变异均 100% 精准拦截
        for inv_id, hit in result["mutationHits"].items():
            assert hit["ok"] is False, f"不变量 {inv_id} 反向变异未被拦截: {hit}"
            assert inv_id in hit["ids"], f"不变量 {inv_id} 未命中自身 ID，实际命中: {hit['ids']}"

        # 断言真实 AudioArbiter 切关残留 _deferredPrompt 被 I6 精准抓捕（若未来清债修复则 realSwitchAuditOk 可变 True）
        if not result["realSwitchAuditOk"]:
            assert "I6_STAGE_SWITCH_ZERO_RESIDUAL" in result["realSwitchAuditIds"]
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "label,width,height,shot_name",
    [
        ("ipad_landscape", 1024, 768, "goal1080_ipad_1024x768.png"),
        ("mobile_narrow", 352, 626, "goal1080_mobile_352x626.png"),
    ],
)
def test_goal1080_dual_viewport_stage_switch_and_voice_subtitle_purity_e2e(
    browser, server, shots_dir, label, width, height, shot_name
):
    """双视口真浏览器端到端验证：切关零字幕残留（I6）、通话态 Agent Say 纯度（I5/I8）与关麦恢复（I3）。"""
    page = open_page(browser, server, width, height, f"g1080-{label}")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        # 1) 进入编程迷宫
        _nav_template(page, "age-4-5", "w01-coding-maze", "block_maze", "#program")
        page.wait_for_function(
            "() => (document.getElementById('subtitle-text')?.textContent || '').includes('前进」积木')",
            timeout=10000,
        )
        maze_sub = (page.locator("#subtitle-text").text_content() or "").strip()
        assert "前进」积木" in maze_sub

        # 2) 切换至古诗《咏鹅》，实时审计 I1~I8 与切关零旧字幕残留
        _nav_template(page, "island", "pg-g1-poem-01", "poetry_garden", ".pg-stage, .pg-board, button")
        page.wait_for_function(
            "() => !(document.getElementById('subtitle-text')?.textContent || '').includes('前进」积木')",
            timeout=8000,
        )
        shot(page, shots_dir, shot_name)

        audit = page.evaluate(
            """async (prevText) => {
                const { evaluateAudioArbiterInvariants } = await import('/js/audio-arbiter-invariants.js');
                const api = window.__kidsIsland;
                const sub = api && api.subtitle ? api.subtitle : null;
                if (!sub) return { error: 'missing_subtitle_instance' };

                // A) 切关态不变量审计（不含上一关迷宫旧字幕）
                const afterSwitch = evaluateAudioArbiterInvariants(
                    sub.arbiter.getState(),
                    sub.getState(),
                    { event: 'stage_switch', previousLessonText: prevText }
                );

                // B) 模拟进入通话态：本地机器提示必须被阻断，严禁覆写字幕（防 #950）；Agent say 自动清洗 [say]（I5 + I8）
                sub.setVoiceCallActive(true, 'g1080_e2e_call_on');
                const beforeBlocked = sub.getState().blockedMachineWrites;
                sub.speak({ text: '本地机器提示不应覆盖波波字幕', mood: 'happy' }, { local: true, silent: true });
                const afterBlocked = sub.getState().blockedMachineWrites;
                const domAfterMachine = (document.getElementById('subtitle-text')?.textContent || '').trim();
                const inCallAfterMachine = evaluateAudioArbiterInvariants(sub.arbiter.getState(), sub.getState());

                sub.setAgentSay('[say] 波波来陪你读《咏鹅》啦', { mood: 'happy', epoch: 11 });
                const domAfterAgentSay = (document.getElementById('subtitle-text')?.textContent || '').trim();
                const inCallAfterAgent = evaluateAudioArbiterInvariants(sub.arbiter.getState(), sub.getState());

                // C) 退出通话态：恢复非通话状态，校验 I3 无幽灵锁定
                sub.setVoiceCallActive(false, 'g1080_e2e_call_off');
                const afterCallOff = evaluateAudioArbiterInvariants(sub.arbiter.getState(), sub.getState());

                return {
                    afterSwitch,
                    beforeBlocked,
                    afterBlocked,
                    domAfterMachine,
                    inCallAfterMachine,
                    domAfterAgentSay,
                    inCallAfterAgent,
                    afterCallOff,
                };
            }""",
            maze_sub,
        )

        assert "error" not in audit, f"页面未暴露 subtitle 实例: {audit}"
        assert audit["afterSwitch"]["ok"], f"切关不变量审计失败: {audit['afterSwitch']}"
        assert audit["afterBlocked"] > audit["beforeBlocked"], "通话态下本地机器提示未被拦截计数"
        assert "本地机器提示" not in audit["domAfterMachine"], f"通话态字幕被本地提示污染: {audit['domAfterMachine']!r}"
        assert audit["inCallAfterMachine"]["ok"], f"通话态机器拦截后不变量失败: {audit['inCallAfterMachine']}"
        assert audit["domAfterAgentSay"] == "波波来陪你读《咏鹅》啦", f"[say] 前缀未清洗或未显示: {audit['domAfterAgentSay']!r}"
        assert audit["inCallAfterAgent"]["ok"], f"Agent say 后不变量失败: {audit['inCallAfterAgent']}"
        assert audit["afterCallOff"]["ok"], f"退出通话后 I3 不变量失败: {audit['afterCallOff']}"
    finally:
        close_page(page)
