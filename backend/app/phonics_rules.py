"""启蒙岛英语自然拼读（Phonics）确定性规则引擎与课程覆盖审计（目标 #797 / #790 G-P0-05）。

职责：
1. 定义标准 26 个英文字母自然拼读音表（Letter Names + Letter Sounds + IPA + 代表词）；
2. 确定性校验 CVC 拼读（首辅音 + 短元音 a/e/i/o/u + 尾辅音）、Magic-e 变身（短元音 CVC + e → 长元音 CVCe）、
   二合字母/常见字母组合（sh/ch/th/ph/wh/ee/oo/bl/cl/fr/st 等）与 Sight Words 语境拼句及盲听零泄题；
3. 审计独立英语课程包 courses/english/course-pack.json 对 26 字母、5 组短元音 CVC、Magic-e、二合字母、高频词与 K–G2 知识点的覆盖度。
"""
from __future__ import annotations

import re
from typing import Any

SHORT_VOWELS = frozenset({"a", "e", "i", "o", "u"})
MAGIC_E_VOWELS = frozenset({"a", "e", "i", "o", "u"})
ALLOWED_DIGRAPHS_BLENDS = frozenset({
    "sh", "ch", "th", "ph", "wh", "ck", "ng",
    "ee", "ea", "oo", "ai", "ay", "oa", "ow", "ar", "or",
    "bl", "cl", "fl", "gl", "pl", "sl",
    "br", "cr", "dr", "fr", "gr", "pr", "tr",
    "sc", "sk", "sm", "sn", "sp", "st", "sw",
})

# 权威 26 个英文字母与自然拼读本音（Jolly Phonics / RAZ / 教育部新课标预备级对齐）
PHONICS_ALPHABET: list[dict[str, str]] = [
    {"letter": "A", "lower": "a", "ipa": "/æ/", "sound_cue": "ah", "word": "apple", "meaning": "苹果", "token": "apple:red"},
    {"letter": "B", "lower": "b", "ipa": "/b/", "sound_cue": "buh", "word": "bear", "meaning": "小熊", "token": "bear:brown"},
    {"letter": "C", "lower": "c", "ipa": "/k/", "sound_cue": "kuh", "word": "cat", "meaning": "小猫", "token": "cat:orange"},
    {"letter": "D", "lower": "d", "ipa": "/d/", "sound_cue": "duh", "word": "dog", "meaning": "小狗", "token": "dog:brown"},
    {"letter": "E", "lower": "e", "ipa": "/e/", "sound_cue": "eh", "word": "egg", "meaning": "鸡蛋", "token": "egg:cream"},
    {"letter": "F", "lower": "f", "ipa": "/f/", "sound_cue": "fff", "word": "fish", "meaning": "小鱼", "token": "fish:orange"},
    {"letter": "G", "lower": "g", "ipa": "/g/", "sound_cue": "guh", "word": "grape", "meaning": "葡萄", "token": "grape:purple"},
    {"letter": "H", "lower": "h", "ipa": "/h/", "sound_cue": "hhh", "word": "heart", "meaning": "爱心", "token": "heart:pink"},
    {"letter": "I", "lower": "i", "ipa": "/ɪ/", "sound_cue": "ih", "word": "igloo", "meaning": "冰屋", "token": "cloud:blue"},
    {"letter": "J", "lower": "j", "ipa": "/dʒ/", "sound_cue": "juh", "word": "jam", "meaning": "果酱", "token": "strawberry:red"},
    {"letter": "K", "lower": "k", "ipa": "/k/", "sound_cue": "kuh", "word": "kite", "meaning": "风筝", "token": "diamond:blue"},
    {"letter": "L", "lower": "l", "ipa": "/l/", "sound_cue": "lll", "word": "leaf", "meaning": "树叶", "token": "leaf:green"},
    {"letter": "M", "lower": "m", "ipa": "/m/", "sound_cue": "mmm", "word": "moon", "meaning": "月亮", "token": "moon:yellow"},
    {"letter": "N", "lower": "n", "ipa": "/n/", "sound_cue": "nnn", "word": "nest", "meaning": "鸟窝", "token": "bird:blue"},
    {"letter": "O", "lower": "o", "ipa": "/ɒ/", "sound_cue": "aw", "word": "orange", "meaning": "橙子", "token": "orange:orange"},
    {"letter": "P", "lower": "p", "ipa": "/p/", "sound_cue": "puh", "word": "pear", "meaning": "梨子", "token": "pear:yellow"},
    {"letter": "Q", "lower": "q", "ipa": "/kw/", "sound_cue": "kwuh", "word": "queen", "meaning": "女王", "token": "star:yellow"},
    {"letter": "R", "lower": "r", "ipa": "/r/", "sound_cue": "rrr", "word": "rabbit", "meaning": "小兔", "token": "rabbit:white"},
    {"letter": "S", "lower": "s", "ipa": "/s/", "sound_cue": "sss", "word": "sun", "meaning": "太阳", "token": "sun:yellow"},
    {"letter": "T", "lower": "t", "ipa": "/t/", "sound_cue": "tuh", "word": "tiger", "meaning": "老虎", "token": "paw:orange"},
    {"letter": "U", "lower": "u", "ipa": "/ʌ/", "sound_cue": "uh", "word": "umbrella", "meaning": "雨伞", "token": "drop:blue"},
    {"letter": "V", "lower": "v", "ipa": "/v/", "sound_cue": "vvv", "word": "van", "meaning": "小货车", "token": "box:blue"},
    {"letter": "W", "lower": "w", "ipa": "/w/", "sound_cue": "wuh", "word": "water", "meaning": "清水", "token": "bubble:blue"},
    {"letter": "X", "lower": "x", "ipa": "/ks/", "sound_cue": "ks", "word": "box", "meaning": "盒子", "token": "box:brown"},
    {"letter": "Y", "lower": "y", "ipa": "/j/", "sound_cue": "yuh", "word": "yellow", "meaning": "黄色", "token": "flower:yellow"},
    {"letter": "Z", "lower": "z", "ipa": "/z/", "sound_cue": "zzz", "word": "zebra", "meaning": "斑马", "token": "mountain:gray"},
]
ALPHABET_SET = frozenset(item["lower"] for item in PHONICS_ALPHABET)
_WORD_BOUNDARY_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _contains_whole_word(text: str, word: str) -> bool:
    w = str(word or "").strip().lower()
    if not w:
        return False
    pat = _WORD_BOUNDARY_RE_CACHE.get(w)
    if pat is None:
        pat = re.compile(rf"(?<![a-z]){re.escape(w)}(?![a-z])", re.IGNORECASE)
        _WORD_BOUNDARY_RE_CACHE[w] = pat
    return bool(pat.search(str(text or "")))


def validate_cvc_round(r: dict[str, Any]) -> list[str]:
    """确定性校验单回合 CVC 拼读小火车规则。"""
    errs: list[str] = []
    onset = str(r.get("onset") or "").strip().lower()
    vowel = str(r.get("vowel") or "").strip().lower()
    coda = str(r.get("coda") or "").strip().lower()
    word = str(r.get("word") or "").strip().lower()

    if not onset or not vowel or not coda or not word:
        errs.append("cvc_round missing onset/vowel/coda/word")
        return errs
    if vowel not in SHORT_VOWELS:
        errs.append(f"cvc_round vowel {vowel!r} must be short vowel in a/e/i/o/u")
    if onset + vowel + coda != word:
        errs.append(f"cvc_round spelling mismatch: {onset!r}+{vowel!r}+{coda!r} != {word!r}")

    for field_name, val in (
        ("onset_choices", onset),
        ("vowel_choices", vowel),
        ("coda_choices", coda),
    ):
        choices = [str(x).strip().lower() for x in (r.get(field_name) or [])]
        if choices and val not in choices:
            errs.append(f"cvc_round {val!r} not in {field_name}={choices}")
        if choices and len(set(choices)) != len(choices):
            errs.append(f"cvc_round duplicate entries in {field_name}={choices}")
    return errs


def validate_magic_e_round(r: dict[str, Any]) -> list[str]:
    """确定性校验 Magic-e 变身或二合字母工坊单回合规则。"""
    errs: list[str] = []
    kind = str(r.get("kind") or "magic_e")
    if kind == "magic_e":
        base = str(r.get("base_word") or "").strip().lower()
        magic = str(r.get("magic_word") or "").strip().lower()
        vowel = str(r.get("vowel") or "").strip().lower()
        if not base or not magic:
            errs.append("magic_e round requires base_word and magic_word")
            return errs
        if base + "e" != magic:
            errs.append(f"magic_e rule violated: {base!r} + 'e' != {magic!r}")
        if vowel and vowel not in MAGIC_E_VOWELS:
            errs.append(f"magic_e invalid vowel {vowel!r}")
        if vowel and vowel not in base:
            errs.append(f"magic_e vowel {vowel!r} not present in base_word {base!r}")
        quiz_target = str(r.get("quiz_target") or "").strip().lower()
        if quiz_target and quiz_target not in (base, magic):
            errs.append(f"magic_e quiz_target {quiz_target!r} must be base_word {base!r} or magic_word {magic!r}")
    elif kind == "digraph_build":
        digraph = str(r.get("digraph") or "").strip().lower()
        before = str(r.get("before") or "").strip().lower()
        after = str(r.get("after") or "").strip().lower()
        word = str(r.get("word") or "").strip().lower()
        if digraph not in ALLOWED_DIGRAPHS_BLENDS:
            errs.append(f"digraph_build unsupported digraph/blend {digraph!r}")
        if before + digraph + after != word:
            errs.append(
                f"digraph_build spelling mismatch: {before!r}+{digraph!r}+{after!r} != {word!r}"
            )
        choices = [str(x).strip().lower() for x in (r.get("choices") or [])]
        if not choices or digraph not in choices:
            errs.append(f"digraph_build answer {digraph!r} not in choices={choices}")
        if len(set(choices)) != len(choices):
            errs.append(f"digraph_build duplicate choices={choices}")
    else:
        errs.append(f"unknown magic_e round kind {kind!r}")
    return errs


def validate_sight_round(r: dict[str, Any]) -> list[str]:
    """确定性校验 Sight Words 气泡捕捉与语境拼句规则（含盲听防泄题）。"""
    errs: list[str] = []
    kind = str(r.get("kind") or "bubble_catch")
    answer = str(r.get("answer") or "").strip()
    options = [str(x).strip() for x in (r.get("options") or [])]
    prompt = str(r.get("prompt") or "")

    if not answer:
        errs.append("sight_round missing answer")
        return errs
    if answer not in options:
        errs.append(f"sight_round answer {answer!r} not in options={options}")
    if len(set(o.lower() for o in options)) != len(options):
        errs.append(f"sight_round duplicate options={options}")

    if kind == "bubble_catch":
        # 盲听捕捉高频词：题面提示严禁直接泄露目标英文词
        if _contains_whole_word(prompt, answer):
            errs.append(f"sight_round blind spoiler leak: answer {answer!r} appears in prompt {prompt!r}")
    elif kind == "sentence_fill":
        tpl = str(r.get("sentence_template") or "")
        full = str(r.get("full_sentence") or "")
        if "___" not in tpl:
            errs.append(f"sentence_fill template {tpl!r} must contain blank '___'")
        if tpl and full:
            filled = tpl.replace("___", answer, 1)
            norm = lambda s: re.sub(r"\s+", " ", s.strip()).lower()
            if norm(filled) != norm(full):
                errs.append(f"sentence_fill mismatch: {filled!r} != {full!r}")
        if _contains_whole_word(prompt, answer):
            errs.append(f"sentence_fill spoiler leak: answer {answer!r} appears in prompt {prompt!r}")
    else:
        errs.append(f"unknown sight_round kind {kind!r}")
    return errs


def validate_letter_sounds_args(args: dict[str, Any]) -> list[str]:
    """校验 letter_sounds 模式卡片与盲听零泄题约束。"""
    errs: list[str] = []
    cards = args.get("cards") or []
    if not cards:
        return ["letter_sounds requires non-empty cards"]
    seen_ids: set[str] = set()
    for idx, c in enumerate(cards, 1):
        cid = str(c.get("id") or "")
        if cid in seen_ids:
            errs.append(f"letter_sounds card#{idx}: duplicate id {cid!r}")
        seen_ids.add(cid)
        letter = str(c.get("letter") or "").strip()
        if not letter:
            errs.append(f"letter_sounds card#{idx}: empty letter")
        word = str(c.get("word") or "").strip()
        if not word:
            errs.append(f"letter_sounds card#{idx}: empty sample word")
        # 若显式配置盲听 quiz_prompt，严禁在提示语中泄露目标字母或单词
        qp = str(c.get("quiz_prompt") or "")
        if qp:
            if len(letter) == 1 and _contains_whole_word(qp, letter):
                errs.append(f"letter_sounds card#{idx}: blind quiz_prompt leaks letter {letter!r}")
            if word and _contains_whole_word(qp, word):
                errs.append(f"letter_sounds card#{idx}: blind quiz_prompt leaks word {word!r}")
    return errs


def validate_english_pack_coverage(pack_data: dict[str, Any]) -> dict[str, Any]:
    """审计英语自然拼读课程包对 26 字母、5 组短元音 CVC、Magic-e、二合字母与高频词的完整覆盖。"""
    letters_forms: set[str] = set()
    letters_sounds: set[str] = set()
    cvc_vowels: dict[str, list[str]] = {v: [] for v in sorted(SHORT_VOWELS)}
    magic_e_vowels: dict[str, list[str]] = {}
    digraphs_covered: set[str] = set()
    sight_words_covered: set[str] = set()
    kps_covered: set[str] = set()
    modes_count: dict[str, int] = {}
    lesson_count = 0

    for w in pack_data.get("weeks") or []:
        for les in w.get("lessons") or []:
            if les.get("template") != "english_phonics_lab":
                continue
            lesson_count += 1
            meta = les.get("meta") or {}
            for kp in meta.get("knowledge_points") or []:
                if str(kp).startswith("english."):
                    kps_covered.add(str(kp))
            args = les.get("args") or {}
            mode = str(args.get("mode") or "")
            modes_count[mode] = modes_count.get(mode, 0) + 1
            if mode == "letter_sounds":
                focus = str(args.get("focus") or "sound")
                for c in args.get("cards") or []:
                    ch = str(c.get("letter") or "").strip().lower()
                    if len(ch) == 1 and ch in ALPHABET_SET:
                        if focus == "form":
                            letters_forms.add(ch)
                        else:
                            letters_sounds.add(ch)
            elif mode == "cvc_train":
                for r in args.get("cvc_rounds") or []:
                    v = str(r.get("vowel") or "").strip().lower()
                    wd = str(r.get("word") or "").strip().lower()
                    if v in cvc_vowels and wd and wd not in cvc_vowels[v]:
                        cvc_vowels[v].append(wd)
            elif mode == "magic_e":
                for r in args.get("magic_rounds") or []:
                    rk = str(r.get("kind") or "magic_e")
                    if rk == "magic_e":
                        v = str(r.get("vowel") or "").strip().lower()
                        pair = f"{r.get('base_word', '')}->{r.get('magic_word', '')}"
                        if v:
                            magic_e_vowels.setdefault(v, []).append(pair)
                    elif rk == "digraph_build":
                        dg = str(r.get("digraph") or "").strip().lower()
                        if dg:
                            digraphs_covered.add(dg)
            elif mode == "sight_words":
                for r in args.get("sight_rounds") or []:
                    ans = str(r.get("answer") or "").strip().lower()
                    if ans:
                        sight_words_covered.add(ans)

    missing_forms = sorted(ALPHABET_SET - letters_forms)
    missing_sounds = sorted(ALPHABET_SET - letters_sounds)
    missing_cvc_vowels = sorted(v for v, words in cvc_vowels.items() if not words)
    required_core_digraphs = {"sh", "ch", "th", "ph"}
    missing_core_digraphs = sorted(required_core_digraphs - digraphs_covered)
    required_magic_vowels = {"a", "i", "o", "u"}
    missing_magic_vowels = sorted(required_magic_vowels - set(magic_e_vowels.keys()))

    ok = (
        lesson_count >= 24
        and not missing_forms
        and not missing_sounds
        and not missing_cvc_vowels
        and not missing_core_digraphs
        and not missing_magic_vowels
        and len(sight_words_covered) >= 12
    )
    return {
        "ok": ok,
        "lesson_count": lesson_count,
        "modes_count": modes_count,
        "alphabet_forms_count": len(letters_forms),
        "alphabet_sounds_count": len(letters_sounds),
        "missing_alphabet_forms": missing_forms,
        "missing_alphabet_sounds": missing_sounds,
        "cvc_short_vowels": cvc_vowels,
        "cvc_total_words": sum(len(v) for v in cvc_vowels.values()),
        "missing_cvc_vowels": missing_cvc_vowels,
        "magic_e_vowels": magic_e_vowels,
        "missing_magic_e_vowels": missing_magic_vowels,
        "digraphs_covered": sorted(digraphs_covered),
        "missing_core_digraphs": missing_core_digraphs,
        "sight_words_count": len(sight_words_covered),
        "sight_words": sorted(sight_words_covered),
        "english_kps_covered": sorted(kps_covered),
        "english_kps_count": len(kps_covered),
    }


def load_phonics_curriculum_summary() -> dict[str, Any]:
    """返回自然拼读魔法岛 K小班–G2 大纲元数据（轻量 JSON，供按需接口返回）。"""
    return {
        "version": "1.0.0",
        "title": "小小AI启蒙岛 · 自然拼读魔法岛 K–G2 教学大纲",
        "standards": [
            "教育部《义务教育英语课程标准（2022年版）》预备级/一级起步",
            "RAZ Reading A-Z（aa–L）蓝思分级自然拼读体系",
            "Jolly Phonics 26 字母自然本音与 CVC / Magic-e / Digraphs 阶梯",
            "Dolch Pre-Primer & Primer 高频视觉词（Sight Words）",
        ],
        "stages": [
            {"id": "preschool_3_4", "name": "幼儿园小班（3–4 岁）", "focus": "英语韵律儿歌听辨与高频具象词磨耳朵（RAZ aa）"},
            {"id": "preschool_4_5", "name": "幼儿园中班（4–5 岁）", "focus": "26 字母大小写认读与生活主题听说（RAZ aa–A）"},
            {"id": "preschool_5_6", "name": "幼儿园大班（5–6 岁）", "focus": "26 字母自然拼读本音、5 组短元音 CVC 与 RAZ A–C 绘本句"},
            {"id": "grade1", "name": "小学一年级（6–7 岁）", "focus": "Magic-e 长元音变身、Dolch 高频词与校园生活句型（RAZ D–J）"},
            {"id": "grade2", "name": "小学二年级（7–8 岁）", "focus": "二合字母（sh/ch/th/ph/wh）、长元音组合、辅音连缀与桥梁阅读（RAZ G–L）"},
        ],
        "alphabet_count": len(PHONICS_ALPHABET),
        "short_vowels": sorted(SHORT_VOWELS),
        "core_digraphs": ["sh", "ch", "th", "ph", "wh", "ee", "oo", "bl", "st"],
    }
