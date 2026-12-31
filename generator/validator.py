"""课程包严格校验器：JSON Schema + 迷宫求解器 + 数学/语义一致性 + 安全边界。"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.courses import PACK_ID_RE, Pack  # noqa: E402
from backend.app.knowledge import LessonMeta, load_knowledge_catalog, validate_meta_against_catalog  # noqa: E402
from backend.app.pinyin_rules import apply_tone_mark, blend_syllable  # noqa: E402
from backend.app.phonics_rules import (  # noqa: E402
    validate_cvc_round,
    validate_letter_sounds_args,
    validate_magic_e_round,
    validate_sight_round,
)
from backend.app.data_chart_lab_solver import VALID_MODES as DCL_MODES, validate_data_chart_lab_round  # noqa: E402
from backend.app.english_reader_rules import validate_english_reader_args  # noqa: E402
from backend.app.geometry_sandbox_solver import VALID_MODES as GS_MODES, validate_geometry_sandbox_round  # noqa: E402
from backend.app.math_lab_solver import VALID_MODES as MLG_MODES, validate_math_lab_round  # noqa: E402
from backend.app.life_earth_lab_solver import LIFE_EARTH_LABS, validate_life_earth_lab_args  # noqa: E402
from backend.app.physics_lab_solver import validate_physics_lab_args  # noqa: E402
from backend.app.reading_detective_validator import (  # noqa: E402
    VALID_MODES as RD_MODES,
    validate_reading_detective_round,
)
from backend.app.block_maze_level1b import is_level1b_level, validate_level1b_level  # noqa: E402
from backend.app.word_problem_solver import VALID_MODES as WPA_MODES, validate_word_problem_round  # noqa: E402
from tools.block_maze_solver import parse_level, solve_best_program  # noqa: E402

SCHEMAS_DIR = ROOT / "templates" / "schemas"
KNOWN_TEMPLATES = ("count_bond", "pattern_strip", "flash_card", "hanzi_magic",
    "life_math_studio", "pinyin_magic", "english_phonics_lab", "english_reader", "poetry_garden",
    "sentence_builder", "idiom_vocab_arena", "word_problem_atelier", "math_lab_g35", "geometry_sandbox", "data_chart_lab", "reading_detective",
    "science_lab", "ai_theater", "ai_detective", "ai_roleplay_world", "ai_magic_studio", "ai_brain_teaser", "ai_tutor_bot", "story_theater", "block_maze", "classify_lab")


class ValidationFailure(ValueError):
    """课程包校验失败，汇总全部错误条目便于一次性排查。"""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("\n".join(f"- {e}" for e in errors))


def load_schemas(schemas_dir: Path = SCHEMAS_DIR) -> dict[str, dict[str, Any]]:
    schemas: dict[str, dict[str, Any]] = {}
    for tid in KNOWN_TEMPLATES:
        p = schemas_dir / f"{tid}.json"
        if p.is_file():
            schema = json.loads(p.read_text("utf-8"))
            jsonschema.Draft202012Validator.check_schema(schema)
            schemas[tid] = schema
    return schemas


def _safe_rel_path(pack_dir: Path, rel: str) -> Path | None:
    if not rel or rel.startswith(("/", "http://", "https://", "data:")):
        return None
    candidate = (pack_dir / rel).resolve()
    root = pack_dir.resolve()
    if root not in candidate.parents and candidate != root:
        raise ValueError(f"path traversal detected: {rel!r}")
    return candidate


def _check_template_semantics(lesson_id: str, template: str, args: dict[str, Any], errors: list[str]) -> None:
    if template == "count_bond":
        for idx, r in enumerate(args.get("rounds", []), 1):
            t = r.get("type")
            if t == "count":
                choices = r.get("choices")
                if choices is not None and r["count"] not in choices:
                    errors.append(f"{lesson_id} round#{idx}: count={r['count']} not in choices={choices}")
            elif t == "bond":
                if r.get("given") is not None and r["given"] >= r["total"]:
                    errors.append(f"{lesson_id} round#{idx}: bond given={r['given']} >= total={r['total']}")
            elif t == "add":
                ans = r["a"] + r["b"]
                if r.get("choices") is not None and ans not in r["choices"]:
                    errors.append(f"{lesson_id} round#{idx}: add ans={ans} not in choices={r['choices']}")
            elif t == "sub":
                if r["total"] <= r["take"]:
                    errors.append(f"{lesson_id} round#{idx}: sub total={r['total']} <= take={r['take']}")
                ans = r["total"] - r["take"]
                if r.get("choices") is not None and ans not in r["choices"]:
                    errors.append(f"{lesson_id} round#{idx}: sub ans={ans} not in choices={r['choices']}")
            elif t == "mul":
                ans = r["groups"] * r["per_group"]
                if r.get("choices") is not None and ans not in r["choices"]:
                    errors.append(f"{lesson_id} round#{idx}: mul ans={ans} not in choices={r['choices']}")
            elif t == "div":
                if r["total"] % r["groups"] != 0:
                    errors.append(f"{lesson_id} round#{idx}: div {r['total']}/{r['groups']} not divisible")
                ans = r["total"] // r["groups"]
                if r.get("choices") is not None and ans not in r["choices"]:
                    errors.append(f"{lesson_id} round#{idx}: div ans={ans} not in choices={r['choices']}")

    elif template == "flash_card":
        cards_by_id = {c.get("id"): c for c in args.get("cards", []) if c.get("id")}
        card_ids = set(cards_by_id.keys())
        for idx, q in enumerate((args.get("quiz") or {}).get("questions", []), 1):
            prompt = str(q.get("prompt") or "")
            prompt_low = prompt.lower()
            for cid in q.get("answers", []):
                if cid not in card_ids:
                    errors.append(f"{lesson_id} quiz#{idx}: answer id {cid!r} not in cards")
                else:
                    card = cards_by_id[cid]
                    glyph = str(card.get("glyph") or "")
                    pinyin = str(card.get("pinyin") or "")
                    if glyph and glyph in prompt:
                        errors.append(f"{lesson_id} quiz#{idx}: blind quiz spoiler leak glyph {glyph!r} in prompt {prompt!r}")
                    if pinyin and pinyin.lower() in prompt_low:
                        errors.append(f"{lesson_id} quiz#{idx}: blind quiz spoiler leak pinyin {pinyin!r} in prompt {prompt!r}")
            for cid in q.get("options", []):
                if cid not in card_ids:
                    errors.append(f"{lesson_id} quiz#{idx}: option id {cid!r} not in cards")

    elif template == "hanzi_magic":
        mode = args.get("mode") or "theater"
        pool = args.get("recipes", []) if mode == "blocks" else args.get("cards", [])
        if not pool:
            errors.append(f"{lesson_id}: hanzi_magic mode={mode!r} requires non-empty {'recipes' if mode == 'blocks' else 'cards'}")
        if mode == "theater" and len(pool) >= 2:
            world_cards = pool[:4]
            cues_seen: dict[str, str] = {}
            generic_count = 0
            for cidx, card in enumerate(world_cards, 1):
                cue = str(card.get("spell_cue") or "").strip()
                glyph = str(card.get("glyph") or "")
                if not cue or cue == "施展魔法唤醒宝贝":
                    generic_count += 1
                if glyph and cue and glyph in cue:
                    errors.append(f"{lesson_id} card#{cidx}: theater spell_cue {cue!r} leaks target glyph {glyph!r}")
                if cue:
                    if cue in cues_seen:
                        errors.append(f"{lesson_id} card#{cidx}: duplicate theater spell_cue {cue!r} (same as {cues_seen[cue]})")
                    else:
                        cues_seen[cue] = f"card#{cidx}({glyph})"
            if generic_count >= 2:
                errors.append(f"{lesson_id}: theater cards have {generic_count} generic/empty spell_cue placeholders")
        items_by_id = {x.get("id"): x for x in pool if x.get("id")}
        item_ids = set(items_by_id.keys())
        for idx, q in enumerate((args.get("quiz") or {}).get("questions", []), 1):
            prompt = str(q.get("prompt") or "")
            prompt_low = prompt.lower()
            for cid in q.get("answers", []):
                if cid not in item_ids:
                    errors.append(f"{lesson_id} quiz#{idx}: answer id {cid!r} not in items")
                else:
                    it = items_by_id[cid]
                    glyph = str(it.get("glyph") or "")
                    pinyin = str(it.get("pinyin") or "")
                    if glyph and glyph in prompt:
                        errors.append(f"{lesson_id} quiz#{idx}: blind quiz spoiler leak glyph {glyph!r} in prompt {prompt!r}")
                    if pinyin and pinyin.lower() in prompt_low:
                        errors.append(f"{lesson_id} quiz#{idx}: blind quiz spoiler leak pinyin {pinyin!r} in prompt {prompt!r}")
            for cid in q.get("options", []):
                if cid not in item_ids:
                    errors.append(f"{lesson_id} quiz#{idx}: option id {cid!r} not in items")

    elif template == "pinyin_magic":
        mode = str(args.get("mode") or "")
        if mode == "card_learn":
            if not args.get("cards"):
                errors.append(f"{lesson_id}: pinyin_magic mode=card_learn requires non-empty cards")
        elif mode == "tone_slide":
            rounds = args.get("tone_rounds") or []
            if not rounds:
                errors.append(f"{lesson_id}: pinyin_magic mode=tone_slide requires non-empty tone_rounds")
            for idx, r in enumerate(rounds, 1):
                try:
                    expected_marked = apply_tone_mark(r["syllable"], int(r["tone"]))
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{lesson_id} tone_round#{idx}: invalid syllable/tone ({exc})")
                    continue
                if r.get("marked") and r["marked"] != expected_marked:
                    errors.append(
                        f"{lesson_id} tone_round#{idx}: marked={r['marked']!r} != expected {expected_marked!r}"
                    )
        elif mode == "blend_factory":
            rounds = args.get("blend_rounds") or []
            if not rounds:
                errors.append(f"{lesson_id}: pinyin_magic mode=blend_factory requires non-empty blend_rounds")
            for idx, r in enumerate(rounds, 1):
                try:
                    blend_syllable(r.get("initial", ""), r.get("final", ""), medial=r.get("medial", ""), tone=int(r["tone"]))
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{lesson_id} blend_round#{idx}: invalid blend ({exc})")
                ini_choices = r.get("initial_choices")
                if ini_choices is not None and r.get("initial") not in ini_choices:
                    errors.append(f"{lesson_id} blend_round#{idx}: initial {r.get('initial')!r} not in initial_choices")
                fin_choices = r.get("final_choices")
                if fin_choices is not None and r.get("final") not in fin_choices:
                    errors.append(f"{lesson_id} blend_round#{idx}: final {r.get('final')!r} not in final_choices")
        elif mode == "confusable_lab":
            challenges = args.get("challenges") or []
            if not challenges:
                errors.append(f"{lesson_id}: pinyin_magic mode=confusable_lab requires non-empty challenges")
            for idx, ch in enumerate(challenges, 1):
                if ch.get("answer") not in (ch.get("options") or []):
                    errors.append(f"{lesson_id} challenge#{idx}: answer {ch.get('answer')!r} not in options")
        elif mode == "word_bridge":
            rounds = args.get("bridge_rounds") or []
            if not rounds:
                errors.append(f"{lesson_id}: pinyin_magic mode=word_bridge requires non-empty bridge_rounds")
            for idx, wr in enumerate(rounds, 1):
                if wr.get("answer") not in (wr.get("options") or []):
                    errors.append(f"{lesson_id} bridge_round#{idx}: answer {wr.get('answer')!r} not in options")

    elif template == "story_theater":
        scenes = args.get("scenes", [])
        scene_ids = {s.get("id") for s in scenes if s.get("id")}
        start = args.get("start")
        if start and start not in scene_ids:
            errors.append(f"{lesson_id}: start scene {start!r} not found")
        for idx, s in enumerate(scenes, 1):
            nxt = s.get("next")
            if nxt and nxt not in scene_ids:
                errors.append(f"{lesson_id} scene#{idx}: next={nxt!r} not found")
            for cidx, ch in enumerate(s.get("choices", []), 1):
                cnxt = ch.get("next")
                if cnxt and cnxt not in scene_ids:
                    errors.append(f"{lesson_id} scene#{idx} choice#{cidx}: next={cnxt!r} not found")

    elif template == "ai_detective":
        suspects = args.get("suspects") or []
        clues = args.get("clues") or []
        candidates = args.get("candidates") or suspects
        s_ids = [s.get("id") for s in suspects if s.get("id")]
        c_ids = [c.get("id") for c in clues if c.get("id")]
        cand_ids = [c.get("id") for c in candidates if c.get("id")]
        if len(s_ids) != len(set(s_ids)):
            errors.append(f"{lesson_id}: ai_detective duplicate suspect id")
        if len(c_ids) != len(set(c_ids)):
            errors.append(f"{lesson_id}: ai_detective duplicate clue id")
        if len(cand_ids) != len(set(cand_ids)):
            errors.append(f"{lesson_id}: ai_detective duplicate candidate id")
        clue_set = set(c_ids)
        for s in suspects:
            for q in s.get("questions") or []:
                qid_clue = str(q.get("clue_id") or "").strip()
                if qid_clue and qid_clue not in clue_set:
                    errors.append(f"{lesson_id}: ai_detective question {q.get('id')!r} references unknown clue_id {qid_clue!r}")
        truth = args.get("secret_truth") or {}
        culprit_id = truth.get("culprit_id")
        if culprit_id not in set(cand_ids):
            errors.append(f"{lesson_id}: ai_detective culprit_id {culprit_id!r} not in candidates {cand_ids}")
        min_clues = args.get("min_clues")
        if min_clues is not None and int(min_clues) > len(clues):
            errors.append(f"{lesson_id}: ai_detective min_clues={min_clues} > len(clues)={len(clues)}")
        bg = str(args.get("background") or "")
        summary = str(truth.get("summary") or "").strip()
        if summary and summary in bg:
            errors.append(f"{lesson_id}: ai_detective background leaks secret_truth.summary")

    elif template == "ai_roleplay_world":
        persona = args.get("persona") or {}
        if not str(persona.get("greeting_speak") or "").strip():
            errors.append(f"{lesson_id}: persona.greeting_speak must be non-empty for voice-first kids mode")
        for idx, g in enumerate(args.get("goals", []), 1):
            if not str(g.get("speak") or "").strip():
                errors.append(f"{lesson_id} goal#{idx}: speak must be non-empty")
        for idx, qr in enumerate(args.get("quick_replies", []), 1):
            if not str(qr.get("speak") or "").strip():
                errors.append(f"{lesson_id} quick_reply#{idx}: speak must be non-empty")
        for idx, ll in enumerate(args.get("lifelines", []), 1):
            if not str(ll.get("speak") or "").strip():
                errors.append(f"{lesson_id} lifeline#{idx}: speak must be non-empty")
        bc = args.get("bill_challenge")
        if isinstance(bc, dict) and bc.get("enabled"):
            if bc.get("mode") == "change" and bc.get("customer_paid", 0) < bc.get("target_amount", 0):
                errors.append(f"{lesson_id}: bill_challenge customer_paid < target_amount")

    elif template == "ai_brain_teaser":
        riddles = args.get("riddles") or []
        if not riddles:
            errors.append(f"{lesson_id}: ai_brain_teaser requires non-empty riddles")
        seen_rids: set[str] = set()
        for idx, r in enumerate(riddles, 1):
            rid = str(r.get("id") or "")
            if rid in seen_rids:
                errors.append(f"{lesson_id} riddle#{idx}: duplicate riddle id {rid!r}")
            seen_rids.add(rid)
            hints = [str(h or "").strip() for h in (r.get("hints") or [])]
            if len(hints) != 3 or len(set(hints)) < 3 or any(not h for h in hints):
                errors.append(f"{lesson_id} riddle#{idx}: hints must contain 3 distinct non-empty strings")
            choices = r.get("choices") or []
            ans_cnt = sum(1 for c in choices if bool(c.get("is_answer")))
            if ans_cnt != 1:
                errors.append(f"{lesson_id} riddle#{idx}: choices must have exactly 1 is_answer=True, got {ans_cnt}")
            cids = [str(c.get("id") or "") for c in choices]
            if len(set(cids)) != len(cids):
                errors.append(f"{lesson_id} riddle#{idx}: duplicate choice ids {cids}")

    elif template == "ai_magic_studio":
        if not str(args.get("intro_speak") or "").strip():
            errors.append(f"{lesson_id}: intro_speak must be non-empty for voice-first kids mode")
        part_ids: set[str] = set()
        for idx, pt in enumerate(args.get("parts", []), 1):
            pid = str(pt.get("id") or "").strip()
            if pid in part_ids:
                errors.append(f"{lesson_id} part#{idx}: duplicate part id {pid!r}")
            part_ids.add(pid)
            if not str(pt.get("speak") or "").strip():
                errors.append(f"{lesson_id} part#{idx}: speak must be non-empty")
        quests = args.get("quests", [])
        if len(quests) < 2:
            errors.append(f"{lesson_id}: quests must have at least 2 adventure challenges")
        for idx, q in enumerate(quests, 1):
            if not str(q.get("speak") or "").strip():
                errors.append(f"{lesson_id} quest#{idx}: speak must be non-empty")
            rec = str(q.get("recommended_part") or "").strip()
            if rec and rec not in part_ids:
                errors.append(f"{lesson_id} quest#{idx}: recommended_part={rec!r} not in parts")

    elif template == "block_maze":
        for idx, raw_lv in enumerate(args.get("levels", []), 1):
            if is_level1b_level(raw_lv):
                try:
                    validate_level1b_level(raw_lv)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{lesson_id} level#{idx}: level1b validator error {e}")
                continue
            try:
                lv = parse_level(raw_lv)
                res = solve_best_program(lv)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{lesson_id} level#{idx}: solver error {e}")
                continue
            if not res["solvable"]:
                errors.append(f"{lesson_id} level#{idx}: unsolvable maze")
            elif not res["within_max"]:
                errors.append(f"{lesson_id} level#{idx}: min_blocks={res['min_blocks']} > max_blocks={lv.max_blocks}")
            elif not res["within_par"]:
                errors.append(f"{lesson_id} level#{idx}: min_blocks={res['min_blocks']} > par_blocks={lv.par_blocks}")

    elif template == "ai_tutor_bot":
        steps = args.get("steps") or []
        if len(steps) != 3:
            errors.append(f"{lesson_id}: ai_tutor_bot requires exactly 3 teaching steps, got {len(steps)}")
        for idx, step in enumerate(steps, 1):
            cards = step.get("cards") or []
            ok_cards = [c for c in cards if c.get("correct") is True]
            if not ok_cards:
                errors.append(f"{lesson_id} step#{idx}: ai_tutor_bot step must have at least 1 correct card")
            if len(ok_cards) == len(cards):
                errors.append(f"{lesson_id} step#{idx}: ai_tutor_bot step must include at least 1 distractor card")
            if not str(step.get("speak_prompt") or "").strip():
                errors.append(f"{lesson_id} step#{idx}: ai_tutor_bot step missing speak_prompt")
            for cidx, card in enumerate(cards, 1):
                if not str(card.get("speak") or "").strip():
                    errors.append(f"{lesson_id} step#{idx} card#{cidx}: missing speak voice text")

    elif template == "classify_lab":
        cat_ids = {c["id"] for c in args.get("categories", [])}
        feat_ids = {f["id"] for f in args.get("features", [])}
        for group_name in ("train", "test"):
            for idx, s in enumerate(args.get(group_name, []), 1):
                if s["label"] not in cat_ids:
                    errors.append(f"{lesson_id} {group_name}#{idx}: label {s['label']!r} not in categories")
                feats = s["features"]
                keys = feats if isinstance(feats, list) else list(feats.keys())
                for f in keys:
                    if f not in feat_ids:
                        errors.append(f"{lesson_id} {group_name}#{idx}: feature {f!r} not in features")

    elif template == "life_math_studio":
        def _can_make_amount(target: int, denoms: list[int], max_coins: int = 18) -> bool:
            if target <= 0 or not denoms:
                return False
            inf = max_coins + 1
            dp = [inf] * (target + 1)
            dp[0] = 0
            for d in denoms:
                if d <= 0:
                    continue
                for v in range(d, target + 1):
                    if dp[v - d] + 1 < dp[v]:
                        dp[v] = dp[v - d] + 1
            return dp[target] <= max_coins

        mode = args.get("mode")
        for idx, r in enumerate(args.get("rounds", []), 1):
            rt = r.get("type")
            if mode == "shapes_3d":
                if rt == "lab_roll_stack":
                    shapes_set = set(r.get("shapes", []))
                    exp_set = set(r.get("expected", []))
                    if not exp_set.issubset(shapes_set):
                        errors.append(f"{lesson_id} round#{idx}: expected {sorted(exp_set)} not subset of shapes {sorted(shapes_set)}")
                    exp_kind = r.get("experiment")
                    if exp_kind == "roll":
                        phys = shapes_set & {"cylinder", "sphere"}
                    elif exp_kind == "stack":
                        phys = shapes_set & {"cube", "cuboid", "cylinder"}
                    else:
                        phys = shapes_set & {"sphere"}
                    if exp_set != phys:
                        errors.append(f"{lesson_id} round#{idx}: physics mismatch for experiment={exp_kind!r}, expected={sorted(exp_set)} != {sorted(phys)}")
                elif rt == "real_match":
                    oids = [o["id"] for o in r.get("objects", [])]
                    if len(oids) != len(set(oids)):
                        errors.append(f"{lesson_id} round#{idx}: duplicate object id in real_match")
                elif rt == "castle_count":
                    cnt = sum(1 for b in r.get("blocks", []) if b.get("shape") == r.get("target_shape"))
                    if cnt not in r.get("choices", []):
                        errors.append(f"{lesson_id} round#{idx}: castle_count answer={cnt} not in choices={r.get('choices')}")
            elif mode == "clock":
                if rt == "elapsed_time":
                    start_m = ((r["start_hour"] % 12) * 60 + r["start_minute"]) % 720
                    target_m = ((r["target_hour"] % 12) * 60 + r["target_minute"]) % 720
                    if (start_m + r["add_minutes"]) % 720 != target_m:
                        errors.append(
                            f"{lesson_id} round#{idx}: elapsed_time mismatch "
                            f"{r['start_hour']}:{r['start_minute']:02d} + {r['add_minutes']}m != {r['target_hour']}:{r['target_minute']:02d}"
                        )
                elif rt == "read_clock":
                    fmt = f"{r['target_hour']}:{r['target_minute']:02d}"
                    if fmt not in r.get("options", []):
                        errors.append(f"{lesson_id} round#{idx}: read_clock target {fmt!r} not in options={r.get('options')}")
            elif mode == "money":
                denoms = list(r.get("available_denoms", []))
                if rt == "pay_exact":
                    total = sum(it["price_jiao"] for it in r.get("items", []))
                    if not _can_make_amount(total, denoms):
                        errors.append(f"{lesson_id} round#{idx}: pay_exact total={total} not constructible from {denoms}")
                elif rt == "make_change":
                    total = sum(it["price_jiao"] for it in r.get("items", []))
                    paid = r["paid_jiao"]
                    if paid <= total:
                        errors.append(f"{lesson_id} round#{idx}: make_change paid_jiao={paid} <= total={total}")
                    elif not _can_make_amount(paid - total, denoms):
                        errors.append(f"{lesson_id} round#{idx}: make_change change={paid - total} not constructible from {denoms}")
                elif rt == "exchange":
                    src = r["source_jiao"]
                    if src in denoms:
                        errors.append(f"{lesson_id} round#{idx}: exchange source_jiao={src} should not appear in available_denoms")
                    if not _can_make_amount(src, denoms):
                        errors.append(f"{lesson_id} round#{idx}: exchange source_jiao={src} not constructible from {denoms}")
            elif mode == "ruler":
                if rt == "measure_cm":
                    if r["length_cm"] not in r.get("choices", []):
                        errors.append(f"{lesson_id} round#{idx}: measure_cm length_cm={r['length_cm']} not in choices={r.get('choices')}")
                    if r.get("align_zero") is False:
                        fstart = int(r.get("fixed_start_cm") or 0)
                        if fstart < 1 or fstart + r["length_cm"] > 15:
                            errors.append(f"{lesson_id} round#{idx}: broken ruler fixed_start_cm={fstart} + length={r['length_cm']} out of [1..15]")
                elif rt == "unit_convert":
                    if r["answer"] not in r.get("options", []):
                        errors.append(f"{lesson_id} round#{idx}: unit_convert answer {r['answer']!r} not in options={r.get('options')}")

    elif template == "poetry_garden":
        mode = args.get("mode")
        punct_chars = set("，。！？、；：,.!?;:（）()《》“”‘’\"' \t\n")
        for idx, r in enumerate(args.get("rounds", []), 1):
            rt = r.get("type")
            if mode == "poem_canvas":
                if rt == "imagery_explore":
                    lines = r.get("lines") or []
                    hs_ids: set[str] = set()
                    for hs in r.get("hotspots") or []:
                        hid = str(hs.get("id") or "")
                        if hid in hs_ids:
                            errors.append(f"{lesson_id} round#{idx}: duplicate hotspot id {hid!r}")
                        hs_ids.add(hid)
                        li = int(hs.get("line_index", -1))
                        if li < 0 or li >= len(lines):
                            errors.append(f"{lesson_id} round#{idx}: hotspot {hid!r} line_index={li} out of range [0..{len(lines) - 1}]")
                elif rt == "line_puzzle":
                    chunks = list(r.get("chunks") or [])
                    distractors = list(r.get("distractors") or [])
                    overlap = set(chunks) & set(distractors)
                    if overlap:
                        errors.append(f"{lesson_id} round#{idx}: line_puzzle distractors overlap chunks: {sorted(overlap)}")
                elif rt == "feihua_eye":
                    if r.get("answer") not in (r.get("options") or []):
                        errors.append(f"{lesson_id} round#{idx}: feihua_eye answer {r.get('answer')!r} not in options={r.get('options')}")
            elif mode == "idiom_theater":
                if rt == "fable_story":
                    if r.get("answer") not in (r.get("options") or []):
                        errors.append(f"{lesson_id} round#{idx}: fable_story answer {r.get('answer')!r} not in options={r.get('options')}")
                elif rt == "word_origin_match":
                    pairs = r.get("pairs") or []
                    pids = [p.get("id") for p in pairs]
                    if len(pids) != len(set(pids)):
                        errors.append(f"{lesson_id} round#{idx}: duplicate pair id in word_origin_match")
                    lefts = [p.get("left") for p in pairs]
                    rights = [p.get("right") for p in pairs]
                    if len(lefts) != len(set(lefts)) or len(rights) != len(set(rights)):
                        errors.append(f"{lesson_id} round#{idx}: duplicate left/right text in word_origin_match")
            elif mode == "bamboo_scroll":
                if rt == "slash_break":
                    raw = str(r.get("raw_text") or "")
                    if any(ch in punct_chars for ch in raw):
                        errors.append(f"{lesson_id} round#{idx}: slash_break raw_text contains punctuation: {raw!r}")
                    breaks = list(r.get("breaks") or [])
                    if len(breaks) != len(set(breaks)):
                        errors.append(f"{lesson_id} round#{idx}: slash_break duplicate break positions {breaks}")
                    for b in breaks:
                        if not isinstance(b, int) or b < 1 or b >= len(raw):
                            errors.append(f"{lesson_id} round#{idx}: slash_break index {b} out of range [1..{len(raw) - 1}]")
                    stripped_punc = "".join(ch for ch in str(r.get("punctuated") or "") if ch not in punct_chars)
                    if stripped_punc != raw:
                        errors.append(f"{lesson_id} round#{idx}: slash_break punctuated text mismatch raw_text ({stripped_punc!r} != {raw!r})")
                elif rt == "gloss_pair":
                    excerpt = str(r.get("excerpt") or "")
                    pairs = r.get("pairs") or []
                    pids = [p.get("id") for p in pairs]
                    if len(pids) != len(set(pids)):
                        errors.append(f"{lesson_id} round#{idx}: duplicate pair id in gloss_pair")
                    for p in pairs:
                        w = str(p.get("word") or "")
                        if w and w not in excerpt:
                            errors.append(f"{lesson_id} round#{idx}: gloss_pair word {w!r} not found in excerpt")
                elif rt == "meaning_quest":
                    if r.get("answer") not in (r.get("options") or []):
                        errors.append(f"{lesson_id} round#{idx}: meaning_quest answer {r.get('answer')!r} not in options={r.get('options')}")

    elif template == "english_phonics_lab":
        mode = str(args.get("mode") or "")
        if mode == "letter_sounds":
            for e in validate_letter_sounds_args(args):
                errors.append(f"{lesson_id}: {e}")
        elif mode == "cvc_train":
            rounds = args.get("cvc_rounds") or []
            if not rounds:
                errors.append(f"{lesson_id}: english_phonics_lab mode=cvc_train requires non-empty cvc_rounds")
            for idx, r in enumerate(rounds, 1):
                for e in validate_cvc_round(r):
                    errors.append(f"{lesson_id} cvc_round#{idx}: {e}")
        elif mode == "magic_e":
            rounds = args.get("magic_rounds") or []
            if not rounds:
                errors.append(f"{lesson_id}: english_phonics_lab mode=magic_e requires non-empty magic_rounds")
            for idx, r in enumerate(rounds, 1):
                for e in validate_magic_e_round(r):
                    errors.append(f"{lesson_id} magic_round#{idx}: {e}")
        elif mode == "sight_words":
            rounds = args.get("sight_rounds") or []
            if not rounds:
                errors.append(f"{lesson_id}: english_phonics_lab mode=sight_words requires non-empty sight_rounds")
            for idx, r in enumerate(rounds, 1):
                for e in validate_sight_round(r):
                    errors.append(f"{lesson_id} sight_round#{idx}: {e}")
        else:
            errors.append(f"{lesson_id}: english_phonics_lab unknown mode {mode!r}")

    elif template == "sentence_builder":
        mode = str(args.get("mode") or "")
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: sentence_builder requires non-empty rounds")
        for idx, r in enumerate(rounds, 1):
            rt = str(r.get("type") or "")
            if mode == "train_compose":
                chunks = r.get("chunks") or []
                distractors = r.get("distractors") or []
                cids = [c.get("id") for c in chunks]
                dids = [d.get("id") for d in distractors]
                if len(cids) != len(set(cids)):
                    errors.append(f"{lesson_id} round#{idx}: train_compose duplicate chunk ids {cids}")
                overlap = set(cids) & set(dids)
                if overlap:
                    errors.append(f"{lesson_id} round#{idx}: train_compose distractor ids overlap chunks: {sorted(overlap)}")
                built = "".join(str(c.get("text") or "") for c in chunks) + str(r.get("end_punct") or "")
                target = str(r.get("target_sentence") or "")
                if built != target:
                    errors.append(
                        f"{lesson_id} round#{idx}: train_compose target_sentence mismatch ({built!r} != {target!r})"
                    )
                for oi, order in enumerate(r.get("accepted_orders") or [], 1):
                    if set(order) != set(cids) or len(order) != len(cids):
                        errors.append(
                            f"{lesson_id} round#{idx}: train_compose accepted_orders#{oi} {order} does not match chunk ids {cids}"
                        )
            elif mode == "punctuation_signal":
                segments = r.get("segments") or []
                answers = r.get("answers") or []
                palette = r.get("palette") or []
                if len(segments) != len(answers) + 1:
                    errors.append(
                        f"{lesson_id} round#{idx}: punctuation_signal len(segments)={len(segments)} != len(answers)+1={len(answers) + 1}"
                    )
                for ans in answers:
                    if ans not in palette:
                        errors.append(
                            f"{lesson_id} round#{idx}: punctuation_signal answer {ans!r} not in palette={palette}"
                        )
                if len(segments) == len(answers) + 1:
                    built = "".join(
                        str(segments[i]) + (str(answers[i]) if i < len(answers) else "")
                        for i in range(len(segments))
                    )
                    full = str(r.get("full_sentence") or "")
                    if built != full:
                        errors.append(
                            f"{lesson_id} round#{idx}: punctuation_signal full_sentence mismatch ({built!r} != {full!r})"
                        )
            elif mode == "track_switch":
                if rt == "transform_switch":
                    switches = r.get("switches") or []
                    sids = [s.get("id") for s in switches]
                    if len(sids) != len(set(sids)):
                        errors.append(f"{lesson_id} round#{idx}: transform_switch duplicate switch ids {sids}")
                    if r.get("correct_switch") not in sids:
                        errors.append(
                            f"{lesson_id} round#{idx}: transform_switch correct_switch {r.get('correct_switch')!r} not in {sids}"
                        )
                    chunks = r.get("chunks") or []
                    distractors = r.get("distractors") or []
                    cids = [c.get("id") for c in chunks]
                    dids = [d.get("id") for d in distractors]
                    if len(cids) != len(set(cids)):
                        errors.append(f"{lesson_id} round#{idx}: transform_switch duplicate chunk ids {cids}")
                    if set(cids) & set(dids):
                        errors.append(f"{lesson_id} round#{idx}: transform_switch distractor ids overlap chunks")
                    built = "".join(str(c.get("text") or "") for c in chunks) + str(r.get("end_punct") or "")
                    target = str(r.get("target_sentence") or "")
                    if built != target:
                        errors.append(
                            f"{lesson_id} round#{idx}: transform_switch target_sentence mismatch ({built!r} != {target!r})"
                        )
                elif rt == "conjunction_bridge":
                    segs = r.get("segments") or []
                    pair = r.get("correct_pair") or []
                    opt1 = r.get("options_first") or []
                    opt2 = r.get("options_second") or []
                    if len(segs) != 3 or len(pair) != 2:
                        errors.append(f"{lesson_id} round#{idx}: conjunction_bridge requires 3 segments and 2 correct_pair items")
                    else:
                        if pair[0] not in opt1:
                            errors.append(f"{lesson_id} round#{idx}: conjunction_bridge first {pair[0]!r} not in options_first={opt1}")
                        if pair[1] not in opt2:
                            errors.append(f"{lesson_id} round#{idx}: conjunction_bridge second {pair[1]!r} not in options_second={opt2}")
                        built = f"{segs[0]}{pair[0]}{segs[1]}{pair[1]}{segs[2]}"
                        full = str(r.get("full_sentence") or "")
                        if built != full:
                            errors.append(
                                f"{lesson_id} round#{idx}: conjunction_bridge full_sentence mismatch ({built!r} != {full!r})"
                            )
            elif mode == "sentence_clinic":
                tokens = list(r.get("tokens") or [])
                healed = str(r.get("healed_sentence") or "")
                n_tok = len(tokens)
                if rt == "delete":
                    ti = r.get("target_index")
                    acc = list(r.get("accepted_indices") or ([ti] if isinstance(ti, int) else []))
                    if not isinstance(ti, int) or ti < 0 or ti >= n_tok:
                        errors.append(f"{lesson_id} round#{idx}: clinic delete target_index {ti} out of range [0..{n_tok - 1}]")
                    else:
                        if ti not in acc:
                            errors.append(f"{lesson_id} round#{idx}: clinic delete target_index {ti} not in accepted_indices={acc}")
                        for ai in acc:
                            if not isinstance(ai, int) or ai < 0 or ai >= n_tok:
                                errors.append(f"{lesson_id} round#{idx}: clinic delete accepted index {ai} out of range")
                        built = "".join(tok for i, tok in enumerate(tokens) if i != ti)
                        if built != healed:
                            errors.append(
                                f"{lesson_id} round#{idx}: clinic delete healed_sentence mismatch ({built!r} != {healed!r})"
                            )
                elif rt == "replace":
                    ti = r.get("target_index")
                    rep = str(r.get("replacement") or "")
                    opts = r.get("replacement_options") or []
                    if not isinstance(ti, int) or ti < 0 or ti >= n_tok:
                        errors.append(f"{lesson_id} round#{idx}: clinic replace target_index {ti} out of range [0..{n_tok - 1}]")
                    else:
                        if rep not in opts:
                            errors.append(f"{lesson_id} round#{idx}: clinic replace replacement {rep!r} not in replacement_options={opts}")
                        if rep == tokens[ti]:
                            errors.append(f"{lesson_id} round#{idx}: clinic replace replacement {rep!r} equals original token")
                        patched = tokens[:]
                        patched[ti] = rep
                        built = "".join(patched)
                        if built != healed:
                            errors.append(
                                f"{lesson_id} round#{idx}: clinic replace healed_sentence mismatch ({built!r} != {healed!r})"
                            )
                elif rt == "insert":
                    ii = r.get("insert_index")
                    iw = str(r.get("insert_word") or "")
                    opts = r.get("insert_options") or []
                    if not isinstance(ii, int) or ii < 0 or ii > n_tok:
                        errors.append(f"{lesson_id} round#{idx}: clinic insert insert_index {ii} out of range [0..{n_tok}]")
                    else:
                        if iw not in opts:
                            errors.append(f"{lesson_id} round#{idx}: clinic insert word {iw!r} not in insert_options={opts}")
                        patched = tokens[:]
                        patched.insert(ii, iw)
                        built = "".join(patched)
                        if built != healed:
                            errors.append(
                                f"{lesson_id} round#{idx}: clinic insert healed_sentence mismatch ({built!r} != {healed!r})"
                            )
                elif rt == "swap":
                    pair = r.get("swap_indices") or []
                    if len(pair) != 2 or not all(isinstance(x, int) and 0 <= x < n_tok for x in pair) or pair[0] == pair[1]:
                        errors.append(f"{lesson_id} round#{idx}: clinic swap invalid swap_indices={pair}")
                    else:
                        patched = tokens[:]
                        patched[pair[0]], patched[pair[1]] = patched[pair[1]], patched[pair[0]]
                        built = "".join(patched)
                        if built != healed:
                            errors.append(
                                f"{lesson_id} round#{idx}: clinic swap healed_sentence mismatch ({built!r} != {healed!r})"
                            )
            else:
                errors.append(f"{lesson_id}: sentence_builder unknown mode {mode!r}")

    elif template == "idiom_vocab_arena":
        mode = str(args.get("mode") or "")
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: idiom_vocab_arena requires non-empty rounds")
        for idx, r in enumerate(rounds, 1):
            rt = str(r.get("type") or "")
            if mode == "pinyin_dict":
                if rt != "pinyin_lookup":
                    errors.append(f"{lesson_id} round#{idx}: pinyin_dict requires type='pinyin_lookup', got {rt!r}")
                    continue
                ch = str(r.get("target_char") or "")
                word = str(r.get("word") or "")
                sent = str(r.get("context_sentence") or "")
                letter = str(r.get("phonetic_letter") or "")
                syllable = str(r.get("syllable") or "")
                letter_opts = r.get("letter_options") or []
                syl_opts = r.get("syllable_options") or []
                tpage = r.get("target_page")
                if ch and ch not in word:
                    errors.append(f"{lesson_id} round#{idx}: pinyin_dict target_char {ch!r} not in word {word!r}")
                if ch and ch not in sent:
                    errors.append(f"{lesson_id} round#{idx}: pinyin_dict target_char {ch!r} not in context_sentence")
                if letter not in letter_opts:
                    errors.append(f"{lesson_id} round#{idx}: pinyin_dict phonetic_letter {letter!r} not in letter_options={letter_opts}")
                if syllable and syllable[0].upper() != letter:
                    errors.append(
                        f"{lesson_id} round#{idx}: pinyin_dict syllable {syllable!r} does not start with phonetic_letter {letter!r}"
                    )
                matched_syl = [s for s in syl_opts if s.get("syllable") == syllable]
                if not matched_syl:
                    errors.append(f"{lesson_id} round#{idx}: pinyin_dict syllable {syllable!r} not in syllable_options")
                elif matched_syl[0].get("page") != tpage:
                    errors.append(
                        f"{lesson_id} round#{idx}: pinyin_dict target_page={tpage} != syllable option page={matched_syl[0].get('page')}"
                    )
                mids = [m.get("id") for m in (r.get("meanings") or [])]
                if len(mids) != len(set(mids)):
                    errors.append(f"{lesson_id} round#{idx}: pinyin_dict duplicate meaning ids {mids}")
                if r.get("correct_meaning_id") not in mids:
                    errors.append(
                        f"{lesson_id} round#{idx}: pinyin_dict correct_meaning_id {r.get('correct_meaning_id')!r} not in {mids}"
                    )

            elif mode == "radical_dict":
                if rt != "radical_lookup":
                    errors.append(f"{lesson_id} round#{idx}: radical_dict requires type='radical_lookup', got {rt!r}")
                    continue
                ch = str(r.get("target_char") or "")
                word = str(r.get("word") or "")
                sent = str(r.get("context_sentence") or "")
                rad = str(r.get("radical") or "")
                rad_opts = r.get("radical_options") or []
                rad_strokes = int(r.get("radical_strokes") or 0)
                rem_strokes = int(r.get("remaining_strokes") or 0)
                tot_strokes = int(r.get("total_strokes") or 0)
                stroke_choices = r.get("stroke_choices") or []
                entries = r.get("index_entries") or []
                if ch and ch not in word:
                    errors.append(f"{lesson_id} round#{idx}: radical_dict target_char {ch!r} not in word {word!r}")
                if ch and ch not in sent:
                    errors.append(f"{lesson_id} round#{idx}: radical_dict target_char {ch!r} not in context_sentence")
                matched_rad = [o for o in rad_opts if o.get("radical") == rad]
                if not matched_rad:
                    errors.append(f"{lesson_id} round#{idx}: radical_dict radical {rad!r} not in radical_options")
                elif int(matched_rad[0].get("strokes") or 0) != rad_strokes:
                    errors.append(
                        f"{lesson_id} round#{idx}: radical_dict radical_strokes={rad_strokes} != option strokes={matched_rad[0].get('strokes')}"
                    )
                if rad_strokes + rem_strokes != tot_strokes:
                    errors.append(
                        f"{lesson_id} round#{idx}: radical_dict strokes mismatch ({rad_strokes}+{rem_strokes} != {tot_strokes})"
                    )
                if rem_strokes not in stroke_choices:
                    errors.append(
                        f"{lesson_id} round#{idx}: radical_dict remaining_strokes={rem_strokes} not in stroke_choices={stroke_choices}"
                    )
                matched_entry = [e for e in entries if e.get("char") == ch]
                if not matched_entry:
                    errors.append(f"{lesson_id} round#{idx}: radical_dict target_char {ch!r} not in index_entries")
                elif int(matched_entry[0].get("strokes") or -1) != rem_strokes:
                    errors.append(
                        f"{lesson_id} round#{idx}: radical_dict index_entry strokes={matched_entry[0].get('strokes')} != remaining_strokes={rem_strokes}"
                    )
                mids = [m.get("id") for m in (r.get("meanings") or [])]
                if len(mids) != len(set(mids)):
                    errors.append(f"{lesson_id} round#{idx}: radical_dict duplicate meaning ids {mids}")
                if r.get("correct_meaning_id") not in mids:
                    errors.append(
                        f"{lesson_id} round#{idx}: radical_dict correct_meaning_id {r.get('correct_meaning_id')!r} not in {mids}"
                    )

            elif mode == "polyphone_theater":
                if rt != "polyphone_switch":
                    errors.append(f"{lesson_id} round#{idx}: polyphone_theater requires type='polyphone_switch', got {rt!r}")
                    continue
                ch = str(r.get("target_char") or "")
                readings = r.get("readings") or []
                rids = [x.get("id") for x in readings]
                pinyins = [x.get("pinyin") for x in readings]
                if len(rids) != len(set(rids)):
                    errors.append(f"{lesson_id} round#{idx}: polyphone_theater duplicate reading ids {rids}")
                if len(pinyins) != len(set(pinyins)):
                    errors.append(f"{lesson_id} round#{idx}: polyphone_theater duplicate reading pinyins {pinyins}")
                scenes = r.get("scenes") or []
                sids = [s.get("id") for s in scenes]
                if len(sids) != len(set(sids)):
                    errors.append(f"{lesson_id} round#{idx}: polyphone_theater duplicate scene ids {sids}")
                used_readings = set()
                for sidx, sc in enumerate(scenes, 1):
                    crid = sc.get("correct_reading_id")
                    if crid not in rids:
                        errors.append(
                            f"{lesson_id} round#{idx} scene#{sidx}: correct_reading_id {crid!r} not in readings {rids}"
                        )
                    else:
                        used_readings.add(crid)
                    if ch and ch not in str(sc.get("word") or ""):
                        errors.append(f"{lesson_id} round#{idx} scene#{sidx}: target_char {ch!r} not in word")
                    if ch and ch not in str(sc.get("sentence") or ""):
                        errors.append(f"{lesson_id} round#{idx} scene#{sidx}: target_char {ch!r} not in sentence")
                if len(used_readings) < 2:
                    errors.append(f"{lesson_id} round#{idx}: polyphone_theater scenes must cover at least 2 distinct readings")

            elif mode == "vocab_idiom_arena":
                if rt == "antonym_scale":
                    pairs = r.get("pairs") or []
                    pids = [p.get("id") for p in pairs]
                    lefts = [p.get("left") for p in pairs]
                    rights = [p.get("right") for p in pairs]
                    if len(pids) != len(set(pids)):
                        errors.append(f"{lesson_id} round#{idx}: antonym_scale duplicate pair ids {pids}")
                    if len(lefts) != len(set(lefts)):
                        errors.append(f"{lesson_id} round#{idx}: antonym_scale duplicate left words {lefts}")
                    if len(rights) != len(set(rights)):
                        errors.append(f"{lesson_id} round#{idx}: antonym_scale duplicate right words {rights}")
                elif rt == "idiom_chain":
                    start = r.get("start_idiom") or {}
                    prev_text = str(start.get("text") or "")
                    steps = r.get("steps") or []
                    for sidx, st in enumerate(steps, 1):
                        ans = str(st.get("answer") or "")
                        opts = st.get("options") or []
                        if ans not in opts:
                            errors.append(f"{lesson_id} round#{idx} step#{sidx}: idiom_chain answer {ans!r} not in options={opts}")
                        if prev_text and ans and ans[0] != prev_text[-1]:
                            errors.append(
                                f"{lesson_id} round#{idx} step#{sidx}: idiom_chain broken link ({prev_text!r} -> {ans!r})"
                            )
                        prev_text = ans
                elif rt == "context_arena":
                    before = str(r.get("sentence_before") or "")
                    after = str(r.get("sentence_after") or "")
                    ans = str(r.get("answer") or "")
                    full = str(r.get("full_sentence") or "")
                    opts = r.get("options") or []
                    opt_texts = [o.get("text") for o in opts]
                    if len(opt_texts) != len(set(opt_texts)):
                        errors.append(f"{lesson_id} round#{idx}: context_arena duplicate option texts {opt_texts}")
                    matched_opt = [o for o in opts if o.get("text") == ans]
                    if not matched_opt:
                        errors.append(f"{lesson_id} round#{idx}: context_arena answer {ans!r} not in options")
                    built = f"{before}{ans}{after}"
                    if built != full:
                        errors.append(
                            f"{lesson_id} round#{idx}: context_arena full_sentence mismatch ({built!r} != {full!r})"
                        )
                    if r.get("check_tone"):
                        ct = r.get("correct_tone")
                        if not ct:
                            errors.append(f"{lesson_id} round#{idx}: context_arena check_tone=true requires correct_tone")
                        elif matched_opt and matched_opt[0].get("tone") != ct:
                            errors.append(
                                f"{lesson_id} round#{idx}: context_arena correct_tone={ct!r} != answer option tone={matched_opt[0].get('tone')!r}"
                            )
                else:
                    errors.append(f"{lesson_id} round#{idx}: vocab_idiom_arena unsupported round type {rt!r}")
            else:
                errors.append(f"{lesson_id}: idiom_vocab_arena unknown mode {mode!r}")

    elif template == "word_problem_atelier":
        mode = str(args.get("mode") or "")
        if mode not in WPA_MODES:
            errors.append(f"{lesson_id}: word_problem_atelier unknown mode {mode!r}")
            return
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: word_problem_atelier requires non-empty rounds")
            return
        for idx, r in enumerate(rounds, 1):
            errors.extend(validate_word_problem_round(lesson_id, idx, mode, r))

    elif template == "math_lab_g35":
        mode = str(args.get("mode") or "")
        if mode not in MLG_MODES:
            errors.append(f"{lesson_id}: math_lab_g35 unknown mode {mode!r}")
            return
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: math_lab_g35 requires non-empty rounds")
            return
        for idx, r in enumerate(rounds, 1):
            errors.extend(validate_math_lab_round(lesson_id, idx, mode, r))

    elif template == "english_reader":
        for err in validate_english_reader_args(args):
            errors.append(f"{lesson_id}: {err}")

    elif template == "reading_detective":
        mode = str(args.get("mode") or "")
        if mode not in RD_MODES:
            errors.append(f"{lesson_id}: reading_detective unknown mode {mode!r}")
            return
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: reading_detective requires non-empty rounds")
            return
        for idx, r in enumerate(rounds, 1):
            errors.extend(validate_reading_detective_round(lesson_id, idx, mode, r))


    elif template == "geometry_sandbox":
        mode = str(args.get("mode") or "")
        if mode not in GS_MODES:
            errors.append(f"{lesson_id}: geometry_sandbox unknown mode {mode!r}")
            return
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: geometry_sandbox requires non-empty rounds")
            return
        for idx, r in enumerate(rounds, 1):
            errors.extend(validate_geometry_sandbox_round(lesson_id, idx, mode, r))

    elif template == "data_chart_lab":
        mode = str(args.get("mode") or "")
        if mode not in DCL_MODES:
            errors.append(f"{lesson_id}: data_chart_lab unknown mode {mode!r}")
            return
        rounds = args.get("rounds") or []
        if not rounds:
            errors.append(f"{lesson_id}: data_chart_lab requires non-empty rounds")
            return
        for idx, r in enumerate(rounds, 1):
            errors.extend(validate_data_chart_lab_round(lesson_id, idx, mode, r))

    elif template == "science_lab":
        if str(args.get("lab") or "") in LIFE_EARTH_LABS:
            errors.extend(validate_life_earth_lab_args(lesson_id, args))
        else:
            errors.extend(validate_physics_lab_args(lesson_id, args))

def validate_course_pack(
    pack_data: dict[str, Any],
    pack_dir: Path | None = None,
    *,
    schemas_dir: Path = SCHEMAS_DIR,
    expected_hanzi: list[str] | None = None,
    check_assets: bool = True,
) -> dict[str, Any]:
    """全量校验课程包结构、JSON Schema、模板语义、迷宫可解性、资产路径与汉字覆盖。"""
    errors: list[str] = []
    pack_id = str(pack_data.get("pack_id") or "")
    if not PACK_ID_RE.match(pack_id):
        errors.append(f"illegal pack_id: {pack_id!r}")

    try:
        Pack.model_validate(pack_data)
    except Exception as e:  # noqa: BLE001
        errors.append(f"Pack pydantic validation failed: {e}")

    schemas = load_schemas(schemas_dir)
    covered_hanzi: set[str] = set()
    template_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    lesson_count = 0

    for w in pack_data.get("weeks", []):
        for les in w.get("lessons", []):
            lesson_count += 1
            lid = str(les.get("id") or "<missing-id>")
            kind = str(les.get("kind") or "")
            kind_counts[kind] = kind_counts.get(kind, 0) + 1
            for ch in les.get("hanzi") or []:
                covered_hanzi.add(str(ch))

            if les.get("meta") is not None:
                try:
                    m_obj = LessonMeta.model_validate(les["meta"])
                    for merr in validate_meta_against_catalog(m_obj, load_knowledge_catalog()):
                        errors.append(f"{lid} meta: {merr}")
                except Exception as me:  # noqa: BLE001
                    errors.append(f"{lid} meta invalid: {me}")

            if kind == "template":
                tpl = str(les.get("template") or "")
                template_counts[tpl] = template_counts.get(tpl, 0) + 1
                schema = schemas.get(tpl)
                if schema is None:
                    errors.append(f"{lid}: unknown template schema {tpl!r}")
                else:
                    args = les.get("args") or {}
                    try:
                        jsonschema.validate(args, schema)
                    except jsonschema.ValidationError as ve:
                        errors.append(f"{lid} ({tpl}) schema error: {ve.message} at {list(ve.path)}")
                    else:
                        _check_template_semantics(lid, tpl, args, errors)
            elif kind in ("image", "video") and check_assets and pack_dir is not None:
                src = les.get("src") or ""
                placeholder = bool(les.get("placeholder", False))
                try:
                    resolved = _safe_rel_path(pack_dir, src)
                except ValueError as ve:
                    errors.append(f"{lid}: {ve}")
                else:
                    if resolved is not None and not placeholder and not resolved.is_file():
                        errors.append(f"{lid}: missing asset {src!r}")

            audio_url = les.get("audio_url")
            if audio_url and check_assets and pack_dir is not None:
                try:
                    resolved_audio = _safe_rel_path(pack_dir, str(audio_url))
                except ValueError as ve:
                    errors.append(f"{lid}: {ve}")
                else:
                    if resolved_audio is not None and not resolved_audio.is_file():
                        errors.append(f"{lid}: missing audio_url {audio_url!r}")

    if expected_hanzi:
        missing = [ch for ch in expected_hanzi if ch not in covered_hanzi]
        if missing:
            errors.append(f"missing {len(missing)} expected hanzi: {''.join(missing)}")

    if errors:
        raise ValidationFailure(errors)

    return {
        "pack_id": pack_id,
        "weeks": len(pack_data.get("weeks", [])),
        "lessons": lesson_count,
        "kinds": kind_counts,
        "templates": template_counts,
        "hanzi_count": len(covered_hanzi),
    }
