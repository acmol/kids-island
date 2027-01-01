"""Frontend E2E 确定性均衡分片与 JUnit 汇总工具（目标 #849）。

职责：
1. 动态发现 `frontend_tests/test_*.py` 全部 E2E 测试文件（绝不使用易过时的静态白名单）；
2. 基于实测 CI 耗时权重（新文件按文件大小回退估时）使用确定性 LPT（Longest Processing Time）
   贪心算法分配到 N 个分片，确保各分片负载均衡、零漏跑、零重复；
3. 提供 `--verify` 覆盖率校验、`--shard` 输出本分片文件清单、`--plan` 查看分配明细；
4. 提供 `--summarize-junit` 汇总全部分片的 JUnit XML 报告，核验分片齐全与零失败并输出 Markdown 汇总表。
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TESTS_DIR = REPO_ROOT / "frontend_tests"

# 基线实测耗时（秒），采自 PR #48 Run 51615953173（Job 159539577243，串行总计 1316.76s）。
# 仅用于负载均衡排序权重；文件发现始终动态扫描磁盘，未列入的新文件自动按文件大小估时纳入。
BASELINE_WEIGHTS_SEC: dict[str, float] = {
    "test_arithmetic_games.py": 62.8,
    "test_block_maze_levels.py": 162.4,
    "test_block_maze_nested_and_edit.py": 31.4,
    "test_english_phonics_e2e.py": 68.6,
    "test_english_reader_e2e.py": 12.9,
    "test_game_finish_notify_e2e.py": 7.0,
    "test_goal700_science_and_ai_theater.py": 28.8,
    "test_goal714_star_incentives_e2e.py": 9.1,
    "test_goal720_emergency_e2e.py": 23.7,
    "test_goal745_hanzi_guide_and_voice_gate.py": 40.3,
    "test_goal812_voice_sdk_error_status.py": 5.4,
    "test_goal821_audio_arbiter.py": 5.8,
    "test_goal837_mobile_voice_permission_guard.py": 4.5,
    # 目标 #1069：全关卡纯用户点击/拖拽自动化通关回归套件（875 关 / 932 子关，本地 3-worker 实测耗时）
    "test_goal1069_all_levels_chinese_lang.py": 620.0,
    "test_goal1069_all_levels_hanzi_grade_1.py": 1150.0,
    "test_goal1069_all_levels_hanzi_grade_2.py": 1180.0,
    "test_goal1069_all_levels_hanzi_grade_3.py": 980.0,
    "test_goal1069_all_levels_science_ai.py": 306.5,
    "test_goal1069_all_levels_block_maze.py": 300.0,
    "test_goal1069_all_levels_math_g35.py": 299.3,
    "test_goal1069_all_levels_hanzi_grade_4.py": 840.0,
    "test_goal1069_all_levels_math_core.py": 230.2,
    "test_goal1069_all_levels_english.py": 129.2,
    "test_goal1152_hanzi_full_coverage_e2e.py": 100.0,
    "test_hanzi_grades_e2e.py": 115.0,
    "test_hanzi_magic_e2e.py": 60.0,
    "test_idiom_vocab_arena_e2e.py": 32.6,
    "test_knowledge_meta_e2e.py": 4.0,
    "test_lazy_loading_1mbps_e2e.py": 42.9,
    "test_life_math_studio_e2e.py": 34.0,
    "test_math_lab_g35_e2e.py": 23.1,
    "test_pattern_strip.py": 37.2,
    "test_pinyin_system_e2e.py": 68.8,
    "test_place_value_100_e2e.py": 67.8,
    "test_poetry_garden_e2e.py": 16.5,
    "test_reading_detective_e2e.py": 18.7,
    "test_sentence_builder_e2e.py": 22.8,
    "test_speak_quest_voice_agent.py": 22.7,
    "test_speak_quest_voice_routing.py": 24.4,
    "test_stage2_e2e.py": 59.9,
    "test_stage3_templates.py": 140.5,
    "test_stage3_testenv.py": 0.5,
    "test_stage4_curriculum.py": 35.9,
    "test_stage4_live.py": 0.5,
    "test_stage5_bridge_e2e.py": 13.0,
    "test_stage5_live.py": 0.5,
    "test_stage6_polish_e2e.py": 15.6,
    "test_testenv_live.py": 0.5,
    "test_visual_count_e2e.py": 33.0,
    "test_voice_call_mute_regular_tts.py": 10.9,
    "test_word_problem_atelier_e2e.py": 26.0,
}


def discover_e2e_files(tests_dir: Path = DEFAULT_TESTS_DIR) -> list[Path]:
    """动态发现所有 `test_*.py` E2E 测试文件（按文件名稳定排序）。"""
    if not tests_dir.is_dir():
        raise FileNotFoundError(f"E2E 测试目录不存在：{tests_dir}")
    return sorted(p.resolve() for p in tests_dir.glob("test_*.py") if p.is_file())


def estimate_weight(path: Path, weights: dict[str, float] | None = None) -> float:
    """估算单个 E2E 文件的权重（秒）；未命中基线表的新文件按字节大小自动估时。"""
    table = BASELINE_WEIGHTS_SEC if weights is None else weights
    if path.name in table:
        return max(float(table[path.name]), 0.1)
    size_bytes = path.stat().st_size if path.exists() else 12000
    return max(15.0, round(size_bytes / 600.0, 1))


def plan_shards(
    files: list[Path],
    total_shards: int,
    weights: dict[str, float] | None = None,
) -> list[list[Path]]:
    """使用确定性 LPT 贪心算法将测试文件均衡分配到 `total_shards` 个分片。"""
    if total_shards < 1:
        raise ValueError(f"total_shards 必须 >= 1，实际：{total_shards}")
    buckets: list[list[Path]] = [[] for _ in range(total_shards)]
    loads: list[float] = [0.0 for _ in range(total_shards)]

    ordered = sorted(files, key=lambda p: (-estimate_weight(p, weights), p.name))
    for fpath in ordered:
        idx = min(range(total_shards), key=lambda i: (loads[i], len(buckets[i]), i))
        buckets[idx].append(fpath)
        loads[idx] += estimate_weight(fpath, weights)

    for bucket in buckets:
        bucket.sort(key=lambda p: p.name)
    return buckets


def verify_shard_coverage(files: list[Path], shards: list[list[Path]]) -> None:
    """严格校验分片结果对全量 E2E 文件实现 100% 无遗漏、无重复、无越界覆盖。"""
    if not shards:
        raise ValueError("分片列表不能为空")
    expected_set = {p.resolve() for p in files}
    seen: set[Path] = set()
    duplicates: list[str] = []

    for shard_idx, bucket in enumerate(shards, start=1):
        if len(files) >= len(shards) and not bucket:
            raise ValueError(f"分片 {shard_idx} 为空，负载分配异常")
        for item in bucket:
            resolved = item.resolve()
            if resolved in seen:
                duplicates.append(resolved.name)
            seen.add(resolved)

    missing = sorted(p.name for p in (expected_set - seen))
    extra = sorted(p.name for p in (seen - expected_set))

    errors: list[str] = []
    if missing:
        errors.append(f"漏跑文件({len(missing)}): {', '.join(missing)}")
    if duplicates:
        errors.append(f"重复文件({len(duplicates)}): {', '.join(sorted(set(duplicates)))}")
    if extra:
        errors.append(f"未知文件({len(extra)}): {', '.join(extra)}")
    if errors:
        raise ValueError("E2E 分片覆盖率校验失败：" + "；".join(errors))


def select_shard_files(
    tests_dir: Path = DEFAULT_TESTS_DIR,
    shard_index: int = 1,
    shard_total: int = 1,
    weights: dict[str, float] | None = None,
) -> list[Path]:
    """返回第 `shard_index`（1-based）个分片的文件列表，并在返回前强制执行覆盖率校验。"""
    if shard_total < 1:
        raise ValueError(f"shard_total 必须 >= 1，实际：{shard_total}")
    if not (1 <= shard_index <= shard_total):
        raise ValueError(f"shard_index 必须在 1..{shard_total} 之间，实际：{shard_index}")
    files = discover_e2e_files(tests_dir)
    shards = plan_shards(files, shard_total, weights=weights)
    verify_shard_coverage(files, shards)
    return shards[shard_index - 1]


def _parse_junit_file(xml_path: Path) -> dict[str, float | int]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    suites = list(root.findall("testsuite")) if root.tag == "testsuites" else [root]
    tests = skipped = failures = errors = 0
    elapsed = 0.0
    for suite in suites:
        tests += int(suite.attrib.get("tests", 0))
        skipped += int(suite.attrib.get("skipped", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        elapsed += float(suite.attrib.get("time", 0.0))
    passed = max(0, tests - skipped - failures - errors)
    return {
        "tests": tests,
        "passed": passed,
        "skipped": skipped,
        "failures": failures,
        "errors": errors,
        "time": round(elapsed, 2),
    }


def summarize_junit_dir(
    root_dir: Path,
    expected_shards: int,
    min_expected_tests: int = 114,
    step_summary_path: Path | None = None,
) -> dict:
    """汇总所有分片 JUnit XML 并执行完整性与零失败门禁检查。"""
    if expected_shards < 1:
        raise ValueError(f"expected_shards 必须 >= 1，实际：{expected_shards}")
    xml_by_shard: dict[int, Path] = {}
    pat = re.compile(r"junit-shard-(\d+)\.xml$")
    for p in sorted(root_dir.rglob("junit-shard-*.xml")):
        m = pat.search(p.name)
        if m:
            xml_by_shard[int(m.group(1))] = p

    missing_shards = [i for i in range(1, expected_shards + 1) if i not in xml_by_shard]
    if missing_shards:
        raise ValueError(f"缺少分片 JUnit 报告：{missing_shards}（目录：{root_dir}）")

    per_shard: list[dict] = []
    totals = {"tests": 0, "passed": 0, "skipped": 0, "failures": 0, "errors": 0, "sum_time": 0.0, "max_time": 0.0}
    for idx in range(1, expected_shards + 1):
        stats = _parse_junit_file(xml_by_shard[idx])
        stats["shard"] = idx
        per_shard.append(stats)
        totals["tests"] += int(stats["tests"])
        totals["passed"] += int(stats["passed"])
        totals["skipped"] += int(stats["skipped"])
        totals["failures"] += int(stats["failures"])
        totals["errors"] += int(stats["errors"])
        totals["sum_time"] = round(totals["sum_time"] + float(stats["time"]), 2)
        totals["max_time"] = round(max(totals["max_time"], float(stats["time"])), 2)

    lines = [
        "### Frontend E2E 分片执行汇总",
        "",
        "| 分片 | 总收集项 | Passed | Skipped | Failures | Errors | Pytest 耗时 (s) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in per_shard:
        lines.append(
            f"| Shard {row['shard']}/{expected_shards} | {row['tests']} | {row['passed']} | "
            f"{row['skipped']} | {row['failures']} | {row['errors']} | {row['time']:.2f} |"
        )
    lines.append(
        f"| **合计 / 关键路径** | **{totals['tests']}** | **{totals['passed']}** | "
        f"**{totals['skipped']}** | **{totals['failures']}** | **{totals['errors']}** | "
        f"**max {totals['max_time']:.2f}s (sum {totals['sum_time']:.2f}s)** |"
    )
    markdown = "\n".join(lines) + "\n"

    if step_summary_path is not None:
        step_summary_path.parent.mkdir(parents=True, exist_ok=True)
        with step_summary_path.open("a", encoding="utf-8") as fh:
            fh.write(markdown)

    if totals["tests"] < min_expected_tests:
        raise ValueError(
            f"汇总 E2E 用例数 {totals['tests']} 低于最小门槛 {min_expected_tests}，疑似发生漏跑"
        )
    if totals["failures"] > 0 or totals["errors"] > 0:
        raise ValueError(
            f"E2E 分片存在失败用例：failures={totals['failures']}, errors={totals['errors']}"
        )

    return {"per_shard": per_shard, "totals": totals, "markdown": markdown}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Frontend E2E 均衡分片与 JUnit 汇总工具")
    parser.add_argument("--tests-dir", type=Path, default=DEFAULT_TESTS_DIR, help="E2E 测试目录")
    parser.add_argument("--total", type=int, default=4, help="总分片数")
    parser.add_argument("--shard", type=int, help="输出指定分片（1-based）的文件列表")
    parser.add_argument("--verify", action="store_true", help="校验全部分片 100% 覆盖无漏跑无重复")
    parser.add_argument("--plan", action="store_true", help="打印全部分片分配明细与预估耗时")
    parser.add_argument("--summarize-junit", type=Path, help="汇总指定目录下的 junit-shard-*.xml")
    parser.add_argument("--expected-shards", type=int, default=4, help="期望的分片报告数量")
    parser.add_argument("--min-tests", type=int, default=114, help="最小允许总收集用例数")
    args = parser.parse_args(argv)

    if args.summarize_junit is not None:
        summary_env = os.environ.get("GITHUB_STEP_SUMMARY")
        summary_path = Path(summary_env) if summary_env else None
        result = summarize_junit_dir(
            args.summarize_junit,
            expected_shards=args.expected_shards,
            min_expected_tests=args.min_tests,
            step_summary_path=summary_path,
        )
        print(result["markdown"], end="")
        return 0

    files = discover_e2e_files(args.tests_dir)
    shards = plan_shards(files, args.total)
    verify_shard_coverage(files, shards)

    if args.verify:
        print(f"OK: {len(files)} E2E files covered across {args.total} shards (0 missing, 0 duplicates).")

    if args.plan:
        for idx, bucket in enumerate(shards, start=1):
            est = sum(estimate_weight(p) for p in bucket)
            print(f"Shard {idx}/{args.total}: {len(bucket)} files, est={est:.1f}s")
            for p in bucket:
                print(f"  - {p.name} ({estimate_weight(p):.1f}s)")

    if args.shard is not None:
        chosen = select_shard_files(args.tests_dir, shard_index=args.shard, shard_total=args.total)
        for p in chosen:
            try:
                rel = p.relative_to(REPO_ROOT)
            except ValueError:
                rel = p
            print(rel.as_posix())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
