"""Automated schema, referential integrity, #735 alignment & negative mutation tests for K-G5 master syllabus (#790)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tools.validate_master_syllabus import (
    DEFAULT_CATALOG_PATH,
    DEFAULT_DATA_PATH,
    DEFAULT_SCHEMA_PATH,
    REQUIRED_STAGES,
    REQUIRED_SUBJECTS,
    validate_syllabus,
)


@pytest.fixture(scope="module")
def syllabus_bundle():
    data = json.loads(DEFAULT_DATA_PATH.read_text(encoding="utf-8"))
    schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
    catalog = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
    return data, schema, catalog


def test_master_syllabus_passes_full_validation(syllabus_bundle):
    """Canonical master_syllabus.json must pass schema, #735 alignment, DAG & coverage checks with zero errors."""
    data, schema, catalog = syllabus_bundle
    errors, summary = validate_syllabus(data, schema, catalog)
    assert errors == [], f"Unexpected syllabus validation errors: {errors}"
    assert summary["ok"] is True
    assert summary["stages_count"] == len(REQUIRED_STAGES) == 8
    assert summary["catalog_stages_count"] == 13
    assert summary["catalog_categories_count"] == 9
    assert summary["subjects_count"] == len(REQUIRED_SUBJECTS) == 4
    assert summary["gap_matrix_cells"] == 32
    assert summary["modules_mapped"] == f"{summary['modules_count']}/{summary['modules_count']}"
    assert summary["mapped_existing_kps"] == f"{len(catalog['knowledge_points'])}/{len(catalog['knowledge_points'])}"
    assert summary["catalog_kp_dag_ok"] is True
    assert summary["sources_count"] >= 12
    assert summary["modules_count"] == 51
    assert summary["roadmap_count"] >= 12


def test_master_syllabus_covers_all_authoritative_and_premium_sources(syllabus_bundle):
    """Ensure both national standards and premium institution references exist with real URLs."""
    data, _, _ = syllabus_bundle
    source_types = {s["source_type"] for s in data["sources"]}
    assert {"national_standard", "textbook", "premium_institution", "international_standard"} <= source_types
    orgs_joined = " ".join(s["organization"] + " " + s["title"] for s in data["sources"])
    for expected_keyword in [
        "3–6岁儿童学习与发展指南",
        "义务教育语文课程标准",
        "义务教育数学课程标准",
        "义务教育英语课程标准",
        "义务教育科学课程标准",
        "统编版",
        "学而思",
        "火花思维",
        "高思",
        "洪恩",
        "斑马",
        "RAZ",
    ]:
        assert expected_keyword in orgs_joined, f"Missing expected authoritative/premium reference: {expected_keyword}"


def test_parallel_goals_boundary_and_roadmap_no_duplicate_791_792(syllabus_bundle):
    """#791 (full hanzi) and #792 (full pinyin) are tracked as parallel goals, not duplicated as brand-new P0 items."""
    data, _, _ = syllabus_bundle
    pg_refs = {pg["goal_ref"] for pg in data["scope"]["parallel_goals"]}
    assert "#791" in pg_refs and "#792" in pg_refs
    roadmap_titles = [g["title"] for g in data["game_roadmap"]]
    assert not any("完整汉语拼音" in t for t in roadmap_titles)
    assert not any("全量分年级识字" in t for t in roadmap_titles)


def test_negative_mutation_missing_grade_fails_validation(syllabus_bundle):
    """Mutation guard: dropping grade5 must trigger both schema and stages completeness failures."""
    data, schema, catalog = syllabus_bundle
    mutated = copy.deepcopy(data)
    mutated["stages"] = [s for s in mutated["stages"] if s["id"] != "grade5"]
    errors, summary = validate_syllabus(mutated, schema, catalog)
    assert summary["ok"] is False
    assert any("[stages]" in e for e in errors)
    assert any("[schema]" in e for e in errors)


def test_negative_mutation_dangling_catalog_kp_fails_validation(syllabus_bundle):
    """Mutation guard: injecting a non-existent #735 KP ID must be caught immediately."""
    data, schema, catalog = syllabus_bundle
    mutated = copy.deepcopy(data)
    mutated["modules"][0]["existing_catalog_kp_ids"].append("math.nonexistent_kp_999")
    errors, summary = validate_syllabus(mutated, schema, catalog)
    assert summary["ok"] is False
    assert any("Dangling existing_catalog_kp_id" in e for e in errors)


def test_negative_mutation_unmapped_existing_kp_fails_validation(syllabus_bundle):
    """Mutation guard: dropping an existing #735 KP from module mappings must be caught."""
    data, schema, catalog = syllabus_bundle
    mutated = copy.deepcopy(data)
    for m in mutated["modules"]:
        if m["existing_catalog_kp_ids"]:
            m["existing_catalog_kp_ids"].pop(0)
            break
    errors, summary = validate_syllabus(mutated, schema, catalog)
    assert summary["ok"] is False
    assert any("Unmapped existing #735 catalog KPs" in e for e in errors)


def test_negative_mutation_prerequisite_cycle_fails_validation(syllabus_bundle):
    """Mutation guard: introducing a circular prerequisite dependency must be rejected by DAG check."""
    data, schema, catalog = syllabus_bundle
    mutated = copy.deepcopy(data)
    m0 = mutated["modules"][0]["id"]
    m1 = mutated["modules"][1]["id"]
    mutated["modules"][0]["prerequisites"].append(m1)
    mutated["modules"][1]["prerequisites"].append(m0)
    errors, summary = validate_syllabus(mutated, schema, catalog)
    assert summary["ok"] is False
    assert any("Cycle detected in prerequisites" in e for e in errors)


def test_negative_mutation_catalog_kp_cycle_and_english_mismatch_fail_validation(syllabus_bundle):
    """Mutation guard (#793): KP prerequisite cycle or english category/domain mismatch in catalog must fail."""
    data, schema, catalog = syllabus_bundle
    # 1. KP DAG cycle
    cat_cycle = copy.deepcopy(catalog)
    k0 = cat_cycle["knowledge_points"][0]["id"]
    k1 = cat_cycle["knowledge_points"][1]["id"]
    cat_cycle["knowledge_points"][0].setdefault("prerequisites", []).append(k1)
    cat_cycle["knowledge_points"][1].setdefault("prerequisites", []).append(k0)
    errs_c, sum_c = validate_syllabus(data, schema, cat_cycle)
    assert sum_c["ok"] is False
    assert sum_c["catalog_kp_dag_ok"] is False
    assert any("Cycle detected in KP prerequisites" in e for e in errs_c)

    # 2. English category/domain mismatch
    cat_en = copy.deepcopy(catalog)
    en_kp = next(kp for kp in cat_en["knowledge_points"] if kp["category"] == "english")
    en_kp["domain"] = "math"
    errs_e, sum_e = validate_syllabus(data, schema, cat_en)
    assert sum_e["ok"] is False
    assert any("Domain mismatch for category 'english'" in e for e in errs_e)

    # 3. Module missing KP mapping
    mod_empty = copy.deepcopy(data)
    mod_empty["modules"][2]["existing_catalog_kp_ids"] = []
    errs_m, sum_m = validate_syllabus(mod_empty, schema, catalog)
    assert sum_m["ok"] is False
    assert any("no mapped catalog KP IDs" in e for e in errs_m)


def test_markdown_master_syllabus_doc_exists_and_matches_core_sections():
    """Verify docs/curriculum/k-to-g5-master-syllabus.md exists and contains all required syllabus sections."""
    doc_path = Path(__file__).resolve().parents[2] / "docs/curriculum/k-to-g5-master-syllabus.md"
    assert doc_path.exists(), f"Missing syllabus doc: {doc_path}"
    text = doc_path.read_text(encoding="utf-8")
    for heading in [
        "权威课标与高端教培机构调研综述",
        "幼儿园至小学五年级（K–G5）分学段综合教学大纲",
        "启蒙岛现有课程全量盘点与 K–G5 缺口矩阵",
        "下一批补齐游戏可执行立项清单（P0 / P1 / P2）",
        "#791",
        "#792",
    ]:
        assert heading in text, f"Master syllabus doc missing expected section/reference: {heading}"
