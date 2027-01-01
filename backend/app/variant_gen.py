"""确定性错题变式生成引擎（目标 #925，零大模型、零费用、100% 合法无剧透）。

第一期完整覆盖 6 大高频互动模板：
- count_bond（数感点数/分合/加减乘除）
- pattern_strip（图形规律排排队）
- hanzi_magic（活画魔法识字）
- pinyin_magic（拼音魔法馆）
- life_math_studio（生活数学实验台：立体图形/钟表/找零/直尺）
- word_problem_atelier（应用题工坊：排队/天平/线段图/植树/鸡兔/行程）

安全不变量：
1. 永远深拷贝输入 args，绝不污染内存课程缓存；
2. 相同 (template, base_args, seed) 100% 确定性输出；
3. 严禁在题干中剧透正确答案（遵守 #924 E2 守卫），严禁引入国际音标（遵守 #924 E1 守卫）；
4. 对 6 模板之外的任意模板提供安全兜底变式（变更 seed/主题或轻量标识），确保线上全部错题均可顺畅复习。
"""
from __future__ import annotations

import copy
import hashlib
import random
from typing import Any

SUPPORTED_VARIANT_TEMPLATES: tuple[str, ...] = (
    "count_bond",
    "pattern_strip",
    "hanzi_magic",
    "pinyin_magic",
    "life_math_studio",
    "word_problem_atelier",
)

_THEMES: tuple[str, ...] = ("meadow", "forest", "ocean", "night")
_PATTERN_THEMES: tuple[str, ...] = ("ocean", "night")

# count_bond 合法内置道具清单：(item_id, 展示名, 量词)
_COUNT_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("star:yellow", "亮星星", "颗"),
    ("apple:red", "红苹果", "个"),
    ("strawberry:red", "甜草莓", "颗"),
    ("egg", "恐龙蛋", "颗"),
    ("fish:orange", "小橘鱼", "条"),
    ("flower:pink", "粉花朵", "朵"),
    ("carrot:orange", "胡萝卜", "根"),
    ("banana:yellow", "小香蕉", "根"),
    ("dino:green", "小恐龙", "只"),
    ("candy:pink", "小糖果", "颗"),
)

# pattern_strip 合法内置 token 清单：(token_id, 中文短名)
_PATTERN_TOKENS: tuple[tuple[str, str], ...] = (
    ("circle:red", "红圆"),
    ("star:yellow", "黄星"),
    ("square:blue", "蓝方块"),
    ("triangle:green", "绿三角"),
    ("heart:pink", "粉爱心"),
    ("drop:blue", "蓝水滴"),
    ("flower:pink", "粉花朵"),
    ("leaf:green", "绿树叶"),
    ("sun:yellow", "小太阳"),
    ("moon:blue", "蓝月亮"),
    ("diamond:purple", "紫菱形"),
    ("star:orange", "橘星星"),
)

# word_problem_atelier 排队主角池：(中文名, icon)
_QUEUE_HEROES: tuple[tuple[str, str], ...] = (
    ("小熊猫", "panda"),
    ("小兔子", "rabbit"),
    ("小棕熊", "bear"),
    ("小狐狸", "fox"),
    ("小企鹅", "penguin"),
    ("小花猫", "cat"),
)


def _rng_for(template: str, seed: int, salt: str = "") -> random.Random:
    raw = f"kids-island:variant:{template}:{int(seed)}:{salt}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return random.Random(int(digest[:16], 16))


def _pick_different(options: tuple[Any, ...], current: Any, rng: random.Random) -> Any:
    pool = [o for o in options if o != current]
    return rng.choice(pool) if pool else (options[0] if options else current)


def _build_int_choices(answer: int, count: int, rng: random.Random, *, min_val: int = 0, max_val: int = 999) -> list[int]:
    cands: set[int] = {answer}
    deltas = [-2, -1, 1, 2, -3, 3, -4, 4, 5, -5]
    rng.shuffle(deltas)
    for d in deltas:
        v = answer + d
        if min_val <= v <= max_val and v not in cands:
            cands.add(v)
        if len(cands) >= count:
            break
    # 兜底向上补齐
    cur = max(min_val, answer + 1)
    while len(cands) < count and cur <= max_val:
        cands.add(cur)
        cur += 1
    out = sorted(cands)
    return out


def _shuffle_choices(choices: list[Any], rng: random.Random) -> list[Any]:
    if len(choices) <= 1:
        return list(choices)
    out = list(choices)
    for _ in range(4):
        rng.shuffle(out)
        if out != choices:
            break
    if out == choices and len(out) >= 2:
        out = out[1:] + out[:1]
    return out


def _rotate_list(items: list[Any], rng: random.Random) -> list[Any]:
    n = len(items)
    if n <= 1:
        return list(items)
    shift = rng.randint(1, n - 1)
    return items[shift:] + items[:shift]


def _variant_count_bond(args: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[str], str]:
    rng = _rng_for("count_bond", seed, str(args.get("title") or ""))
    changes: list[str] = []
    orig_theme = str(args.get("theme") or "meadow")
    new_theme = _pick_different(_THEMES, orig_theme, rng)
    args["theme"] = new_theme
    changes.append(f"theme:{orig_theme}->{new_theme}")

    chosen_item_id, chosen_item_name, chosen_unit = _pick_different(
        _COUNT_ITEMS,
        next((x for x in _COUNT_ITEMS if x[0] == args.get("item")), None),
        rng,
    )
    if "item" in args:
        args["item"] = chosen_item_id
        changes.append(f"item->{chosen_item_id}")

    rounds = args.get("rounds")
    mutated_numbers = False
    if isinstance(rounds, list) and rounds:
        new_rounds: list[dict[str, Any]] = []
        for idx, rd in enumerate(rounds):
            if not isinstance(rd, dict):
                new_rounds.append(rd)
                continue
            r = dict(rd)
            rtype = str(r.get("type") or "")
            if rtype == "count" and isinstance(r.get("count"), int):
                orig_c = int(r["count"])
                lo = max(1, orig_c - 1)
                hi = min(10 if orig_c <= 10 else 20, orig_c + 2)
                cands = [v for v in range(lo, hi + 1) if v != orig_c]
                nc = rng.choice(cands) if cands else (orig_c + 1 if orig_c < 10 else orig_c - 1)
                r["count"] = nc
                it_id, it_name, it_unit = _COUNT_ITEMS[(seed + idx * 3) % len(_COUNT_ITEMS)]
                if it_id == r.get("item"):
                    it_id, it_name, it_unit = _COUNT_ITEMS[(seed + idx * 3 + 1) % len(_COUNT_ITEMS)]
                r["item"] = it_id
                n_choices = max(3, len(r.get("choices") or [1, 2, 3]))
                r["choices"] = _build_int_choices(nc, n_choices, rng, min_val=1, max_val=max(10, nc + 3))
                # 严守 #924 E2：绝不在题干中出现答案数字
                r["prompt"] = f"点一点，数一数有几{it_unit}{it_name}？"
                mutated_numbers = True
            elif rtype == "add" and isinstance(r.get("a"), int) and isinstance(r.get("b"), int):
                a, b = int(r["a"]), int(r["b"])
                cap = 10 if (a + b) <= 10 else 20
                na = a + 1 if (a + b + 1) <= cap else max(1, a - 1)
                nb = b if na != a else max(1, b - 1)
                if (na, nb) == (a, b):
                    na, nb = b, a
                ans = na + nb
                r["a"], r["b"] = na, nb
                if "answer" in r:
                    r["answer"] = ans
                if isinstance(r.get("choices"), list) and r["choices"]:
                    r["choices"] = _build_int_choices(ans, len(r["choices"]), rng, min_val=1, max_val=max(cap, ans + 3))
                if isinstance(r.get("prompt"), str):
                    r["prompt"] = f"变身新算式：{na} + {nb} 等于几？"
                mutated_numbers = True
            elif rtype == "sub" and (
                (isinstance(r.get("a"), int) and isinstance(r.get("b"), int))
                or (isinstance(r.get("total"), int) and isinstance(r.get("take"), int))
            ):
                use_total = "total" in r and "take" in r
                a = int(r["total"] if use_total else r["a"])
                b = int(r["take"] if use_total else r["b"])
                cap = 10 if a <= 10 else 20
                na = a + 1 if a + 1 <= cap else max(3, a - 1)
                nb = b + 1 if (na - (b + 1)) >= 1 and (b + 1) != b else max(1, b - 1)
                if na - nb < 1 or (na, nb) == (a, b):
                    na = min(cap, max(3, a))
                    nb = max(1, min(na - 1, b - 1 if b > 1 else b + 1))
                ans = na - nb
                if use_total:
                    r["total"], r["take"] = na, nb
                else:
                    r["a"], r["b"] = na, nb
                if "answer" in r:
                    r["answer"] = ans
                if isinstance(r.get("choices"), list) and r["choices"]:
                    r["choices"] = _build_int_choices(ans, len(r["choices"]), rng, min_val=0, max_val=max(cap, ans + 3))
                it_id, it_name, it_unit = _COUNT_ITEMS[(seed + idx * 2) % len(_COUNT_ITEMS)]
                r["item"] = it_id
                if isinstance(r.get("prompt"), str):
                    r["prompt"] = f"原来有 {na} {it_unit}{it_name}，拿走 {nb} {it_unit}，还剩几{it_unit}？"
                mutated_numbers = True
            elif rtype == "bond" and (
                (isinstance(r.get("whole"), int) and isinstance(r.get("part"), int))
                or (isinstance(r.get("total"), int) and isinstance(r.get("given"), int))
            ):
                use_total = "total" in r and "given" in r
                whole = int(r["total"] if use_total else r["whole"])
                part = int(r["given"] if use_total else r["part"])
                cands = [p for p in range(1, whole) if p != part]
                if cands:
                    np = rng.choice(cands)
                    ans = whole - np
                    if use_total:
                        r["total"], r["given"] = whole, np
                        if "extra" in r:
                            r["extra"] = min(max(1, int(r.get("extra") or 2)), 5)
                    else:
                        r["part"] = np
                    if "answer" in r:
                        r["answer"] = ans
                    if isinstance(r.get("choices"), list) and r["choices"]:
                        r["choices"] = _build_int_choices(ans, len(r["choices"]), rng, min_val=1, max_val=max(10, whole))
                    if isinstance(r.get("prompt"), str):
                        r["prompt"] = f"一共要凑够 {whole}，已经有 {np}，还要再添几个？"
                    mutated_numbers = True
            else:
                if isinstance(r.get("choices"), list) and len(r["choices"]) >= 2:
                    r["choices"] = _shuffle_choices(r["choices"], rng)
            new_rounds.append(r)
        if len(new_rounds) >= 2 and not mutated_numbers:
            new_rounds = _rotate_list(new_rounds, rng)
            changes.append("rounds_rotated")
        args["rounds"] = new_rounds
        if mutated_numbers:
            changes.append("numbers_and_items_varied")

    summary = f"换了新数字和{chosen_item_name}场景再来巩固！" if mutated_numbers else "换了新主题和题目顺序再来巩固！"
    return args, changes, summary


def _variant_pattern_strip(args: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[str], str]:
    rng = _rng_for("pattern_strip", seed, str(args.get("title") or ""))
    changes: list[str] = []
    orig_theme = str(args.get("theme") or "ocean")
    new_theme = _pick_different(_PATTERN_THEMES, orig_theme, rng)
    args["theme"] = new_theme
    changes.append(f"theme:{orig_theme}->{new_theme}")

    rounds = args.get("rounds")
    if isinstance(rounds, list) and rounds:
        new_rounds: list[dict[str, Any]] = []
        for idx, rd in enumerate(rounds):
            if not isinstance(rd, dict):
                new_rounds.append(rd)
                continue
            r = dict(rd)
            toks = r.get("tokens")
            if isinstance(toks, dict) and toks:
                keys = list(toks.keys())
                orig_vals = set(toks.values())
                pool = [t for t in _PATTERN_TOKENS if t[0] not in orig_vals]
                if len(pool) < len(keys):
                    pool = list(_PATTERN_TOKENS)
                rng.shuffle(pool)
                picked = pool[: len(keys)]
                r["tokens"] = {k: picked[i][0] for i, k in enumerate(keys)}
                names = "、".join(picked[i][1] for i in range(len(keys)))
                blanks = r.get("blanks") or []
                blank_n = len(blanks) if isinstance(blanks, list) else 1
                r["prompt"] = f"换上{names}排排队，找出空着位置的图案吧！" if blank_n <= 1 else f"换上{names}排排队，按规律填好空缺的 {blank_n} 个位置！"
                changes.append(f"round{idx}_tokens_replaced")
            new_rounds.append(r)
        if len(new_rounds) >= 2:
            new_rounds = _rotate_list(new_rounds, rng)
            changes.append("rounds_rotated")
        args["rounds"] = new_rounds
    return args, changes, "换了一套新图案和排法来挑战规律！"


def _variant_hanzi_magic(args: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[str], str]:
    rng = _rng_for("hanzi_magic", seed, str(args.get("title") or ""))
    changes: list[str] = []
    orig_seed = int(args.get("seed") or 17)
    args["seed"] = orig_seed + int(seed) * 37 + 13
    changes.append(f"seed->{args['seed']}")

    orig_theme = str(args.get("theme") or "meadow")
    new_theme = _pick_different(_THEMES, orig_theme, rng)
    args["theme"] = new_theme
    changes.append(f"theme:{orig_theme}->{new_theme}")

    cards = args.get("cards")
    if isinstance(cards, list) and len(cards) >= 2:
        args["cards"] = _rotate_list(list(cards), rng)
        changes.append("cards_reordered")
    return args, changes, "魔法汉字卡片重新洗牌变身，不背位置也能认出来！"


def _variant_pinyin_magic(args: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[str], str]:
    rng = _rng_for("pinyin_magic", seed, str(args.get("title") or ""))
    changes: list[str] = []
    orig_seed = int(args.get("seed") or 101)
    args["seed"] = orig_seed + int(seed) * 29 + 11
    changes.append(f"seed->{args['seed']}")

    orig_theme = str(args.get("theme") or "meadow")
    new_theme = _pick_different(_THEMES, orig_theme, rng)
    args["theme"] = new_theme
    changes.append(f"theme:{orig_theme}->{new_theme}")

    if isinstance(args.get("cards"), list) and len(args["cards"]) >= 2:
        args["cards"] = _rotate_list(list(args["cards"]), rng)
        changes.append("cards_reordered")
    if isinstance(args.get("rounds"), list) and len(args["rounds"]) >= 2:
        rotated = []
        for rd in _rotate_list(list(args["rounds"]), rng):
            if isinstance(rd, dict) and isinstance(rd.get("choices"), list):
                rd = dict(rd)
                rd["choices"] = _shuffle_choices(rd["choices"], rng)
            rotated.append(rd)
        args["rounds"] = rotated
        changes.append("rounds_reordered")
    return args, changes, "拼音小精灵重新排好队，换个顺序再来读一读！"


def _variant_life_math_studio(args: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[str], str]:
    rng = _rng_for("life_math_studio", seed, str(args.get("title") or ""))
    changes: list[str] = []
    orig_theme = str(args.get("theme") or "meadow")
    new_theme = _pick_different(_THEMES, orig_theme, rng)
    args["theme"] = new_theme
    changes.append(f"theme:{orig_theme}->{new_theme}")

    mode = str(args.get("mode") or "")
    rounds = args.get("rounds")
    if isinstance(rounds, list) and rounds:
        new_rounds: list[dict[str, Any]] = []
        for rd in rounds:
            if not isinstance(rd, dict):
                new_rounds.append(rd)
                continue
            r = dict(rd)
            rtype = str(r.get("type") or "")
            if mode == "clock" and rtype == "set_time" and isinstance(r.get("target_hour"), int):
                oh = int(r["target_hour"])
                nh = ((oh + (seed % 5) + 1) - 1) % 12 + 1
                if nh == oh:
                    nh = (oh % 12) + 1
                r["target_hour"] = nh
                tm = int(r.get("target_minute") or 0)
                t_label = f"{nh} 点整" if tm == 0 else (f"{nh} 点半" if tm == 30 else f"{nh}:{tm:02d}")
                r["prompt"] = f"变身新时刻：请把小钟表拨到 {t_label}！"
                changes.append(f"clock_hour:{oh}->{nh}")
            elif isinstance(r.get("choices"), list) and len(r["choices"]) >= 2:
                r["choices"] = _shuffle_choices(r["choices"], rng)
                changes.append("choices_shuffled")
            new_rounds.append(r)
        if len(new_rounds) >= 2:
            new_rounds = _rotate_list(new_rounds, rng)
            changes.append("rounds_rotated")
        args["rounds"] = new_rounds
    return args, changes, "生活数学实验台换了新场景和题目顺序，动手试一试吧！"


def _variant_word_problem_atelier(args: dict[str, Any], seed: int) -> tuple[dict[str, Any], list[str], str]:
    rng = _rng_for("word_problem_atelier", seed, str(args.get("title") or ""))
    changes: list[str] = []
    orig_theme = str(args.get("theme") or "meadow")
    new_theme = _pick_different(_THEMES, orig_theme, rng)
    args["theme"] = new_theme
    changes.append(f"theme:{orig_theme}->{new_theme}")

    mode = str(args.get("mode") or "")
    rounds = args.get("rounds")
    varied_story = False
    if isinstance(rounds, list) and rounds:
        new_rounds: list[dict[str, Any]] = []
        for idx, rd in enumerate(rounds):
            if not isinstance(rd, dict):
                new_rounds.append(rd)
                continue
            r = dict(rd)
            if mode == "queue_line" and r.get("subtype") == "total_by_front_back" and isinstance(r.get("front"), int) and isinstance(r.get("back"), int):
                of, ob = int(r["front"]), int(r["back"])
                nf = of + 1 if (of + ob + 2) <= 11 else max(1, of - 1)
                nb = ob if nf != of else (ob + 1 if ob < 6 else max(1, ob - 1))
                if (nf, nb) == (of, ob):
                    nf, nb = ob, of + 1
                ans = nf + 1 + nb
                hero_name, hero_icon = _QUEUE_HEROES[(seed + idx * 2) % len(_QUEUE_HEROES)]
                if hero_name == r.get("hero_name"):
                    hero_name, hero_icon = _QUEUE_HEROES[(seed + idx * 2 + 1) % len(_QUEUE_HEROES)]
                unit = str(r.get("unit") or "只")
                r["hero_name"] = hero_name
                r["hero_icon"] = hero_icon
                r["front"] = nf
                r["back"] = nb
                r["answer"] = ans
                r["choices"] = _build_int_choices(ans, max(3, len(r.get("choices") or [ans - 1, ans, ans + 1])), rng, min_val=2, max_val=20)
                r["prompt"] = f"{hero_name}排队领气球，它前面有 {nf} {unit}，后面有 {nb} {unit}。先排好队伍，算一算一共有几{unit}？"
                r["formula"] = f"{nf} + 1 + {nb} = {ans}（{unit}）"
                r["hint"] = f"前面 {nf} {unit}、后面 {nb} {unit}，别忘了把{hero_name}自己加上去！"
                r["explanation"] = f"前面 {nf} {unit} + {hero_name}自己 1 {unit} + 后面 {nb} {unit} = {ans} {unit}！"
                varied_story = True
                changes.append(f"queue_round{idx}:{of}+{ob}->{nf}+{nb}")
            else:
                if isinstance(r.get("choices"), list) and len(r["choices"]) >= 2:
                    r["choices"] = _shuffle_choices(r["choices"], rng)
                    changes.append("choices_shuffled")
            new_rounds.append(r)
        if len(new_rounds) >= 2 and not varied_story:
            new_rounds = _rotate_list(new_rounds, rng)
            changes.append("rounds_rotated")
        args["rounds"] = new_rounds

    summary = "换了新小动物主角和新人数来练排队啦！" if varied_story else "换了新主题和选项排布，用新思路再攻克一次！"
    return args, changes, summary


def generate_variant_args(
    template: str | None,
    base_args: dict[str, Any] | None,
    seed: int = 1,
    *,
    lesson_title: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """根据模板与确定性种子生成变式参数，返回 (variant_args, variant_meta)。"""
    tpl = str(template or "").strip()
    cloned = copy.deepcopy(base_args) if isinstance(base_args, dict) else {}
    safe_seed = max(1, int(seed or 1))

    handlers = {
        "count_bond": _variant_count_bond,
        "pattern_strip": _variant_pattern_strip,
        "hanzi_magic": _variant_hanzi_magic,
        "pinyin_magic": _variant_pinyin_magic,
        "life_math_studio": _variant_life_math_studio,
        "word_problem_atelier": _variant_word_problem_atelier,
    }
    handler = handlers.get(tpl)
    if handler is not None:
        v_args, changes, summary = handler(cloned, safe_seed)
        v_args["_variant_seed"] = safe_seed
        return v_args, {
            "applied": True,
            "supported_template": True,
            "template": tpl,
            "seed": safe_seed,
            "changes": changes,
            "summary": summary,
            "lesson_title": lesson_title,
        }

    # 非 6 大模板的安全兜底：仍保持 100% 合法可玩
    rng = _rng_for(tpl or "generic", safe_seed, lesson_title)
    changes = []
    if "seed" in cloned and isinstance(cloned["seed"], int):
        cloned["seed"] = int(cloned["seed"]) + safe_seed * 19 + 7
        changes.append(f"seed->{cloned['seed']}")
    if "theme" in cloned and cloned["theme"] in _THEMES:
        nt = _pick_different(_THEMES, cloned["theme"], rng)
        cloned["theme"] = nt
        changes.append(f"theme->{nt}")
    cloned["_variant_seed"] = safe_seed
    return cloned, {
        "applied": bool(changes),
        "supported_template": False,
        "template": tpl,
        "seed": safe_seed,
        "changes": changes or ["review_mode"],
        "summary": "换个新心情再来挑战一次，这次一定行！",
        "lesson_title": lesson_title,
    }
