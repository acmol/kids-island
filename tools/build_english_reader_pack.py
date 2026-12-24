#!/usr/bin/env python3
"""生成 100% 原创 G1–G5 分级英语互动绘本关卡包 courses/island/weeks/english_reader.json（目标 #844 / G-P1-05）。

覆盖：
- 5 个年级（grade1–grade5，上下册全 10 个 stage_codes）共 25 篇原创分级绘本
- RAZ D–U 与蓝思 180L–930L 梯度递进，虚构故事与非虚构科普均衡覆盖
- 覆盖全部 15 个小学英语知识图谱 KP（补齐 G3–G5 全部 9 个待补知识点，全站 english 达 22/22 = 100%）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.english_reader_rules import validate_english_reader_args  # noqa: E402

OUT_PATH = ROOT / "courses" / "island" / "weeks" / "english_reader.json"


def _v(word: str, ipa: str, pos: str, cn: str, en_def: str, icon: str, example: str) -> dict[str, Any]:
    return {
        "word": word,
        "ipa": ipa,
        "pos": pos,
        "cn": cn,
        "en_def": en_def,
        "icon": icon,
        "example": example,
    }


def _page(pid: str, scene: str, caption_cn: str, sents: list[tuple[str, str, list[str]]]) -> dict[str, Any]:
    return {
        "id": pid,
        "scene": scene,
        "caption_cn": caption_cn,
        "sentences": [
            {"id": f"{pid}s{i}", "en": en, "cn": cn, "focus_words": fws}
            for i, (en, cn, fws) in enumerate(sents, 1)
        ],
    }


def _fill(
    prompt_cn: str,
    scene: str,
    effect: str,
    before: str,
    after: str,
    answer: str,
    options: list[str],
    hint_cn: str,
    explanation_cn: str,
) -> dict[str, Any]:
    return {
        "type": "scene_fill",
        "id": "t1",
        "prompt_cn": prompt_cn,
        "scene": scene,
        "effect": effect,
        "sentence_parts": [before, after],
        "answer": answer,
        "options": options,
        "hint_cn": hint_cn,
        "explanation_cn": explanation_cn,
    }


def _match(
    prompt_cn: str,
    clue_en: str,
    clue_cn: str,
    answer_id: str,
    options: list[tuple[str, str, str, str]],
    hint_cn: str,
    explanation_cn: str,
) -> dict[str, Any]:
    return {
        "type": "story_match",
        "id": "t2",
        "prompt_cn": prompt_cn,
        "clue_en": clue_en,
        "clue_cn": clue_cn,
        "answer_id": answer_id,
        "options": [
            {"id": oid, "label_en": len_, "label_cn": lcn, "icon": icon}
            for oid, len_, lcn, icon in options
        ],
        "hint_cn": hint_cn,
        "explanation_cn": explanation_cn,
    }


def _order(
    prompt_cn: str,
    cards: list[tuple[str, str, str, str]],
    correct_order: list[str],
    hint_cn: str,
    explanation_cn: str,
) -> dict[str, Any]:
    return {
        "type": "story_order",
        "id": "t2",
        "prompt_cn": prompt_cn,
        "cards": [
            {"id": cid, "en": en, "cn": cn, "icon": icon}
            for cid, en, cn, icon in cards
        ],
        "correct_order": correct_order,
        "hint_cn": hint_cn,
        "explanation_cn": explanation_cn,
    }


def _speak(
    prompt_cn: str,
    target_sentence: str,
    target_cn: str,
    keywords: list[str],
    fb_choices: list[tuple[str, str, str]],
    fb_answer_id: str,
    hint_cn: str,
    explanation_cn: str,
) -> dict[str, Any]:
    return {
        "type": "speak_echo",
        "id": "t3",
        "prompt_cn": prompt_cn,
        "target_sentence": target_sentence,
        "target_cn": target_cn,
        "keywords": keywords,
        "fallback_choices": [
            {"id": fid, "en": en, "cn": cn}
            for fid, en, cn in fb_choices
        ],
        "fallback_answer_id": fb_answer_id,
        "hint_cn": hint_cn,
        "explanation_cn": explanation_cn,
    }


def _lesson(
    *,
    lid: str,
    title_cn: str,
    subtitle: str,
    stage_codes: list[str],
    age_range: str,
    difficulty: str,
    kps: list[str],
    tags: list[str],
    args: dict[str, Any],
) -> dict[str, Any]:
    errs = validate_english_reader_args(args)
    if errs:
        raise ValueError(f"Lesson {lid} invalid args: {errs}")
    return {
        "id": lid,
        "title": f"{args['grade']}·RAZ {args['raz_level']}《{title_cn}》",
        "subtitle": subtitle,
        "domain": "english",
        "kind": "template",
        "template": "english_reader",
        "meta": {
            "category": "english",
            "stage_codes": stage_codes,
            "age_range": age_range,
            "difficulty": difficulty,
            "knowledge_points": kps,
            "tags": ["english_reader", f"RAZ-{args['raz_level']}", args["genre"], *tags],
        },
        "args": args,
    }


def build_weeks() -> dict[str, Any]:
    # ============================ G1 (RAZ D–F, 180L–330L) ============================
    g1_lessons = [
        _lesson(
            lid="er-g1-01",
            title_cn="阳光公园野餐",
            subtitle="一年级 RAZ D 启蒙故事：在公园野餐中认读高频词与日常问候。",
            stage_codes=["grade1_up", "grade1_down"],
            age_range="6-7",
            difficulty="L2",
            kps=["english.sight_words_dolch_100", "english.starters_speaking_raz_dj"],
            tags=["公园野餐", "高频词"],
            args={
                "book_id": "er-g1-01",
                "title": "Sunny Park Picnic",
                "title_cn": "阳光公园野餐",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G1",
                "raz_level": "D",
                "lexile": "180L",
                "curriculum_level": "课标预备级",
                "vocab_tier": "picture",
                "cover_scene": "park_picnic",
                "pages": [
                    _page("p1", "park_picnic", "周六早晨，暖暖的阳光洒在绿草地上。", [
                        ("It is a warm sunny morning at the park.", "公园里是一个温暖晴朗的早晨。", ["sunny"]),
                        ("Leo waves hello to his best friend.", "利奥向他最好的朋友挥手打招呼。", []),
                    ]),
                    _page("p2", "park_picnic", "利奥打开野餐篮，拿出甜甜的红苹果。", [
                        ("Leo opens his red basket on the grass.", "利奥在草地上打开他的红篮子。", ["basket"]),
                        ("He shares a sweet apple with Mia.", "他和米娅分享了一个甜甜的苹果。", ["share"]),
                    ]),
                    _page("p3", "park_picnic", "小狗开心地在树下摇着尾巴。", [
                        ("A happy puppy wags its tail under the green tree.", "一只开心的小狗在绿树下摇着尾巴。", ["puppy"]),
                    ]),
                ],
                "vocab": [
                    _v("sunny", "/ˈsʌni/", "adj.", "晴朗的", "bright with warm sunlight", "sun:yellow", "Today is a sunny Saturday."),
                    _v("basket", "/ˈbɑːskɪt/", "n.", "篮子", "a container for carrying food or toys", "box:brown", "Put the fruit in the basket."),
                    _v("share", "/ʃeə(r)/", "v.", "分享", "to let a friend have part of something", "apple:red", "We share apples at the park."),
                    _v("puppy", "/ˈpʌpi/", "n.", "小狗", "a cute young dog", "dog:brown", "The puppy likes to play."),
                ],
                "tasks": [
                    _fill("拖入或点选正确词块，点亮公园的太阳！", "park_picnic", "sun_glow",
                          "It is a warm ", " morning at the park.", "sunny", ["sunny", "rainy", "dark"],
                          "回忆第 1 页：公园的早晨是晴朗的哦！", "sunny 表示“晴朗的”，a warm sunny morning 是温暖晴朗的早晨。"),
                    _match("听读句子，点出最符合剧情的画面！",
                           "Leo opens his red basket and shares a sweet apple.", "利奥打开红篮子分享甜甜的苹果。",
                           "m1", [
                               ("m1", "Sharing a red apple", "分享红苹果", "apple:red"),
                               ("m2", "Swimming in deep sea", "在深海游泳", "fish:orange"),
                               ("m3", "Watching stars at night", "夜晚看星星", "star:yellow"),
                           ], "抓住关键词 basket 和 apple！", "句子里利奥打开篮子分享苹果，选红苹果卡片！"),
                    _speak("跟读句子，或点选下方关键词完成静音打卡！",
                           "We share sweet apples with our happy puppy.", "我们和开心的小狗分享甜甜的苹果。",
                           ["share", "apples", "puppy"], [
                               ("f1", "share · apples · puppy", "分享 · 苹果 · 小狗"),
                               ("f2", "drive · bus · bridge", "驾驶 · 公交 · 大桥"),
                               ("f3", "snow · mountain · coat", "白雪 · 高山 · 外套"),
                           ], "f1", "留意关键词 share、apples 和 puppy。", "流畅抓住了核心词 share、apples 和 puppy！"),
                ],
            },
        ),
        _lesson(
            lid="er-g1-02",
            title_cn="我的红色文具盒",
            subtitle="一年级 RAZ D 校园生活：认读文具与颜色数字，学会礼貌借文具。",
            stage_codes=["grade1_up"],
            age_range="6-7",
            difficulty="L2",
            kps=["english.sight_words_dolch_100", "english.starters_speaking_raz_dj"],
            tags=["文具", "校园交际"],
            args={
                "book_id": "er-g1-02",
                "title": "My Red Pencil Box",
                "title_cn": "我的红色文具盒",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G1",
                "raz_level": "D",
                "lexile": "200L",
                "curriculum_level": "课标预备级",
                "vocab_tier": "picture",
                "cover_scene": "school_classroom",
                "pages": [
                    _page("p1", "school_classroom", "铃声响了，美术课开始啦！", [
                        ("I put my red pencil box on the desk.", "我把红色文具盒放在书桌上。", ["pencil", "desk"]),
                    ]),
                    _page("p2", "school_classroom", "文具盒里有彩笔、尺子和橡皮。", [
                        ("Inside I have three crayons and a small ruler.", "里面我有三支蜡笔和一把小尺子。", ["ruler"]),
                    ]),
                    _page("p3", "school_classroom", "同桌忘带彩笔，我大方地借给她一起画彩虹。", [
                        ("We draw a bright rainbow together in class.", "我们在课堂上一起画了一道明亮的彩虹。", ["rainbow"]),
                    ]),
                ],
                "vocab": [
                    _v("pencil", "/ˈpensl/", "n.", "铅笔", "a thin tool used for writing or drawing", "star:yellow", "I write my name with a pencil."),
                    _v("desk", "/desk/", "n.", "书桌", "a table where students read and write", "box:brown", "Keep your desk tidy."),
                    _v("ruler", "/ˈruːlə(r)/", "n.", "尺子", "a straight strip for measuring or drawing lines", "square:blue", "Use a ruler to draw straight lines."),
                    _v("rainbow", "/ˈreɪnbəʊ/", "n.", "彩虹", "a colorful arch in the sky after rain", "rainbow", "The rainbow has seven colors."),
                ],
                "tasks": [
                    _fill("补全课堂句子，点亮教室里的灵感小灯泡！", "school_classroom", "lightbulb_on",
                          "I put my red ", " box on the desk.", "pencil", ["pencil", "whale", "cloud"],
                          "书桌上放的是红色文具盒（pencil box）哦！", "pencil box 是文具盒，放进教室书桌正合适。"),
                    _match("听读句子，找出课堂上画出的作品！",
                           "We draw a bright rainbow together in class.", "我们在课堂上一起画明亮的彩虹。",
                           "m2", [
                               ("m1", "Baking a chocolate cake", "烤巧克力蛋糕", "peach:pink"),
                               ("m2", "Drawing a bright rainbow", "画明亮的彩虹", "rainbow"),
                               ("m3", "Feeding pond frogs", "喂池塘小青蛙", "duck:yellow"),
                           ], "注意单词 draw 和 rainbow！", "draw a bright rainbow 表示画一道明亮的彩虹。"),
                    _speak("跟读句子，或点选正确关键词卡片！",
                           "My pencil and ruler are on the desk.", "我的铅笔和尺子在书桌上。",
                           ["pencil", "ruler", "desk"], [
                               ("f1", "pencil · ruler · desk", "铅笔 · 尺子 · 书桌"),
                               ("f2", "rocket · mars · solar", "火箭 · 火星 · 太阳能"),
                               ("f3", "turtle · coral · wave", "海龟 · 珊瑚 · 海浪"),
                           ], "f1", "记住三件校园词：pencil、ruler、desk。", "校园文具词汇掌握得稳稳的！"),
                ],
            },
        ),
        _lesson(
            lid="er-g1-03",
            title_cn="小种子快长大",
            subtitle="一年级 RAZ E 自然科学科普：观察种子喝水、发芽、开花的顺序。",
            stage_codes=["grade1_up", "grade1_down"],
            age_range="6-7",
            difficulty="L2",
            kps=["english.starters_speaking_raz_dj", "english.sight_words_dolch_100"],
            tags=["植物生长", "自然科学"],
            args={
                "book_id": "er-g1-03",
                "title": "Little Seed Grows Up",
                "title_cn": "小种子快长大",
                "theme": "forest",
                "genre": "nonfiction",
                "grade": "G1",
                "raz_level": "E",
                "lexile": "240L",
                "curriculum_level": "课标预备级",
                "vocab_tier": "picture",
                "cover_scene": "rainy_garden",
                "pages": [
                    _page("p1", "rainy_garden", "一粒小小的棕色种子睡在湿润的泥土里。", [
                        ("A tiny brown seed sleeps in soft soil.", "一粒小小的棕色种子睡在松软的泥土里。", ["seed"]),
                    ]),
                    _page("p2", "rainy_garden", "春雨滴落，绿绿的小芽顶出地面。", [
                        ("Cool rain falls and a green sprout pops up.", "凉爽的雨水落下，一株绿芽冒了出来。", ["rain", "sprout"]),
                    ]),
                    _page("p3", "rainy_garden", "在阳光照耀下，它长成了一朵金黄色的花。", [
                        ("Warm sun helps the plant bloom into a yellow flower.", "温暖的阳光帮助植物开出黄色的花朵。", ["flower"]),
                    ]),
                ],
                "vocab": [
                    _v("seed", "/siːd/", "n.", "种子", "a small part of a plant that can grow into a new plant", "egg:cream", "Plant a seed in the garden."),
                    _v("rain", "/reɪn/", "n.", "雨水", "water drops falling from clouds", "drop:blue", "Plants love gentle spring rain."),
                    _v("sprout", "/spraʊt/", "n.", "嫩芽", "a new little green shoot growing from a seed", "leaf:green", "A green sprout grows toward the sun."),
                    _v("flower", "/ˈflaʊə(r)/", "n.", "花朵", "the colorful part of a plant that blooms", "flower:yellow", "Bees visit the yellow flower."),
                ],
                "tasks": [
                    _fill("填对词块，让花园里的绿芽拔高开花！", "rainy_garden", "sprout_grow",
                          "Cool rain falls and a green ", " pops up.", "sprout", ["sprout", "bus", "clock"],
                          "雨水落下后，土里冒出来的是什么？", "sprout 是嫩芽，雨水滋润后小芽破土而出！"),
                    _order("把小种子长大的 3 个步骤按先后顺序排一排！", [
                        ("c1", "First, a tiny seed sleeps in soil.", "首先，小种子睡在泥土里。", "egg:cream"),
                        ("c2", "Next, cool rain helps a sprout pop up.", "接着，雨水帮嫩芽顶出来。", "leaf:green"),
                        ("c3", "Finally, a yellow flower blooms.", "最后，金黄色的花朵盛开。", "flower:yellow"),
                    ], ["c1", "c2", "c3"], "按照 种子 → 发芽 → 开花 的自然顺序！", "种子吸水先发芽，晒太阳后才开花！"),
                    _speak("跟读植物生长句，或点选核心词卡片！",
                           "Rain and sun help the seed grow into a flower.", "雨水和阳光帮助种子长成花朵。",
                           ["rain", "seed", "flower"], [
                               ("f1", "rain · seed · flower", "雨水 · 种子 · 花朵"),
                               ("f2", "cake · spoon · oven", "蛋糕 · 勺子 · 烤箱"),
                               ("f3", "train · ticket · road", "火车 · 车票 · 马路"),
                           ], "f1", "抓住三个自然词：rain、seed、flower。", "自然科学小达人，表达清晰极了！"),
                ],
            },
        ),
        _lesson(
            lid="er-g1-04",
            title_cn="雨天小鸭踩水洼",
            subtitle="一年级 RAZ E 天气与动物故事：学习天气形容词与动作短语。",
            stage_codes=["grade1_down"],
            age_range="6-7",
            difficulty="L2",
            kps=["english.starters_speaking_raz_dj", "english.sight_words_dolch_100"],
            tags=["天气", "小动物"],
            args={
                "book_id": "er-g1-04",
                "title": "Rainy Day Ducklings",
                "title_cn": "雨天小鸭踩水洼",
                "theme": "ocean",
                "genre": "fiction",
                "grade": "G1",
                "raz_level": "E",
                "lexile": "280L",
                "curriculum_level": "课标预备级",
                "vocab_tier": "picture",
                "cover_scene": "rainy_garden",
                "pages": [
                    _page("p1", "rainy_garden", "灰色的云飘来，花园下起沙沙小雨。", [
                        ("Gray clouds bring gentle rain to the garden.", "灰色的云给花园带来了温柔的小雨。", ["cloud"]),
                    ]),
                    _page("p2", "rainy_garden", "三只黄鸭子开心地跳进亮晶晶的水洼。", [
                        ("Three little ducks splash in a shiny puddle.", "三只小鸭子在亮晶晶的水洼里踩水花。", ["duck", "puddle"]),
                    ]),
                    _page("p3", "park_picnic", "雨停太阳出来，小鸭抖抖翅膀唱起歌。", [
                        ("The sun shines again and the ducks shake each wing.", "太阳又照耀了，小鸭抖了抖每一只翅膀。", ["wing"]),
                    ]),
                ],
                "vocab": [
                    _v("cloud", "/klaʊd/", "n.", "云朵", "a fluffy mass of tiny water drops in the sky", "cloud:white", "A white cloud floats in the sky."),
                    _v("duck", "/dʌk/", "n.", "鸭子", "a water bird that loves to swim and quack", "duck:yellow", "The yellow duck swims fast."),
                    _v("puddle", "/ˈpʌdl/", "n.", "水洼", "a small pool of rainwater on the ground", "drop:blue", "Wear boots to jump in a puddle."),
                    _v("wing", "/wɪŋ/", "n.", "翅膀", "the body part a bird uses to fly", "wing:blue", "The little bird flaps its wing."),
                ],
                "tasks": [
                    _fill("选择正确词块，让花园落下清凉的小雨！", "rainy_garden", "rain_drop",
                          "Three little ducks splash in a shiny ", ".", "puddle", ["puddle", "rocket", "desk"],
                          "雨天地面上亮晶晶的小水坑叫什么？", "puddle 是水洼，小鸭最喜欢在水洼里踩水花！"),
                    _match("听读句子，找到雨停后小鸭正在做的事！",
                           "The sun shines again and the ducks shake each wing.", "太阳又出来了，小鸭抖抖翅膀。",
                           "m3", [
                               ("m1", "Reading in a library", "在图书馆看书", "newspaper:white"),
                               ("m2", "Flying a space rocket", "驾驶太空火箭", "rocket:blue"),
                               ("m3", "Shaking wings in the sun", "在阳光下抖翅膀", "duck:yellow"),
                           ], "找找单词 sun、ducks 和 wing！", "太阳出来后小鸭在阳光下抖动翅膀。"),
                    _speak("跟读句子，或点选关键词卡片通关！",
                           "Little ducks splash in the puddle under gray clouds.", "小鸭在灰云下的水洼里踩水花。",
                           ["ducks", "puddle", "clouds"], [
                               ("f1", "ducks · puddle · clouds", "小鸭 · 水洼 · 云朵"),
                               ("f2", "owl · cave · lantern", "猫头鹰 · 山洞 · 灯笼"),
                               ("f3", "bridge · river · cable", "大桥 · 河流 · 钢索"),
                           ], "f1", "记住三个关键词：ducks、puddle、clouds。", "雨天绘本读得真有画面感！"),
                ],
            },
        ),
        _lesson(
            lid="er-g1-05",
            title_cn="烘焙熊的魔法蛋糕",
            subtitle="一年级 RAZ F Magic-e 故事：在故事语境中巩固 cake / bake / plate 长元音。",
            stage_codes=["grade1_up", "grade1_down"],
            age_range="6-7",
            difficulty="L2",
            kps=["english.phonics_magic_e_long_vowels", "english.starters_speaking_raz_dj"],
            tags=["Magic-e", "烘焙分享"],
            args={
                "book_id": "er-g1-05",
                "title": "Baker Bear's Cake",
                "title_cn": "烘焙熊的魔法蛋糕",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G1",
                "raz_level": "F",
                "lexile": "330L",
                "curriculum_level": "课标预备级",
                "vocab_tier": "picture",
                "cover_scene": "kitchen_bake",
                "pages": [
                    _page("p1", "kitchen_bake", "小熊系上围裙，准备为朋友烤一个草莓蛋糕。", [
                        ("Baker Bear wants to bake a sweet cake today.", "烘焙熊今天想烤一个甜甜的蛋糕。", ["bake", "cake"]),
                    ]),
                    _page("p2", "kitchen_bake", "蛋糕烤得香喷喷，他小心放上圆圆的瓷盘。", [
                        ("He puts the warm cake on a white plate.", "他把温热的蛋糕放进一只白色盘子里。", ["plate"]),
                    ]),
                    _page("p3", "kitchen_bake", "大家围坐一起许愿，露出甜甜的微笑。", [
                        ("Every friend gives Bear a big happy smile.", "每位朋友都给了小熊一个大大的开心微笑。", ["smile"]),
                    ]),
                ],
                "vocab": [
                    _v("bake", "/beɪk/", "v.", "烘焙；烤", "to cook bread or cake inside a warm oven", "bear:brown", "Mom and I bake cookies on Sunday."),
                    _v("cake", "/keɪk/", "n.", "蛋糕", "a sweet soft food for birthdays and parties", "strawberry:red", "This strawberry cake tastes yummy."),
                    _v("plate", "/pleɪt/", "n.", "盘子", "a flat dish for serving food", "circle:yellow", "Pass me the clean plate, please."),
                    _v("smile", "/smaɪl/", "n.", "微笑", "a happy look with the corners of your mouth turned up", "heart:pink", "A kind smile warms everyone."),
                ],
                "tasks": [
                    _fill("选对 Magic-e 动词，点亮温暖的草莓蛋糕烛光！", "kitchen_bake", "star_burst",
                          "Baker Bear wants to ", " a sweet cake today.", "bake", ["bake", "swim", "climb"],
                          "烤蛋糕用的 Magic-e 动词是哪一个？", "bake 中 a_e 发长音 /eɪ/，表示“烘焙、烤”！"),
                    _match("听读句子，点出最符合第 2 页的画面！",
                           "He puts the warm cake on a white plate.", "他把温热的蛋糕放上白色盘子。",
                           "m1", [
                               ("m1", "Warm cake on a plate", "盘子上的温热蛋糕", "strawberry:red"),
                               ("m2", "Fossils in a museum", "博物馆里的恐龙化石", "bone:cream"),
                               ("m3", "A bus on a highway", "公路上的公交车", "box:brown"),
                           ], "留意 cake 和 plate 这两个 Magic-e 词！", "蛋糕放在白色盘子上，完美匹配！"),
                    _speak("跟读含 Magic-e 的句子，或点选关键词打卡！",
                           "We bake a sweet cake and share a big smile.", "我们烤一个甜甜的蛋糕，分享大大的微笑。",
                           ["bake", "cake", "smile"], [
                               ("f1", "bake · cake · smile", "烘焙 · 蛋糕 · 微笑"),
                               ("f2", "freeze · ice · arctic", "结冰 · 冰块 · 北极"),
                               ("f3", "seed · soil · roots", "种子 · 泥土 · 树根"),
                           ], "f1", "读准长元音 bake、cake、smile！", "Magic-e 长元音发音清晰又自然！"),
                ],
            },
        ),
    ]

    # ============================ G2 (RAZ G–I, 340L–480L) ============================
    g2_lessons = [
        _lesson(
            lid="er-g2-01",
            title_cn="池塘里住着小青蛙",
            subtitle="二年级 RAZ G 生态科普：掌握 There is / There are 句型与池塘生物。",
            stage_codes=["grade2_up", "grade2_down"],
            age_range="7-8",
            difficulty="L2",
            kps=["english.core_patterns_there_be_can", "english.raz_gl_bridge_reading"],
            tags=["There-be", "池塘生态"],
            args={
                "book_id": "er-g2-01",
                "title": "There Are Frogs in the Pond",
                "title_cn": "池塘里住着小青蛙",
                "theme": "ocean",
                "genre": "nonfiction",
                "grade": "G2",
                "raz_level": "G",
                "lexile": "340L",
                "curriculum_level": "课标预备级·桥梁",
                "vocab_tier": "picture",
                "cover_scene": "ocean_reef",
                "pages": [
                    _page("p1", "ocean_reef", "清澈的小池塘边长满了绿油油的荷叶。", [
                        ("There is a quiet pond behind the meadow.", "草地后面有一座安静的小池塘。", ["pond"]),
                        ("There are big green leaves floating on the water.", "水面上漂浮着大大的绿叶。", ["float"]),
                    ]),
                    _page("p2", "ocean_reef", "两只绿色青蛙蹲在荷叶上呱呱唱歌。", [
                        ("There are two green frogs resting on a lily leaf.", "两只绿青蛙正停在一片荷叶上休息。", ["frog"]),
                    ]),
                    _page("p3", "ocean_reef", "水下还有亮晶晶的小鱼在快乐穿梭。", [
                        ("Under the surface, tiny orange fish swim in circles.", "水面之下，橘色小鱼转着圈儿游泳。", ["swim"]),
                    ]),
                ],
                "vocab": [
                    _v("pond", "/pɒnd/", "n.", "池塘", "a small area of fresh water in nature", "drop:blue", "Ducks swim across the pond."),
                    _v("float", "/fləʊt/", "v.", "漂浮", "to stay on top of water without sinking", "leaf:green", "Green leaves float on the lake."),
                    _v("frog", "/frɒɡ/", "n.", "青蛙", "a small green animal that jumps and lives near water", "circle:green", "A frog leaps from leaf to leaf."),
                    _v("swim", "/swɪm/", "v.", "游泳", "to move smoothly through water", "fish:orange", "Goldfish swim in clear water."),
                ],
                "tasks": [
                    _fill("选对 There be 动词，让水面波纹欢快起舞！", "ocean_reef", "wave_dance",
                          "There ", " two green frogs on the leaf.", "are", ["are", "is", "am"],
                          "注意后面是复数 two green frogs 哦！", "two green frogs 是复数，所以用 There are！"),
                    _match("读一读问题线索，找出水面下正在游动的动物！",
                           "Under the surface, tiny orange fish swim in circles.", "水面下，橘色小鱼转圈游泳。",
                           "m2", [
                               ("m1", "Owls sleeping in trees", "猫头鹰在树上睡觉", "bird:blue"),
                               ("m2", "Orange fish swimming below", "橘色小鱼在水下游泳", "fish:orange"),
                               ("m3", "Rockets flying to Mars", "火箭飞向火星", "rocket:blue"),
                           ], "找到 orange fish 和 swim！", "水下游泳的是橘色小鱼，观察真仔细！"),
                    _speak("跟读 There are 句型，或点选核心词组合！",
                           "There are green frogs and orange fish in the pond.", "池塘里有绿青蛙和橘色小鱼。",
                           ["frogs", "fish", "pond"], [
                               ("f1", "frogs · fish · pond", "青蛙 · 小鱼 · 池塘"),
                               ("f2", "pencil · book · desk", "铅笔 · 书本 · 书桌"),
                               ("f3", "wind · turbine · sun", "风力 · 涡轮 · 太阳"),
                           ], "f1", "读准复数 frogs 和池塘 pond。", "There be 句型与池塘词汇全部掌握！"),
                ],
            },
        ),
        _lesson(
            lid="er-g2-02",
            title_cn="米娅学会骑单车",
            subtitle="二年级 RAZ G 成长故事：运用 can / cannot 表达能力与勇敢尝试。",
            stage_codes=["grade2_up"],
            age_range="7-8",
            difficulty="L2",
            kps=["english.core_patterns_there_be_can", "english.raz_gl_bridge_reading"],
            tags=["can句型", "勇气成长"],
            args={
                "book_id": "er-g2-02",
                "title": "Mia Can Ride a Bike",
                "title_cn": "米娅学会骑单车",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G2",
                "raz_level": "G",
                "lexile": "370L",
                "curriculum_level": "课标预备级·桥梁",
                "vocab_tier": "picture",
                "cover_scene": "park_picnic",
                "pages": [
                    _page("p1", "park_picnic", "米娅戴好安全头盔，第一次练习两轮单车。", [
                        ("Mia puts on her blue helmet before she rides.", "米娅骑车前戴上了她的蓝色头盔。", ["helmet"]),
                    ]),
                    _page("p2", "park_picnic", "一开始车把有点摇晃，但爸爸温柔鼓励她保持平衡。", [
                        ("At first she wobbles, but she tries to keep her balance.", "起初车子晃晃悠悠，但她努力保持平衡。", ["balance"]),
                    ]),
                    _page("p3", "park_picnic", "微风拂过脸庞，米娅开心喊道：我可以自己骑啦！", [
                        ("Now Mia can pedal smoothly down the sunny path!", "现在米娅可以顺畅地沿着阳光小路踩踏板啦！", ["pedal"]),
                    ]),
                ],
                "vocab": [
                    _v("helmet", "/ˈhelmɪt/", "n.", "头盔", "a hard hat that keeps your head safe", "circle:blue", "Always wear a helmet on a bike."),
                    _v("balance", "/ˈbæləns/", "n.", "平衡", "staying steady without falling over", "triangle:green", "Good balance helps you ride well."),
                    _v("pedal", "/ˈpedl/", "v.", "踩踏板", "to push bike pedals with your feet to move forward", "star:yellow", "Pedal forward and look ahead."),
                ],
                "tasks": [
                    _fill("填入表达能力的词，让公园洒满庆祝阳光！", "park_picnic", "sun_glow",
                          "Now Mia ", " pedal smoothly down the path!", "can", ["can", "am", "is"],
                          "表示“能够、会做某事”的情态动词是哪一个？", "can + 动词原形（pedal）表示“能够骑行”！"),
                    _order("按米娅学骑车的过程，排好 3 张成长卡！", [
                        ("c1", "First, Mia wears her blue helmet.", "首先，米娅戴好蓝色头盔。", "circle:blue"),
                        ("c2", "Next, she practices keeping her balance.", "接着，她练习保持平衡。", "triangle:green"),
                        ("c3", "Finally, she can pedal smoothly down the path.", "最后，她能顺畅地向前骑行啦。", "star:yellow"),
                    ], ["c1", "c2", "c3"], "先戴头盔做好安全防护，再练平衡，最后独立骑行！", "安全准备 → 练习平衡 → 成功骑行，顺序完全正确！"),
                    _speak("大声跟读鼓励句，或点选关键词卡片！",
                           "I wear my helmet and I can keep my balance.", "我戴上头盔，我能保持平衡。",
                           ["helmet", "can", "balance"], [
                               ("f1", "helmet · can · balance", "头盔 · 能够 · 平衡"),
                               ("f2", "whale · ocean · reef", "鲸鱼 · 海洋 · 礁石"),
                               ("f3", "fossil · stone · hall", "化石 · 石头 · 展厅"),
                           ], "f1", "读准关键词 helmet、can 和 balance。", "太棒了，你学会了用 can 自信表达本领！"),
                ],
            },
        ),
        _lesson(
            lid="er-g2-03",
            title_cn="黄色巴士逛小镇",
            subtitle="二年级 RAZ H 城市出行故事：用现在进行时描述沿途见闻。",
            stage_codes=["grade2_up", "grade2_down"],
            age_range="7-8",
            difficulty="L2",
            kps=["english.core_patterns_there_be_can", "english.raz_gl_bridge_reading"],
            tags=["现在进行时", "城市出行"],
            args={
                "book_id": "er-g2-03",
                "title": "Bus Ride Through the Town",
                "title_cn": "黄色巴士逛小镇",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G2",
                "raz_level": "H",
                "lexile": "410L",
                "curriculum_level": "课标预备级·桥梁",
                "vocab_tier": "picture",
                "cover_scene": "city_bus",
                "pages": [
                    _page("p1", "city_bus", "黄色巴士准点进站，乘客们有序排队上车。", [
                        ("A bright yellow bus is stopping at the corner.", "一辆明黄色巴士正在街角停靠。", ["corner"]),
                    ]),
                    _page("p2", "city_bus", "巴士驶过热闹的面包房和宽阔的大桥。", [
                        ("The friendly driver is waving as we cross the bridge.", "我们过桥时，友善的司机正在微笑挥手。", ["driver", "bridge"]),
                    ]),
                    _page("p3", "city_bus", "我们到达图书馆站，开启周末阅读之旅。", [
                        ("Children are walking into the quiet town library.", "孩子们正走进安静的小镇图书馆。", ["library"]),
                    ]),
                ],
                "vocab": [
                    _v("corner", "/ˈkɔːnə(r)/", "n.", "街角；角落", "the place where two streets meet", "square:blue", "Wait at the bus stop on the corner."),
                    _v("driver", "/ˈdraɪvə(r)/", "n.", "司机", "a person who drives a bus or car", "bear:brown", "Thank the bus driver politely."),
                    _v("bridge", "/brɪdʒ/", "n.", "桥梁", "a road built over a river or street", "rainbow", "The bus drives across the long bridge."),
                    _v("library", "/ˈlaɪbrəri/", "n.", "图书馆", "a quiet room or building full of books to borrow", "newspaper:white", "We borrow picture books at the library."),
                ],
                "tasks": [
                    _fill("补全现在进行时句子，让黄色巴士开心驶过街道！", "city_bus", "star_burst",
                          "Children are ", " into the quiet town library.", "walking", ["walking", "walked", "walks"],
                          "be 动词 are 后面搭配动词 -ing 形式表示“正在做”！", "are walking 是现在进行时，表示“正在走进”！"),
                    _match("听读线索，找出巴士旅途的终点站！",
                           "Children are walking into the quiet town library.", "孩子们正走进安静的小镇图书馆。",
                           "m3", [
                               ("m1", "A noisy rocket launchpad", "喧闹的火箭发射台", "rocket:blue"),
                               ("m2", "An icy arctic sea", "冰冷的北极海域", "penguin:blue"),
                               ("m3", "A quiet town library", "安静的小镇图书馆", "newspaper:white"),
                           ], "留意结尾单词 town library！", "终点站是小镇图书馆，正好读绘本！"),
                    _speak("跟读现在进行时句子，或点选正确词组！",
                           "The yellow bus is crossing the bridge to the library.", "黄色巴士正穿过大桥驶向图书馆。",
                           ["bus", "bridge", "library"], [
                               ("f1", "bus · bridge · library", "巴士 · 大桥 · 图书馆"),
                               ("f2", "bee · honey · nectar", "蜜蜂 · 蜂蜜 · 花蜜"),
                               ("f3", "seed · rain · flower", "种子 · 雨水 · 花朵"),
                           ], "f1", "读准 bus、bridge 和 library！", "城市出行英文表达顺畅极了！"),
                ],
            },
        ),
        _lesson(
            lid="er-g2-04",
            title_cn="小蜜蜂怎么跳舞指路",
            subtitle="二年级 RAZ H 生物科普：揭秘蜜蜂的 8 字摇摆舞与传粉秘密。",
            stage_codes=["grade2_down"],
            age_range="7-8",
            difficulty="L2",
            kps=["english.phonics_blends_digraphs", "english.raz_gl_bridge_reading"],
            tags=["动物科普", "Wh问答"],
            args={
                "book_id": "er-g2-04",
                "title": "How Honeybees Dance",
                "title_cn": "小蜜蜂怎么跳舞指路",
                "theme": "meadow",
                "genre": "nonfiction",
                "grade": "G2",
                "raz_level": "H",
                "lexile": "450L",
                "curriculum_level": "课标预备级·桥梁",
                "vocab_tier": "picture",
                "cover_scene": "park_picnic",
                "pages": [
                    _page("p1", "park_picnic", "清晨，勤劳的侦察蜂飞出蜂巢寻找盛开的花田。", [
                        ("A busy honeybee flies out of the hive to find fresh flowers.", "一只忙碌的蜜蜂飞出蜂巢去寻找新鲜花朵。", ["hive"]),
                    ]),
                    _page("p2", "park_picnic", "蜜蜂吸取甜花蜜时，金黄的花粉会沾在脚上。", [
                        ("Sweet nectar and yellow pollen stick to its fuzzy legs.", "甜甜的花蜜和黄色花粉沾在它毛茸茸的腿上。", ["nectar", "pollen"]),
                    ]),
                    _page("p3", "park_picnic", "回到蜂巢后，它跳起神奇的 8 字舞给伙伴指方向！", [
                        ("Back home, the bee does a waggle dance to share the map.", "回到家后，蜜蜂跳起摇摆舞分享花田地图。", ["dance"]),
                    ]),
                ],
                "vocab": [
                    _v("hive", "/haɪv/", "n.", "蜂巢", "a home where honeybees live and make honey", "diamond:yellow", "Hundreds of bees live in one hive."),
                    _v("nectar", "/ˈnektə(r)/", "n.", "花蜜", "sweet liquid deep inside flowers", "flower:pink", "Bees collect sweet nectar from blossoms."),
                    _v("pollen", "/ˈpɒlən/", "n.", "花粉", "fine yellow dust in flowers that helps plants make seeds", "sun:yellow", "Pollen helps flowers grow new fruit."),
                    _v("dance", "/dɑːns/", "n.", "舞蹈", "moving your body in a lively pattern", "butterfly:pink", "The bee dance shows where flowers grow."),
                ],
                "tasks": [
                    _fill("选对关键词，让小蜜蜂扇动翅膀跳起指路舞！", "park_picnic", "wing_fly",
                          "The bee does a waggle ", " to share the map.", "dance", ["dance", "sleep", "freeze"],
                          "蜜蜂用什么动作告诉同伴花田在哪？", "waggle dance 是摇摆舞，能精准指示花田方向和距离！"),
                    _match("回答科普问题：蜜蜂毛茸茸的腿上会沾上什么帮助花朵结果？",
                           "Yellow pollen sticks to the honeybee's fuzzy legs.", "黄色花粉沾在蜜蜂毛茸茸的腿上。",
                           "m1", [
                               ("m1", "Yellow pollen from flowers", "花朵上的黄色花粉", "flower:yellow"),
                               ("m2", "Heavy gray stones", "沉重的灰色石头", "mountain:green"),
                               ("m3", "Cold ocean snow", "冰冷的海洋雪花", "cloud:white"),
                           ], "找找句子里的 yellow pollen！", "黄色花粉随蜜蜂传播到别的花朵上，完成传粉！"),
                    _speak("跟读科普小知识，或点选关键词卡片！",
                           "Honeybees collect nectar and dance back at the hive.", "蜜蜂采集花蜜并回到蜂巢跳舞指路。",
                           ["nectar", "dance", "hive"], [
                               ("f1", "nectar · dance · hive", "花蜜 · 跳舞 · 蜂巢"),
                               ("f2", "ruler · crayon · desk", "尺子 · 蜡笔 · 书桌"),
                               ("f3", "train · station · bridge", "火车 · 车站 · 大桥"),
                           ], "f1", "读准三个词：nectar、dance、hive。", "科普读本理解与朗读满分！"),
                ],
            },
        ),
        _lesson(
            lid="er-g2-05",
            title_cn="森林里的夜行猫头鹰",
            subtitle="二年级 RAZ I 辅音连缀科普：在自然故事中解码 fl/tr/br/sh/ch 字母组合。",
            stage_codes=["grade2_up", "grade2_down"],
            age_range="7-8",
            difficulty="L2",
            kps=["english.phonics_blends_digraphs", "english.raz_gl_bridge_reading"],
            tags=["辅音连缀", "夜行动物"],
            args={
                "book_id": "er-g2-05",
                "title": "Night Owls in the Forest",
                "title_cn": "森林里的夜行猫头鹰",
                "theme": "night",
                "genre": "nonfiction",
                "grade": "G2",
                "raz_level": "I",
                "lexile": "480L",
                "curriculum_level": "课标预备级·桥梁",
                "vocab_tier": "picture",
                "cover_scene": "animal_forest",
                "pages": [
                    _page("p1", "animal_forest", "当月亮升起，猫头鹰在粗壮的树枝上醒来。", [
                        ("When the bright moon rises, the owl wakes on a high branch.", "明亮的月亮升起时，猫头鹰在高高的树枝上醒来。", ["branch"]),
                    ]),
                    _page("p2", "animal_forest", "它有一双敏锐的大眼睛和极其柔软的羽毛。", [
                        ("Its sharp eyes see well in the dark, and soft feathers stay silent.", "它敏锐的眼睛在黑夜里看得清，柔软的羽毛飞起来没有声音。", ["sharp", "feather"]),
                    ]),
                    _page("p3", "animal_forest", "清晨来临时，猫头鹰躲回树洞安心睡大觉。", [
                        ("At sunrise, the owl rests safely inside a hollow tree.", "日出时，猫头鹰安全地在中空的树洞里休息。", ["hollow"]),
                    ]),
                ],
                "vocab": [
                    _v("branch", "/brɑːntʃ/", "n.", "树枝", "a woody arm growing out from a tree trunk", "leaf:green", "Two birds sit on a tree branch."),
                    _v("sharp", "/ʃɑːp/", "adj.", "敏锐的；锋利的", "able to see or hear very clearly", "star:yellow", "Eagles and owls have sharp eyes."),
                    _v("feather", "/ˈfeðə(r)/", "n.", "羽毛", "one of the soft light parts covering a bird", "wing:blue", "Owl feathers are super soft."),
                    _v("hollow", "/ˈhɒləʊ/", "adj.", "中空的", "having an empty space inside", "circle:brown", "Squirrels hide nuts in a hollow log."),
                ],
                "tasks": [
                    _fill("选对含 br-/ch 字母组合的词，让猫头鹰在森林展翅！", "animal_forest", "wing_fly",
                          "The owl wakes up on a high tree ", ".", "branch", ["branch", "spoon", "plate"],
                          "表示“树枝”、以 br 开头 ch 结尾的词是哪一个？", "branch 包含辅音连缀 br 和二合字母 ch，意为“树枝”！"),
                    _match("听读科普线索，选出猫头鹰能悄悄飞行的秘密！",
                           "Soft feathers help the owl fly without a sound.", "柔软的羽毛帮猫头鹰悄无声息地飞行。",
                           "m2", [
                               ("m1", "Loud metal bells", "响亮的金属铃铛", "circle:yellow"),
                               ("m2", "Soft silent feathers", "柔软无声的羽毛", "wing:blue"),
                               ("m3", "Heavy brick boots", "沉重的砖头靴子", "box:brown"),
                           ], "抓住关键词 soft feathers！", "柔软羽毛消除了空气摩擦声，让猫头鹰静静滑翔！"),
                    _speak("跟读句子，或点选正确核心词组合！",
                           "The owl has sharp eyes and soft feathers on the branch.", "猫头鹰在树枝上有敏锐的眼睛和柔软的羽毛。",
                           ["sharp", "feathers", "branch"], [
                               ("f1", "sharp · feathers · branch", "敏锐 · 羽毛 · 树枝"),
                               ("f2", "apple · basket · picnic", "苹果 · 篮子 · 野餐"),
                               ("f3", "solar · rover · mars", "太阳能 · 漫游车 · 火星"),
                           ], "f1", "读准 sh/th/br/ch 组合：sharp、feathers、branch。", "辅音连缀与二合字母解码非常扎实！"),
                ],
            },
        ),
    ]

    # ============================ G3 (RAZ J–M, 440L–580L) ============================
    g3_lessons = [
        _lesson(
            lid="er-g3-01",
            title_cn="枫叶山的四季变化",
            subtitle="三年级 RAZ J 课标一级科普：学习四季词汇与一般现在时第三人称单数。",
            stage_codes=["grade3_up", "grade3_down"],
            age_range="8-9",
            difficulty="L3",
            kps=["english.level1_vocab_present_simple", "english.raz_kn_nonfiction_reading"],
            tags=["一般现在时三单", "四季科普"],
            args={
                "book_id": "er-g3-01",
                "title": "Four Seasons on Maple Hill",
                "title_cn": "枫叶山的四季变化",
                "theme": "forest",
                "genre": "nonfiction",
                "grade": "G3",
                "raz_level": "J",
                "lexile": "440L",
                "curriculum_level": "课标一级",
                "vocab_tier": "definition",
                "cover_scene": "mountain_camp",
                "pages": [
                    _page("p1", "park_picnic", "春天和夏天，枫叶山披上嫩绿和翠绿的新装。", [
                        ("In spring, Maple Hill wakes up with fresh blossoms and birds.", "春天，枫叶山伴随着鲜花和鸟鸣苏醒。", ["blossom"]),
                        ("Summer brings long sunny days and warm breezes.", "夏天带来漫长的晴天和温暖的微风。", ["breeze"]),
                    ]),
                    _page("p2", "mountain_camp", "秋天天气变凉，枫叶染成炽热的红金色。", [
                        ("Autumn paints every maple leaf crimson and gold.", "秋天把每一片枫叶染成深红与金色。", ["crimson"]),
                    ]),
                    _page("p3", "mountain_camp", "冬天白雪覆盖山顶，小动物躲进温暖巢穴过冬。", [
                        ("Winter covers the quiet hillside in a soft blanket of snow.", "冬天用柔软的雪毯盖住安静的山坡。", ["blanket"]),
                    ]),
                ],
                "vocab": [
                    _v("blossom", "/ˈblɒsəm/", "n.", "花簇；盛开的花", "a delicate flower that grows on a tree in spring", "flower:pink", "Cherry blossoms open in April."),
                    _v("breeze", "/briːz/", "n.", "微风", "a light and gentle wind", "cloud:white", "A cool breeze blows across the hill."),
                    _v("crimson", "/ˈkrɪmzn/", "adj.", "深红色的", "a deep, rich red color", "leaf:red", "Autumn leaves turn crimson and gold."),
                    _v("blanket", "/ˈblæŋkɪt/", "n.", "毯子；覆盖层", "a thick soft cover that keeps something warm", "mountain:green", "Snow forms a white blanket on the hill."),
                ],
                "tasks": [
                    _fill("选择正确的一般现在时三单动词，点亮山顶四季星空！", "mountain_camp", "star_burst",
                          "Autumn ", " every maple leaf crimson and gold.", "paints", ["paints", "paint", "painting"],
                          "主语 Autumn 是单数第三人称，一般现在时动词要加 s 哦！", "主语 Autumn 为第三人称单数，动词用 paints！"),
                    _order("按四季自然轮回顺序，排列枫叶山的变化卡！", [
                        ("c1", "Spring brings fresh blossoms to the trees.", "春天为树枝带来绽放的新花。", "flower:pink"),
                        ("c2", "Autumn paints the maple leaves crimson.", "秋天把枫叶染成深红色。", "leaf:red"),
                        ("c3", "Winter covers the hillside in white snow.", "冬天用白雪覆盖整座山坡。", "mountain:green"),
                    ], ["c1", "c2", "c3"], "按照 春 → 秋 → 冬 的时间顺序排列。", "春花、秋叶、冬雪，四季时序一目了然！"),
                    _speak("开口描述四季变化，或点选正确核心词卡片！",
                           "Spring brings blossoms, and winter covers the hill in a snow blanket.", "春天带来花朵，冬天用雪毯覆盖山坡。",
                           ["blossoms", "winter", "blanket"], [
                               ("f1", "blossoms · winter · blanket", "花簇 · 冬天 · 雪毯"),
                               ("f2", "rocket · battery · mars", "火箭 · 电池 · 火星"),
                               ("f3", "cookie · oven · plate", "饼干 · 烤箱 · 盘子"),
                           ], "f1", "注意复数 blossoms 与冬日词 winter、blanket。", "三单动词和四季主题词汇运用自如！"),
                ],
            },
        ),
        _lesson(
            lid="er-g3-02",
            title_cn="校园科学社的早晨",
            subtitle="三年级 RAZ K 多音节与 r 控制元音：解码 partner / garden / sparkle / observe。",
            stage_codes=["grade3_up"],
            age_range="8-9",
            difficulty="L3",
            kps=["english.phonics_multisyllable_r_vowel", "english.level1_vocab_present_simple"],
            tags=["r控制元音", "多音节词"],
            args={
                "book_id": "er-g3-02",
                "title": "Our Science Club Morning",
                "title_cn": "校园科学社的早晨",
                "theme": "ocean",
                "genre": "fiction",
                "grade": "G3",
                "raz_level": "K",
                "lexile": "480L",
                "curriculum_level": "课标一级",
                "vocab_tier": "definition",
                "cover_scene": "science_lab",
                "pages": [
                    _page("p1", "science_lab", "周三清晨，科学社的小伙伴来到实验台前。", [
                        ("Every Wednesday morning, Emma meets her lab partner at school.", "每周三早晨，艾玛在学校和她的实验搭档会合。", ["partner"]),
                    ]),
                    _page("p2", "science_lab", "他们把放大镜对准花园采来的叶片，认真观察叶脉。", [
                        ("They observe tiny green veins on a leaf from the garden.", "他们仔细观察从花园采来的叶片上的细小叶脉。", ["observe", "garden"]),
                    ]),
                    _page("p3", "science_lab", "电路连通那一刻，小灯泡闪耀出明亮的光芒！", [
                        ("When the circuit closes, the small bulb starts to sparkle.", "当电路闭合时，小灯泡开始闪烁光芒。", ["sparkle"]),
                    ]),
                ],
                "vocab": [
                    _v("partner", "/ˈpɑːtnə(r)/", "n.", "搭档；伙伴", "a classmate who works together with you on a task", "bear:brown", "My partner helps record our test results."),
                    _v("observe", "/əbˈzɜːv/", "v.", "观察", "to watch something carefully in order to learn about it", "diamond:purple", "Scientists observe how plants grow."),
                    _v("garden", "/ˈɡɑːdn/", "n.", "花园", "a piece of land where flowers and plants are grown", "flower:pink", "Our school garden has tall sunflowers."),
                    _v("sparkle", "/ˈspɑːkl/", "v.", "闪烁；发光", "to shine brightly with quick flashes of light", "star:yellow", "Dewdrops sparkle in the morning sun."),
                ],
                "tasks": [
                    _fill("补全 r 控制元音动词，点亮实验室的小灯泡！", "science_lab", "lightbulb_on",
                          "When the circuit closes, the small bulb starts to ", ".", "sparkle", ["sparkle", "snore", "freeze"],
                          "含有 ar 组合、意为“闪烁发光”的多音节词是哪一个？", "sparkle（spar-kle）含 r 控制元音 ar，表示闪烁发光！"),
                    _match("听读句子，选出科学社里艾玛和搭档做的事！",
                           "They observe tiny green veins on a leaf from the garden.", "他们观察花园叶片上的细小叶脉。",
                           "m1", [
                               ("m1", "Observing a leaf from the garden", "观察花园采来的叶片", "leaf:green"),
                               ("m2", "Swimming with sea turtles", "和海龟一起游泳", "fish:orange"),
                               ("m3", "Camping under mountain snow", "在雪山下露营", "mountain:green"),
                           ], "找找关键词 observe、leaf 和 garden！", "他们用放大镜仔细观察花园叶片。"),
                    _speak("跟读含多音节 r 控制元音的句子，或点选关键词！",
                           "My partner and I observe leaves from the school garden.", "我和搭档观察来自校园花园的树叶。",
                           ["partner", "observe", "garden"], [
                               ("f1", "partner · observe · garden", "搭档 · 观察 · 花园"),
                               ("f2", "fossil · museum · bone", "化石 · 博物馆 · 骨骼"),
                               ("f3", "helmet · pedal · bike", "头盔 · 踏板 · 单车"),
                           ], "f1", "拆音节读准：part-ner / ob-serve / gar-den。", "多音节切分与 r 控制元音发音真准确！"),
                ],
            },
        ),
        _lesson(
            lid="er-g3-03",
            title_cn="一滴水的奇幻旅行",
            subtitle="三年级 RAZ L 科普非虚构：用英文读懂蒸发、凝结与降水的水循环。",
            stage_codes=["grade3_down"],
            age_range="8-9",
            difficulty="L3",
            kps=["english.raz_kn_nonfiction_reading", "english.level1_vocab_present_simple"],
            tags=["水循环", "科普非虚构"],
            args={
                "book_id": "er-g3-03",
                "title": "Journey of a Water Drop",
                "title_cn": "一滴水的奇幻旅行",
                "theme": "ocean",
                "genre": "nonfiction",
                "grade": "G3",
                "raz_level": "L",
                "lexile": "520L",
                "curriculum_level": "课标一级",
                "vocab_tier": "definition",
                "cover_scene": "rainy_garden",
                "pages": [
                    _page("p1", "ocean_reef", "阳光照暖海面，小水滴化作看不见的水汽飘向天空。", [
                        ("Warm sunshine heats the ocean, so water turns into light vapor.", "温暖阳光加热海洋，水变成了轻盈的水蒸气。", ["vapor"]),
                    ]),
                    _page("p2", "rainy_garden", "在高空遇冷后，无数小水滴聚拢成厚厚的云朵。", [
                        ("High in the cool sky, vapor cools and gathers into heavy clouds.", "在清凉的高空，水蒸气冷却并聚集成厚重的云。", ["gather"]),
                    ]),
                    _page("p3", "rainy_garden", "云朵变重降下雨水，小水滴顺着小河再次回到大海。", [
                        ("Raindrops fall to the mountains and travel back to the sea.", "雨滴落到山间，顺流踏上返回大海的旅程。", ["travel"]),
                    ]),
                ],
                "vocab": [
                    _v("vapor", "/ˈveɪpə(r)/", "n.", "水蒸气", "water in the form of an invisible gas in the air", "cloud:white", "Steam above hot tea is water vapor."),
                    _v("gather", "/ˈɡæðə(r)/", "v.", "聚集；汇集", "to come together in one group", "drop:blue", "Dark clouds gather before a shower."),
                    _v("travel", "/ˈtrævl/", "v.", "旅行；行进", "to move from one place to another", "rocket:blue", "Rivers travel all the way to the ocean."),
                ],
                "tasks": [
                    _fill("填入水循环核心名词，激活天空中的水汽凝结！", "rainy_garden", "rain_drop",
                          "Warm sunshine heats the ocean and water turns into ", ".", "vapor", ["vapor", "paper", "butter"],
                          "水受热蒸发变成的无形气体叫什么？", "vapor 意为“水蒸气”，是水循环蒸发环节的关键形态！"),
                    _order("把一滴水完成水循环的 3 个阶段排成正确顺序！", [
                        ("c1", "Sunlight turns ocean water into vapor.", "阳光把海水变成水蒸气。", "sun:yellow"),
                        ("c2", "Cool air makes vapor gather into clouds.", "冷空气让水蒸气聚集成云朵。", "cloud:white"),
                        ("c3", "Rain falls and travels back to the sea.", "雨水落下并流回大海。", "drop:blue"),
                    ], ["c1", "c2", "c3"], "记住水循环顺序：蒸发成气 → 凝结成云 → 降水回海！", "蒸发 → 凝结 → 降水，完美掌握水循环科普！"),
                    _speak("开口讲解水循环，或点选正确核心词卡片！",
                           "Ocean water turns into vapor, gathers into clouds, and travels back as rain.", "海水变成水蒸气、聚集成云，再化雨回到大海。",
                           ["vapor", "clouds", "rain"], [
                               ("f1", "vapor · clouds · rain", "水蒸气 · 云朵 · 雨水"),
                               ("f2", "pencil · chalk · eraser", "铅笔 · 粉笔 · 橡皮"),
                               ("f3", "bread · cheese · soup", "面包 · 奶酪 · 汤"),
                           ], "f1", "读准核心科学词：vapor、clouds、rain。", "用英文解释自然现象太酷啦！"),
                ],
            },
        ),
        _lesson(
            lid="er-g3-04",
            title_cn="忙碌的海龟航海家",
            subtitle="三年级 RAZ L 海洋生物科普：探索海龟如何用地球磁场跨越海洋。",
            stage_codes=["grade3_down"],
            age_range="8-9",
            difficulty="L3",
            kps=["english.raz_kn_nonfiction_reading", "english.phonics_multisyllable_r_vowel"],
            tags=["海洋生物", "科普阅读"],
            args={
                "book_id": "er-g3-04",
                "title": "A Busy Sea Turtle",
                "title_cn": "忙碌的海龟航海家",
                "theme": "ocean",
                "genre": "nonfiction",
                "grade": "G3",
                "raz_level": "L",
                "lexile": "550L",
                "curriculum_level": "课标一级",
                "vocab_tier": "definition",
                "cover_scene": "ocean_reef",
                "pages": [
                    _page("p1", "ocean_reef", "绿海龟用有力的鳍脚在清澈的海水里优雅滑行。", [
                        ("A green sea turtle glides across the ocean with strong flippers.", "一只绿海龟用有力的鳍脚滑过海洋。", ["turtle", "flipper"]),
                    ]),
                    _page("p2", "ocean_reef", "它定期游出水面换气，再潜回珊瑚礁觅食海草。", [
                        ("Every few minutes, it rises to breathe fresh air near the surface.", "每隔几分钟，它就浮上水面呼吸新鲜空气。", ["surface"]),
                    ]),
                    _page("p3", "ocean_reef", "长大后，海龟能凭天生导航感找回自己出生的沙滩。", [
                        ("Years later, the turtle navigates back to the exact beach of its birth.", "多年以后，海龟导航回到它出生的那片海滩。", ["navigate"]),
                    ]),
                ],
                "vocab": [
                    _v("turtle", "/ˈtɜːtl/", "n.", "海龟；乌龟", "a reptile with a hard shell that swims in the sea", "circle:green", "Sea turtles can live for many decades."),
                    _v("flipper", "/ˈflɪpə(r)/", "n.", "鳍状肢", "a wide flat limb that helps sea animals swim", "wing:blue", "Strong flippers push the turtle forward."),
                    _v("surface", "/ˈsɜːfɪs/", "n.", "水面；表面", "the top layer of water or land", "drop:blue", "Bubbles rise to the water surface."),
                    _v("navigate", "/ˈnævɪɡeɪt/", "v.", "导航；辨明方向", "to find the right way across a long distance", "star:yellow", "Migrating birds navigate by the stars."),
                ],
                "tasks": [
                    _fill("填入海洋动词，让海龟在湛蓝海浪中轻盈游动！", "ocean_reef", "wave_dance",
                          "Years later, the turtle can ", " back to its birth beach.", "navigate", ["navigate", "whisper", "boil"],
                          "表示“长途导航辨明方向”的动词是哪一个？", "navigate 意为“导航、辨别航向”，精准描绘海龟归巢本领！"),
                    _match("细节定位：海龟为什么每隔几分钟就要游到水面？",
                           "Every few minutes, it rises to breathe fresh air near the surface.", "每隔几分钟它游到水面呼吸新鲜空气。",
                           "m2", [
                               ("m1", "To build a wooden nest", "为了搭建木头鸟巢", "box:brown"),
                               ("m2", "To breathe fresh air", "为了呼吸新鲜空气", "cloud:white"),
                               ("m3", "To collect maple leaves", "为了收集枫树叶", "leaf:red"),
                           ], "回到第 2 页找 breathe fresh air！", "海龟用肺呼吸，所以必须定时浮出水面换气！"),
                    _speak("开口介绍海龟本领，或点选正确核心词组合！",
                           "The sea turtle swims with strong flippers and navigates to its beach.", "海龟用强壮的鳍脚游泳并导航回到海滩。",
                           ["turtle", "flippers", "navigates"], [
                               ("f1", "turtle · flippers · navigates", "海龟 · 鳍脚 · 导航"),
                               ("f2", "baker · flour · candle", "烘焙师 · 面粉 · 蜡烛"),
                               ("f3", "bus · corner · ticket", "巴士 · 街角 · 车票"),
                           ], "f1", "读准 r 控制元音 turtle / flippers 与多音节 navigates。", "海洋科普英文朗读得太棒啦！"),
                ],
            },
        ),
        _lesson(
            lid="er-g3-05",
            title_cn="神奇的折纸小桥",
            subtitle="三年级 RAZ M 工程探索故事：用折叠纸条做承重实验，体会结构力学。",
            stage_codes=["grade3_up", "grade3_down"],
            age_range="8-9",
            difficulty="L3",
            kps=["english.raz_kn_nonfiction_reading", "english.phonics_multisyllable_r_vowel"],
            tags=["科学实验", "工程思维"],
            args={
                "book_id": "er-g3-05",
                "title": "The Clever Paper Bridge",
                "title_cn": "神奇的折纸小桥",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G3",
                "raz_level": "M",
                "lexile": "580L",
                "curriculum_level": "课标一级",
                "vocab_tier": "definition",
                "cover_scene": "bridge_city",
                "pages": [
                    _page("p1", "science_lab", "平铺的一张纸放上一枚硬币就弯下去了。", [
                        ("A flat sheet of paper bends as soon as Ben adds one coin.", "本刚放上一枚硬币，平铺的纸张就弯了。", ["bend"]),
                    ]),
                    _page("p2", "science_lab", "本把纸折成波浪般的三角形手风琴结构。", [
                        ("Ben folds the paper into neat triangle ridges like an accordion.", "本把纸折成整齐的三角形波浪折痕，像手风琴一样。", ["fold", "ridge"]),
                    ]),
                    _page("p3", "bridge_city", "折好的纸桥稳稳托住了十枚硬币，全班欢呼起来！", [
                        ("The folded bridge supports ten coins without collapsing!", "折叠后的纸桥稳稳托住十枚硬币，没有塌陷！", ["support"]),
                    ]),
                ],
                "vocab": [
                    _v("bend", "/bend/", "v.", "弯曲", "to curve or change from straight to bent", "rainbow", "Thin paper bends easily under weight."),
                    _v("fold", "/fəʊld/", "v.", "折叠", "to bend paper neatly over onto itself", "square:blue", "Fold the paper into even strips."),
                    _v("ridge", "/rɪdʒ/", "n.", "折脊；隆起线", "a raised narrow line formed by folding", "triangle:green", "Triangular ridges add strength to paper."),
                    _v("support", "/səˈpɔːt/", "v.", "支撑；承重", "to hold up weight without breaking", "box:brown", "Strong arches support heavy bridges."),
                ],
                "tasks": [
                    _fill("选对工程动词，让桥梁模型亮起承重成功特效！", "bridge_city", "wave_dance",
                          "The folded bridge ", " ten coins without collapsing!", "supports", ["supports", "melts", "sleeps"],
                          "表示“稳稳托住、支撑重量”且与单数主语搭配的动词是？", "supports 意为“支撑”，三角形折痕分散了重量！"),
                    _order("把本做纸桥实验的 3 个步骤按顺序排好！", [
                        ("c1", "First, a flat paper sheet bends under one coin.", "起初，平纸放一枚硬币就弯了。", "newspaper:white"),
                        ("c2", "Next, Ben folds the paper into triangle ridges.", "接着，本把纸折成三角形折脊。", "triangle:green"),
                        ("c3", "Finally, the folded bridge supports ten coins.", "最后，折叠纸桥托住了十枚硬币。", "star:yellow"),
                    ], ["c1", "c2", "c3"], "按照 发现问题 → 改进折叠 → 实验成功 的科学步骤排序。", "提出假设、改变结构、验证承重，科学思维满满！"),
                    _speak("复述实验结论，或点选正确核心词卡片！",
                           "When we fold paper into ridges, the bridge supports ten coins.", "把纸折出折脊后，纸桥能支撑十枚硬币。",
                           ["fold", "ridges", "supports"], [
                               ("f1", "fold · ridges · supports", "折叠 · 折脊 · 支撑"),
                               ("f2", "cloud · puddle · duck", "云朵 · 水洼 · 鸭子"),
                               ("f3", "nectar · hive · wing", "花蜜 · 蜂巢 · 翅膀"),
                           ], "f1", "读准关键词 fold、ridges 和 supports。", "不仅读懂了英语，还学到了桥梁力学原理！"),
                ],
            },
        ),
    ]

    # ============================ G4 (RAZ N–Q, 580L–740L) ============================
    g4_lessons = [
        _lesson(
            lid="er-g4-01",
            title_cn="昨天在恐龙化石馆",
            subtitle="四年级 RAZ N 课标一级达标：在博物馆故事中掌握一般过去时规则与不规则动词。",
            stage_codes=["grade4_up"],
            age_range="9-10",
            difficulty="L3",
            kps=["english.level1_mastery_past_comp", "english.raz_nq_inference_reading"],
            tags=["一般过去时", "化石博物馆"],
            args={
                "book_id": "er-g4-01",
                "title": "Yesterday at the Fossil Hall",
                "title_cn": "昨天在恐龙化石馆",
                "theme": "meadow",
                "genre": "fiction",
                "grade": "G4",
                "raz_level": "N",
                "lexile": "580L",
                "curriculum_level": "课标一级·达标",
                "vocab_tier": "definition",
                "cover_scene": "ancient_fossil",
                "pages": [
                    _page("p1", "ancient_fossil", "昨天我们全班乘坐校车参观了自然历史博物馆。", [
                        ("Yesterday our class visited the natural history museum.", "昨天我们班参观了自然历史博物馆。", ["museum"]),
                    ]),
                    _page("p2", "ancient_fossil", "展厅中央矗立着一副巨大的恐龙骨架化石。", [
                        ("We saw a giant dinosaur skeleton preserved inside gray rock.", "我们看到一副保存在灰岩里的巨大恐龙骨架。", ["skeleton", "preserve"]),
                    ]),
                    _page("p3", "ancient_fossil", "讲解员告诉我们，科学家靠牙齿化石推断恐龙吃什么。", [
                        ("Our guide explained how flat teeth proved the dinosaur ate plants.", "讲解员解释说，扁平的牙齿证明这只恐龙吃植物。", ["prove"]),
                    ]),
                ],
                "vocab": [
                    _v("museum", "/mjuːˈziːəm/", "n.", "博物馆", "a building where historical or scientific treasures are displayed", "box:brown", "The museum opens at nine o'clock."),
                    _v("skeleton", "/ˈskelɪtn/", "n.", "骨架；骨骼", "the framework of bones supporting an animal's body", "bone:cream", "The dinosaur skeleton was taller than a bus."),
                    _v("preserve", "/prɪˈzɜːv/", "v.", "保存；完好保留", "to keep something safe from decay over a long time", "diamond:purple", "Rock layers preserve ancient footprints."),
                    _v("prove", "/pruːv/", "v.", "证明；证实", "to show that something is true with clear evidence", "star:yellow", "Fossil clues prove dinosaurs lived long ago."),
                ],
                "tasks": [
                    _fill("选择正确的一般过去时动词，点亮岩石中的远古化石！", "ancient_fossil", "star_burst",
                          "Yesterday we ", " a giant dinosaur skeleton.", "saw", ["saw", "see", "seeing"],
                          "时间词是 Yesterday（昨天），see 的不规则过去式是什么？", "Yesterday 提示用一般过去时，see 的过去式是 saw！"),
                    _match("推理题：科学家怎么推断展厅里那只恐龙是食草动物？",
                           "Our guide explained how flat teeth proved the dinosaur ate plants.", "讲解员说扁平牙齿证明恐龙吃植物。",
                           "m1", [
                               ("m1", "From its wide flat teeth", "从它宽平的牙齿推断", "bone:cream"),
                               ("m2", "From its purple feathers", "从它紫色的羽毛推断", "wing:blue"),
                               ("m3", "From a wooden boat", "从一只木头小船推断", "fish:orange"),
                           ], "根据第 3 页证据：flat teeth 证明它吃植物。", "通过牙齿形状反推食性，这正是高阶阅读推理能力！"),
                    _speak("用一般过去时复述参观收获，或点选关键词卡片！",
                           "Yesterday we visited the museum and saw a preserved dinosaur skeleton.", "昨天我们参观博物馆并看到了保存完好的恐龙骨架。",
                           ["visited", "museum", "skeleton"], [
                               ("f1", "visited · museum · skeleton", "参观过 · 博物馆 · 骨架"),
                               ("f2", "vapor · clouds · river", "水蒸气 · 云朵 · 河流"),
                               ("f3", "bake · cake · candle", "烘焙 · 蛋糕 · 蜡烛"),
                           ], "f1", "读准过去式 visited 与核心词 museum、skeleton。", "一般过去时和科学推理双双过关！"),
                ],
            },
        ),
        _lesson(
            lid="er-g4-02",
            title_cn="比风更快的动物冠军",
            subtitle="四年级 RAZ O 动物比较级科普：用 faster / stronger / heavier 对比自然奇迹。",
            stage_codes=["grade4_up"],
            age_range="9-10",
            difficulty="L3",
            kps=["english.level1_mastery_past_comp", "english.raz_nq_inference_reading"],
            tags=["形容词比较级", "动物科普"],
            args={
                "book_id": "er-g4-02",
                "title": "Faster Than the Wind",
                "title_cn": "比风更快的动物冠军",
                "theme": "meadow",
                "genre": "nonfiction",
                "grade": "G4",
                "raz_level": "O",
                "lexile": "630L",
                "curriculum_level": "课标一级·达标",
                "vocab_tier": "definition",
                "cover_scene": "animal_forest",
                "pages": [
                    _page("p1", "park_picnic", "猎豹是陆地短跑健将，奔跑速度远超普通小汽车。", [
                        ("A cheetah runs much faster than a galloping horse on the grassland.", "草原上，猎豹跑得比疾驰的骏马快得多。", ["cheetah"]),
                    ]),
                    _page("p2", "animal_forest", "但在高空俯冲时，游隼的速度甚至比猎豹更惊人！", [
                        ("High in the sky, a diving falcon is even swifter than a cheetah.", "在高空俯冲时，游隼甚至比猎豹更迅捷。", ["falcon", "swift"]),
                    ]),
                    _page("p3", "ocean_reef", "在广阔的海洋里，流线型身躯让箭鱼破浪前行。", [
                        ("Its streamlined body helps the sailfish cut through heavy ocean currents.", "流线型身躯帮助旗鱼破开强劲的海流。", ["streamlined"]),
                    ]),
                ],
                "vocab": [
                    _v("cheetah", "/ˈtʃiːtə/", "n.", "猎豹", "a spotted wild cat known as the fastest land runner", "cat:orange", "A cheetah accelerates in just three seconds."),
                    _v("falcon", "/ˈfɔːlkən/", "n.", "隼；猎鹰", "a fast-flying bird of prey with long pointed wings", "eagle:brown", "The peregrine falcon dives at amazing speed."),
                    _v("swift", "/swɪft/", "adj.", "迅捷的；飞快的", "moving very quickly and smoothly", "wing:blue", "Swallows are swift flyers."),
                    _v("streamlined", "/ˈstriːmlaɪnd/", "adj.", "流线型的", "shaped smoothly to move easily through air or water", "fish:orange", "High-speed trains have streamlined noses."),
                ],
                "tasks": [
                    _fill("填入正确的形容词比较级，让游隼在空中展翅俯冲！", "animal_forest", "wing_fly",
                          "A diving falcon is even ", " than a cheetah.", "swifter", ["swifter", "swift", "swiftest"],
                          "句子里有 than（比……），形容词要变成比较级 -er！", "even swifter than 表示“甚至比……更迅捷”！"),
                    _match("主旨归纳：为什么猎豹、游隼和旗鱼都能成为各自领域的速度冠军？",
                           "A streamlined body helps fast animals cut through air or water.", "流线型身躯帮助动物减少空气或水流阻力。",
                           "m3", [
                               ("m1", "They all sleep all winter", "它们冬天全都在冬眠", "moon:yellow"),
                               ("m2", "They carry heavy stone shells", "它们背着厚重石壳", "mountain:green"),
                               ("m3", "Their bodies fit their habitats", "身体结构高度适应各自栖息环境", "eagle:brown"),
                           ], "把三页合起来看主旨：陆地、天空、海洋各有适应结构！", "抓主旨超准确：不同速度冠军都有适配环境的身体结构！"),
                    _speak("开口对比动物速度，或点选核心词卡片！",
                           "A diving falcon is swifter than a cheetah, and a sailfish has a streamlined body.", "俯冲的游隼比猎豹更快，旗鱼有流线型身体。",
                           ["falcon", "cheetah", "streamlined"], [
                               ("f1", "falcon · cheetah · streamlined", "游隼 · 猎豹 · 流线型"),
                               ("f2", "library · corner · driver", "图书馆 · 街角 · 司机"),
                               ("f3", "seed · soil · raindrop", "种子 · 泥土 · 雨滴"),
                           ], "f1", "读准比较级 swifter than 和流线型 streamlined。", "比较级与科普主旨归纳全都掌握！"),
                ],
            },
        ),
        _lesson(
            lid="er-g4-03",
            title_cn="树叶为什么变金黄",
            subtitle="四年级 RAZ P 因果推断科普：揭开叶绿素褪去后红黄色素现身的奥秘。",
            stage_codes=["grade4_down"],
            age_range="9-10",
            difficulty="L3",
            kps=["english.raz_nq_inference_reading", "english.level1_mastery_past_comp"],
            tags=["因果推断", "植物科普"],
            args={
                "book_id": "er-g4-03",
                "title": "Why Leaves Turn Gold",
                "title_cn": "树叶为什么变金黄",
                "theme": "forest",
                "genre": "nonfiction",
                "grade": "G4",
                "raz_level": "P",
                "lexile": "680L",
                "curriculum_level": "课标一级·达标",
                "vocab_tier": "definition",
                "cover_scene": "rainy_garden",
                "pages": [
                    _page("p1", "rainy_garden", "春夏日照充足，树叶里的绿色色素忙着把阳光变成养分。", [
                        ("In summer, green pigment inside leaves uses sunlight to make plant food.", "夏天，树叶里的绿色色素利用阳光制造植物养分。", ["pigment"]),
                    ]),
                    _page("p2", "mountain_camp", "秋天白天变短、气温降低，大树放慢制造养分并准备休眠。", [
                        ("As autumn days grow shorter, trees stop making green pigment to save energy.", "随着秋天白昼变短，大树停止制造绿色色素来节省能量。", ["energy"]),
                    ]),
                    _page("p3", "mountain_camp", "绿衣褪去，藏在下面的黄色和橙色色素终于露出来！", [
                        ("Because the green fades away, hidden yellow and orange colors appear.", "因为绿色逐渐褪去，原本隐藏的黄色和橙色显现出来。", ["fade", "hidden"]),
                    ]),
                ],
                "vocab": [
                    _v("pigment", "/ˈpɪɡmənt/", "n.", "色素", "a natural substance that gives color to plants or animals", "leaf:green", "Green pigment is called chlorophyll."),
                    _v("energy", "/ˈenədʒi/", "n.", "能量", "the power needed to grow, move, or work", "sun:yellow", "Sunlight gives plants energy to grow."),
                    _v("fade", "/feɪd/", "v.", "褪色；逐渐消失", "to slowly lose brightness or color", "flower:yellow", "Old paint may fade in strong sunlight."),
                    _v("hidden", "/ˈhɪdn/", "adj.", "隐藏的", "kept out of sight underneath something else", "diamond:purple", "Yellow colors were hidden under green all summer."),
                ],
                "tasks": [
                    _fill("补全因果句，触发花园植物色素显色动效！", "rainy_garden", "sprout_grow",
                          "Because the green ", " away, hidden gold colors appear.", "fades", ["fades", "jumps", "bakes"],
                          "表示“绿色逐渐褪去”的三单动词是哪一个？", "fade away 表示“逐渐褪去”，绿色褪去后黄橙色素才显露！"),
                    _order("把秋天树叶变金黄的因果链条排成正确顺序！", [
                        ("c1", "Autumn days become shorter and cooler.", "秋天的白昼变得更短、更凉爽。", "cloud:white"),
                        ("c2", "Trees stop making green pigment to save energy.", "大树停止制造绿色色素以节省能量。", "leaf:green"),
                        ("c3", "Green fades, so hidden yellow colors appear.", "绿色褪去，隐藏的金黄色显现出来。", "sun:yellow"),
                    ], ["c1", "c2", "c3"], "理清因果链：日照变短 → 停产叶绿素 → 藏着的黄色露出来！", "因果推断环环相扣，科学逻辑太清晰了！"),
                    _speak("开口解释树叶变色原因，或点选核心词卡片！",
                           "When green pigment fades to save energy, hidden yellow colors appear.", "当绿色色素为节能而褪去，隐藏的黄色便显现出来。",
                           ["pigment", "fades", "hidden"], [
                               ("f1", "pigment · fades · hidden", "色素 · 褪去 · 隐藏"),
                               ("f2", "planet · rover · battery", "行星 · 漫游车 · 电池"),
                               ("f3", "bridge · tower · steel", "大桥 · 桥塔 · 钢材"),
                           ], "f1", "读准因果关键词 pigment、fades、hidden。", "你能用英语讲清楚植物因果规律啦！"),
                ],
            },
        ),
        _lesson(
            lid="er-g4-04",
            title_cn="山间露营周末日记",
            subtitle="四年级 RAZ P 段落仿写启蒙：用时间顺序写清晰生动的 5 句周末小段落。",
            stage_codes=["grade4_down"],
            age_range="9-10",
            difficulty="L3",
            kps=["english.short_paragraph_writing_g4", "english.level1_mastery_past_comp"],
            tags=["段落仿写", "周末日记"],
            args={
                "book_id": "er-g4-04",
                "title": "Our Weekend Campfire Journal",
                "title_cn": "山间露营周末日记",
                "theme": "night",
                "genre": "fiction",
                "grade": "G4",
                "raz_level": "P",
                "lexile": "710L",
                "curriculum_level": "课标一级·达标",
                "vocab_tier": "definition",
                "cover_scene": "mountain_camp",
                "pages": [
                    _page("p1", "mountain_camp", "开头句先点明时间、地点和心情：周六我们去山谷露营。", [
                        ("Last Saturday, my family camped beside a clear mountain stream.", "上周六，我们一家在清澈的山溪旁露营。", ["stream"]),
                    ]),
                    _page("p2", "mountain_camp", "中间句写具体事件：搭好帐篷、沿着松林小径徒步。", [
                        ("First we pitched our orange tent, and then we hiked along a pine trail.", "我们先搭好橘色帐篷，然后沿着松林小径徒步。", ["pitch", "trail"]),
                    ]),
                    _page("p3", "mountain_camp", "结尾句总结感受：围着篝火数星星，真是最棒的周末！", [
                        ("At night we roasted sweet corn by the campfire and counted bright stars.", "夜晚我们在篝火旁烤甜玉米，数着明亮的星星。", ["campfire"]),
                    ]),
                ],
                "vocab": [
                    _v("stream", "/striːm/", "n.", "小溪", "a small narrow river flowing gently over stones", "drop:blue", "Cool water flowed down the mountain stream."),
                    _v("pitch", "/pɪtʃ/", "v.", "搭建（帐篷）", "to set up a tent firmly on the ground", "triangle:orange", "Dad helped us pitch the tent before sunset."),
                    _v("trail", "/treɪl/", "n.", "山间小径", "a rough path through woods or mountains", "mountain:green", "Follow the wooden signs along the trail."),
                    _v("campfire", "/ˈkæmpfaɪə(r)/", "n.", "篝火", "an outdoor fire made at a campsite for warmth and stories", "star:yellow", "We sang songs around the warm campfire."),
                ],
                "tasks": [
                    _fill("补全露营日记句，点亮山间营地的篝火与繁星！", "mountain_camp", "star_burst",
                          "First we ", " our orange tent beside the stream.", "pitched", ["pitched", "swam", "melted"],
                          "搭帐篷用动词 pitch，上周六发生的事要加 -ed！", "pitched a tent 是“搭帐篷”的地道搭配，且为过去式！"),
                    _order("按英文记叙小段落的“开头 → 经过 → 结尾”排好 3 句日记！", [
                        ("c1", "Last Saturday, my family camped by a mountain stream.", "开头：上周六我们一家在山溪旁露营。", "mountain:green"),
                        ("c2", "First we pitched our tent and hiked along a pine trail.", "经过：先搭帐篷，再去松林小径徒步。", "leaf:green"),
                        ("c3", "At night we sat by the campfire under bright stars.", "结尾：夜晚围坐篝火仰望星空。", "star:yellow"),
                    ], ["c1", "c2", "c3"], "记叙段落结构：总起时间地点 → 具体活动 → 夜晚结尾！", "你已经掌握了 5 句英文主题段落的黄金结构！"),
                    _speak("口头仿述一段周末日记，或点选正确核心词卡片！",
                           "Last weekend we pitched a tent, hiked a trail, and enjoyed the campfire.", "上周末我们搭了帐篷、走了山径，还享受了篝火。",
                           ["pitched", "trail", "campfire"], [
                               ("f1", "pitched · trail · campfire", "搭建 · 小径 · 篝火"),
                               ("f2", "coral · crab · shelter", "珊瑚 · 螃蟹 · 庇护所"),
                               ("f3", "pencil · desk · ruler", "铅笔 · 书桌 · 尺子"),
                           ], "f1", "流畅说出三个周末词：pitched、trail、campfire。", "小段落组织和口语表达双双达标！"),
                ],
            },
        ),
        _lesson(
            lid="er-g4-05",
            title_cn="珊瑚礁城市里的互助邻居",
            subtitle="四年级 RAZ Q 上下文猜词科普：在海洋共生故事里学会根据语境猜测生词。",
            stage_codes=["grade4_down"],
            age_range="9-10",
            difficulty="L3",
            kps=["english.raz_nq_inference_reading", "english.short_paragraph_writing_g4"],
            tags=["上下文猜词", "生态共生"],
            args={
                "book_id": "er-g4-05",
                "title": "Coral Reef City Helpers",
                "title_cn": "珊瑚礁城市里的互助邻居",
                "theme": "ocean",
                "genre": "nonfiction",
                "grade": "G4",
                "raz_level": "Q",
                "lexile": "740L",
                "curriculum_level": "课标一级·达标",
                "vocab_tier": "definition",
                "cover_scene": "ocean_reef",
                "pages": [
                    _page("p1", "ocean_reef", "五彩斑斓的珊瑚礁像一座繁忙的水下小城。", [
                        ("A warm coral reef works like a crowded underwater neighborhood.", "温暖的珊瑚礁就像一座热闹的水下社区。", ["coral"]),
                    ]),
                    _page("p2", "ocean_reef", "小丑鱼躲在带刺的海葵里避险，也顺手帮海葵清理残渣。", [
                        ("Clownfish hide inside sea anemones for safe shelter from bigger fish.", "小丑鱼躲在海葵里面，获得躲避大鱼的安全庇护。", ["shelter"]),
                    ]),
                    _page("p3", "ocean_reef", "清洁虾替大鱼刷牙除虫，双方互相帮助实现共赢！", [
                        ("Cleaner shrimp remove tiny pests, so both animals benefit as partners.", "清洁虾帮忙清理微小寄生虫，双方作为伙伴共同受益。", ["benefit"]),
                    ]),
                ],
                "vocab": [
                    _v("coral", "/ˈkɒrəl/", "n.", "珊瑚", "hard colorful structures built by tiny sea animals", "flower:pink", "Many bright fish live around coral reefs."),
                    _v("shelter", "/ˈʃeltə(r)/", "n.", "庇护所；遮蔽处", "a safe place that protects an animal from danger", "box:brown", "Caves offer shelter during heavy storms."),
                    _v("benefit", "/ˈbenɪfɪt/", "v.", "受益；得到好处", "to receive help or an advantage from something", "heart:pink", "Both bees and flowers benefit from pollination."),
                ],
                "tasks": [
                    _fill("填入生态共赢关键词，让珊瑚礁海浪闪耀律动！", "ocean_reef", "wave_dance",
                          "Cleaner shrimp help big fish, so both animals ", ".", "benefit", ["benefit", "vanish", "freeze"],
                          "表示“双方都获得好处、受益”的动词是哪一个？", "benefit 意为“受益”，体现了自然界奇妙的互利共生！"),
                    _match("上下文猜词：根据“hide inside ... from bigger fish”，shelter 最接近什么意思？",
                           "Clownfish hide inside sea anemones for safe shelter from bigger fish.", "小丑鱼躲在海葵里躲避大鱼获得安全庇护。",
                           "m2", [
                               ("m1", "A loud musical instrument", "一种响亮的乐器", "star:yellow"),
                               ("m2", "A safe hiding and protecting place", "安全躲藏与受保护的地方", "fish:orange"),
                               ("m3", "A fast underwater train", "一辆快速的水下列车", "rocket:blue"),
                           ], "抓住语境线索 hide inside 和 safe ... from bigger fish！", "不用查词典，也能通过语境准确猜出 shelter 是庇护所！"),
                    _speak("开口总结海洋互助故事，或点选正确核心词卡片！",
                           "On the coral reef, animals share shelter and benefit from helping each other.", "在珊瑚礁上，动物们共享庇护并从互助中受益。",
                           ["coral", "shelter", "benefit"], [
                               ("f1", "coral · shelter · benefit", "珊瑚 · 庇护 · 受益"),
                               ("f2", "chalk · ruler · notebook", "粉笔 · 尺子 · 笔记本"),
                               ("f3", "frost · jacket · snowman", "寒霜 · 夹克 · 雪人"),
                           ], "f1", "读准三个学术词：coral、shelter、benefit。", "上下文猜词与生态主题表达太棒啦！"),
                ],
            },
        ),
    ]

    # ============================ G5 (RAZ R–U, 740L–930L) ============================
    g5_lessons = [
        _lesson(
            lid="er-g5-01",
            title_cn="火星上的太阳能漫游车",
            subtitle="五年级 RAZ R 课标二级科普：用一般将来时与太空工程词汇读懂火星探测。",
            stage_codes=["grade5_up"],
            age_range="10-11",
            difficulty="L4",
            kps=["english.level2_vocab_future_tenses", "english.raz_qu_chapter_reading"],
            tags=["一般将来时", "太空探索"],
            args={
                "book_id": "er-g5-01",
                "title": "Solar Rovers on Mars",
                "title_cn": "火星上的太阳能漫游车",
                "theme": "night",
                "genre": "nonfiction",
                "grade": "G5",
                "raz_level": "R",
                "lexile": "740L",
                "curriculum_level": "课标二级",
                "vocab_tier": "definition",
                "cover_scene": "space_rocket",
                "pages": [
                    _page("p1", "space_rocket", "工程师将发射新一代机器人探测车前往红色星球。", [
                        ("Next spring, engineers will launch a robotic rover to explore Mars.", "明年春天，工程师们将发射一台机器人漫游车去探索火星。", ["launch", "explore"]),
                    ]),
                    _page("p2", "solar_energy", "展开的太阳能电池板收集阳光，为严寒夜晚储存电量。", [
                        ("Wide solar panels will collect sunlight to charge its batteries each day.", "宽大的太阳能板每天将收集阳光为电池充电。", ["solar"]),
                    ]),
                    _page("p3", "science_lab", "它把岩石和尘土数据传回地球，寻找远古液态水的线索。", [
                        ("The rover is going to send rock data back to scientists on Earth.", "漫游车将把岩石数据传回给地球上的科学家。", ["data"]),
                    ]),
                ],
                "vocab": [
                    _v("launch", "/lɔːntʃ/", "v.", "发射；启动", "to send a rocket or spacecraft smoothly into space", "rocket:blue", "The space center will launch a new satellite."),
                    _v("explore", "/ɪkˈsplɔː(r)/", "v.", "探索；考察", "to travel through an unknown place to make discoveries", "star:yellow", "Robotic probes explore distant planets."),
                    _v("solar", "/ˈsəʊlə(r)/", "adj.", "太阳的；太阳能的", "powered by energy coming from the sun", "sun:yellow", "Solar lamps shine brightly all evening."),
                    _v("data", "/ˈdeɪtə/", "n.", "数据；资料", "facts and measurements gathered for scientific study", "diamond:purple", "Weather balloons collect wind data."),
                ],
                "tasks": [
                    _fill("补全一般将来时动词，点燃火星探测火箭！", "space_rocket", "rocket_launch",
                          "Next spring, engineers will ", " a robotic rover to Mars.", "launch", ["launch", "launched", "launching"],
                          "情态助动词 will 后面要接动词原形哦！", "will launch 构成一般将来时，表示“将发射”！"),
                    _order("按火星探测任务时间轴，排列 3 张工程步骤卡！", [
                        ("c1", "First, a powerful rocket will launch the rover.", "首先，大推力火箭将发射漫游车。", "rocket:blue"),
                        ("c2", "Next, solar panels will charge its batteries on Mars.", "接着，太阳能板将在火星为其充电。", "sun:yellow"),
                        ("c3", "Finally, the rover is going to send rock data to Earth.", "最后，漫游车将向地球传回岩石数据。", "diamond:purple"),
                    ], ["c1", "c2", "c3"], "按照 发射升空 → 充电运行 → 传回数据 排列。", "一般将来时 will 与 be going to 协同理解满分！"),
                    _speak("口头播报火星探测计划，或点选核心词卡片！",
                           "The solar rover will explore Mars and send rock data back to Earth.", "太阳能漫游车将探索火星并把岩石数据发回地球。",
                           ["solar", "explore", "data"], [
                               ("f1", "solar · explore · data", "太阳能 · 探索 · 数据"),
                               ("f2", "apple · puppy · picnic", "苹果 · 小狗 · 野餐"),
                               ("f3", "pond · frog · lily", "池塘 · 青蛙 · 荷叶"),
                           ], "f1", "读准三个航天词汇：solar、explore、data。", "五年级课标二级科普阅读超稳！"),
                ],
            },
        ),
        _lesson(
            lid="er-g5-02",
            title_cn="少年发明盲文的故事",
            subtitle="五年级 RAZ S 人物传记推理：走进路易·布莱叶如何用六个凸点点亮世界。",
            stage_codes=["grade5_up", "grade5_down"],
            age_range="10-11",
            difficulty="L4",
            kps=["english.raz_qu_chapter_reading", "english.level2_vocab_future_tenses"],
            tags=["人物传记", "观点推理"],
            args={
                "book_id": "er-g5-02",
                "title": "The Invention of Braille",
                "title_cn": "少年发明盲文的故事",
                "theme": "meadow",
                "genre": "nonfiction",
                "grade": "G5",
                "raz_level": "S",
                "lexile": "790L",
                "curriculum_level": "课标二级",
                "vocab_tier": "definition",
                "cover_scene": "school_classroom",
                "pages": [
                    _page("p1", "school_classroom", "童年失明的路易渴望像所有人一样快速自由阅读。", [
                        ("Young Louis lost his sight, yet he stayed determined to read every book.", "年少的路易失去了视力，但他依然坚定地想读遍每本书。", ["determined"]),
                    ]),
                    _page("p2", "science_lab", "受夜间军用密码启发，年仅十五岁的他设计出简洁的六点矩阵。", [
                        ("At age fifteen, he invented a simple raised-dot system that fingertips could feel.", "十五岁时，他发明了一套指尖就能摸出的简洁凸点系统。", ["invent", "system"]),
                    ]),
                    _page("p3", "school_classroom", "今天，盲文帮助全球数百万视障读者自由探索知识海洋。", [
                        ("Today Braille empowers millions of blind readers around the world.", "如今，盲文赋予全世界数百万盲人读者阅读的力量。", ["empower"]),
                    ]),
                ],
                "vocab": [
                    _v("determined", "/dɪˈtɜːmɪnd/", "adj.", "意志坚定的", "having a firm decision not to give up despite difficulty", "star:yellow", "She was determined to solve the puzzle."),
                    _v("invent", "/ɪnˈvent/", "v.", "发明；创造", "to design or create something useful for the first time", "diamond:purple", "Many great thinkers invent tools to help others."),
                    _v("system", "/ˈsɪstəm/", "n.", "系统；体系", "an organized set of rules or parts working together", "square:blue", "A clear filing system saves time."),
                    _v("empower", "/ɪmˈpaʊə(r)/", "v.", "赋予力量；使能够", "to give someone the skill or confidence to do more", "heart:pink", "Education empowers children to chase dreams."),
                ],
                "tasks": [
                    _fill("填入传记关键词，点亮教室里的发明灵感之灯！", "school_classroom", "lightbulb_on",
                          "At age fifteen, Louis ", " a simple raised-dot system.", "invented", ["invented", "borrowed", "forgot"],
                          "他首次创造出这套凸点阅读法，应用哪个过去式动词？", "invented 意为“发明了”，十五岁的少年改变了世界！"),
                    _match("深度推理：作者为什么说 Louis 是 determined（意志坚定的）？",
                           "Young Louis lost his sight, yet he kept improving his system to help readers.", "路易虽失明，仍不断打磨系统帮助读者。",
                           "m1", [
                               ("m1", "He never gave up despite huge challenges", "面对巨大困难从不放弃并坚持创新", "star:yellow"),
                               ("m2", "He traveled across the Arctic Ocean", "他乘船横渡了北冰洋", "penguin:blue"),
                               ("m3", "He only liked painting maple leaves", "他只喜欢画枫树叶", "leaf:red"),
                           ], "结合全篇人物行为推断人物品质！", "从克服困难坚持发明的行为中提炼人物品质，推理到位！"),
                    _speak("口头评价路易的发明贡献，或点选正确核心词卡片！",
                           "Determined young Louis invented a dot system that empowers readers worldwide.", "坚定的少年路易发明的凸点系统赋能全球读者。",
                           ["determined", "invented", "empowers"], [
                               ("f1", "determined · invented · empowers", "坚定 · 发明 · 赋能"),
                               ("f2", "puddle · cloud · umbrella", "水洼 · 云朵 · 雨伞"),
                               ("f3", "cheetah · horse · meadow", "猎豹 · 骏马 · 草地"),
                           ], "f1", "读准高阶词 determined、invented、empowers。", "人物传记阅读与评价表达太有深度了！"),
                ],
            },
        ),
        _lesson(
            lid="er-g5-03",
            title_cn="我们的零废弃校园计划",
            subtitle="五年级 RAZ T 倡议短文表达：运用情态动词与四大时态撰写环保行动方案。",
            stage_codes=["grade5_up", "grade5_down"],
            age_range="10-11",
            difficulty="L4",
            kps=["english.essay_oral_presentation_g5", "english.level2_vocab_future_tenses"],
            tags=["短文表达", "环保倡议"],
            args={
                "book_id": "er-g5-03",
                "title": "Our Zero-Waste School Plan",
                "title_cn": "我们的零废弃校园计划",
                "theme": "forest",
                "genre": "fiction",
                "grade": "G5",
                "raz_level": "T",
                "lexile": "840L",
                "curriculum_level": "课标二级",
                "vocab_tier": "definition",
                "cover_scene": "eco_earth",
                "pages": [
                    _page("p1", "eco_earth", "上周我们调查发现，食堂每天丢弃了大量一次性塑料杯。", [
                        ("Last week our eco-club noticed that plastic waste was growing fast.", "上周环保社注意到塑料垃圾增长得很快。", ["waste"]),
                    ]),
                    _page("p2", "eco_earth", "我们提出清晰倡议：自带水壶、双面用纸并做好分类回收。", [
                        ("Every student should bring a reusable bottle and sort paper for recycling.", "每位同学都应该自带可重复使用的水壶并分类回收纸张。", ["reusable", "recycle"]),
                    ]),
                    _page("p3", "eco_earth", "下个月我们还将把厨余落叶堆肥，滋养校园菜园！", [
                        ("Next month we will turn garden leaves into rich compost for vegetables.", "下个月我们将把花园落叶变成肥沃堆肥滋养蔬菜。", ["compost"]),
                    ]),
                ],
                "vocab": [
                    _v("waste", "/weɪst/", "n.", "废弃物；浪费", "unwanted materials thrown away after use", "bottle:blue", "Sorting reduces landfill waste."),
                    _v("reusable", "/ˌriːˈjuːzəbl/", "adj.", "可重复使用的", "designed to be used many times instead of thrown away", "recycle:blue", "A reusable lunchbox saves hundreds of bags."),
                    _v("recycle", "/ˌriːˈsaɪkl/", "v.", "回收利用", "to process used paper, glass, or plastic into new items", "recycle:green", "We recycle cardboard boxes every Friday."),
                    _v("compost", "/ˈkɒmpɒst/", "n.", "堆肥；有机肥", "decayed leaves and food scraps used to nourish soil", "leaf:green", "Compost helps tomato plants grow strong."),
                ],
                "tasks": [
                    _fill("选对环保倡议形容词，启动校园绿色风车！", "eco_earth", "sprout_grow",
                          "Every student should bring a ", " bottle to school.", "reusable", ["reusable", "fragile", "sleepy"],
                          "前缀 re- 表示“再次”，哪个词表示“可重复使用的”？", "re-（再）+ use（使用）+ -able（可……的）= reusable！"),
                    _order("按英文倡议书“发现现状 → 提出措施 → 展望未来”排好 3 段提纲！", [
                        ("c1", "Last week we saw plastic waste growing at school.", "现状（过去时）：上周发现校园塑料垃圾增多。", "bottle:blue"),
                        ("c2", "Now we should bring reusable bottles and recycle paper.", "措施（情态动词）：现在应自带水壶并分类回收。", "recycle:blue"),
                        ("c3", "Next month we will make compost for our garden.", "展望（将来时）：下个月将制作堆肥滋养菜园。", "leaf:green"),
                    ], ["c1", "c2", "c3"], "观察时间状语与时态变化：Last week → Now should → Next month will！", "过去、现在与将来时态自然衔接，倡议短文结构无懈可击！"),
                    _speak("做一段环保演讲陈述，或点选正确核心词卡片！",
                           "We should reduce waste with reusable bottles and recycle paper every day.", "我们应该用可重复水壶减少垃圾并每天回收纸张。",
                           ["waste", "reusable", "recycle"], [
                               ("f1", "waste · reusable · recycle", "垃圾 · 可复用 · 回收"),
                               ("f2", "falcon · cheetah · wind", "游隼 · 猎豹 · 大风"),
                               ("f3", "cake · smile · kitchen", "蛋糕 · 微笑 · 厨房"),
                           ], "f1", "清晰陈述核心环保词：waste、reusable、recycle。", "环保英文短文与口头演讲超级有感染力！"),
                ],
            },
        ),
        _lesson(
            lid="er-g5-04",
            title_cn="大桥怎样扛住千吨重量",
            subtitle="五年级 RAZ T 桥梁工程科普：对比拱桥与悬索桥的受力秘密与最高级表达。",
            stage_codes=["grade5_down"],
            age_range="10-11",
            difficulty="L4",
            kps=["english.raz_qu_chapter_reading", "english.level2_vocab_future_tenses"],
            tags=["工程科普", "形容词最高级"],
            args={
                "book_id": "er-g5-04",
                "title": "How Bridges Carry Heavy Loads",
                "title_cn": "大桥怎样扛住千吨重量",
                "theme": "ocean",
                "genre": "nonfiction",
                "grade": "G5",
                "raz_level": "T",
                "lexile": "890L",
                "curriculum_level": "课标二级",
                "vocab_tier": "definition",
                "cover_scene": "bridge_city",
                "pages": [
                    _page("p1", "bridge_city", "工程师会根据河宽和土质，挑选最合适的大桥结构。", [
                        ("Engineers choose the safest bridge design based on river width and rock.", "工程师根据河道宽度和岩层选择最安全的桥梁设计。", ["engineer"]),
                    ]),
                    _page("p2", "bridge_city", "拱桥把桥面压力沿着优美弧线均匀传递到两岸桥墩。", [
                        ("An arch bridge transfers weight smoothly along its curve into solid banks.", "拱桥沿着弧线把重量平稳传递到坚实的河岸。", ["arch", "transfer"]),
                    ]),
                    _page("p3", "bridge_city", "跨越最宽海峡时，悬索桥靠高塔与粗壮钢缆拉起整座桥面。", [
                        ("For the widest channels, suspension bridges hang the road from steel cables.", "跨越最宽海峡时，悬索桥用钢缆把桥面悬吊在高塔上。", ["cable"]),
                    ]),
                ],
                "vocab": [
                    _v("engineer", "/ˌendʒɪˈnɪə(r)/", "n.", "工程师", "a trained specialist who designs machines, roads, or bridges", "square:blue", "Civil engineers test bridge models carefully."),
                    _v("arch", "/ɑːtʃ/", "n.", "拱形结构", "a curved structure that spans an opening and carries weight", "rainbow", "Stone arch bridges can stand for centuries."),
                    _v("transfer", "/trænsˈfɜː(r)/", "v.", "传递；转移", "to move force, weight, or energy from one place to another", "triangle:green", "Pillars transfer roof weight to the ground."),
                    _v("cable", "/ˈkeɪbl/", "n.", "钢缆；缆绳", "a thick, very strong rope made of twisted steel wires", "diamond:purple", "Steel cables hold up the bridge deck."),
                ],
                "tasks": [
                    _fill("填入正确的形容词最高级，让跨海悬索桥平稳通车！", "bridge_city", "wave_dance",
                          "For the ", " channels, suspension bridges use steel cables.", "widest", ["widest", "wide", "wider"],
                          "前面有定冠词 the，表示“最宽的海峡”应用最高级！", "the widest 是最高级，意为“最宽的”！"),
                    _match("思维导图归纳：拱桥（arch bridge）如何承载桥上车辆的重量？",
                           "An arch bridge transfers weight smoothly along its curve into solid banks.", "拱桥沿弧线把重量传递到坚实河岸。",
                           "m2", [
                               ("m1", "By floating on plastic bottles", "靠塑料瓶漂浮在水面", "bottle:blue"),
                               ("m2", "By transferring force along a curve to the banks", "沿着拱形弧线将力传递到两岸", "rainbow"),
                               ("m3", "By heating steel with solar panels", "靠太阳能板给钢材加热", "sun:yellow"),
                           ], "回顾第 2 页关键词 transfers weight along its curve！", "精准抓住了拱桥受力的核心物理机制！"),
                    _speak("开口讲解桥梁工程奥秘，或点选核心词卡片！",
                           "Engineers design arch and cable bridges to transfer heavy loads safely.", "工程师设计拱桥和悬索桥来安全传递重载。",
                           ["engineers", "arch", "transfer"], [
                               ("f1", "engineers · arch · transfer", "工程师 · 拱形 · 传递"),
                               ("f2", "blossom · breeze · autumn", "花簇 · 微风 · 秋天"),
                               ("f3", "puppy · basket · grass", "小狗 · 篮子 · 草地"),
                           ], "f1", "读准工程词汇 engineers、arch、transfer。", "最高级语法与工程非虚构精读全部通关！"),
                ],
            },
        ),
        _lesson(
            lid="er-g5-05",
            title_cn="北极海冰守护者",
            subtitle="五年级 RAZ U 终极思辨科普：综合四大时态阅读极地气候变化并发表口语陈述。",
            stage_codes=["grade5_down"],
            age_range="10-11",
            difficulty="L4",
            kps=["english.raz_qu_chapter_reading", "english.essay_oral_presentation_g5"],
            tags=["极地气候", "思辨陈述"],
            args={
                "book_id": "er-g5-05",
                "title": "Guardians of the Arctic Ice",
                "title_cn": "北极海冰守护者",
                "theme": "night",
                "genre": "nonfiction",
                "grade": "G5",
                "raz_level": "U",
                "lexile": "930L",
                "curriculum_level": "课标二级",
                "vocab_tier": "definition",
                "cover_scene": "eco_earth",
                "pages": [
                    _page("p1", "eco_earth", "洁白的北极海冰像一面巨型镜子，把多余阳光反射回太空。", [
                        ("Bright Arctic sea ice reflects sunlight like a giant mirror, keeping Earth cool.", "明亮的北极海冰像巨型镜子一样反射阳光，让地球保持凉爽。", ["reflect"]),
                    ]),
                    _page("p2", "solar_energy", "过去三十年气温升高使海冰缩小，也压缩了极地动物的栖息地。", [
                        ("As global climate has warmed, thinner ice has shrunk wildlife habitats.", "随着全球气候变暖，变薄的海冰缩小了野生动物的栖息地。", ["climate", "habitat"]),
                    ]),
                    _page("p3", "solar_energy", "使用清洁能源、节约用电，每个人都能成为地球的守护者！", [
                        ("By choosing clean renewable power, communities will protect our shared planet.", "通过选择清洁可再生能源，每个社区都将守护我们共同的星球。", ["renewable"]),
                    ]),
                ],
                "vocab": [
                    _v("reflect", "/rɪˈflekt/", "v.", "反射；映出", "to bounce light or heat back from a bright surface", "sun:yellow", "White snow reflects more sunlight than dark ocean water."),
                    _v("climate", "/ˈklaɪmət/", "n.", "气候", "the usual weather pattern of a region over many years", "cloud:white", "Scientists study how oceans shape global climate."),
                    _v("habitat", "/ˈhæbɪtæt/", "n.", "栖息地", "the natural home environment of an animal or plant", "penguin:blue", "Protecting forests saves bird habitats."),
                    _v("renewable", "/rɪˈnjuːəbl/", "adj.", "可再生的", "able to be replaced naturally, such as wind or solar energy", "recycle:green", "Solar and wind are renewable energy sources."),
                ],
                "tasks": [
                    _fill("填入清洁能源核心词，点亮太阳能绿色地球！", "solar_energy", "sun_glow",
                          "By choosing clean ", " power, we will protect our planet.", "renewable", ["renewable", "muddy", "tiny"],
                          "像阳光、风能这样源源不断自然再生的能源叫什么？", "renewable 意为“可再生的”，clean renewable power 即清洁可再生能源！"),
                    _order("把极地气候思辨导图的“原理 → 变化 → 行动”排成逻辑链！", [
                        ("c1", "Bright Arctic ice reflects sunlight to keep Earth cool.", "原理：明亮海冰反射阳光维持地球凉爽。", "sun:yellow"),
                        ("c2", "Warmer climate shrinks sea ice and wildlife habitats.", "变化：气候变暖使海冰和动物栖息地缩小。", "penguin:blue"),
                        ("c3", "Clean renewable power will help protect our planet.", "行动：清洁可再生能源将帮助守护星球。", "recycle:green"),
                    ], ["c1", "c2", "c3"], "按照 科学原理 → 面临变化 → 解决行动 的思辨逻辑排序！", "RAZ U 终极思辨导图一气呵成！"),
                    _speak("发表你的地球守护口语陈述，或点选核心词卡片！",
                           "Arctic ice reflects sunlight, so using renewable power protects wildlife habitats.", "北极海冰反射阳光，因此使用可再生能源能保护动物栖息地。",
                           ["reflects", "renewable", "habitats"], [
                               ("f1", "reflects · renewable · habitats", "反射 · 可再生 · 栖息地"),
                               ("f2", "basket · apple · park", "篮子 · 苹果 · 公园"),
                               ("f3", "tent · stream · corn", "帐篷 · 小溪 · 玉米"),
                           ], "f1", "读准思辨陈述核心词：reflects、renewable、habitats。", "恭喜达成 RAZ U 课标二级巅峰成就！"),
                ],
            },
        ),
    ]

    return {
        "weeks": [
            {
                "week": 92,
                "title": "分级英语互动绘本馆 ① · 一年级启蒙故事与自然科普（G1 · RAZ D–F）",
                "lessons": g1_lessons,
            },
            {
                "week": 93,
                "title": "分级英语互动绘本馆 ② · 二年级桥梁阅读与核心句型（G2 · RAZ G–I）",
                "lessons": g2_lessons,
            },
            {
                "week": 94,
                "title": "分级英语互动绘本馆 ③ · 三年级课标一级精读与科普（G3 · RAZ J–M）",
                "lessons": g3_lessons,
            },
            {
                "week": 95,
                "title": "分级英语互动绘本馆 ④ · 四年级时态推理与段落表达（G4 · RAZ N–Q）",
                "lessons": g4_lessons,
            },
            {
                "week": 96,
                "title": "分级英语互动绘本馆 ⑤ · 五年级课标二级思辨与章节科普（G5 · RAZ R–U）",
                "lessons": g5_lessons,
            },
        ]
    }


def main() -> int:
    data = build_weeks()
    OUT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(len(w["lessons"]) for w in data["weeks"])
    print(f"Generated {OUT_PATH} ({len(data['weeks'])} weeks, {total} lessons)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
