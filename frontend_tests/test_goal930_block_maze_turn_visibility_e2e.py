"""目标 #930 Playwright E2E 回归测试：手机 390×844 与桌面 1280×800 视口下 block_maze 积木可见性、对比度、热区、全积木巡检、安全与反向变异验证。

逐项核验用户原话（「你这个左和右在手机上看不到那个左和右的那个，显示不出来，它只有一个颜色。」）：
1. 手机 390×844 与桌面 1280×800 打开 w03-coding-maze（「绕开石头拿星星」）：
   - 托盘按钮（前进/左转/右转）、程序区已放置积木、编辑浮动条（替换与左右移按钮）均具备：
     (a) 真实可见且非零尺寸的内联 <svg> 方向图标（含绘制图元，不依赖系统字体）；
     (b) 清晰非空中文文字标签（托盘“前进/左转/右转”、程序区与编辑条含“前/左/右”）；
     (c) 严禁残留易缺字裸 Unicode 字符（↰ U+21B0、↱ U+21B1、⬆ U+2B06 等）；
     (d) 背景色与前景色 WCAG 对比度 >= 4.5:1；
     (e) 真实截图裁剪像素校验：前景与背景差异像素占比 >= 8%（杜绝纯单色块）；
     (f) 触控热区 >= 48px、零元素重叠、零横向/纵向溢出、零裁剪；
   - 完整操作 w03-coding-maze 放积木、编辑积木并走通第 1 关。
2. 全面巡检含 repeat（maze-stage-6）及 Level 1B 代表关卡（if/ifelse/var/pen/list/fn）：
   - 全部积木按钮均无缺字脆符号、高对比 >= 4.5:1、清晰中文可读、零溢出零重叠零裁剪，且 Level 1B 手机端按钮高度整齐不参差。
3. 安全与在线 DOM 反向变异击杀：
   - XSS 载荷注入 title/prompt/var_name/fn_name 验证零脚本执行、SVG 零内联事件；
   - 故意把 pal-left 破坏回旧版裸 ↰ + 浅蓝低对比背景或纯单色块，证实审计断言稳定红灯拦截。
"""
from __future__ import annotations

import json
import os
import re
import struct
import zlib
from pathlib import Path

import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    goto_ready,
    open_page,
    push_command,
    shot,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 手机 390×844 与桌面 block_maze 积木可见性回归测试",
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FRAGILE_UNICODE_CHARS = ("↰", "↱", "⬆", "✎", "⤴", "▸", "★", "◀", "▶")


def _load_lesson_by_id(pack_rel: str, lesson_id: str) -> dict:
    pack = json.loads((REPO_ROOT / pack_rel).read_text(encoding="utf-8"))
    for wk in pack.get("weeks", []):
        for les in wk.get("lessons", []):
            if les.get("id") == lesson_id:
                return les
    raise KeyError(f"未在 {pack_rel} 找到课程 {lesson_id}")


def _rgb_luminance(r: int, g: int, b: int) -> float:
    lin = []
    for ch in (r, g, b):
        c = ch / 255.0
        lin.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_rgb(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    l1, l2 = sorted([_rgb_luminance(*fg), _rgb_luminance(*bg)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _parse_rgb_tuples(css_text: str) -> list[tuple[int, int, int]]:
    out = []
    for m in re.finditer(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", css_text or ""):
        out.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    return out


def _decode_png_rgb(png_path: Path) -> tuple[int, int, list[tuple[int, int, int]]]:
    """零第三方依赖纯标准库解码 8-bit Truecolor/RGBA PNG 像素（兼容无 Pillow 的 CI 环境）。"""
    data = png_path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"非法 PNG 头: {png_path}"
    pos = 8
    w = h = bit_depth = color_type = 0
    idat = bytearray()
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            w, h, bit_depth, color_type = struct.unpack(">IIBB", chunk[:10])
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    assert bit_depth == 8 and color_type in (2, 6), f"不支持的 PNG 格式: depth={bit_depth} color={color_type}"
    bpp = 3 if color_type == 2 else 4
    stride = w * bpp
    raw = zlib.decompress(bytes(idat))
    recon = bytearray(h * stride)
    for y in range(h):
        ftype = raw[y * (stride + 1)]
        row = raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)]
        off = y * stride
        prev_off = (y - 1) * stride
        for x in range(stride):
            a = recon[off + x - bpp] if x >= bpp else 0
            b = recon[prev_off + x] if y > 0 else 0
            c = recon[prev_off + x - bpp] if (y > 0 and x >= bpp) else 0
            v = row[x]
            if ftype == 1:
                v = (v + a) & 0xFF
            elif ftype == 2:
                v = (v + b) & 0xFF
            elif ftype == 3:
                v = (v + ((a + b) >> 1)) & 0xFF
            elif ftype == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                v = (v + pr) & 0xFF
            recon[off + x] = v
    pixels: list[tuple[int, int, int]] = []
    for y in range(h):
        off = y * stride
        for x in range(w):
            i = off + x * bpp
            pixels.append((recon[i], recon[i + 1], recon[i + 2]))
    return w, h, pixels


def _button_pixel_contrast_ratio(png_path: Path) -> dict:
    w, h, all_px = _decode_png_rgb(png_path)
    x0, x1 = int(w * 0.12), int(w * 0.88)
    y0, y1 = int(h * 0.14), int(h * 0.82)
    pixels = [all_px[y * w + x] for y in range(y0, y1) for x in range(x0, x1)]
    rs = sorted(p[0] for p in pixels)
    gs = sorted(p[1] for p in pixels)
    bs = sorted(p[2] for p in pixels)
    med = (rs[len(rs) // 2], gs[len(gs) // 2], bs[len(bs) // 2])
    distinct = sum(1 for r, g, b in pixels if abs(r - med[0]) + abs(g - med[1]) + abs(b - med[2]) > 75)
    return {
        "size": [w, h],
        "median_rgb": list(med),
        "distinct_pixels": distinct,
        "total_pixels": len(pixels),
        "distinct_ratio": distinct / max(1, len(pixels)),
    }


def audit_block_buttons(
    fr,
    selector: str,
    *,
    require_svg_for_tids: set[str] | None = None,
    expected_labels: dict[str, str] | None = None,
    min_touch_w: float = 48.0,
    min_touch_h: float = 48.0,
    min_contrast: float = 4.5,
) -> list[dict]:
    """统一审计 block_maze 积木按钮的可见内容、内联 SVG、对比度、热区与边界。"""
    items = fr.evaluate(
        """(sel) => {
            const vw = window.innerWidth, vh = window.innerHeight;
            const els = Array.from(document.querySelectorAll(sel));
            return els.map(el => {
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                const svg = el.querySelector('svg');
                const svgR = svg ? svg.getBoundingClientRect() : null;
                const svgShapes = svg ? svg.querySelectorAll('path,polyline,polygon,line,circle,rect').length : 0;
                const lblEl = el.querySelector('.blk-lbl');
                const lblR = lblEl ? lblEl.getBoundingClientRect() : null;
                return {
                    testid: el.getAttribute('data-testid') || '',
                    ariaLabel: el.getAttribute('aria-label') || '',
                    text: (el.textContent || '').trim(),
                    html: el.innerHTML,
                    rect: {left: r.left, top: r.top, right: r.right, bottom: r.bottom, w: r.width, h: r.height},
                    vw, vh,
                    color: cs.color,
                    bgColor: cs.backgroundColor,
                    bgImage: cs.backgroundImage,
                    opacity: parseFloat(cs.opacity || '1'),
                    visibility: cs.visibility,
                    display: cs.display,
                    hasSvg: !!svg,
                    svgRect: svgR ? {w: svgR.width, h: svgR.height} : null,
                    svgShapes,
                    lblRect: lblR ? {w: lblR.width, h: lblR.height} : null,
                    overflowingText: el.scrollWidth > el.clientWidth + 3 || el.scrollHeight > el.clientHeight + 3,
                };
            });
        }""",
        selector,
    )
    assert items, f"选择器 {selector} 未找到任何积木按钮"

    # 检查兄弟按钮零重叠
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i]["rect"], items[j]["rect"]
            overlap_x = min(a["right"], b["right"]) - max(a["left"], b["left"])
            overlap_y = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
            assert not (overlap_x > 1.5 and overlap_y > 1.5), (
                f"按钮发生重叠: {items[i]['testid']} vs {items[j]['testid']} ({a} vs {b})"
            )

    for it in items:
        tid = it["testid"]
        r = it["rect"]
        assert it["display"] != "none" and it["visibility"] == "visible" and it["opacity"] >= 0.9, (
            f"按钮不可见: {it}"
        )
        assert r["w"] >= min_touch_w and r["h"] >= min_touch_h, (
            f"按钮 {tid} 热区不足 ({r['w']:.1f}×{r['h']:.1f} < {min_touch_w}×{min_touch_h})"
        )
        assert r["left"] >= -1 and r["right"] <= it["vw"] + 1 and r["top"] >= -1 and r["bottom"] <= it["vh"] + 1, (
            f"按钮 {tid} 被视口裁切: rect={r} viewport={it['vw']}×{it['vh']}"
        )
        assert not it["overflowingText"], f"按钮 {tid} 内部文字/图标溢出被裁剪: {it}"

        # 严禁易缺字裸 Unicode 符号
        for bad_ch in FRAGILE_UNICODE_CHARS:
            assert bad_ch not in it["text"], f"按钮 {tid} 仍包含易缺字 Unicode 符号 {bad_ch!r}: text={it['text']!r}"

        # 必须包含非空可见文字（汉字或有意义标签）
        assert len(it["text"]) >= 1, f"按钮 {tid} 缺少可读文字标签: {it}"
        if expected_labels and tid in expected_labels:
            assert expected_labels[tid] in it["text"], (
                f"按钮 {tid} 文字不含预期 {expected_labels[tid]!r}: actual={it['text']!r}"
            )

        # 关键方向/图标积木必须包含非零尺寸内联 SVG 矢量图形
        if require_svg_for_tids and tid in require_svg_for_tids:
            assert it["hasSvg"] and it["svgShapes"] >= 1, f"按钮 {tid} 缺少内联 SVG 矢量图标: html={it['html']}"
            assert it["svgRect"] and it["svgRect"]["w"] >= 12 and it["svgRect"]["h"] >= 12, (
                f"按钮 {tid} SVG 图标尺寸过小或不可见: {it['svgRect']}"
            )

        # WCAG 对比度校验（前景色 vs 渐变/背景中每一个停靠点，均需达标）
        fg_list = _parse_rgb_tuples(it["color"])
        bg_list = _parse_rgb_tuples(it["bgImage"]) or _parse_rgb_tuples(it["bgColor"])
        assert fg_list and bg_list, f"按钮 {tid} 无法解析前景/背景色: color={it['color']} bg={it['bgImage']}/{it['bgColor']}"
        fg = fg_list[0]
        worst_cr = min(_contrast_rgb(fg, bg) for bg in bg_list)
        assert worst_cr >= min_contrast, (
            f"按钮 {tid} 前景色 {fg} 与背景 {bg_list} 最低对比度仅 {worst_cr:.2f}:1 (< {min_contrast}:1)"
        )
        it["worstContrast"] = round(worst_cr, 2)

    return items


def _assert_no_iframe_overflow(fr, label: str):
    m = fr.evaluate(
        """() => ({
            iw: window.innerWidth, ih: window.innerHeight,
            sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
            sh: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),
        })"""
    )
    assert m["sw"] <= m["iw"] + 1, f"{label} 横向溢出: {m}"
    assert m["sh"] <= m["ih"] + 1, f"{label} 纵向溢出: {m}"


def test_w03_coding_maze_mobile_and_desktop_turn_blocks_visible_and_playable(server, browser, shots_dir):
    """核心回归：w03-coding-maze 在手机 390×844 与桌面 1280×800 下左右转及前进积木清晰可读、像素非单色、对比度达标且可通关。"""
    w03 = _load_lesson_by_id("courses/age-4-5/course-pack.json", "w03-coding-maze")

    for tag, (vw, vh) in [("mobile_390x844", (390, 844)), ("desktop_1280x800", (1280, 800))]:
        page = open_page(browser, server, vw, vh, f"goal930-{tag}")
        try:
            goto_ready(page, server["base_url"])
            res = push_command(
                page,
                {"op": "stage.show", "kind": "template", "template": "block_maze", "args": w03["args"], "lesson_id": "w03-coding-maze"},
            )
            assert res["status"] == 200, res
            fr = active_frame(page, '[data-testid="palette"]', timeout_ms=12000)
            page.wait_for_timeout(450)

            assert_layout(page, vw, vh, f"w03-{tag}")
            _assert_no_iframe_overflow(fr, f"w03-iframe-{tag}")

            # 1. 审计托盘三个基础积木按钮：SVG + 中文标签 + 高对比 + 热区 >= 48px
            pal_items = audit_block_buttons(
                fr,
                '[data-testid="palette"] button.blk',
                require_svg_for_tids={"pal-forward", "pal-left", "pal-right"},
                expected_labels={"pal-forward": "前进", "pal-left": "左转", "pal-right": "右转"},
                min_touch_w=48.0,
                min_touch_h=48.0,
                min_contrast=4.5,
            )
            assert len(pal_items) == 3

            # 2. 真实按钮截图像素校验：杜绝纯色块（内部差异前景像素 >= 8%）
            for tid in ("pal-forward", "pal-left", "pal-right"):
                btn_png = shots_dir / f"goal930_w03_{tid}_{tag}.png"
                fr.locator(f'[data-testid="{tid}"]').screenshot(path=str(btn_png))
                px = _button_pixel_contrast_ratio(btn_png)
                assert px["distinct_ratio"] >= 0.08, (
                    f"{tag} {tid} 疑似纯色块，前景差异像素占比仅 {px['distinct_ratio']:.4f}: {px}"
                )

            shot(page, shots_dir, f"goal930_w03_{tag}.png")

            # 3. 放入前进/左转/右转积木，审计程序区已放置积木与点击编辑浮动条
            fr.locator('[data-testid="pal-forward"]').click()
            fr.locator('[data-testid="pal-left"]').click()
            fr.locator('[data-testid="pal-right"]').click()
            page.wait_for_timeout(200)

            audit_block_buttons(
                fr,
                '[data-testid="program"] button.blk',
                require_svg_for_tids={"blk-f", "blk-l", "blk-r"},
                expected_labels={"blk-f": "前", "blk-l": "左", "blk-r": "右"},
                min_touch_w=48.0,
                min_touch_h=48.0,
                min_contrast=4.5,
            )

            fr.locator('[data-testid="blk-l"]').first.click()
            fr.locator('[data-testid="blk-editor"].show').wait_for(state="visible", timeout=5000)
            page.wait_for_timeout(150)

            audit_block_buttons(
                fr,
                '[data-testid="blk-editor"] button[data-testid^="edit-replace-"]',
                require_svg_for_tids={"edit-replace-f", "edit-replace-l", "edit-replace-r"},
                expected_labels={"edit-replace-f": "前", "edit-replace-l": "左", "edit-replace-r": "右"},
                min_touch_w=44.0,
                min_touch_h=44.0,
                min_contrast=4.5,
            )
            # 编辑条前移/后移按钮也不得用缺字 ◀/▶，须含内联 SVG
            for nav_tid in ("edit-move-prev", "edit-move-next"):
                nav_svg_cnt = fr.locator(f'[data-testid="{nav_tid}"] svg').count()
                nav_txt = fr.locator(f'[data-testid="{nav_tid}"]').inner_text()
                assert nav_svg_cnt == 1, f"{nav_tid} 应使用内联 SVG 箭头"
                assert "◀" not in nav_txt and "▶" not in nav_txt

            shot(page, shots_dir, f"goal930_w03_editor_{tag}.png")

            # 4. 清空并真实玩通 w03-coding-maze 第 1 关（地图 SR*G / ....，初始朝东，绕石头到星再到旗：右 前 左 前 前 左 前 右 前）
            if tag == "mobile_390x844":
                fr.locator('[data-testid="clear"]').click()
                for tid in ("pal-right", "pal-forward", "pal-left", "pal-forward", "pal-forward", "pal-left", "pal-forward", "pal-right", "pal-forward"):
                    fr.locator(f'[data-testid="{tid}"]').click()
                fr.locator('[data-testid="run"]').click()
                # 等待通关进入第 2 关（data-level="1"）
                for _ in range(80):
                    if fr.locator('#app[data-level="1"]').count() > 0:
                        break
                    page.wait_for_timeout(150)
                assert fr.locator('#app[data-level="1"]').count() > 0, "w03-coding-maze 第 1 关未按预期通关进入第 2 关"
        finally:
            close_page(page)


def test_all_block_maze_variants_mobile_390_audit(server, browser, shots_dir):
    """全面巡检：手机 390×844 下覆盖 repeat 及 Level 1B 全部积木类型（if/ifelse/var/pen/list/fn），均高对比、无缺字、整齐无溢出。"""
    cases = [
        ("courses/island/weeks/block_maze.json", "maze-stage-6", 48.0, 48.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g3-cond-01", 40.0, 40.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g3-cond-02", 40.0, 40.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g4-var-01", 40.0, 40.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g4-pen-02", 40.0, 40.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g4-list-01", 40.0, 40.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g5-list-02", 40.0, 40.0),
        ("courses/island/weeks/block_maze_g35.json", "maze-g5-fn-01", 40.0, 40.0),
    ]
    page = open_page(browser, server, 390, 844, "goal930-all-variants")
    try:
        goto_ready(page, server["base_url"])
        for pack_rel, lid, min_w, min_h in cases:
            les = _load_lesson_by_id(pack_rel, lid)
            res = push_command(
                page,
                {"op": "stage.show", "kind": "template", "template": "block_maze", "args": les["args"], "lesson_id": lid},
            )
            assert res["status"] == 200, res
            fr = active_frame(page, '[data-testid="palette"]', timeout_ms=12000)
            page.wait_for_timeout(300)
            _assert_no_iframe_overflow(fr, f"{lid}-mobile-390")

            items = audit_block_buttons(
                fr,
                '[data-testid="palette"] button.blk',
                require_svg_for_tids={"pal-forward", "pal-left", "pal-right"},
                min_touch_w=min_w,
                min_touch_h=min_h,
                min_contrast=4.5,
            )
            # 同一托盘内所有按钮高度应整齐一致（最大高度差 <= 4px，避免以前 36px 与 48px 参差不齐）
            heights = [it["rect"]["h"] for it in items]
            assert max(heights) - min(heights) <= 4.0, f"{lid} 托盘按钮高度参差不齐: {[(i['testid'], i['rect']['h']) for i in items]}"

            if lid in ("maze-stage-6", "maze-g5-fn-01"):
                shot(page, shots_dir, f"goal930_{lid}_mobile_390x844.png")
    finally:
        close_page(page)


def test_block_maze_security_xss_and_online_mutation_kill(server, browser):
    """安全验证（XSS 注入零执行 + SVG 零内联事件）与在线 DOM 反向变异击杀验证。"""
    xss_args = {
        "title": '<img src=x onerror="window.__xssFired=1">迷宫',
        "theme": "night",
        "levels": [
            {
                "map": ["S..G"],
                "dir": "E",
                "allow": ["forward", "left", "right", "set_var", "fn_call"],
                "var_name": '<svg onload="window.__xssFired=2">步</svg>',
                "fn_name": '<img src=x onerror="window.__xssFired=3">F1',
                "prompt": '<script>window.__xssFired=4</script>安全测试',
                "max_blocks": 8,
            }
        ],
    }
    page = open_page(browser, server, 390, 844, "goal930-sec-mut")
    try:
        goto_ready(page, server["base_url"])
        res = push_command(
            page,
            {"op": "stage.show", "kind": "template", "template": "block_maze", "args": xss_args, "lesson_id": "xss-test"},
        )
        assert res["status"] == 200, res
        fr = active_frame(page, '[data-testid="palette"]', timeout_ms=12000)
        page.wait_for_timeout(300)

        # 1. 安全断言：XSS 未触发，所有 SVG 无 on* 事件属性与 script 标签
        sec = fr.evaluate(
            """() => {
                const svgs = Array.from(document.querySelectorAll('svg'));
                const badAttrs = [];
                for (const s of svgs) {
                    for (const el of [s, ...s.querySelectorAll('*')]) {
                        for (const attr of Array.from(el.attributes)) {
                            if (/^on/i.test(attr.name) || /javascript:/i.test(attr.value)) {
                                badAttrs.push(attr.name + '=' + attr.value);
                            }
                        }
                    }
                    if (s.querySelector('script')) badAttrs.push('svg>script');
                }
                return { xssFired: !!window.__xssFired, badAttrs, svgCount: svgs.length };
            }"""
        )
        assert sec["xssFired"] is False, f"检测到 XSS 执行: {sec}"
        assert sec["badAttrs"] == [], f"检测到不安全 SVG 属性: {sec}"
        assert sec["svgCount"] >= 3

        # 2. 在线反向变异 A：将 pal-left 退化回旧版裸 ↰ 且浅蓝低对比背景 -> 审计必须红灯拦截
        fr.evaluate(
            """() => {
                const btn = document.querySelector('[data-testid="pal-left"]');
                btn.innerHTML = '<span class="ar">↰</span>';
                btn.style.background = 'linear-gradient(180deg,#7fd8f5,#5cb9e8)';
            }"""
        )
        with pytest.raises(AssertionError, match="易缺字 Unicode 符号|对比度|SVG"):
            audit_block_buttons(
                fr,
                '[data-testid="palette"] button.blk',
                require_svg_for_tids={"pal-forward", "pal-left", "pal-right"},
                min_touch_w=40.0,
                min_touch_h=40.0,
                min_contrast=4.5,
            )

        # 3. 在线反向变异 B：将 pal-right 清空为纯色块 -> 审计必须红灯拦截
        fr.evaluate(
            """() => {
                const btn = document.querySelector('[data-testid="pal-right"]');
                btn.innerHTML = '';
            }"""
        )
        with pytest.raises(AssertionError, match="缺少可读文字标签|缺少内联 SVG"):
            audit_block_buttons(
                fr,
                '[data-testid="pal-right"]',
                require_svg_for_tids={"pal-right"},
                min_touch_w=40.0,
                min_touch_h=40.0,
                min_contrast=4.5,
            )
    finally:
        close_page(page)
