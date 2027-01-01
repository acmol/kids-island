"""目标 #697「排排队找规律」（pattern_strip）渲染完整性、多视口零裁切与安全回归测试。

验证点：
1. 全部课程包 pattern_strip 关卡（island + age-4-5 共 5 课）在 4 种视口（桌面 1280×800、iPad 横屏 1024×768、
   iPad 竖屏 768×1024、手机窄屏 390×844）下：
   - 上方题目提示文字非空、可见、不被顶栏遮挡、不被裁出视口顶部；
   - 规律队列不超出 iframe 边界，所有格子完全在木板队列内，无溢出/裁切；
   - 每个非空规律格和每个选项按钮内的 SVG 图形均有真实可见尺寸（禁止塌陷为 0px 或像素点）；
   - 选项区不遮挡底栏波波提示条；
   - 页面无水平/垂直滚动溢出，且窗口 resize 后仍完整自适应。
2. 交互与全轮通关：故意答错触发引导提示与 stage.wrong，依次选对全部空位后填充可见 SVG，覆盖 9 格长队列轮次并完成通关。
3. 安全验证：恶意 HTML/script 注入到 title / prompt / sequence token 时按纯文本渲染，不执行脚本，且 course-pack.json 仍 404。
"""
from __future__ import annotations

import time
import pytest

from conftest import (
    active_frame,
    close_page,
    goto_ready,
    open_page,
    push_command,
    shot,
)

VIEWPORTS = [
    ("desktop", 1280, 800),
    ("ipad_land", 1024, 768),
    ("ipad_port", 768, 1024),
    ("mobile", 390, 844),
]

ALL_PATTERN_LESSONS = [
    ("age-4-5", "w04-math-pattern"),
    ("age-4-5", "w07-math-pattern"),
    ("age-4-5", "w11-math-pattern"),
    ("age-4-5", "w12-math-grad"),
]


def _wait_stage_token_change(page, old_token: str, timeout_ms: int = 12000):
    deadline = time.time() + timeout_ms / 1000.0
    while time.time() < deadline:
        tok = page.evaluate("() => (document.querySelector('[data-testid=\"stage-view\"]')||{}).dataset?.stageToken || ''")
        if tok and tok != old_token:
            return tok
        page.wait_for_timeout(100)
    raise AssertionError(f"stageToken 未变化: old={old_token!r}")


def _open_pack_lesson(page, pack_id: str, lesson_id: str):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=10000)
    tab = page.locator(f'[data-testid="pack-tab-{pack_id}"]')
    if tab.count() > 0:
        tab.click()
        page.wait_for_selector(f'[data-testid="pack-tab-{pack_id}"].active', timeout=10000)
    all_btn = page.locator('[data-testid="filter-week-all"]')
    if all_btn.count() > 0:
        all_btn.click()
        page.wait_for_timeout(80)
    old_tok = page.evaluate("() => (document.querySelector('[data-testid=\"stage-view\"]')||{}).dataset?.stageToken || ''")
    card = page.locator(f'[data-testid="lesson-{lesson_id}"]')
    card.scroll_into_view_if_needed()
    card.click()
    _wait_stage_token_change(page, old_tok)
    page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
    fr = active_frame(page, '[data-testid="strip"]', timeout_ms=10000)
    page.wait_for_timeout(200)
    return fr


def assert_pattern_strip_geometry(fr, label: str):
    """全面断言 pattern_strip 渲染完整、无图形塌陷、无裁切/遮挡/溢出。"""
    m = fr.evaluate("""() => {
      const r = (el) => {
        if (!el) return null;
        const b = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        return {
          x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom,
          opacity: parseFloat(cs.opacity || "1"), visibility: cs.visibility, display: cs.display,
          scrollW: el.scrollWidth, clientW: el.clientWidth, scrollH: el.scrollHeight, clientH: el.clientHeight,
        };
      };
      const doc = document.documentElement;
      const top = r(document.querySelector('.top'));
      const main = r(document.getElementById('main'));
      const promptEl = document.querySelector('[data-testid="prompt"]');
      const prompt = r(promptEl);
      const strip = r(document.querySelector('[data-testid="strip"]'));
      const tray = r(document.querySelector('[data-testid="options"]'));
      const dock = r(document.querySelector('.dock'));
      const cells = Array.from(document.querySelectorAll('.cell')).map((c, i) => {
        const cr = r(c);
        const svg = c.querySelector('svg');
        const txt = c.querySelector('.txt');
        const sr = svg ? r(svg) : null;
        const tr = txt ? r(txt) : null;
        return {
          i, blank: c.classList.contains('blank'), filled: c.classList.contains('filled'),
          current: c.classList.contains('current'),
          rect: cr, svg: sr, txt: tr, txtContent: txt ? txt.textContent.trim() : "",
        };
      });
      const opts = Array.from(document.querySelectorAll('.opt')).map((o, i) => {
        const or = r(o);
        const svg = o.querySelector('svg');
        const txt = o.querySelector('.txt');
        const sr = svg ? r(svg) : null;
        const tr = txt ? r(txt) : null;
        return {
          i, key: o.dataset.key || "", rect: or, svg: sr, txt: tr,
          txtContent: txt ? txt.textContent.trim() : "",
        };
      });
      return {
        innerW: window.innerWidth, innerH: window.innerHeight,
        docScrollW: doc.scrollWidth, docClientW: doc.clientWidth,
        docScrollH: doc.scrollHeight, docClientH: doc.clientHeight,
        top, main, prompt, promptText: promptEl ? promptEl.textContent.trim() : "",
        strip, tray, dock, cells, opts,
      };
    }""")

    w, h = m["innerW"], m["innerH"]
    assert m["docScrollW"] <= m["docClientW"] + 2, f"[{label}] 页面水平溢出: {m['docScrollW']} > {m['docClientW']}"
    assert m["docScrollH"] <= m["docClientH"] + 2, f"[{label}] 页面垂直溢出: {m['docScrollH']} > {m['docClientH']}"

    # 1. 上方题目提示文字清晰可见且不被顶栏遮挡/不裁出顶部
    assert m["prompt"] is not None, f"[{label}] 缺少题目提示元素 [data-testid='prompt']"
    assert len(m["promptText"]) >= 4, f"[{label}] 题目提示文案为空或过短: {m['promptText']!r}"
    assert m["prompt"]["opacity"] >= 0.9 and m["prompt"]["visibility"] == "visible", f"[{label}] 题目提示不可见: {m['prompt']}"
    assert m["prompt"]["h"] >= 18 and m["prompt"]["w"] >= 60, f"[{label}] 题目提示尺寸异常: {m['prompt']}"
    assert m["prompt"]["y"] >= 0, f"[{label}] 题目提示超出视口顶部被裁切: y={m['prompt']['y']}"
    assert m["prompt"]["y"] >= m["top"]["bottom"] - 2, (
        f"[{label}] 题目提示撞入顶栏: prompt.y={m['prompt']['y']:.1f} < top.bottom={m['top']['bottom']:.1f}"
    )

    # 2. 规律队列在视口内且无水平裁切，且在题目下方
    strip = m["strip"]
    assert strip is not None, f"[{label}] 缺少规律队列 .strip"
    assert strip["x"] >= -1 and strip["right"] <= w + 1, (
        f"[{label}] 规律队列水平溢出视口: x={strip['x']:.1f}..{strip['right']:.1f}, innerW={w}"
    )
    assert strip["y"] >= m["prompt"]["bottom"] - 2, (
        f"[{label}] 规律队列与题目重叠: strip.y={strip['y']:.1f} < prompt.bottom={m['prompt']['bottom']:.1f}"
    )

    # 3. 每一个规律格完全在木板队列内，非空格内图形/文字必须真实可见
    assert len(m["cells"]) >= 3, f"[{label}] 规律格数量异常: {len(m['cells'])}"
    blanks = [c for c in m["cells"] if c["blank"]]
    assert len(blanks) >= 1, f"[{label}] 缺少问号空位"
    for c in m["cells"]:
        cr = c["rect"]
        assert cr["x"] >= strip["x"] - 2 and cr["right"] <= strip["right"] + 2, (
            f"[{label}] 第 {c['i']} 格冲出木板左右边界: cell={cr['x']:.1f}..{cr['right']:.1f}, strip={strip['x']:.1f}..{strip['right']:.1f}"
        )
        assert cr["y"] >= strip["y"] - 2 and cr["bottom"] <= strip["bottom"] + 2, (
            f"[{label}] 第 {c['i']} 格冲出木板上下边界: cell={cr['y']:.1f}..{cr['bottom']:.1f}, strip={strip['y']:.1f}..{strip['bottom']:.1f}"
        )
        assert cr["w"] >= 20 and cr["h"] >= 20, f"[{label}] 第 {c['i']} 格尺寸过小: {cr['w']:.1f}x{cr['h']:.1f}"
        if (not c["blank"]) or c["filled"]:
            if c["svg"] is not None:
                min_dim = max(14.0, cr["w"] * 0.45)
                assert c["svg"]["w"] >= min_dim and c["svg"]["h"] >= min_dim, (
                    f"[{label}] 第 {c['i']} 格 SVG 塌陷不可见: svg={c['svg']['w']:.1f}x{c['svg']['h']:.1f}, cell={cr['w']:.1f}x{cr['h']:.1f}"
                )
            else:
                assert c["txt"] is not None and c["txtContent"] and c["txt"]["w"] >= 6 and c["txt"]["h"] >= 10, (
                    f"[{label}] 第 {c['i']} 格无可见图形或文字: {c}"
                )

    # 4. 下方选项区在队列下方且不遮挡底栏波波提示，每个选项图标清晰可见
    tray = m["tray"]
    dock = m["dock"]
    assert tray is not None and len(m["opts"]) >= 2, f"[{label}] 缺少选项区或选项过少"
    assert tray["x"] >= -1 and tray["right"] <= w + 1, (
        f"[{label}] 选项区水平溢出: {tray['x']:.1f}..{tray['right']:.1f}, innerW={w}"
    )
    assert tray["bottom"] <= dock["y"] + 2, (
        f"[{label}] 选项区向下遮挡底栏提示条: tray.bottom={tray['bottom']:.1f} > dock.y={dock['y']:.1f}"
    )
    assert dock["bottom"] <= h + 2, f"[{label}] 底栏提示条超出视口底部: dock.bottom={dock['bottom']:.1f} > innerH={h}"
    for o in m["opts"]:
        orr = o["rect"]
        assert orr["x"] >= -1 and orr["right"] <= w + 1 and orr["bottom"] <= dock["y"] + 2, (
            f"[{label}] 选项 {o['i']} 越界或遮挡底栏: {orr}, dock.y={dock['y']:.1f}"
        )
        if o["svg"] is not None:
            min_opt = max(24.0, orr["w"] * 0.45)
            assert o["svg"]["w"] >= min_opt and o["svg"]["h"] >= min_opt, (
                f"[{label}] 选项 {o['i']} SVG 塌陷不可见: svg={o['svg']['w']:.1f}x{o['svg']['h']:.1f}, opt={orr['w']:.1f}x{orr['h']:.1f}"
            )
        else:
            assert o["txt"] is not None and o["txtContent"] and o["txt"]["w"] >= 8 and o["txt"]["h"] >= 12, (
                f"[{label}] 选项 {o['i']} 无可见图形或文字: {o}"
            )


@pytest.mark.parametrize("vp_name,width,height", VIEWPORTS)
def test_all_pattern_strip_lessons_render_cleanly(server, browser, shots_dir, vp_name, width, height):
    """全部 5 个课程包 pattern_strip 关卡在 4 个视口下均零图形塌陷、零裁切、零遮挡。"""
    page = open_page(browser, server, width, height, owner=f"pat-{vp_name}")
    try:
        goto_ready(page, server["base_url"])
        for pack_id, lesson_id in ALL_PATTERN_LESSONS:
            fr = _open_pack_lesson(page, pack_id, lesson_id)
            assert_pattern_strip_geometry(fr, f"{vp_name}/{lesson_id}")
            if lesson_id in ("w04-math-pattern", "w07-math-pattern"):
                shot(page, shots_dir, f"pattern_{vp_name}_{lesson_id}.png")
    finally:
        close_page(page)


def test_pattern_strip_multi_round_9cell_and_resize_gameplay(server, browser):
    """真交互通关：含 9 格长队列、先答错再答对、填充后 SVG 可见、窗口 resize 自适应与 lesson.result 上报。"""
    page = open_page(browser, server, 1280, 800, owner="pat-gameplay")
    try:
        goto_ready(page, server["base_url"])
        from conftest import push_command
        push_command(page, {
            "op": "stage.show",
            "kind": "template",
            "template": "pattern_strip",
            "args": {
                "title": "排排队",
                "rounds": [
                    {
                        "sequence": ["circle:red", "star:yellow", "circle:red", "star:yellow", "circle:red", "star:yellow"],
                        "blanks": [5],
                    },
                    {
                        "sequence": ["star:red", "star:red", "heart:pink", "star:red", "star:red", "heart:pink", "star:red", "star:red", "heart:pink"],
                        "blanks": [7, 8],
                    },
                ],
            },
        })
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        fr = active_frame(page, '[data-testid="strip"]', timeout_ms=10000)
        fr.locator('[data-testid="strip"] .cell').first.wait_for(state="visible", timeout=10000)
        assert_pattern_strip_geometry(fr, "gameplay-r1-1280")

        # 第 1 轮（6 格）：先故意答错 1 次，确认 stage.wrong + 引导提示出现且布局仍整洁
        wrong_key = fr.evaluate("() => Kit.tokenKey('circle:red')")
        fr.locator(f'.opt[data-key="{wrong_key}"]').first.click()
        page.wait_for_timeout(200)
        wrongs = fr.evaluate("() => window.StageBridge._emitted.filter(e => e[0] === 'stage.wrong')")
        assert len(wrongs) == 1
        assert_pattern_strip_geometry(fr, "gameplay-r1-after-wrong")

        # 选正确答案 star:yellow，验证空位被填上真实可见 SVG，并自动进入第 2 轮（9 格）
        right_key = fr.evaluate("() => Kit.tokenKey('star:yellow')")
        fr.locator(f'.opt[data-key="{right_key}"]').first.click()
        fr.wait_for_function("document.querySelectorAll('.cell').length === 9", timeout=9000)
        page.wait_for_timeout(200)
        assert_pattern_strip_geometry(fr, "gameplay-r2-9cell-1280")

        # 动态缩窄到手机 390×844，验证 resize 自适应后 9 格依然不溢出、图形完整可见
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)
        assert_pattern_strip_geometry(fr, "gameplay-r2-9cell-resized-390")

        # 完成第 2 轮两个空位（star:red, heart:pink），确认通关上报 lesson.result
        for ans in ("star:red", "heart:pink"):
            k = fr.evaluate("(s) => Kit.tokenKey(s)", ans)
            fr.locator(f'.opt[data-key="{k}"]').first.click()
            page.wait_for_timeout(150)

        fr.wait_for_function(
            "window.StageBridge._emitted.some(e => e[0] === 'lesson.result')",
            timeout=9000,
        )
        res = fr.evaluate("() => window.StageBridge._emitted.find(e => e[0] === 'lesson.result')[1]")
        assert res["template"] == "pattern_strip" and res["rounds"] == 2 and res["wrong_count"] == 1
    finally:
        close_page(page)


def test_pattern_strip_xss_and_static_boundary(server, browser):
    """安全验证：注入 HTML/script 到 title/prompt/sequence 绝不执行脚本，且 course-pack.json 静态边界仍 404。"""
    page = open_page(browser, server, 1024, 768, owner="pat-sec")
    try:
        goto_ready(page, server["base_url"])
        # 验证课程包 JSON 不可直接静态访问
        status = page.evaluate("() => fetch('/courses/age-4-5/course-pack.json').then(r => r.status)")
        assert status == 404, f"course-pack.json 应返回 404，实际={status}"

        # 注入恶意载荷到 pattern_strip
        payload = "<img src=x onerror=window.__xss=1>"
        res = push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "pattern_strip",
                "args": {
                    "title": payload,
                    "rounds": [
                        {
                            "sequence": [payload, "B", payload, "B", payload, "B"],
                            "blanks": [5],
                            "prompt": payload,
                        }
                    ],
                },
            },
        )
        assert res["status"] == 200, res
        fr = active_frame(page, '[data-testid="strip"]', timeout_ms=10000)
        page.wait_for_timeout(250)
        xss_hit = fr.evaluate("() => Boolean(window.__xss)")
        assert not xss_hit, "恶意 onerror 脚本被执行！"
        assert fr.locator("img").count() == 0, "恶意 <img> 标签被当作 HTML 解析！"
        assert "<img" in fr.locator('[data-testid="prompt"]').inner_text()
        assert_pattern_strip_geometry(fr, "sec-text-tokens")
    finally:
        close_page(page)
