#!/usr/bin/env python3
"""Validate data/curriculum/master_syllabus.json against schema and #735 catalog invariants."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_PATH = REPO_ROOT / "data/curriculum/master_syllabus.json"
DEFAULT_SCHEMA_PATH = REPO_ROOT / "data/curriculum/master_syllabus.schema.json"
DEFAULT_CATALOG_PATH = REPO_ROOT / "backend/data/knowledge_catalog.json"

REQUIRED_STAGES = [
    "preschool_3_4",
    "preschool_4_5",
    "preschool_5_6",
    "grade1",
    "grade2",
    "grade3",
    "grade4",
    "grade5",
]
REQUIRED_SUBJECTS = ["chinese", "math_logic", "english", "science_life"]


def validate_syllabus(
    data: dict[str, Any],
    schema: dict[str, Any],
    catalog: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    """Run JSON Schema + semantic/referential/#735 alignment checks.

    Returns (errors, summary).
    """
    errors: list[str] = []

    # 1. JSON Schema Draft 2020-12 validation
    validator = Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        path_str = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"[schema] {path_str}: {err.message}")

    # Stop deep checks if top-level required sections are missing/wrong type
    required_lists = ("sources", "stages", "subjects", "modules", "gap_matrix", "game_roadmap")
    if any(not isinstance(data.get(k), list) for k in required_lists):
        return errors, {"ok": False, "error_count": len(errors)}

    # 2. Stages completeness & strict ordering (K小班 -> G5)
    stage_ids = [s["id"] for s in data["stages"] if isinstance(s, dict) and "id" in s]
    if stage_ids != REQUIRED_STAGES:
        errors.append(
            f"[stages] Expected exact ordered stages {REQUIRED_STAGES}, got {stage_ids}"
        )
    stage_orders = [s.get("order") for s in data["stages"]]
    if stage_orders != list(range(1, len(REQUIRED_STAGES) + 1)):
        errors.append(f"[stages] Stage orders must be 1..8, got {stage_orders}")

    stage_map = {s["id"]: s for s in data["stages"] if "id" in s}

    # 3. Subjects & sub-domains uniqueness
    subject_ids = [s["id"] for s in data["subjects"] if isinstance(s, dict) and "id" in s]
    if subject_ids != REQUIRED_SUBJECTS:
        errors.append(
            f"[subjects] Expected exact subjects {REQUIRED_SUBJECTS}, got {subject_ids}"
        )
    sub_domains_by_subject: dict[str, set[str]] = {}
    for subj in data["subjects"]:
        sd_ids = [sd["id"] for sd in subj.get("sub_domains", [])]
        if len(sd_ids) != len(set(sd_ids)):
            errors.append(f"[subjects] Duplicate sub_domain IDs in {subj['id']}")
        sub_domains_by_subject[subj["id"]] = set(sd_ids)

    # 4. Sources uniqueness
    source_ids = [s["id"] for s in data["sources"] if isinstance(s, dict) and "id" in s]
    if len(source_ids) != len(set(source_ids)):
        errors.append("[sources] Duplicate source IDs detected")
    source_id_set = set(source_ids)

    # 5. Alignment with #735 / #793 knowledge_catalog.json
    meta_align = data.get("meta_alignment", {})
    catalog_stages = [s["id"] for s in catalog.get("stages", [])]
    catalog_categories = [c["id"] for c in catalog.get("categories", [])]
    catalog_category_map = {c["id"]: c for c in catalog.get("categories", [])}
    catalog_kp_map = {kp["id"]: kp for kp in catalog.get("knowledge_points", [])}
    catalog_kp_ids = set(catalog_kp_map.keys())

    if meta_align.get("existing_stage_codes") != catalog_stages:
        errors.append(
            f"[meta_alignment] existing_stage_codes mismatch with catalog: "
            f"{meta_align.get('existing_stage_codes')} != {catalog_stages}"
        )
    if meta_align.get("existing_categories") != catalog_categories:
        errors.append(
            f"[meta_alignment] existing_categories mismatch with catalog: "
            f"{meta_align.get('existing_categories')} != {catalog_categories}"
        )

    # 5b. Validate knowledge_catalog.json internal integrity & KP prerequisite DAG acyclicity
    kp_indegree: dict[str, int] = {kp_id: 0 for kp_id in catalog_kp_map}
    kp_adj: dict[str, list[str]] = {kp_id: [] for kp_id in catalog_kp_map}
    catalog_stage_set = set(catalog_stages)
    for kp_id, kp in catalog_kp_map.items():
        kp_cat = kp.get("category")
        kp_stage = kp.get("stage")
        if kp_cat not in catalog_category_map:
            errors.append(f"[catalog:{kp_id}] Unknown category '{kp_cat}'")
        elif kp.get("domain") != catalog_category_map[kp_cat].get("domain"):
            errors.append(
                f"[catalog:{kp_id}] Domain mismatch for category '{kp_cat}': "
                f"expected '{catalog_category_map[kp_cat].get('domain')}', got '{kp.get('domain')}'"
            )
        if kp_stage not in catalog_stage_set:
            errors.append(f"[catalog:{kp_id}] Unknown stage '{kp_stage}'")
        for pre_kp in kp.get("prerequisites", []):
            if pre_kp == kp_id:
                errors.append(f"[catalog:{kp_id}] Self-referencing KP prerequisite")
            elif pre_kp not in catalog_kp_map:
                errors.append(f"[catalog:{kp_id}] Dangling KP prerequisite '{pre_kp}'")
            else:
                kp_adj[pre_kp].append(kp_id)
                kp_indegree[kp_id] += 1

    kp_queue = deque(k for k, deg in kp_indegree.items() if deg == 0)
    kp_visited = 0
    while kp_queue:
        cur_kp = kp_queue.popleft()
        kp_visited += 1
        for nxt_kp in kp_adj[cur_kp]:
            kp_indegree[nxt_kp] -= 1
            if kp_indegree[nxt_kp] == 0:
                kp_queue.append(nxt_kp)
    catalog_kp_dag_ok = kp_visited == len(catalog_kp_map)
    if not catalog_kp_dag_ok:
        cycle_kps = sorted(k for k, deg in kp_indegree.items() if deg > 0)
        errors.append(f"[catalog] Cycle detected in KP prerequisites: {cycle_kps}")

    allowed_stage_codes = set(meta_align.get("existing_stage_codes", [])) | set(
        meta_align.get("extended_stage_codes", [])
    )
    allowed_categories = set(meta_align.get("existing_categories", [])) | {
        c["id"] for c in meta_align.get("extended_categories", []) if isinstance(c, dict) and "id" in c
    }

    # 6. Modules uniqueness, referential integrity, #735 KP mapping & DAG acyclicity
    module_ids = [m["id"] for m in data["modules"] if isinstance(m, dict) and "id" in m]
    dup_mod_ids = [k for k, v in Counter(module_ids).items() if v > 1]
    if dup_mod_ids:
        errors.append(f"[modules] Duplicate module IDs: {dup_mod_ids}")
    module_map = {m["id"]: m for m in data["modules"] if "id" in m}

    mapped_catalog_kps: list[str] = []
    cells_with_modules: set[tuple[str, str]] = set()

    for m in data["modules"]:
        mid = m.get("id", "<unknown>")
        st_id = m.get("stage_id")
        subj_id = m.get("subject_id")
        sd_id = m.get("sub_domain_id")

        if st_id not in stage_map:
            errors.append(f"[modules:{mid}] Unknown stage_id '{st_id}'")
        else:
            valid_stage_meta = set(stage_map[st_id].get("meta_stage_codes", []))
            for sc in m.get("meta_stage_codes", []):
                if sc not in allowed_stage_codes:
                    errors.append(f"[modules:{mid}] Unknown meta_stage_code '{sc}'")
                if sc not in valid_stage_meta:
                    errors.append(
                        f"[modules:{mid}] meta_stage_code '{sc}' does not belong to stage '{st_id}'"
                    )

        if subj_id not in sub_domains_by_subject:
            errors.append(f"[modules:{mid}] Unknown subject_id '{subj_id}'")
        elif sd_id not in sub_domains_by_subject[subj_id]:
            errors.append(
                f"[modules:{mid}] Unknown sub_domain_id '{sd_id}' for subject '{subj_id}'"
            )

        if m.get("meta_category") not in allowed_categories:
            errors.append(
                f"[modules:{mid}] meta_category '{m.get('meta_category')}' not in allowed categories"
            )

        for src_id in m.get("source_refs", []):
            if src_id not in source_id_set:
                errors.append(f"[modules:{mid}] Dangling source_ref '{src_id}'")

        for pre_id in m.get("prerequisites", []):
            if pre_id not in module_map:
                errors.append(f"[modules:{mid}] Dangling prerequisite '{pre_id}'")
            elif pre_id == mid:
                errors.append(f"[modules:{mid}] Self-referencing prerequisite")

        mod_kps = m.get("existing_catalog_kp_ids", [])
        if not mod_kps:
            errors.append(f"[modules:{mid}] Module has no mapped catalog KP IDs")
        mod_stage_set = set(m.get("meta_stage_codes", []))
        for kp_id in mod_kps:
            if kp_id not in catalog_kp_ids:
                errors.append(
                    f"[modules:{mid}] Dangling existing_catalog_kp_id '{kp_id}' not in knowledge_catalog.json"
                )
            else:
                kp_obj = catalog_kp_map[kp_id]
                if kp_obj.get("stage") not in mod_stage_set:
                    errors.append(
                        f"[modules:{mid}] KP '{kp_id}' stage '{kp_obj.get('stage')}' "
                        f"not in module meta_stage_codes {sorted(mod_stage_set)}"
                    )
            mapped_catalog_kps.append(kp_id)

        if st_id in stage_map and subj_id in sub_domains_by_subject:
            cells_with_modules.add((st_id, subj_id))

    # Every (stage, subject) cell must have at least 1 module
    expected_cells = {(st, su) for st in REQUIRED_STAGES for su in REQUIRED_SUBJECTS}
    missing_cells = sorted(expected_cells - cells_with_modules)
    if missing_cells:
        errors.append(f"[modules] Missing (stage, subject) cells: {missing_cells}")

    # Every existing #735 KP must be mapped exactly once
    unmapped_kps = sorted(catalog_kp_ids - set(mapped_catalog_kps))
    if unmapped_kps:
        errors.append(
            f"[meta_alignment] Unmapped existing #735 catalog KPs ({len(unmapped_kps)}): {unmapped_kps[:10]}"
        )
    dup_kps = sorted(k for k, v in Counter(mapped_catalog_kps).items() if v > 1)
    if dup_kps:
        errors.append(f"[meta_alignment] Duplicate mapped #735 catalog KPs: {dup_kps}")

    # DAG cycle check on module prerequisites (Kahn's algorithm)
    indegree = {mid: 0 for mid in module_map}
    adj: dict[str, list[str]] = {mid: [] for mid in module_map}
    for mid, m in module_map.items():
        for pre in m.get("prerequisites", []):
            if pre in module_map:
                adj[pre].append(mid)
                indegree[mid] += 1
    queue = deque(mid for mid, deg in indegree.items() if deg == 0)
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in adj[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(module_map):
        cycle_nodes = sorted(mid for mid, deg in indegree.items() if deg > 0)
        errors.append(f"[modules] Cycle detected in prerequisites: {cycle_nodes}")

    # 7. Parallel goals module references
    for pg in data.get("scope", {}).get("parallel_goals", []):
        for mid in pg.get("covered_module_ids", []):
            if mid not in module_map:
                errors.append(
                    f"[scope.parallel_goals:{pg.get('goal_ref')}] Dangling module_id '{mid}'"
                )

    # 8. Gap matrix 8x4 completeness and module alignment
    gap_cells: set[tuple[str, str]] = set()
    for cell in data["gap_matrix"]:
        key = (cell.get("stage_id"), cell.get("subject_id"))
        if key in gap_cells:
            errors.append(f"[gap_matrix] Duplicate cell {key}")
        gap_cells.add(key)
        for mid in cell.get("module_ids", []):
            if mid not in module_map:
                errors.append(f"[gap_matrix:{key}] Dangling module_id '{mid}'")
            else:
                mod = module_map[mid]
                if (mod["stage_id"], mod["subject_id"]) != key:
                    errors.append(
                        f"[gap_matrix:{key}] Module '{mid}' belongs to "
                        f"({mod['stage_id']}, {mod['subject_id']})"
                    )
    missing_gap_cells = sorted(expected_cells - gap_cells)
    if missing_gap_cells:
        errors.append(f"[gap_matrix] Missing cells: {missing_gap_cells}")

    # 9. Game roadmap integrity, P0/P1/P2 coverage & reference checks
    roadmap_ids = [g["id"] for g in data["game_roadmap"] if isinstance(g, dict) and "id" in g]
    if len(roadmap_ids) != len(set(roadmap_ids)):
        errors.append("[game_roadmap] Duplicate roadmap item IDs")
    roadmap_id_set = set(roadmap_ids)
    parallel_refs = {pg["goal_ref"] for pg in data.get("scope", {}).get("parallel_goals", [])}
    valid_dep_refs = roadmap_id_set | parallel_refs | {data.get("goal_ref", "#790")}

    priorities_seen = set()
    for item in data["game_roadmap"]:
        gid = item.get("id", "<unknown>")
        priorities_seen.add(item.get("priority"))
        for sid in item.get("stage_ids", []):
            if sid not in stage_map:
                errors.append(f"[game_roadmap:{gid}] Unknown stage_id '{sid}'")
        for mid in item.get("module_ids", []):
            if mid not in module_map:
                errors.append(f"[game_roadmap:{gid}] Dangling module_id '{mid}'")
        for dep in item.get("dependencies", []):
            if dep not in valid_dep_refs:
                errors.append(f"[game_roadmap:{gid}] Unknown dependency '{dep}'")
    if priorities_seen != {"P0", "P1", "P2"}:
        errors.append(f"[game_roadmap] Expected P0, P1, P2 priorities, got {sorted(priorities_seen)}")

    # 10. Current inventory sanity vs catalog
    inv = data.get("current_inventory", {})
    if inv.get("existing_catalog_kp_total") != len(catalog_kp_ids):
        errors.append(
            f"[current_inventory] existing_catalog_kp_total={inv.get('existing_catalog_kp_total')} "
            f"!= actual catalog count {len(catalog_kp_ids)}"
        )

    modules_mapped_count = sum(1 for m in data["modules"] if m.get("existing_catalog_kp_ids"))
    summary = {
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "sources_count": len(source_ids),
        "stages_count": len(stage_ids),
        "catalog_stages_count": len(catalog_stages),
        "catalog_categories_count": len(catalog_categories),
        "subjects_count": len(subject_ids),
        "modules_count": len(module_ids),
        "modules_mapped": f"{modules_mapped_count}/{len(module_ids)}",
        "mapped_existing_kps": f"{len(set(mapped_catalog_kps))}/{len(catalog_kp_ids)}",
        "catalog_kp_dag_ok": catalog_kp_dag_ok,
        "gap_matrix_cells": len(gap_cells),
        "gap_status_breakdown": dict(Counter(c["status"] for c in data["gap_matrix"])),
        "roadmap_count": len(roadmap_ids),
        "roadmap_priority_breakdown": dict(Counter(g["priority"] for g in data["game_roadmap"])),
    }
    return errors, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Kids Island K-G5 master syllabus.")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_PATH)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG_PATH)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    data = json.loads(args.data.read_text(encoding="utf-8"))
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))

    errors, summary = validate_syllabus(data, schema, catalog)
    if args.as_json:
        print(json.dumps({"ok": len(errors) == 0, "summary": summary, "errors": errors}, ensure_ascii=False, indent=2))
    else:
        print(f"=== K–G5 综合教学大纲校验结果: {'PASS' if not errors else 'FAIL'} ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        if errors:
            print("\nErrors:")
            for e in errors:
                print(f"  - {e}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
