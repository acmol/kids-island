"""目标 #1069：语文 7 大模板全量 133 课纯用户点击/拖拽通关驱动。

覆盖分组 `chinese_lang`（共 133 课）：
- `flash_card` (13 课)
- `hanzi_magic` (18 课)
- `pinyin_magic` (18 课)
- `poetry_garden` (20 课)
- `sentence_builder` (20 课)
- `idiom_vocab_arena` (20 课)
- `reading_detective` (24 课)

全部操作严格为真实鼠标点击与真实指针拖拽，严禁写游戏内部状态或 DOM 属性。
"""
from __future__ import annotations

import asyncio
from typing import Any

from playwright.async_api import Frame, Page

from frontend_tests.all_levels_catalog import LevelEntry
from frontend_tests.all_levels_player import (
    click_loc,
    click_tid,
    drag_loc_to_loc,
    wait_animation_frames,
    wait_for_condition,
)


# ---------------------------------------------------------------------------
# 1. flash_card (13 课)
# ---------------------------------------------------------------------------


async def play_flash_card(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="flash-card"]').wait_for(state="visible", timeout=8000)
    # 若处于认卡阶段，依次点击 next-card 直到进入 quiz 或 final
    for _ in range(30):
        if await fr.locator('[data-testid="final"]').count() > 0:
            return
        if await fr.locator('[data-testid="tiles"]').count() > 0:
            break
        nxt = fr.locator('[data-testid="next-card"]')
        if await nxt.count() > 0:
            await click_loc(nxt)
            await asyncio.sleep(0.1)
        else:
            await asyncio.sleep(0.08)

    # 闯关阶段：按 args["quiz"] 逐题点选正确字卡
    quiz_raw = entry.args.get("quiz") or []
    questions = quiz_raw.get("questions") if isinstance(quiz_raw, dict) else quiz_raw
    questions = questions or []
    cards_by_id = {c["id"]: c for c in (entry.args.get("cards") or [])}
    for q_idx, q in enumerate(questions):
        if await fr.locator('[data-testid="final"]').count() > 0:
            return
        await fr.locator('[data-testid="tiles"]').wait_for(state="visible", timeout=8000)
        targets = q.get("answers") or q.get("targets") or ([q["target"]] if q.get("target") else [])
        target_glyphs = [cards_by_id[t]["glyph"] if t in cards_by_id else str(t) for t in targets]
        for g in target_glyphs:
            await click_tid(fr, f"tile-{g}")
            await asyncio.sleep(0.06)
        conf = fr.locator('[data-testid="confirm"]')
        if await conf.count() > 0 and await conf.first.is_visible():
            await click_loc(conf)
        if q_idx < len(questions) - 1:
            await wait_for_condition(
                lambda ti=q_idx + 1: fr.evaluate(
                    """(i) => !!document.querySelector('[data-testid="final"]') || document.querySelectorAll('.progress i.on, .progress .done').length >= i""",
                    ti,
                ),
                timeout_sec=8.0,
                desc=f"flash_card quiz {q_idx + 1}",
            )
            await asyncio.sleep(0.15)
    await fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=10000)


# ---------------------------------------------------------------------------
# 2. hanzi_magic (18 课)
# ---------------------------------------------------------------------------


async def _solve_hanzi_magic_blind_quiz(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="blind-quiz"]').wait_for(state="visible", timeout=10000)
    cards = entry.args.get("cards") or []
    recipes = entry.args.get("recipes") or []
    items = cards + recipes
    for _ in range(len(items) + 6):
        if await fr.locator('[data-testid="final"]').count() > 0:
            return
        await fr.locator('[data-testid="replay-voice"]').wait_for(state="visible", timeout=6000)
        prev_len = await page.evaluate("() => (window.__ttsLog || []).length")
        await click_tid(fr, "replay-voice")
        await wait_for_condition(
            lambda pl=prev_len: page.evaluate("(l) => (window.__ttsLog || []).length > l", pl),
            timeout_sec=5.0,
            desc="hanzi_magic replay-voice tts",
        )
        spoken = str(
            await page.evaluate("() => { const a = window.__ttsLog || []; return a.length ? (a[a.length - 1].text || '') : ''; }")
        )
        visible_glyphs = await fr.evaluate(
            "() => Array.from(document.querySelectorAll('[data-testid^=\"qtile-\"]')).map(e => e.getAttribute('data-glyph') || e.getAttribute('data-testid').slice(6))"
        )
        chosen = None
        # 优先精确匹配 blind_say / "：字，" 避免“手，小手的手”误匹配“小”
        for it in items:
            g = it.get("glyph")
            bs = str(it.get("blind_say") or "").strip()
            if g in visible_glyphs and bs and (spoken.strip() == bs or bs in spoken):
                chosen = g
                break
        if chosen is None:
            for g in visible_glyphs:
                if g and (f"：{g}，" in spoken or f"：{g}" in spoken or f":{g}" in spoken):
                    chosen = g
                    break
        if chosen is None:
            for g in visible_glyphs:
                if g and g in spoken:
                    chosen = g
                    break
        if chosen is None:
            for it in items:
                g = it.get("glyph")
                meaning = str(it.get("meaning") or "").strip()
                if g in visible_glyphs and meaning and meaning in spoken:
                    chosen = g
                    break
        assert chosen is not None, f"{entry.lesson_id} 盲听播报 {spoken!r} 未匹配可见字卡 {visible_glyphs}"
        prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
        await click_tid(fr, f"qtile-{chosen}")
        await wait_for_condition(
            lambda pp=prev_prog: fr.evaluate(
                """(p) => !!document.querySelector('[data-testid="final"]') || (document.querySelectorAll('.progress i.on, .progress .done').length > p && !document.querySelector('[data-testid="quiz-reveal"].show'))""",
                pp,
            ),
            timeout_sec=10.0,
            desc="hanzi_magic blind quiz advance",
        )
        await asyncio.sleep(0.15)
    await fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=10000)


async def play_hanzi_magic(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="hanzi-magic"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode") or "theater"
    cards = entry.args.get("cards") or []

    if mode == "theater":
        await fr.locator('[data-testid="theater-learn"]').wait_for(state="visible", timeout=8000)
        for _ in range(len(cards)):
            if await fr.locator('[data-testid="theater-world"]').count() > 0:
                break
            await click_tid(fr, "magic-canvas")
            await asyncio.sleep(0.12)
            await click_tid(fr, "magic-canvas")
            await asyncio.sleep(0.12)
            await click_tid(fr, "btn-next-char")
            await asyncio.sleep(0.12)
        await fr.locator('[data-testid="theater-world"]').wait_for(state="visible", timeout=8000)
        for idx, c in enumerate(cards):
            cid = c["id"]
            if idx == 0:
                await drag_loc_to_loc(
                    page,
                    fr.locator(f'[data-testid="spell-{cid}"]'),
                    fr.locator(f'[data-testid="zone-{cid}"]'),
                )
            # 若拖拽未吸附或后续字，点选咒语卡 + 目标区
            if await fr.locator(f'[data-testid="spell-{cid}"]:not(.used)').count() > 0:
                await click_tid(fr, f"spell-{cid}")
                await click_tid(fr, f"zone-{cid}")
            await wait_animation_frames(page, 5)
        await click_tid(fr, "btn-go-quiz")
        await _solve_hanzi_magic_blind_quiz(page, fr, entry)

    elif mode == "blocks":
        await fr.locator('[data-testid="blocks-workshop"]').wait_for(state="visible", timeout=8000)
        recipes = entry.args.get("recipes") or []
        for idx, rec in enumerate(recipes):
            parts = rec.get("parts") or []
            p1, p2 = parts[0], parts[1]
            await click_loc(fr.locator(f'.bk-brick[data-ch="{p1}"]').first)
            await wait_animation_frames(page, 3)
            await click_loc(fr.locator(f'.bk-brick[data-ch="{p2}"]').last)
            await fr.locator('[data-testid="fused-result"].fused').wait_for(state="visible", timeout=6000)
            await click_tid(fr, "btn-next-recipe")
            await wait_animation_frames(page, 5)
        await _solve_hanzi_magic_blind_quiz(page, fr, entry)

    elif mode == "flashlight":
        await fr.locator('[data-testid="flashlight-stage"]').wait_for(state="visible", timeout=8000)
        for c in cards:
            await click_tid(fr, f"spot-{c['id']}")
            await wait_animation_frames(page, 5)
        await click_tid(fr, "btn-go-quiz")
        await _solve_hanzi_magic_blind_quiz(page, fr, entry)
    else:
        raise AssertionError(f"未知 hanzi_magic mode: {mode} ({entry.lesson_id})")


# ---------------------------------------------------------------------------
# 3. pinyin_magic (18 课)
# ---------------------------------------------------------------------------


async def play_pinyin_magic(page: Page, fr: Frame, entry: LevelEntry) -> None:
    mode = entry.args.get("mode")

    if mode == "card_learn":
        await fr.locator('[data-testid="mode-card-learn"]').wait_for(state="visible", timeout=8000)
        cards = entry.args.get("cards") or []
        for _ in range(len(cards)):
            if await fr.locator('[data-testid="btn-start-quiz"]').count() > 0 and await fr.locator('[data-testid="btn-start-quiz"]').first.is_visible():
                break
            await click_tid(fr, "btn-card-next")
            await asyncio.sleep(0.08)
        await click_tid(fr, "btn-start-quiz")
        await fr.locator('[data-testid="mode-card-quiz"]').wait_for(state="visible", timeout=8000)
        for _ in range(len(cards) + 5):
            if await fr.locator('[data-testid="pinyin-done"]').count() > 0:
                return
            await fr.locator('[data-testid="btn-quiz-play"]').wait_for(state="visible", timeout=6000)
            prev_len = await page.evaluate("() => (window.__ttsLog || []).length")
            await click_tid(fr, "btn-quiz-play")
            await wait_for_condition(
                lambda pl=prev_len: page.evaluate("(l) => (window.__ttsLog || []).length > l", pl),
                timeout_sec=5.0,
                desc="pinyin card quiz tts",
            )
            spoken = str(
                await page.evaluate("() => { const a = window.__ttsLog || []; return a.length ? (a[a.length - 1].text || '') : ''; }")
            )
            opt_ids = await fr.evaluate(
                "() => Array.from(document.querySelectorAll('[data-testid^=\"opt-\"]')).map(e => e.getAttribute('data-testid').slice(4))"
            )
            chosen = None
            # 优先按完整 speak / word / chant 精确匹配，避免 z/c/s 误命中 zh/ch/sh
            cand_cards = [c for c in cards if c["id"] in opt_ids]
            for fld in ("speak", "chant", "word"):
                for c in cand_cards:
                    v = str(c.get(fld) or "").strip()
                    if v and (spoken.strip() == v or v in spoken):
                        chosen = c["id"]
                        break
                if chosen:
                    break
            if chosen is None:
                # 兜底按 symbol / display 长度倒序匹配（zh 优先于 z）
                for c in sorted(cand_cards, key=lambda x: -len(str(x.get("symbol") or x.get("display") or ""))):
                    for fld in ("display", "symbol"):
                        v = str(c.get(fld) or "").strip()
                        if v and v in spoken:
                            chosen = c["id"]
                            break
                    if chosen:
                        break
            assert chosen is not None, f"{entry.lesson_id} 拼音播报 {spoken!r} 未匹配 {opt_ids}"
            prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
            await click_tid(fr, f"opt-{chosen}")
            await wait_for_condition(
                lambda pp=prev_prog: fr.evaluate(
                    "(p) => !!document.querySelector('[data-testid=\"pinyin-done\"]') || (document.querySelectorAll('.progress i.on, .progress .done').length > p && !document.querySelector('.qz-opt.ok'))",
                    pp,
                ),
                timeout_sec=8.0,
                desc="pinyin card quiz advance",
            )
            await asyncio.sleep(0.15)
        await fr.locator('[data-testid="pinyin-done"]').wait_for(state="visible", timeout=10000)

    elif mode == "tone_slide":
        await fr.locator('[data-testid="mode-tone-slide"]').wait_for(state="visible", timeout=8000)
        rounds = entry.args.get("tone_rounds") or []
        for idx, rd in enumerate(rounds):
            if await fr.locator('[data-testid="pinyin-done"]').count() > 0:
                return
            rkind = rd.get("kind") or "ride"
            prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
            if rkind == "mark_rule":
                if "mark_index" in rd:
                    ans_idx = int(rd["mark_index"])
                else:
                    syl = str(rd.get("syllable") or "")
                    if "a" in syl:
                        ans_idx = syl.index("a")
                    elif "o" in syl:
                        ans_idx = syl.index("o")
                    elif "e" in syl:
                        ans_idx = syl.index("e")
                    elif "iu" in syl:
                        ans_idx = syl.index("u")
                    elif "ui" in syl:
                        ans_idx = syl.index("i")
                    else:
                        ans_idx = next(i for i, ch in enumerate(syl) if ch in "iuüv")
                await click_tid(fr, f"letter-idx-{ans_idx}")
            else:
                await click_tid(fr, f"tone-btn-{int(rd['tone'])}")
            await wait_for_condition(
                lambda pp=prev_prog: fr.evaluate(
                    "(p) => !!document.querySelector('[data-testid=\"pinyin-done\"]') || document.querySelectorAll('.progress i.on, .progress .done').length > p",
                    pp,
                ),
                timeout_sec=8.0,
                desc=f"tone_slide advance {idx}",
            )
            await asyncio.sleep(0.25)
        await fr.locator('[data-testid="pinyin-done"]').wait_for(state="visible", timeout=10000)

    elif mode == "blend_factory":
        await fr.locator('[data-testid="mode-blend-factory"]').wait_for(state="visible", timeout=8000)
        rounds = entry.args.get("blend_rounds") or []
        for idx, rd in enumerate(rounds):
            if await fr.locator('[data-testid="pinyin-done"]').count() > 0:
                return
            prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
            if rd.get("initial"):
                await click_tid(fr, f"pick-ini-{rd['initial']}")
            if rd.get("medial"):
                await click_tid(fr, f"pick-med-{rd['medial']}")
            if rd.get("final"):
                await click_tid(fr, f"pick-fin-{rd['final']}")
            if rd.get("tone") is not None:
                await click_tid(fr, f"pick-tone-{int(rd['tone'])}")
            await wait_for_condition(
                lambda pp=prev_prog: fr.evaluate(
                    "(p) => !!document.querySelector('[data-testid=\"pinyin-done\"]') || document.querySelectorAll('.progress i.on, .progress .done').length > p",
                    pp,
                ),
                timeout_sec=8.0,
                desc=f"blend_factory advance {idx}",
            )
            await asyncio.sleep(0.25)
        await fr.locator('[data-testid="pinyin-done"]').wait_for(state="visible", timeout=10000)

    elif mode == "confusable_lab":
        await fr.locator('[data-testid="mode-confusable-compare"]').wait_for(state="visible", timeout=8000)
        await click_tid(fr, "btn-start-confusable-quiz")
        await fr.locator('[data-testid="mode-confusable-quiz"]').wait_for(state="visible", timeout=8000)
        challenges = entry.args.get("challenges") or []
        for idx, ch in enumerate(challenges):
            if await fr.locator('[data-testid="pinyin-done"]').count() > 0:
                return
            prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
            await click_tid(fr, f"cf-opt-{ch['answer']}")
            await wait_for_condition(
                lambda pp=prev_prog: fr.evaluate(
                    "(p) => !!document.querySelector('[data-testid=\"pinyin-done\"]') || document.querySelectorAll('.progress i.on, .progress .done').length > p",
                    pp,
                ),
                timeout_sec=8.0,
                desc=f"confusable advance {idx}",
            )
            await asyncio.sleep(0.25)
        await fr.locator('[data-testid="pinyin-done"]').wait_for(state="visible", timeout=10000)

    elif mode == "word_bridge":
        await fr.locator('[data-testid="mode-word-bridge"]').wait_for(state="visible", timeout=8000)
        rounds = entry.args.get("bridge_rounds") or []
        for idx, rd in enumerate(rounds):
            if await fr.locator('[data-testid="pinyin-done"]').count() > 0:
                return
            prev_prog = int(await fr.evaluate("() => document.querySelectorAll('.progress i.on, .progress .done').length"))
            await click_loc(fr.locator(".wb-opt", has_text=rd["answer"]))
            await wait_for_condition(
                lambda pp=prev_prog: fr.evaluate(
                    "(p) => !!document.querySelector('[data-testid=\"pinyin-done\"]') || document.querySelectorAll('.progress i.on, .progress .done').length > p",
                    pp,
                ),
                timeout_sec=8.0,
                desc=f"word_bridge advance {idx}",
            )
            await asyncio.sleep(0.25)
        await fr.locator('[data-testid="pinyin-done"]').wait_for(state="visible", timeout=10000)
    else:
        raise AssertionError(f"未知 pinyin_magic mode: {mode} ({entry.lesson_id})")


# ---------------------------------------------------------------------------
# 4. poetry_garden (20 课)
# ---------------------------------------------------------------------------


async def play_poetry_garden(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="pg-board"]').wait_for(state="visible", timeout=8000)
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        full_prompt = str(rd.get("prompt") or "").strip()
        if full_prompt:
            await wait_for_condition(
                lambda fp=full_prompt: fr.evaluate(
                    "(p) => (document.querySelector('[data-testid=\"prompt\"]')?.textContent || '').trim() === p",
                    fp,
                ),
                timeout_sec=10.0,
                desc=f"poetry_garden round {r_idx}",
            )
        rtype = rd["type"]
        if rtype == "imagery_explore":
            for hs in rd.get("hotspots") or []:
                await click_tid(fr, f"hotspot-{hs['id']}")
                await wait_animation_frames(page, 3)
            nxt = fr.locator('[data-testid="pg-next-btn"]').first
            await wait_for_condition(lambda: nxt.is_enabled(), timeout_sec=6.0, desc="pg-next-btn enabled")
            await click_loc(nxt)
        elif rtype == "line_puzzle":
            for chunk in rd.get("chunks") or []:
                await click_loc(fr.locator(f'[data-chunk="{chunk}"]:not([disabled])'))
                await wait_animation_frames(page, 2)
            await click_tid(fr, "pg-check-btn")
        elif rtype == "feihua_eye":
            await click_loc(fr.locator(f'[data-val="{rd["answer"]}"]:not([disabled])'))
        elif rtype == "fable_story":
            frames = rd.get("frames") or []
            for _ in range(max(0, len(frames) - 1)):
                nb = fr.locator('[data-testid="fable-next-btn"]')
                if await nb.count() > 0 and await nb.first.is_enabled():
                    await click_loc(nb)
                    await wait_animation_frames(page, 3)
            await click_loc(fr.locator(f'[data-val="{rd["answer"]}"]:not([disabled])'))
        elif rtype == "word_origin_match":
            for p in rd.get("pairs") or []:
                await click_tid(fr, f"match-left-{p['id']}")
                await click_tid(fr, f"match-right-{p['id']}")
                await wait_animation_frames(page, 2)
        elif rtype == "slash_break":
            for pos in rd.get("breaks") or []:
                await click_tid(fr, f"bamboo-gap-{pos}")
                await wait_animation_frames(page, 2)
            await click_tid(fr, "pg-check-btn")
        elif rtype == "gloss_pair":
            for p in rd.get("pairs") or []:
                await click_tid(fr, f"gloss-left-{p['id']}")
                await click_tid(fr, f"gloss-right-{p['id']}")
                await wait_animation_frames(page, 2)
        elif rtype == "meaning_quest":
            await click_loc(fr.locator(f'[data-val="{rd["answer"]}"]:not([disabled])'))
        else:
            raise AssertionError(f"未知 poetry_garden round type: {rtype} ({entry.lesson_id})")
        await wait_animation_frames(page, 6)


# ---------------------------------------------------------------------------
# 5. sentence_builder (20 课)
# ---------------------------------------------------------------------------


async def play_sentence_builder(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="sentence-builder"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        full_prompt = str(rd.get("prompt") or "").strip()
        if full_prompt:
            await wait_for_condition(
                lambda fp=full_prompt: fr.evaluate(
                    "(p) => (document.querySelector('[data-testid=\"prompt\"]')?.textContent || '').trim() === p",
                    fp,
                ),
                timeout_sec=10.0,
                desc=f"sentence_builder round {r_idx}",
            )
        rtype = rd["type"]
        if mode == "train_compose":
            for ch in rd.get("chunks") or []:
                await click_tid(fr, f"train-car-{ch['id']}")
                await wait_animation_frames(page, 2)
            await click_tid(fr, "sb-check-btn")
        elif mode == "punctuation_signal":
            pal = list(rd.get("palette") or [])
            for ans in rd.get("answers") or []:
                pidx = pal.index(ans)
                await click_tid(fr, f"punc-key-{pidx}")
                await wait_animation_frames(page, 2)
            await click_tid(fr, "sb-check-btn")
        elif mode == "track_switch":
            if rtype == "transform_switch":
                await click_tid(fr, f"switch-{rd['correct_switch']}")
                for ch in rd.get("chunks") or []:
                    await click_tid(fr, f"train-car-{ch['id']}")
                    await wait_animation_frames(page, 2)
                await click_tid(fr, "sb-check-btn")
            elif rtype == "conjunction_bridge":
                p0, p1 = rd["correct_pair"][0], rd["correct_pair"][1]
                i0 = list(rd["options_first"]).index(p0)
                i1 = list(rd["options_second"]).index(p1)
                await click_tid(fr, f"cb-first-{i0}")
                await click_tid(fr, f"cb-second-{i1}")
                await click_tid(fr, "sb-check-btn")
            else:
                raise AssertionError(f"未知 track_switch type: {rtype}")
        elif mode == "sentence_clinic":
            await click_tid(fr, f"clinic-tool-{rtype}")
            if rtype == "delete":
                await click_tid(fr, f"clinic-tok-{int(rd['target_index'])}")
            elif rtype == "insert":
                await click_tid(fr, f"clinic-gap-{int(rd['insert_index'])}")
                await click_loc(fr.locator(f'[data-testid^="clinic-med-"][data-val="{rd["insert_word"]}"]'))
            elif rtype == "replace":
                await click_tid(fr, f"clinic-tok-{int(rd['target_index'])}")
                await click_loc(fr.locator(f'[data-testid^="clinic-med-"][data-val="{rd["replacement"]}"]'))
            elif rtype == "swap":
                s0, s1 = int(rd["swap_indices"][0]), int(rd["swap_indices"][1])
                await click_tid(fr, f"clinic-tok-{s0}")
                await click_tid(fr, f"clinic-tok-{s1}")
            else:
                raise AssertionError(f"未知 sentence_clinic type: {rtype}")
        else:
            raise AssertionError(f"未知 sentence_builder mode: {mode}")
        await wait_animation_frames(page, 6)


# ---------------------------------------------------------------------------
# 6. idiom_vocab_arena (20 课)
# ---------------------------------------------------------------------------


async def play_idiom_vocab_arena(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="idiom-vocab-arena"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        full_prompt = str(rd.get("prompt") or "").strip()
        if full_prompt:
            await wait_for_condition(
                lambda fp=full_prompt: fr.evaluate(
                    "(p) => (document.querySelector('[data-testid=\"prompt\"]')?.textContent || '').trim() === p",
                    fp,
                ),
                timeout_sec=10.0,
                desc=f"idiom_vocab_arena round {r_idx}",
            )
        rtype = rd["type"]
        if mode == "pinyin_dict":
            await click_tid(fr, f"iva-letter-{rd['phonetic_letter']}")
            await click_tid(fr, f"iva-syl-{rd['syllable']}")
            await click_tid(fr, f"iva-meaning-{rd['correct_meaning_id']}")
        elif mode == "radical_dict":
            rad_opts = rd.get("radical_options") or []
            r_idx_opt = next(i for i, o in enumerate(rad_opts) if o.get("radical") == rd["radical"])
            await click_tid(fr, f"iva-rad-{r_idx_opt}")
            rem = int(rd["remaining_strokes"])
            pill = fr.locator(f'[data-testid="iva-stroke-{rem}"]')
            if await pill.count() > 0:
                await click_loc(pill)
            else:
                for _ in range(25):
                    cur = int((await fr.locator('[data-testid="iva-stroke-val"]').first.inner_text()).strip())
                    if cur == rem:
                        break
                    await click_tid(fr, "iva-stroke-inc" if cur < rem else "iva-stroke-dec")
                await click_tid(fr, "iva-stroke-confirm")
            await click_tid(fr, f"iva-index-{rd['target_char']}")
            await click_tid(fr, f"iva-meaning-{rd['correct_meaning_id']}")
        elif mode == "polyphone_theater":
            for sc in rd.get("scenes") or []:
                await click_tid(fr, f"iva-scene-{sc['id']}")
                await asyncio.sleep(0.05)
                await click_tid(fr, f"iva-reading-{sc['correct_reading_id']}")
                await asyncio.sleep(0.08)
        elif rtype == "antonym_scale":
            for p in rd.get("pairs") or []:
                await click_tid(fr, f"iva-left-{p['id']}")
                await click_tid(fr, f"iva-right-{p['id']}")
                await asyncio.sleep(0.05)
        elif rtype == "idiom_chain":
            for s_idx, st in enumerate(rd.get("steps") or []):
                ans = st["answer"]
                opts = st.get("options") or []
                oi = next(i for i, o in enumerate(opts) if (o.get("text") if isinstance(o, dict) else o) == ans)
                await click_tid(fr, f"iva-chain-opt-{oi}")
                await asyncio.sleep(0.18)
        elif rtype == "context_arena":
            opts = rd.get("options") or []
            oi = next(i for i, o in enumerate(opts) if (o.get("text") if isinstance(o, dict) else o) == rd["answer"])
            await click_tid(fr, f"iva-ctx-opt-{oi}")
            if rd.get("ask_tone") or rd.get("correct_tone"):
                tone_key = rd.get("correct_tone") or next(
                    (o.get("tone") for o in opts if isinstance(o, dict) and o.get("text") == rd["answer"]),
                    None,
                )
                if tone_key:
                    tbtn = fr.locator(f'[data-testid="iva-tone-{tone_key}"]')
                    await tbtn.wait_for(state="visible", timeout=5000)
                    await click_loc(tbtn)
        else:
            raise AssertionError(f"未知 idiom_vocab_arena mode/type: {mode}/{rtype}")
        await asyncio.sleep(0.15)


# ---------------------------------------------------------------------------
# 7. reading_detective (24 课)
# ---------------------------------------------------------------------------


async def play_reading_detective(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="rd-board"]').wait_for(state="visible", timeout=8000)
    mode = entry.args.get("mode")
    rounds = entry.args.get("rounds") or []
    for r_idx, rd in enumerate(rounds):
        full_prompt = str(rd.get("prompt") or "").strip()
        if full_prompt:
            await wait_for_condition(
                lambda fp=full_prompt: fr.evaluate(
                    "(p) => (document.querySelector('[data-testid=\"prompt\"]')?.textContent || '').trim() === p",
                    fp,
                ),
                timeout_sec=10.0,
                desc=f"reading_detective round {r_idx}",
            )
        if mode == "predict_clue":
            for _ in range(10):
                ub = fr.locator('[data-testid="rd-predict-unlock"]')
                if await ub.count() > 0 and await ub.first.is_visible() and await ub.first.is_enabled():
                    await click_loc(ub)
                    await asyncio.sleep(0.08)
                else:
                    break
            for ci in rd.get("clue_indices") or []:
                await click_tid(fr, f"rd-sent-{ci}")
                await asyncio.sleep(0.06)
            await click_tid(fr, f"rd-opt-{rd['answer_id']}")
        elif mode == "question_note":
            for st in rd.get("sticky_tasks") or []:
                await click_tid(fr, f"rd-cat-{st['category']}")
                await click_tid(fr, f"rd-sent-{int(st['sentence_index'])}")
                await asyncio.sleep(0.06)
            await click_tid(fr, f"rd-best-{rd['best_question_id']}")
        elif mode == "speed_spotlight":
            await click_tid(fr, "rd-speed-start")
            chunks = rd.get("chunks") or []
            for _ in range(len(chunks) + 2):
                done_btn = fr.locator('[data-testid="rd-speed-done"]')
                if await done_btn.count() > 0 and await done_btn.first.is_visible() and await done_btn.first.is_enabled():
                    await click_loc(done_btn)
                    break
                nxt_btn = fr.locator('[data-testid="rd-speed-next"]')
                if await nxt_btn.count() > 0 and await nxt_btn.first.is_visible() and await nxt_btn.first.is_enabled():
                    await click_loc(nxt_btn)
                    await asyncio.sleep(0.05)
                else:
                    await asyncio.sleep(0.08)
            for q in rd.get("questions") or []:
                await click_tid(fr, f"rd-sq-{q['id']}-opt-{q['answer_id']}")
                await asyncio.sleep(0.08)
        elif mode == "expository_lab":
            for mt in rd.get("method_targets") or []:
                await click_tid(fr, f"rd-badge-{mt['method']}")
                await click_tid(fr, f"rd-expo-sent-{int(mt['sentence_index'])}")
                await asyncio.sleep(0.05)
            await click_tid(fr, f"rd-center-sent-{int(rd['center_sentence_index'])}")
        else:
            raise AssertionError(f"未知 reading_detective mode: {mode}")
        await asyncio.sleep(0.15)


CHINESE_HANDLERS = {
    "flash_card": play_flash_card,
    "hanzi_magic": play_hanzi_magic,
    "pinyin_magic": play_pinyin_magic,
    "poetry_garden": play_poetry_garden,
    "sentence_builder": play_sentence_builder,
    "idiom_vocab_arena": play_idiom_vocab_arena,
    "reading_detective": play_reading_detective,
}
