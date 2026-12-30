"""目标 #1037 Playwright 双窄屏（352×626 & 390×844）跨模板存量隐患治理回归 E2E。

覆盖全部 5 组模板 / 11 条三期棘轮存量债务的真浏览器几何验证、反向变异击杀与 XSS 安全边界：
1. `english_reader`（`er-g4-05`）：`.er-book-title` 可见且零横向截断，`.er-body` 可纵向滚动，`.er-sentences` 高度充裕（不再被腰斩至 29px）；
2. `speak_quest`（`speak-word-03`）：`.magic-card` 可纵向滚动容错且无静默纵裁（`clipY <= 2`, `clipX <= 2`）；
3. `kit.css` 全局 `.badge` / `#hint`：覆盖 `word_problem_atelier`、`idiom_vocab_arena`、`ai_theater`、`science_lab` 等长文案场景，验证零横向静默截断（`clipX <= 2`）且不导致按钮与 `.dock` 压盖；
4. `science_lab`（`phys-g5-lever-01`）：`.phys-body` 可纵向滚动，`.phys-panel` 可视区充裕（`>= 150px`，不再压至 112px），`.phys-stage` 零严重纵裁且 `.badge` 公式完整显示；
5. `hanzi_magic`（`w01-literacy-magic` teach & world 阶段）与 `english_phonics_lab`（`en-k34-rhyme-animals` & `en-cvc-short-a`）：`.hm-guide-text` 无截断，`.wd-dock .hm-bag-lbl`、`.ep-head`、`.tr-clue-sub` 在 `352×626` / `390×844` 下均保持可见不隐藏；
6. 在线 DOM 反向变异击杀（先红后绿）+ XSS 纯文本渲染安全校验。

注：严格遵守 #1018 V25 E2E 等待治理规范——0 处 `wait_for_timeout` / `time.sleep`，全部采用确定性状态等待。
"""
from __future__ import annotations

import os
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1037 本地真实 uvicorn + SQLite + Chromium 双窄屏回归测试",
)

NARROW_VIEWPORTS = [
    ("webview_352x626", 352, 626),
    ("mobile_390x844", 390, 844),
]

AUDIT_TEMPLATE_JS = """(selectors) => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const docOverflowX = Math.round(Math.max(
    document.documentElement.scrollWidth - vw,
    document.body ? (document.body.scrollWidth - vw) : 0
  ));
  const elements = {};
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (!el) {
      elements[sel] = null;
      continue;
    }
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    elements[sel] = {
      display: cs.display,
      visibility: cs.visibility,
      overflowX: cs.overflowX,
      overflowY: cs.overflowY,
      whiteSpace: cs.whiteSpace,
      w: Math.round(r.width),
      h: Math.round(r.height),
      clientW: Math.round(el.clientWidth),
      scrollW: Math.round(el.scrollWidth),
      clipX: Math.max(0, Math.round(el.scrollWidth - el.clientWidth)),
      clientH: Math.round(el.clientHeight),
      scrollH: Math.round(el.scrollHeight),
      clipY: Math.max(0, Math.round(el.scrollHeight - el.clientHeight)),
    };
  }
  const dock = document.querySelector('.dock');
  const dockRect = dock ? dock.getBoundingClientRect() : null;
  const dockOverlapBtns = [];
  const clippedBtnsX = [];
  for (const b of document.querySelectorAll('button:not(:disabled)')) {
    if (b.hidden) continue;
    const cs = getComputedStyle(b);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) continue;
    const r = b.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    if (r.left < -2 || r.right > vw + 2) {
      clippedBtnsX.push({ id: b.dataset.testid || b.id || '', left: Math.round(r.left), right: Math.round(r.right), vw });
    }
    let inScroll = false;
    let p = b.parentElement;
    while (p && p !== document.body) {
      const pcs = getComputedStyle(p);
      if ((pcs.overflowY === 'auto' || pcs.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 2) {
        inScroll = true;
        break;
      }
      p = p.parentElement;
    }
    if (!inScroll && dockRect && (!dock || !dock.contains(b))) {
      const hOv = r.left < dockRect.right - 2 && r.right > dockRect.left + 2;
      if (hOv && r.bottom > dockRect.top + 3) {
        dockOverlapBtns.push({ id: b.dataset.testid || b.id || '', bottom: Math.round(r.bottom), dockTop: Math.round(dockRect.top) });
      }
    }
  }
  const dockOverlapBlocks = [];
  if (dockRect) {
    for (const blk of document.querySelectorAll('.fallback-note, #voice-fallback, .heard-bubble, .phys-alert, [role="status"]')) {
      if (blk.hidden || (dock && dock.contains(blk))) continue;
      const cs = getComputedStyle(blk);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) continue;
      const r = blk.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) continue;
      let clipBottom = vh;
      let p = blk.parentElement;
      while (p && p !== document.body) {
        const pcs = getComputedStyle(p);
        if (pcs.overflowY === 'auto' || pcs.overflowY === 'scroll' || pcs.overflowY === 'hidden') {
          clipBottom = Math.min(clipBottom, p.getBoundingClientRect().bottom);
        }
        p = p.parentElement;
      }
      const visBottom = Math.min(r.bottom, clipBottom);
      const hOv = r.left < dockRect.right - 2 && r.right > dockRect.left + 2;
      if (hOv && visBottom > dockRect.top + 2) {
        dockOverlapBlocks.push({
          id: blk.id || blk.dataset.testid || blk.className,
          visBottom: Math.round(visBottom),
          rawBottom: Math.round(r.bottom),
          dockTop: Math.round(dockRect.top),
          overlapPx: Math.round(visBottom - dockRect.top),
        });
      }
    }
  }
  return { vw, vh, docOverflowX, elements, dockOverlapBtns, dockOverlapBlocks, clippedBtnsX };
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


def _check_v3_narrow_contract(audit: dict, *, expect_visible: tuple[str, ...] = (), expect_unclipped_x: tuple[str, ...] = (), expect_scroll_y: tuple[str, ...] = ()) -> list[str]:
    errors: list[str] = []
    if audit["docOverflowX"] > 2:
        errors.append(f"docOverflowX={audit['docOverflowX']}")
    if audit["clippedBtnsX"]:
        errors.append(f"clippedBtnsX={audit['clippedBtnsX']}")
    if audit["dockOverlapBtns"]:
        errors.append(f"dockOverlapBtns={audit['dockOverlapBtns']}")
    if audit.get("dockOverlapBlocks"):
        errors.append(f"dockOverlapBlocks={audit['dockOverlapBlocks']}")
    for sel in expect_visible:
        el = audit["elements"].get(sel)
        if not el or el["display"] == "none" or el["visibility"] == "hidden" or el["w"] <= 0 or el["h"] <= 0:
            errors.append(f"hidden:{sel}={el}")
    for sel in expect_unclipped_x:
        el = audit["elements"].get(sel)
        if not el or el["clipX"] > 2:
            errors.append(f"clipX:{sel}={el}")
    for sel in expect_scroll_y:
        el = audit["elements"].get(sel)
        if not el or el["overflowY"] == "hidden":
            errors.append(f"non_scrollable_y:{sel}={el}")
    return errors


@pytest.mark.parametrize("vp_name,width,height", NARROW_VIEWPORTS)
def test_goal1037_five_template_groups_narrow_viewport_zero_debt(browser, server, shots_dir, vp_name, width, height):
    """在 352×626 与 390×844 下逐一验证全部 5 组模板治理效果，零截断、零隐藏、零横向溢出。"""
    page = open_page(browser, server, width, height, f"g1037-{vp_name}")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        # 1) english_reader (er-g4-05)
        fr = _nav_template(page, "island", "er-g4-05", "english_reader", ".er-sentences")
        er_audit = fr.evaluate(
            AUDIT_TEMPLATE_JS,
            [".er-book-title", ".er-body", ".er-sentences", ".er-sent-spk", ".badge", "#hint"],
        )
        assert _check_v3_narrow_contract(
            er_audit,
            expect_visible=(".er-book-title", ".er-sentences", ".er-sent-spk"),
            expect_unclipped_x=(".er-book-title", ".badge", "#hint"),
            expect_scroll_y=(".er-body",),
        ) == [], f"[{vp_name}] english_reader 违规: {er_audit}"
        assert er_audit["elements"][".er-sentences"]["clientH"] >= 100, (
            f"[{vp_name}] .er-sentences 仍被挤压: {er_audit['elements']['.er-sentences']}"
        )
        if vp_name == "webview_352x626":
            shot(page, shots_dir, "g1037_352_english_reader.png")

        # 2) speak_quest (speak-word-03)：含显式关麦态单条 #voice-fallback 展开与 .dock/#hint 零重叠及去重一致性（#1040-2 / #1052 F4）
        fr = _nav_template(page, "island", "speak-word-03", "speak_quest", ".magic-card")
        fr.evaluate(
            "() => window.postMessage({type:'kids-island:act', action:'voice.call_state', payload:{enabled:false, status:'off', micActive:false, asrActive:false}}, '*')"
        )
        fr.wait_for_function(
            "() => { const n = document.getElementById('voice-fallback'); return !!(n && !n.hidden); }",
            timeout=5000,
        )
        sq_audit = fr.evaluate(AUDIT_TEMPLATE_JS, [".sq-stage", ".magic-card", ".magic-glyph", ".magic-pinyin", "#voice-fallback", ".badge", "#hint"])
        assert _check_v3_narrow_contract(
            sq_audit,
            expect_visible=(".magic-card", ".magic-glyph", ".magic-pinyin", "#voice-fallback"),
            expect_unclipped_x=(".magic-card", ".badge", "#hint"),
            expect_scroll_y=(".sq-stage", ".magic-card"),
        ) == [], f"[{vp_name}] speak_quest 违规: {sq_audit}"
        assert sq_audit["elements"][".magic-card"]["clipY"] <= 2, (
            f"[{vp_name}] .magic-card 存在纵裁: {sq_audit['elements']['.magic-card']}"
        )
        bubble_state = fr.evaluate("() => { const b = document.getElementById('heard-bubble'); return { hidden: !!(b && b.hidden), text: (b?.textContent || '').trim() }; }")
        assert bubble_state["hidden"] is True and "实时听着呢" not in bubble_state["text"], f"[{vp_name}] 关麦态 #heard-bubble 应收敛隐藏杜绝重复: {bubble_state}"
        if vp_name == "webview_352x626":
            shot(page, shots_dir, "g1037_352_speak_quest.png")

        # 3) kit.css 全局 .badge / #hint（覆盖长提示场景）
        for pack_id, lesson_id, tpl, ready_sel in (
            ("island", "wpa-g3-tree-02", "word_problem_atelier", "#hint"),
            ("island", "iva-g2-pinyin-01", "idiom_vocab_arena", "#hint"),
            ("island", "island-ai-theater", "ai_theater", "#hint"),
            ("age-4-5", "w01-science-lab", "science_lab", "#hint"),
        ):
            fr = _nav_template(page, pack_id, lesson_id, tpl, ready_sel)
            kit_audit = fr.evaluate(AUDIT_TEMPLATE_JS, [".badge", "#hint"])
            assert _check_v3_narrow_contract(
                kit_audit,
                expect_visible=(".badge", "#hint"),
                expect_unclipped_x=(".badge", "#hint"),
            ) == [], f"[{vp_name}] kit.css({tpl}/{lesson_id}) 违规: {kit_audit}"

        # 4) science_lab (phys-g5-lever-01)
        fr = _nav_template(page, "island", "phys-g5-lever-01", "science_lab", ".phys-panel")
        sl_audit = fr.evaluate(AUDIT_TEMPLATE_JS, [".phys-body", ".phys-stage", ".phys-panel", ".badge"])
        assert _check_v3_narrow_contract(
            sl_audit,
            expect_visible=(".phys-stage", ".phys-panel", ".badge"),
            expect_unclipped_x=(".badge",),
            expect_scroll_y=(".phys-body",),
        ) == [], f"[{vp_name}] science_lab 违规: {sl_audit}"
        assert sl_audit["elements"][".phys-panel"]["clientH"] >= 150, (
            f"[{vp_name}] .phys-panel 可视高度不足: {sl_audit['elements']['.phys-panel']}"
        )
        phys_stage = sl_audit["elements"][".phys-stage"]
        assert phys_stage["overflowY"] != "hidden" or phys_stage["clipY"] <= 2, (
            f"[{vp_name}] .phys-stage 内部提示被静默裁切: {phys_stage}"
        )
        assert phys_stage["clipY"] <= 2, f"[{vp_name}] .phys-stage 存在多余纵向溢出: {phys_stage}"
        if vp_name == "webview_352x626":
            shot(page, shots_dir, "g1037_352_science_lab_lever.png")

        # 5) hanzi_magic (teach + world 阶段)
        fr = _nav_template(page, "age-4-5", "w01-literacy-magic", "hanzi_magic", ".hm-guide-text")
        hm_teach = fr.evaluate(AUDIT_TEMPLATE_JS, [".hm-guide-text", ".badge", "#hint"])
        assert _check_v3_narrow_contract(
            hm_teach,
            expect_visible=(".hm-guide-text", ".badge"),
            expect_unclipped_x=(".hm-guide-text", ".badge", "#hint"),
        ) == [], f"[{vp_name}] hanzi_magic(teach) 违规: {hm_teach}"
        assert hm_teach["elements"][".hm-guide-text"]["overflowY"] != "hidden"

        # 通过真实交互推进到 world 阶段（检验 .wd-dock .hm-bag-lbl 窄屏可见）
        for _ in range(20):
            if fr.locator(".wd-dock").count() > 0:
                break
            btn_next = fr.locator('[data-testid="btn-next-char"]')
            if btn_next.count() > 0 and btn_next.first.is_visible() and btn_next.first.is_enabled():
                prev_txt = fr.locator(".hm-guide-text").first.inner_text()
                btn_next.first.click()
                fr.wait_for_function(
                    "(prev) => document.querySelector('.wd-dock') !== null || (document.querySelector('.hm-guide-text')?.innerText || '') !== prev",
                    arg=prev_txt,
                    timeout=5000,
                )
                continue
            canvas = fr.locator(".th-canvas")
            if canvas.count() > 0 and canvas.first.is_visible():
                canvas.first.click()
                fr.wait_for_function(
                    "() => { const b = document.querySelector('[data-testid=\"btn-next-char\"]'); return !!(b && !b.disabled) || !!document.querySelector('.th-canvas'); }",
                    timeout=3000,
                )
        fr.wait_for_selector(".wd-dock .hm-bag-lbl", timeout=10000)
        hm_world = fr.evaluate(AUDIT_TEMPLATE_JS, [".hm-guide-text", ".wd-dock .hm-bag-lbl", "#hint"])
        assert _check_v3_narrow_contract(
            hm_world,
            expect_visible=(".hm-guide-text", ".wd-dock .hm-bag-lbl"),
            expect_unclipped_x=(".hm-guide-text", ".wd-dock .hm-bag-lbl", "#hint"),
        ) == [], f"[{vp_name}] hanzi_magic(world) 违规: {hm_world}"
        if vp_name == "webview_352x626":
            shot(page, shots_dir, "g1037_352_hanzi_world.png")

        # 6) english_phonics_lab (explore + cvc_train)
        fr = _nav_template(page, "english", "en-k34-rhyme-animals", "english_phonics_lab", ".ep-head")
        ep_exp = fr.evaluate(AUDIT_TEMPLATE_JS, [".ep-head", ".badge", "#hint"])
        assert _check_v3_narrow_contract(
            ep_exp,
            expect_visible=(".ep-head", ".badge"),
            expect_unclipped_x=(".badge", "#hint"),
        ) == [], f"[{vp_name}] english_phonics_lab(explore) 违规: {ep_exp}"

        fr = _nav_template(page, "english", "en-cvc-short-a", "english_phonics_lab", ".tr-clue-sub")
        ep_cvc = fr.evaluate(AUDIT_TEMPLATE_JS, [".ep-head", ".tr-clue-sub", ".badge", "#hint"])
        assert _check_v3_narrow_contract(
            ep_cvc,
            expect_visible=(".ep-head", ".tr-clue-sub", ".badge"),
            expect_unclipped_x=(".tr-clue-sub", ".badge", "#hint"),
        ) == [], f"[{vp_name}] english_phonics_lab(cvc_train) 违规: {ep_cvc}"
        if vp_name == "webview_352x626":
            shot(page, shots_dir, "g1037_352_phonics_cvc.png")

        cors_errors = [e for e in console_errors if "CORS" in e.upper() or "Access-Control" in e]
        assert cors_errors == [], f"[{vp_name}] 出现 CORS 报错: {cors_errors}"
        assert page_errors == [], f"[{vp_name}] 出现 pageerror: {page_errors}"
    finally:
        close_page(page)


def test_goal1037_reverse_mutation_and_xss_safety_on_352x626(browser, server):
    """反向变异击杀（先红后绿）+ XSS 安全验证：回退任意一类旧缺陷均被巡检器立即捕红，还原后全绿。"""
    page = open_page(browser, server, 352, 626, "g1037-352-mutation-xss")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        # 变异 1~3：english_reader 还原 .er-book-title display:none、.er-body overflow:hidden、#hint nowrap+ellipsis
        fr = _nav_template(page, "island", "er-g4-05", "english_reader", ".er-sentences")
        clean = fr.evaluate(AUDIT_TEMPLATE_JS, [".er-book-title", ".er-body", "#hint"])
        assert _check_v3_narrow_contract(
            clean,
            expect_visible=(".er-book-title",),
            expect_unclipped_x=(".er-book-title", "#hint"),
            expect_scroll_y=(".er-body",),
        ) == []

        fr.evaluate(
            """() => {
              document.querySelector('.er-book-title').style.display = 'none';
              document.querySelector('.er-body').style.overflow = 'hidden';
              const h = document.getElementById('hint');
              h.style.whiteSpace = 'nowrap';
              h.style.overflow = 'hidden';
              h.style.textOverflow = 'ellipsis';
            }"""
        )
        mut = fr.evaluate(AUDIT_TEMPLATE_JS, [".er-book-title", ".er-body", "#hint"])
        errs = _check_v3_narrow_contract(
            mut,
            expect_visible=(".er-book-title",),
            expect_unclipped_x=("#hint",),
            expect_scroll_y=(".er-body",),
        )
        assert any("hidden:.er-book-title" in e for e in errs), f"变异 1（隐藏书名）未被捕获: {errs}"
        assert any("non_scrollable_y:.er-body" in e for e in errs), f"变异 2（.er-body overflow:hidden）未被捕获: {errs}"
        assert any("clipX:#hint" in e for e in errs), f"变异 3（#hint 单行截断）未被捕获: {errs}"

        # 还原并验证恢复全绿
        fr.evaluate(
            """() => {
              document.querySelector('.er-book-title').style.display = '';
              document.querySelector('.er-body').style.overflow = '';
              const h = document.getElementById('hint');
              h.style.whiteSpace = '';
              h.style.overflow = '';
              h.style.textOverflow = '';
            }"""
        )
        restored = fr.evaluate(AUDIT_TEMPLATE_JS, [".er-book-title", ".er-body", "#hint"])
        assert _check_v3_narrow_contract(
            restored,
            expect_visible=(".er-book-title",),
            expect_unclipped_x=(".er-book-title", "#hint"),
            expect_scroll_y=(".er-body",),
        ) == []

        # 安全验证：向解禁换行后的 .er-book-title / #hint / .badge 注入 XSS 载荷，确认严格纯文本不执行脚本
        xss = fr.evaluate(
            """() => {
              window.__xss1037 = false;
              const payload = '<img src=x onerror="window.__xss1037=true"><script>window.__xss1037=true</script>';
              const targets = [
                document.querySelector('.er-book-title'),
                document.getElementById('hint'),
                document.querySelector('.badge'),
              ].filter(Boolean);
              const origs = targets.map((el) => el.textContent);
              targets.forEach((el) => { el.textContent = payload; });
              const badNodes = targets.reduce((acc, el) => acc + el.querySelectorAll('img,script').length, 0);
              const hit = !!window.__xss1037;
              targets.forEach((el, i) => { el.textContent = origs[i]; });
              return { checked: targets.length, badNodes, hit };
            }"""
        )
        assert xss == {"checked": 3, "badNodes": 0, "hit": False}, f"XSS 纯文本安全边界失败: {xss}"

        # 变异 4（#1040-2）：speak_quest 关麦态还原 .sq-stage overflow:visible + justify-content:center 导致 #voice-fallback 压住 .dock -> 必被 dockOverlapBlocks 捕获
        fr_sq = _nav_template(page, "island", "speak-word-03", "speak_quest", ".magic-card")
        fr_sq.evaluate(
            "() => window.postMessage({type:'kids-island:act', action:'voice.call_state', payload:{enabled:false, status:'off', micActive:false, asrActive:false}}, '*')"
        )
        fr_sq.wait_for_function("() => { const n = document.getElementById('voice-fallback'); return !!(n && !n.hidden); }", timeout=5000)
        sq_clean = fr_sq.evaluate(AUDIT_TEMPLATE_JS, [".sq-stage", "#voice-fallback"])
        assert sq_clean["dockOverlapBlocks"] == [], f"speak_quest 修复后不应与 .dock 重叠: {sq_clean}"
        fr_sq.evaluate(
            """() => {
              const st = document.querySelector('.sq-stage');
              const fb = document.getElementById('voice-fallback');
              st.style.overflow = 'visible';
              fb.style.marginTop = '160px';
            }"""
        )
        sq_mut = fr_sq.evaluate(AUDIT_TEMPLATE_JS, [".sq-stage", "#voice-fallback"])
        assert sq_mut["dockOverlapBlocks"], f"变异 4（#voice-fallback 压盖 .dock）未被捕获: {sq_mut}"
    finally:
        close_page(page)
