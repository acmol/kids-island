"""分级英语互动绘本馆确定性校验器（目标 #844 / #790 G-P1-05）。

职责：
1. 严格校核 G1–G5 分级码：RAZ 级别（D–U）、蓝思值（Lexile）、新课标层级与词汇卡片模式（低段图词 / 高段英英微释义）。
2. 校核绘本页面、句段与核心词表一致性：每页至少 1 句、核心词必须可查到且真实出现于对应英文句中（支持常见词形变化）。
3. 校核 3 类情景互动微任务完备性与答案唯一性：
   - scene_fill（词句拼图填空触发插画动效）
   - story_match（听音/读句找图）或 story_order（剧情卡片排序）
   - speak_echo（开口跟读 + 静默点选兜底）
4. 拦截脚本/内联事件等危险片段，杜绝 XSS 注入进入绘本 JSON。
"""
from __future__ import annotations

import re
from typing import Any

VALID_THEMES = ("meadow", "ocean", "forest", "night")
VALID_GENRES = ("fiction", "nonfiction")
VALID_VOCAB_TIERS = ("picture", "definition")
VALID_SCENES = (
    "park_picnic",
    "school_classroom",
    "animal_forest",
    "ocean_reef",
    "rainy_garden",
    "space_rocket",
    "city_bus",
    "kitchen_bake",
    "science_lab",
    "solar_energy",
    "ancient_fossil",
    "eco_earth",
    "mountain_camp",
    "bridge_city",
)
VALID_EFFECTS = (
    "sun_glow",
    "rain_drop",
    "sprout_grow",
    "rocket_launch",
    "star_burst",
    "wave_dance",
    "lightbulb_on",
    "wing_fly",
)

# G1–G5 分级映射表（对标 RAZ D–U、蓝思 Lexile 区间与 2022 课标层级）
GRADE_SPECS: dict[str, dict[str, Any]] = {
    "G1": {
        "raz_levels": ("D", "E", "F"),
        "lexile_range": (140, 360),
        "vocab_tier": "picture",
        "curriculum_hint": "预备级",
    },
    "G2": {
        "raz_levels": ("G", "H", "I"),
        "lexile_range": (300, 520),
        "vocab_tier": "picture",
        "curriculum_hint": "预备级",
    },
    "G3": {
        "raz_levels": ("J", "K", "L", "M"),
        "lexile_range": (400, 620),
        "vocab_tier": "definition",
        "curriculum_hint": "课标一级",
    },
    "G4": {
        "raz_levels": ("N", "O", "P", "Q"),
        "lexile_range": (540, 760),
        "vocab_tier": "definition",
        "curriculum_hint": "课标一级",
    },
    "G5": {
        "raz_levels": ("R", "S", "T", "U"),
        "lexile_range": (700, 960),
        "vocab_tier": "definition",
        "curriculum_hint": "课标二级",
    },
}

LEXILE_RE = re.compile(r"^(\d{3})L$")
WORD_TOKEN_RE = re.compile(r"[A-Za-z]+(?:['-][A-Za-z]+)*")
UNSAFE_TEXT_RE = re.compile(
    r"(<\s*script|</\s*script|javascript\s*:|\bon(?:error|load|click|mouseover)\s*=)",
    re.IGNORECASE,
)


def _norm_word(word: str) -> str:
    return re.sub(r"[^a-z'-]", "", str(word or "").strip().lower())


def _stem_variants(word: str) -> set[str]:
    """生成英文常见屈折变化（复数/三单/过去式/进行时/比较级），便于准确匹配词表与句中词形。"""
    w = _norm_word(word)
    if not w:
        return set()
    out = {w, f"{w}s", f"{w}es", f"{w}ed", f"{w}d", f"{w}ing", f"{w}er", f"{w}est"}
    if w.endswith("y") and len(w) > 2:
        out.update({w[:-1] + "ies", w[:-1] + "ied", w[:-1] + "ier", w[:-1] + "iest"})
    if w.endswith("e") and len(w) > 2:
        out.update({w[:-1] + "ing", w + "d", w + "r", w + "st"})
    if w.endswith("s") and len(w) > 3:
        out.add(w[:-1])
    if w.endswith("es") and len(w) > 4:
        out.add(w[:-2])
    if w.endswith("ies") and len(w) > 4:
        out.add(w[:-3] + "y")
    if w.endswith("ed") and len(w) > 4:
        out.add(w[:-2])
        out.add(w[:-1])
    if w.endswith("ing") and len(w) > 5:
        out.add(w[:-3])
        out.add(w[:-3] + "e")
    if len(w) >= 3 and w[-1] in "bdgmnpt":
        out.update({w + w[-1] + "ing", w + w[-1] + "ed", w + w[-1] + "er"})
    return out


def sentence_contains_word(sentence: str, word: str) -> bool:
    """确定性检查英文句子是否包含目标词或其常见词形变化/短语。"""
    target_clean = str(word or "").strip().lower()
    if not target_clean:
        return False
    sent_low = str(sentence or "").lower()
    if " " in target_clean:
        return target_clean in sent_low
    tokens = {_norm_word(m.group(0)) for m in WORD_TOKEN_RE.finditer(sent_low)}
    variants = _stem_variants(target_clean)
    return bool(tokens & variants)


def _walk_unsafe_strings(obj: Any, path: str, errors: list[str]) -> None:
    if isinstance(obj, str):
        m = UNSAFE_TEXT_RE.search(obj)
        if m:
            errors.append(f"{path}: unsafe text pattern {m.group(0)!r}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _walk_unsafe_strings(item, f"{path}[{i}]", errors)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _walk_unsafe_strings(v, f"{path}.{k}", errors)


def validate_english_reader_args(args: dict[str, Any]) -> list[str]:
    """对单篇 english_reader 绘本参数执行全量确定性校验，返回错误列表（空列表表示通过）。"""
    errors: list[str] = []
    if not isinstance(args, dict):
        return ["args must be an object"]

    _walk_unsafe_strings(args, "args", errors)

    # 1. 分级与蓝思校验
    grade = str(args.get("grade") or "")
    spec = GRADE_SPECS.get(grade)
    if not spec:
        errors.append(f"invalid grade {grade!r}, expected one of {list(GRADE_SPECS)}")
    else:
        raz = str(args.get("raz_level") or "")
        if raz not in spec["raz_levels"]:
            errors.append(f"grade {grade} requires raz_level in {spec['raz_levels']}, got {raz!r}")
        lexile = str(args.get("lexile") or "")
        lm = LEXILE_RE.match(lexile)
        if not lm:
            errors.append(f"invalid lexile format {lexile!r}, expected e.g. '180L'")
        else:
            lval = int(lm.group(1))
            lo, hi = spec["lexile_range"]
            if not (lo <= lval <= hi):
                errors.append(f"grade {grade} lexile {lexile} out of range [{lo}L..{hi}L]")
        tier = str(args.get("vocab_tier") or "")
        if tier != spec["vocab_tier"]:
            errors.append(f"grade {grade} requires vocab_tier={spec['vocab_tier']!r}, got {tier!r}")
        curr = str(args.get("curriculum_level") or "")
        if spec["curriculum_hint"] not in curr:
            errors.append(f"grade {grade} curriculum_level {curr!r} must include {spec['curriculum_hint']!r}")

    genre = str(args.get("genre") or "")
    if genre not in VALID_GENRES:
        errors.append(f"invalid genre {genre!r}")
    theme = str(args.get("theme") or "meadow")
    if theme not in VALID_THEMES:
        errors.append(f"invalid theme {theme!r}")
    cover_scene = str(args.get("cover_scene") or "")
    if cover_scene not in VALID_SCENES:
        errors.append(f"invalid cover_scene {cover_scene!r}")

    # 2. 核心词表校验
    vocab_list = args.get("vocab") or []
    if not isinstance(vocab_list, list) or len(vocab_list) < 3:
        errors.append("vocab requires at least 3 entries")
    vocab_map: dict[str, dict[str, Any]] = {}
    for vidx, item in enumerate(vocab_list, 1):
        if not isinstance(item, dict):
            errors.append(f"vocab#{vidx}: must be an object")
            continue
        w_raw = str(item.get("word") or "").strip()
        w_key = w_raw.lower()
        if not w_key:
            errors.append(f"vocab#{vidx}: word must be non-empty")
            continue
        if w_key in vocab_map:
            errors.append(f"vocab#{vidx}: duplicate vocab word {w_raw!r}")
        vocab_map[w_key] = item
        for req_f in ("ipa", "pos", "cn", "en_def", "example"):
            if not str(item.get(req_f) or "").strip():
                errors.append(f"vocab#{vidx} ({w_raw}): missing non-empty {req_f}")

    # 3. 绘本页面与句段校验
    pages = args.get("pages") or []
    if not isinstance(pages, list) or len(pages) < 3:
        errors.append("pages requires at least 3 pages")
    page_ids: set[str] = set()
    sent_ids: set[str] = set()
    all_en_sentences: list[str] = []
    for pidx, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            errors.append(f"page#{pidx}: must be an object")
            continue
        pid = str(page.get("id") or "").strip()
        if not pid:
            errors.append(f"page#{pidx}: missing id")
        elif pid in page_ids:
            errors.append(f"page#{pidx}: duplicate page id {pid!r}")
        page_ids.add(pid)
        sc = str(page.get("scene") or "")
        if sc not in VALID_SCENES:
            errors.append(f"page#{pidx}: invalid scene {sc!r}")
        sents = page.get("sentences") or []
        if not isinstance(sents, list) or not sents:
            errors.append(f"page#{pidx}: requires non-empty sentences")
            continue
        for sidx, sent in enumerate(sents, 1):
            sid = str(sent.get("id") or "").strip()
            if not sid:
                errors.append(f"page#{pidx} sentence#{sidx}: missing id")
            elif sid in sent_ids:
                errors.append(f"page#{pidx} sentence#{sidx}: duplicate sentence id {sid!r}")
            sent_ids.add(sid)
            en = str(sent.get("en") or "").strip()
            cn = str(sent.get("cn") or "").strip()
            if not en or not cn:
                errors.append(f"page#{pidx} sentence#{sidx}: en and cn must be non-empty")
            else:
                all_en_sentences.append(en)
            for fw in sent.get("focus_words") or []:
                fw_key = str(fw or "").strip().lower()
                if fw_key not in vocab_map:
                    errors.append(f"page#{pidx} sentence#{sidx}: focus_word {fw!r} not in vocab")
                elif en and not sentence_contains_word(en, fw_key):
                    errors.append(f"page#{pidx} sentence#{sidx}: focus_word {fw!r} not found in sentence {en!r}")

    # 确保所有核心词都在绘本正文中实际出现过
    full_book_text = " ".join(all_en_sentences)
    for w_key in vocab_map:
        if full_book_text and not sentence_contains_word(full_book_text, w_key):
            errors.append(f"vocab word {w_key!r} never appears in any book page sentence")

    # 4. 3 类情景互动微任务校验
    tasks = args.get("tasks") or []
    if not isinstance(tasks, list) or len(tasks) < 3:
        errors.append("tasks requires at least 3 interactive tasks")
    task_ids: set[str] = set()
    has_fill = False
    has_comp = False
    has_speak = False

    for tidx, task in enumerate(tasks, 1):
        if not isinstance(task, dict):
            errors.append(f"task#{tidx}: must be an object")
            continue
        tid = str(task.get("id") or "").strip()
        if not tid:
            errors.append(f"task#{tidx}: missing id")
        elif tid in task_ids:
            errors.append(f"task#{tidx}: duplicate task id {tid!r}")
        task_ids.add(tid)

        ttype = str(task.get("type") or "")
        if not str(task.get("prompt_cn") or "").strip():
            errors.append(f"task#{tidx}: prompt_cn must be non-empty")
        if not str(task.get("explanation_cn") or "").strip():
            errors.append(f"task#{tidx}: explanation_cn must be non-empty")

        if ttype == "scene_fill":
            has_fill = True
            sc = str(task.get("scene") or "")
            if sc not in VALID_SCENES:
                errors.append(f"task#{tidx} scene_fill: invalid scene {sc!r}")
            eff = str(task.get("effect") or "")
            if eff not in VALID_EFFECTS:
                errors.append(f"task#{tidx} scene_fill: invalid effect {eff!r}")
            parts = task.get("sentence_parts") or []
            if not isinstance(parts, list) or len(parts) != 2:
                errors.append(f"task#{tidx} scene_fill: sentence_parts must have length 2")
            ans = str(task.get("answer") or "").strip()
            opts = [str(o or "").strip() for o in (task.get("options") or [])]
            if not ans:
                errors.append(f"task#{tidx} scene_fill: answer must be non-empty")
            if len(opts) < 3:
                errors.append(f"task#{tidx} scene_fill: options requires at least 3 items")
            if len(opts) != len(set(o.lower() for o in opts)):
                errors.append(f"task#{tidx} scene_fill: duplicate options {opts}")
            if ans and ans not in opts:
                errors.append(f"task#{tidx} scene_fill: answer {ans!r} not in options {opts}")

        elif ttype == "story_match":
            has_comp = True
            if not str(task.get("clue_en") or "").strip():
                errors.append(f"task#{tidx} story_match: clue_en must be non-empty")
            opts = task.get("options") or []
            if len(opts) < 3:
                errors.append(f"task#{tidx} story_match: options requires at least 3 items")
            oids = [str(o.get("id") or "").strip() for o in opts if isinstance(o, dict)]
            if len(oids) != len(opts) or len(set(oids)) != len(oids) or "" in oids:
                errors.append(f"task#{tidx} story_match: option ids must be non-empty and unique")
            ans_id = str(task.get("answer_id") or "").strip()
            if ans_id not in oids:
                errors.append(f"task#{tidx} story_match: answer_id {ans_id!r} not in option ids {oids}")
            for oidx, o in enumerate(opts, 1):
                if not str(o.get("label_en") or "").strip() or not str(o.get("label_cn") or "").strip():
                    errors.append(f"task#{tidx} story_match option#{oidx}: label_en and label_cn required")

        elif ttype == "story_order":
            has_comp = True
            cards = task.get("cards") or []
            if len(cards) < 3:
                errors.append(f"task#{tidx} story_order: cards requires at least 3 items")
            cids = [str(c.get("id") or "").strip() for c in cards if isinstance(c, dict)]
            if len(cids) != len(cards) or len(set(cids)) != len(cids) or "" in cids:
                errors.append(f"task#{tidx} story_order: card ids must be non-empty and unique")
            order = [str(x or "").strip() for x in (task.get("correct_order") or [])]
            if len(order) != len(cids) or set(order) != set(cids):
                errors.append(
                    f"task#{tidx} story_order: correct_order {order} must be a permutation of card ids {cids}"
                )
            for cidx, c in enumerate(cards, 1):
                if not str(c.get("en") or "").strip() or not str(c.get("cn") or "").strip():
                    errors.append(f"task#{tidx} story_order card#{cidx}: en and cn required")

        elif ttype == "speak_echo":
            has_speak = True
            target = str(task.get("target_sentence") or "").strip()
            if not target:
                errors.append(f"task#{tidx} speak_echo: target_sentence must be non-empty")
            kws = [str(k or "").strip() for k in (task.get("keywords") or []) if str(k or "").strip()]
            if len(kws) < 2:
                errors.append(f"task#{tidx} speak_echo: keywords requires at least 2 items")
            for kw in kws:
                if target and not sentence_contains_word(target, kw):
                    errors.append(f"task#{tidx} speak_echo: keyword {kw!r} not found in target_sentence {target!r}")
            fb = task.get("fallback_choices") or []
            if len(fb) < 3:
                errors.append(f"task#{tidx} speak_echo: fallback_choices requires at least 3 items")
            fids = [str(c.get("id") or "").strip() for c in fb if isinstance(c, dict)]
            if len(fids) != len(fb) or len(set(fids)) != len(fids) or "" in fids:
                errors.append(f"task#{tidx} speak_echo: fallback_choices ids must be non-empty and unique")
            fb_ans = str(task.get("fallback_answer_id") or "").strip()
            if fb_ans not in fids:
                errors.append(
                    f"task#{tidx} speak_echo: fallback_answer_id {fb_ans!r} not in fallback_choices {fids}"
                )
        else:
            errors.append(f"task#{tidx}: unknown task type {ttype!r}")

    if not has_fill:
        errors.append("tasks must include a 'scene_fill' task")
    if not has_comp:
        errors.append("tasks must include a 'story_match' or 'story_order' task")
    if not has_speak:
        errors.append("tasks must include a 'speak_echo' task")

    return errors
