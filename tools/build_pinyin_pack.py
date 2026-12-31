#!/usr/bin/env python3
"""生成小小AI启蒙岛完整 5 阶段汉语拼音课程包 courses/pinyin/course-pack.json（目标 #792）。

用法：
  python tools/build_pinyin_pack.py          # 生成并校验 courses/pinyin/course-pack.json
  python tools/build_pinyin_pack.py --check  # 仅校验产物是否最新且 100% 覆盖大纲
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.pinyin_rules import (  # noqa: E402
    apply_tone_mark,
    blend_syllable,
    has_bare_latin_pinyin,
    pinyin_to_mandarin_speech,
    validate_pinyin_pack_coverage,
)

OUT_PATH = ROOT / "courses" / "pinyin" / "course-pack.json"


def _meta(
    kps: list[str],
    *,
    difficulty: str,
    age_range: str,
    stage_codes: list[str],
    tags: list[str],
    goals: list[str],
    secondary: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "category": "pinyin",
        "knowledge_points": kps,
        "difficulty": difficulty,
        "age_range": age_range,
        "stage_codes": stage_codes,
        "tags": tags,
        "learning_goals": goals,
    }
    if secondary:
        out["secondary_categories"] = secondary
    return out


def build_pinyin_pack() -> dict[str, Any]:
    """构建完整 5 阶段 18 节汉语拼音互动课程包（幼小衔接～一年级为主、二年级易混巩固）。"""
    weeks: list[dict[str, Any]] = [
        # ==============================================================
        # 阶段一：6 个单韵母 + 四声调与标调规则（幼儿园中大班 / 幼小衔接）
        # ==============================================================
        {
            "week": 1,
            "stage": "幼小衔接",
            "title": "阶段一 · 6个单韵母与四声调（幼小衔接）",
            "summary": "从 6 个单韵母 a o e i u ü 起步，结合四线三格、形象口诀与声调过山车掌握四声调、轻声及标调歌。",
            "lessons": [
                {
                    "id": "pinyin-s1-aoe",
                    "title": "单韵母馆 ① · a o e 开口唱",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "单韵母馆 ① · a o e",
                        "theme": "meadow",
                        "mode": "card_learn",
                        "stage_label": "幼小衔接",
                        "seed": 79201,
                        "cards": [
                            {
                                "id": "a", "symbol": "a", "kind": "single_final",
                                "chant": "圆圆脸蛋羊角辫，张大嘴巴 a a a",
                                "mouth_tip": "嘴巴张到最大，舌头平放",
                                "word": "阿姨", "word_pinyin": "ā yí",
                                "speak": "啊，张大嘴巴，啊、啊、啊，阿姨的啊",
                                "token": "sun:yellow",
                            },
                            {
                                "id": "o", "symbol": "o", "kind": "single_final",
                                "chant": "太阳出来红通通，公鸡一叫 o o o",
                                "mouth_tip": "嘴唇拢成小圆圈，发音圆润",
                                "word": "喔喔叫", "word_pinyin": "ō ō",
                                "speak": "喔，圆圆嘴巴，喔、喔、喔，公鸡喔喔叫",
                                "token": "bird:orange",
                            },
                            {
                                "id": "e", "symbol": "e", "kind": "single_final",
                                "chant": "清清池塘一只鹅，水中倒影 e e e",
                                "mouth_tip": "嘴角向两边微微展开，声音清亮",
                                "word": "白鹅", "word_pinyin": "bái é",
                                "speak": "婀，扁扁嘴巴，婀、婀、婀，白鹅的鹅",
                                "token": "duck:white",
                            },
                        ],
                    },
                    "subtitle": "跟着口诀点一点 a、o、e，听准口型再来听音找一找！",
                    "meta": _meta(
                        ["pinyin.single_finals", "language.listening_instruction"],
                        difficulty="L1", age_range="4-6",
                        stage_codes=["preschool_4_5", "preschool_5_6", "grade1_up"],
                        tags=["单韵母", "aoe", "幼小衔接"],
                        goals=["准确认读单韵母 a、o、e 并感知标准口型与四线三格占格"],
                        secondary=["language"],
                    ),
                },
                {
                    "id": "pinyin-s1-iuu",
                    "title": "单韵母馆 ② · i u ü 戴小帽",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "单韵母馆 ② · i u ü",
                        "theme": "ocean",
                        "mode": "card_learn",
                        "stage_label": "幼小衔接",
                        "seed": 79202,
                        "cards": [
                            {
                                "id": "i", "symbol": "i", "kind": "single_final",
                                "chant": "一件衣服小纽扣，牙齿对齐 i i i",
                                "mouth_tip": "上下牙齿轻轻对齐，嘴角微微笑",
                                "word": "衣服", "word_pinyin": "yī fu",
                                "speak": "衣，牙齿对齐，衣、衣、衣，衣服的衣",
                                "token": "flower:pink",
                            },
                            {
                                "id": "u", "symbol": "u", "kind": "single_final",
                                "chant": "一只乌鸦搭小窝，嘴巴突出 u u u",
                                "mouth_tip": "双唇拢圆微微向前突出，留小孔",
                                "word": "乌龟", "word_pinyin": "wū guī",
                                "speak": "乌，嘴巴突出，乌、乌、乌，乌龟的乌",
                                "token": "drop:blue",
                            },
                            {
                                "id": "v", "symbol": "ü", "kind": "single_final",
                                "chant": "一条小鱼吐泡泡，吹起笛子 ü ü ü",
                                "mouth_tip": "嘴唇撮成小圆孔，头上顶着两点小泡泡",
                                "word": "小鱼", "word_pinyin": "xiǎo yú",
                                "speak": "迂，小鱼吐泡，迂、迂、迂，小鱼的鱼",
                                "token": "fish:orange",
                            },
                        ],
                    },
                    "subtitle": "认识单韵母 i、u 和吐泡泡的小 ü，记牢两点小眼睛哦！",
                    "meta": _meta(
                        ["pinyin.single_finals", "language.listening_instruction"],
                        difficulty="L1", age_range="4-6",
                        stage_codes=["preschool_4_5", "preschool_5_6", "grade1_up"],
                        tags=["单韵母", "iuü", "幼小衔接"],
                        goals=["准确认读单韵母 i、u、ü，区分 u 与带两点的 ü"],
                        secondary=["language"],
                    ),
                },
                {
                    "id": "pinyin-s1-tones",
                    "title": "四声调过山车与标调歌",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "四声调过山车与标调歌",
                        "theme": "meadow",
                        "mode": "tone_slide",
                        "stage_label": "幼小衔接",
                        "seed": 79203,
                        "tone_rounds": [
                            {
                                "kind": "ride", "syllable": "a", "tone": 1,
                                "marked": apply_tone_mark("a", 1), "word": "阿姨 ā",
                                "prompt": "听听小火车轨道，选出平平直直的一声 ā！",
                                "speak": "啊，一声平，平平直直往前飞，阿姨的啊！",
                                "rule_hint": "一声平 ˉ：平平直直不拐弯",
                            },
                            {
                                "kind": "ride", "syllable": "o", "tone": 2,
                                "marked": apply_tone_mark("o", 2), "word": "哦？ó",
                                "prompt": "听听小车爬山坡，选出往上扬的二声 ó！",
                                "speak": "哦，二声扬，就像小车爬山坡！",
                                "rule_hint": "二声扬 ˊ：由低往高爬山坡",
                            },
                            {
                                "kind": "ride", "syllable": "ü", "tone": 3,
                                "marked": apply_tone_mark("ü", 3), "word": "小雨 ǚ",
                                "prompt": "听听小车先下山谷再上坡，选出三声拐弯 ǚ！",
                                "speak": "雨，三声拐弯，先下山谷再上坡！",
                                "rule_hint": "三声拐弯 ˇ：先降后升打个勾",
                            },
                            {
                                "kind": "ride", "syllable": "e", "tone": 4,
                                "marked": apply_tone_mark("e", 4), "word": "大鳄 è",
                                "prompt": "坐着滑梯咻一下往下冲，选出四声 è！",
                                "speak": "饿，四声降，坐着滑梯咻一下！",
                                "rule_hint": "四声降 ˋ：从高往低用力滑",
                            },
                            {
                                "kind": "ride", "syllable": "ma", "tone": 0,
                                "marked": apply_tone_mark("ma", 0), "word": "妈妈（第二个 ma 轻声）",
                                "prompt": "「妈妈」的第二个音又轻又短不戴帽，选出轻声 ma！",
                                "speak": "轻声吗，又轻又短，头上不戴小帽子！",
                                "rule_hint": "轻声上面不标调，读得又轻又短",
                            },
                            {
                                "kind": "mark_rule", "syllable": "hao", "tone": 3,
                                "marked": apply_tone_mark("hao", 3), "word": "好 hǎo",
                                "prompt": "标调小博士：给 hao 戴三声帽子，应该点哪个字母？",
                                "speak": "好，有啊不放过，声调帽子优先戴在啊头上！",
                                "rule_hint": "有 a 不放过（先找老大 a）",
                            },
                            {
                                "kind": "mark_rule", "syllable": "liu", "tone": 2,
                                "marked": apply_tone_mark("liu", 2), "word": "流水 liú",
                                "prompt": "i 和 u 并列排在一起，声调帽子戴在谁头上？",
                                "speak": "流，衣和乌并列标在后，戴在后面的乌头上！",
                                "rule_hint": "i u 并列标在后（iu 标 u，ui 标 i）",
                            },
                        ],
                    },
                    "subtitle": "坐上声调过山车感受一声平、二声扬、三声拐弯、四声降与轻声，再挑战标调口诀！",
                    "meta": _meta(
                        ["pinyin.four_tones", "pinyin.single_finals"],
                        difficulty="L1", age_range="5-7",
                        stage_codes=["preschool_5_6", "grade1_up"],
                        tags=["四声调", "轻声", "标调规则", "声调过山车"],
                        goals=["辨别四声调与轻声调值曲线", "掌握有a不放过、没a找oe、iu并列标在后标调规则"],
                    ),
                },
            ],
        },
        # ==============================================================
        # 阶段二：23 个声母全通关 + b/d/p/q 与平翘舌辨析（幼小衔接～一年级上）
        # ==============================================================
        {
            "week": 2,
            "stage": "一年级上",
            "title": "阶段二 · 23个声母与易混辨析（一年级上）",
            "summary": "系统学完 23 个声母（b p m f 至 y w），专项攻克 b/d/p/q 镜像混淆与平翘舌 z/c/s vs zh/ch/sh。",
            "lessons": [
                {
                    "id": "pinyin-s2-bpmf",
                    "title": "声母家族 ① · b p m f",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "声母家族 ① · b p m f",
                        "theme": "meadow",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79204,
                        "cards": [
                            {"id": "b", "symbol": "b", "kind": "initial", "chant": "听着广播右下半圆 b b b", "mouth_tip": "双唇紧闭突然放开，不送强气", "word": "菠萝", "word_pinyin": "bō luó", "speak": "b，右下半圆 b b b，菠萝的 b", "token": "apple:red"},
                            {"id": "p", "symbol": "p", "kind": "initial", "chant": "端水泼水右上半圆 p p p", "mouth_tip": "双唇紧闭用力送出一股气", "word": "葡萄", "word_pinyin": "pú tao", "speak": "p，右上半圆 p p p，葡萄的 p", "token": "grape:purple"},
                            {"id": "m", "symbol": "m", "kind": "initial", "chant": "两个门洞摸一摸 m m m", "mouth_tip": "双唇轻闭，气流从鼻子出来", "word": "小猫", "word_pinyin": "xiǎo māo", "speak": "m，两个门洞 m m m，小猫的 m", "token": "cat:orange"},
                            {"id": "f", "symbol": "f", "kind": "initial", "chant": "一根拐杖朝上弯 f f f", "mouth_tip": "上牙轻碰下嘴唇，轻轻吹气", "word": "飞机", "word_pinyin": "fēi jī", "speak": "f，一根拐杖 f f f，飞机的 f", "token": "rocket:blue"},
                        ],
                    },
                    "subtitle": "认识唇音声母 b p m f，听清不送气与送气的区别！",
                    "meta": _meta(
                        ["pinyin.initials_23", "language.listening_instruction"],
                        difficulty="L1", age_range="5-7",
                        stage_codes=["preschool_5_6", "grade1_up"],
                        tags=["声母", "bpmf"],
                        goals=["认读声母 b、p、m、f 并准确记忆口诀与字形"],
                        secondary=["language"],
                    ),
                },
                {
                    "id": "pinyin-s2-dtnl",
                    "title": "声母家族 ② · d t n l",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "声母家族 ② · d t n l",
                        "theme": "forest",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79205,
                        "cards": [
                            {"id": "d", "symbol": "d", "kind": "initial", "chant": "马蹄哒哒左下半圆 d d d", "mouth_tip": "舌尖顶住上牙床突然放开", "word": "大鼓", "word_pinyin": "dà gǔ", "speak": "d，左下半圆 d d d，大鼓的 d", "token": "dog:brown"},
                            {"id": "t", "symbol": "t", "kind": "initial", "chant": "一把伞柄朝下弯 t t t", "mouth_tip": "舌尖轻抵上牙床并送出一口气", "word": "小兔", "word_pinyin": "xiǎo tù", "speak": "t，一把伞柄 t t t，小兔的 t", "token": "rabbit:white"},
                            {"id": "n", "symbol": "n", "kind": "initial", "chant": "一个门洞鼻音轻 n n n", "mouth_tip": "舌尖顶住上牙床，声音从鼻腔走", "word": "牛奶", "word_pinyin": "niú nǎi", "speak": "n，一个门洞 n n n，牛奶的 n", "token": "bottle:blue"},
                            {"id": "l", "symbol": "l", "kind": "initial", "chant": "一根小棒赶小猪 l l l", "mouth_tip": "舌尖顶住上牙床，气流从舌头两边出", "word": "快乐", "word_pinyin": "kuài lè", "speak": "l，一根小棒 l l l，快乐的 l", "token": "leaf:green"},
                        ],
                    },
                    "subtitle": "认识舌尖声母 d t n l，顺便分清鼻音 n 和边音 l！",
                    "meta": _meta(
                        ["pinyin.initials_23", "language.listening_instruction"],
                        difficulty="L1", age_range="5-7",
                        stage_codes=["preschool_5_6", "grade1_up"],
                        tags=["声母", "dtnl", "nl辨析"],
                        goals=["认读声母 d、t、n、l 并初步区分 n/l 发音"],
                        secondary=["language"],
                    ),
                },
                {
                    "id": "pinyin-s2-gkh-jqx",
                    "title": "声母家族 ③ · g k h 与 j q x",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "声母家族 ③ · g k h & j q x",
                        "theme": "ocean",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79206,
                        "cards": [
                            {"id": "g", "symbol": "g", "kind": "initial", "chant": "九字加弯白鸽飞 g g g", "word": "鸽子", "word_pinyin": "gē zi", "speak": "g，白鸽飞翔 g g g，鸽子的 g", "token": "bird:blue"},
                            {"id": "k", "symbol": "k", "kind": "initial", "chant": "一挺机枪蝌蚪游 k k k", "word": "蝌蚪", "word_pinyin": "kē dǒu", "speak": "k，蝌蚪游泳 k k k，蝌蚪的 k", "token": "fish:orange"},
                            {"id": "h", "symbol": "h", "kind": "initial", "chant": "一把椅子喝口水 h h h", "word": "荷花", "word_pinyin": "hé huā", "speak": "h，一把椅子 h h h，荷花的 h", "token": "flower:pink"},
                            {"id": "j", "symbol": "j", "kind": "initial", "chant": "竖弯加点小母鸡 j j j", "word": "小鸡", "word_pinyin": "xiǎo jī", "speak": "j，竖弯加点 j j j，小鸡的 j", "token": "egg:cream"},
                            {"id": "q", "symbol": "q", "kind": "initial", "chant": "左上半圆大气球 q q q", "word": "气球", "word_pinyin": "qì qiú", "speak": "q，左上半圆 q q q，气球的 q", "token": "bubble:blue"},
                            {"id": "x", "symbol": "x", "kind": "initial", "chant": "一个大叉切西瓜 x x x", "word": "西瓜", "word_pinyin": "xī guā", "speak": "x，一个大叉 x x x，西瓜的 x", "token": "apple:green"},
                        ],
                    },
                    "subtitle": "一起认识 g k h 和最爱和小 ü 做朋友的 j q x！",
                    "meta": _meta(
                        ["pinyin.initials_23"],
                        difficulty="L2", age_range="5-7",
                        stage_codes=["preschool_5_6", "grade1_up"],
                        tags=["声母", "gkh", "jqx"],
                        goals=["熟练认读舌根音 g k h 与舌面音 j q x"],
                    ),
                },
                {
                    "id": "pinyin-s2-zcs-zhchshr",
                    "title": "声母家族 ④ · z c s 与 zh ch sh r",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "声母家族 ④ · 平翘舌 7 声母",
                        "theme": "forest",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79207,
                        "cards": [
                            {"id": "z", "symbol": "z", "kind": "initial", "chant": "像个二字平舌音 z z z", "word": "写字", "word_pinyin": "xiě zì", "speak": "z，平舌音 z z z，写字的 z", "token": "star:yellow"},
                            {"id": "c", "symbol": "c", "kind": "initial", "chant": "半个圆圈小刺猬 c c c", "word": "刺猬", "word_pinyin": "cì wei", "speak": "c，平舌音 c c c，刺猬的 c", "token": "bear:brown"},
                            {"id": "s", "symbol": "s", "kind": "initial", "chant": "蚕儿吐丝半个八 s s s", "word": "春蚕吐丝", "word_pinyin": "tǔ sī", "speak": "s，平舌音 s s s，吐丝的 s", "token": "butterfly:pink"},
                            {"id": "zh", "symbol": "zh", "kind": "initial", "chant": "z 加椅子翘起舌 zh zh zh", "word": "织毛衣", "word_pinyin": "zhī", "speak": "zh，翘舌音 zh zh zh，织毛衣的 zh", "token": "sheep:white"},
                            {"id": "ch", "symbol": "ch", "kind": "initial", "chant": "c 加椅子翘起舌 ch ch ch", "word": "吃饭", "word_pinyin": "chī fàn", "speak": "ch，翘舌音 ch ch ch，吃饭的 ch", "token": "peach:pink"},
                            {"id": "sh", "symbol": "sh", "kind": "initial", "chant": "s 加椅子小狮子 sh sh sh", "word": "狮子", "word_pinyin": "shī zi", "speak": "sh，翘舌音 sh sh sh，狮子的 sh", "token": "sun:yellow"},
                            {"id": "r", "symbol": "r", "kind": "initial", "chant": "一轮红日小幼苗 r r r", "word": "日出", "word_pinyin": "rì chū", "speak": "r，翘舌音 r r r，日出的 r", "token": "leaf:green"},
                        ],
                    },
                    "subtitle": "认识平舌 z c s 和翘舌 zh ch sh r，感受舌尖平放与轻翘的区别！",
                    "meta": _meta(
                        ["pinyin.initials_23"],
                        difficulty="L2", age_range="6-7",
                        stage_codes=["grade1_up"],
                        tags=["声母", "平舌音", "翘舌音"],
                        goals=["认读平舌声母 z c s 与翘舌声母 zh ch sh r"],
                    ),
                },
                {
                    "id": "pinyin-s2-yw-bdpq",
                    "title": "声母 y w 与 b/d/p/q 辨析实验室",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "声母 y w 与 b d p q 辨析实验室",
                        "theme": "meadow",
                        "mode": "confusable_lab",
                        "stage_label": "一年级上",
                        "allow_voice": True,
                        "seed": 79208,
                        "pairs": [
                            {
                                "title": "半圆四胞胎 + 大 y 大 w",
                                "tip": "右下半圆 b，左下半圆 d，右上半圆 p，左上半圆 q；树杈 y，屋顶 w！",
                                "items": [
                                    {"symbol": "b", "chant": "右下半圆 b（菠萝）", "word": "菠萝", "speak": "b，右下半圆 b，菠萝的 b"},
                                    {"symbol": "d", "chant": "左下半圆 d（大鼓）", "word": "大鼓", "speak": "d，左下半圆 d，大鼓的 d"},
                                    {"symbol": "p", "chant": "右上半圆 p（葡萄）", "word": "葡萄", "speak": "p，右上半圆 p，葡萄的 p"},
                                    {"symbol": "q", "chant": "左上半圆 q（气球）", "word": "气球", "speak": "q，左上半圆 q，气球的 q"},
                                    {"symbol": "y", "chant": "树杈大 y（衣服 yī）", "word": "衣服", "speak": "y，树杈大 y，衣服的 y"},
                                    {"symbol": "w", "chant": "屋顶大 w（乌鸦 wū）", "word": "乌鸦", "speak": "w，屋顶大 w，乌鸦的 w"},
                                ],
                            }
                        ],
                        "challenges": [
                            {"answer": "b", "display_word": "菠萝", "syllable_hint": "bō", "options": ["b", "d", "p", "q"], "aliases": ["b", "菠萝", "波"], "prompt": "听听「菠萝 bō」，选出右下半圆的声母（也可开口跟读）！", "speak": "b，右下半圆 b，菠萝的 b", "token": "apple:red"},
                            {"answer": "d", "display_word": "大鼓", "syllable_hint": "dà", "options": ["b", "d", "p", "q"], "aliases": ["d", "大鼓", "的"], "prompt": "听听「大鼓 dà」，选出左下半圆的声母！", "speak": "d，左下半圆 d，大鼓的 d", "token": "dog:brown"},
                            {"answer": "p", "display_word": "葡萄", "syllable_hint": "pú", "options": ["b", "d", "p", "q"], "aliases": ["p", "葡萄", "坡"], "prompt": "听听「葡萄 pú」，选出右上半圆的声母！", "speak": "p，右上半圆 p，葡萄的 p", "token": "grape:purple"},
                            {"answer": "q", "display_word": "气球", "syllable_hint": "qì", "options": ["b", "d", "p", "q"], "aliases": ["q", "气球", "七"], "prompt": "听听「气球 qì」，选出左上半圆的声母！", "speak": "q，左上半圆 q，气球的 q", "token": "bubble:blue"},
                            {"answer": "y", "display_word": "鸭子", "syllable_hint": "yā", "options": ["y", "w", "b", "d"], "aliases": ["y", "鸭子", "一"], "prompt": "听听「鸭子 yā」，选出像树杈的声母！", "speak": "y，树杈大 y，鸭子的 y", "token": "duck:yellow"},
                            {"answer": "w", "display_word": "乌鸦", "syllable_hint": "wū", "options": ["y", "w", "p", "q"], "aliases": ["w", "乌鸦", "屋"], "prompt": "听听「乌鸦 wū」，选出像屋顶的声母！", "speak": "w，屋顶大 w，乌鸦的 w", "token": "bird:blue"},
                        ],
                    },
                    "subtitle": "认识最后两位声母 y 和 w，并用显微镜彻底分清 b d p q！支持点选或开口跟读。",
                    "meta": _meta(
                        ["pinyin.initials_23", "language.speak_clear_words"],
                        difficulty="L2", age_range="6-8",
                        stage_codes=["grade1_up", "grade2_up"],
                        tags=["bdpq辨析", "yw声母", "易混攻坚", "开口跟读"],
                        goals=["掌握声母 y、w", "精准区分形近声母 b/d/p/q"],
                        secondary=["language"],
                    ),
                },
                {
                    "id": "pinyin-s2-flat-retro",
                    "title": "平舌 vs 翘舌听辨特训（z/c/s vs zh/ch/sh）",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "平舌 vs 翘舌听辨特训",
                        "theme": "ocean",
                        "mode": "confusable_lab",
                        "stage_label": "一二年级巩固",
                        "allow_voice": True,
                        "seed": 79209,
                        "pairs": [
                            {
                                "title": "平舌 vs 翘舌显微镜",
                                "tip": "无 h 是平舌（z c s 舌尖平伸），带 h 是翘舌（zh ch sh 舌尖轻翘）！",
                                "items": [
                                    {"symbol": "z", "chant": "平舌 z（早起 zǎo）", "word": "早起", "speak": "z，平舌 z，早起的 z"},
                                    {"symbol": "zh", "chant": "翘舌 zh（找朋友 zhǎo）", "word": "找朋友", "speak": "zh，翘舌 zh，找朋友的 zh"},
                                    {"symbol": "c", "chant": "平舌 c（小草 cǎo）", "word": "小草", "speak": "c，平舌 c，小草的 c"},
                                    {"symbol": "ch", "chant": "翘舌 ch（唱歌 chàng）", "word": "唱歌", "speak": "ch，翘舌 ch，唱歌的 ch"},
                                    {"symbol": "s", "chant": "平舌 s（雨伞 sǎn）", "word": "雨伞", "speak": "s，平舌 s，雨伞的 s"},
                                    {"symbol": "sh", "chant": "翘舌 sh（高山 shān）", "word": "高山", "speak": "sh，翘舌 sh，高山的 sh"},
                                ],
                            }
                        ],
                        "challenges": [
                            {"answer": "zh", "display_word": "竹子", "syllable_hint": "zhú", "options": ["z", "zh", "c", "ch"], "aliases": ["zh", "竹子", "知"], "prompt": "听一听「竹子 zhú」是平舌还是翘舌？", "speak": "zh，翘舌音 zh，竹子的 zh", "token": "leaf:green"},
                            {"answer": "z", "display_word": "早安", "syllable_hint": "zǎo", "options": ["z", "zh", "s", "sh"], "aliases": ["z", "早安", "资"], "prompt": "听一听「早安 zǎo」的声母是哪一个？", "speak": "z，平舌音 z，早安的 z", "token": "sun:yellow"},
                            {"answer": "c", "display_word": "彩虹", "syllable_hint": "cǎi", "options": ["c", "ch", "z", "zh"], "aliases": ["c", "彩虹", "雌"], "prompt": "听一听「彩虹 cǎi」的声母是平舌 c 还是翘舌 ch？", "speak": "c，平舌音 c，彩虹的 c", "token": "rainbow:red"},
                            {"answer": "ch", "display_word": "小船", "syllable_hint": "chuán", "options": ["c", "ch", "s", "sh"], "aliases": ["ch", "小船", "吃"], "prompt": "听一听「小船 chuán」的声母是哪一个？", "speak": "ch，翘舌音 ch，小船的 ch", "token": "drop:blue"},
                            {"answer": "s", "display_word": "森林", "syllable_hint": "sēn", "options": ["s", "sh", "z", "c"], "aliases": ["s", "森林", "思"], "prompt": "听一听「森林 sēn」的声母是平舌 s 还是翘舌 sh？", "speak": "s，平舌音 s，森林的 s", "token": "leaf:green"},
                            {"answer": "sh", "display_word": "高山", "syllable_hint": "shān", "options": ["s", "sh", "zh", "ch"], "aliases": ["sh", "高山", "山"], "prompt": "听一听「高山 shān」的声母是哪一个？", "speak": "sh，翘舌音 sh，高山的 sh", "token": "mountain:green"},
                        ],
                    },
                    "subtitle": "平舌音 z c s 与翘舌音 zh ch sh 专项对比听辨与开口跟读，适合一年级强化与二年级易混巩固！",
                    "meta": _meta(
                        ["pinyin.initials_23", "language.speak_clear_words"],
                        difficulty="L2", age_range="6-8",
                        stage_codes=["grade1_up", "grade2_up"],
                        tags=["平翘舌辨析", "易混攻坚", "开口跟读"],
                        goals=["听辨并准确读出平舌音 z/c/s 与翘舌音 zh/ch/sh"],
                        secondary=["language"],
                    ),
                },
            ],
        },
        # ==============================================================
        # 阶段三：两拼音节、三拼音节与 j q x y + ü 摘帽子规则（一年级上核心）
        # ==============================================================
        {
            "week": 3,
            "stage": "一年级上",
            "title": "阶段三 · 两拼/三拼与 j q x y 摘帽子工厂（一年级上）",
            "summary": "动手拼装两拼音节与三拼音节，用摘帽子魔法动画彻底掌握 j q x y + ü 去两点规则及 n/l + ü 保留两点对照。",
            "lessons": [
                {
                    "id": "pinyin-s3-two-blend",
                    "title": "两拼音节组装工厂",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "两拼音节组装工厂",
                        "theme": "meadow",
                        "mode": "blend_factory",
                        "stage_label": "一年级上",
                        "seed": 79210,
                        "blend_rounds": [
                            {"initial": "b", "final": "a", "tone": 4, "initial_choices": ["b", "p", "m"], "final_choices": ["a", "o", "e"], "tone_choices": [1, 2, 3, 4], "word": "爸爸 bà", "prompt": "拼出「爸爸」的 bà：前音轻短后音重！", "speak": "b，à，bà，爸爸的 bà！"},
                            {"initial": "m", "final": "a", "tone": 1, "initial_choices": ["m", "f", "b"], "final_choices": ["a", "i", "u"], "tone_choices": [1, 2, 3, 4], "word": "妈妈 mā", "prompt": "拼出「妈妈」的 mā：选声母、韵母和一声！", "speak": "m，ā，mā，妈妈的 mā！"},
                            {"initial": "t", "final": "u", "tone": 4, "initial_choices": ["d", "t", "n"], "final_choices": ["u", "a", "o"], "tone_choices": [1, 2, 3, 4], "word": "小兔 tù", "prompt": "拼出「小兔」的 tù！", "speak": "t，ù，tù，小兔的 tù！"},
                            {"initial": "h", "final": "u", "tone": 3, "initial_choices": ["g", "k", "h"], "final_choices": ["u", "e", "a"], "tone_choices": [1, 2, 3, 4], "word": "老虎 hǔ", "prompt": "拼出「老虎」的 hǔ！", "speak": "h，ǔ，hǔ，老虎的 hǔ！"},
                        ],
                    },
                    "subtitle": "记住两拼口诀「前音轻短后音重，两音相连猛一碰」，动手拼出日常好词！",
                    "meta": _meta(
                        ["pinyin.blending_rules", "pinyin.four_tones"],
                        difficulty="L2", age_range="5-7",
                        stage_codes=["preschool_5_6", "grade1_up"],
                        tags=["两拼音节", "拼读组装工厂"],
                        goals=["掌握两拼音节拼读法并准确拼合声母、韵母与四声调"],
                    ),
                },
                {
                    "id": "pinyin-s3-three-blend",
                    "title": "三拼音节组装工厂（i u 介母连读）",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "三拼音节组装工厂",
                        "theme": "ocean",
                        "mode": "blend_factory",
                        "stage_label": "一年级上",
                        "seed": 79211,
                        "blend_rounds": [
                            {"initial": "g", "medial": "u", "final": "a", "tone": 1, "initial_choices": ["g", "k", "h"], "medial_choices": ["i", "u", "ü"], "final_choices": ["a", "o", "e"], "tone_choices": [1, 2, 3, 4], "word": "西瓜 guā", "prompt": "三拼挑战：拼出「西瓜」的 guā（声轻介快韵母响）！", "speak": "g，u，ā，guā，西瓜的 guā！"},
                            {"initial": "h", "medial": "u", "final": "a", "tone": 1, "initial_choices": ["g", "k", "h"], "medial_choices": ["i", "u", "ü"], "final_choices": ["a", "o", "e"], "tone_choices": [1, 2, 3, 4], "word": "花朵 huā", "prompt": "三拼挑战：拼出「花朵」的 huā！", "speak": "h，u，ā，huā，花朵的 huā！"},
                            {"initial": "j", "medial": "i", "final": "a", "tone": 1, "initial_choices": ["j", "q", "x"], "medial_choices": ["i", "u", "ü"], "final_choices": ["a", "o", "e"], "tone_choices": [1, 2, 3, 4], "word": "回家 jiā", "prompt": "三拼挑战：用介母 i 拼出「回家」的 jiā！", "speak": "j，i，ā，jiā，回家的 jiā！"},
                            {"initial": "d", "medial": "u", "final": "o", "tone": 1, "initial_choices": ["d", "t", "l"], "medial_choices": ["i", "u", "ü"], "final_choices": ["o", "a", "e"], "tone_choices": [1, 2, 3, 4], "word": "花朵 duō", "prompt": "三拼挑战：拼出「很多」的 duō！", "speak": "d，u，ō，duō，很多的 duō！"},
                        ],
                    },
                    "subtitle": "声轻介快韵母响，三音连读很顺当！动手拼装声母 + 介母 + 韵母！",
                    "meta": _meta(
                        ["pinyin.blending_rules", "pinyin.four_tones"],
                        difficulty="L3", age_range="6-7",
                        stage_codes=["grade1_up"],
                        tags=["三拼音节", "介母", "拼读组装工厂"],
                        goals=["理解介母 i/u 的桥梁作用，熟练组装并拼读三拼音节"],
                    ),
                },
                {
                    "id": "pinyin-s3-jqxy-u",
                    "title": "j q x y + ü 摘帽子魔法工坊",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "j q x y + ü 摘帽子魔法工坊",
                        "theme": "forest",
                        "mode": "blend_factory",
                        "stage_label": "一年级核心规则",
                        "seed": 79212,
                        "blend_rounds": [
                            {"initial": "j", "final": "ü", "tone": 1, "initial_choices": ["j", "q", "n"], "final_choices": ["ü", "a", "o"], "tone_choices": [1, 2, 3, 4], "word": "居住 jū", "prompt": "把 j 和 ü 拼在一起，看小 ü 怎么摘帽子！", "speak": "j，ü，jū！小 ü 见了 j 就脱帽，去掉两点还读 ü！"},
                            {"initial": "q", "final": "ü", "tone": 4, "initial_choices": ["j", "q", "x"], "final_choices": ["ü", "i", "e"], "tone_choices": [1, 2, 3, 4], "word": "去玩 qù", "prompt": "把 q 和 ü 拼在一起，拼出「去玩」的 qù！", "speak": "q，ü，qù！小 ü 见了 q 就脱帽，写成 qù！"},
                            {"initial": "x", "final": "üe", "tone": 3, "initial_choices": ["j", "q", "x"], "final_choices": ["üe", "ie", "a"], "tone_choices": [1, 2, 3, 4], "word": "雪花 xuě", "prompt": "把 x 和 üe 拼在一起，拼出「雪花」的 xuě！", "speak": "x，üe，xuě！小 ü 见了 x 也脱帽，写成 xuě！"},
                            {"initial": "y", "final": "ü", "tone": 2, "initial_choices": ["y", "w", "l"], "final_choices": ["ü", "a", "o"], "tone_choices": [1, 2, 3, 4], "word": "小鱼 yú", "prompt": "大 y 来啦！把 y 和 ü 拼成「小鱼」yú！", "speak": "y，ü，yú！大 y 见了小 ü 也脱帽，写成 yú！"},
                            {"initial": "n", "final": "ü", "tone": 3, "initial_choices": ["n", "l", "j"], "final_choices": ["ü", "u", "a"], "tone_choices": [1, 2, 3, 4], "word": "女孩 nǚ", "prompt": "对照实验：n 和 ü 相拼，两点要牢牢留着哦！", "speak": "n，ü，nǚ！女孩的 nǚ，遇到 n 和 l 不能去掉两点！"},
                            {"initial": "l", "final": "ü", "tone": 4, "initial_choices": ["n", "l", "q"], "final_choices": ["ü", "u", "e"], "tone_choices": [1, 2, 3, 4], "word": "绿色 lǜ", "prompt": "对照实验：l 和 ü 相拼，拼出「绿色」lǜ！", "speak": "l，ü，lǜ！绿色的 lǜ，两点牢牢保护好！"},
                        ],
                    },
                    "subtitle": "小 ü 有礼貌，见了 j q x y 就脱帽！再对比 n l + ü 保留两点，从此绝不写错！",
                    "meta": _meta(
                        ["pinyin.blending_rules", "pinyin.single_finals", "pinyin.four_tones"],
                        difficulty="L3", age_range="6-8",
                        stage_codes=["grade1_up", "grade2_up"],
                        tags=["jqxy省点规则", "摘帽子魔法", "nl保留两点"],
                        goals=["掌握 j q x y 与 ü 相拼去两点规则", "区分 n/l 与 ü 相拼保留两点"],
                    ),
                },
            ],
        },
        # ==============================================================
        # 阶段四：18 个复韵母与前后鼻韵母 + 前后鼻音辨析（一年级上～下）
        # ==============================================================
        {
            "week": 4,
            "stage": "一年级上～下",
            "title": "阶段四 · 18个复韵母与前后鼻韵母（一年级）",
            "summary": "完整学习 8 个复韵母 + 特殊韵母 er + 5 个前鼻韵母 + 4 个后鼻韵母，专项攻克前后鼻音与复韵母标调。",
            "lessons": [
                {
                    "id": "pinyin-s4-compound",
                    "title": "复韵母乐园 · ai ei ui / ao ou iu / ie üe er",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "9 个复韵母与特殊韵母 er",
                        "theme": "meadow",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79213,
                        "cards": [
                            {"id": "ai", "symbol": "ai", "kind": "compound_final", "chant": "姐姐弟弟挨一起 ai ai ai", "word": "白云", "word_pinyin": "bái yún", "speak": "ai，挨在一起 ai ai ai，白云的 bái", "token": "cloud:white"},
                            {"id": "ei", "symbol": "ei", "kind": "compound_final", "chant": "用力砍柴嘿哟嘿 ei ei ei", "word": "水杯", "word_pinyin": "shuǐ bēi", "speak": "ei，水杯的 bēi，ei ei ei", "token": "drop:blue"},
                            {"id": "ui", "symbol": "ui", "kind": "compound_final", "chant": "围上围巾暖洋洋 ui ui ui", "word": "乌龟", "word_pinyin": "wū guī", "speak": "ui，围巾的 wéi，ui ui ui", "token": "star:yellow"},
                            {"id": "ao", "symbol": "ao", "kind": "compound_final", "chant": "奥运五环真骄傲 ao ao ao", "word": "棉袄", "word_pinyin": "mián ǎo", "speak": "ao，棉袄的 ǎo，ao ao ao", "token": "sun:yellow"},
                            {"id": "ou", "symbol": "ou", "kind": "compound_final", "chant": "大海上面小海鸥 ou ou ou", "word": "海鸥", "word_pinyin": "hǎi ōu", "speak": "ou，海鸥的 ōu，ou ou ou", "token": "bird:blue"},
                            {"id": "iu", "symbol": "iu", "kind": "compound_final", "chant": "水上游泳真优秀 iu iu iu", "word": "气球", "word_pinyin": "qì qiú", "speak": "iu，优秀的 yōu，iu iu iu", "token": "bubble:blue"},
                            {"id": "ie", "symbol": "ie", "kind": "compound_final", "chant": "一棵椰树绿叶多 ie ie ie", "word": "树叶", "word_pinyin": "shù yè", "speak": "ie，树叶的 yè，ie ie ie", "token": "leaf:green"},
                            {"id": "ve", "symbol": "üe", "kind": "compound_final", "chant": "一轮弯月挂天空 üe üe üe", "word": "月亮", "word_pinyin": "yuè liang", "speak": "üe，月亮的 yuè，üe üe üe", "token": "moon:yellow"},
                            {"id": "er", "symbol": "er", "kind": "special_final", "chant": "特殊韵母小耳朵 er er er（独立自成音节）", "word": "耳朵", "word_pinyin": "ěr duo", "speak": "er，特殊韵母 er，耳朵的 ěr，不和声母相拼", "token": "rabbit:white"},
                        ],
                    },
                    "subtitle": "一口气认识 8 个复韵母和独立的特殊韵母 er，听准滑动口型！",
                    "meta": _meta(
                        ["pinyin.compound_nasal_finals", "language.listening_instruction"],
                        difficulty="L2", age_range="6-7",
                        stage_codes=["grade1_up"],
                        tags=["复韵母", "特殊韵母er"],
                        goals=["认读 8 个复韵母 ai ei ui ao ou iu ie üe 及特殊韵母 er"],
                        secondary=["language"],
                    ),
                },
                {
                    "id": "pinyin-s4-nasal",
                    "title": "鼻韵母城堡 · 5前鼻 + 4后鼻全集合",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "9 个前后鼻韵母城堡",
                        "theme": "ocean",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79214,
                        "cards": [
                            {"id": "an", "symbol": "an", "kind": "front_nasal", "chant": "天安门前歌声响 an an an", "word": "高山", "word_pinyin": "gāo shān", "speak": "an，前鼻音 an，高山的 shān", "token": "mountain:green"},
                            {"id": "en", "symbol": "en", "kind": "front_nasal", "chant": "轻轻按门铃 en en en", "word": "森林", "word_pinyin": "sēn lín", "speak": "en，前鼻音 en，森林的 sēn", "token": "leaf:green"},
                            {"id": "in", "symbol": "in", "kind": "front_nasal", "chant": "大树底下乘凉荫 in in in", "word": "音乐", "word_pinyin": "yīn yuè", "speak": "in，前鼻音 in，音乐的 yīn", "token": "star:yellow"},
                            {"id": "un", "symbol": "un", "kind": "front_nasal", "chant": "蚊子嗡嗡到处飞 un un un", "word": "春天", "word_pinyin": "chūn tiān", "speak": "un，前鼻音 un，春天的 chūn", "token": "flower:pink"},
                            {"id": "vn", "symbol": "ün", "kind": "front_nasal", "chant": "蓝天飘着白云朵 ün ün ün", "word": "白云", "word_pinyin": "bái yún", "speak": "ün，前鼻音 ün，白云的 yún", "token": "cloud:white"},
                            {"id": "ang", "symbol": "ang", "kind": "back_nasal", "chant": "大羊抬头望月亮 ang ang ang", "word": "阳光", "word_pinyin": "yáng guāng", "speak": "ang，后鼻音 ang，阳光的 yáng", "token": "sun:yellow"},
                            {"id": "eng", "symbol": "eng", "kind": "back_nasal", "chant": "一盏台灯亮堂堂 eng eng eng", "word": "微风", "word_pinyin": "wēi fēng", "speak": "后鼻音，台灯的灯，微风的风", "token": "cloud:white"},
                            {"id": "ing", "symbol": "ing", "kind": "back_nasal", "chant": "一只老鹰飞得高 ing ing ing", "word": "星星", "word_pinyin": "xīng xing", "speak": "ing，后鼻音 ing，星星的 xīng", "token": "eagle:brown"},
                            {"id": "ong", "symbol": "ong", "kind": "back_nasal", "chant": "彩虹桥上敲大钟 ong ong ong", "word": "彩虹", "word_pinyin": "cǎi hóng", "speak": "ong，后鼻音 ong，彩虹的 hóng", "token": "rainbow:red"},
                        ],
                    },
                    "subtitle": "认识 5 个前鼻韵母（an en in un ün）和 4 个后鼻韵母（ang eng ing ong）！",
                    "meta": _meta(
                        ["pinyin.compound_nasal_finals"],
                        difficulty="L2", age_range="6-7",
                        stage_codes=["grade1_up", "grade1_down"],
                        tags=["前鼻韵母", "后鼻韵母"],
                        goals=["掌握全部 5 个前鼻韵母与 4 个后鼻韵母的音形对应"],
                    ),
                },
                {
                    "id": "pinyin-s4-nasal-diff",
                    "title": "前后鼻音辨析实验室（an/ang · en/eng · in/ing）",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "前后鼻音辨析实验室",
                        "theme": "forest",
                        "mode": "confusable_lab",
                        "stage_label": "一二年级巩固",
                        "allow_voice": True,
                        "seed": 79215,
                        "pairs": [
                            {
                                "title": "前鼻音 -n vs 后鼻音 -ng",
                                "tip": "前鼻音 -n 舌尖抵上牙床（收音轻短），后鼻音 -ng 舌根后缩鼻腔共鸣响亮！",
                                "items": [
                                    {"symbol": "an", "chant": "前鼻 an（蓝天 lán）", "word": "蓝天", "speak": "an，前鼻音 an，蓝天的 lán"},
                                    {"symbol": "ang", "chant": "后鼻 ang（太阳 yáng）", "word": "太阳", "speak": "ang，后鼻音 ang，太阳的 yáng"},
                                    {"symbol": "en", "chant": "前鼻 en（森林 sēn）", "word": "森林", "speak": "en，前鼻音 en，森林的 sēn"},
                                    {"symbol": "eng", "chant": "后鼻 eng（风筝 fēng）", "word": "风筝", "speak": "后鼻音，风筝的风，台灯的灯"},
                                    {"symbol": "in", "chant": "前鼻 in（树林 lín）", "word": "树林", "speak": "in，前鼻音 in，树林的 lín"},
                                    {"symbol": "ing", "chant": "后鼻 ing（星星 xīng）", "word": "星星", "speak": "ing，后鼻音 ing，星星的 xīng"},
                                ],
                            }
                        ],
                        "challenges": [
                            {"answer": "ang", "display_word": "阳光", "syllable_hint": "yáng", "options": ["an", "ang", "en", "eng"], "aliases": ["ang", "阳光", "羊"], "prompt": "听听「阳光 yáng」，它是前鼻音 an 还是后鼻音 ang？", "speak": "ang，后鼻音 ang，阳光的 yáng", "token": "sun:yellow"},
                            {"answer": "an", "display_word": "大山", "syllable_hint": "shān", "options": ["an", "ang", "in", "ing"], "aliases": ["an", "大山", "山"], "prompt": "听听「大山 shān」的韵母是前鼻音 an 还是后鼻音 ang？", "speak": "an，前鼻音 an，大山的 shān", "token": "mountain:green"},
                            {"answer": "eng", "display_word": "台灯", "syllable_hint": "dēng", "options": ["en", "eng", "an", "ang"], "aliases": ["eng", "台灯", "灯"], "prompt": "听听「台灯 dēng」，选出对应的鼻韵母！", "speak": "后鼻音，台灯的灯，风筝的风", "token": "star:yellow"},
                            {"answer": "en", "display_word": "大门", "syllable_hint": "mén", "options": ["en", "eng", "in", "ing"], "aliases": ["en", "大门", "门"], "prompt": "听听「大门 mén」的韵母是前鼻音 en 还是后鼻音 eng？", "speak": "en，前鼻音 en，大门的 mén", "token": "box:brown"},
                            {"answer": "ing", "display_word": "老鹰", "syllable_hint": "yīng", "options": ["in", "ing", "en", "eng"], "aliases": ["ing", "老鹰", "鹰"], "prompt": "听听「老鹰 yīng」，选出对应的后鼻韵母！", "speak": "ing，后鼻音 ing，老鹰的 yīng", "token": "eagle:brown"},
                            {"answer": "in", "display_word": "森林", "syllable_hint": "lín", "options": ["in", "ing", "an", "ang"], "aliases": ["in", "森林", "林"], "prompt": "听听「森林 lín」的韵母是前鼻音 in 还是后鼻音 ing？", "speak": "in，前鼻音 in，森林的 lín", "token": "leaf:green"},
                        ],
                    },
                    "subtitle": "听清前鼻音 -n 和后鼻音 -ng 的共鸣差异，支持点选与开口跟读闯关！",
                    "meta": _meta(
                        ["pinyin.compound_nasal_finals", "language.speak_clear_words"],
                        difficulty="L3", age_range="6-8",
                        stage_codes=["grade1_down", "grade2_up"],
                        tags=["前后鼻音辨析", "易混攻坚", "开口跟读"],
                        goals=["精准区分 an/ang、en/eng、in/ing 前后鼻韵母"],
                        secondary=["language"],
                    ),
                },
            ],
        },
        # ==============================================================
        # 阶段五：16 个整体认读音节 + 看拼音识词短句综合（一年级～二年级巩固）
        # ==============================================================
        {
            "week": 5,
            "stage": "一二年级巩固",
            "title": "阶段五 · 16个整体认读音节与拼读识词综合（一二年级）",
            "summary": "一口气直呼全部 16 个整体认读音节（不拼读直接读），再挑战看拼音识词与短句拼读综合关！",
            "lessons": [
                {
                    "id": "pinyin-s5-whole-1",
                    "title": "整体认读馆 ① · zhi chi shi ri / zi ci si / yi wu yu",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "整体认读 ① · 10 个直呼音节",
                        "theme": "meadow",
                        "mode": "card_learn",
                        "stage_label": "一年级上",
                        "seed": 79216,
                        "cards": [
                            {"id": "zhi", "symbol": "zhi", "kind": "whole", "chant": "整体认读不分开，织布 zhī zhī zhī", "word": "蜘蛛", "word_pinyin": "zhī zhū", "speak": "整体认读音节 zhi，蜘蛛的 zhī", "token": "star:yellow"},
                            {"id": "chi", "symbol": "chi", "kind": "whole", "chant": "整体认读直接呼，吃饭 chī chī chī", "word": "吃苹果", "word_pinyin": "chī", "speak": "整体认读音节 chi，吃饭的 chī", "token": "apple:red"},
                            {"id": "shi", "symbol": "shi", "kind": "whole", "chant": "整体认读响亮呼，狮子 shī shī shī", "word": "狮子", "word_pinyin": "shī zi", "speak": "整体认读音节 shi，狮子的 shī", "token": "sun:yellow"},
                            {"id": "ri", "symbol": "ri", "kind": "whole", "chant": "整体认读红日升，日出 rì rì rì", "word": "红日", "word_pinyin": "hóng rì", "speak": "整体认读音节 ri，红日的 rì", "token": "sun:yellow"},
                            {"id": "zi", "symbol": "zi", "kind": "whole", "chant": "整体认读平舌音，紫色 zǐ zǐ zǐ", "word": "写字", "word_pinyin": "xiě zì", "speak": "整体认读音节 zi，写字的 zì", "token": "grape:purple"},
                            {"id": "ci", "symbol": "ci", "kind": "whole", "chant": "整体认读平舌音，刺猬 cì cì cì", "word": "刺猬", "word_pinyin": "cì wei", "speak": "整体认读音节 ci，刺猬的 cì", "token": "bear:brown"},
                            {"id": "si", "symbol": "si", "kind": "whole", "chant": "整体认读平舌音，蚕丝 sī sī sī", "word": "吐丝", "word_pinyin": "tǔ sī", "speak": "整体认读音节 si，吐丝的 sī", "token": "butterfly:pink"},
                            {"id": "yi", "symbol": "yi", "kind": "whole", "chant": "大 y 带小 i，衣服 yī yī yī", "word": "衣服", "word_pinyin": "yī fu", "speak": "整体认读音节 yi，衣服的 yī", "token": "flower:pink"},
                            {"id": "wu", "symbol": "wu", "kind": "whole", "chant": "大 w 带小 u，乌龟 wū wū wū", "word": "乌龟", "word_pinyin": "wū guī", "speak": "整体认读音节 wu，乌龟的 wū", "token": "drop:blue"},
                            {"id": "yu", "symbol": "yu", "kind": "whole", "chant": "大 y 带小 ü 摘帽，小鱼 yú yú yú", "word": "小鱼", "word_pinyin": "xiǎo yú", "speak": "整体认读音节 yu，小鱼的 yú", "token": "fish:orange"},
                        ],
                    },
                    "subtitle": "整体认读音节不拆拼、一口气直呼！先攻克前 10 个！",
                    "meta": _meta(
                        ["pinyin.whole_syllables_16", "pinyin.initials_23"],
                        difficulty="L2", age_range="6-7",
                        stage_codes=["grade1_up"],
                        tags=["整体认读音节", "直呼"],
                        goals=["直呼掌握 zhi chi shi ri zi ci si yi wu yu 共 10 个整体认读音节"],
                    ),
                },
                {
                    "id": "pinyin-s5-whole-2",
                    "title": "整体认读馆 ② · ye yue yuan yin yun ying",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "整体认读 ② · 6 个韵母直呼音节",
                        "theme": "ocean",
                        "mode": "card_learn",
                        "stage_label": "一年级上～二年级",
                        "seed": 79217,
                        "cards": [
                            {"id": "ye", "symbol": "ye", "kind": "whole", "chant": "绿绿树叶直呼 ye ye ye", "word": "树叶", "word_pinyin": "shù yè", "speak": "整体认读音节 ye，树叶的 yè", "token": "leaf:green"},
                            {"id": "yue", "symbol": "yue", "kind": "whole", "chant": "弯弯月亮直呼 yue（小 ü 见 y 脱帽）", "word": "月亮", "word_pinyin": "yuè liang", "speak": "整体认读音节 yue，月亮的 yuè", "token": "moon:yellow"},
                            {"id": "yuan", "symbol": "yuan", "kind": "whole", "chant": "圆圆月亮直呼 yuan（小 ü 见 y 脱帽）", "word": "圆月", "word_pinyin": "yuán yuè", "speak": "整体认读音节 yuan，圆圆的 yuán", "token": "circle:red"},
                            {"id": "yin", "symbol": "yin", "kind": "whole", "chant": "大 y 牵手 in，音乐 yīn yīn yīn", "word": "音乐", "word_pinyin": "yīn yuè", "speak": "整体认读音节 yin，音乐的 yīn", "token": "star:yellow"},
                            {"id": "yun", "symbol": "yun", "kind": "whole", "chant": "大 y 牵手 ün 摘帽，白云 yún yún yún", "word": "白云", "word_pinyin": "bái yún", "speak": "整体认读音节 yun，白云的 yún", "token": "cloud:white"},
                            {"id": "ying", "symbol": "ying", "kind": "whole", "chant": "大 y 牵手 ing，老鹰 yīng yīng yīng", "word": "老鹰", "word_pinyin": "lǎo yīng", "speak": "整体认读音节 ying，老鹰的 yīng", "token": "eagle:brown"},
                        ],
                    },
                    "subtitle": "拿下最后 6 个整体认读音节 ye yue yuan yin yun ying，16 个全部集齐！",
                    "meta": _meta(
                        ["pinyin.whole_syllables_16", "pinyin.compound_nasal_finals"],
                        difficulty="L2", age_range="6-8",
                        stage_codes=["grade1_up", "grade2_up"],
                        tags=["整体认读音节", "直呼", "16整体认读集齐"],
                        goals=["直呼掌握 ye yue yuan yin yun ying，完成全部 16 个整体认读音节"],
                    ),
                },
                {
                    "id": "pinyin-s5-word-bridge",
                    "title": "看拼音识词与短句拼读综合大闯关",
                    "domain": "literacy",
                    "kind": "template",
                    "template": "pinyin_magic",
                    "args": {
                        "title": "看拼音识词与短句大闯关",
                        "theme": "meadow",
                        "mode": "word_bridge",
                        "stage_label": "一二年级综合",
                        "seed": 79218,
                        "bridge_rounds": [
                            {
                                "pinyin": "xī guā",
                                "answer": "西瓜",
                                "options": ["西瓜", "南瓜", "苹果"],
                                "prompt": "拼一拼上面的拼音，点出对应的水果词语！",
                                "speak": "西瓜！哥、乌、啊，拼出瓜，是三拼音节哦！",
                                "note": "三拼音节：g-u-ā → guā",
                            },
                            {
                                "pinyin": "xiǎo yú",
                                "answer": "小鱼",
                                "options": ["小鱼", "小鸭", "小鸟"],
                                "prompt": "注意整体认读 yú（y+ü摘帽），选出正确词语！",
                                "speak": "小鱼！鱼是整体认读音节！",
                                "note": "整体认读 + 三拼音节：x-i-ǎo + yú",
                            },
                            {
                                "pinyin": "yuè liang",
                                "answer": "月亮",
                                "options": ["月亮", "太阳", "星星"],
                                "prompt": "第二个音节 liang 读轻声不标调，拼一拼是谁？",
                                "speak": "月亮！月是整体认读音节！",
                                "note": "整体认读 yuè + 轻声 liang",
                            },
                            {
                                "pinyin": "bái yún",
                                "answer": "白云",
                                "options": ["白云", "蓝天", "彩虹"],
                                "prompt": "复韵母 ai + 整体认读 yún，选出正确词语！",
                                "speak": "白云！白、云，白云！",
                                "note": "标调口诀：bái 有 a 标在 a 上",
                            },
                            {
                                "pinyin": "wǒ ài dú shū",
                                "answer": "我爱读书",
                                "options": ["我爱读书", "我去打球", "我要画画"],
                                "prompt": "短句挑战！一口气拼读完整句话，选出正确句子！",
                                "speak": "我爱读书！我、爱、读、书！",
                                "note": "综合实战：翘舌 shū + 复韵母 ài",
                            },
                        ],
                    },
                    "subtitle": "把声母、韵母、四声调、轻声、三拼和整体认读融会贯通，开始自己读词读句吧！",
                    "meta": _meta(
                        ["pinyin.blending_rules", "pinyin.whole_syllables_16", "pinyin.four_tones", "literacy.picture_story_comprehension"],
                        difficulty="L3", age_range="6-8",
                        stage_codes=["grade1_up", "grade1_down", "grade2_up"],
                        tags=["看拼音识词", "短句拼读", "综合闯关", "二年级易混巩固"],
                        goals=["综合运用全部汉语拼音规则独立拼读高频词语与短句"],
                        secondary=["literacy"],
                    ),
                },
            ],
        },
    ]

    # 额外在阶段三/四的拼读与标调检验中，确认 blend_syllable 计算结果全部自洽，
    # 并将所有拼音 speak 统一转为纯普通话汉字呼读音（目标 #1094：零裸拉丁字母）
    for w in weeks:
        for les in w["lessons"]:
            args = les.get("args") or {}
            for br in args.get("blend_rounds", []):
                blend_syllable(br["initial"], br["final"], medial=br.get("medial", ""), tone=br["tone"])
            for key in ("cards", "tone_rounds", "blend_rounds", "challenges", "bridge_rounds"):
                for item in args.get(key, []):
                    if isinstance(item, dict) and item.get("speak"):
                        item["speak"] = pinyin_to_mandarin_speech(item["speak"])
                        assert not has_bare_latin_pinyin(item["speak"]), f"残留裸拉丁字母: {les['id']} {item['speak']!r}"
            for grp in args.get("pairs", []):
                if isinstance(grp, dict):
                    for item in grp.get("items", []):
                        if isinstance(item, dict) and item.get("speak"):
                            item["speak"] = pinyin_to_mandarin_speech(item["speak"])
                            assert not has_bare_latin_pinyin(item["speak"]), f"残留裸拉丁字母: {les['id']} {item['speak']!r}"

    pack: dict[str, Any] = {
        "pack_id": "pinyin",
        "title": "小小AI启蒙岛 · 汉语拼音",
        "description": "对标教育部统编语文拼音单元与洪恩/学而思/斑马专业阶梯：5 阶段 18 节绘本互动课，100% 覆盖 23 声母、24 韵母、16 整体认读、四声调标调与 j q x y + ü 摘帽规则（幼小衔接～二年级）。",
        "age_range": "4-8（幼小衔接～二年级）",
        "domains": [
            {"id": "literacy", "name": "汉语拼音"},
        ],
        "outfits": [
            {"id": "dino_hat", "name": "恐龙帽", "stars_required": 0},
            {"id": "space_helmet", "name": "太空盔", "stars_required": 3},
            {"id": "magic_hat", "name": "魔法帽", "stars_required": 4},
            {"id": "doctor_glasses", "name": "博士镜", "stars_required": 5},
            {"id": "crown", "name": "小皇冠", "stars_required": 6},
        ],
        "weeks": weeks,
    }
    return pack


def main() -> int:
    pack = build_pinyin_pack()
    cov = validate_pinyin_pack_coverage(pack)
    if not cov["complete"]:
        print("拼音课程包大纲覆盖不完整：", json.dumps(cov, ensure_ascii=False, indent=2))
        return 1
    rendered = json.dumps(pack, ensure_ascii=False, indent=2) + "\n"
    if "--check" in sys.argv:
        if not OUT_PATH.is_file() or OUT_PATH.read_text("utf-8") != rendered:
            print(f"{OUT_PATH} 与生成器不一致，请运行 python tools/build_pinyin_pack.py")
            return 1
        print(f"OK: {OUT_PATH} 覆盖完整（{cov['lesson_count']} 课，23声母/24韵母/16整体认读/全规则 100%）")
        return 0
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(rendered, "utf-8")
    print(f"built {OUT_PATH} ({len(rendered.encode()) // 1024} KB, {cov['lesson_count']} 课, 100% 大纲覆盖)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
