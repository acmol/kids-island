"""目标 #1069：科学实验（science_lab）全量 66 课纯用户点击/拖拽通关驱动。

覆盖分组 `science_ai` 中的全部 66 节 `science_lab` 课：
- 15 节经典启蒙互动实验（rain_cycle / float_sink / color_mix / brush_teeth / tidy_room / day_night /
  traffic_safety / rainbow_prism / breath_windmill / ant_trail / seesaw_share / butterfly_life /
  dino_dig / digestion_slide / rocket_eco）；
- 51 节小学 8 大实验台多回合探究课（thermal_states / circuit_bench / optics_sound / lever_mechanics /
  plant_eco_lab / body_lifecycle_lab / astro_earth_lab / eng_iter_lab，共 23 个子实验类型）。

严格遵守零作弊红线：所有滑块均使用真实鼠标指针沿滑轨拖动 + +/- 按钮微调（严禁 el.value 赋值）。
"""
from __future__ import annotations

import asyncio
from typing import Any

from playwright.async_api import Frame, Page

from frontend_tests.all_levels_catalog import LevelEntry
from frontend_tests.all_levels_player import (
    click_loc,
    click_tid,
    drag_range_slider_to_value,
    wait_animation_frames,
    wait_for_condition,
)


async def _wait_phys_unlocked(fr: Frame, *, timeout_sec: float = 10.0) -> None:
    await wait_for_condition(
        lambda: fr.evaluate(
            "() => Array.from(document.querySelectorAll('.phys-choice')).some(b => !b.disabled)"
        ),
        timeout_sec=timeout_sec,
        desc="science_lab phys-choices unlocked",
    )


async def _click_phys_choice(fr: Frame, answer: str) -> None:
    idx = await fr.evaluate(
        """(ans) => {
            const btns = Array.from(document.querySelectorAll('.phys-choice'));
            let hit = btns.findIndex(b => (b.dataset.value || '') === ans);
            if (hit < 0) hit = btns.findIndex(b => (b.textContent || '').trim() === ans);
            if (hit < 0) hit = btns.findIndex(b => (b.textContent || '').includes(ans));
            return hit;
        }""",
        str(answer),
    )
    assert idx >= 0, f"未在 .phys-choice 中找到答案 {answer!r}"
    await click_loc(fr.locator(".phys-choice").nth(idx))


async def _play_legacy_simple_lab(page: Page, fr: Frame, entry: LevelEntry) -> None:
    lab = str(entry.args.get("lab") or "")
    if lab == "rain_cycle":
        for tid in ("lab-act-1", "lab-act-2", "lab-act-3"):
            await click_tid(fr, tid)
            await wait_animation_frames(page, 6)
    elif lab == "float_sink":
        # 逐个把托盘中所有物体点入水池，再把橡皮泥捏成空心小船丢入水池
        cards = fr.locator('[data-testid^="tray-"]')
        await cards.first.wait_for(state="visible", timeout=8000)
        cnt = await cards.count()
        for i in range(cnt):
            if await fr.locator('[data-testid="lab-complete"]').count() > 0:
                break
            await click_loc(cards.nth(i))
            await asyncio.sleep(0.15)
        if await fr.locator('[data-testid="lab-complete"]').count() == 0:
            if await fr.locator('[data-testid="clay-shape"]').count() > 0:
                await click_tid(fr, "clay-shape")
                await wait_animation_frames(page, 4)
                await click_tid(fr, "clay-drop")
    elif lab == "color_mix":
        # 三原色两两混合（红+黄、红+蓝、黄+蓝）
        for a, b in (("red", "yellow"), ("red", "blue"), ("yellow", "blue")):
            if await fr.locator('[data-testid="lab-complete"]').count() > 0:
                break
            await click_tid(fr, f"mix-{a}")
            await asyncio.sleep(0.08)
            await click_tid(fr, f"mix-{b}")
            await asyncio.sleep(0.25)
    else:
        # 通用分步启蒙实验（lab-step-0, lab-step-1, ... 或 lab-act-1..N）
        for step_idx in range(12):
            if await fr.locator('[data-testid="lab-complete"]').count() > 0:
                break
            s_btn = fr.locator(f'[data-testid="lab-step-{step_idx}"]')
            a_btn = fr.locator(f'[data-testid="lab-act-{step_idx + 1}"]')
            if await s_btn.count() > 0:
                await wait_for_condition(lambda l=s_btn.first: l.is_enabled(), timeout_sec=6.0, desc=f"lab-step-{step_idx}")
                await click_loc(s_btn)
                await asyncio.sleep(0.25)
            elif await a_btn.count() > 0:
                await wait_for_condition(lambda l=a_btn.first: l.is_enabled(), timeout_sec=6.0, desc=f"lab-act-{step_idx + 1}")
                await click_loc(a_btn)
                await asyncio.sleep(0.25)
            else:
                break
    await fr.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=10000)


async def _run_phys_round(page: Page, fr: Frame, rd: dict[str, Any]) -> None:
    sub = str(rd.get("subtype") or "")

    # 1. 热与物态（thermal_states）
    if sub == "water_phase":
        tmin = float(rd.get("target_temp_min", 0))
        tmax = float(rd.get("target_temp_max", tmin))
        target = round(((tmin + tmax) / 2.0) / 5.0) * 5.0
        await drag_range_slider_to_value(page, fr, "thermal-temp-slider", target, tolerance=max(2.0, (tmax - tmin) / 2.0))
    elif sub == "heat_conduction":
        await click_tid(fr, "heat-start-btn")
    elif sub == "dissolve_separate":
        task = rd.get("task") or "speed_control"
        if task == "separate_steps" or await fr.locator('[data-testid="sep-dissolve"]').count() > 0:
            for tid in ("sep-dissolve", "sep-filter", "sep-evaporate"):
                await click_tid(fr, tid)
                await wait_animation_frames(page, 4)
        else:
            temp = rd.get("target_water_temp") or "hot"
            await click_tid(fr, "dis-hot" if temp == "hot" else "dis-cold")
            stir = bool(rd.get("target_stirring", True))
            await click_tid(fr, "dis-stir" if stir else "dis-still")
            await click_tid(fr, "dis-run")
    elif sub == "air_convection":
        await click_tid(fr, "conv-heat-btn")
        await click_tid(fr, "conv-ice-btn")

    # 2. 电路实验台（circuit_bench）
    elif sub == "series_parallel":
        cfg = rd.get("target_config") or {}
        init = rd.get("init_config") or {}
        topo = cfg.get("topology")
        if topo and await fr.locator(f'[data-testid="circ-topo-{topo}"]').count() > 0:
            await click_tid(fr, f"circ-topo-{topo}")
        # 电池节数
        cur_bat = int(init.get("batteries", 1))
        tgt_bat = int(cfg.get("batteries", cur_bat))
        if cur_bat != tgt_bat and await fr.locator('[data-testid="circ-bat-btn"]').count() > 0:
            for _ in range(3):
                txt = await fr.locator('[data-testid="circ-bat-btn"]').first.inner_text()
                if f"{tgt_bat}节" in txt:
                    break
                await click_tid(fr, "circ-bat-btn")
        # 开关（通过只读按钮文字判断当前是闭合还是断开）
        for sw_key, tid in (
            ("main_switch", "circ-main-sw"),
            ("branch1_switch", "circ-sw1"),
            ("branch2_switch", "circ-sw2"),
            ("short_wire", "circ-short-wire"),
        ):
            if sw_key in cfg and await fr.locator(f'[data-testid="{tid}"]').count() > 0:
                want_on = bool(cfg[sw_key])
                txt = await fr.locator(f'[data-testid="{tid}"]').first.inner_text()
                is_on = ("闭合" in txt) or ("已直连" in txt) or ("短接中" in txt)
                if want_on != is_on:
                    await click_tid(fr, tid)
    elif sub == "conductor_test":
        sw = fr.locator('[data-testid="cond-main-sw"]')
        if await sw.count() > 0:
            txt = await sw.first.inner_text()
            if "断开" in txt:
                await click_tid(fr, "cond-main-sw")
        for it in rd.get("items") or []:
            if await fr.evaluate("() => Array.from(document.querySelectorAll('.phys-choice')).some(b => !b.disabled)"):
                break
            await click_tid(fr, f"cond-item-{it}")
            await asyncio.sleep(0.08)

    # 3. 声光实验台（optics_sound）
    elif sub == "shadow_light":
        lamp = fr.locator('[data-testid="opt-lamp-btn"]')
        if await lamp.count() > 0:
            txt = await lamp.first.inner_text()
            if "打开" in txt:
                await click_tid(fr, "opt-lamp-btn")
        emin = float(rd.get("target_elevation_min", 15))
        emax = float(rd.get("target_elevation_max", emin))
        target = round(((emin + emax) / 2.0) / 5.0) * 5.0
        await drag_range_slider_to_value(page, fr, "opt-elev-slider", target, tolerance=max(2.0, (emax - emin) / 2.0))
    elif sub == "mirror_reflect":
        lbtn = fr.locator('[data-testid="opt-laser-btn"]')
        if await lbtn.count() > 0 and "打开" in (await lbtn.first.inner_text()):
            await click_tid(fr, "opt-laser-btn")
        await drag_range_slider_to_value(
            page,
            fr,
            "opt-mirror-slider",
            float(rd["target_mirror_deg"]),
            minus_tid="opt-mirror-minus",
            plus_tid="opt-mirror-plus",
            tolerance=float(rd.get("tolerance_deg") or 3),
        )
    elif sub == "prism_dispersion":
        if rd.get("require_white_light", True):
            await click_tid(fr, "prism-white-btn")
        else:
            await click_tid(fr, "prism-red-btn")
        pmin = float(rd.get("target_prism_min", 40))
        pmax = float(rd.get("target_prism_max", 55))
        target = round(((pmin + pmax) / 2.0) / 5.0) * 5.0
        await drag_range_slider_to_value(page, fr, "prism-deg-slider", target, tolerance=max(2.0, (pmax - pmin) / 2.0))
    elif sub == "sound_string":
        if rd.get("target_length"):
            await click_tid(fr, f"snd-len-{rd['target_length']}")
        if rd.get("target_tension"):
            await click_tid(fr, f"snd-ten-{rd['target_tension']}")
        if rd.get("target_force"):
            await click_tid(fr, f"snd-frc-{rd['target_force']}")
        await click_tid(fr, "snd-pluck-btn")

    # 4. 杠杆与简单机械（lever_mechanics）
    elif sub == "lever_balance":
        if rd.get("solution_pos") is not None:
            pb = fr.locator(f'[data-testid="lever-pos-{int(rd["solution_pos"])}"]')
            if await pb.count() > 0 and await pb.first.is_enabled():
                await click_loc(pb)
        tgt_w = int(rd["solution_weights"])
        for _ in range(15):
            if await fr.evaluate("() => Array.from(document.querySelectorAll('.phys-choice')).some(b => !b.disabled)"):
                break
            wtxt = await fr.locator('[data-testid="lever-w-val"]').first.inner_text()
            rhs = wtxt.split("=")[-1]
            cur_w = int("".join(ch for ch in rhs if ch.isdigit()) or "0")
            if cur_w == tgt_w:
                break
            await click_tid(fr, "lever-w-plus" if cur_w < tgt_w else "lever-w-minus")
            await asyncio.sleep(0.04)
    elif sub == "pulley_slope":
        await click_tid(fr, f"mach-{rd['target_machine']}")
        await click_tid(fr, "mach-pull-btn")

    # 5. 植物、磁铁与生态（plant_eco_lab）
    elif sub == "plant_growth":
        env = rd.get("target_env") or {}
        if env.get("water"):
            await click_tid(fr, f"plant-water-{env['water']}")
        if env.get("light"):
            await click_tid(fr, f"plant-light-{env['light']}")
        if env.get("temp"):
            await click_tid(fr, f"plant-temp-{env['temp']}")
        await click_tid(fr, "plant-run-btn")
    elif sub == "magnet_explore":
        mtask = rd.get("magnet_task") or "poles"
        if mtask == "materials" or await fr.locator('[data-testid^="mag-item-"]').count() > 0:
            for it in (rd.get("magnet_items") or rd.get("items") or []):
                if await fr.evaluate("() => Array.from(document.querySelectorAll('.phys-choice')).some(b => !b.disabled)"):
                    break
                await click_tid(fr, f"mag-item-{it}")
                await asyncio.sleep(0.06)
        else:
            await click_tid(fr, f"mag-left-{rd['target_left_pole']}")
            await click_tid(fr, f"mag-right-{rd['target_right_pole']}")
            await click_tid(fr, "mag-test-btn")
    elif sub == "food_web":
        if await fr.locator('[data-testid="eco-perturb-btn"]').count() > 0:
            await click_tid(fr, "eco-perturb-btn")
        else:
            for sp in rd.get("expected_chain") or []:
                await click_tid(fr, f"eco-node-{sp}")
                await wait_animation_frames(page, 2)

    # 6. 人体与生命周期（body_lifecycle_lab）
    elif sub == "animal_lifecycle":
        for st in rd.get("expected_stages") or []:
            await click_tid(fr, f"life-stage-{st}")
            await wait_animation_frames(page, 2)
    elif sub == "human_system":
        btask = rd.get("body_task") or "trace_path"
        if btask in ("nutrition", "nutrition_plate") or await fr.locator('[data-testid="nutri-check-btn"]').count() > 0:
            targets = rd.get("target_plate") or rd.get("target_servings") or rd.get("solution_servings") or {}
            for key, want in targets.items():
                for _ in range(12):
                    vtxt = await fr.locator(f'[data-testid="nutri-{key}-val"]').first.inner_text()
                    rhs = vtxt.split("=")[-1] if "=" in vtxt else vtxt
                    cur = int("".join(ch for ch in rhs if ch.isdigit()) or "0")
                    if cur == int(want):
                        break
                    await click_tid(fr, f"nutri-{key}-plus" if cur < int(want) else f"nutri-{key}-minus")
            await click_tid(fr, "nutri-check-btn")
        else:
            if await fr.locator('[data-testid="body-breath-btn"]').count() > 0:
                await click_tid(fr, "body-breath-btn")
            for oid in rd.get("expected_path") or []:
                await click_tid(fr, f"body-organ-{oid}")
                await wait_animation_frames(page, 2)

    # 7. 天文与地学（astro_earth_lab）
    elif sub == "moon_orrery":
        atask = rd.get("astro_task") or "phase"
        if atask == "seasons" or await fr.locator('[data-testid^="astro-season-"]').count() > 0:
            tgt = rd.get("target_season") or rd.get("expected_season") or "summer"
            await click_tid(fr, f"astro-season-{tgt}")
        else:
            if rd.get("require_align") or atask == "eclipse":
                ab = fr.locator('[data-testid="astro-align-btn"]')
                if await ab.count() > 0 and "关闭" in (await ab.first.inner_text()):
                    await click_tid(fr, "astro-align-btn")
            await drag_range_slider_to_value(
                page,
                fr,
                "astro-angle-slider",
                float(rd["target_angle_deg"]),
                minus_tid="astro-angle-minus",
                plus_tid="astro-angle-plus",
                tolerance=15.0,
            )
    elif sub == "water_landform":
        etask = rd.get("earth_task") or "water_cycle"
        if etask == "water_cycle" or await fr.locator('[data-testid^="wc-step-"]').count() > 0:
            for st in rd.get("expected_cycle") or ["evaporation", "condensation", "precipitation", "runoff"]:
                await click_tid(fr, f"wc-step-{st}")
        elif etask == "erosion" or await fr.locator('[data-testid="ero-run-btn"]').count() > 0:
            env = rd.get("target_terrain") or rd.get("target_env") or {}
            if env.get("slope"):
                await click_tid(fr, f"ero-slope-{env['slope']}")
            if env.get("vegetation"):
                await click_tid(fr, f"ero-veg-{env['vegetation']}")
            if env.get("rain"):
                await click_tid(fr, f"ero-rain-{env['rain']}")
            await click_tid(fr, "ero-run-btn")
        else:
            await click_tid(fr, "tec-trigger-btn")
    elif sub == "rock_soil":
        gtask = rd.get("geo_task") or "mineral_test"
        if gtask == "soil_drain" or await fr.locator('[data-testid="soil-pour-btn"]').count() > 0:
            await click_tid(fr, "soil-pour-btn")
        else:
            tool = rd.get("test_tool") or "fingernail"
            await click_tid(fr, f"geo-tool-{tool}")

    # 8. 工程设计迭代台（eng_iter_lab）
    elif sub == "bridge_truss":
        # 先测初始原型（第 1 轮），再按方案调参复测（第 2 轮达标）
        await click_tid(fr, "eng-test-btn")
        await wait_animation_frames(page, 6)
        sol = rd.get("solution_design") or {}
        if sol.get("structure"):
            await click_tid(fr, f"eng-struct-{sol['structure']}")
        if sol.get("material"):
            await click_tid(fr, f"eng-mat-{sol['material']}")
        if sol.get("brace"):
            await click_tid(fr, f"eng-brace-{sol['brace']}")
        await click_tid(fr, "eng-test-btn")
    elif sub == "water_filter":
        await click_tid(fr, "eng-test-btn")
        await wait_animation_frames(page, 6)
        await click_tid(fr, "eng-filter-clear")
        for lk in rd.get("solution_layers") or []:
            await click_tid(fr, f"eng-layer-pick-{lk}")
        await click_tid(fr, "eng-test-btn")
    elif sub == "thermos_proto":
        await click_tid(fr, "eng-test-btn")
        await wait_animation_frames(page, 6)
        sol = rd.get("solution_thermos") or {}
        if sol.get("shell"):
            await click_tid(fr, f"eng-shell-{sol['shell']}")
        if sol.get("insulation"):
            await click_tid(fr, f"eng-insul-{sol['insulation']}")
        if sol.get("lid"):
            await click_tid(fr, f"eng-lid-{sol['lid']}")
        await click_tid(fr, "eng-test-btn")
    else:
        raise AssertionError(f"未知 science_lab subtype: {sub}")


async def play_science_lab(page: Page, fr: Frame, entry: LevelEntry) -> None:
    rounds = entry.args.get("rounds") or []
    if not rounds:
        await _play_legacy_simple_lab(page, fr, entry)
        return

    await fr.locator('[data-testid="phys-root"]').wait_for(state="visible", timeout=8000)
    for r_idx, rd in enumerate(rounds):
        await wait_for_condition(
            lambda idx=r_idx: fr.evaluate(
                """(i) => {
                    if (document.querySelector('[data-testid="lab-complete"]')) return true;
                    const ch = document.querySelector('[data-testid="phys-round-chip"]')?.textContent || '';
                    return ch.includes(' ' + (i + 1) + '/') || ch.startsWith('实验 ' + (i + 1) + '/');
                }""",
                idx,
            ),
            timeout_sec=10.0,
            desc=f"science_lab round {r_idx + 1}",
        )
        if await fr.locator('[data-testid="lab-complete"]').count() > 0:
            break
        await _run_phys_round(page, fr, rd)
        await _wait_phys_unlocked(fr, timeout_sec=10.0)
        await _click_phys_choice(fr, rd["answer"])
        await asyncio.sleep(0.15)

    await fr.locator('[data-testid="lab-complete"]').wait_for(state="visible", timeout=10000)


SCIENCE_HANDLERS = {
    "science_lab": play_science_lab,
}
