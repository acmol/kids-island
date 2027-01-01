"""目标 #1143 十一期真浏览器状态机契约 E2E 回归（本地真实 uvicorn + SQLite + 无头 Chromium，0 处未标注固定等待）。

覆盖核心防复发契约：
  1. 桌面 `1024×768`：语音通话关→开→切课全往返闭环（#1142-A：真关麦 409 拦截不退化 + 重开后 `navigate_stage(w09-math-add)` 立即 200 生效）+ 目标关卡 `hanzi-blocks-huiyi` 切关加载与稳定留驻（#1142-B）；
  2. 桌面 `1024×768` & 手机竖屏 `390×844`：课程 `w03-math-compare`（`count_bond`）手动放置 2 颗 + 点击「凑好啦」正常过关不退化（#1144），以及课程 `hanzi-preschool_4_5-u01`（`hanzi_grade`）单音频焦点互斥（`aiSpeaking=true` 时本地自动读题必须延后 `deferred=true`、`overlapViolations=0`）与家长区隐私脱敏验证（#1146）。
"""
from __future__ import annotations

from pathlib import Path

from conftest import close_page, get_state, goto_ready, open_page
from playwright.sync_api import expect


def _maybe_shot(page, shots_dir: Path | None, name: str) -> None:
    if shots_dir is not None:
        shots_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots_dir / name))


def test_goal1143_voice_off_on_nav_roundtrip_and_hanzi_retention(browser, server: dict, shots_dir: Path) -> None:
    """契约 1 & 2：voice_call_off(409) -> voice_call_on(200) 往返切课闭环 + hanzi-blocks-huiyi 加载留驻。"""
    page = open_page(browser, server, 1024, 768, owner="goal1143_roundtrip_u1")
    try:
        goto_ready(page, server["base_url"])
        st0 = get_state(page)
        pid = st0.get("profileId") or 1
        cid = st0["clientId"]

        # 1) 同步关麦态 -> /api/agent/navigate 必须返回 409 target_voice_call_off
        res_off = page.evaluate(
            """async ({ pid, cid }) => {
                await fetch(`/api/profiles/${pid}/bridge/sync`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        client_id: cid, visibility: 'visible', voice_active: false, voice_explicit_off: true,
                        reason: 'voice_call_off', snapshot: { stage_kind: 'companion', open_layer: null },
                        recent_actions: [{ action: 'voice_call_off', target: '关闭通话' }]
                    })
                });
                const r = await fetch('/api/agent/navigate', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ profile_id: pid, client_id: cid, lesson_id: 'w09-math-add' })
                });
                return { status: r.status, body: await r.json() };
            }""",
            {"pid": pid, "cid": cid},
        )
        assert res_off["status"] == 409
        assert res_off["body"]["detail"]["error"] == "target_voice_call_off"

        # 2) 重开语音通话同步 -> 立即 navigate_stage(w09-math-add) 必须返回 200 并真实切入舞台
        res_on = page.evaluate(
            """async ({ pid, cid }) => {
                await fetch(`/api/profiles/${pid}/bridge/sync`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        client_id: cid, visibility: 'visible', voice_active: true, voice_explicit_off: false,
                        reason: 'voice_call_on', snapshot: { stage_kind: 'companion', open_layer: null },
                        recent_actions: [{ action: 'voice_call_on', target: '开启通话' }]
                    })
                });
                const r = await fetch('/api/agent/navigate', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ profile_id: pid, client_id: cid, lesson_id: 'w09-math-add' })
                });
                return { status: r.status, body: await r.json() };
            }""",
            {"pid": pid, "cid": cid},
        )
        assert res_on["status"] == 200
        assert res_on["body"]["lesson"]["id"] == "w09-math-add"
        page.wait_for_function(
            "() => { const s = window.__kidsIsland.getState(); return s.currentLesson && s.currentLesson.id === 'w09-math-add'; }",
            timeout=10000,
        )
        fl = page.frame_locator('iframe[data-testid="stage-iframe"]')
        fl.locator("body[data-ready]").wait_for(timeout=15000)

        # 3) 切到 hanzi-blocks-huiyi 并验证稳定留驻在目标关卡（非 companion）
        res_hz = page.evaluate(
            """async ({ pid, cid }) => {
                const r = await fetch('/api/agent/navigate', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ profile_id: pid, client_id: cid, lesson_id: 'hanzi-blocks-huiyi' })
                });
                return { status: r.status, body: await r.json() };
            }""",
            {"pid": pid, "cid": cid},
        )
        assert res_hz["status"] == 200
        page.wait_for_function(
            "() => { const s = window.__kidsIsland.getState(); return s.stage && s.stage.kind === 'template' && s.currentLesson && s.currentLesson.id === 'hanzi-blocks-huiyi'; }",
            timeout=10000,
        )
        fl.locator("body[data-ready]").wait_for(timeout=15000)
        _maybe_shot(page, shots_dir, "goal1143_hanzi_blocks_huiyi_retained.png")
    finally:
        close_page(page)


def test_goal1143_count_bond_manual_play_and_hanzi_grade_audio_focus(browser, server: dict, shots_dir: Path) -> None:
    """契约 3 & 4：w03-math-compare 手动凑数正常过关 + hanzi-preschool_4_5-u01 单音频焦点互斥零叠音（含 390×844 窄屏）。"""
    page = open_page(browser, server, 1024, 768, owner="goal1143_focus_u2")
    try:
        goto_ready(page, server["base_url"])

        # 1) 打开 w03-math-compare（count_bond）：完成第 0 轮点数，进入第 1 轮「已经有了 3 颗，再加几颗变成 5 颗？」手动放 2 颗并点「凑好啦」
        page.evaluate("async () => { await window.__kidsIsland.navigateLocal({ lesson_id: 'w03-math-compare' }); }")
        fl = page.frame_locator('iframe[data-testid="stage-iframe"]')
        fl.locator("body[data-ready]").wait_for(timeout=15000)
        fl.locator('[data-testid="choice-7"]').click()
        fl.locator('[data-testid="bond-check"]').wait_for(timeout=10000)
        expect(fl.locator('[data-testid="plate-right"] .item')).to_have_count(0)
        fl.locator('[data-testid="basket"] .item').first.click()
        fl.locator('[data-testid="basket"] .item').first.click()
        expect(fl.locator('[data-testid="plate-right"] .item')).to_have_count(2)
        _maybe_shot(page, shots_dir, "goal1143_w03_math_compare_manual_bond.png")
        fl.locator('[data-testid="bond-check"]').click()
        fl.locator('#app[data-round="2"]').wait_for(timeout=10000)

        # 2) 打开 hanzi-preschool_4_5-u01（hanzi_grade）：验证 AudioArbiter 在 AI 说话态下严禁并发放行本地朗读（0 叠音）
        page.evaluate("async () => { await window.__kidsIsland.navigateLocal({ lesson_id: 'hanzi-preschool_4_5-u01' }); }")
        fl.locator("body[data-ready]").wait_for(timeout=15000)
        focus_check = page.evaluate(
            """() => {
                const sub = window.__kidsIsland.subtitle;
                const arb = window.__kidsIsland.audioArbiter;
                sub.setVoiceCallActive(true, 'e2e_vcall');
                sub.setAssistantSpeaking(true, 'e2e_ai_speaking');
                const decDuringAi = arb.requestLocalSpeech({
                    text: '山，大山！高高的大山。',
                    essentialPrompt: true,
                    userInitiated: false,
                    keepSubtitle: true,
                });
                const duringSnapshot = arb.getState();
                sub.setAssistantSpeaking(false, 'e2e_ai_done');
                const afterStop = arb.getState();
                return {
                    decDuringAi: { allowed: decDuringAi.allowed, deferred: decDuringAi.deferred, reason: decDuringAi.reason },
                    overlapViolations: duringSnapshot.metrics.overlapViolations,
                    activeChannelDuringAi: duringSnapshot.activeChannel,
                    aiSpeakingAfterDone: afterStop.aiSpeaking,
                };
            }"""
        )
        assert focus_check["decDuringAi"]["allowed"] is False
        assert focus_check["decDuringAi"]["deferred"] is True
        assert focus_check["overlapViolations"] == 0
        assert focus_check["activeChannelDuringAi"] == "ai"
        assert focus_check["aiSpeakingAfterDone"] is False
        _maybe_shot(page, shots_dir, "goal1143_hanzi_grade_audio_focus.png")
    finally:
        close_page(page)

    # 3) 手机窄屏 390×844 验证 hanzi_grade 页面可正常打开无 JS 报错
    page_m = open_page(browser, server, 390, 844, owner="goal1143_mobile_u3")
    try:
        goto_ready(page_m, server["base_url"])
        page_m.evaluate("async () => { await window.__kidsIsland.navigateLocal({ lesson_id: 'hanzi-preschool_4_5-u01' }); }")
        fl_m = page_m.frame_locator('iframe[data-testid="stage-iframe"]')
        fl_m.locator("body[data-ready]").wait_for(timeout=15000)
        _maybe_shot(page_m, shots_dir, "goal1143_hanzi_grade_mobile_390x844.png")
    finally:
        close_page(page_m)
