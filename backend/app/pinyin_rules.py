"""汉语拼音确定性规则引擎与课程覆盖校验器（目标 #792）。

严格对标：
- 中华人民共和国《汉语拼音方案》
- 教育部《义务教育语文课程标准（2022年版）》第一学段
- 统编版小学语文一年级上册汉语拼音单元

职责：
1. 维护权威 23 声母、24 韵母（6 单 + 8 复 + 1 特殊 + 5 前鼻 + 4 后鼻）、16 整体认读音节与易混音组；
2. 提供确定性标调算法 apply_tone_mark（有 a 不放过，没 a 找 o e，i u 并列标在后，单个韵母不用说，轻声不标调）；
3. 提供两拼/三拼与 j q x y + ü 省点（摘帽子）拼读算法 blend_syllable（含 n/l + ü 保留两点对照）；
4. 提供课程包全量拼音覆盖度校验 validate_pinyin_pack_coverage，供自动化单测与反向变异测试使用。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PINYIN_CURRICULUM_PATH = DATA_DIR / "pinyin_curriculum.json"

INITIALS_23: tuple[str, ...] = (
    "b", "p", "m", "f",
    "d", "t", "n", "l",
    "g", "k", "h",
    "j", "q", "x",
    "zh", "ch", "sh", "r",
    "z", "c", "s",
    "y", "w",
)

SINGLE_FINALS_6: tuple[str, ...] = ("a", "o", "e", "i", "u", "ü")

COMPOUND_FINALS_8: tuple[str, ...] = ("ai", "ei", "ui", "ao", "ou", "iu", "ie", "üe")
SPECIAL_FINAL_1: tuple[str, ...] = ("er",)
COMPOUND_AND_SPECIAL_9: tuple[str, ...] = COMPOUND_FINALS_8 + SPECIAL_FINAL_1

FRONT_NASAL_FINALS_5: tuple[str, ...] = ("an", "en", "in", "un", "ün")
BACK_NASAL_FINALS_4: tuple[str, ...] = ("ang", "eng", "ing", "ong")

FINALS_24: tuple[str, ...] = (
    SINGLE_FINALS_6
    + COMPOUND_AND_SPECIAL_9
    + FRONT_NASAL_FINALS_5
    + BACK_NASAL_FINALS_4
)

WHOLE_SYLLABLES_16: tuple[str, ...] = (
    "zhi", "chi", "shi", "ri",
    "zi", "ci", "si",
    "yi", "wu", "yu",
    "ye", "yue", "yuan",
    "yin", "yun", "ying",
)

JQX_Y_INITIALS: frozenset[str] = frozenset({"j", "q", "x", "y"})
MEDIATORS_3: frozenset[str] = frozenset({"i", "u", "ü"})

TONE_TABLE: dict[str, tuple[str, str, str, str, str]] = {
    "a": ("a", "ā", "á", "ǎ", "à"),
    "o": ("o", "ō", "ó", "ǒ", "ò"),
    "e": ("e", "ē", "é", "ě", "è"),
    "i": ("i", "ī", "í", "ǐ", "ì"),
    "u": ("u", "ū", "ú", "ǔ", "ù"),
    "ü": ("ü", "ǖ", "ǘ", "ǚ", "ǜ"),
}

TONE_NAMES: dict[int, str] = {
    0: "轻声",
    1: "一声（阴平）",
    2: "二声（阳平）",
    3: "三声（上声）",
    4: "四声（去声）",
}

TONE_CHAR_TO_BASE: dict[str, tuple[str, int]] = {}
for _base, _forms in TONE_TABLE.items():
    for _tone_idx, _ch in enumerate(_forms):
        if _tone_idx > 0:
            TONE_CHAR_TO_BASE[_ch] = (_base, _tone_idx)


def strip_tone_marks(text: str) -> str:
    """将带调拼音还原为无调基础拼音（保留 ü）。"""
    out: list[str] = []
    for ch in str(text or "").strip().lower():
        if ch in TONE_CHAR_TO_BASE:
            out.append(TONE_CHAR_TO_BASE[ch][0])
        elif ch == "v":
            out.append("ü")
        else:
            out.append(ch)
    return "".join(out)


def detect_tone(syllable: str) -> int:
    """检测单个带调拼音音节的声调（1..4；无声调标记返回 0 表示轻声/无调）。"""
    for ch in str(syllable or ""):
        if ch in TONE_CHAR_TO_BASE:
            return TONE_CHAR_TO_BASE[ch][1]
    return 0


def find_tone_vowel_index(plain_syllable: str) -> int:
    """按《汉语拼音方案》标调口诀返回应标声调的元音索引（0-based）；找不到返回 -1。

    标调口诀：
    1. 有 a 不放过（优先标在 a 上）；
    2. 没 a 找 o e（其次标在 o 或 e 上）；
    3. i u 并列标在后（iu 标在 u 上，ui 标在 i 上）；
    4. 单个韵母不用说（其余按首个出现的元音 i/u/ü 标注）。
    """
    s = strip_tone_marks(plain_syllable)
    if not s:
        return -1
    if "a" in s:
        return s.index("a")
    if "o" in s:
        return s.index("o")
    if "e" in s:
        return s.index("e")
    if "iu" in s:
        return s.index("iu") + 1
    if "ui" in s:
        return s.index("ui") + 1
    for idx, ch in enumerate(s):
        if ch in ("i", "u", "ü"):
            return idx
    return -1


def apply_tone_mark(syllable: str, tone: int) -> str:
    """为无调（或已带调）拼音音节施加指定声调（0=轻声不标调，1..4=阴平/阳平/上声/去声）。"""
    if tone not in (0, 1, 2, 3, 4):
        raise ValueError(f"声调必须为 0..4，收到: {tone!r}")
    plain = strip_tone_marks(syllable)
    if not plain:
        raise ValueError("音节不能为空")
    if tone == 0:
        return plain
    idx = find_tone_vowel_index(plain)
    if idx < 0:
        raise ValueError(f"音节中不含可标调韵母: {syllable!r}")
    base = plain[idx]
    marked_char = TONE_TABLE[base][tone]
    return plain[:idx] + marked_char + plain[idx + 1 :]


def blend_syllable(
    initial: str,
    final: str,
    *,
    medial: str = "",
    tone: int = 1,
) -> dict[str, Any]:
    """按国家汉语拼音规则执行两拼/三拼与 j q x y + ü 摘帽子（去两点）拼合。

    参数：
    - initial: 声母（可为空，表示零声母或韵母自成音节）
    - medial: 介母（三拼音节为 i / u / ü，两拼音节为空字符串）
    - final: 韵母（如 a, ü, üe, ün, an, ang 等）
    - tone: 声调 0..4
    """
    ini = str(initial or "").strip().lower()
    med = str(medial or "").strip().lower().replace("v", "ü")
    fin = strip_tone_marks(final)
    if ini and ini not in INITIALS_23:
        raise ValueError(f"非法声母: {ini!r}")
    if med and med not in MEDIATORS_3:
        raise ValueError(f"非法介母: {med!r}")
    if not fin:
        raise ValueError("韵母不能为空")

    raw_concat = f"{ini}{med}{fin}"
    dropped_dots = False
    rule_note = ""

    body = f"{med}{fin}"
    if ini in JQX_Y_INITIALS and "ü" in body:
        # j q x y 遇 ü / üe / üan / ün 时省略两点，但读音仍为 ü
        body = body.replace("ü", "u")
        dropped_dots = True
        rule_note = "小 ü 有礼貌，见了 j q x y 就脱帽（去掉两点还读 ü）！"
    elif ini in ("n", "l") and "ü" in body:
        dropped_dots = False
        rule_note = f"注意：{ini} 和 ü 相拼时不能去掉两点，要保留 {ini}{body} 哦！"
    elif med:
        rule_note = "三拼音节口诀：声轻介快韵母响，三音连读很顺当！"
    elif ini:
        rule_note = "两拼音节口诀：前音轻短后音重，两音相连猛一碰！"
    else:
        rule_note = "韵母直接读准声调！"

    plain = f"{ini}{body}"
    marked = apply_tone_mark(plain, tone)
    tone_idx = find_tone_vowel_index(plain)
    tone_target = plain[tone_idx] if tone_idx >= 0 else ""

    return {
        "initial": ini,
        "medial": med,
        "final": fin,
        "raw_concat": raw_concat,
        "plain": plain,
        "marked": marked,
        "tone": tone,
        "tone_name": TONE_NAMES[tone],
        "tone_target": tone_target,
        "dropped_dots": dropped_dots,
        "rule_note": rule_note,
        "is_three_part": bool(ini and med and fin),
        "is_whole_syllable": plain in WHOLE_SYLLABLES_16,
    }


@lru_cache(maxsize=1)
def load_pinyin_curriculum(path: Path | None = None) -> dict[str, Any]:
    """加载权威 5 阶段汉语拼音教学大纲数据（弱网后端按需查询用）。"""
    target = path or PINYIN_CURRICULUM_PATH
    return json.loads(target.read_text("utf-8"))


def validate_pinyin_pack_coverage(pack_data: dict[str, Any]) -> dict[str, Any]:
    """审计拼音课程包是否 100% 覆盖 23 声母、24 韵母、16 整体认读与核心拼读/标调规则。"""
    covered_initials: set[str] = set()
    covered_finals: set[str] = set()
    covered_whole: set[str] = set()
    covered_tones: set[int] = set()
    has_tone_rule_quiz = False
    has_two_part_blend = False
    has_three_part_blend = False
    jqxy_drop_initials: set[str] = set()
    nl_keep_initials: set[str] = set()
    has_bdpq_confusable = False
    has_flat_retro_confusable = False
    has_nasal_confusable = False
    has_word_bridge = False
    has_speak_enabled = False
    lesson_count = 0

    for w in pack_data.get("weeks", []):
        for les in w.get("lessons", []):
            if les.get("template") != "pinyin_magic":
                continue
            lesson_count += 1
            args = les.get("args") or {}
            mode = str(args.get("mode") or "")

            # 从 cards 收集声韵母与整体认读覆盖
            for c in args.get("cards", []):
                sym = strip_tone_marks(c.get("symbol", ""))
                kind = str(c.get("kind") or "")
                if kind == "initial" and sym in INITIALS_23:
                    covered_initials.add(sym)
                elif kind in ("single_final", "compound_final", "special_final", "front_nasal", "back_nasal", "final") and sym in FINALS_24:
                    covered_finals.add(sym)
                elif kind == "whole" and sym in WHOLE_SYLLABLES_16:
                    covered_whole.add(sym)
                else:
                    if sym in INITIALS_23:
                        covered_initials.add(sym)
                    if sym in FINALS_24:
                        covered_finals.add(sym)
                    if sym in WHOLE_SYLLABLES_16:
                        covered_whole.add(sym)

            # 从 tone_slide 收集声调与标调规则覆盖
            for r in args.get("tone_rounds", []):
                t = r.get("tone")
                if isinstance(t, int) and t in (0, 1, 2, 3, 4):
                    covered_tones.add(t)
                if r.get("kind") == "mark_rule":
                    has_tone_rule_quiz = True
                base_sym = strip_tone_marks(r.get("syllable") or r.get("base") or "")
                if base_sym in FINALS_24:
                    covered_finals.add(base_sym)

            # 从 blend_factory 收集两拼/三拼与 j q x y + ü 规则覆盖
            for br in args.get("blend_rounds", []):
                ini = str(br.get("initial") or "").strip().lower()
                med = str(br.get("medial") or "").strip().lower().replace("v", "ü")
                fin = strip_tone_marks(br.get("final") or "")
                tone = int(br.get("tone", 1))
                if tone in (0, 1, 2, 3, 4):
                    covered_tones.add(tone)
                if ini in INITIALS_23:
                    covered_initials.add(ini)
                if fin in FINALS_24:
                    covered_finals.add(fin)
                if ini and med and fin:
                    has_three_part_blend = True
                elif ini and fin:
                    has_two_part_blend = True
                if ini in JQX_Y_INITIALS and ("ü" in fin or med == "ü"):
                    jqxy_drop_initials.add(ini)
                if ini in ("n", "l") and ("ü" in fin or med == "ü"):
                    nl_keep_initials.add(ini)

            # 从 confusable_lab 收集易混音专项与开口跟读覆盖
            if mode == "confusable_lab":
                if args.get("allow_voice") is not False:
                    has_speak_enabled = True
                syms_in_lesson: set[str] = set()
                for c in args.get("pairs", []):
                    for item in c.get("items", []):
                        s = strip_tone_marks(item.get("symbol", ""))
                        syms_in_lesson.add(s)
                        if s in INITIALS_23:
                            covered_initials.add(s)
                        if s in FINALS_24:
                            covered_finals.add(s)
                for q in args.get("challenges", []):
                    ans = strip_tone_marks(q.get("answer", ""))
                    syms_in_lesson.add(ans)
                    if ans in INITIALS_23:
                        covered_initials.add(ans)
                    if ans in FINALS_24:
                        covered_finals.add(ans)
                    if ans in WHOLE_SYLLABLES_16:
                        covered_whole.add(ans)
                if {"b", "d", "p", "q"} <= syms_in_lesson:
                    has_bdpq_confusable = True
                if {"z", "zh", "c", "ch", "s", "sh"} <= syms_in_lesson:
                    has_flat_retro_confusable = True
                if {"an", "ang", "en", "eng", "in", "ing"} <= syms_in_lesson:
                    has_nasal_confusable = True

            # 从 word_bridge 收集看拼音识词/短句拼读综合关
            if mode == "word_bridge" and args.get("bridge_rounds"):
                has_word_bridge = True
                for wr in args.get("bridge_rounds", []):
                    for tok in str(wr.get("pinyin") or "").split():
                        t = detect_tone(tok)
                        covered_tones.add(t)

    missing_initials = [x for x in INITIALS_23 if x not in covered_initials]
    missing_finals = [x for x in FINALS_24 if x not in covered_finals]
    missing_whole = [x for x in WHOLE_SYLLABLES_16 if x not in covered_whole]
    missing_tones = [t for t in (0, 1, 2, 3, 4) if t not in covered_tones]
    missing_jqxy = [x for x in ("j", "q", "x", "y") if x not in jqxy_drop_initials]

    return {
        "lesson_count": lesson_count,
        "initials": {
            "target": len(INITIALS_23),
            "covered": len(covered_initials),
            "missing": missing_initials,
        },
        "finals": {
            "target": len(FINALS_24),
            "covered": len(covered_finals),
            "missing": missing_finals,
        },
        "whole_syllables": {
            "target": len(WHOLE_SYLLABLES_16),
            "covered": len(covered_whole),
            "missing": missing_whole,
        },
        "tones": {
            "covered": sorted(covered_tones),
            "missing": missing_tones,
            "has_tone_rule_quiz": has_tone_rule_quiz,
        },
        "rules": {
            "has_two_part_blend": has_two_part_blend,
            "has_three_part_blend": has_three_part_blend,
            "jqxy_drop_initials": sorted(jqxy_drop_initials),
            "missing_jqxy_drop": missing_jqxy,
            "nl_keep_initials": sorted(nl_keep_initials),
            "has_bdpq_confusable": has_bdpq_confusable,
            "has_flat_retro_confusable": has_flat_retro_confusable,
            "has_nasal_confusable": has_nasal_confusable,
            "has_word_bridge": has_word_bridge,
            "has_speak_enabled": has_speak_enabled,
        },
        "complete": (
            not missing_initials
            and not missing_finals
            and not missing_whole
            and not missing_tones
            and has_tone_rule_quiz
            and has_two_part_blend
            and has_three_part_blend
            and not missing_jqxy
            and has_bdpq_confusable
            and has_flat_retro_confusable
            and has_nasal_confusable
            and has_word_bridge
            and has_speak_enabled
        ),
    }
