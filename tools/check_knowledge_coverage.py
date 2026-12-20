#!/usr/bin/env python3
"""启蒙岛全站关卡 Meta 完整性校验与权威大纲知识点/识字覆盖度 CLI 诊断工具。

用法：
  python tools/check_knowledge_coverage.py
  python tools/check_knowledge_coverage.py --json
  python tools/check_knowledge_coverage.py --pack island
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.courses import CourseStore  # noqa: E402
from backend.app.knowledge import (  # noqa: E402
    compute_coverage,
    load_knowledge_catalog,
    validate_meta_against_catalog,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate lesson meta and print knowledge coverage report")
    parser.add_argument("--courses-dir", default=str(ROOT / "courses"))
    parser.add_argument("--pack", default=None, help="Filter by pack_id")
    parser.add_argument("--include-sample", action="store_true")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    store = CourseStore(Path(args.courses_dir))
    cat = load_knowledge_catalog()
    packs = store.packs()

    errors: list[str] = []
    if store.invalid:
        for pk, msg in store.invalid.items():
            errors.append(f"课程包 {pk} 加载失败: {msg}")

    for lp in packs:
        if args.pack and lp.pack.pack_id != args.pack:
            continue
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.meta is None:
                    errors.append(f"{lp.pack.pack_id}/{les.id}: 缺少 meta")
                    continue
                for err in validate_meta_against_catalog(les.meta, cat):
                    errors.append(f"{lp.pack.pack_id}/{les.id}: {err}")

    cov = compute_coverage(
        store,
        catalog=cat,
        pack_id=args.pack,
        include_sample=args.include_sample,
    )

    if args.json:
        print(json.dumps({"ok": not errors, "errors": errors, "coverage": cov}, ensure_ascii=False, indent=2))
    else:
        s = cov["summary"]
        print(f"=== 启蒙岛知识点与权威大纲覆盖度报告（scope={cov['scope']['pack_id']}）===")
        print(
            f"关卡数: {s['total_lessons']} | 含Meta: {s['lessons_with_meta']} ({s['meta_coverage_pct']}%) | "
            f"多知识点关: {s['multi_kp_lessons']}"
        )
        print(
            f"权威知识点: {s['covered_knowledge_points']}/{s['total_knowledge_points']} "
            f"({s['coverage_pct']}%) | 未覆盖: {s['uncovered_count']} | 薄弱(仅1关): {s['weak_count']}"
        )
        print("\n[分学科覆盖率]")
        for c in cov["by_category"]:
            print(
                f"  - {c['name']} ({c['category']}): {c['covered']}/{c['total']} ({c['coverage_pct']}%) | "
                f"关卡数={c['lesson_count']} | 缺口={c['uncovered']}"
            )
        print("\n[分学段/年级覆盖率]")
        for st in cov["by_stage"]:
            print(
                f"  - {st['name']} ({st['stage']}): {st['covered']}/{st['total']} ({st['coverage_pct']}%) | "
                f"关卡数={st['lesson_count']} | 缺口={st['uncovered']}"
            )
        print("\n[分阶段权威识字表覆盖率]")
        hz = cov["hanzi_coverage"]
        print(
            f"  - 全站唯一覆盖汉字: {hz['total_unique_covered_chars']} | "
            f"一二年级课标1600字累计覆盖: {hz['grade1_2_unique_covered']}/{hz['grade1_2_unique_target']} "
            f"({hz['grade1_2_coverage_pct']}%)"
        )
        for hs in hz["stages"]:
            print(
                f"  - {hs['name']}: {hs['covered_count']}/{hs['target_count']} ({hs['coverage_pct']}%) | "
                f"缺失 {hs['missing_count']} 字"
            )
        if errors:
            print(f"\n[校验错误 ({len(errors)})]")
            for e in errors:
                print(f"  * {e}")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
