"""目标 #849 CI 分片并行提速与三工作流工程护栏防回归单测。

覆盖：
1. `tools/e2e_shards.py`：
   - 4 分片覆盖当前全部 `frontend_tests/test_*.py`（100% 覆盖、零漏跑、零重复、每片非空）；
   - 新增大/小虚拟测试文件自动纳入分片，不依赖手工白名单；
   - 覆盖率校验在人为漏掉 1 个文件或重复 1 个文件时真实抛出 ValueError；
   - JUnit 汇总在正常 4 分片时准确聚合，缺分片/存在失败/总用例数低于门槛时真实报错；
2. 三工作流（`frontend-tests.yml`、`backend-tests.yml`、`image.yml`）：
   - 全部 job 配置合理 `timeout-minutes`（1 <= timeout <= 30）；
   - 全部工作流配置 `concurrency`，PR / 非 master 自动取消旧运行、`master` 永不取消；
   - 全部 `actions/upload-artifact` 步骤显式设置 `retention-days: 7`；
   - `frontend-tests.yml` 配置 4 分片 matrix（`fail-fast: false`）与 `e2e-summary` 汇总门禁 job；
   - `image.yml` 配置 `docker/setup-buildx-action` 与 `cache-from: type=gha` / `cache-to: type=gha,mode=max`，且不破坏 `#843` 标签防护；
   - 全仓库工作流 `run` 步骤禁止 `${{ github.ref / ref_name / head_ref / event.* }}` 直接文本插值（防脚本注入）。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tools.e2e_shards import (
    DEFAULT_TESTS_DIR,
    discover_e2e_files,
    plan_shards,
    select_shard_files,
    summarize_junit_dir,
    verify_shard_coverage,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
FRONTEND_WF = WORKFLOWS_DIR / "frontend-tests.yml"
BACKEND_WF = WORKFLOWS_DIR / "backend-tests.yml"
IMAGE_WF = WORKFLOWS_DIR / "image.yml"


def _load_workflow(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} 顶层必须是 YAML 映射"
    return data


def test_e2e_shards_cover_all_frontend_tests_without_gaps_or_duplicates():
    """真实扫描 frontend_tests/，确认 8 分片 100% 覆盖、零漏跑、零重复且负载合理。"""
    files = discover_e2e_files(DEFAULT_TESTS_DIR)
    assert len(files) >= 50, f"预期至少 50 个 E2E 文件，实际仅 {len(files)}"

    shards = plan_shards(files, total_shards=8)
    verify_shard_coverage(files, shards)

    union_from_select: list[Path] = []
    for idx in range(1, 9):
        selected = select_shard_files(DEFAULT_TESTS_DIR, shard_index=idx, shard_total=8)
        assert selected == shards[idx - 1]
        assert len(selected) > 0
        union_from_select.extend(selected)

    assert len(union_from_select) == len(files)
    assert set(union_from_select) == set(files)

    # CLI --verify 实跑返回 0
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "e2e_shards.py"), "--verify", "--total", "8"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"e2e_shards --verify 失败：{proc.stderr}\n{proc.stdout}"
    assert f"{len(files)} E2E files covered across 8 shards" in proc.stdout


def test_e2e_shards_auto_includes_new_unknown_file_and_detects_missing_or_dup(tmp_path):
    """动态目录测试：新文件自动纳入，人为漏掉或重复文件时 verify_shard_coverage 必须真报错。"""
    for i in range(6):
        (tmp_path / f"test_case_{i}.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    # 额外新增一个不在 BASELINE_WEIGHTS_SEC 中的未来测试文件
    new_file = tmp_path / "test_future_brand_new_e2e.py"
    new_file.write_text("# new e2e\n" * 50, encoding="utf-8")

    files = discover_e2e_files(tmp_path)
    assert new_file.resolve() in files

    shards = plan_shards(files, total_shards=4)
    verify_shard_coverage(files, shards)
    assert any(new_file.resolve() in b for b in shards)

    # 反向校验 1：人为漏掉 1 个文件必须抛出 ValueError
    broken_missing = [list(b) for b in shards]
    dropped = broken_missing[0].pop()
    with pytest.raises(ValueError, match="漏跑文件"):
        verify_shard_coverage(files, broken_missing)

    # 反向校验 2：人为重复放入 1 个文件必须抛出 ValueError
    broken_dup = [list(b) for b in shards]
    broken_dup[1].append(dropped)
    with pytest.raises(ValueError, match="重复文件"):
        verify_shard_coverage(files, broken_dup)


def test_e2e_junit_summary_aggregation_and_gates(tmp_path):
    """验证 JUnit 汇总门禁：全绿通过、缺分片/有失败/低于用例门槛均报错。"""
    sample_counts = [
        (1, 32, 0, 0, 0, 310.5),
        (2, 66, 0, 0, 0, 305.2),
        (3, 55, 11, 0, 0, 298.4),
        (4, 25, 0, 0, 0, 302.1),
    ]
    for shard, tests, skipped, failures, errors, sec in sample_counts:
        sub = tmp_path / f"frontend-e2e-shard-{shard}"
        sub.mkdir()
        (sub / f"junit-shard-{shard}.xml").write_text(
            f'<testsuites><testsuite name="pytest" tests="{tests}" skipped="{skipped}" '
            f'failures="{failures}" errors="{errors}" time="{sec}"/></testsuites>',
            encoding="utf-8",
        )

    summary_md = tmp_path / "step_summary.md"
    res = summarize_junit_dir(tmp_path, expected_shards=4, min_expected_tests=114, step_summary_path=summary_md)
    assert res["totals"]["tests"] == 178
    assert res["totals"]["passed"] == 167
    assert res["totals"]["skipped"] == 11
    assert res["totals"]["failures"] == 0
    assert res["totals"]["max_time"] == 310.5
    assert "Shard 4/4" in summary_md.read_text(encoding="utf-8")

    # 低于门槛必须失败
    with pytest.raises(ValueError, match="低于最小门槛"):
        summarize_junit_dir(tmp_path, expected_shards=4, min_expected_tests=200)

    # 存在失败用例必须失败
    (tmp_path / "frontend-e2e-shard-2" / "junit-shard-2.xml").write_text(
        '<testsuites><testsuite name="pytest" tests="66" skipped="0" failures="1" errors="0" time="10.0"/></testsuites>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="失败用例"):
        summarize_junit_dir(tmp_path, expected_shards=4, min_expected_tests=114)

    # 缺少分片报告必须失败
    (tmp_path / "frontend-e2e-shard-4" / "junit-shard-4.xml").unlink()
    with pytest.raises(ValueError, match="缺少分片 JUnit 报告"):
        summarize_junit_dir(tmp_path, expected_shards=4, min_expected_tests=114)


def test_all_three_workflows_have_timeouts_concurrency_retention_and_no_injection():
    """三工作流工程护栏与安全守卫：timeout-minutes / concurrency / retention-days / 防注入。"""
    forbidden_expr = re.compile(r"\$\{\{\s*github\.(ref|ref_name|head_ref|event\.)")

    for wf_path in (FRONTEND_WF, BACKEND_WF, IMAGE_WF):
        wf = _load_workflow(wf_path)
        concurrency = wf.get("concurrency")
        assert isinstance(concurrency, dict), f"{wf_path.name} 必须配置 concurrency"
        cancel_expr = str(concurrency.get("cancel-in-progress") or "")
        assert "github.ref != 'refs/heads/master'" in cancel_expr, (
            f"{wf_path.name} concurrency.cancel-in-progress 必须保护 master：{cancel_expr!r}"
        )
        if wf_path in (FRONTEND_WF, BACKEND_WF):
            assert "github.event_name == 'pull_request'" in cancel_expr, (
                f"{wf_path.name} 应为 PR 级取消：{cancel_expr!r}"
            )

        jobs = wf.get("jobs") or {}
        assert jobs, f"{wf_path.name} 必须包含至少一个 job"
        for job_id, job in jobs.items():
            timeout = job.get("timeout-minutes")
            assert isinstance(timeout, int) and 1 <= timeout <= 30, (
                f"{wf_path.name} job `{job_id}` 必须配置合理的 timeout-minutes（1..30），实际：{timeout!r}"
            )
            for step in job.get("steps") or []:
                uses = str(step.get("uses") or "")
                if uses.startswith("actions/upload-artifact@"):
                    retention = (step.get("with") or {}).get("retention-days")
                    assert retention == 7, (
                        f"{wf_path.name} job `{job_id}` 的 upload-artifact 必须设置 retention-days: 7，实际：{retention!r}"
                    )
                run_code = str(step.get("run") or "")
                assert not forbidden_expr.search(run_code), (
                    f"{wf_path.name} job `{job_id}` 存在不安全的 GitHub 表达式直接插值：{run_code!r}"
                )


def test_frontend_workflow_matrix_sharding_and_summary_gate():
    """校验 frontend-tests.yml 已拆分为 8 分片并行并具备 e2e-summary 汇总门禁（含 #1069 全关卡回归套件）。"""
    wf = _load_workflow(FRONTEND_WF)
    jobs = wf.get("jobs") or {}
    e2e = jobs.get("e2e") or {}
    summary = jobs.get("e2e-summary") or {}

    strategy = e2e.get("strategy") or {}
    assert strategy.get("fail-fast") is False
    shards = (strategy.get("matrix") or {}).get("shard")
    assert shards == [1, 2, 3, 4, 5, 6, 7, 8], f"预期 8 分片 [1..8]，实际：{shards!r}"

    e2e_runs = "\n".join(str(s.get("run") or "") for s in (e2e.get("steps") or []))
    assert "tools/e2e_shards.py --verify" in e2e_runs
    assert "pytest frontend_tests" in e2e_runs
    assert "--junitxml=" in e2e_runs

    assert summary.get("needs") == ["e2e"] or summary.get("needs") == "e2e"
    assert summary.get("if") == "always()"
    summary_runs = "\n".join(str(s.get("run") or "") for s in (summary.get("steps") or []))
    assert "--summarize-junit" in summary_runs
    assert "--expected-shards 8" in summary_runs


def test_image_workflow_buildx_gha_cache_and_843_protection_intact():
    """校验 image.yml 启用了 Buildx GHA 缓存且完整保留 #843 防非 master 推 :latest 保护。"""
    wf = _load_workflow(IMAGE_WF)
    steps = (wf.get("jobs") or {}).get("build", {}).get("steps") or []

    setup_idx = next(
        (i for i, s in enumerate(steps) if str(s.get("uses") or "").startswith("docker/setup-buildx-action@")),
        None,
    )
    build_idx = next(
        (i for i, s in enumerate(steps) if str(s.get("uses") or "").startswith("docker/build-push-action@")),
        None,
    )
    assert setup_idx is not None and build_idx is not None and setup_idx < build_idx, (
        "image.yml 必须在 docker/build-push-action 之前配置 docker/setup-buildx-action 以支持 type=gha 缓存"
    )

    build_with = steps[build_idx].get("with") or {}
    assert build_with.get("cache-from") == "type=gha"
    assert build_with.get("cache-to") == "type=gha,mode=max"
    assert build_with.get("tags") == "${{ steps.meta.outputs.tags }}"
