"""目标 #797 后端专项测试：english_phonics_lab 四合一自然拼读模板、Schema、规则引擎、独立课程包、安全与反向变异。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.knowledge import load_knowledge_catalog, validate_meta_against_catalog
from backend.app.phonics_rules import (
    validate_cvc_round,
    validate_english_pack_coverage,
    validate_letter_sounds_args,
    validate_magic_e_round,
    validate_sight_round,
)
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ENGLISH_PACK_PATH = ROOT / "courses" / "english" / "course-pack.json"


def test_english_phonics_lab_registered_built_and_schema_valid():
    """english_phonics_lab 已注册、源构建一致、无危险外联/Cookie、JSON Schema 与四模式示例全通过。"""
    assert "english_phonics_lab" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "english_phonics_lab" in schemas

    src_file = ROOT / "templates_src" / "english_phonics_lab.src.html"
    tpl_file = ROOT / "templates" / "english_phonics_lab.html"
    assert src_file.is_file() and tpl_file.is_file()

    src_html = src_file.read_text("utf-8")
    tpl_html = tpl_file.read_text("utf-8")
    assert "StageBridge" in tpl_html
    assert "english-phonics-lab" in tpl_html
    for forbidden in ("document.cookie", "localstorage", "sessionstorage", "https://cdn", "http://cdn"):
        assert forbidden not in src_html.lower(), f"src contains forbidden {forbidden}"
        assert forbidden not in tpl_html.lower(), f"built template contains forbidden {forbidden}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "english_phonics_lab.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    assert len(examples) == 4
    modes_seen = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["english_phonics_lab"])
        modes_seen.add(ex["args"]["mode"])
    assert modes_seen == {"letter_sounds", "cvc_train", "magic_e", "sight_words"}


def test_english_course_pack_strict_validation_and_full_k_g2_coverage():
    """独立英语课程包 24 关全量通过 Schema、Phonics 规则校验、#735 Meta 校验与 K–G2 覆盖审计。"""
    raw = json.loads(ENGLISH_PACK_PATH.read_text("utf-8"))
    summary = validate_course_pack(raw, pack_dir=ENGLISH_PACK_PATH.parent, check_assets=True)
    assert summary["pack_id"] == "english"
    assert summary["weeks"] == 5
    assert summary["lessons"] == 24
    assert summary["templates"] == {"english_phonics_lab": 24}

    cov = validate_english_pack_coverage(raw)
    assert cov["ok"] is True, cov
    assert cov["alphabet_forms_count"] == 26 and cov["missing_alphabet_forms"] == []
    assert cov["alphabet_sounds_count"] == 26 and cov["missing_alphabet_sounds"] == []
    assert cov["missing_cvc_vowels"] == [] and cov["cvc_total_words"] >= 25
    assert cov["missing_magic_e_vowels"] == []
    assert cov["missing_core_digraphs"] == []
    assert {"sh", "ch", "th", "ph"} <= set(cov["digraphs_covered"])
    assert cov["sight_words_count"] >= 16
    assert cov["english_kps_count"] == 13

    cat = load_knowledge_catalog()
    from backend.app.knowledge import LessonMeta

    for w in raw["weeks"]:
        for les in w["lessons"]:
            assert les["domain"] == "english"
            meta = LessonMeta.model_validate(les["meta"])
            errs = validate_meta_against_catalog(meta, cat)
            assert not errs, f"{les['id']}: {errs}"


def test_english_phonics_apis_navigation_and_security(client: TestClient):
    """按需 API、gzip 模板、AI 导航匹配、防路径穿越与 JSON 直访 404 安全防线。"""
    r_cat = client.get("/api/courses/english/catalog")
    assert r_cat.status_code == 200
    body = r_cat.json()
    assert body["pack_id"] == "english"
    assert len(body["weeks"]) == 5
    assert sum(len(w["lessons"]) for w in body["weeks"]) == 24
    assert len(r_cat.content) < 40_000  # 弱网轻量目录

    # 按需自然拼读大纲接口
    r_ph = client.get("/api/knowledge/phonics")
    assert r_ph.status_code == 200
    ph = r_ph.json()
    assert ph["alphabet_count"] == 26
    assert ph["coverage"]["ok"] is True
    assert ph["coverage"]["english_kps_count"] == 13

    r_st = client.get("/api/knowledge/phonics", params={"stage": "grade1"})
    assert r_st.status_code == 200
    assert len(r_st.json()["stages"]) == 1 and r_st.json()["stages"][0]["id"] == "grade1"

    # 模板直出且支持 gzip
    r_tpl = client.get("/templates/english_phonics_lab.html", headers={"Accept-Encoding": "gzip"})
    assert r_tpl.status_code == 200 and "english-phonics-lab" in r_tpl.text

    # AI 课程查询（按关键词与学科分类）与按需导航路由
    r_ag = client.get("/api/agent/lessons", params={"q": "自然拼读"})
    assert r_ag.status_code == 200
    assert any(x["template"] == "english_phonics_lab" for x in r_ag.json()["lessons"])
    r_ag_en = client.get("/api/agent/lessons", params={"category": "english"})
    assert r_ag_en.status_code == 200
    assert len(r_ag_en.json()["lessons"]) >= 24
    r_ag_en_pack = client.get("/api/agent/lessons", params={"pack_id": "english", "category": "english"})
    assert r_ag_en_pack.status_code == 200
    assert len(r_ag_en_pack.json()["lessons"]) == 24

    # 安全探针：直访 course-pack.json 404、路径穿越 404、非法 stage/pack 404
    assert client.get("/courses/english/course-pack.json").status_code == 404
    assert client.get("/courses/english/..%2Fisland/course-pack.json").status_code == 404
    assert client.get("/api/knowledge/phonics", params={"stage": "../etc/passwd"}).status_code == 404
    assert client.get("/api/knowledge/phonics", params={"pack_id": "../secret"}).status_code == 404
    assert client.get("/api/courses/english/lessons/..%2Fsecret").status_code == 404


def test_phonics_rules_negative_mutations():
    """反向变异守卫：破坏 CVC 拼写、Magic-e 规则、二合字母或盲听泄题必须被确定性校验拦截。"""
    # 1. 破坏 CVC 拼读规则
    bad_cvc = {
        "onset": "c", "vowel": "a", "coda": "t", "word": "dog",
        "meaning": "小猫", "onset_choices": ["c", "b"], "vowel_choices": ["a", "e"], "coda_choices": ["t", "g"],
    }
    errs = validate_cvc_round(bad_cvc)
    assert any("spelling mismatch" in e for e in errs), errs

    # 2. 破坏 Magic-e 规则
    bad_magic = {"kind": "magic_e", "base_word": "cap", "magic_word": "kite", "vowel": "a"}
    errs = validate_magic_e_round(bad_magic)
    assert any("magic_e rule violated" in e for e in errs), errs

    # 3. 破坏二合字母规则
    bad_digraph = {"kind": "digraph_build", "digraph": "zz", "before": "", "after": "ip", "word": "ship", "choices": ["sh", "ch"]}
    errs = validate_magic_e_round(bad_digraph)
    assert any("unsupported digraph" in e for e in errs), errs

    # 4. 盲听高频词气泡泄题
    bad_sight = {
        "kind": "bubble_catch", "answer": "see", "options": ["see", "the", "and"],
        "prompt": "Find the word see in the bubbles!", "speak": "see",
    }
    errs = validate_sight_round(bad_sight)
    assert any("blind spoiler leak" in e for e in errs), errs

    # 5. 盲听字母卡片泄题
    bad_cards = {
        "cards": [
            {"id": "a", "letter": "a", "ipa": "/æ/", "word": "apple", "meaning": "苹果", "speak": "A, apple", "quiz_prompt": "Find apple!"}
        ]
    }
    errs = validate_letter_sounds_args(bad_cards)
    assert any("leaks word" in e for e in errs), errs

    # 6. 课程包级反向变异：篡改真实课程包一关的 Magic-e 目标词，validate_course_pack 必须抛出 ValidationFailure
    raw = json.loads(ENGLISH_PACK_PATH.read_text("utf-8"))
    mutated = copy.deepcopy(raw)
    magic_lesson = next(
        les for w in mutated["weeks"] for les in w["lessons"] if les["id"] == "en-g1-magic-ae"
    )
    magic_lesson["args"]["magic_rounds"][0]["magic_word"] = "kite"
    with pytest.raises(ValidationFailure) as exc_info:
        validate_course_pack(mutated, pack_dir=ENGLISH_PACK_PATH.parent, check_assets=True)
    assert "magic_e rule violated" in str(exc_info.value)
