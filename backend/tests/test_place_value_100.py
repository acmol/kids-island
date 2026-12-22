"""目标 #795 100 以内数感进退位与竖式小棒工坊（G-P0-03）后端专项单测。

覆盖：
1. count_bond JSON Schema 合法性与 100% 向后兼容全站既有 count_bond 关卡（含 arithmetic.json / island / age-4-5）；
2. 新增 place_value_100.json（Week 17–20，14 节 G1–G2 分级关卡）Schema、数学算理、唯一解竖式谜与 #735 Meta 完整性；
3. 非法参数反向拒绝（place_value 缺 target/left、vertical_add/sub 越界、vertical_puzzle 缺 blanks/c、未知字段）；
4. 权威知识点 math.add_sub_within_100 覆盖率补齐、#737 catalog?view=summary 零泄漏与静态直访 404 安全拦截；
5. 模板源码与构建产物一致性、零引用 1.5MB 全量 TTF、与并行模块（arithmetic.json / knowledge_catalog.json）零冲突校验。
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import jsonschema
import pytest

from backend.app.courses import CourseStore
from backend.app.knowledge import compute_coverage, load_knowledge_catalog, validate_meta_against_catalog
from tools.build_templates import build_all

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_FILE = ROOT / "templates" / "schemas" / "count_bond.json"
PV_WEEK_FILE = ROOT / "courses" / "island" / "weeks" / "place_value_100.json"
ARITH_WEEK_FILE = ROOT / "courses" / "island" / "weeks" / "arithmetic.json"


def _load_schema() -> dict:
    return json.loads(SCHEMA_FILE.read_text("utf-8"))


def _solve_mystery_solutions(op: str, a: int, b: int, blanks: list[str]) -> list[tuple[int, int, int]]:
    """穷举 0..9 验证趣味竖式谜在两位数规范范围内是否具有唯一解。"""
    ans = a + b if op == "+" else a - b
    base = {
        "a_tens": a // 10 if a >= 10 else 0,
        "a_ones": a % 10,
        "b_tens": b // 10 if b >= 10 else 0,
        "b_ones": b % 10,
        "ans_tens": ans // 10 if ans >= 10 else 0,
        "ans_ones": ans % 10,
    }
    sols: list[tuple[int, int, int]] = []
    for combo in itertools.product(range(10), repeat=len(blanks)):
        cand = dict(base)
        for k, v in zip(blanks, combo):
            cand[k] = v
        if "a_tens" in blanks and a >= 10 and cand["a_tens"] == 0:
            continue
        if "b_tens" in blanks and b >= 10 and cand["b_tens"] == 0:
            continue
        if "ans_tens" in blanks and ans >= 10 and cand["ans_tens"] == 0:
            continue
        ua = cand["a_tens"] * 10 + cand["a_ones"]
        ub = cand["b_tens"] * 10 + cand["b_ones"]
        uans = cand["ans_tens"] * 10 + cand["ans_ones"]
        calc = ua + ub if op == "+" else ua - ub
        if calc == uans:
            sols.append((ua, ub, uans))
    return sols


def test_schema_valid_and_backward_compatible_with_all_existing_count_bond_lessons():
    """新版 count_bond Schema 本身合法，且全站所有既有 count_bond 关卡 100% 通过校验。"""
    schema = _load_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    store = CourseStore(ROOT / "courses")
    assert not store.invalid, f"存在无效课程包: {store.invalid}"

    checked_existing = 0
    checked_new = 0
    for lp in store.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.template != "count_bond":
                    continue
                jsonschema.validate(les.args, schema)
                if les.id.startswith("pv100-"):
                    checked_new += 1
                else:
                    checked_existing += 1

    assert checked_existing >= 37, f"既有 count_bond 关卡数异常: {checked_existing}"
    assert checked_new == 14, f"新增 pv100 关卡数期望 14，实际 {checked_new}"
    # 确认 arithmetic.json 保持原样 6 周 28 关零破坏
    arith_weeks = json.loads(ARITH_WEEK_FILE.read_text("utf-8"))["weeks"]
    assert len(arith_weeks) == 6
    assert sum(len(w["lessons"]) for w in arith_weeks) == 28


def test_place_value_100_pack_math_integrity_unique_puzzles_and_meta():
    """校验 14 节 G1-G2 新关卡的数学算理、进退位覆盖、竖式谜唯一解与 #735 Meta。"""
    schema = _load_schema()
    cat = load_knowledge_catalog()
    data = json.loads(PV_WEEK_FILE.read_text("utf-8"))
    weeks = data["weeks"]
    assert [w["week"] for w in weeks] == [17, 18, 19, 20]

    lessons = [les for w in weeks for les in w["lessons"]]
    assert len(lessons) == 14

    modes_seen: set[str] = set()
    has_carry = has_borrow = has_ten_zero_borrow = has_mystery = has_chain = False

    for les in lessons:
        assert les["id"].startswith("pv100-")
        assert les["domain"] == "math" and les["kind"] == "template" and les["template"] == "count_bond"
        jsonschema.validate(les["args"], schema)

        # #735 Meta 校验
        from backend.app.knowledge import LessonMeta

        meta = LessonMeta.model_validate(les["meta"])
        errs = validate_meta_against_catalog(meta, cat)
        assert not errs, f"{les['id']} meta 非法: {errs}"
        assert len(meta.knowledge_points) >= 2

        for r in les["args"]["rounds"]:
            t = r["type"]
            if t == "place_value":
                modes_seen.add(f"place_value:{r['mode']}")
                if r["mode"] == "read":
                    assert r["target"] in r["choices"], (les["id"], r)
                elif r["mode"] == "compare":
                    assert 1 <= r["left"] <= 99 and 1 <= r["right"] <= 99
                else:
                    assert 1 <= r["target"] <= 99
            elif t == "vertical_add":
                modes_seen.add("vertical_add")
                ans = r["a"] + r["b"]
                assert 2 <= ans <= 99, (les["id"], r)
                if r.get("input_mode") == "choices":
                    assert ans in r["choices"], (les["id"], r)
                if (r["a"] % 10) + (r["b"] % 10) >= 10:
                    has_carry = True
            elif t == "vertical_sub":
                modes_seen.add("vertical_sub")
                assert r["a"] > r["b"], (les["id"], r)
                ans = r["a"] - r["b"]
                if r.get("input_mode") == "choices":
                    assert ans in r["choices"], (les["id"], r)
                if (r["a"] % 10) < (r["b"] % 10):
                    has_borrow = True
                    if r["a"] % 10 == 0:
                        has_ten_zero_borrow = True
            elif t == "vertical_puzzle":
                modes_seen.add(f"vertical_puzzle:{r['mode']}")
                if r["mode"] == "chain":
                    has_chain = True
                    mid = r["a"] + r["b"] if r["op1"] == "+" else r["a"] - r["b"]
                    assert 0 <= mid <= 99, (les["id"], r)
                    ans = mid + r["c"] if r["op2"] == "+" else mid - r["c"]
                    assert 0 <= ans <= 99, (les["id"], r)
                else:
                    has_mystery = True
                    sols = _solve_mystery_solutions(r["op"], r["a"], r["b"], r["blanks"])
                    ans = r["a"] + r["b"] if r["op"] == "+" else r["a"] - r["b"]
                    assert sols == [(r["a"], r["b"], ans)], f"{les['id']} 竖式谜非唯一解: {sols}"
            else:
                pytest.fail(f"意外的回合类型: {t}")

    assert {
        "place_value:build",
        "place_value:read",
        "place_value:compare",
        "vertical_add",
        "vertical_sub",
        "vertical_puzzle:chain",
        "vertical_puzzle:mystery",
    } <= modes_seen
    assert has_carry and has_borrow and has_ten_zero_borrow and has_mystery and has_chain


@pytest.mark.parametrize(
    "bad_round",
    [
        {"type": "place_value", "mode": "build"},  # 缺 target
        {"type": "place_value", "mode": "read", "target": 100},  # 超出 99
        {"type": "place_value", "mode": "compare", "left": 25},  # 缺 right
        {"type": "place_value", "mode": "unknown", "target": 20},  # 非法 mode
        {"type": "vertical_add", "a": 0, "b": 15},  # a 下界越界
        {"type": "vertical_add", "a": 25, "b": 15, "input_mode": "voice_only"},  # 非法 input_mode
        {"type": "vertical_add", "a": 25, "b": 15, "extra_field": 1},  # 多余字段
        {"type": "vertical_sub", "a": 1, "b": 1},  # a 下界越界
        {"type": "vertical_puzzle", "mode": "mystery", "op": "+", "a": 27, "b": 36},  # 缺 blanks
        {"type": "vertical_puzzle", "mode": "mystery", "op": "*", "a": 27, "b": 36, "blanks": ["a_ones"]},  # 非法 op
        {"type": "vertical_puzzle", "mode": "chain", "a": 24, "op1": "+", "b": 18, "op2": "+"},  # 缺 c
    ],
)
def test_schema_rejects_invalid_place_value_and_vertical_args(bad_round):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"rounds": [bad_round]}, _load_schema())


def test_kp_coverage_catalog_summary_and_static_security(client):
    """验证 math.add_sub_within_100 已补齐、summary 目录不泄大字段、静态直访 JSON 返回 404。"""
    store = CourseStore(ROOT / "courses")
    cov = compute_coverage(store)
    math_cat = next(c for c in cov["by_category"] if c["category"] == "math")
    missing_ids = {p["id"] for p in math_cat["missing_points"]}
    assert "math.add_sub_within_100" not in missing_ids
    assert cov["summary"]["total_lessons"] >= 149
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]

    # #737 catalog summary 轻量化不泄漏 args，且包含全部 14 节 pv100 关
    r_sum = client.get("/api/courses/island/catalog?view=summary")
    assert r_sum.status_code == 200
    pv_lessons = [
        les
        for w in r_sum.json()["weeks"]
        for les in w["lessons"]
        if les["id"].startswith("pv100-")
    ]
    assert len(pv_lessons) == 14
    for les in pv_lessons:
        assert "args" not in les and "subtitle" not in les

    # 静态直访 weeks JSON 必须返回 404 防泄露
    assert client.get("/courses/island/weeks/place_value_100.json").status_code == 404

    # 模板源码与产物同步且不含全量 TTF
    built = build_all()
    assert (ROOT / "templates" / "count_bond.html").read_text("utf-8") == built["count_bond"]
    assert "ZCOOLKuaiLe-Regular.ttf" not in built["count_bond"]
