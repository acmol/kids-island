"""目标 #1069：中高年级数学与几何统计 4 大模板纯用户点击/拖拽通关驱动。

覆盖分组 `math_g35`（共 107 课）：
- `math_lab_g35` (27 课)
- `word_problem_atelier` (24 课)
- `geometry_sandbox` (28 课)
- `data_chart_lab` (28 课)

所有操作 100% 为真实点击与真实指针滑块拖动，严禁修改 DOM/JS 状态。
"""
from __future__ import annotations

import asyncio
import math
from typing import Any

from playwright.async_api import Frame, Page

from frontend_tests.all_levels_catalog import LevelEntry
from frontend_tests.all_levels_player import (
    click_loc,
    click_tid,
    drag_range_slider_to_value,
    wait_for_condition,
)


async def _wait_choices_unlocked(fr: Frame, choices_sel: str, *, timeout_sec: float = 8.0) -> None:
    await wait_for_condition(
        lambda: fr.evaluate(
            "(sel) => Array.from(document.querySelectorAll(sel + ' button')).some(b => !b.disabled)",
            choices_sel,
        ),
        timeout_sec=timeout_sec,
        desc=f"choices unlocked ({choices_sel})",
    )


async def _click_choice_by_value_or_text(fr: Frame, choices_sel: str, answer: Any) -> None:
    ans_str = str(answer)
    # 1) 优先匹配 data-value 或精确 data-testid
    by_val = fr.locator(f'{choices_sel} button[data-value="{ans_str}"]')
    if await by_val.count() > 0:
        await click_loc(by_val)
        return
    # 2) 按可见文字精确匹配（先找完全相等，再找包含）
    idx = await fr.evaluate(
        """([sel, ans]) => {
            const btns = Array.from(document.querySelectorAll(sel + ' button'));
            let hit = btns.findIndex(b => (b.textContent || '').trim() === ans);
            if (hit < 0) hit = btns.findIndex(b => (b.dataset.value || '') === ans);
            if (hit < 0) hit = btns.findIndex(b => (b.textContent || '').trim().startsWith(ans + ' ') || (b.textContent || '').trim() === ans + '°');
            if (hit < 0) hit = btns.findIndex(b => (b.textContent || '').includes(ans));
            return hit;
        }""",
        [choices_sel, ans_str],
    )
    assert idx >= 0, f"在 {choices_sel} 中未找到答案 {ans_str!r}"
    await click_loc(fr.locator(f"{choices_sel} button").nth(idx))


# ---------------------------------------------------------------------------
# 1. geometry_sandbox (28 课)
# ---------------------------------------------------------------------------


async def play_geometry_sandbox(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="geo-board"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        prompt_head = str(rd.get("prompt") or "")[:12]
        if prompt_head:
            await wait_for_condition(
                lambda ph=prompt_head: fr.evaluate(
                    "(h) => (document.querySelector('[data-testid=\"geo-prompt\"]')?.textContent || '').includes(h)",
                    ph,
                ),
                timeout_sec=10.0,
                desc=f"geo round {r_idx}",
            )
        sub = rd.get("subtype") or ""

        if mode == "protractor_angle":
            if sub == "triangle_sum":
                await click_tid(fr, "geo-tear-btn")
            elif sub == "draw_angle":
                await drag_range_slider_to_value(
                    page,
                    fr,
                    "geo-draw-slider",
                    float(rd["target_deg"]),
                    minus_tid="geo-draw-minus",
                    plus_tid="geo-draw-plus",
                    tolerance=float(rd.get("tolerance_deg") or 2),
                )
                await click_tid(fr, "geo-lock-angle-btn")
            else:
                await click_tid(fr, "geo-align-btn")
        elif mode == "area_cut_fill":
            if sub == "perimeter_shift":
                await click_tid(fr, "geo-shift-btn")
            elif sub == "parallelogram_cut":
                await click_tid(fr, "geo-cut-btn")
                await click_tid(fr, "geo-slide-btn")
            elif sub in ("triangle_double", "trapezoid_double"):
                await click_tid(fr, "geo-clone-btn")
                await click_tid(fr, "geo-rotate-btn")
            elif sub == "composite_split":
                await click_tid(fr, "geo-split-btn")
            else:
                raise AssertionError(f"未知 area_cut_fill subtype: {sub}")
        elif mode == "net_3d_folder":
            if sub == "three_views":
                await click_tid(fr, f"geo-view-{rd['view']}")
            else:
                await click_tid(fr, "geo-fold-btn")
        elif mode == "volume_water_lab":
            if sub == "water_displacement":
                await click_tid(fr, "geo-drop-btn")
            elif sub == "cuboid_volume":
                await click_tid(fr, "geo-fill-cubes-btn")
            elif sub == "unit_convert":
                await click_tid(fr, "geo-pour-btn")
            else:
                raise AssertionError(f"未知 volume_water_lab subtype: {sub}")
        else:
            raise AssertionError(f"未知 geometry_sandbox mode: {mode}")

        await _wait_choices_unlocked(fr, '[data-testid="geo-choices"]')
        await _click_choice_by_value_or_text(fr, '[data-testid="geo-choices"]', rd["answer"])
        nxt = fr.locator('[data-testid="geo-next-btn"]').first
        await nxt.wait_for(state="visible", timeout=6000)
        await click_loc(nxt)


# ---------------------------------------------------------------------------
# 2. data_chart_lab (28 课)
# ---------------------------------------------------------------------------


async def play_data_chart_lab(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="dcl-board"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        prompt_head = str(rd.get("prompt") or "")[:12]
        if prompt_head:
            await wait_for_condition(
                lambda ph=prompt_head: fr.evaluate(
                    "(h) => (document.querySelector('[data-testid=\"dcl-prompt\"]')?.textContent || '').includes(h)",
                    ph,
                ),
                timeout_sec=10.0,
                desc=f"dcl round {r_idx}",
            )
        sub = rd.get("subtype") or ""

        if mode == "chart_average":
            if sub == "tally_bar":
                await click_tid(fr, "dcl-tally-fill-btn")
            elif sub == "average_level":
                await click_tid(fr, "dcl-level-auto-btn")
            elif sub == "grouped_bar":
                if await fr.locator('[data-testid="dcl-gbar-diff-btn"]').count() > 0:
                    await click_tid(fr, "dcl-gbar-diff-btn")
                if not await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"dcl-choices\"] button')).some(b => !b.disabled)"):
                    if await fr.locator('[data-testid="dcl-gbar-sum-btn"]').count() > 0:
                        await click_tid(fr, "dcl-gbar-sum-btn")
            elif sub == "line_trend":
                await click_tid(fr, "dcl-line-trace-btn")
            else:
                raise AssertionError(f"未知 chart_average subtype: {sub}")
        elif mode == "prob_spinner":
            if sub == "certainty_bag":
                if await fr.locator('[data-testid="dcl-bag-preset-btn"]').count() > 0:
                    await click_tid(fr, "dcl-bag-preset-btn")
                await click_tid(fr, "dcl-sim-20-btn")
            elif sub == "spinner_paint":
                await click_tid(fr, "dcl-paint-target-btn")
                await click_tid(fr, "dcl-sim-20-btn")
            elif sub == "fair_game":
                await click_tid(fr, "dcl-sim-20-btn")
            else:
                raise AssertionError(f"未知 prob_spinner subtype: {sub}")
        elif mode == "venn_combo":
            if sub == "venn_place":
                await click_tid(fr, "dcl-venn-auto-btn")
            elif sub == "venn_formula":
                await click_tid(fr, "dcl-venn-merge-btn")
            elif sub == "combo_tree":
                await click_tid(fr, "dcl-tree-expand-btn")
            else:
                raise AssertionError(f"未知 venn_combo subtype: {sub}")
        elif mode == "balance_game":
            if sub == "find_fake_coin":
                for _ in range(6):
                    if await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"dcl-choices\"] button')).some(b => !b.disabled)"):
                        break
                    await click_tid(fr, "dcl-split-opt-btn")
                    await click_tid(fr, "dcl-weigh-btn")
                    await asyncio.sleep(0.1)
            elif sub == "pigeonhole":
                await click_tid(fr, "dcl-pigeon-even-btn")
                await click_tid(fr, "dcl-pigeon-extra-btn")
            elif sub == "nim_take":
                await click_tid(fr, "dcl-nim-group-btn")
            else:
                raise AssertionError(f"未知 balance_game subtype: {sub}")
        else:
            raise AssertionError(f"未知 data_chart_lab mode: {mode}")

        await _wait_choices_unlocked(fr, '[data-testid="dcl-choices"]')
        await _click_choice_by_value_or_text(fr, '[data-testid="dcl-choices"]', rd["answer"])
        nxt = fr.locator('[data-testid="dcl-next-btn"]').first
        await nxt.wait_for(state="visible", timeout=6000)
        await click_loc(nxt)


# ---------------------------------------------------------------------------
# 3. math_lab_g35 (27 课)
# ---------------------------------------------------------------------------


async def _mlg_select_eq_k(fr: Frame, k: int) -> None:
    btn = fr.locator(f'[data-testid="mlg-eq-num-{k}"]')
    if await btn.count() > 0:
        await click_loc(btn)
        return
    # 用 +/- 微调按钮把操作数调到 k
    for _ in range(30):
        cur = await fr.evaluate(
            """() => {
                const on = document.querySelector('[data-testid="mlg-eq-num-bar"] .on, [data-testid="mlg-eq-val"]');
                if (!on) return null;
                const m = (on.textContent || '').match(/-?\\d+/);
                return m ? Number(m[0]) : null;
            }"""
        )
        if cur == k:
            return
        if cur is None or cur < k:
            await click_tid(fr, "mlg-eq-val-inc")
        else:
            await click_tid(fr, "mlg-eq-val-dec")


async def play_math_lab_g35(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="math-lab-g35"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        prompt_head = str(rd.get("prompt") or "")[:12]
        if prompt_head:
            await wait_for_condition(
                lambda ph=prompt_head: fr.evaluate(
                    "(h) => (document.querySelector('[data-testid=\"prompt\"]')?.textContent || '').includes(h)",
                    ph,
                ),
                timeout_sec=10.0,
                desc=f"mlg round {r_idx}",
            )
        sub = rd.get("subtype") or ""

        if mode == "fraction_lab":
            if sub == "build":
                t_den = int(rd["target_den"])
                t_num = int(rd["target_num"])
                # 调整分母
                for _ in range(16):
                    cur_den = await fr.locator('[data-testid^="mlg-frac-slice-"]').count()
                    if cur_den == t_den:
                        break
                    if cur_den < t_den:
                        await click_tid(fr, "mlg-frac-den-inc")
                    else:
                        await click_tid(fr, "mlg-frac-den-dec")
                    await asyncio.sleep(0.03)
                # 涂出分子份数
                for i in range(t_num):
                    if await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"mlg-choices\"] button')).some(b => !b.disabled)"):
                        break
                    await click_tid(fr, f"mlg-frac-slice-{i}")
                    await asyncio.sleep(0.03)
            elif sub == "simplify":
                g = math.gcd(int(rd["num_a"]), int(rd["den_a"]))
                if await fr.locator(f'[data-testid="mlg-frac-div-{g}"]').count() > 0:
                    await click_tid(fr, f"mlg-frac-div-{g}")
                else:
                    # 反复点所有可用约分按钮
                    for _ in range(6):
                        if await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"mlg-choices\"] button')).some(b => !b.disabled)"):
                            break
                        btns = fr.locator('[data-testid^="mlg-frac-div-"]:not([disabled])')
                        if await btns.count() == 0:
                            break
                        await click_loc(btns.first)
                        await asyncio.sleep(0.05)
            elif sub == "compare":
                cb = fr.locator('[data-testid="mlg-frac-common-btn"]')
                if await cb.count() > 0 and await cb.first.is_enabled():
                    await click_loc(cb)
                ab = fr.locator('[data-testid="mlg-frac-align-btn"]')
                if await ab.count() > 0 and await ab.first.is_enabled():
                    await click_loc(ab)
            elif sub == "add_sub":
                cb = fr.locator('[data-testid="mlg-frac-common-btn"]')
                if await cb.count() > 0 and await cb.first.is_enabled():
                    await click_loc(cb)
                comb = fr.locator('[data-testid="mlg-frac-combine-btn"]')
                if await comb.count() > 0 and await comb.first.is_enabled():
                    await click_loc(comb)
            else:
                raise AssertionError(f"未知 fraction_lab subtype: {sub}")

        elif mode == "decimal_rail":
            if sub == "shift":
                steps = int(rd["shift_steps"])
                tid = "mlg-dec-right" if steps > 0 else "mlg-dec-left"
                for _ in range(abs(steps)):
                    await click_tid(fr, tid)
                    await asyncio.sleep(0.04)
            elif sub == "add_sub":
                await click_tid(fr, "mlg-dec-align")
                await click_tid(fr, "mlg-dec-calc")
            elif sub == "mul_div":
                await click_tid(fr, "mlg-dec-scale-up")
                sb = fr.locator('[data-testid="mlg-dec-scale-back"]')
                if await sb.count() > 0:
                    await wait_for_condition(lambda: sb.first.is_enabled(), timeout_sec=4.0, desc="mlg-dec-scale-back enabled")
                    await click_loc(sb)
            else:
                raise AssertionError(f"未知 decimal_rail subtype: {sub}")

        elif mode == "area_distributive":
            if sub == "split_add":
                await click_tid(fr, "mlg-area-split")
                await click_tid(fr, "mlg-area-calc-left")
                await click_tid(fr, "mlg-area-calc-right")
            elif sub == "merge_factor":
                await click_tid(fr, "mlg-area-merge")
                if await fr.locator('[data-testid="mlg-area-calc"]').count() > 0:
                    await click_tid(fr, "mlg-area-calc")
            elif sub == "associative":
                await click_tid(fr, "mlg-area-pair")
                if await fr.locator('[data-testid="mlg-area-calc"]').count() > 0:
                    await click_tid(fr, "mlg-area-calc")
            else:
                raise AssertionError(f"未知 area_distributive subtype: {sub}")

        elif mode == "prime_sieve":
            if sub == "gcd_grid":
                await click_tid(fr, "mlg-gcd-mark-a")
                await click_tid(fr, "mlg-gcd-mark-b")
            elif sub == "lcm_grid":
                await click_tid(fr, "mlg-lcm-mark-a")
                await click_tid(fr, "mlg-lcm-mark-b")
            else:
                for _ in range(25):
                    if await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"mlg-choices\"] button')).some(b => !b.disabled)"):
                        break
                    nxt_btn = fr.locator('[data-testid="mlg-sieve-next"]')
                    if await nxt_btn.count() > 0 and await nxt_btn.first.is_enabled():
                        await click_loc(nxt_btn)
                        await asyncio.sleep(0.05)
                    else:
                        break

        elif mode == "equation_balance":
            lx, lc, rx, rc = int(rd["lx"]), int(rd["lc"]), int(rd["rx"]), int(rd["rc"])
            if rx > 0:
                await _mlg_select_eq_k(fr, rx)
                await click_tid(fr, "mlg-eq-op-sub_x")
                lx -= rx
                rx = 0
            if lc > 0:
                await _mlg_select_eq_k(fr, lc)
                await click_tid(fr, "mlg-eq-op-sub_const")
                rc -= lc
                lc = 0
            elif lc < 0:
                await _mlg_select_eq_k(fr, abs(lc))
                await click_tid(fr, "mlg-eq-op-add_const")
                rc += abs(lc)
                lc = 0
            if lx > 1:
                await _mlg_select_eq_k(fr, lx)
                await click_tid(fr, "mlg-eq-op-div_both")
        else:
            raise AssertionError(f"未知 math_lab_g35 mode: {mode}")

        await _wait_choices_unlocked(fr, '[data-testid="mlg-choices"]')
        ans_str = str(rd["answer"])
        choice_loc = fr.locator(f'[data-testid="mlg-choice-{ans_str}"]')
        if await choice_loc.count() > 0:
            await click_loc(choice_loc)
        else:
            await _click_choice_by_value_or_text(fr, '[data-testid="mlg-choices"]', ans_str)
        await asyncio.sleep(0.15)


# ---------------------------------------------------------------------------
# 4. word_problem_atelier (24 课)
# ---------------------------------------------------------------------------


async def play_word_problem_atelier(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="word-problem-atelier"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        prompt_head = str(rd.get("prompt") or "")[:12]
        if prompt_head:
            await wait_for_condition(
                lambda ph=prompt_head: fr.evaluate(
                    "(h) => (document.querySelector('[data-testid=\"prompt\"]')?.textContent || '').includes(h)",
                    ph,
                ),
                timeout_sec=10.0,
                desc=f"wpa round {r_idx}",
            )
        sub = rd.get("subtype") or ""

        if mode == "queue_line":
            if sub == "total_by_front_back":
                f_need = int(rd["front"])
                b_need = int(rd["back"])
                for _ in range(f_need):
                    await click_tid(fr, "wpa-q-front-inc")
                for _ in range(b_need):
                    await click_tid(fr, "wpa-q-back-inc")
            elif sub in ("overlap_both_ends", "total_by_ranks"):
                # 点击主角所在槽位（from_front），再点扫描
                pos = int(rd["from_front"])
                await click_tid(fr, f"wpa-q-slot-{pos}")
                await click_tid(fr, "wpa-q-scan")
            elif sub == "between_two":
                p1, p2 = int(rd["pos_a"]), int(rd["pos_b"])
                await click_tid(fr, f"wpa-q-slot-{p1}")
                await click_tid(fr, f"wpa-q-slot-{p2}")
                if await fr.locator('[data-testid="wpa-q-scan"]').count() > 0:
                    sc = fr.locator('[data-testid="wpa-q-scan"]').first
                    if await sc.is_enabled():
                        await click_loc(sc)
            else:
                raise AssertionError(f"未知 queue_line subtype: {sub}")

        elif mode == "balance_sub":
            if sub == "direct_scale":
                left_c = int(rd.get("left_count", 1))
                right_c = int(rd.get("right_count", 1))
                expected = (int(rd["query_count"]) * right_c) // left_c
                groups = expected // right_c
                rem = expected % right_c
                for _ in range(groups):
                    await click_tid(fr, "wpa-bal-add-group")
                for _ in range(rem):
                    await click_tid(fr, "wpa-bal-add")
            elif sub == "chain_scale":
                await click_tid(fr, "wpa-bal-step1")
                b_total = int(rd.get("query_a", 1)) * int(rd["a_to_b"])
                for _ in range(b_total):
                    if await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"wpa-choices\"] button')).some(b => !b.disabled)"):
                        break
                    await click_tid(fr, "wpa-bal-add-group")
            elif sub == "sum_diff_scale":
                await click_tid(fr, "wpa-bal-transform")
                # 部分关卡还需继续加减直到天平平衡（若有 wpa-bal-add）
                for _ in range(15):
                    if await fr.evaluate("() => Array.from(document.querySelectorAll('[data-testid=\"wpa-choices\"] button')).some(b => !b.disabled)"):
                        break
                    ab = fr.locator('[data-testid="wpa-bal-add"]')
                    if await ab.count() > 0 and await ab.first.is_enabled():
                        await click_loc(ab)
                        await asyncio.sleep(0.04)
                    else:
                        break
            else:
                raise AssertionError(f"未知 balance_sub subtype: {sub}")

        elif mode == "bar_model":
            if sub == "sum_diff":
                await click_tid(fr, "wpa-bar-cut")
                await click_tid(fr, "wpa-bar-split")
            else:
                mult = int(rd["mult"])
                for _ in range(mult - 1):
                    sl = fr.locator('[data-testid="wpa-bar-slice"]')
                    if await sl.count() > 0 and await sl.first.is_enabled():
                        await click_loc(sl)
                ex = fr.locator('[data-testid="wpa-bar-extra"]')
                if await ex.count() > 0 and await ex.first.is_enabled():
                    await click_loc(ex)
                await click_tid(fr, "wpa-bar-unit")

        elif mode == "chicken_rabbit":
            await click_tid(fr, "wpa-cr-whistle")
            heads = int(rd["heads"])
            legs = int(rd["legs"])
            s_legs = int(rd.get("small_legs", 2))
            b_legs = int(rd.get("big_legs", 4))
            big_need = (legs - heads * s_legs) // (b_legs - s_legs)
            for _ in range(big_need):
                await click_tid(fr, "wpa-cr-more-big")

        elif mode == "motion_timeline":
            await click_tid(fr, "wpa-mt-play")

        elif mode == "tree_interval":
            await click_tid(fr, f"wpa-tree-rule-{sub}")
            await click_tid(fr, "wpa-tree-auto")
        else:
            raise AssertionError(f"未知 word_problem_atelier mode: {mode}")

        await _wait_choices_unlocked(fr, '[data-testid="wpa-choices"]', timeout_sec=10.0)
        ans_str = str(rd["answer"])
        choice_loc = fr.locator(f'[data-testid="wpa-choice-{ans_str}"]')
        if await choice_loc.count() > 0:
            await click_loc(choice_loc)
        else:
            await _click_choice_by_value_or_text(fr, '[data-testid="wpa-choices"]', ans_str)
        await asyncio.sleep(0.15)


MATH_G35_HANDLERS = {
    "geometry_sandbox": play_geometry_sandbox,
    "data_chart_lab": play_data_chart_lab,
    "math_lab_g35": play_math_lab_g35,
    "word_problem_atelier": play_word_problem_atelier,
}
