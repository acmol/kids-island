"""目标 #792 后端专项测试：完整汉语拼音大纲、标调/拼读/jqxy省点规则、Meta守卫、安全与变异验证。"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.pinyin_rules import (
    BACK_NASAL_FINALS_4,
    COMPOUND_AND_SPECIAL_9,
    FINALS_24,
    FRONT_NASAL_FINALS_5,
    INITIALS_23,
    SINGLE_FINALS_6,
    WHOLE_SYLLABLES_16,
    apply_tone_mark,
    blend_syllable,
    detect_tone,
    load_pinyin_curriculum,
    strip_tone_marks,
    validate_pinyin_pack_coverage,
)
from generator.validator import ValidationFailure, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = ROOT / "templates" / "schemas"
PINYIN_PACK_PATH = ROOT / "courses" / "pinyin" / "course-pack.json"


def test_pinyin_inventory_counts_and_authority_curriculum():
    """权威集合：23 声母 + 24 韵母（6单+9复/特+5前鼻+4后鼻）+ 16 整体认读音节完整无缺漏。"""
    assert len(INITIALS_23) == 23 and len(set(INITIALS_23)) == 23
    assert len(SINGLE_FINALS_6) == 6
    assert len(COMPOUND_AND_SPECIAL_9) == 9
    assert len(FRONT_NASAL_FINALS_5) == 5
    assert len(BACK_NASAL_FINALS_4) == 4
    assert len(FINALS_24) == 24 and len(set(FINALS_24)) == 24
    assert len(WHOLE_SYLLABLES_16) == 16 and len(set(WHOLE_SYLLABLES_16)) == 16

    cur = load_pinyin_curriculum()
    inv = cur["inventory"]
    assert tuple(inv["initials_23"]) == INITIALS_23
    assert tuple(inv["single_finals_6"]) == SINGLE_FINALS_6
    assert tuple(inv["compound_finals_9"]) == COMPOUND_AND_SPECIAL_9
    assert tuple(inv["front_nasal_finals_5"]) == FRONT_NASAL_FINALS_5
    assert tuple(inv["back_nasal_finals_4"]) == BACK_NASAL_FINALS_4
    assert tuple(inv["whole_syllables_16"]) == WHOLE_SYLLABLES_16
    assert len(cur["stages"]) == 5


def test_tone_marking_rules_exhaustive():
    """四声调与轻声标调规则：有a不放过、没a找oe、iu并列标在后、单韵母直接标、轻声不标调。"""
    # 6 单韵母四声全覆盖（含 ā á ǎ à / ǖ ǘ ǚ ǜ）
    assert [apply_tone_mark("a", t) for t in (1, 2, 3, 4)] == ["ā", "á", "ǎ", "à"]
    assert [apply_tone_mark("o", t) for t in (1, 2, 3, 4)] == ["ō", "ó", "ǒ", "ò"]
    assert [apply_tone_mark("e", t) for t in (1, 2, 3, 4)] == ["ē", "é", "ě", "è"]
    assert [apply_tone_mark("i", t) for t in (1, 2, 3, 4)] == ["ī", "í", "ǐ", "ì"]
    assert [apply_tone_mark("u", t) for t in (1, 2, 3, 4)] == ["ū", "ú", "ǔ", "ù"]
    assert [apply_tone_mark("ü", t) for t in (1, 2, 3, 4)] == ["ǖ", "ǘ", "ǚ", "ǜ"]

    # 有 a 不放过
    assert apply_tone_mark("hao", 3) == "hǎo"
    assert apply_tone_mark("xiao", 3) == "xiǎo"
    assert apply_tone_mark("guang", 1) == "guāng"
    assert apply_tone_mark("bai", 2) == "bái"

    # 没 a 找 o e
    assert apply_tone_mark("lou", 2) == "lóu"
    assert apply_tone_mark("mei", 3) == "měi"
    assert apply_tone_mark("xue", 3) == "xuě"
    assert apply_tone_mark("er", 2) == "ér"

    # i u 并列标在后
    assert apply_tone_mark("liu", 2) == "liú"
    assert apply_tone_mark("qiu", 2) == "qiú"
    assert apply_tone_mark("gui", 4) == "guì"
    assert apply_tone_mark("shui", 3) == "shuǐ"

    # 轻声不标调 & 去调还原 & 调号识别
    assert apply_tone_mark("ma", 0) == "ma"
    assert apply_tone_mark("liang", 0) == "liang"
    assert strip_tone_marks("nǚ") == "nü"
    assert detect_tone("liú") == 2
    assert detect_tone("ma") == 0

    with pytest.raises(ValueError):
        apply_tone_mark("ba", 5)


def test_blending_rules_two_part_three_part_and_jqxy_u_rule():
    """两拼、三拼与 j q x y + ü 摘帽去两点规则（含 n/l + ü 保留两点严格对照）。"""
    # 两拼音节
    r2 = blend_syllable("b", "a", tone=4)
    assert r2["marked"] == "bà" and r2["dropped_dots"] is False and r2["is_three_part"] is False

    # 三拼音节
    r3 = blend_syllable("g", "a", medial="u", tone=1)
    assert r3["marked"] == "guā" and r3["is_three_part"] is True and r3["dropped_dots"] is False
    r3_xiao = blend_syllable("x", "ao", medial="i", tone=3)
    assert r3_xiao["marked"] == "xiǎo" and r3_xiao["is_three_part"] is True

    # j q x y 遇 ü / üe / ün / üan 必须去掉两点
    j_u = blend_syllable("j", "ü", tone=1)
    assert j_u["plain"] == "ju" and j_u["marked"] == "jū" and j_u["dropped_dots"] is True
    q_u = blend_syllable("q", "ü", tone=4)
    assert q_u["plain"] == "qu" and q_u["marked"] == "qù" and q_u["dropped_dots"] is True
    x_ue = blend_syllable("x", "üe", tone=3)
    assert x_ue["plain"] == "xue" and x_ue["marked"] == "xuě" and x_ue["dropped_dots"] is True
    y_u = blend_syllable("y", "ü", tone=2)
    assert y_u["plain"] == "yu" and y_u["marked"] == "yú" and y_u["dropped_dots"] is True and y_u["is_whole_syllable"] is True
    y_uan = blend_syllable("y", "üan", tone=2)
    assert y_uan["plain"] == "yuan" and y_uan["marked"] == "yuán" and y_uan["dropped_dots"] is True

    # n / l 遇 ü 必须保留两点！
    n_u = blend_syllable("n", "ü", tone=3)
    assert n_u["plain"] == "nü" and n_u["marked"] == "nǚ" and n_u["dropped_dots"] is False
    l_u = blend_syllable("l", "ü", tone=4)
    assert l_u["plain"] == "lü" and l_u["marked"] == "lǜ" and l_u["dropped_dots"] is False


def test_pinyin_pack_100_percent_coverage_schema_and_meta_guard():
    """courses/pinyin 完整通过 Schema、语义校验、#735 Meta 守卫及 100% 拼音全大纲覆盖审计。"""
    schema = json.loads((SCHEMAS_DIR / "pinyin_magic.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    examples = json.loads((SCHEMAS_DIR / "examples" / "pinyin_magic.json").read_text("utf-8"))
    assert examples["template"] == "pinyin_magic" and len(examples["examples"]) >= 5
    for ex in examples["examples"]:
        jsonschema.validate(ex["args"], schema)

    pack_data = json.loads(PINYIN_PACK_PATH.read_text("utf-8"))
    res = validate_course_pack(pack_data, PINYIN_PACK_PATH.parent, check_assets=True)
    assert res["pack_id"] == "pinyin"
    assert res["weeks"] == 5
    assert res["lessons"] == 18
    assert res["templates"]["pinyin_magic"] == 18

    cov = validate_pinyin_pack_coverage(pack_data)
    assert cov["initials"]["covered"] == 23 and cov["initials"]["missing"] == []
    assert cov["finals"]["covered"] == 24 and cov["finals"]["missing"] == []
    assert cov["whole_syllables"]["covered"] == 16 and cov["whole_syllables"]["missing"] == []
    assert cov["tones"]["covered"] == [0, 1, 2, 3, 4] and cov["tones"]["has_tone_rule_quiz"] is True
    assert cov["rules"]["has_two_part_blend"] is True
    assert cov["rules"]["has_three_part_blend"] is True
    assert cov["rules"]["jqxy_drop_initials"] == ["j", "q", "x", "y"]
    assert cov["rules"]["nl_keep_initials"] == ["l", "n"]
    assert cov["rules"]["has_bdpq_confusable"] is True
    assert cov["rules"]["has_flat_retro_confusable"] is True
    assert cov["rules"]["has_nasal_confusable"] is True
    assert cov["rules"]["has_word_bridge"] is True
    assert cov["rules"]["has_speak_enabled"] is True
    assert cov["complete"] is True


def test_pinyin_api_on_demand_agent_navigate_and_security(client: TestClient):
    """按需拼音大纲接口、AI 导演拼音路由、静态隔离 404 与模板安全净度验证。"""
    # 1. 按需大纲接口
    r = client.get("/api/knowledge/pinyin")
    assert r.status_code == 200
    body = r.json()
    assert len(body["stages"]) == 5
    assert body["coverage"]["complete"] is True
    assert len(r.content) < 25_000

    # 按单阶段筛选 + 非法阶段 404 防注入
    r_s3 = client.get("/api/knowledge/pinyin", params={"stage": "stage_3"})
    assert r_s3.status_code == 200 and len(r_s3.json()["stages"]) == 1
    assert client.get("/api/knowledge/pinyin", params={"stage": "../etc/passwd"}).status_code == 404
    assert client.get("/api/knowledge/pinyin", params={"pack_id": "../bad"}).status_code == 404

    # 2. 安全：course-pack.json 不可直访；模板支持 gzip；零外链/零内联事件/零全量 TTF
    assert client.get("/courses/pinyin/course-pack.json").status_code == 404
    tpl_resp = client.get("/templates/pinyin_magic.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_resp.status_code == 200 and tpl_resp.headers.get("content-encoding") == "gzip"
    tpl_html = (ROOT / "templates" / "pinyin_magic.html").read_text("utf-8")
    assert "ZCOOLKuaiLe-Regular.ttf" not in tpl_html
    assert not re.search(r'https?://', tpl_html), "pinyin_magic.html 严禁外部 URL"
    assert not re.search(
        r'<[^>]+?\son(?:click|load|error|mouseover|focus|blur|input|change|submit)\s*=',
        tpl_html,
        re.I,
    ), "pinyin_magic.html 严禁 HTML 内联事件处理器"

    # 3. AI 导演自然语言导航命中 pinyin_magic
    p = client.post("/api/profiles", json={"nickname": "拼音小宝"}).json()
    for kw in ("拼音", "声母", "声调", "拼读", "整体认读", "摘帽子"):
        nav = client.post("/api/agent/navigate", json={"profile_id": p["id"], "query": kw})
        assert nav.status_code == 200, (kw, nav.text)
        assert nav.json()["command"]["template"] == "pinyin_magic", (kw, nav.json())


def test_mutation_guards_reject_broken_tone_jqxy_or_missing_syllables():
    """反向变异守卫：错误标调（liú→líu）或删漏音节时，校验器与覆盖审计必须明确拒绝。"""
    base_pack = json.loads(PINYIN_PACK_PATH.read_text("utf-8"))

    # 变异 A：把 liu 的二声标调故意标错为 líu（违背 i u 并列标在后）
    bad_tone_pack = copy.deepcopy(base_pack)
    for les in bad_tone_pack["weeks"][0]["lessons"]:
        if les["id"] == "pinyin-s1-tones":
            for tr in les["args"]["tone_rounds"]:
                if tr["syllable"] == "liu":
                    tr["marked"] = "líu"
    with pytest.raises(ValidationFailure) as exc_info:
        validate_course_pack(bad_tone_pack, PINYIN_PACK_PATH.parent, check_assets=True)
    assert "marked='líu' != expected 'liú'" in str(exc_info.value)

    # 变异 B：从整体认读关删掉 ying，覆盖度审计必须立刻报错 complete=False 且指出缺失 ying
    missing_whole_pack = copy.deepcopy(base_pack)
    for les in missing_whole_pack["weeks"][4]["lessons"]:
        if les["id"] == "pinyin-s5-whole-2":
            les["args"]["cards"] = [c for c in les["args"]["cards"] if c["symbol"] != "ying"]
    cov = validate_pinyin_pack_coverage(missing_whole_pack)
    assert cov["complete"] is False
    assert cov["whole_syllables"]["missing"] == ["ying"]
