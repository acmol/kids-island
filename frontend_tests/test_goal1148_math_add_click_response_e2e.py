"""目标 #1148 Playwright 真实浏览器回归测试：
验证启蒙岛加法类关卡（2+1=3 等）在桌面端、iPad 与手机竖/横屏下点击物品即时稳定响应、零遮挡、零动画锁死。
"""
from __future__ import annotations

import pytest

from frontend_tests.conftest import (
    active_frame,
    close_page,
    goto_ready,
    navigate_local,
    open_page,
    shot,
    wait_eval,
)


def _open_lesson(page, pack_id: str, lesson_id: str, selector: str = '[data-testid="prompt"]'):
    prev_token = page.evaluate(
        "() => Number(document.querySelector('[data-testid=\"stage-view\"]')?.dataset?.stageToken || 0)"
    )
    navigate_local(page, pack_id=pack_id, lesson_id=lesson_id)
    wait_eval(
        page,
        f"() => Number(document.querySelector('[data-testid=\"stage-view\"]')?.dataset?.stageToken || 0) > {prev_token}",
        timeout_ms=10000,
    )
    frame = active_frame(page, selector)
    wait_eval(frame, "() => !!document.body.dataset.ready", timeout_ms=10000)
    return frame


def _check_zero_occlusion(frame, label: str, ignore_testids: tuple[str, ...] = ()):
    """核验 iframe 内所有可见可交互按钮均在视口内且中心点不被其他元素遮挡。"""
    rep = frame.evaluate(
        """(ignore) => {
            const ig = new Set(ignore || []);
            const vw = window.innerWidth, vh = window.innerHeight;
            const btns = Array.from(document.querySelectorAll('button, [role=button]')).filter(el => {
                if (el.disabled || el.hidden || el.getAttribute('aria-hidden') === 'true') return false;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden' || cs.pointerEvents === 'none') return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            });
            const occluded = [];
            const outOfView = [];
            for (const el of btns) {
                const tid = el.getAttribute('data-testid') || el.className || el.tagName;
                if (ig.has(tid)) continue;
                const r = el.getBoundingClientRect();
                if (r.bottom > vh + 2 || r.right > vw + 2 || r.top < -2 || r.left < -2) {
                    outOfView.push({tid, rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)], vp: [vw, vh]});
                }
                const cx = Math.min(vw - 1, Math.max(1, r.left + r.width / 2));
                const cy = Math.min(vh - 1, Math.max(1, r.top + r.height / 2));
                const hit = document.elementFromPoint(cx, cy);
                if (hit && !(el === hit || el.contains(hit))) {
                    occluded.push({tid, hitBy: hit.tagName + '.' + String(hit.className || '').slice(0, 40)});
                }
            }
            return {vw, vh, count: btns.length, occluded, outOfView};
        }""",
        list(ignore_testids),
    )
    assert rep["occluded"] == [], f"{label} 存在按钮遮挡: {rep['occluded']}"
    assert rep["outOfView"] == [], f"{label} 存在按钮越出视口: {rep['outOfView']}"


def _dispatch_wiggle_tap(frame, selector: str, dx: float = 14.0, dy: float = 8.0):
    """模拟移动端轻滑抖动触控（pointerdown -> 移动 14px -> pointerup，浏览器不会派发原生 click）。"""
    ok = frame.evaluate(
        """({sel, dx, dy}) => {
            const el = document.querySelector(sel);
            if (!el) return false;
            const r = el.getBoundingClientRect();
            const x0 = r.left + r.width / 2, y0 = r.top + r.height / 2;
            const init = { bubbles: true, cancelable: true, pointerId: 11, pointerType: 'touch', isPrimary: true, button: 0, buttons: 1 };
            el.dispatchEvent(new PointerEvent('pointerdown', Object.assign({}, init, { clientX: x0, clientY: y0 })));
            el.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, init, { clientX: x0 + dx, clientY: y0 + dy })));
            el.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, init, { buttons: 0, clientX: x0 + dx, clientY: y0 + dy })));
            return true;
        }""",
        {"sel": selector, "dx": dx, "dy": dy},
    )
    assert ok, f"未找到元素 {selector}"


@pytest.mark.parametrize(
    ("vp_name", "width", "height"),
    [
        ("desktop", 1024, 768),
        ("mobile_portrait", 390, 844),
        ("mobile_landscape", 844, 390),
    ],
)
def test_add_2_plus_1_click_response_and_zero_occlusion(server, browser, shots_dir, vp_name, width, height):
    """2+1=3 加法关卡（arith-add-01）在多视口下：入场动画不锁 transform、每次点击必有视觉/计数响应、轻滑容错、+ 徽章可点、零遮挡。"""
    assert not server["external"]
    page = open_page(browser, server, width, height, f"g1148-add-{vp_name}")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        frame = _open_lesson(page, "island", "arith-add-01", '[data-testid="add-arena"]')

        # 等待入场动画彻底结束并清除 fly-l / fly-r，不再存在 animation-fill-mode: both 锁死
        wait_eval(
            frame,
            "() => Array.from(document.querySelectorAll('.add-arena .item')).every(el => !el.classList.contains('fly-l') && !el.classList.contains('fly-r') && getComputedStyle(el).animationName === 'none')",
            timeout_ms=2500,
        )
        _check_zero_occlusion(frame, f"arith-add-01/{vp_name}")

        # 1. 点击 item-0：必须立即点亮、更新计数且 transform 真实发生抬起缩放（非恒等矩阵）
        frame.locator('[data-testid="item-0"]').click()
        wait_eval(frame, "() => document.querySelector('[data-testid=\"item-0\"]').classList.contains('lit')", timeout_ms=3000)
        wait_eval(
            frame,
            "() => { const t = getComputedStyle(document.querySelector('[data-testid=\"item-0\"]')).transform; return !!t && t !== 'none' && t !== 'matrix(1, 0, 0, 1, 0, 0)'; }",
            timeout_ms=1500,
        )
        st1 = frame.evaluate(
            """() => {
                const el = document.querySelector('[data-testid="item-0"]');
                return {
                    transform: getComputedStyle(el).transform,
                    tick: el.querySelector('.tick')?.textContent || '',
                    counter: document.querySelector('[data-testid="counter"]')?.innerText || '',
                };
            }"""
        )
        assert st1["tick"] == "1"
        assert "1" in st1["counter"]
        assert st1["transform"] != "matrix(1, 0, 0, 1, 0, 0)" and st1["transform"] != "none", (
            f"item-0 点亮后 transform 被锁死，无抬起缩放反馈: {st1}"
        )

        # 2. 再次点击已点亮的 item-0：必须真实播放 hopy 弹跳动画（不再被 flyInL 覆盖）
        frame.locator('[data-testid="item-0"]').click()
        anim_after_retap = frame.evaluate("() => getComputedStyle(document.querySelector('[data-testid=\"item-0\"]')).animationName")
        assert anim_after_retap == "hopy", f"二次点击已点亮物品未触发 hopy 弹跳，实际 animationName={anim_after_retap!r}"

        # 3. 模拟移动端轻滑抖动触控（无原生 click）点击 item-1：仍须即时响应并计数到 2
        _dispatch_wiggle_tap(frame, '[data-testid="item-1"]')
        wait_eval(frame, "() => document.querySelector('[data-testid=\"item-1\"]').classList.contains('lit')", timeout_ms=3000)
        assert frame.locator('[data-testid="item-1"] .tick').inner_text() == "2"

        # 4. 朗读播报触发后立即点击 item-2：不应被朗读阻塞，立即计数到 3
        frame.locator('[data-testid="kit-read-aloud"]').click()
        frame.locator('[data-testid="item-2"]').click()
        wait_eval(frame, "() => document.querySelector('[data-testid=\"item-2\"]').classList.contains('lit')", timeout_ms=3000)
        assert frame.locator('[data-testid="item-2"] .tick').inner_text() == "3"
        assert "3" in frame.locator('[data-testid="counter"]').inner_text()

        # 5. 点击中间橙色「+」徽章：必须真实触发合在一起动画
        frame.locator('[data-testid="add-op-badge"]').click()
        wait_eval(frame, "() => document.querySelector('[data-testid=\"add-arena\"]')?.dataset?.merged === '1'", timeout_ms=4000)

        # 6. 答错触发自动演示后，演示途中立刻真实点击 item-0 坐标：必须取消自动演示定时器并保持用户计数不被回写
        frame.locator('[data-testid="choice-2"]').click()
        wait_eval(frame, "() => document.querySelector('[data-testid=\"add-arena\"]')?.dataset?.merged === '1'", timeout_ms=3000)
        box0 = frame.locator('[data-testid="item-0"]').bounding_box()
        assert box0 is not None
        page.mouse.click(box0["x"] + box0["width"] / 2, box0["y"] + box0["height"] / 2)
        wait_eval(frame, "() => document.querySelector('[data-testid=\"item-0\"]').classList.contains('lit')", timeout_ms=3000)
        # 验证残留自动演示定时器已被彻底清除（不会继续自动点亮 item-1 / item-2）
        wait_eval(
            frame,
            "() => document.querySelectorAll('.add-arena .item.lit').length === 1 && document.querySelector('[data-testid=\"item-0\"] .tick').textContent === '1'",
            timeout_ms=3000,
        )

        shot(page, shots_dir, f"g1148-add-2plus1-{vp_name}.png")

        # 7. 选择正确答案 3，推进到第 2 轮（2+2=4）
        frame.locator('[data-testid="choice-3"]').click()
        wait_eval(frame, "() => document.getElementById('app')?.dataset?.round === '1'", timeout_ms=5000)
        assert errors == []
    finally:
        close_page(page)


@pytest.mark.parametrize(
    ("vp_name", "width", "height"),
    [
        ("desktop", 1024, 768),
        ("mobile_portrait", 390, 844),
        ("mobile_landscape", 844, 390),
    ],
)
def test_bond_plates_items_and_zero_occlusion(server, browser, shots_dir, vp_name, width, height):
    """凑数加法（w05-math-bond: 1+?=4）在桌面与手机竖/横屏下零遮挡、已有盘可点、再放盘可点、轻滑容错。"""
    assert not server["external"]
    page = open_page(browser, server, width, height, f"g1148-bond-{vp_name}")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        frame = _open_lesson(page, "age-4-5", "w05-math-bond", '[data-testid="plate-left"]')

        # 1. 全按钮零遮挡、零越界（重点校验 390×844 下 bond-check 不被篮子苹果覆盖、844×390 下不出屏）
        _check_zero_occlusion(frame, f"w05-math-bond/{vp_name}")

        # 2. 点击左侧「已有 1」盘内苹果：必须有视觉弹跳与提示反馈（非死按钮）
        given_item = frame.locator('[data-testid="plate-left"] .item').first
        given_item.click()
        given_anim = frame.evaluate("() => getComputedStyle(document.querySelector('[data-testid=\"plate-left\"] .item')).animationName")
        assert given_anim == "hopy", f"左侧已有盘物品点击无弹跳反馈: {given_anim!r}"

        # 3. 点击右侧虚线「再放」盘空白处：必须从篮子放入 1 个物品
        frame.locator('[data-testid="plate-right"]').click()
        wait_eval(frame, "() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === 1", timeout_ms=3000)

        # 4. 轻滑抖动触控点击篮子中第 1 个苹果：必须放入右侧盘（共 2 个）
        _dispatch_wiggle_tap(frame, '[data-testid="basket"] .item')
        wait_eval(frame, "() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === 2", timeout_ms=3000)

        # 5. 再正常点击篮子中 1 个苹果凑够 3 个，然后真实点击绿色「凑好啦」（禁用 force=True）
        frame.locator('[data-testid="basket"] .item').first.click()
        wait_eval(frame, "() => document.querySelectorAll('[data-testid=\"plate-right\"] .item').length === 3", timeout_ms=3000)
        shot(page, shots_dir, f"g1148-bond-{vp_name}.png")
        frame.locator('[data-testid="bond-check"]').click()
        wait_eval(frame, "() => document.getElementById('app')?.dataset?.round === '1'", timeout_ms=8000)
        assert errors == []
    finally:
        close_page(page)


def test_vertical_add_sticks_clickable_and_landscape_zero_occlusion(server, browser, shots_dir):
    """竖式加法（pv100-add20-01 / pv100-add100-02）小棒点击有反馈，且手机横屏 844×390 下零按钮遮挡。"""
    assert not server["external"]
    page = open_page(browser, server, 844, 390, "g1148-vadd-land")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        frame = _open_lesson(page, "island", "pv100-add20-01", '[data-testid="vadd-stage"]')
        _check_zero_occlusion(frame, "pv100-add20-01/844x390")

        # 点击个位单根小棒：必须有可见点亮/弹跳响应
        stick = frame.locator('[data-testid="sticks-a-ones"] .stick-single').first
        stick.click()
        wait_eval(frame, "() => document.querySelector('[data-testid=\"sticks-a-ones\"] .stick-single').classList.contains('lit')", timeout_ms=3000)
        shot(page, shots_dir, "g1148-vadd-844x390.png")

        # 切换到两位数竖式进位加法（带数字键盘）
        frame2 = _open_lesson(page, "island", "pv100-add100-02", '[data-testid="vadd-stage"]')
        _check_zero_occlusion(frame2, "pv100-add100-02/844x390")
        bundle = frame2.locator('[data-testid="sticks-a-tens"] .stick-bundle').first
        bundle.click()
        wait_eval(frame2, "() => document.querySelector('[data-testid=\"sticks-a-tens\"] .stick-bundle').classList.contains('lit')", timeout_ms=3000)
        assert errors == []
    finally:
        close_page(page)


def test_div_drop_in_and_math_lab_g35_split_add_text_click(server, browser):
    """除法 drop-in 同样不锁死 transform/hopy，且 math_lab_g35 矩形分配律直接点文字标签也能命中左右块。"""
    assert not server["external"]
    page = open_page(browser, server, 844, 390, "g1148-div-g35")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        frame = _open_lesson(page, "island", "arith-div-01", '[data-testid="div-arena"]')
        wait_eval(frame, "() => document.querySelector('[data-testid=\"div-arena\"]')?.dataset?.dealt === '4'", timeout_ms=6000)
        wait_eval(
            frame,
            "() => Array.from(document.querySelectorAll('.div-basket .item')).every(el => !el.classList.contains('drop-in') && getComputedStyle(el).animationName === 'none')",
            timeout_ms=2500,
        )
        _check_zero_occlusion(frame, "arith-div-01/844x390")
        it0 = frame.locator('[data-testid="div-basket-0"] .item').first
        it0.click()
        wait_eval(
            frame,
            "() => { const t = getComputedStyle(document.querySelector('[data-testid=\"div-basket-0\"] .item')).transform; return !!t && t !== 'none' && t !== 'matrix(1, 0, 0, 1, 0, 0)'; }",
            timeout_ms=1500,
        )

        # math_lab_g35 分配律 split_add：点击 SVG <text> 中心必须命中左/右块
        page.goto(f"{server['base_url']}/templates/math_lab_g35.html", wait_until="domcontentloaded")
        wait_eval(page, "() => !!document.body.dataset.ready", timeout_ms=10000)
        page.evaluate(
            """() => window.StageBridge.init({
                title: "分配律点击测试",
                mode: "area_distributive",
                rounds: [{
                    subtype: "split_add",
                    a: 4, b: 10, c: 2,
                    answer: "48",
                    choices: ["44", "48", "52"],
                    prompt: "拆开算 4×(10+2)"
                }]
            })"""
        )
        page.locator('[data-testid="mlg-area-split"]').click()
        # 直接点击「点我算左块」和「点我算右块」的文字坐标
        for txt in ("点我算左块", "点我算右块"):
            box = page.evaluate(
                """(t) => {
                    const node = Array.from(document.querySelectorAll('svg text')).find(el => (el.textContent || '').includes(t));
                    if (!node) return null;
                    const r = node.getBoundingClientRect();
                    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
                }""",
                txt,
            )
            assert box is not None, f"未找到标签 {txt}"
            page.mouse.click(box["x"], box["y"])
        wait_eval(page, "() => !document.querySelector('[data-testid=\"mlg-choice-0\"]')?.disabled", timeout_ms=3000)
        assert errors == []
    finally:
        close_page(page)
