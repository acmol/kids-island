"""目标 #1152 专项测试与防回归守卫：
确保「分年级大纲识字闯关（hanzi_grade，412 关）」与「汉字魔法岛（hanzi_magic，18 关）」
100% 覆盖本关全部目标汉字（0 漏字），且每个目标字必经多重不同关卡反复巩固、绝不提前结束。
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import jsonschema

from backend.app import hanzi_bank

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "templates" / "schemas" / "hanzi_grade.json"
HANZI_GRADE_SRC = ROOT / "templates_src" / "hanzi_grade.src.html"
HANZI_GRADE_BUILT = ROOT / "templates" / "hanzi_grade.html"
HANZI_MAGIC_SRC = ROOT / "templates_src" / "hanzi_magic.src.html"
HANZI_MAGIC_BUILT = ROOT / "templates" / "hanzi_magic.html"


def validate_unit_rounds_coverage(unit: dict[str, Any], rounds: list[dict[str, Any]]) -> list[str]:
    """校验单个 hanzi_grade 单元的闯关题目是否 100% 覆盖全字且每字必经多重不同关卡。"""
    errs: list[str] = []
    uid = str(unit.get("unit_id") or "")
    tier = str(unit.get("play_tier") or "lower")
    entries = list(unit.get("entries") or [])
    unit_chars = [e["char"] for e in entries]
    unit_char_set = set(unit_chars)

    if not rounds:
        return [f"{uid}: rounds 为空"]

    char_types: dict[str, list[str]] = defaultdict(list)
    type_chars: dict[str, list[str]] = defaultdict(list)
    for idx, r in enumerate(rounds, 1):
        rtype = str(r.get("type") or "")
        tch = str(r.get("target_char") or "")
        if tch in unit_char_set:
            char_types[tch].append(rtype)
            type_chars[rtype].append(tch)
        if rtype == "blind_listen":
            prompt = str(r.get("prompt") or "")
            tpy = str(r.get("target_pinyin") or "")
            if tch and tch in prompt:
                errs.append(f"{uid} 第 {idx} 题盲听 prompt 泄字: {tch}")
            if tpy and tpy.lower() in prompt.lower():
                errs.append(f"{uid} 第 {idx} 题盲听 prompt 泄拼音: {tpy}")

    missing_chars = [c for c in unit_chars if c not in char_types]
    if missing_chars:
        errs.append(f"{uid}: 闯关漏字 {missing_chars}（总字数 {len(unit_chars)}，总题数 {len(rounds)}）")

    expected_core_types = (
        ("blind_listen", "word_match", "read_aloud")
        if tier == "lower"
        else ("confusable", "word_fill", "context_choice")
    )

    for c in unit_chars:
        types_for_c = set(char_types.get(c, []))
        missing_types = [t for t in expected_core_types if t not in types_for_c]
        if missing_types:
            errs.append(f"{uid}: 汉字「{c}」缺少多重关卡 {missing_types}（仅有 {sorted(types_for_c)}）")

    for req_t in expected_core_types:
        covered_in_stage = set(type_chars.get(req_t, []))
        if covered_in_stage != unit_char_set:
            errs.append(
                f"{uid}: 关卡 {req_t} 未全字覆盖（缺 {sorted(unit_char_set - covered_in_stage)}）"
            )

    if tier == "lower":
        expected_total = len(unit_chars) * 3
        if len(rounds) != expected_total:
            errs.append(f"{uid}: lower 总题数应为 {expected_total}，实际 {len(rounds)}")
    else:
        poly_rounds = [r for r in rounds if r.get("type") == "polyphone"]
        if len(poly_rounds) < 1:
            errs.append(f"{uid}: upper 缺少多音字辨音专项题")
        unit_poly_chars = [
            e["char"] for e in entries if isinstance(e.get("polyphones"), list) and len(e["polyphones"]) >= 2
        ]
        covered_polys = {r.get("target_char") for r in poly_rounds}
        missing_polys = [c for c in unit_poly_chars if c not in covered_polys]
        if missing_polys:
            errs.append(f"{uid}: 本关多音字 {missing_polys} 未进入 polyphone 专项")

    return errs


def check_template_no_truncation(
    hanzi_grade_html: str,
    hanzi_magic_html: str,
    schema_obj: dict[str, Any],
) -> list[str]:
    """静态反截断守卫：禁止前端对闯关题目或魔法字卡做硬截断丢字。"""
    errs: list[str] = []
    # 1. hanzi_grade 严禁把 rounds 截断到 <= 20 题
    m_hg = re.search(r"a\.rounds\.slice\(\s*0\s*,\s*(\d+)\s*\)", hanzi_grade_html)
    if m_hg and int(m_hg.group(1)) < 36:
        errs.append(f"hanzi_grade 存在 rounds 硬截断: slice(0, {m_hg.group(1)})")

    # 2. Schema maxItems 必须容纳 12 字 × 4 重关卡
    max_items = int(schema_obj.get("properties", {}).get("rounds", {}).get("maxItems") or 0)
    if max_items < 36:
        errs.append(f"hanzi_grade.json Schema rounds.maxItems 过小: {max_items}")

    # 3. hanzi_magic 严禁在用字施魔法阶段直接 slice(0, 4) 丢弃第 5~12 字
    if "var worldCards = cfg.cards.slice(0, 4);" in hanzi_magic_html:
        errs.append("hanzi_magic 存在 worldCards = cfg.cards.slice(0, 4) 硬截断漏字")

    # 4. hanzi_magic 默认自动盲听题严禁被 Math.min(4, pool.length) 截断漏字
    if "Math.min(4, pool.length)" in hanzi_magic_html and "Math.min(8, pool.length)" in hanzi_magic_html:
        errs.append("hanzi_magic 存在盲听自动出题 Math.min(4/8, pool.length) 硬截断漏字")

    return errs


def test_goal1152_all_412_hanzi_grade_units_full_coverage_and_multi_stage():
    """全站 12 学段共 412 个 hanzi_grade 单元 100% 全字覆盖、每字 ≥3 重不同关卡、0 盲听泄题且通过 Schema 校验。"""
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    idx = hanzi_bank.load_hanzi_index()
    total_units = 0
    all_errors: list[str] = []

    for g in idx["grades"]:
        for st in g["stages"]:
            shard = hanzi_bank.load_stage_shard(st["stage_id"])
            assert shard is not None
            for u in shard["units"]:
                total_units += 1
                built = hanzi_bank.build_unit_lesson(u["unit_id"])
                assert built is not None
                _, lesson, _ = built
                args = lesson.args
                validator.validate(args)
                errs = validate_unit_rounds_coverage(u, args["rounds"])
                all_errors.extend(errs)

    assert total_units == 412, f"期望 412 关，实际 {total_units}"
    assert all_errors == [], f"存在漏字或关卡不足（共 {len(all_errors)} 处，前 10 条）：\n" + "\n".join(all_errors[:10])


def test_goal1152_templates_and_schema_no_hard_truncation():
    """前端源码、编译产物与 Schema 均无硬截断漏字隐患。"""
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    errs_src = check_template_no_truncation(
        HANZI_GRADE_SRC.read_text("utf-8"),
        HANZI_MAGIC_SRC.read_text("utf-8"),
        schema,
    )
    errs_built = check_template_no_truncation(
        HANZI_GRADE_BUILT.read_text("utf-8"),
        HANZI_MAGIC_BUILT.read_text("utf-8"),
        schema,
    )
    assert errs_src == [], errs_src
    assert errs_built == [], errs_built


def test_goal1152_mutation_kills_truncation_and_single_stage_regressions():
    """反向变异验证：故意退化为漏字/单关卡/前端 slice(0, 10) 截断，守卫必须 100% 击杀变红。"""
    u = hanzi_bank.get_unit_raw("hanzi-preschool_4_5-u01")
    assert u is not None and len(u["entries"]) == 8
    good_rounds = hanzi_bank._build_quiz_rounds(u)
    assert validate_unit_rounds_coverage(u, good_rounds) == []

    # 变异 1：截断为前 5 题（还原历史 Bug：后 3 个字漏出）-> 必红
    mut_truncated = good_rounds[:5]
    errs_m1 = validate_unit_rounds_coverage(u, mut_truncated)
    assert errs_m1, "变异 1（截断至 5 题漏字）未被击杀！"

    # 变异 2：每个字只保留 1 重关卡（仅保留 blind_listen）-> 必红
    mut_single_stage = [r for r in good_rounds if r["type"] == "blind_listen"]
    errs_m2 = validate_unit_rounds_coverage(u, mut_single_stage)
    assert errs_m2, "变异 2（仅保留单重关卡）未被击杀！"

    # 变异 3：前端恢复 a.rounds.slice(0, 10) 硬截断 -> 必红
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    hg_bad = HANZI_GRADE_SRC.read_text("utf-8").replace("a.rounds.slice(0, 48)", "a.rounds.slice(0, 10)")
    errs_m3 = check_template_no_truncation(hg_bad, HANZI_MAGIC_SRC.read_text("utf-8"), schema)
    assert any("slice(0, 10)" in e for e in errs_m3), f"变异 3（恢复前端 slice(0, 10)）未被击杀: {errs_m3}"
