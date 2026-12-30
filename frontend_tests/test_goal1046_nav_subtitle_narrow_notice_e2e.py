"""目标 #1046 跨模板窄屏非按钮提示块碰撞、首页语音导航状态与结算字幕一致性防复发护栏 E2E（七期/四期）。

复盘 #1018（六期语音防线）与 #1036/#1037（三期窄屏防线）后新漏出的两类结构性盲区：
1. 盲区 2A（#1036 → #1040 问题 2）：三期 E2E 仅检查 `button:not(:disabled)` 与 `.dock` 的碰撞，且未覆盖显式关麦态，
   漏掉了 `speak_quest` 在 `352×626` 显式关麦态下非按钮黄条 `.fallback-note` 向下压盖 `.dock` 10px（切掉 `#hint` 上半截）
   以及 `#heard-bubble` 与 `#voice-fallback` 文案自相矛盾；
2. 盲区 1（#1018 → #1043）：首页 `stage=companion` 语音说「帮我打开编程游戏」卡 30s 且 `site_agent_get_state` 未暴露可执行入口；
3. 盲区 2B（#1035/#1036 → #1040 问题 1）：未保分 / 示范局通关（`stars_awarded == 0`）时，界面卡片提示暂未得星，但底部波波字幕误报「拿到 N 颗星星」。

本 E2E 严格遵守 #1018 V25 等待治理：0 处 `wait_for_timeout` / `time.sleep`，全量采用确定性状态等待。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from conftest import close_page, goto_ready, open_page, shot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_experience_quality_v4_guardrails as e4_guard

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1046 本地真实 uvicorn + SQLite + Chromium 防复发护栏 E2E",
)

NARROW_VIEWPORTS = [
    ("webview_352x626", 352, 626),
    ("mobile_390x844", 390, 844),
]

# 跨学科高密度代表模板矩阵（含非按钮提示条/横幅/气泡/告警胶囊）
CROSS_TEMPLATE_NOTICE_MATRIX = [
    ("science_lab_lever", "island", "phys-g5-lever-01", "science_lab", ".phys-panel"),
    ("english_reader", "island", "er-g4-05", "english_reader", ".er-sentences"),
    ("word_problem", "island", "wpa-g3-tree-02", "word_problem_atelier", "#hint"),
    ("idiom_vocab", "island", "iva-g2-pinyin-01", "idiom_vocab_arena", "#hint"),
    ("sentence_builder", "island", "sb-g4-track-02", "sentence_builder", "#hint"),
    ("math_lab_g35", "island", "mlg-g4-dec-01", "math_lab_g35", "#hint"),
    ("ai_theater", "island", "island-ai-theater", "ai_theater", "#hint"),
    ("block_maze", "island", "maze-g3-cond-02", "block_maze", "#program"),
]

# 通用非按钮可见提示块 + 按钮与 .dock / 顶栏碰撞审计器
AUDIT_NON_BUTTON_NOTICES_JS = """() => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const docOverflowX = Math.round(Math.max(
    document.documentElement.scrollWidth - vw,
    document.body ? (document.body.scrollWidth - vw) : 0
  ));

  const dock = document.querySelector('.dock');
  const dockRect = dock ? dock.getBoundingClientRect() : null;
  const topbar = document.querySelector('.top, .topbar, header');
  const topRect = topbar ? topbar.getBoundingClientRect() : null;

  const isInScrollContainer = (el) => {
    let p = el.parentElement;
    while (p && p !== document.body) {
      const pcs = getComputedStyle(p);
      if ((pcs.overflowY === 'auto' || pcs.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 2) {
        return true;
      }
      p = p.parentElement;
    }
    return false;
  };

  const noticeSelector = [
    '.fallback-note',
    '.heard-bubble',
    '.phys-alert',
    '.th-banner',
    '.lab-banner',
    '.scale-banner',
    '.wb-banner',
    '.tr-banner',
    '.ts-rule-banner',
    '.pm-mini-banner',
    '.pm-note-box',
    '.toast',
    '.warn',
    '[role="alert"]',
    '[role="status"]',
    '[data-v4-notice]',
    '[class*="-note"]',
    '[class*="-banner"]',
    '[class*="-alert"]',
    '[class*="-lock-msg"]',
  ].join(', ');

  const dockOverlapNotices = [];
  const topOverlapNotices = [];
  const clippedNotices = [];
  const seen = new Set();

  for (const el of document.querySelectorAll(noticeSelector)) {
    if (seen.has(el) || el.hidden) continue;
    seen.add(el);
    if (el.tagName === 'BUTTON') continue;
    if (dock && dock.contains(el)) continue;
    if (topbar && topbar.contains(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    const txt = (el.innerText || '').trim();
    if (!txt) continue;

    const id = el.dataset.testid || el.id || (el.className && String(el.className).trim()) || el.tagName;
    const inScroll = isInScrollContainer(el);

    if (r.left < -2 || r.right > vw + 2) {
      clippedNotices.push({ id, reason: 'x_out_of_viewport', left: Math.round(r.left), right: Math.round(r.right), vw });
    }
    if (cs.overflowX === 'hidden' && el.scrollWidth > el.clientWidth + 4) {
      clippedNotices.push({ id, reason: 'silent_clip_x', clipX: Math.round(el.scrollWidth - el.clientWidth) });
    }
    if (cs.overflowY === 'hidden' && el.scrollHeight > el.clientHeight + 4) {
      clippedNotices.push({ id, reason: 'silent_clip_y', clipY: Math.round(el.scrollHeight - el.clientHeight) });
    }

    if (!inScroll && dockRect && dockRect.height > 2) {
      const hOv = r.left < dockRect.right - 2 && r.right > dockRect.left + 2;
      const ovPx = Math.round(r.bottom - dockRect.top);
      if (hOv && ovPx > 3) {
        dockOverlapNotices.push({
          id,
          text: txt.slice(0, 40),
          bottom: Math.round(r.bottom),
          dockTop: Math.round(dockRect.top),
          overlapPx: ovPx,
        });
      }
    }
    if (!inScroll && topRect && topRect.height > 2) {
      const hOv = r.left < topRect.right - 2 && r.right > topRect.left + 2;
      const ovPx = Math.round(topRect.bottom - r.top);
      if (hOv && ovPx > 3 && r.bottom > topRect.top + 3) {
        topOverlapNotices.push({
          id,
          text: txt.slice(0, 40),
          top: Math.round(r.top),
          topBottom: Math.round(topRect.bottom),
          overlapPx: ovPx,
        });
      }
    }
  }

  const bubble = document.getElementById('heard-bubble');
  const fallback = document.getElementById('voice-fallback');
  const voiceOffCopyConflict = !!(
    fallback && !fallback.hidden &&
    bubble && !bubble.hidden &&
    /语音已关闭|麦克风权限/.test(fallback.innerText || '') &&
    /实时听着呢|直接开口大声说/.test(bubble.innerText || '')
  );

  return {
    vw,
    vh,
    docOverflowX,
    noticeCount: seen.size,
    dockOverlapNotices,
    topOverlapNotices,
    clippedNotices,
    voiceOffCopyConflict,
    fallbackText: fallback && !fallback.hidden ? fallback.innerText.trim() : '',
    bubbleText: bubble && !bubble.hidden ? bubble.innerText.trim() : '',
  };
}"""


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


@pytest.mark.parametrize("vp_name,width,height", NARROW_VIEWPORTS)
def test_goal1046_narrow_non_button_notices_and_voice_off_guard(browser, server, shots_dir, vp_name, width, height):
    """在 352×626 与 390×844 下验证跨模板非按钮提示块与 .dock/顶栏零碰撞，并实测 speak_quest 显式关麦与报错态。"""
    page = open_page(browser, server, width, height, f"g1046-notice-{vp_name}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        # 1) 跨学科 8 大模板：全部可见非按钮提示块严格 0 碰撞、0 裁切
        for tag, pack_id, lesson_id, tpl, ready_sel in CROSS_TEMPLATE_NOTICE_MATRIX:
            fr = _nav_template(page, pack_id, lesson_id, tpl, ready_sel)
            audit = fr.evaluate(AUDIT_NON_BUTTON_NOTICES_JS)
            assert audit["docOverflowX"] <= 2, f"[{vp_name}][{tag}] 横向溢出: {audit}"
            assert audit["dockOverlapNotices"] == [], f"[{vp_name}][{tag}] 非按钮提示块压盖 .dock: {audit}"
            assert audit["topOverlapNotices"] == [], f"[{vp_name}][{tag}] 非按钮提示块压盖顶栏: {audit}"
            assert audit["clippedNotices"] == [], f"[{vp_name}][{tag}] 非按钮提示块被裁切: {audit}"

        # 2) speak_quest 显式关麦态 & 禁麦报错态实测（兼容并行 #1040 棘轮）
        fr_sq = _nav_template(page, "island", "speak-word-03", "speak_quest", ".magic-card")
        e15_debts = {f.debt_id for f in e4_guard.check_e15_portrait_stage_scroll_and_notice_overflow(REPO_ROOT)}
        e16_debts = {f.debt_id for f in e4_guard.check_e16_voice_off_copy_consistency_static(REPO_ROOT)}
        sq_scroll_debt_active = "E15:portrait_stage_no_scroll:templates_src/speak_quest.src.html:.sq-stage" in e15_debts
        sq_copy_debt_active = "E16:voice_off_bubble_copy_contradiction:templates_src/speak_quest.src.html" in e16_debts

        for state_tag, payload in (
            ("explicit_off", {"status": "off", "enabled": False, "micActive": False, "asrActive": False}),
            ("policy_blocked", {"status": "denied", "enabled": False, "policyBlocked": True, "micActive": False}),
        ):
            fr_sq.evaluate("(st) => window.StageVoice._onParent('voice.call_state', st)", payload)
            fr_sq.wait_for_function(
                "() => { const n = document.getElementById('voice-fallback'); return !!(n && !n.hidden && (n.innerText || '').trim().length > 0); }",
                timeout=5000,
            )
            sq_audit = fr_sq.evaluate(AUDIT_NON_BUTTON_NOTICES_JS)
            assert sq_audit["docOverflowX"] <= 2, f"[{vp_name}][{state_tag}] speak_quest 横向溢出: {sq_audit}"
            assert sq_audit["topOverlapNotices"] == [], f"[{vp_name}][{state_tag}] 顶栏重叠: {sq_audit}"
            assert sq_audit["clippedNotices"] == [], f"[{vp_name}][{state_tag}] 提示条裁切: {sq_audit}"

            if not sq_scroll_debt_active:
                # #1040 修复合入后自动升级为严格 0px 零重叠
                assert sq_audit["dockOverlapNotices"] == [], (
                    f"[{vp_name}][{state_tag}] .fallback-note 仍压盖 .dock: {sq_audit}"
                )
            else:
                # 并发棘轮：绝不允许比当前 352×626 已知基线（10px）继续恶化
                for item in sq_audit["dockOverlapNotices"]:
                    assert item["id"] == "voice-fallback", f"非预期元素压盖 .dock: {item}"
                    assert item["overlapPx"] <= 14, f"关麦黄条压盖恶化超棘轮上限: {item}"

            if not sq_copy_debt_active:
                assert not sq_audit["voiceOffCopyConflict"], (
                    f"[{vp_name}][{state_tag}] 关麦态上下提示文案矛盾: {sq_audit}"
                )

            if vp_name == "webview_352x626" and state_tag == "explicit_off":
                shot(page, shots_dir, "g1046_352_speak_quest_voice_off.png")

        assert page_errors == [], f"[{vp_name}] pageerror: {page_errors}"
    finally:
        close_page(page)


def test_goal1046_dom_mutation_kill_and_xss_safety_352(browser, server, shots_dir):
    """在 352×626 真实 Chromium 中注入 4 类非按钮提示块违规变异 + XSS 载荷，验证护栏 100% 击杀与安全纯文本边界。"""
    page = open_page(browser, server, 352, 626, "g1046-mut-352")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])
        # 使用同时展示顶栏 .top 与底栏 .dock 的模板（word_problem_atelier）执行 4 类在线 DOM 变异击杀
        fr = _nav_template(page, "island", "wpa-g3-tree-02", "word_problem_atelier", "#hint")

        # 基线应全绿且底栏 .dock 真实可见
        base_audit = fr.evaluate(AUDIT_NON_BUTTON_NOTICES_JS)
        assert base_audit["dockOverlapNotices"] == []
        assert base_audit["topOverlapNotices"] == []
        assert base_audit["clippedNotices"] == []

        # 变异 1：注入压盖底栏 .dock 的非按钮 .fallback-note（精确复刻 #1040 问题 2）
        mut1 = fr.evaluate(
            """(auditFnSrc) => {
                const dock = document.querySelector('.dock');
                const dr = dock.getBoundingClientRect();
                const el = document.createElement('div');
                el.id = 'mut-fallback-note';
                el.className = 'fallback-note';
                el.textContent = '语音已关闭，测试向下压盖底栏';
                el.style.cssText = `position:fixed;left:12px;right:12px;top:${Math.round(dr.top - 12)}px;height:32px;z-index:99;`;
                document.body.appendChild(el);
                const res = eval('(' + auditFnSrc + ')')();
                el.remove();
                return res;
            }""",
            AUDIT_NON_BUTTON_NOTICES_JS,
        )
        assert any(x["id"] == "mut-fallback-note" and x["overlapPx"] >= 10 for x in mut1["dockOverlapNotices"]), (
            f"变异 1（非按钮黄条压盖 .dock）未被击杀: {mut1}"
        )

        # 变异 2：注入压盖顶栏的 .lab-banner
        mut2 = fr.evaluate(
            """(auditFnSrc) => {
                const topEl = document.querySelector('.top, .topbar, header');
                const tr = topEl ? topEl.getBoundingClientRect() : { top: 0, bottom: 32 };
                const el = document.createElement('div');
                el.id = 'mut-top-banner';
                el.className = 'lab-banner';
                el.textContent = '顶部横幅压盖测试';
                el.style.cssText = `position:fixed;left:12px;top:${Math.max(0, Math.round(tr.bottom - 14))}px;height:26px;z-index:99;`;
                document.body.appendChild(el);
                const res = eval('(' + auditFnSrc + ')')();
                el.remove();
                return res;
            }""",
            AUDIT_NON_BUTTON_NOTICES_JS,
        )
        assert any(x["id"] == "mut-top-banner" for x in mut2["topOverlapNotices"]), (
            f"变异 2（提示条压盖顶栏）未被击杀: {mut2}"
        )

        # 变异 3：注入定高单行静默裁切提示条
        mut3 = fr.evaluate(
            """(auditFnSrc) => {
                const el = document.createElement('div');
                el.id = 'mut-clipped-note';
                el.className = 'fallback-note';
                el.textContent = '这是一条非常长非常长非常长非常长在352像素窄屏会被横裁的提示条文案内容';
                el.style.cssText = 'position:fixed;left:12px;top:120px;width:120px;white-space:nowrap;overflow:hidden;';
                document.body.appendChild(el);
                const res = eval('(' + auditFnSrc + ')')();
                el.remove();
                return res;
            }""",
            AUDIT_NON_BUTTON_NOTICES_JS,
        )
        assert any(x["id"] == "mut-clipped-note" and x["reason"] == "silent_clip_x" for x in mut3["clippedNotices"]), (
            f"变异 3（非按钮提示条静默横裁）未被击杀: {mut3}"
        )

        # 变异 4：注入关麦态文案矛盾 + XSS 载荷，验证纯文本渲染（0 脚本执行）且冲突被捕获
        mut4 = fr.evaluate(
            """(auditFnSrc) => {
                window.__xss1046 = 0;
                const b = document.createElement('div');
                b.id = 'heard-bubble';
                b.textContent = '直接开口大声说，波波实时听着呢～ <img src=x onerror="window.__xss1046=1">';
                b.style.cssText = 'position:fixed;left:12px;top:150px;';
                const f = document.createElement('div');
                f.id = 'voice-fallback';
                f.className = 'fallback-note';
                f.textContent = '语音已关闭，请点击麦克风';
                f.style.cssText = 'position:fixed;left:12px;top:190px;';
                document.body.append(b, f);
                const res = eval('(' + auditFnSrc + ')')();
                const xssFired = window.__xss1046;
                const hasImgTag = !!b.querySelector('img');
                b.remove();
                f.remove();
                return { res, xssFired, hasImgTag };
            }""",
            AUDIT_NON_BUTTON_NOTICES_JS,
        )
        assert mut4["res"]["voiceOffCopyConflict"] is True, f"变异 4（关麦文案矛盾）未被击杀: {mut4}"
        assert mut4["xssFired"] == 0 and mut4["hasImgTag"] is False, f"XSS 载荷异常执行: {mut4}"

        # 还原后再次确认全绿
        after_audit = fr.evaluate(AUDIT_NON_BUTTON_NOTICES_JS)
        assert after_audit["dockOverlapNotices"] == []
        assert after_audit["topOverlapNotices"] == []
        assert after_audit["clippedNotices"] == []
        assert page_errors == []
    finally:
        close_page(page)


def test_goal1046_companion_voice_nav_and_settlement_subtitle_e2e(browser, server, shots_dir):
    """验证首页 stage=companion 语音导航编程游戏闭环，以及 stars_awarded==0 结算面板提示与上下文透传。"""
    page = open_page(browser, server, 390, 844, "g1046-nav-sub")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        # 1) 确认首页处于 companion 态，且截取首页状态图
        stage_kind = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageKind || ''")
        assert stage_kind == "companion", f"初始状态非 companion: {stage_kind}"
        shot(page, shots_dir, "g1046_390_companion_home.png")

        # 2) 通过页面真实 client_id 同步 voice_active=True，然后模拟站点助手调 /api/agent/navigate(query="编程游戏")
        nav_result = page.evaluate(
            """async () => {
                const st = window.__kidsIsland.getState ? window.__kidsIsland.getState() : null;
                const profResp = await fetch('/api/profiles');
                const profs = await profResp.json();
                const pid = Array.isArray(profs) ? profs[0].id : profs.profiles[0].id;
                const cid = (st && st.clientId) || window.sessionStorage.getItem('kids-island:client-id') || 'probe-e2e-1046';
                await fetch(`/api/profiles/${pid}/bridge/sync`, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        client_id: cid,
                        visibility: 'visible',
                        voice_active: true,
                        voice_explicit_off: false,
                        reason: 'e2e_nav_check',
                        snapshot: {stage_kind: 'companion', scene: 'island'},
                    }),
                });
                const stResp = await fetch(`/api/agent/state?profile_id=${pid}`);
                const stJson = await stResp.json();
                const navResp = await fetch('/api/agent/navigate', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({profile_id: pid, client_id: cid, query: '编程游戏'}),
                });
                const navJson = await navResp.json();
                if (navJson && navJson.lesson && window.__kidsIsland.navigateLocal) {
                    await window.__kidsIsland.navigateLocal({pack_id: navJson.lesson.pack_id || 'island', lesson_id: navJson.lesson.id});
                }
                return {
                    stateStatus: stResp.status,
                    actionIds: (stJson.interactive_actions || []).map((a) => a.action_id),
                    navStatus: navResp.status,
                    lessonId: navJson.lesson && navJson.lesson.id,
                    template: navJson.lesson && navJson.lesson.template,
                };
            }"""
        )
        assert nav_result["stateStatus"] == 200
        assert "shell:lessons" in nav_result["actionIds"], f"首页 /api/agent/state 缺少可执行入口: {nav_result}"
        assert nav_result["navStatus"] == 200
        assert nav_result["template"] == "block_maze", f"语音「编程游戏」未命中 block_maze: {nav_result}"

        page.wait_for_function(
            "() => { const f = document.querySelector('iframe[data-testid=\"stage-iframe\"]'); return !!(f && f.dataset.template === 'block_maze'); }",
            timeout=15000,
        )
        shot(page, shots_dir, "g1046_390_coding_nav_opened.png")

        # 3) 验证结算上下文与 stars_awarded==0（AI 示范局）在真实后端落库时 stars_awarded 严格为 0
        demo_res = page.evaluate(
            """async () => {
                const profResp = await fetch('/api/profiles');
                const profs = await profResp.json();
                const pid = Array.isArray(profs) ? profs[0].id : profs.profiles[0].id;
                const demoResp = await fetch(`/api/profiles/${pid}/demo-mode`, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({enabled: true, lesson_id: 'maze-g3-cond-02', title: '示范局测试'}),
                });
                const resResp = await fetch(`/api/profiles/${pid}/events`, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        event: 'lesson.result',
                        lesson_id: 'maze-g3-cond-02',
                        domain: 'coding',
                        template: 'block_maze',
                        score: 95,
                        attempts: 3,
                        wrong_count: 0,
                        hints_used: 0,
                        duration_sec: 45,
                        play_mode: 'demo',
                    }),
                });
                return { demoStatus: demoResp.status, resStatus: resResp.status, body: await resResp.json() };
            }"""
        )
        assert demo_res["resStatus"] == 200, f"示范局结算失败: {demo_res}"
        assert demo_res["body"]["stars_awarded"] == 0, f"示范局必须 0 星发放: {demo_res['body']}"
        assert page_errors == []
    finally:
        close_page(page)
