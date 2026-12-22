#!/usr/bin/env python3
"""构建小小AI启蒙岛独立英语自然拼读课程包 courses/english/course-pack.json（目标 #797 / #790 G-P0-05）。

结构（5 周共 24 关，覆盖 K小班–G2 全部 13 个 english.* 知识点）：
- 第 1 周（K小班–K中班 · 磨耳朵与 26 字母精灵认知，5 关）：韵律具象词 + A–G / H–N / O–U / V–Z 大小写字母与生活主题词
- 第 2 周（K大班 · 26 字母自然拼读本音与 RAZ A–C 绘本句，5 关）：s-a-t-p-i-n / c-k-e-h-r-m-d / g-o-u-l-f-b / j-z-w-v-y-x-q + RAZ A–C 重复句式
- 第 3 周（K大班–G1 · CVC 拼读小火车 5 组短元音，5 关）：短元音 a / e / i / o / u 共 25 个高频 CVC 词拼读组装
- 第 4 周（G1 · Magic-e 魔法棒与 Dolch 高频词，5 关）：a_e / i_e / o_e & u_e 变身工坊 + Dolch 高频词气泡与校园交际短句
- 第 5 周（G2 · 二合字母 Digraphs / 辅音连缀与桥梁阅读拼句，4 关）：sh/ch + th/ph/wh + ee/oo/bl/st + There be / can & Wh- 桥梁拼句
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.phonics_rules import PHONICS_ALPHABET, validate_english_pack_coverage  # noqa: E402
from generator.validator import validate_course_pack  # noqa: E402

ALPHA_BY_LOWER = {item["lower"]: item for item in PHONICS_ALPHABET}


def _meta(
    kps: list[str],
    difficulty: str,
    age_range: str,
    stage_codes: list[str],
    tags: list[str],
    goals: list[str],
    secondary_categories: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "category": "english",
        "secondary_categories": secondary_categories if secondary_categories is not None else ["language"],
        "knowledge_points": kps,
        "difficulty": difficulty,
        "age_range": age_range,
        "stage_codes": stage_codes,
        "tags": tags,
        "learning_goals": goals,
    }


def _alpha_cards(letters: str, mode_kind: str = "sound") -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for ch in letters:
        info = ALPHA_BY_LOWER[ch]
        up, lo = info["letter"], info["lower"]
        if mode_kind == "form":
            chant = f"Big {up}, small {lo}, {info['word']} ({info['meaning']})!"
            speak = f"{up}, {info['word']}"
            sound_speak = f"{up}, {info['sound_cue']}, {info['word']}"
        else:
            chant = f"{up} says {info['ipa']}, {info['sound_cue']} {info['sound_cue']} {info['word']}!"
            speak = f"{up}, {info['sound_cue']}, {info['word']}"
            sound_speak = f"{info['sound_cue']}, {info['word']}"
        cards.append(
            {
                "id": f"let-{lo}",
                "letter": lo,
                "display": f"{up}{lo}",
                "ipa": info["ipa"],
                "sound_cue": info["sound_cue"],
                "chant": chant,
                "word": info["word"],
                "meaning": info["meaning"],
                "speak": speak,
                "sound_speak": sound_speak,
                "quiz_kind": "initial_match" if mode_kind == "form" else "sound_to_letter",
                "token": info["token"],
            }
        )
    return cards


def build_pack() -> dict[str, Any]:
    outfits = [
        {"id": "dino_hat", "name": "恐龙帽", "stars_required": 0},
        {"id": "space_helmet", "name": "太空盔", "stars_required": 3},
        {"id": "magic_hat", "name": "魔法帽", "stars_required": 4},
        {"id": "doctor_glasses", "name": "博士镜", "stars_required": 5},
        {"id": "crown", "name": "小皇冠", "stars_required": 6},
    ]

    # ---------- 第 1 周：K小班–K中班 · 磨耳朵韵律与 26 字母大小写认读（5 关） ----------
    week1 = {
        "week": 1,
        "stage": "K小班–K中班",
        "title": "第 1 周 · 磨耳朵韵律与 26 字母精灵（K小班–K中班）",
        "summary": "从英语韵律儿歌与高频具象词起步，分四组趣味认读 26 个大小写字母与生活主题表达（RAZ aa–A）。",
        "lessons": [
            {
                "id": "en-k34-rhyme-animals",
                "title": "韵律磨耳朵 · 动物水果与打招呼",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "韵律磨耳朵 · 动物水果问候",
                    "theme": "meadow",
                    "mode": "letter_sounds",
                    "focus": "rhyme",
                    "stage_label": "幼儿园小班 · K小班",
                    "seed": 79701,
                    "cards": [
                        {
                            "id": "rhyme-hello",
                            "letter": "Hi",
                            "display": "Hello!",
                            "ipa": "/həˈləʊ/",
                            "sound_cue": "he-llo",
                            "chant": "Clap, clap! Hello, friend! Nice to meet you!",
                            "word": "Hello",
                            "meaning": "你好",
                            "speak": "Hello! Hello, friend!",
                            "sound_speak": "Hello",
                            "quiz_kind": "initial_match",
                            "token": "sun:yellow",
                        },
                        {
                            "id": "rhyme-apple",
                            "letter": "Aa",
                            "display": "Apple",
                            "ipa": "/ˈæpl/",
                            "sound_cue": "ap-ple",
                            "chant": "Red, red apple! Yummy, yummy apple!",
                            "word": "apple",
                            "meaning": "红苹果",
                            "speak": "Red apple, apple",
                            "sound_speak": "apple",
                            "quiz_kind": "initial_match",
                            "token": "apple:red",
                        },
                        {
                            "id": "rhyme-cat",
                            "letter": "Cc",
                            "display": "Cat",
                            "ipa": "/kæt/",
                            "sound_cue": "cat",
                            "chant": "Meow, meow! Little orange cat!",
                            "word": "cat",
                            "meaning": "小猫咪",
                            "speak": "Little cat, cat",
                            "sound_speak": "cat",
                            "quiz_kind": "initial_match",
                            "token": "cat:orange",
                        },
                        {
                            "id": "rhyme-duck",
                            "letter": "Dd",
                            "display": "Duck",
                            "ipa": "/dʌk/",
                            "sound_cue": "duck",
                            "chant": "Quack, quack! Yellow little duck!",
                            "word": "duck",
                            "meaning": "小黄鸭",
                            "speak": "Yellow duck, duck",
                            "sound_speak": "duck",
                            "quiz_kind": "initial_match",
                            "token": "duck:yellow",
                        },
                        {
                            "id": "rhyme-bye",
                            "letter": "Bye",
                            "display": "Bye-bye!",
                            "ipa": "/ˈbaɪbaɪ/",
                            "sound_cue": "bye-bye",
                            "chant": "Wave your hand! Bye-bye, thank you!",
                            "word": "Bye-bye",
                            "meaning": "再见",
                            "speak": "Bye-bye! Thank you!",
                            "sound_speak": "Bye-bye",
                            "quiz_kind": "initial_match",
                            "token": "star:yellow",
                        },
                    ],
                },
                "subtitle": "点一点绘本词卡跟着英文节奏拍手跟读，再盲听找出对应小宝贝！",
                "meta": _meta(
                    ["english.rhyme_rhythm", "english.basic_concrete_words", "language.listening_instruction"],
                    "L1",
                    "3-4",
                    ["preschool_3_4"],
                    ["韵律儿歌", "具象词", "基础问候", "RAZ-aa"],
                    ["听辨英文韵律节奏与常见动物水果词，熟悉 Hello / Bye-bye 礼貌问候"],
                ),
            },
            {
                "id": "en-k45-alpha-ag",
                "title": "字母精灵屋 ① · Aa–Gg 大小写",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "字母精灵屋 ① · Aa–Gg",
                    "theme": "meadow",
                    "mode": "letter_sounds",
                    "focus": "form",
                    "stage_label": "幼儿园中班 · K中班",
                    "seed": 79702,
                    "cards": _alpha_cards("abcdefg", "form"),
                },
                "subtitle": "认识大字母和小字母 Aa 到 Gg，点卡片听读生活具象词！",
                "meta": _meta(
                    ["english.alphabet_26_forms", "english.daily_themes_intro", "language.listening_instruction"],
                    "L1",
                    "4-5",
                    ["preschool_4_5"],
                    ["26字母", "大小写", "A-G", "RAZ-A"],
                    ["认读英文字母 Aa–Gg 大小写字形并关联常见水果动物主题词"],
                ),
            },
            {
                "id": "en-k45-alpha-hn",
                "title": "字母精灵屋 ② · Hh–Nn 大小写",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "字母精灵屋 ② · Hh–Nn",
                    "theme": "ocean",
                    "mode": "letter_sounds",
                    "focus": "form",
                    "stage_label": "幼儿园中班 · K中班",
                    "seed": 79703,
                    "cards": _alpha_cards("hijklmn", "form"),
                },
                "subtitle": "跟着字母精灵探索 Hh 到 Nn，听音辨出大小写字母！",
                "meta": _meta(
                    ["english.alphabet_26_forms", "english.daily_themes_intro", "language.listening_instruction"],
                    "L1",
                    "4-5",
                    ["preschool_4_5"],
                    ["26字母", "大小写", "H-N"],
                    ["认读英文字母 Hh–Nn 大小写字形并积累自然与食物基础词"],
                ),
            },
            {
                "id": "en-k45-alpha-ou",
                "title": "字母精灵屋 ③ · Oo–Uu 大小写",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "字母精灵屋 ③ · Oo–Uu",
                    "theme": "forest",
                    "mode": "letter_sounds",
                    "focus": "form",
                    "stage_label": "幼儿园中班 · K中班",
                    "seed": 79704,
                    "cards": _alpha_cards("opqrstu", "form"),
                },
                "subtitle": "点亮森林里的字母精灵 Oo 到 Uu，完成盲听找字母闯关！",
                "meta": _meta(
                    ["english.alphabet_26_forms", "english.daily_themes_intro", "language.listening_instruction"],
                    "L1",
                    "4-5",
                    ["preschool_4_5"],
                    ["26字母", "大小写", "O-U"],
                    ["认读英文字母 Oo–Uu 大小写字形并听辨水果动物高频词"],
                ),
            },
            {
                "id": "en-k45-alpha-vz",
                "title": "字母精灵屋 ④ · Vv–Zz 与生活句",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "字母精灵屋 ④ · Vv–Zz",
                    "theme": "night",
                    "mode": "letter_sounds",
                    "focus": "form",
                    "stage_label": "幼儿园中班 · K中班",
                    "seed": 79705,
                    "cards": _alpha_cards("vwxyz", "form"),
                },
                "subtitle": "集齐最后五位字母精灵 Vv 到 Zz，26 个英文字母大团圆！",
                "meta": _meta(
                    ["english.alphabet_26_forms", "english.daily_themes_intro", "language.listening_instruction"],
                    "L1",
                    "4-5",
                    ["preschool_4_5"],
                    ["26字母", "大小写", "V-Z"],
                    ["认读英文字母 Vv–Zz 大小写字形，完成 26 字母表整体认知"],
                ),
            },
        ],
    }

    # ---------- 第 2 周：K大班 · 26 字母自然拼读本音与 RAZ A–C 绘本句（5 关） ----------
    week2 = {
        "week": 2,
        "stage": "K大班 · 幼小衔接",
        "title": "第 2 周 · 26 字母自然拼读本音与 RAZ A–C（K大班）",
        "summary": "按 Jolly Phonics 高效分组掌握 26 字母自然拼读本音（Letter Sounds），衔接 RAZ A–C 绘本重复句式听读。",
        "lessons": [
            {
                "id": "en-k56-sounds-1",
                "title": "自然拼读本音 ① · s a t p i n",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "自然拼读本音 ① · s a t p i n",
                    "theme": "meadow",
                    "mode": "letter_sounds",
                    "focus": "sound",
                    "stage_label": "幼儿园大班 · K大班",
                    "seed": 79706,
                    "cards": _alpha_cards("satpin", "sound"),
                },
                "subtitle": "先听 s a t p i n 六个高频自然拼读本音，再靠小耳朵盲听通关！",
                "meta": _meta(
                    ["english.letter_sounds_26", "language.listening_instruction"],
                    "L2",
                    "5-6",
                    ["preschool_5_6"],
                    ["LetterSounds", "自然本音", "satpin"],
                    ["准确区分 s/a/t/p/i/n 的字母名与自然拼读本音并完成盲听辨识"],
                ),
            },
            {
                "id": "en-k56-sounds-2",
                "title": "自然拼读本音 ② · c k e h r m d",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "自然拼读本音 ② · c k e h r m d",
                    "theme": "ocean",
                    "mode": "letter_sounds",
                    "focus": "sound",
                    "stage_label": "幼儿园大班 · K大班",
                    "seed": 79707,
                    "cards": _alpha_cards("ckehrmd", "sound"),
                },
                "subtitle": "聆听 c k e h r m d 的自然拼读本音，找找每个词的首音字母！",
                "meta": _meta(
                    ["english.letter_sounds_26", "language.listening_instruction"],
                    "L2",
                    "5-6",
                    ["preschool_5_6"],
                    ["LetterSounds", "自然本音", "ckehrmd"],
                    ["掌握 c/k/e/h/r/m/d 的自然拼读本音并建立音形对应"],
                ),
            },
            {
                "id": "en-k56-sounds-3",
                "title": "自然拼读本音 ③ · g o u l f b",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "自然拼读本音 ③ · g o u l f b",
                    "theme": "forest",
                    "mode": "letter_sounds",
                    "focus": "sound",
                    "stage_label": "幼儿园大班 · K大班",
                    "seed": 79708,
                    "cards": _alpha_cards("goulfb", "sound"),
                },
                "subtitle": "探索森林里的 g o u l f b 字母音，听清短元音 o 和 u 的区别！",
                "meta": _meta(
                    ["english.letter_sounds_26", "language.listening_instruction"],
                    "L2",
                    "5-6",
                    ["preschool_5_6"],
                    ["LetterSounds", "自然本音", "goulfb"],
                    ["掌握 g/o/u/l/f/b 的自然拼读本音与词首听音配对"],
                ),
            },
            {
                "id": "en-k56-sounds-4",
                "title": "自然拼读本音 ④ · j z w v y x q",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "自然拼读本音 ④ · j z w v y x q",
                    "theme": "night",
                    "mode": "letter_sounds",
                    "focus": "sound",
                    "stage_label": "幼儿园大班 · K大班",
                    "seed": 79709,
                    "cards": _alpha_cards("jzwvyxq", "sound"),
                },
                "subtitle": "收官 26 字母自然本音 j z w v y x q，准备开启拼读小火车！",
                "meta": _meta(
                    ["english.letter_sounds_26", "language.listening_instruction"],
                    "L2",
                    "5-6",
                    ["preschool_5_6"],
                    ["LetterSounds", "自然本音", "jzwvyxq"],
                    ["完整掌握全部 26 个英文字母的自然拼读本音"],
                ),
            },
            {
                "id": "en-k56-raz-ac",
                "title": "RAZ A–C 绘本句 · I like & It is a",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "RAZ A–C 绘本句 · 看图拼句",
                    "theme": "meadow",
                    "mode": "sight_words",
                    "stage_label": "幼儿园大班 · RAZ A–C",
                    "allow_voice": True,
                    "seed": 79710,
                    "sight_rounds": [
                        {
                            "kind": "sentence_fill",
                            "answer": "apple",
                            "options": ["apple", "fish", "duck"],
                            "sentence_template": "I like the red ___.",
                            "full_sentence": "I like the red apple.",
                            "meaning": "我喜欢这个红苹果。",
                            "prompt": "看图把正确的水果英文词放进句子里！",
                            "speak": "I like the red apple.",
                            "token": "apple:red",
                        },
                        {
                            "kind": "sentence_fill",
                            "answer": "cat",
                            "options": ["cat", "sun", "leaf"],
                            "sentence_template": "It is a cute ___.",
                            "full_sentence": "It is a cute cat.",
                            "meaning": "这是一只可爱的小猫。",
                            "prompt": "看图把小动物词块放进空白处！",
                            "speak": "It is a cute cat.",
                            "token": "cat:orange",
                        },
                        {
                            "kind": "sentence_fill",
                            "answer": "sun",
                            "options": ["sun", "bear", "pear"],
                            "sentence_template": "Look at the bright ___.",
                            "full_sentence": "Look at the bright sun.",
                            "meaning": "看这颗明亮的太阳。",
                            "prompt": "把对应的自然事物词块拖进句子空白处！",
                            "speak": "Look at the bright sun.",
                            "token": "sun:yellow",
                        },
                        {
                            "kind": "sentence_fill",
                            "answer": "fish",
                            "options": ["fish", "moon", "egg"],
                            "sentence_template": "I see a little ___.",
                            "full_sentence": "I see a little fish.",
                            "meaning": "我看见一条小鱼。",
                            "prompt": "把画里的小动物词块放进句子空白处吧！",
                            "speak": "I see a little fish.",
                            "token": "fish:orange",
                        },
                    ],
                },
                "subtitle": "借助绘本图画补全 RAZ A–C 重复句式，还能开口跟读哦！",
                "meta": _meta(
                    ["english.raz_ac_picture_reading", "english.daily_themes_intro", "language.listening_instruction"],
                    "L2",
                    "5-6",
                    ["preschool_5_6"],
                    ["RAZ-AC", "绘本句型", "I-like", "It-is-a"],
                    ["借助图画线索听读理解 RAZ A–C 高频重复句型并完成语境拼句"],
                ),
            },
        ],
    }

    # ---------- 第 3 周：K大班–G1 · CVC 拼读小火车 5 组短元音（5 关） ----------
    week3 = {
        "week": 3,
        "stage": "K大班–G1",
        "title": "第 3 周 · CVC 拼读小火车（5 组短元音 a/e/i/o/u）",
        "summary": "动手拖拽或点击组装首辅音 + 短元音 + 尾辅音三节车厢，实时分段拼读掌握 25 个核心 CVC 词族。",
        "lessons": [
            {
                "id": "en-cvc-short-a",
                "title": "CVC 小火车 ① · 短元音 a 词族",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "CVC 小火车 ① · 短元音 a",
                    "theme": "meadow",
                    "mode": "cvc_train",
                    "stage_label": "幼小衔接 · K大班–G1",
                    "seed": 79711,
                    "cvc_rounds": [
                        {"onset": "c", "vowel": "a", "coda": "t", "word": "cat", "ipa": "/kæt/", "meaning": "小猫", "onset_choices": ["c", "b", "m"], "vowel_choices": ["a", "e", "o"], "coda_choices": ["t", "p", "g"], "speak": "c, a, t, cat", "token": "cat:orange"},
                        {"onset": "b", "vowel": "a", "coda": "t", "word": "bat", "ipa": "/bæt/", "meaning": "蝙蝠", "onset_choices": ["b", "c", "h"], "vowel_choices": ["a", "i", "u"], "coda_choices": ["t", "n", "d"], "speak": "b, a, t, bat", "token": "bat:purple"},
                        {"onset": "h", "vowel": "a", "coda": "t", "word": "hat", "ipa": "/hæt/", "meaning": "帽子", "onset_choices": ["h", "r", "p"], "vowel_choices": ["a", "e", "o"], "coda_choices": ["t", "g", "p"], "speak": "h, a, t, hat", "token": "triangle:yellow"},
                        {"onset": "m", "vowel": "a", "coda": "p", "word": "map", "ipa": "/mæp/", "meaning": "地图", "onset_choices": ["m", "c", "f"], "vowel_choices": ["a", "i", "o"], "coda_choices": ["p", "t", "n"], "speak": "m, a, p, map", "token": "mountain:green"},
                        {"onset": "b", "vowel": "a", "coda": "g", "word": "bag", "ipa": "/bæɡ/", "meaning": "书包", "onset_choices": ["b", "d", "t"], "vowel_choices": ["a", "e", "u"], "coda_choices": ["g", "t", "p"], "speak": "b, a, g, bag", "token": "box:brown"},
                    ],
                },
                "subtitle": "把首辅音、短元音 a 和尾辅音装上车厢，拼出 cat / bat / hat / map / bag！",
                "meta": _meta(
                    ["english.phonics_cvc_short_vowels", "english.letter_sounds_26"],
                    "L2",
                    "5-7",
                    ["preschool_5_6", "grade1_up"],
                    ["CVC", "短元音a", "拼读小火车"],
                    ["掌握短元音 a 的 CVC 拼合解码（-at / -ap / -ag 词族）"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-cvc-short-e",
                "title": "CVC 小火车 ② · 短元音 e 词族",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "CVC 小火车 ② · 短元音 e",
                    "theme": "ocean",
                    "mode": "cvc_train",
                    "stage_label": "幼小衔接 · K大班–G1",
                    "seed": 79712,
                    "cvc_rounds": [
                        {"onset": "b", "vowel": "e", "coda": "d", "word": "bed", "ipa": "/bed/", "meaning": "小床", "onset_choices": ["b", "r", "p"], "vowel_choices": ["e", "a", "i"], "coda_choices": ["d", "t", "n"], "speak": "b, e, d, bed", "token": "square:blue"},
                        {"onset": "r", "vowel": "e", "coda": "d", "word": "red", "ipa": "/red/", "meaning": "红色", "onset_choices": ["r", "b", "h"], "vowel_choices": ["e", "o", "u"], "coda_choices": ["d", "g", "t"], "speak": "r, e, d, red", "token": "circle:red"},
                        {"onset": "h", "vowel": "e", "coda": "n", "word": "hen", "ipa": "/hen/", "meaning": "母鸡", "onset_choices": ["h", "p", "t"], "vowel_choices": ["e", "a", "i"], "coda_choices": ["n", "t", "d"], "speak": "h, e, n, hen", "token": "bird:orange"},
                        {"onset": "p", "vowel": "e", "coda": "n", "word": "pen", "ipa": "/pen/", "meaning": "钢笔", "onset_choices": ["p", "m", "n"], "vowel_choices": ["e", "a", "o"], "coda_choices": ["n", "t", "g"], "speak": "p, e, n, pen", "token": "toothbrush:blue"},
                        {"onset": "n", "vowel": "e", "coda": "t", "word": "net", "ipa": "/net/", "meaning": "渔网", "onset_choices": ["n", "p", "w"], "vowel_choices": ["e", "i", "u"], "coda_choices": ["t", "n", "d"], "speak": "n, e, t, net", "token": "fish:blue"},
                    ],
                },
                "subtitle": "装上短元音 e 车厢，拼读 bed / red / hen / pen / net！",
                "meta": _meta(
                    ["english.phonics_cvc_short_vowels", "english.letter_sounds_26"],
                    "L2",
                    "5-7",
                    ["preschool_5_6", "grade1_up"],
                    ["CVC", "短元音e", "拼读小火车"],
                    ["掌握短元音 e 的 CVC 拼合解码（-ed / -en / -et 词族）"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-cvc-short-i",
                "title": "CVC 小火车 ③ · 短元音 i 词族",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "CVC 小火车 ③ · 短元音 i",
                    "theme": "forest",
                    "mode": "cvc_train",
                    "stage_label": "幼小衔接 · K大班–G1",
                    "seed": 79713,
                    "cvc_rounds": [
                        {"onset": "p", "vowel": "i", "coda": "g", "word": "pig", "ipa": "/pɪɡ/", "meaning": "小猪", "onset_choices": ["p", "b", "d"], "vowel_choices": ["i", "a", "e"], "coda_choices": ["g", "t", "n"], "speak": "p, i, g, pig", "token": "heart:pink"},
                        {"onset": "b", "vowel": "i", "coda": "g", "word": "big", "ipa": "/bɪɡ/", "meaning": "大大的", "onset_choices": ["b", "p", "f"], "vowel_choices": ["i", "o", "u"], "coda_choices": ["g", "d", "p"], "speak": "b, i, g, big", "token": "elephant:gray"},
                        {"onset": "s", "vowel": "i", "coda": "t", "word": "sit", "ipa": "/sɪt/", "meaning": "坐下", "onset_choices": ["s", "k", "h"], "vowel_choices": ["i", "a", "e"], "coda_choices": ["t", "n", "g"], "speak": "s, i, t, sit", "token": "bear:brown"},
                        {"onset": "p", "vowel": "i", "coda": "n", "word": "pin", "ipa": "/pɪn/", "meaning": "大头针", "onset_choices": ["p", "w", "b"], "vowel_choices": ["i", "e", "o"], "coda_choices": ["n", "t", "g"], "speak": "p, i, n, pin", "token": "star:yellow"},
                        {"onset": "k", "vowel": "i", "coda": "d", "word": "kid", "ipa": "/kɪd/", "meaning": "小朋友", "onset_choices": ["k", "l", "h"], "vowel_choices": ["i", "a", "u"], "coda_choices": ["d", "t", "n"], "speak": "k, i, d, kid", "token": "flower:pink"},
                    ],
                },
                "subtitle": "装上短元音 i 车厢，拼读 pig / big / sit / pin / kid！",
                "meta": _meta(
                    ["english.phonics_cvc_short_vowels", "english.letter_sounds_26"],
                    "L2",
                    "5-7",
                    ["preschool_5_6", "grade1_up"],
                    ["CVC", "短元音i", "拼读小火车"],
                    ["掌握短元音 i 的 CVC 拼合解码（-ig / -it / -in / -id 词族）"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-cvc-short-o",
                "title": "CVC 小火车 ④ · 短元音 o 词族",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "CVC 小火车 ④ · 短元音 o",
                    "theme": "meadow",
                    "mode": "cvc_train",
                    "stage_label": "幼小衔接 · K大班–G1",
                    "seed": 79714,
                    "cvc_rounds": [
                        {"onset": "d", "vowel": "o", "coda": "g", "word": "dog", "ipa": "/dɒɡ/", "meaning": "小狗", "onset_choices": ["d", "l", "f"], "vowel_choices": ["o", "a", "u"], "coda_choices": ["g", "p", "t"], "speak": "d, o, g, dog", "token": "dog:brown"},
                        {"onset": "h", "vowel": "o", "coda": "p", "word": "hop", "ipa": "/hɒp/", "meaning": "单脚跳", "onset_choices": ["h", "m", "t"], "vowel_choices": ["o", "a", "i"], "coda_choices": ["p", "t", "g"], "speak": "h, o, p, hop", "token": "rabbit:white"},
                        {"onset": "b", "vowel": "o", "coda": "x", "word": "box", "ipa": "/bɒks/", "meaning": "箱子", "onset_choices": ["b", "f", "p"], "vowel_choices": ["o", "e", "u"], "coda_choices": ["x", "t", "g"], "speak": "b, o, x, box", "token": "box:brown"},
                        {"onset": "p", "vowel": "o", "coda": "t", "word": "pot", "ipa": "/pɒt/", "meaning": "小锅", "onset_choices": ["p", "h", "d"], "vowel_choices": ["o", "a", "e"], "coda_choices": ["t", "p", "x"], "speak": "p, o, t, pot", "token": "bottle:blue"},
                        {"onset": "f", "vowel": "o", "coda": "x", "word": "fox", "ipa": "/fɒks/", "meaning": "狐狸", "onset_choices": ["f", "b", "d"], "vowel_choices": ["o", "i", "u"], "coda_choices": ["x", "g", "t"], "speak": "f, o, x, fox", "token": "paw:orange"},
                    ],
                },
                "subtitle": "装上短元音 o 车厢，拼读 dog / hop / box / pot / fox！",
                "meta": _meta(
                    ["english.phonics_cvc_short_vowels", "english.letter_sounds_26"],
                    "L2",
                    "5-7",
                    ["preschool_5_6", "grade1_up"],
                    ["CVC", "短元音o", "拼读小火车"],
                    ["掌握短元音 o 的 CVC 拼合解码（-og / -op / -ox / -ot 词族）"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-cvc-short-u",
                "title": "CVC 小火车 ⑤ · 短元音 u 词族",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "CVC 小火车 ⑤ · 短元音 u",
                    "theme": "night",
                    "mode": "cvc_train",
                    "stage_label": "幼小衔接 · K大班–G1",
                    "seed": 79715,
                    "cvc_rounds": [
                        {"onset": "s", "vowel": "u", "coda": "n", "word": "sun", "ipa": "/sʌn/", "meaning": "太阳", "onset_choices": ["s", "r", "f"], "vowel_choices": ["u", "a", "o"], "coda_choices": ["n", "g", "p"], "speak": "s, u, n, sun", "token": "sun:yellow"},
                        {"onset": "b", "vowel": "u", "coda": "s", "word": "bus", "ipa": "/bʌs/", "meaning": "公交车", "onset_choices": ["b", "c", "r"], "vowel_choices": ["u", "a", "e"], "coda_choices": ["s", "g", "t"], "speak": "b, u, s, bus", "token": "rocket:blue"},
                        {"onset": "c", "vowel": "u", "coda": "p", "word": "cup", "ipa": "/kʌp/", "meaning": "茶杯", "onset_choices": ["c", "p", "s"], "vowel_choices": ["u", "o", "i"], "coda_choices": ["p", "t", "n"], "speak": "c, u, p, cup", "token": "bottle:blue"},
                        {"onset": "b", "vowel": "u", "coda": "g", "word": "bug", "ipa": "/bʌɡ/", "meaning": "小虫子", "onset_choices": ["b", "r", "h"], "vowel_choices": ["u", "a", "o"], "coda_choices": ["g", "n", "p"], "speak": "b, u, g, bug", "token": "butterfly:pink"},
                        {"onset": "r", "vowel": "u", "coda": "g", "word": "rug", "ipa": "/rʌɡ/", "meaning": "小地毯", "onset_choices": ["r", "b", "m"], "vowel_choices": ["u", "e", "o"], "coda_choices": ["g", "t", "n"], "speak": "r, u, g, rug", "token": "square:orange"},
                    ],
                },
                "subtitle": "集齐短元音 u 车厢，拼读 sun / bus / cup / bug / rug！",
                "meta": _meta(
                    ["english.phonics_cvc_short_vowels", "english.letter_sounds_26"],
                    "L2",
                    "5-7",
                    ["preschool_5_6", "grade1_up"],
                    ["CVC", "短元音u", "拼读小火车"],
                    ["掌握短元音 u 的 CVC 拼合解码，完成 5 组短元音全覆盖"],
                    secondary_categories=[],
                ),
            },
        ],
    }

    # ---------- 第 4 周：G1 · Magic-e 魔法棒与 Dolch 高频词（5 关） ----------
    week4 = {
        "week": 4,
        "stage": "小学一年级 · G1",
        "title": "第 4 周 · Magic-e 魔法棒与 Dolch 高频词（G1）",
        "summary": "挥动 Magic-e 魔法棒见证 a_e / i_e / o_e / u_e 短元音变长元音，捕捉 Dolch 高频词并完成 RAZ D–J 语境拼句。",
        "lessons": [
            {
                "id": "en-g1-magic-ae",
                "title": "Magic-e 魔法棒 ① · a_e 长元音变身",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "Magic-e 魔法棒 ① · a_e",
                    "theme": "night",
                    "mode": "magic_e",
                    "stage_label": "小学一年级 · G1上",
                    "seed": 79716,
                    "magic_rounds": [
                        {
                            "kind": "magic_e", "base_word": "cap", "magic_word": "cape", "vowel": "a",
                            "base_ipa": "/kæp/", "magic_ipa": "/keɪp/",
                            "base_meaning": "鸭舌帽", "magic_meaning": "魔法披风",
                            "base_token": "circle:blue", "magic_token": "star:yellow",
                            "quiz_target": "cape",
                            "prompt": "把魔法 e 放到 cap 词尾，听听短音 a 怎样变成长音 /eɪ/！",
                            "speak": "cap turns into cape",
                        },
                        {
                            "kind": "magic_e", "base_word": "tap", "magic_word": "tape", "vowel": "a",
                            "base_ipa": "/tæp/", "magic_ipa": "/teɪp/",
                            "base_meaning": "轻拍", "magic_meaning": "胶带",
                            "base_token": "drop:blue", "magic_token": "square:yellow",
                            "quiz_target": "tape",
                            "prompt": "挥动魔法 e 棒，把 tap 变成 tape 吧！",
                            "speak": "tap turns into tape",
                        },
                        {
                            "kind": "magic_e", "base_word": "can", "magic_word": "cane", "vowel": "a",
                            "base_ipa": "/kæn/", "magic_ipa": "/keɪn/",
                            "base_meaning": "易拉罐", "magic_meaning": "拐杖糖",
                            "base_token": "bottle:blue", "magic_token": "flower:pink",
                            "quiz_target": "can",
                            "prompt": "把魔法 e 放到 can 词尾变成 cane，再仔细听辨长短音！",
                            "speak": "can turns into cane",
                        },
                    ],
                },
                "subtitle": "把魔法 e 拖到词尾，看 cap→cape、tap→tape、can→cane 变身动画！",
                "meta": _meta(
                    ["english.phonics_magic_e_long_vowels", "english.phonics_cvc_short_vowels"],
                    "L2",
                    "6-7",
                    ["grade1_up"],
                    ["Magic-e", "a_e", "长元音"],
                    ["理解词尾不发音魔法 e 使短元音 a 变成长元音 /eɪ/ 的解码规律"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-g1-magic-ie",
                "title": "Magic-e 魔法棒 ② · i_e 长元音变身",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "Magic-e 魔法棒 ② · i_e",
                    "theme": "ocean",
                    "mode": "magic_e",
                    "stage_label": "小学一年级 · G1上",
                    "seed": 79717,
                    "magic_rounds": [
                        {
                            "kind": "magic_e", "base_word": "kit", "magic_word": "kite", "vowel": "i",
                            "base_ipa": "/kɪt/", "magic_ipa": "/kaɪt/",
                            "base_meaning": "工具箱", "magic_meaning": "大风筝",
                            "base_token": "box:brown", "magic_token": "diamond:blue",
                            "quiz_target": "kite",
                            "prompt": "把魔法 e 放到 kit 词尾，放飞大风筝 kite！",
                            "speak": "kit turns into kite",
                        },
                        {
                            "kind": "magic_e", "base_word": "pin", "magic_word": "pine", "vowel": "i",
                            "base_ipa": "/pɪn/", "magic_ipa": "/paɪn/",
                            "base_meaning": "别针", "magic_meaning": "松树",
                            "base_token": "star:yellow", "magic_token": "leaf:green",
                            "quiz_target": "pine",
                            "prompt": "挥动魔法 e 棒，把 pin 变成松树 pine！",
                            "speak": "pin turns into pine",
                        },
                        {
                            "kind": "magic_e", "base_word": "bit", "magic_word": "bite", "vowel": "i",
                            "base_ipa": "/bɪt/", "magic_ipa": "/baɪt/",
                            "base_meaning": "一小点", "magic_meaning": "咬一口",
                            "base_token": "apple_core:red", "magic_token": "apple:red",
                            "quiz_target": "bit",
                            "prompt": "把魔法 e 放到 bit 词尾变成 bite，再盲听区分长短音！",
                            "speak": "bit turns into bite",
                        },
                    ],
                },
                "subtitle": "施展 Magic-e 魔法，看 kit→kite、pin→pine、bit→bite 读音变化！",
                "meta": _meta(
                    ["english.phonics_magic_e_long_vowels", "english.phonics_cvc_short_vowels"],
                    "L2",
                    "6-7",
                    ["grade1_up"],
                    ["Magic-e", "i_e", "长元音"],
                    ["掌握 i_e 长元音 /aɪ/ 解码并能听音区分短音 i 与长音 i_e"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-g1-magic-oe-ue",
                "title": "Magic-e 魔法棒 ③ · o_e 与 u_e 变身",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "Magic-e 魔法棒 ③ · o_e & u_e",
                    "theme": "forest",
                    "mode": "magic_e",
                    "stage_label": "小学一年级 · G1上",
                    "seed": 79718,
                    "magic_rounds": [
                        {
                            "kind": "magic_e", "base_word": "hop", "magic_word": "hope", "vowel": "o",
                            "base_ipa": "/hɒp/", "magic_ipa": "/həʊp/",
                            "base_meaning": "单脚跳", "magic_meaning": "希望",
                            "base_token": "rabbit:white", "magic_token": "rainbow:red",
                            "quiz_target": "hope",
                            "prompt": "把魔法 e 放到 hop 词尾，看它变身成希望 hope！",
                            "speak": "hop turns into hope",
                        },
                        {
                            "kind": "magic_e", "base_word": "not", "magic_word": "note", "vowel": "o",
                            "base_ipa": "/nɒt/", "magic_ipa": "/nəʊt/",
                            "base_meaning": "不是", "magic_meaning": "音符纸条",
                            "base_token": "newspaper:white", "magic_token": "heart:pink",
                            "quiz_target": "note",
                            "prompt": "把魔法 e 放到 not 词尾，变身音符 note！",
                            "speak": "not turns into note",
                        },
                        {
                            "kind": "magic_e", "base_word": "cub", "magic_word": "cube", "vowel": "u",
                            "base_ipa": "/kʌb/", "magic_ipa": "/kjuːb/",
                            "base_meaning": "小熊幼崽", "magic_meaning": "正方体魔方",
                            "base_token": "bear:brown", "magic_token": "square:blue",
                            "quiz_target": "cube",
                            "prompt": "把魔法 e 放到 cub 词尾，变身正方体 cube！",
                            "speak": "cub turns into cube",
                        },
                    ],
                },
                "subtitle": "完成 o_e（hop→hope / not→note）与 u_e（cub→cube）全部 Magic-e 挑战！",
                "meta": _meta(
                    ["english.phonics_magic_e_long_vowels", "english.phonics_cvc_short_vowels"],
                    "L2",
                    "6-7",
                    ["grade1_up"],
                    ["Magic-e", "o_e", "u_e", "长元音"],
                    ["掌握 o_e 与 u_e 长元音规律，完成 Magic-e 核心元音家族覆盖"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-g1-sight-preprimer",
                "title": "高频词魔法气泡 ① · Dolch 核心词",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "高频词魔法气泡 ① · Dolch 核心词",
                    "theme": "meadow",
                    "mode": "sight_words",
                    "stage_label": "小学一年级 · Sight Words",
                    "allow_voice": True,
                    "seed": 79719,
                    "sight_rounds": [
                        {"kind": "bubble_catch", "answer": "the", "options": ["the", "and", "see", "can"], "meaning": "这个/那个", "prompt": "仔细听发音，戳破对应的高频词气泡！", "speak": "the", "token": "bubble:blue"},
                        {"kind": "bubble_catch", "answer": "see", "options": ["you", "see", "red", "big"], "meaning": "看见", "prompt": "仔细听魔法音球，抓住正确的高频词气泡！", "speak": "see", "token": "sun:yellow"},
                        {"kind": "bubble_catch", "answer": "look", "options": ["look", "play", "jump", "blue"], "meaning": "看一看", "prompt": "听准高频词读音，点破对应的泡泡！", "speak": "look", "token": "rainbow:red"},
                        {"kind": "bubble_catch", "answer": "and", "options": ["for", "and", "not", "one"], "meaning": "和/以及", "prompt": "听音辨认高频连接词，戳破魔法泡泡！", "speak": "and", "token": "heart:pink"},
                        {"kind": "sentence_fill", "answer": "can", "options": ["can", "the", "red"], "sentence_template": "I ___ jump high!", "full_sentence": "I can jump high!", "meaning": "我能跳得很高！", "prompt": "把合适的高频词放进句子空白处吧！", "speak": "I can jump high!", "token": "rabbit:white"},
                        {"kind": "sentence_fill", "answer": "you", "options": ["you", "big", "and"], "sentence_template": "How are ___ today?", "full_sentence": "How are you today?", "meaning": "你今天好吗？", "prompt": "把正确的高频人称词放进问候句里！", "speak": "How are you today?", "token": "star:yellow"},
                    ],
                },
                "subtitle": "盲听捕捉 Dolch 高频词气泡并语境拼句，点击和开口跟读都行！",
                "meta": _meta(
                    ["english.sight_words_dolch_100", "language.listening_instruction"],
                    "L2",
                    "6-7",
                    ["grade1_up"],
                    ["SightWords", "Dolch", "高频词", "气泡捕捉"],
                    ["瞬时认读 the / see / look / and / can / you 等 Dolch Pre-Primer 高频视觉词"],
                ),
            },
            {
                "id": "en-g1-sight-starters",
                "title": "高频词与一年级交际短句 ② · RAZ D–J",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "高频词与交际短句 ② · RAZ D–J",
                    "theme": "ocean",
                    "mode": "sight_words",
                    "stage_label": "小学一年级 · G1下",
                    "allow_voice": True,
                    "seed": 79720,
                    "sight_rounds": [
                        {"kind": "bubble_catch", "answer": "have", "options": ["have", "with", "this", "like"], "meaning": "拥有", "prompt": "听魔法音球发音，戳破对应的高频词气泡！", "speak": "have", "token": "bubble:blue"},
                        {"kind": "bubble_catch", "answer": "with", "options": ["good", "with", "from", "play"], "meaning": "和……一起", "prompt": "仔细听读音，抓住对应的高频词泡泡！", "speak": "with", "token": "bubble:blue"},
                        {"kind": "sentence_fill", "answer": "like", "options": ["like", "from", "this"], "sentence_template": "I ___ sunny days!", "full_sentence": "I like sunny days!", "meaning": "我喜欢晴朗的日子！", "prompt": "把表达喜好的高频词放进天气句子里！", "speak": "I like sunny days!", "token": "sun:yellow"},
                        {"kind": "sentence_fill", "answer": "play", "options": ["play", "have", "with"], "sentence_template": "Let us ___ together!", "full_sentence": "Let us play together!", "meaning": "我们一起玩吧！", "prompt": "把合适的动词高频词放进校园交际句里！", "speak": "Let us play together!", "token": "butterfly:pink"},
                        {"kind": "sentence_fill", "answer": "this", "options": ["this", "like", "play"], "sentence_template": "Is ___ your blue pen?", "full_sentence": "Is this your blue pen?", "meaning": "这是你的蓝色钢笔吗？", "prompt": "把正确的指示高频词放进文具问答句里！", "speak": "Is this your blue pen?", "token": "toothbrush:blue"},
                        {"kind": "sentence_fill", "answer": "good", "options": ["good", "with", "have"], "sentence_template": "Have a ___ morning!", "full_sentence": "Have a good morning!", "meaning": "祝你早安愉快！", "prompt": "把合适的高频形容词放进早晨问候句里！", "speak": "Have a good morning!", "token": "rainbow:red"},
                    ],
                },
                "subtitle": "在天气、文具与校园问候场景中拼读高频词短句，衔接 RAZ D–J！",
                "meta": _meta(
                    ["english.sight_words_dolch_100", "english.starters_speaking_raz_dj", "language.listening_instruction"],
                    "L2",
                    "6-7",
                    ["grade1_down"],
                    ["SightWords", "Starters", "RAZ-DJ", "语境拼句"],
                    ["掌握 have / with / like / play / this / good 高频词并运用于一年级生活交际短句"],
                ),
            },
        ],
    }

    # ---------- 第 5 周：G2 · 二合字母 Digraphs / 辅音连缀与桥梁阅读拼句（4 关） ----------
    week5 = {
        "week": 5,
        "stage": "小学二年级 · G2",
        "title": "第 5 周 · 二合字母、辅音连缀与桥梁拼句（G2）",
        "summary": "掌握 sh/ch/th/ph/wh 二合字母、ee/oo 元音组合与 bl/st 辅音连缀，进阶 There be / can 句型与 RAZ G–L 桥梁阅读。",
        "lessons": [
            {
                "id": "en-g2-digraph-shch",
                "title": "二合字母工坊 ① · sh 与 ch",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "二合字母工坊 ① · sh / ch",
                    "theme": "ocean",
                    "mode": "magic_e",
                    "stage_label": "小学二年级 · G2上",
                    "seed": 79721,
                    "magic_rounds": [
                        {"kind": "digraph_build", "digraph": "sh", "before": "", "after": "ip", "word": "ship", "ipa": "/ʃɪp/", "meaning": "大轮船", "choices": ["sh", "ch", "th", "ph"], "token": "fish:blue", "prompt": "选出正确的二合字母魔法石，拼出「大轮船」！", "speak": "sh, ship"},
                        {"kind": "digraph_build", "digraph": "sh", "before": "fi", "after": "", "word": "fish", "ipa": "/fɪʃ/", "meaning": "小鱼", "choices": ["sh", "ch", "th", "wh"], "token": "fish:orange", "prompt": "把词尾的二合字母魔法石嵌入空槽，拼出「小鱼」！", "speak": "sh, fish"},
                        {"kind": "digraph_build", "digraph": "ch", "before": "", "after": "in", "word": "chin", "ipa": "/tʃɪn/", "meaning": "下巴", "choices": ["ch", "sh", "th", "ph"], "token": "bear:brown", "prompt": "听准 /tʃ/ 音，选出魔法石拼出「下巴」！", "speak": "ch, chin"},
                        {"kind": "digraph_build", "digraph": "ch", "before": "", "after": "at", "word": "chat", "ipa": "/tʃæt/", "meaning": "聊天", "choices": ["ch", "sh", "wh", "th"], "token": "bird:blue", "prompt": "把正确的二合字母魔法石装进去，拼出「聊天」！", "speak": "ch, chat"},
                    ],
                },
                "subtitle": "两字母合体变新音！动手嵌入 sh 和 ch 魔法石解码 ship / fish / chin / chat。",
                "meta": _meta(
                    ["english.phonics_blends_digraphs", "english.phonics_cvc_short_vowels"],
                    "L2",
                    "7-8",
                    ["grade2_up"],
                    ["Digraphs", "二合字母", "sh", "ch"],
                    ["掌握二合字母 sh (/ʃ/) 与 ch (/tʃ/) 的组合发音与拼词解码"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-g2-digraph-thph",
                "title": "二合字母工坊 ② · th / ph / wh",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "二合字母工坊 ② · th / ph / wh",
                    "theme": "night",
                    "mode": "magic_e",
                    "stage_label": "小学二年级 · G2上",
                    "seed": 79722,
                    "magic_rounds": [
                        {"kind": "digraph_build", "digraph": "th", "before": "", "after": "in", "word": "thin", "ipa": "/θɪn/", "meaning": "细瘦的", "choices": ["th", "sh", "ch", "ph"], "token": "leaf:green", "prompt": "轻轻咬舌发 /θ/ 音，嵌入魔法石拼出「细瘦的」！", "speak": "th, thin"},
                        {"kind": "digraph_build", "digraph": "th", "before": "pa", "after": "", "word": "path", "ipa": "/pɑːθ/", "meaning": "森林小路", "choices": ["th", "ch", "sh", "ph"], "token": "mountain:green", "prompt": "把词尾魔法石嵌入空槽，拼出「森林小路」！", "speak": "th, path"},
                        {"kind": "digraph_build", "digraph": "ph", "before": "", "after": "one", "word": "phone", "ipa": "/fəʊn/", "meaning": "电话", "choices": ["ph", "sh", "ch", "th"], "token": "rocket:blue", "prompt": "ph 合体发 /f/ 音！选出魔法石拼出「电话」！", "speak": "ph, phone"},
                        {"kind": "digraph_build", "digraph": "wh", "before": "", "after": "ale", "word": "whale", "ipa": "/weɪl/", "meaning": "大鲸鱼", "choices": ["wh", "ph", "sh", "th"], "token": "fish:blue", "prompt": "听准 /w/ 音，嵌入魔法石拼出「大鲸鱼」！", "speak": "wh, whale"},
                    ],
                },
                "subtitle": "挑战 th / ph / wh 魔法组合，解码 thin / path / phone / whale！",
                "meta": _meta(
                    ["english.phonics_blends_digraphs", "english.phonics_magic_e_long_vowels"],
                    "L2",
                    "7-8",
                    ["grade2_up"],
                    ["Digraphs", "二合字母", "th", "ph", "wh"],
                    ["掌握二合字母 th / ph / wh 的发音规律与常见词解码"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-g2-vowels-blends",
                "title": "元音组合与辅音连缀 · ee / oo / bl / st",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "元音组合与连缀 · ee / oo / bl / st",
                    "theme": "forest",
                    "mode": "magic_e",
                    "stage_label": "小学二年级 · G2上",
                    "seed": 79723,
                    "magic_rounds": [
                        {"kind": "digraph_build", "digraph": "ee", "before": "b", "after": "", "word": "bee", "ipa": "/biː/", "meaning": "小蜜蜂", "choices": ["ee", "oo", "sh", "ch"], "token": "butterfly:yellow", "prompt": "双 e 牵手发长音 /iː/！拼出「小蜜蜂」！", "speak": "ee, bee"},
                        {"kind": "digraph_build", "digraph": "oo", "before": "m", "after": "n", "word": "moon", "ipa": "/muːn/", "meaning": "弯弯月亮", "choices": ["oo", "ee", "ai", "oa"], "token": "moon:yellow", "prompt": "双 o 组合发 /uː/！嵌入魔法石拼出「月亮」！", "speak": "oo, moon"},
                        {"kind": "digraph_build", "digraph": "st", "before": "", "after": "ar", "word": "star", "ipa": "/stɑː/", "meaning": "小星星", "choices": ["st", "bl", "cl", "fr"], "token": "star:yellow", "prompt": "听准辅音连缀 st，拼出闪闪「小星星」！", "speak": "st, star"},
                        {"kind": "digraph_build", "digraph": "bl", "before": "", "after": "ue", "word": "blue", "ipa": "/bluː/", "meaning": "蓝色", "choices": ["bl", "st", "tr", "fr"], "token": "drop:blue", "prompt": "嵌入辅音连缀 bl 魔法石，拼出「蓝色」！", "speak": "bl, blue"},
                    ],
                },
                "subtitle": "解锁长元音团队 ee / oo 与辅音连缀 st / bl，轻松读出 bee / moon / star / blue！",
                "meta": _meta(
                    ["english.phonics_blends_digraphs", "english.phonics_magic_e_long_vowels"],
                    "L2",
                    "7-8",
                    ["grade2_up"],
                    ["元音组合", "辅音连缀", "ee", "oo", "bl", "st"],
                    ["解码 ee / oo 元音组合与 st / bl 辅音连缀，提升二年级见词能读能力"],
                    secondary_categories=[],
                ),
            },
            {
                "id": "en-g2-patterns-bridge",
                "title": "桥梁阅读拼句 · There be / can 与 Wh- 问答",
                "domain": "english",
                "kind": "template",
                "template": "english_phonics_lab",
                "args": {
                    "title": "桥梁阅读拼句 · There be / Wh-",
                    "theme": "meadow",
                    "mode": "sight_words",
                    "stage_label": "小学二年级 · RAZ G–L",
                    "allow_voice": True,
                    "seed": 79724,
                    "sight_rounds": [
                        {
                            "kind": "sentence_fill", "answer": "is", "options": ["is", "are", "can"],
                            "sentence_template": "There ___ a cute bird in the tree.",
                            "full_sentence": "There is a cute bird in the tree.",
                            "meaning": "树上有一只可爱的小鸟。",
                            "prompt": "用正确的 There be 动词补全这句绘本描写！",
                            "speak": "There is a cute bird in the tree.",
                            "token": "bird:blue",
                        },
                        {
                            "kind": "sentence_fill", "answer": "are", "options": ["are", "is", "where"],
                            "sentence_template": "There ___ three red apples on the desk.",
                            "full_sentence": "There are three red apples on the desk.",
                            "meaning": "桌上有三个红苹果。",
                            "prompt": "三个苹果是复数哦，选出正确的 be 动词！",
                            "speak": "There are three red apples on the desk.",
                            "token": "apple:red",
                        },
                        {
                            "kind": "sentence_fill", "answer": "where", "options": ["where", "who", "can"],
                            "sentence_template": "___ is the little brown dog? Under the tree!",
                            "full_sentence": "where is the little brown dog? Under the tree!",
                            "meaning": "棕色小狗在哪里？在大树下面！",
                            "prompt": "问地点该用哪个 Wh- 疑问词呢？放进空槽吧！",
                            "speak": "Where is the little brown dog? Under the tree!",
                            "token": "dog:brown",
                        },
                        {
                            "kind": "sentence_fill", "answer": "flying", "options": ["flying", "is", "where"],
                            "sentence_template": "Look! The eagle is ___ in the blue sky.",
                            "full_sentence": "Look! The eagle is flying in the blue sky.",
                            "meaning": "看！老鹰正在蓝天里飞翔。",
                            "prompt": "选出正在进行的动作词，完成桥梁绘本句子！",
                            "speak": "Look! The eagle is flying in the blue sky.",
                            "token": "eagle:brown",
                        },
                    ],
                },
                "subtitle": "运用 There be、现在进行时与 Wh- 问答读懂桥梁绘本句子！",
                "meta": _meta(
                    ["english.core_patterns_there_be_can", "english.raz_gl_bridge_reading", "language.listening_instruction"],
                    "L2",
                    "7-8",
                    ["grade2_up", "grade2_down"],
                    ["There-be", "Wh问答", "现在进行时", "RAZ-GL"],
                    ["熟练运用 There is/are、进行时动作词与 Wh- 疑问词完成桥梁绘本理解拼句"],
                ),
            },
        ],
    }

    return {
        "pack_id": "english",
        "title": "小小AI启蒙岛 · 自然拼读魔法岛",
        "description": "对标教育部2022英语新课标预备级与 RAZ（aa–L）/ Jolly Phonics / Dolch 高频词体系：5 周 24 节绘本级动手互动关，完整覆盖 K小班–G2 全部 13 个英语知识点（26字母名与自然本音、5组短元音CVC小火车、Magic-e魔法棒、sh/ch/th/ph二合字母与Sight Words语境拼句）。",
        "age_range": "3-8（K小班～二年级）",
        "domains": [
            {"id": "english", "name": "英语自然拼读"},
        ],
        "outfits": outfits,
        "weeks": [week1, week2, week3, week4, week5],
    }


def main() -> int:
    pack = build_pack()
    out_dir = ROOT / "courses" / "english"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "course-pack.json"
    out_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 自校验：全量 schema + 语义规则 + 覆盖度审计
    summary = validate_course_pack(pack, pack_dir=out_dir, check_assets=True)
    cov = validate_english_pack_coverage(pack)
    print(f"已生成 {out_path.relative_to(ROOT)} ({out_path.stat().st_size} bytes)")
    print("validate_course_pack:", json.dumps(summary, ensure_ascii=False))
    print("validate_english_pack_coverage:", json.dumps(cov, ensure_ascii=False))
    if not cov["ok"]:
        raise SystemExit("english pack coverage audit failed!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
