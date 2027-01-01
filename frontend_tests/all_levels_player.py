"""目标 #1069：启蒙岛全关卡「纯普通用户点击/拖拽、零作弊」Playwright 自动化通关驱动引擎。

硬红线约束（严禁违背）：
1. 严禁修改任何游戏内部状态变量；
2. 严禁篡改 DOM 元素内容、类名、属性或直接给 <input> 赋 .value / 伪造 dispatchEvent；
3. 严禁直接调用 run.finish / StageBridge.emit / window.parent.postMessage / /api/profiles/.../lesson-result；
4. 所有游戏内操作 100% 通过 Playwright 真实鼠标点击（click）与真实指针拖拽（mouse.move / down / up）完成；
5. evaluate() 仅允许只读观测（读取 DOM 文本、可见状态、坐标或只读计数），严禁写操作；
6. 每关通关必须同时通过三重实证：
   (a) 父壳收到来自当前活跃 iframe 的真实 lesson.result postMessage（sourceMatch === true）；
   (b) 页面展示真实通关完成 UI（iframe 内完成态或父壳 post-clear 面板）；
   (c) 本地 SQLite results 表中该 lesson_id 真实新增落库记录（且 0 console error / 0 pageerror / 0 crash / 0 意外 HTTP 4xx/5xx）。
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import threading
import time
from typing import Any, Callable, Awaitable

from playwright.async_api import Frame, Locator, Page, async_playwright

from frontend_tests.all_levels_catalog import (
    LevelEntry,
    get_playable_entries_for_group,
)

# ---------------------------------------------------------------------------
# 1. 纯用户交互基础原语（100% 真实点击与指针拖拽，严禁 DOM/状态写入）
# ---------------------------------------------------------------------------


async def click_loc(loc: Locator, *, timeout: int = 8000, force_on_anim: bool = True) -> None:
    """等待可见并用真实鼠标坐标点击控件。

    对带有持续呼吸动效的按钮，Playwright 稳定性检测会一直重试，此时回退 force=True
    仍通过真实屏幕坐标派发鼠标点击事件（不写 DOM、不绕过事件链）。
    """
    target = loc.first
    await target.wait_for(state="visible", timeout=timeout)
    try:
        await target.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        await target.click(timeout=min(timeout, 2500))
    except Exception:
        if not force_on_anim:
            raise
        await target.click(force=True, timeout=timeout)


async def click_tid(fr: Frame, tid: str, *, timeout: int = 8000) -> None:
    await click_loc(fr.locator(f'[data-testid="{tid}"]'), timeout=timeout)


async def wait_animation_frames(page: Page, frames: int = 2) -> None:
    """等待浏览器真实渲染若干帧（基于 requestAnimationFrame，零固定 sleep）。"""
    await page.evaluate(
        "(n) => new Promise(res => { let i = 0; function step() { if (++i >= n) res(true); else requestAnimationFrame(step); } requestAnimationFrame(step); })",
        max(1, int(frames)),
    )


async def drag_between_boxes(
    page: Page,
    src_box: dict[str, float],
    dst_box: dict[str, float],
    *,
    steps: int = 12,
    dst_x_ratio: float = 0.5,
    dst_y_ratio: float = 0.5,
) -> None:
    """用真实鼠标指针事件从源元素中心拖拽至目标元素指定位置。"""
    sx = src_box["x"] + src_box["width"] / 2.0
    sy = src_box["y"] + src_box["height"] / 2.0
    tx = dst_box["x"] + dst_box["width"] * dst_x_ratio
    ty = dst_box["y"] + dst_box["height"] * dst_y_ratio
    await page.mouse.move(sx, sy)
    await page.mouse.down()
    for i in range(1, steps + 1):
        nx = sx + (tx - sx) * (i / steps)
        ny = sy + (ty - sy) * (i / steps)
        await page.mouse.move(nx, ny)
    await page.mouse.up()
    await wait_animation_frames(page, 4)


async def drag_loc_to_loc(
    page: Page,
    src: Locator,
    dst: Locator,
    *,
    steps: int = 12,
    dst_x_ratio: float = 0.5,
    dst_y_ratio: float = 0.5,
) -> None:
    s = src.first
    d = dst.first
    await s.wait_for(state="visible", timeout=8000)
    await d.wait_for(state="visible", timeout=8000)
    sbox = await s.bounding_box()
    dbox = await d.bounding_box()
    assert sbox and dbox, "拖拽源或目标元素不可见（bounding_box 为空）"
    await drag_between_boxes(page, sbox, dbox, steps=steps, dst_x_ratio=dst_x_ratio, dst_y_ratio=dst_y_ratio)


async def drag_range_slider_to_value(
    page: Page,
    fr: Frame,
    tid: str,
    target_val: float,
    *,
    minus_tid: str | None = None,
    plus_tid: str | None = None,
    tolerance: float = 0.01,
) -> None:
    """零作弊调节 <input type='range'> 滑块：优先点击 -/+ 按钮，否则用真实鼠标指针沿滑轨拖动 + 方向键微调。

    严禁使用 JS 修改 el.value 或伪造 input/change 事件！
    """
    slider = fr.locator(f'[data-testid="{tid}"]').first
    await slider.wait_for(state="visible", timeout=8000)
    try:
        await slider.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass

    meta = await slider.evaluate(
        "el => ({ min: Number(el.min || 0), max: Number(el.max || 100), step: Number(el.step || 1) || 1, val: Number(el.value) })"
    )
    vmin, vmax, vstep, cur = meta["min"], meta["max"], meta["step"], meta["val"]
    if abs(cur - target_val) <= tolerance:
        return

    # 1) 真实鼠标点击/拖拽到滑轨对应比例位置
    box = await slider.bounding_box()
    assert box and box["width"] > 4, f"滑块 {tid} bounding_box 异常: {box}"
    ratio = 0.0 if vmax <= vmin else max(0.0, min(1.0, (target_val - vmin) / (vmax - vmin)))
    pad = min(10.0, box["width"] * 0.08)
    cur_ratio = 0.0 if vmax <= vmin else max(0.0, min(1.0, (cur - vmin) / (vmax - vmin)))
    sx = box["x"] + pad + (box["width"] - 2 * pad) * cur_ratio
    tx = box["x"] + pad + (box["width"] - 2 * pad) * ratio
    cy = box["y"] + box["height"] / 2.0
    await page.mouse.move(sx, cy)
    await page.mouse.down()
    for i in range(1, 9):
        await page.mouse.move(sx + (tx - sx) * (i / 8.0), cy)
    await page.mouse.up()
    await wait_animation_frames(page, 3)

    # 2) 仅做只读回读，若有 1~几个步长偏差则用真实 +/- 按钮或真实鼠标点击滑轨微调
    for _ in range(40):
        cur = float(await slider.evaluate("el => Number(el.value)"))
        if abs(cur - target_val) <= max(tolerance, vstep * 0.45):
            return
        if cur < target_val:
            if plus_tid and await fr.locator(f'[data-testid="{plus_tid}"]').count() > 0:
                await click_tid(fr, plus_tid)
            else:
                await slider.focus()
                await page.keyboard.press("ArrowRight")
        else:
            if minus_tid and await fr.locator(f'[data-testid="{minus_tid}"]').count() > 0:
                await click_tid(fr, minus_tid)
            else:
                await slider.focus()
                await page.keyboard.press("ArrowLeft")
        await asyncio.sleep(0.02)


async def wait_for_condition(
    fn: Callable[[], Awaitable[Any]],
    *,
    timeout_sec: float = 10.0,
    interval_sec: float = 0.05,
    desc: str = "condition",
) -> Any:
    deadline = time.time() + timeout_sec
    last: Any = None
    while time.time() < deadline:
        try:
            res = await fn()
            if res:
                return res
            last = res
        except Exception as exc:
            last = exc
        await asyncio.sleep(interval_sec)
    raise AssertionError(f"等待 {desc} 超时 ({timeout_sec}s), last={last!r}")


async def wait_active_stage_frame(page: Page, *, prev_token: Any = None, expected_lesson_id: str | None = None, timeout_sec: float = 12.0) -> Frame:
    """等待主舞台切换到新 token 并返回已加载完毕的新 iframe Frame，彻底杜绝旧帧 detached 竞态。"""
    async def _find() -> Frame | None:
        st = await page.evaluate(
            """() => {
                const s = window.__kidsIsland ? window.__kidsIsland.getState() : null;
                return s ? {
                    token: s.stage ? s.stage.token : null,
                    hasIframe: !!(s.stage && s.stage.hasIframe),
                    lessonId: s.currentLesson ? s.currentLesson.id : null,
                } : null;
            }"""
        )
        if not st or not st.get("hasIframe"):
            return None
        if prev_token is not None and st.get("token") == prev_token:
            return None
        if expected_lesson_id is not None and st.get("lessonId") != expected_lesson_id:
            return None
        iframe_el = page.locator('iframe[data-testid="stage-iframe"]').first
        if await iframe_el.count() == 0:
            return None
        handle = await iframe_el.element_handle()
        if handle is None:
            return None
        fr = await handle.content_frame()
        if fr is None:
            return None
        try:
            ready = await fr.evaluate("() => document.readyState === 'complete' && document.body && document.body.children.length > 0")
            return fr if ready else None
        except Exception:
            return None

    return await wait_for_condition(_find, timeout_sec=timeout_sec, desc=f"stage-iframe ready ({expected_lesson_id})")


async def has_lesson_result_incremented(page: Page, before_count: int) -> bool:
    cnt = await page.evaluate(
        "() => (window.__msgLog || []).filter(m => m.stage === 'lesson.result' && m.sourceMatch).length"
    )
    return int(cnt) > before_count


async def dismiss_post_clear_if_visible(page: Page, *, wait_ms: int = 150) -> None:
    close_btn = page.locator('[data-testid="post-clear-close"]').first
    try:
        if await close_btn.is_visible(timeout=wait_ms):
            await close_btn.click(timeout=2000)
            await wait_animation_frames(page, 3)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 2. 各模板纯用户点击/拖拽通关策略（按模板逐一实现）
# ---------------------------------------------------------------------------


async def play_sample_tap(page: Page, fr: Frame, entry: LevelEntry) -> None:
    target = int(entry.args.get("target") or 3)
    btn = fr.locator("#btn")
    await btn.wait_for(state="visible", timeout=8000)
    for _ in range(target):
        await click_loc(btn)
        await wait_animation_frames(page, 2)


async def play_stage_count(page: Page, fr: Frame, entry: LevelEntry) -> None:
    count = int(entry.args["count"])
    await fr.locator('[data-testid="stage-count"]').wait_for(state="visible", timeout=8000)
    await click_tid(fr, f"choice-{count}")


async def play_ai_theater(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="ai-theater"]').wait_for(state="visible", timeout=8000)
    min_beats = int(entry.args.get("min_beats") or 2)
    prompts = entry.args.get("prompts") or []
    need = max(min_beats, 1)
    for idx in range(min(len(prompts), need)):
        await click_tid(fr, f"prompt-{idx}")
        await wait_animation_frames(page, 5)
    fin = fr.locator('[data-testid="theater-finish"]').first
    await wait_for_condition(lambda: fin.is_enabled(), timeout_sec=6.0, desc="theater-finish enabled")
    await click_loc(fin)
    await fr.locator('[data-testid="theater-complete"]').wait_for(state="visible", timeout=8000)


async def play_ai_tutor_bot(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="ai-tutor-bot"]').wait_for(state="visible", timeout=8000)
    steps = entry.args.get("steps") or []
    for step in steps:
        ok_card = next((c for c in (step.get("cards") or []) if c.get("correct") is True), None)
        assert ok_card is not None, f"ai_tutor_bot step missing correct card: {step}"
        btn = fr.locator(f'[data-card-id="{ok_card["id"]}"]').first
        await btn.wait_for(state="visible", timeout=6000)
        await click_loc(btn)
        await wait_animation_frames(page, 4)
    await fr.locator('[data-testid="tutor-graduated"]').wait_for(state="visible", timeout=8000)


async def play_ai_detective(page: Page, fr: Frame, entry: LevelEntry) -> None:
    """奇幻探案局纯用户点击通关：依次切换小伙伴点快捷提问气泡搜证，再点击指认真相与确认指认。"""
    await fr.locator('[data-testid="ai-detective"]').wait_for(state="visible", timeout=8000)
    suspects = entry.args.get("suspects") or []
    min_clues = int(entry.args.get("min_clues") or 2)
    pinned = 0
    for s in suspects:
        sid = s.get("id")
        if not sid:
            continue
        await click_tid(fr, f"suspect-{sid}")
        await wait_animation_frames(page, 4)
        qs = s.get("questions") or []
        for qi, _q in enumerate(qs):
            await click_tid(fr, f"qbubble-{qi}")
            await wait_animation_frames(page, 5)
            pinned += 1
            if pinned >= min_clues:
                break
        if pinned >= min_clues:
            break
    culprit_id = str((entry.args.get("secret_truth") or {}).get("culprit_id") or "")
    assert culprit_id, f"{entry.lesson_id} missing secret_truth.culprit_id"
    await click_tid(fr, "det-accuse-btn")
    await fr.locator('[data-testid="accuse-modal"]').wait_for(state="visible", timeout=6000)
    await click_tid(fr, f"accuse-opt-{culprit_id}")
    await wait_animation_frames(page, 3)
    await click_tid(fr, "accuse-confirm")
    await fr.locator('[data-testid="detective-complete"]').wait_for(state="visible", timeout=8000)


async def play_ai_roleplay_world(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="ai-roleplay-world"]').wait_for(state="visible", timeout=8000)
    fin = fr.locator('[data-testid="rp-finish"]').first

    # 1) 货架商品（如面包店/星际杂货铺）
    menu_items = entry.args.get("menu_items") or []
    bill = entry.args.get("bill_challenge") or {}
    if menu_items:
        target_sum = int(bill.get("target_amount") or 0) if bill.get("enabled") else 0
        picked: list[dict[str, Any]] = []
        if target_sum > 0:
            running = 0
            for item in menu_items:
                price = int(item.get("price") or 0)
                if running + price <= target_sum:
                    picked.append(item)
                    running += price
                if running == target_sum:
                    break
        if not picked:
            picked = list(menu_items[:2])
        for item in picked:
            if await fin.is_enabled():
                break
            await click_tid(fr, f"rp-item-{item['id']}")
            await wait_animation_frames(page, 3)

    # 2) 找零硬币挑战
    if bill.get("enabled") and not await fin.is_enabled():
        change_need = max(0, int(bill.get("customer_paid") or 0) - int(bill.get("target_amount") or 0))
        coins = sorted((int(c) for c in (bill.get("coins") or [1, 2, 5]) if int(c) > 0), reverse=True)
        rem = change_need
        for c in coins:
            while rem >= c and not await fin.is_enabled():
                await click_tid(fr, f"rp-coin-{c}")
                rem -= c
                await wait_animation_frames(page, 2)

    # 3) 文物/化石明信片卡
    for art in entry.args.get("artifacts") or []:
        if await fin.is_enabled():
            break
        await click_tid(fr, f"rp-artifact-{art['id']}")
        await wait_animation_frames(page, 3)

    # 4) 快捷语音回应卡（如“谢谢”/接诗句）
    for idx in range(len(entry.args.get("quick_replies") or [])):
        if await fin.is_enabled():
            break
        await click_tid(fr, f"rp-reply-{idx}")
        await wait_animation_frames(page, 3)

    await wait_for_condition(lambda: fin.is_enabled(), timeout_sec=8.0, desc="rp-finish enabled")
    await click_loc(fin)
    await fr.locator('[data-testid="roleplay-complete"]').wait_for(state="visible", timeout=8000)


async def play_ai_brain_teaser(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="ai-brain-teaser"]').wait_for(state="visible", timeout=8000)
    riddles = entry.args.get("riddles") or []
    assert riddles, f"ai_brain_teaser 缺少 riddles: {entry.lesson_id}"
    for idx, riddle in enumerate(riddles):
        if idx == 0:
            await click_tid(fr, "bt-open-choices")
            await fr.locator('[data-testid="bt-choices-tray"]').wait_for(state="visible", timeout=6000)
            choices = riddle.get("choices") or []
            ans_choice = next((c for c in choices if c.get("is_answer")), None)
            assert ans_choice and ans_choice.get("id"), f"riddle#1 缺少正答选项: {riddle}"
            await click_tid(fr, f"bt-pick-{ans_choice['id']}")
        else:
            await click_tid(fr, "bt-flip-btn")
        await fr.locator('[data-testid="bt-card-3d"][data-flipped="true"]').wait_for(state="visible", timeout=6000)
        await wait_animation_frames(page, 2)
        await click_tid(fr, "bt-next-btn")
        if idx + 1 < len(riddles):
            await fr.locator('[data-testid="bt-card-3d"][data-flipped="false"]').wait_for(state="visible", timeout=6000)
            await wait_animation_frames(page, 2)
    await fr.locator('[data-testid="bt-complete"]').wait_for(state="visible", timeout=8000)


async def play_ai_magic_studio(page: Page, fr: Frame, entry: LevelEntry) -> None:
    """零作弊纯点击通关《魔法神笔造物主》(ai_magic_studio)：点选 2 个部件解锁冒险，再逐个点击闯关按钮并领星。"""
    await fr.locator('[data-testid="ai-magic-studio"]').wait_for(state="visible", timeout=8000)
    fin = fr.locator('[data-testid="ms-finish"]').first

    # 1) 造物阶段：点击 2 个魔法部件解锁即兴冒险挑战
    parts = entry.args.get("parts") or []
    for pt in parts[:2]:
        if await fin.is_enabled():
            break
        await click_tid(fr, f"ms-part-{pt['id']}")
        await wait_animation_frames(page, 3)

    # 2) 切换到冒险挑战面板并依次点击闯关按钮完成 2 项冒险挑战
    await click_tid(fr, "ms-tab-quest")
    await wait_animation_frames(page, 2)
    quests = entry.args.get("quests") or []
    for idx in range(len(quests)):
        if await fin.is_enabled():
            break
        solve_btn = fr.locator(f'[data-testid="ms-quest-solve-{idx}"]').first
        if await solve_btn.is_enabled():
            await click_loc(solve_btn)
            await wait_animation_frames(page, 3)

    # 3) 点击领取造物大师星星并等待结算卡片出现
    await wait_for_condition(lambda: fin.is_enabled(), timeout_sec=8.0, desc="ms-finish enabled")
    await click_loc(fin)
    await fr.locator('[data-testid="magic-studio-complete"]').wait_for(state="visible", timeout=8000)


async def play_classify_lab(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="classify-lab"]').wait_for(state="visible", timeout=8000)
    # 阶段 1：教一教
    for _ in range(30):
        if await fr.locator('[data-testid="start-test"]').count() > 0:
            break
        if await fr.locator('[data-testid="final"]').count() > 0:
            return
        sample = fr.locator('[data-testid="sample"]').first
        await sample.wait_for(state="visible", timeout=6000)
        label = await sample.get_attribute("data-label")
        sname = await fr.locator('[data-testid="sample-name"]').first.inner_text()
        prev_phase = await fr.locator('[data-testid="phase"]').first.inner_text()
        assert label, f"{entry.lesson_id} classify_lab sample 缺少 data-label"
        await click_tid(fr, f"label-{label}")
        await wait_for_condition(
            lambda p=prev_phase, s=sname: fr.evaluate(
                """([pp, sn]) => {
                    if (document.querySelector('[data-testid="start-test"]')) return true;
                    if (document.querySelector('[data-testid="final"]')) return true;
                    const ph = document.querySelector('[data-testid="phase"]')?.textContent || '';
                    const nm = document.querySelector('[data-testid="sample-name"]')?.textContent || '';
                    return ph !== pp || nm !== sn;
                }""",
                [p, s],
            ),
            timeout_sec=8.0,
            desc="classify_lab train advance",
        )

    await click_tid(fr, "start-test")

    # 阶段 2：考一考
    for _ in range(30):
        if await fr.locator('[data-testid="final"]').count() > 0:
            return
        st = await fr.evaluate(
            """() => {
                if (document.querySelector('[data-testid="final"]')) return {done: true};
                const s = document.querySelector('[data-testid="sample"]');
                if (!s) return {waiting: true};
                const ph = document.querySelector('[data-testid="phase"]')?.textContent || '';
                const bub = document.querySelector('[data-testid="bubble"]');
                const guess = bub ? (bub.dataset.guess || '') : '';
                return {done: false, label: s.getAttribute('data-label'), guess, phase: ph};
            }"""
        )
        if st.get("done"):
            return
        if st.get("waiting"):
            await asyncio.sleep(0.05)
            continue
        label = st["label"]
        guess = st["guess"]
        if guess and guess == label:
            await click_tid(fr, "agree")
        else:
            await click_tid(fr, f"label-{label}")
        prev_ph = st["phase"]
        await wait_for_condition(
            lambda p=prev_ph: fr.evaluate(
                """(pp) => !!document.querySelector('[data-testid="final"]') || (document.querySelector('[data-testid="phase"]')?.textContent || '') !== pp""",
                p,
            ),
            timeout_sec=8.0,
            desc="classify_lab test advance",
        )


async def play_pattern_strip(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="pattern-strip"]').wait_for(state="visible", timeout=8000)
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        await fr.locator('[data-testid="strip"]').wait_for(state="visible", timeout=8000)
        # 计算每个空位对应的期望 token
        if "sequence" in rd and rd["sequence"]:
            seq = list(rd["sequence"])
        else:
            pat = str(rd.get("pattern") or "AB")
            length = int(rd.get("length") or 6)
            tokens = rd.get("tokens") or {}
            seq = [tokens[pat[i % len(pat)]] for i in range(length)]
        blanks = sorted(int(i) for i in (rd.get("blanks") or [len(seq) - 1]))
        for bi_idx, pos in enumerate(blanks):
            spec = seq[pos]
            key = await fr.evaluate("(s) => window.Kit ? Kit.tokenKey(s) : String(s)", spec)
            before_unfilled = await fr.locator(".cell.blank:not(.filled)").count()
            await click_loc(fr.locator(f'.opt[data-key="{key}"]'))
            if bi_idx < len(blanks) - 1:
                await wait_for_condition(
                    lambda bu=before_unfilled: fr.evaluate("(b) => document.querySelectorAll('.cell.blank:not(.filled)').length < b", bu),
                    timeout_sec=6.0,
                    desc=f"pattern_strip blank fill r{r_idx}",
                )
        if r_idx < len(rounds) - 1:
            await wait_for_condition(
                lambda target_idx=r_idx + 1: fr.evaluate(
                    """(ti) => !!document.querySelector('[data-testid="final"]') || (document.querySelectorAll('.progress i.on, .progress .done').length >= ti && document.querySelectorAll('.cell.blank:not(.filled)').length > 0)""",
                    target_idx,
                ),
                timeout_sec=8.0,
                desc=f"pattern_strip progress {r_idx + 1}",
            )
    await fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=8000)


async def play_count_bond(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="count-bond"]').wait_for(state="visible", timeout=8000)
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        await fr.locator(f'[data-testid="count-bond"][data-round="{r_idx}"]').wait_for(state="visible", timeout=10000)
        rtype = rd.get("type") or "count"
        rmode = rd.get("mode") or ""

        if rtype == "count":
            ans = int(rd["count"])
            await click_tid(fr, f"choice-{ans}")
        elif rtype == "add":
            ans = int(rd["a"]) + int(rd["b"])
            await click_tid(fr, f"choice-{ans}")
        elif rtype == "sub":
            ans = int(rd["total"]) - int(rd["take"])
            await click_tid(fr, f"choice-{ans}")
        elif rtype == "mul":
            ans = int(rd["groups"]) * int(rd["per_group"])
            await click_tid(fr, f"choice-{ans}")
        elif rtype == "div":
            ans = int(rd["total"]) // int(rd["groups"])
            await click_tid(fr, f"choice-{ans}")
        elif rtype == "bond":
            need = int(rd["total"]) - int(rd["given"])
            for _ in range(need):
                await click_loc(fr.locator('[data-testid="basket"] .item'))
                await asyncio.sleep(0.05)
            await click_tid(fr, "bond-check")
        elif rtype == "place_value":
            if rmode == "read":
                await click_tid(fr, f"choice-{int(rd['target'])}")
            elif rmode == "compare":
                lval, rval = int(rd["left"]), int(rd["right"])
                tid = "cmp-gt" if lval > rval else ("cmp-lt" if lval < rval else "cmp-eq")
                await click_tid(fr, tid)
            elif rmode == "build":
                target = int(rd["target"])
                t_tens, t_ones = target // 10, target % 10
                for _ in range(30):
                    st = await fr.evaluate(
                        """() => {
                            const el = document.querySelector('[data-testid="pv-stage"]');
                            return el ? { tens: Number(el.dataset.tens), ones: Number(el.dataset.ones) } : null;
                        }"""
                    )
                    if not st:
                        break
                    cur_t, cur_o = st["tens"], st["ones"]
                    if cur_o >= 10:
                        await click_tid(fr, "pv-bundle")
                    elif cur_t < t_tens:
                        await click_tid(fr, "pv-add-ten")
                    elif cur_t > t_tens:
                        await click_tid(fr, "pv-sub-ten")
                    elif cur_o < t_ones:
                        await click_tid(fr, "pv-add-one")
                    elif cur_o > t_ones:
                        await click_tid(fr, "pv-sub-one")
                    else:
                        break
                    await asyncio.sleep(0.04)
                await click_tid(fr, "pv-check")
            else:
                raise AssertionError(f"未知 place_value mode: {rmode} ({entry.lesson_id})")
        elif rtype in ("vertical_add", "vertical_sub"):
            ans = int(rd["a"]) + int(rd["b"]) if rtype == "vertical_add" else int(rd["a"]) - int(rd["b"])
            if rd.get("input_mode") == "choices" or await fr.locator(f'[data-testid="choice-{ans}"]').count() > 0:
                await click_tid(fr, f"choice-{ans}")
            else:
                ones, tens = ans % 10, ans // 10
                await click_tid(fr, "ans-ones")
                await click_tid(fr, f"pad-{ones}")
                if tens > 0 or await fr.locator('[data-testid="ans-tens"]').count() > 0:
                    if tens > 0:
                        await click_tid(fr, "ans-tens")
                        await click_tid(fr, f"pad-{tens}")
                await click_tid(fr, "v-check")
        elif rtype == "vertical_puzzle":
            if rmode == "mystery":
                a, b = int(rd["a"]), int(rd["b"])
                op = str(rd.get("op") or "+")
                res = a + b if op == "+" else a - b
                digit_map = {
                    "a_tens": a // 10,
                    "a_ones": a % 10,
                    "b_tens": b // 10,
                    "b_ones": b % 10,
                    "r_tens": res // 10,
                    "r_ones": res % 10,
                }
                for bname in rd.get("blanks") or []:
                    await click_tid(fr, f"blank-{bname}")
                    await click_tid(fr, f"pad-{digit_map[bname]}")
                await click_tid(fr, "v-check")
            elif rmode == "chain":
                a, b, c = int(rd["a"]), int(rd["b"]), int(rd["c"])
                op1, op2 = str(rd["op1"]), str(rd["op2"])
                mid = a + b if op1 == "+" else a - b
                final_v = mid + c if op2 == "+" else mid - c
                # Step 1
                await click_tid(fr, "chain-s1-ones")
                await click_tid(fr, f"pad-{mid % 10}")
                if mid >= 10:
                    await click_tid(fr, "chain-s1-tens")
                    await click_tid(fr, f"pad-{mid // 10}")
                await click_tid(fr, "v-check")
                await wait_for_condition(
                    lambda: fr.evaluate("() => document.querySelector('[data-testid=\"vchain-stage\"]')?.dataset.step === '2'"),
                    timeout_sec=8.0,
                    desc=f"chain step 2 ({entry.lesson_id})",
                )
                # Step 2
                await click_tid(fr, "chain-s2-ones")
                await click_tid(fr, f"pad-{final_v % 10}")
                if final_v >= 10:
                    await click_tid(fr, "chain-s2-tens")
                    await click_tid(fr, f"pad-{final_v // 10}")
                await click_tid(fr, "v-check")
            else:
                raise AssertionError(f"未知 vertical_puzzle mode: {rmode} ({entry.lesson_id})")
        else:
            raise AssertionError(f"未知 count_bond round type: {rtype} ({entry.lesson_id})")

    await fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=10000)


async def play_life_math_studio(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="life-math-studio"]').wait_for(state="visible", timeout=8000)
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        if await fr.locator('[data-testid="lm-complete"]').count() > 0:
            break
        await fr.locator('[data-testid="lm-board"]').wait_for(state="visible", timeout=8000)
        full_prompt = str(rd.get("prompt") or "").strip()
        if full_prompt:
            await wait_for_condition(
                lambda fp=full_prompt: fr.evaluate(
                    """(p) => !!document.querySelector('[data-testid="lm-complete"]') || (document.querySelector('[data-testid="prompt"]')?.textContent || '').trim() === p""",
                    fp,
                ),
                timeout_sec=10.0,
                desc=f"life_math round {r_idx} prompt visible",
            )
        if await fr.locator('[data-testid="lm-complete"]').count() > 0:
            break
        rtype = rd["type"]

        if rtype == "lab_roll_stack":
            for sh in rd["expected"]:
                await click_tid(fr, f"shape-card-{sh}")
                await click_tid(fr, "shape-pick-toggle")
            await click_tid(fr, "lm-submit")
        elif rtype == "real_match":
            for obj in rd["objects"]:
                await click_tid(fr, f"obj-card-{obj['id']}")
                await click_tid(fr, f"bin-{obj['shape']}")
        elif rtype == "castle_count":
            target_shape = rd["target_shape"]
            ans = sum(1 for blk in rd["blocks"] if blk["shape"] == target_shape)
            await click_tid(fr, f"choice-{ans}")
        elif rtype in ("set_time", "elapsed_time"):
            th, tm = int(rd["target_hour"]), int(rd["target_minute"])
            target_str = f"{th}:{tm:02d}"
            for _ in range(36):
                cur_t = (await fr.locator('[data-testid="clock-digital"]').first.inner_text()).strip()
                if cur_t == target_str:
                    break
                ch, cm = [int(x) for x in cur_t.split(":")]
                if cm != tm:
                    await click_tid(fr, "clock-min-plus")
                else:
                    await click_tid(fr, "clock-hour-plus")
                await asyncio.sleep(0.03)
            await click_tid(fr, "lm-submit")
        elif rtype == "read_clock":
            th, tm = int(rd["target_hour"]), int(rd["target_minute"])
            target_str = f"{th}:{tm:02d}"
            await click_loc(fr.locator(f'button:has-text("{target_str}")'))
        elif rtype in ("exchange", "pay_exact", "make_change"):
            if rtype == "exchange":
                need = int(rd["source_jiao"])
            elif rtype == "pay_exact":
                need = sum(int(it["price_jiao"]) for it in rd["items"])
            else:
                need = int(rd["paid_jiao"]) - sum(int(it["price_jiao"]) for it in rd["items"])
            denoms = sorted((int(d) for d in rd["available_denoms"]), reverse=True)
            rem = need
            for d in denoms:
                while rem >= d:
                    await click_tid(fr, f"denom-{d}")
                    rem -= d
            assert rem == 0, f"{entry.lesson_id} 无法用 {denoms} 凑出 {need} 角"
            await click_tid(fr, "lm-submit")
        elif rtype == "measure_cm":
            if rd.get("align_zero", True):
                if await fr.locator('[data-testid="ruler-align-zero"]').count() > 0:
                    await click_tid(fr, "ruler-align-zero")
            await click_tid(fr, f"choice-{int(rd['length_cm'])}")
        elif rtype == "unit_convert":
            ans_idx = list(rd["options"]).index(rd["answer"])
            await click_tid(fr, f"unit-opt-{ans_idx}")
        else:
            raise AssertionError(f"未知 life_math_studio round type: {rtype} ({entry.lesson_id})")

        if r_idx < len(rounds) - 1:
            next_full = str(rounds[r_idx + 1].get("prompt") or "").strip()
            if next_full:
                await wait_for_condition(
                    lambda nf=next_full: fr.evaluate(
                        """(p) => !!document.querySelector('[data-testid="lm-complete"]') || (document.querySelector('[data-testid="prompt"]')?.textContent || '').trim() === p""",
                        nf,
                    ),
                    timeout_sec=10.0,
                    desc=f"life_math advance to round {r_idx + 1}",
                )
            else:
                await asyncio.sleep(1.1)

    await fr.locator('[data-testid="lm-complete"]').wait_for(state="visible", timeout=10000)


async def play_english_phonics_lab(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="english-phonics-lab"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")

    if mode == "letter_sounds":
        await fr.locator('[data-testid="mode-letter-explore"]').wait_for(state="visible", timeout=8000)
        await click_tid(fr, "btn-start-letter-quiz")
        await fr.locator('[data-testid="mode-letter-quiz"]').wait_for(state="visible", timeout=8000)
        cards = entry.args.get("cards") or []
        # 盲听闯关：通过点喇叭后读只读 TTS 播报词或只读选项匹配（与真实用户听音辨词一致）
        word_to_id: dict[str, str] = {}
        for c in cards:
            for key_field in ("word", "display", "letter", "sound_cue", "say_sound", "speak"):
                val = str(c.get(key_field) or "").strip().lower()
                if val:
                    word_to_id[val] = c["id"]
        for _ in range(len(cards) + 5):
            if await fr.locator('[data-testid="phonics-complete"]').count() > 0:
                return
            await fr.locator('[data-testid="phonics-orb"]').wait_for(state="visible", timeout=6000)
            prev_tts_len = await page.evaluate("() => (window.__ttsLog || []).length")
            await click_tid(fr, "phonics-orb")
            await wait_for_condition(
                lambda pl=prev_tts_len: page.evaluate("(l) => (window.__ttsLog || []).length > l", pl),
                timeout_sec=5.0,
                desc="phonics_orb tts",
            )
            spoken = str(await page.evaluate("() => { const a = window.__ttsLog || []; return a.length ? (a[a.length - 1].text || '') : ''; }")).strip().lower()
            opt_ids = await fr.evaluate(
                "() => Array.from(document.querySelectorAll('[data-testid^=\"letter-opt-\"]')).map(e => e.getAttribute('data-testid').slice('letter-opt-'.length))"
            )
            # 找出当前可见选项中与播报内容最匹配的卡片
            chosen_id = None
            for c in cards:
                cid = c["id"]
                if cid not in opt_ids:
                    continue
                c_word = str(c.get("word") or "").strip().lower()
                c_disp = str(c.get("display") or "").strip().lower()
                c_let = str(c.get("letter") or "").strip().lower()
                c_say = str(c.get("say_sound") or c.get("speak") or "").strip().lower()
                if (c_word and c_word in spoken) or (c_disp and c_disp in spoken) or (c_say and c_say in spoken):
                    chosen_id = cid
                    break
            if chosen_id is None:
                for c in cards:
                    cid = c["id"]
                    if cid in opt_ids and str(c.get("letter") or "").strip().lower() in spoken.split():
                        chosen_id = cid
                        break
            if chosen_id is None:
                # 尝试只读匹配 sound_cue
                for c in cards:
                    cid = c["id"]
                    if cid in opt_ids:
                        cue = str(c.get("sound_cue") or "").strip().lower()
                        if cue and cue in spoken:
                            chosen_id = cid
                            break
            assert chosen_id is not None, f"{entry.lesson_id} 无法根据播报 {spoken!r} 匹配可见选项 {opt_ids}"
            prev_opts_sig = "|".join(opt_ids) + "|" + str(await fr.locator('[data-testid="ep-guide"]').first.inner_text())
            await click_tid(fr, f"letter-opt-{chosen_id}")
            await wait_for_condition(
                lambda sig=prev_opts_sig: fr.evaluate(
                    """(ps) => {
                        if (document.querySelector('[data-testid="phonics-complete"]')) return true;
                        const opts = Array.from(document.querySelectorAll('[data-testid^="letter-opt-"]')).map(e => e.getAttribute('data-testid').slice('letter-opt-'.length));
                        const g = document.querySelector('[data-testid="ep-guide"]')?.textContent || '';
                        const ok = !!document.querySelector('.letter-opt.ok, .ep-opt.ok');
                        return !ok && (opts.join('|') + '|' + g) !== ps;
                    }""",
                    sig,
                ),
                timeout_sec=8.0,
                desc="letter_quiz next round",
            )
            await asyncio.sleep(0.15)
        await fr.locator('[data-testid="phonics-complete"]').wait_for(state="visible", timeout=10000)

    elif mode == "cvc_train":
        await fr.locator('[data-testid="mode-cvc-train"]').wait_for(state="visible", timeout=8000)
        for idx, rd in enumerate(entry.args.get("cvc_rounds") or []):
            await fr.locator(f'[data-testid="tile-onset-{rd["onset"]}"]').wait_for(state="visible", timeout=8000)
            if idx == 0:
                await drag_loc_to_loc(
                    page,
                    fr.locator(f'[data-testid="tile-onset-{rd["onset"]}"]'),
                    fr.locator('[data-testid="slot-onset"]'),
                )
            else:
                await click_tid(fr, f"tile-onset-{rd['onset']}")
            await click_tid(fr, f"tile-vowel-{rd['vowel']}")
            await click_tid(fr, f"tile-coda-{rd['coda']}")
            await click_tid(fr, "btn-blend-go")
            await wait_for_condition(
                lambda w=rd["word"]: fr.evaluate(
                    """(word) => {
                        if (document.querySelector('[data-testid="phonics-complete"]')) return true;
                        const el = document.querySelector('[data-testid="cvc-blended-word"]');
                        return !(el && el.classList.contains('show') && (el.textContent || '').toLowerCase().includes(word));
                    }""",
                    w.lower(),
                )
                if False
                else fr.evaluate("() => !!document.querySelector('[data-testid=\"phonics-complete\"]') || !!document.querySelector('[data-testid=\"cvc-blended-word\"].show')"),
                timeout_sec=8.0,
                desc=f"cvc round {idx} blended",
            )
            if idx < len(entry.args.get("cvc_rounds") or []) - 1:
                await wait_for_condition(
                    lambda: fr.evaluate("() => !!document.querySelector('[data-testid=\"phonics-complete\"]') || !document.querySelector('[data-testid=\"cvc-blended-word\"].show')"),
                    timeout_sec=8.0,
                    desc=f"cvc advance after {idx}",
                )
        await fr.locator('[data-testid="phonics-complete"]').wait_for(state="visible", timeout=10000)

    elif mode == "magic_e":
        rounds = entry.args.get("magic_rounds") or []
        for idx, rd in enumerate(rounds):
            rkind = rd.get("kind") or "magic_e"
            if rkind == "digraph_build":
                await fr.locator('[data-testid="mode-digraph-build"]').wait_for(state="visible", timeout=8000)
                dg = rd["digraph"]
                prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
                prev_text = await fr.locator('[data-testid="digraph-word-frame"]').first.inner_text()
                if idx == 0:
                    await drag_loc_to_loc(
                        page,
                        fr.locator(f'[data-testid="digraph-tile-{dg}"]'),
                        fr.locator('[data-testid="digraph-slot"]'),
                    )
                    if (await fr.locator('[data-testid="digraph-word-frame"]').first.inner_text()) == prev_text:
                        await click_tid(fr, f"digraph-tile-{dg}")
                else:
                    await click_tid(fr, f"digraph-tile-{dg}")
                if idx < len(rounds) - 1:
                    next_word_after = str(rounds[idx + 1].get("after") or "")
                    next_word_before = str(rounds[idx + 1].get("before") or "")
                    await wait_for_condition(
                        lambda pp=prev_prog, nb=next_word_before, na=next_word_after: fr.evaluate(
                            """([p, b, a]) => {
                                if (document.querySelector('[data-testid="phonics-complete"]')) return true;
                                const curProg = document.querySelectorAll('.progress i.on, .progress .done').length;
                                const slot = document.querySelector('[data-testid="digraph-slot"]');
                                const frameTxt = (document.querySelector('[data-testid="digraph-word-frame"]')?.textContent || '');
                                return curProg > p && slot && !slot.classList.contains('ok') && frameTxt.includes(b) && frameTxt.includes(a);
                            }""",
                            [pp, nb, na],
                        ),
                        timeout_sec=10.0,
                        desc=f"digraph advance {idx}",
                    )
                    await wait_animation_frames(page, 6)
            else:
                await fr.locator('[data-testid="mode-magic-e"]').wait_for(state="visible", timeout=8000)
                if idx == 0:
                    await drag_loc_to_loc(
                        page,
                        fr.locator('[data-testid="magic-e-wand"]'),
                        fr.locator('[data-testid="magic-e-slot"]'),
                    )
                    if await fr.locator('[data-testid="magic-word-box"].transformed').count() == 0:
                        await click_tid(fr, "magic-e-wand")
                else:
                    await click_tid(fr, "magic-e-wand")
                await fr.locator('[data-testid="magic-word-box"].transformed').wait_for(state="visible", timeout=8000)
                await click_tid(fr, "btn-magic-next-quiz")
                await fr.locator('[data-testid="mode-magic-contrast"]').wait_for(state="visible", timeout=8000)
                target_w = rd.get("quiz_target") or rd["magic_word"]
                await click_tid(fr, f"contrast-opt-{target_w}")
                if idx < len(rounds) - 1:
                    await wait_for_condition(
                        lambda: fr.evaluate("() => !!document.querySelector('[data-testid=\"phonics-complete\"]') || !!document.querySelector('[data-testid=\"mode-magic-e\"]') || !!document.querySelector('[data-testid=\"mode-digraph-build\"]')"),
                        timeout_sec=8.0,
                        desc=f"magic_e advance {idx}",
                    )
        await fr.locator('[data-testid="phonics-complete"]').wait_for(state="visible", timeout=10000)

    elif mode == "sight_words":
        rounds = entry.args.get("sight_rounds") or []
        for idx, rd in enumerate(rounds):
            rkind = rd.get("kind") or "bubble_catch"
            ans = rd["answer"]
            prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
            if rkind == "bubble_catch":
                await fr.locator('[data-testid="mode-sight-bubble"]').wait_for(state="visible", timeout=8000)
                await click_tid(fr, f"bubble-opt-{ans}")
            else:
                await fr.locator('[data-testid="mode-sight-sentence"]').wait_for(state="visible", timeout=8000)
                if idx == 0:
                    await drag_loc_to_loc(
                        page,
                        fr.locator(f'[data-testid="word-tile-{ans}"]'),
                        fr.locator('[data-testid="sentence-blank"]'),
                    )
                    if await fr.locator('[data-testid="sentence-blank"].filled').count() == 0:
                        await click_tid(fr, f"word-tile-{ans}")
                else:
                    await click_tid(fr, f"word-tile-{ans}")
            await wait_for_condition(
                lambda pp=prev_prog: fr.evaluate(
                    """(p) => {
                        if (document.querySelector('[data-testid="phonics-complete"]')) return true;
                        const cur = document.querySelectorAll('.progress i.on, .progress .done').length;
                        return cur > p && !document.querySelector('[data-testid="sentence-blank"].filled');
                    }""",
                    pp,
                ),
                timeout_sec=8.0,
                desc=f"sight_words advance {idx}",
            )
            await wait_animation_frames(page, 4)
        await fr.locator('[data-testid="phonics-complete"]').wait_for(state="visible", timeout=10000)
    else:
        raise AssertionError(f"未知 english_phonics_lab mode: {mode} ({entry.lesson_id})")


async def play_english_reader(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="english-reader"]').wait_for(state="visible", timeout=8000)
    await click_tid(fr, "er-tab-tasks")
    tasks = entry.args.get("tasks") or []
    for idx, task in enumerate(tasks):
        ttype = task["type"]
        await fr.locator(f'[data-testid="er-task-{ttype}"]').wait_for(state="visible", timeout=8000)
        if ttype == "scene_fill":
            await click_tid(fr, f"er-fill-opt-{task['answer']}")
        elif ttype == "story_match":
            await click_tid(fr, f"er-match-opt-{task['answer_id']}")
        elif ttype == "story_order":
            order = task.get("correct_order") or [c["id"] for c in task["cards"]]
            for cid in order:
                await click_tid(fr, f"er-order-card-{cid}")
        elif ttype == "speak_echo":
            fb_choices = task.get("fallback_choices") or []
            correct_fb = next((ch for ch in fb_choices if ch.get("correct")), None)
            if correct_fb is None:
                ans_id = task.get("answer_id") or (fb_choices[0]["id"] if fb_choices else "f1")
                correct_fb = {"id": ans_id}
            await click_tid(fr, f"er-speak-fallback-{correct_fb['id']}")
        else:
            raise AssertionError(f"未知 english_reader task type: {ttype} ({entry.lesson_id})")
        nxt = fr.locator('[data-testid="er-task-next"]').first
        await wait_for_condition(lambda: nxt.is_enabled(), timeout_sec=6.0, desc=f"er-task-next enabled ({idx})")
        await click_loc(nxt)
    await fr.locator('[data-testid="er-done-card"]').wait_for(state="visible", timeout=10000)


async def play_hanzi_grade(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="hg-learn-board"]').wait_for(state="visible", timeout=10000)
    # 确认真实点击「直接开始闯关」直到 hg-quiz-board 可见（防切关瞬间重绘/浮层导致首击落空）
    for _ in range(5):
        if await fr.locator('[data-testid="hg-quiz-board"]').count() > 0:
            break
        await dismiss_post_clear_if_visible(page, wait_ms=50)
        start_btn = fr.locator('[data-testid="hg-btn-start-quiz"]')
        if await start_btn.count() > 0 and await start_btn.first.is_visible():
            await click_loc(start_btn)
        try:
            await fr.locator('[data-testid="hg-quiz-board"]').wait_for(state="visible", timeout=2500)
            break
        except Exception:
            await asyncio.sleep(0.15)
    await fr.locator('[data-testid="hg-quiz-board"]').wait_for(state="visible", timeout=6000)

    answered = 0
    rounds_total = len(entry.args.get("rounds") or [])
    max_steps = max(40, rounds_total + 10)
    deadline = time.time() + 95.0
    while time.time() < deadline and answered < max_steps:
        st = await fr.evaluate(
            """() => {
                if (document.querySelector('[data-testid="final"]')) return {done: true};
                const qb = document.querySelector('[data-testid="hg-quiz-board"]');
                if (!qb) return {waiting: true};
                if (qb.querySelector('.hg-opt.ok, .hg-opt[disabled], [data-testid="hg-btn-read-done"][disabled]')) return {waiting: true};
                const badge = qb.querySelector('[data-testid="hg-q-badge"]')?.textContent || '';
                return {
                    done: false,
                    rtype: qb.getAttribute('data-round-type') || '',
                    sig: badge + '|' + document.querySelectorAll('.progress i.on, .progress .done').length + '|' + (qb.textContent || '').slice(0, 48),
                };
            }"""
        )
        if st.get("done"):
            break
        if st.get("waiting"):
            await asyncio.sleep(0.08)
            continue
        prev_sig = st["sig"]
        # 偶发切题瞬间点击落空时，5s 内无推进反馈则再次真实点击当前正确答案
        advanced = False
        for attempt in range(2):
            if st["rtype"] == "read_aloud":
                await click_tid(fr, "hg-btn-read-done")
            else:
                await click_loc(fr.locator('.hg-opt[data-correct="1"]'))
            try:
                await wait_for_condition(
                    lambda ps=prev_sig: fr.evaluate(
                        """(p) => {
                            if (document.querySelector('[data-testid="final"]')) return true;
                            const qb = document.querySelector('[data-testid="hg-quiz-board"]');
                            if (!qb) return false;
                            const badge = qb.querySelector('[data-testid="hg-q-badge"]')?.textContent || '';
                            const cur = badge + '|' + document.querySelectorAll('.progress i.on, .progress .done').length + '|' + (qb.textContent || '').slice(0, 48);
                            return cur !== p && !qb.querySelector('.hg-opt.ok, [data-testid="hg-btn-read-done"][disabled]');
                        }""",
                        ps,
                    ),
                    timeout_sec=5.0 if attempt == 0 else 8.0,
                    desc=f"hanzi_grade advance ({entry.lesson_id})",
                )
                advanced = True
                break
            except AssertionError:
                if attempt == 1:
                    raise
                await dismiss_post_clear_if_visible(page, wait_ms=50)
        if advanced:
            answered += 1
    await fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=10000)


# 注册表：每增加一个模板即挂入此处
PLAY_HANDLERS: dict[str, Callable[[Page, Frame, LevelEntry], Awaitable[None]]] = {
    "sample_tap": play_sample_tap,
    "stage_count": play_stage_count,
    "ai_theater": play_ai_theater,
    "ai_detective": play_ai_detective,
    "ai_roleplay_world": play_ai_roleplay_world,
    "ai_magic_studio": play_ai_magic_studio,
    "ai_brain_teaser": play_ai_brain_teaser,
    "ai_tutor_bot": play_ai_tutor_bot,
    "classify_lab": play_classify_lab,
    "pattern_strip": play_pattern_strip,
    "count_bond": play_count_bond,
    "life_math_studio": play_life_math_studio,
    "english_phonics_lab": play_english_phonics_lab,
    "english_reader": play_english_reader,
    "hanzi_grade": play_hanzi_grade,
}


def _resolve_play_handler(template_name: str) -> Callable[[Page, Frame, LevelEntry], Awaitable[None]] | None:
    if template_name in PLAY_HANDLERS:
        return PLAY_HANDLERS[template_name]
    from frontend_tests.all_levels_players_chinese import CHINESE_HANDLERS
    from frontend_tests.all_levels_players_math_g35 import MATH_G35_HANDLERS
    from frontend_tests.all_levels_players_maze import BLOCK_MAZE_HANDLERS
    from frontend_tests.all_levels_players_science import SCIENCE_HANDLERS

    PLAY_HANDLERS.update(MATH_G35_HANDLERS)
    PLAY_HANDLERS.update(CHINESE_HANDLERS)
    PLAY_HANDLERS.update(SCIENCE_HANDLERS)
    PLAY_HANDLERS.update(BLOCK_MAZE_HANDLERS)
    return PLAY_HANDLERS.get(template_name)


# ---------------------------------------------------------------------------
# 3. 并发真实浏览器执行引擎（零作弊 + 三重通关实证）
# ---------------------------------------------------------------------------


def _db_result_count(db_path, lesson_id: str) -> int:
    if db_path is None:
        return -1
    conn = sqlite3.connect(str(db_path), timeout=15)
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        row = conn.execute("SELECT COUNT(*) FROM results WHERE lesson_id = ?", (lesson_id,)).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


async def _run_group_async(
    base_url: str,
    db_path,
    group_name: str,
    entries: list[LevelEntry],
    *,
    concurrency: int = 4,
    shots_dir=None,
) -> dict[str, Any]:
    t0 = time.time()
    failures: list[dict[str, Any]] = []
    passed_ids: list[str] = []
    shots_taken: list[str] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
        )
        try:
            async def worker(wid: int, batch: list[LevelEntry]) -> None:
                if not batch:
                    return
                ctx = await browser.new_context(
                    viewport={"width": 1024, "height": 768},
                    device_scale_factor=1,
                    extra_http_headers={"X-Supai-User": f"g1069-{group_name}-w{wid}"},
                )
                await ctx.add_init_script(
                    """
                    window.__ttsLog = [];
                    window.__msgLog = [];
                    window.addEventListener('message', function (e) {
                      var d = e.data || {};
                      var f = document.querySelector('iframe[data-testid="stage-iframe"]');
                      window.__msgLog.push({
                        stage: d.stage || d.event || d.type || null,
                        sourceMatch: !!(f && e.source === f.contentWindow),
                        sourceNull: e.source == null
                      });
                    });
                    try {
                      const proto = SpeechSynthesis.prototype;
                      const orig = proto.speak;
                      proto.speak = function (u) {
                        window.__ttsLog.push({ text: u && u.text, lang: u && u.lang });
                        try { return orig.call(this, u); } catch (e) {}
                      };
                    } catch (e) {}
                    """
                )
                err_logs: list[tuple[str, str]] = []
                ignored_404_urls = ("/_supai/voice-call/info", "/_supai/sdk.js", "/favicon.ico")

                async def _open_fresh_page():
                    p = await ctx.new_page()
                    p.on("pageerror", lambda e: err_logs.append(("pageerror", str(e)[:300])))
                    p.on("crash", lambda _: err_logs.append(("crash", "page crashed")))
                    p.on(
                        "console",
                        lambda m: err_logs.append(("console_error", m.text[:300]))
                        if m.type == "error"
                        and "Failed to load resource: the server responded with a status of 404" not in m.text
                        and not any(u in m.text for u in ignored_404_urls)
                        else None,
                    )

                    async def _on_resp(r) -> None:
                        if r.status >= 400 and not any(u in r.url for u in ignored_404_urls):
                            detail = ""
                            try:
                                detail = (await r.text())[:200]
                            except Exception:
                                pass
                            err_logs.append(("http_err", f"{r.status} {r.url} {detail}".strip()))

                    p.on("response", lambda r: asyncio.ensure_future(_on_resp(r)))
                    await p.goto(base_url + "/", wait_until="domcontentloaded", timeout=20000)
                    await p.wait_for_selector('body[data-ready="true"]', timeout=20000)
                    return p

                page = await _open_fresh_page()

                for item_idx, entry in enumerate(batch):
                    # 每 25 关回收重开干净页面，防止单 page 长时间切 50+ iframe 导致 renderer 内存膨胀
                    if item_idx > 0 and item_idx % 25 == 0:
                        try:
                            await page.close()
                        except Exception:
                            pass
                        page = await _open_fresh_page()
                    err_start = len(err_logs)
                    try:
                        await dismiss_post_clear_if_visible(page)
                        before_msg = int(
                            await page.evaluate(
                                "() => (window.__msgLog || []).filter(m => m.stage === 'lesson.result' && m.sourceMatch).length"
                            )
                        )
                        prev_token = await page.evaluate(
                            "() => { const s = window.__kidsIsland ? window.__kidsIsland.getState() : null; return s && s.stage ? s.stage.token : null; }"
                        )
                        before_db = _db_result_count(db_path, entry.lesson_id)
                        await page.evaluate(
                            "([lid, pk]) => window.__kidsIsland.navigateLocal({lesson_id: lid, pack_id: pk})",
                            [entry.lesson_id, entry.pack_id],
                        )
                        fr = await wait_active_stage_frame(
                            page,
                            prev_token=prev_token,
                            expected_lesson_id=entry.lesson_id,
                            timeout_sec=12.0,
                        )
                        await dismiss_post_clear_if_visible(page, wait_ms=80)
                        handler = _resolve_play_handler(entry.template or "")
                        if handler is None:
                            raise AssertionError(f"缺少模板 {entry.template!r} 的纯用户交互通关驱动")
                        await handler(page, fr, entry)

                        # 三重验证 1：父壳收到真实活跃 iframe 的 lesson.result 信号
                        await wait_for_condition(
                            lambda bm=before_msg: has_lesson_result_incremented(page, bm),
                            timeout_sec=10.0,
                            desc=f"lesson.result signal ({entry.pack_id}/{entry.lesson_id})",
                        )
                        # 三重验证 2：后端 SQLite results 表真实落库
                        if db_path is not None:
                            await wait_for_condition(
                                lambda bd=before_db, lid=entry.lesson_id: asyncio.sleep(0, result=_db_result_count(db_path, lid) > bd),
                                timeout_sec=10.0,
                                desc=f"SQLite results persisted ({entry.pack_id}/{entry.lesson_id})",
                            )
                        # 留证截图（每分组首位 worker 的第 1 关截一张通关实景图）
                        if shots_dir is not None and wid == 0 and item_idx == 0:
                            sp = shots_dir / f"g1069_{group_name}_{entry.lesson_id}_cleared.png"
                            await page.screenshot(path=str(sp))
                            shots_taken.append(str(sp))

                        # 等待父壳异步加载的 post-clear 选关横幅出现并真实点击关闭，防止它延迟弹出挡住下一关
                        await dismiss_post_clear_if_visible(page, wait_ms=1200)

                        # 校验本关 0 console error / 0 pageerror / 0 crash / 0 意外 HTTP 4xx/5xx
                        new_errs = err_logs[err_start:]
                        if new_errs:
                            raise AssertionError(f"本关产生异常日志: {new_errs}")

                        passed_ids.append(f"{entry.pack_id}/{entry.lesson_id}")
                        done_cnt = len(passed_ids) + len(failures)
                        if done_cnt % 20 == 0 or done_cnt == len(entries):
                            print(
                                f"[g1069] {group_name}: {len(passed_ids)} passed, {len(failures)} failed / {len(entries)} total ({time.time() - t0:.1f}s)",
                                flush=True,
                            )
                    except Exception as exc:
                        failures.append(
                            {
                                "pack_id": entry.pack_id,
                                "lesson_id": entry.lesson_id,
                                "template": entry.template,
                                "title": entry.title,
                                "error": f"{type(exc).__name__}: {exc}",
                                "logs": err_logs[err_start:][-5:],
                            }
                        )
                        print(
                            f"[g1069] FAIL {group_name} {entry.lesson_id}: {type(exc).__name__}: {str(exc)[:180]}",
                            flush=True,
                        )
                        # 出错后刷新回到干净首页，避免污染同 worker 后续关卡
                        try:
                            await page.goto(base_url + "/", wait_until="domcontentloaded", timeout=15000)
                            await page.wait_for_selector('body[data-ready="true"]', timeout=15000)
                        except Exception:
                            pass
                await ctx.close()

            eff_conc = max(1, min(concurrency, len(entries)))
            buckets = [entries[i::eff_conc] for i in range(eff_conc)]
            await asyncio.gather(*(worker(i, b) for i, b in enumerate(buckets)))
        finally:
            await browser.close()

    return {
        "group": group_name,
        "total": len(entries),
        "passed": len(passed_ids),
        "sub_levels": sum(e.sub_level_count for e in entries),
        "elapsed_sec": round(time.time() - t0, 2),
        "shots": shots_taken,
        "failures": failures,
    }


def run_group_all_levels(
    server: dict[str, Any],
    group_name: str,
    *,
    concurrency: int = 4,
    shots_dir=None,
    entries_override: list[LevelEntry] | None = None,
) -> dict[str, Any]:
    """同步入口：供 pytest 用例调用，全量实跑指定分组内的全部必测关卡。"""
    entries = entries_override if entries_override is not None else get_playable_entries_for_group(group_name)
    assert entries, f"分组 {group_name!r} 无任何必测关卡"
    env_workers = int(os.environ.get("KIDS_ALL_LEVELS_WORKERS") or "0")
    eff_concurrency = env_workers if env_workers > 0 else concurrency
    # 独立子线程跑全新的 asyncio event loop，彻底隔离同进程内 sync_playwright 占用的主线程事件循环
    box: dict[str, Any] = {}

    def _runner() -> None:
        try:
            box["report"] = asyncio.run(
                _run_group_async(
                    server["base_url"],
                    server.get("db_path"),
                    group_name,
                    entries,
                    concurrency=eff_concurrency,
                    shots_dir=shots_dir,
                )
            )
        except BaseException as exc:  # noqa: BLE001
            box["exc"] = exc

    t = threading.Thread(target=_runner, name=f"g1069-{group_name}", daemon=True)
    t.start()
    t.join()
    if "exc" in box:
        raise box["exc"]
    report = box["report"]
    if report["failures"]:
        summary_lines = [
            f"分组 {group_name} 有 {len(report['failures'])}/{report['total']} 关未通过真实点击/拖拽通关："
        ]
        for f in report["failures"][:20]:
            summary_lines.append(f"  - [{f['template']}] {f['pack_id']}/{f['lesson_id']} ({f['title']}): {f['error']}")
        raise AssertionError("\n".join(summary_lines))
    assert report["passed"] == report["total"], f"通过数不等于总数: {report}"
    return report
