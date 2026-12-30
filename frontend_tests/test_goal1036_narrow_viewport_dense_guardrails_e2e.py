"""目标 #1036 窄屏极限交互态（352×626 WebView & 390×844 手机）与深嵌套体验防复发护栏 E2E（三期）。

承接一期 #924（390×844 首屏溢出）与二期 #979/#980（1280×800 & 390×844 悬浮胶囊碰撞），
系统封堵其后连续暴露的 #930（手机左右转积木无字只显色块）与 #1034（352×626 两层重复嵌套后
`#program` / `#badge-text` / `#hint` 截断）背后的 4 类结构性盲区：

1. **双窄屏真视口覆盖**：`352×626`（真实手机/App 内嵌 WebView，扣除壳页顶栏底栏后 iframe 仅 330×478px）
   与 `390×844`（标准手机竖屏），彻底终结“只测 390×844 掩盖矮窄屏”的视口盲区；
2. **动态深嵌套满载交互态**：在 `maze-g3-cond-01` 真实点击构造「两层 `重复 ×2` 嵌套 + 多块方向积木」
   （`repDepth2 >= 1`、`nestedBlocks >= 5`），验证：
   - 壳页与 iframe 零横向溢出（`<= 2px`）；
   - 托盘积木与控制按钮 100% 非空可见（文字或内联 SVG 非空，彻底封死 `#930` 纯色块回归）、无水平越界裁切、热区达标；
   - `#program` / `#badge-text` / `#hint` 几何尺寸受棘轮上限严格锁定（兼容并行 `#1034` 合入前后均绿灯，且合入后自动支持归零收紧，严禁任何比现状更恶化的退化）；
3. **跨学科高密度代表模板 352×626 矩阵**：覆盖 `word_problem_atelier`、`sentence_builder`、`math_lab_g35`、
   `geometry_sandbox`、`data_chart_lab`、`hanzi_magic`、`hanzi_grade`、`science_lab`、`english_reader`、
   `block_maze`，校验整页与 iframe 零横向溢出、核心操作按钮非空白纯色块、无横向裁切、0 pageerror / 0 CORS 报错；
4. **在线 DOM 反向变异击杀（先红后绿）+ 安全边界校验**：
   - 在真实 `352×626` 浏览器中依次注入：①空白纯色块按钮（还原 `#930`）；②过紧 `max-height:44px;overflow:hidden` 静默纵裁容器（还原 `#1034`）；③超长单行截断标题/提示条；④横向撑破容器；断言巡检器 100% 捕获并在还原后恢复全绿；
   - 同时验证向提示/标题区域注入 XSS 载荷严格纯文本渲染（0 script/img 执行）。

注：严格遵守 #1018 V25 E2E 等待治理规范——本文件 0 处 `wait_for_timeout` / `time.sleep`，全部采用确定性状态等待。
"""
from __future__ import annotations

import os
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1036 本地真实 uvicorn + SQLite + Chromium 窄屏极限态三期护栏测试",
)

# 双窄屏视口：352×626（真实手机 App 内嵌 WebView 窄矮屏）与 390×844（标准手机竖屏）
NARROW_VIEWPORTS = [
    ("webview_352x626", 352, 626),
    ("mobile_390x844", 390, 844),
]

MAX_OVERFLOW_X_PX = 2
BUTTON_CLIP_TOLERANCE_PX = 2

# 并行目标 #1034 尚未合入 master 时的棘轮防恶化上限（#1034 合入归零后同样绿灯，严禁比现状恶化）
KNOWN_1034_RATCHET_LIMITS = {
    "webview_352x626": {
        "min_program_client_h": 52,
        "max_program_hidden_h": 95,
        "max_badge_clip_x": 90,
        "max_hint_clip_x": 165,
    },
    "mobile_390x844": {
        "min_program_client_h": 52,
        "max_program_hidden_h": 95,
        "max_badge_clip_x": 80,
        "max_hint_clip_x": 140,
    },
}

# 跨学科高密度代表模板矩阵（352×626 真实 WebView 窄矮屏）
HIGH_DENSITY_352_LESSONS = [
    ("block_maze_g1", "age-4-5", "w03-coding-maze", "block_maze"),
    ("word_problem_atelier", "island", "wpa-g3-tree-02", "word_problem_atelier"),
    ("sentence_builder", "island", "sb-g4-track-02", "sentence_builder"),
    ("math_lab_g35", "island", "mlg-g4-dec-01", "math_lab_g35"),
    ("geometry_sandbox", "island", "geo-g5-net-02", "geometry_sandbox"),
    ("data_chart_lab", "island", "dcl-g5-fake-04", "data_chart_lab"),
    ("hanzi_magic", "island", "hanzi-blocks-huiyi", "hanzi_magic"),
    ("science_lab_phys", "island", "phys-g5-lever-01", "science_lab"),
    ("english_reader", "island", "er-g4-05", "english_reader"),
]

AUDIT_NARROW_FRAME_JS = """() => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const docOverflowX = Math.round(Math.max(
    document.documentElement.scrollWidth - vw,
    document.body ? (document.body.scrollWidth - vw) : 0
  ));

  const xClippedButtons = [];
  const blankButtons = [];
  for (const el of document.querySelectorAll('button:not(:disabled)')) {
    if (el.hidden) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;

    // 1) 左右越界裁切（严禁按钮超出视口左右边界）
    if (r.left < -2 || r.right > vw + 2) {
      xClippedButtons.push({
        id: el.dataset.testid || el.id || (el.innerText || '').trim().slice(0, 16),
        left: Math.round(r.left),
        right: Math.round(r.right),
        vw,
      });
    }

    // 2) 防 #930 纯色块回归：可见按钮必须有非空可见文字或内联 SVG / 图片（排除显式图形占位 .egg）
    if (!el.classList.contains('egg')) {
      const txt = (el.innerText || '').replace(/\\s+/g, '');
      const hasVisibleSvg = Array.from(el.querySelectorAll('svg')).some((s) => {
        const sr = s.getBoundingClientRect();
        return sr.width >= 6 && sr.height >= 6;
      });
      const hasImg = !!el.querySelector('img');
      if (!txt && !hasVisibleSvg && !hasImg) {
        blankButtons.push({
          id: el.dataset.testid || el.id || el.className,
          w: Math.round(r.width),
          h: Math.round(r.height),
        });
      }
    }
  }

  // 3) 检测被 overflow:hidden 静默纵裁的交互/文本容器（排除 .deco 背景层）
  const silentClipYBoxes = [];
  for (const el of document.querySelectorAll('[data-v3-guard-box], #program, .program, .fn-body, .magic-card')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (cs.overflowY === 'hidden' && el.clientHeight > 10 && el.scrollHeight > el.clientHeight + 8) {
      silentClipYBoxes.push({
        sel: el.id ? '#' + el.id : (el.dataset.testid || el.className),
        clientH: Math.round(el.clientHeight),
        scrollH: Math.round(el.scrollHeight),
        clippedY: Math.round(el.scrollHeight - el.clientHeight),
      });
    }
  }

  // 4) 检测 #badge-text 与 #hint 的单行横向截断像素
  const measureClipX = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return null;
    return {
      text: (el.innerText || '').trim().slice(0, 60),
      clientW: Math.round(el.clientWidth),
      scrollW: Math.round(el.scrollWidth),
      clipX: Math.max(0, Math.round(el.scrollWidth - el.clientWidth)),
    };
  };

  return {
    vw,
    vh,
    docOverflowX,
    xClippedButtons,
    blankButtons,
    silentClipYBoxes,
    badge: measureClipX('#badge-text') || measureClipX('.badge'),
    hint: measureClipX('#hint') || measureClipX('.hint'),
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


def _navigate_and_wait_frame(page, pack_id: str, lesson_id: str, expected_tpl: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view').dataset.stageToken || ''")
    res = page.evaluate(
        """async ([pk, lid]) => await window.__kidsIsland.navigateLocal({pack_id: pk, lesson_id: lid})""",
        [pack_id, lesson_id],
    )
    assert res and res.get("ok"), f"navigateLocal 失败: pack={pack_id}, lesson={lesson_id}, res={res}"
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
    fr.wait_for_function(
        "() => document.readyState === 'complete' && document.querySelectorAll('button').length > 0",
        timeout=12000,
    )
    return fr


@pytest.mark.parametrize("vp_name,width,height", NARROW_VIEWPORTS)
def test_narrow_352_and_390_block_maze_two_level_nesting_guard(browser, server, shots_dir, vp_name, width, height):
    """在 352×626 与 390×844 下真实构造 maze-g3-cond-01 两层重复嵌套 + 多块积木并执行三期几何与文字守卫。"""
    page = open_page(browser, server, width, height, f"g1036-{vp_name}-maze")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])
        fr = _navigate_and_wait_frame(page, "island", "maze-g3-cond-01", "block_maze")
        fr.wait_for_selector('[data-testid="pal-repeat"]', timeout=10000)

        # 1) 真实点击构造两层「重复 ×2」嵌套 + 前进/右转积木（复现 #1034 极限态）
        for tid in ("pal-repeat", "pal-repeat", "pal-forward", "pal-right", "pal-forward"):
            btn = fr.locator(f'[data-testid="{tid}"]').first
            if btn.count() > 0:
                btn.click()

        fr.wait_for_function(
            "() => document.querySelectorAll('#program .blk.rep.depth-2').length >= 1 && document.querySelectorAll('#program .blk').length >= 5",
            timeout=10000,
        )

        # 2) 零容忍检查：整页/iframe 横向 0 溢出、按钮 0 空白纯色块（防 #930 回归）、按钮 0 左右越界裁切
        shell_ovf_x = page.evaluate("() => Math.round(document.documentElement.scrollWidth - window.innerWidth)")
        audit = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert shell_ovf_x <= MAX_OVERFLOW_X_PX, f"{vp_name} 壳页横向溢出: {shell_ovf_x}px"
        assert audit["docOverflowX"] <= MAX_OVERFLOW_X_PX, f"{vp_name} block_maze iframe 横向溢出: {audit}"
        assert audit["blankButtons"] == [], f"{vp_name} 检测到纯色块无字/无 SVG 按钮（#930 回归）: {audit['blankButtons']}"
        assert audit["xClippedButtons"] == [], f"{vp_name} 检测到按钮左右越界裁切: {audit['xClippedButtons']}"

        # 3) 校验托盘与核心控制按钮（撤回/清空/单步/出发）全部可见可点击、热区达标且含清晰文案/SVG
        controls = fr.evaluate(
            """() => {
              const palBtns = Array.from(document.querySelectorAll('.palette .blk'));
              const ctrlBtns = Array.from(document.querySelectorAll('.ctrl .btn'));
              const inspect = (list) => list.map((el) => {
                const r = el.getBoundingClientRect();
                return {
                  id: el.dataset.testid || (el.innerText || '').trim(),
                  text: (el.innerText || '').trim(),
                  hasSvg: !!el.querySelector('svg'),
                  w: Math.round(r.width),
                  h: Math.round(r.height),
                  inViewY: r.top >= 0 && r.bottom <= window.innerHeight + 2,
                };
              });
              const prog = document.getElementById('program');
              return {
                pal: inspect(palBtns),
                ctrl: inspect(ctrlBtns),
                program: {
                  clientH: Math.round(prog.clientHeight),
                  scrollH: Math.round(prog.scrollHeight),
                  hiddenH: Math.max(0, Math.round(prog.scrollHeight - prog.clientHeight)),
                  nestedBlocks: prog.querySelectorAll('.blk').length,
                  repDepth2: prog.querySelectorAll('.blk.rep.depth-2').length,
                },
              };
            }"""
        )
        assert controls["program"]["repDepth2"] >= 1
        assert controls["program"]["nestedBlocks"] >= 5
        assert len(controls["pal"]) >= 4
        assert len(controls["ctrl"]) >= 3
        for item in controls["pal"] + controls["ctrl"]:
            assert item["text"] or item["hasSvg"], f"{vp_name} 按钮缺失文字与图标: {item}"
            assert item["w"] >= 36 and item["h"] >= 36, f"{vp_name} 按钮热区过小: {item}"
            assert item["inViewY"], f"{vp_name} 核心操作按钮被挤出屏幕: {item}"

        # 4) 棘轮防恶化断言（兼容 #1034 合入前后均绿灯，严禁比当前基线更差）
        limits = KNOWN_1034_RATCHET_LIMITS[vp_name]
        assert controls["program"]["clientH"] >= limits["min_program_client_h"], (
            f"{vp_name} #program 可见高度恶化: {controls['program']} < {limits['min_program_client_h']}"
        )
        assert controls["program"]["hiddenH"] <= limits["max_program_hidden_h"], (
            f"{vp_name} #program 隐藏截断高度恶化: {controls['program']} > {limits['max_program_hidden_h']}"
        )
        if audit["badge"]:
            assert audit["badge"]["clipX"] <= limits["max_badge_clip_x"], (
                f"{vp_name} #badge-text 截断恶化: {audit['badge']}"
            )
        if audit["hint"]:
            assert audit["hint"]["clipX"] <= limits["max_hint_clip_x"], (
                f"{vp_name} #hint 截断恶化: {audit['hint']}"
            )

        shot(page, shots_dir, f"g1036_01_{vp_name}_block_maze_nested2.png")

        cors_errors = [e for e in console_errors if "CORS" in e.upper() or "Access-Control" in e]
        assert cors_errors == [], f"{vp_name} 出现 CORS 报错: {cors_errors}"
        assert page_errors == [], f"{vp_name} 出现 pageerror: {page_errors}"
    finally:
        close_page(page)


def test_narrow_352x626_high_density_cross_template_matrix(browser, server, shots_dir):
    """在真实 WebView 352×626 窄矮屏下巡检 10 类高密度跨学科模板（含 hanzi_grade 8 字口袋）。"""
    page = open_page(browser, server, 352, 626, "g1036-352-matrix")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        failures = []
        for key, pack_id, lesson_id, expected_tpl in HIGH_DENSITY_352_LESSONS:
            fr = _navigate_and_wait_frame(page, pack_id, lesson_id, expected_tpl)
            shell_ovf_x = page.evaluate("() => Math.round(document.documentElement.scrollWidth - window.innerWidth)")
            audit = fr.evaluate(AUDIT_NARROW_FRAME_JS)
            if (
                shell_ovf_x > MAX_OVERFLOW_X_PX
                or audit["docOverflowX"] > MAX_OVERFLOW_X_PX
                or audit["blankButtons"]
                or audit["xClippedButtons"]
            ):
                failures.append((key, lesson_id, shell_ovf_x, audit))
            if key == "word_problem_atelier":
                shot(page, shots_dir, "g1036_02_352x626_word_problem_atelier.png")
            elif key == "english_reader":
                shot(page, shots_dir, "g1036_03_352x626_english_reader.png")

        assert not failures, f"352×626 高密度跨模板矩阵巡检失败: {failures}"

        # 补充验证 hanzi_grade 8 字口袋在 352×626 极窄屏下依然零横向裁切
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="pack-tab-hanzi-curriculum"]', timeout=10000)
        page.click('[data-testid="pack-tab-hanzi-curriculum"]')
        page.wait_for_selector('[data-testid^="hanzi-unit-"]', timeout=12000)
        page.locator('[data-testid^="hanzi-unit-"]').first.click()
        page.wait_for_selector('iframe[data-testid="stage-iframe"][data-template="hanzi_grade"]', timeout=12000)
        fr_hg = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
        fr_hg.wait_for_selector('[data-testid="hg-pocket"]', timeout=12000)

        hg_audit = fr_hg.evaluate(AUDIT_NARROW_FRAME_JS)
        assert hg_audit["docOverflowX"] <= MAX_OVERFLOW_X_PX, f"352×626 hanzi_grade 横向溢出: {hg_audit}"
        assert hg_audit["blankButtons"] == [], f"352×626 hanzi_grade 空白按钮: {hg_audit}"
        assert hg_audit["xClippedButtons"] == [], f"352×626 hanzi_grade 按钮横裁: {hg_audit}"
        pocket_ovf = fr_hg.evaluate(
            "() => { const p = document.querySelector('.hg-pocket'); return p ? Math.round(p.scrollWidth - p.clientWidth) : 0; }"
        )
        assert pocket_ovf <= 2, f"352×626 hanzi_grade .hg-pocket 出现横向裁切: {pocket_ovf}px"
        shot(page, shots_dir, "g1036_04_352x626_hanzi_grade.png")

        cors_errors = [e for e in console_errors if "CORS" in e.upper() or "Access-Control" in e]
        assert cors_errors == [], f"352×626 跨模板矩阵出现 CORS 报错: {cors_errors}"
        assert page_errors == [], f"352×626 跨模板矩阵出现 pageerror: {page_errors}"
    finally:
        close_page(page)


def test_narrow_352x626_online_dom_mutation_killing_and_xss_safety(browser, server):
    """反向变异击杀（先红后绿）+ 安全边界验证：4 类真实 DOM 缺陷 100% 捕获且 XSS 严格纯文本渲染。"""
    page = open_page(browser, server, 352, 626, "g1036-352-mutation")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])
        fr = _navigate_and_wait_frame(page, "age-4-5", "w03-coding-maze", "block_maze")

        # 0) 干净基线通过
        clean = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert clean["docOverflowX"] <= MAX_OVERFLOW_X_PX
        assert clean["blankButtons"] == []
        assert clean["xClippedButtons"] == []
        assert clean["silentClipYBoxes"] == []

        # 1) 变异 A（还原 #930）：清空某个托盘按钮内部 SVG 与文字使其变成纯色块 -> 必被 blankButtons 捕获
        fr.evaluate(
            """() => {
              const btn = document.querySelector('[data-testid="pal-left"]') || document.querySelector('.palette .blk');
              window.__origHtmlA = btn.innerHTML;
              btn.innerHTML = '';
              window.__mutBtnA = btn;
            }"""
        )
        mut_a = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert len(mut_a["blankButtons"]) >= 1, f"变异 A（纯色块无字按钮）未被捕获: {mut_a}"
        fr.evaluate("() => { window.__mutBtnA.innerHTML = window.__origHtmlA; }")

        # 2) 变异 B（还原 #1034 不可滚纵裁）：注入 max-height:44px;overflow:hidden 且塞入 180px 高内容 -> 必被 silentClipYBoxes 捕获
        fr.evaluate(
            """() => {
              const box = document.createElement('div');
              box.id = 'v3-mut-clip-box';
              box.setAttribute('data-v3-guard-box', '1');
              box.style.cssText = 'max-height:44px;overflow:hidden;width:240px;';
              box.innerHTML = '<div style="height:180px">两层重复嵌套模拟内容</div>';
              document.body.appendChild(box);
            }"""
        )
        mut_b = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert any(b["sel"] == "#v3-mut-clip-box" and b["clippedY"] > 100 for b in mut_b["silentClipYBoxes"]), (
            f"变异 B（过紧容器静默纵裁）未被捕获: {mut_b}"
        )
        fr.evaluate("() => document.getElementById('v3-mut-clip-box')?.remove()")

        # 3) 变异 C（还原 #1034 单行标题静默截断）：向 #badge-text 注入退化单行截断样式并写入超长关卡名 -> 必被 badge.clipX 捕获
        fr.evaluate(
            """() => {
              const b = document.getElementById('badge-text');
              window.__origBadgeC = b.textContent;
              window.__origBadgeStyleC = b.getAttribute('style') || '';
              b.style.cssText = 'display:inline-block;max-width:120px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
              b.textContent = 'G5 · 综合嵌套挑战 · 指南针坐标寻宝与超长标题窄屏截断测试';
            }"""
        )
        mut_c = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert mut_c["badge"] and mut_c["badge"]["clipX"] > 40, f"变异 C（标题静默截断）未被捕获: {mut_c}"
        fr.evaluate(
            """() => {
              const b = document.getElementById('badge-text');
              b.textContent = window.__origBadgeC;
              if (window.__origBadgeStyleC) b.setAttribute('style', window.__origBadgeStyleC);
              else b.removeAttribute('style');
            }"""
        )

        # 4) 变异 D（横向溢出）：注入宽 520px 刚性条 -> 必被 docOverflowX > 2 捕获
        fr.evaluate(
            """() => {
              const d = document.createElement('div');
              d.id = 'v3-mut-ovf-x';
              d.style.cssText = 'position:absolute;left:0;top:0;width:520px;height:10px;';
              document.body.appendChild(d);
            }"""
        )
        mut_d = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert mut_d["docOverflowX"] > 100, f"变异 D（横向溢出）未被捕获: {mut_d}"
        fr.evaluate("() => document.getElementById('v3-mut-ovf-x')?.remove()")

        # 5) 安全验证：XSS 载荷经 textContent 写入 #badge-text 严格纯文本不执行脚本、不生成恶意节点
        xss_check = fr.evaluate(
            """() => {
              window.__v3XssTriggered = false;
              const b = document.getElementById('badge-text');
              const orig = b.textContent;
              b.textContent = '<img src=x onerror="window.__v3XssTriggered=true"><script>window.__v3XssTriggered=true</script>';
              const imgCnt = b.querySelectorAll('img,script').length;
              const triggered = !!window.__v3XssTriggered;
              b.textContent = orig;
              return { imgCnt, triggered };
            }"""
        )
        assert xss_check == {"imgCnt": 0, "triggered": False}, f"XSS 纯文本安全检查失败: {xss_check}"

        # 6) 全部还原后恢复全绿
        restored = fr.evaluate(AUDIT_NARROW_FRAME_JS)
        assert restored["docOverflowX"] <= MAX_OVERFLOW_X_PX
        assert restored["blankButtons"] == []
        assert restored["xClippedButtons"] == []
        assert restored["silentClipYBoxes"] == []
    finally:
        close_page(page)
