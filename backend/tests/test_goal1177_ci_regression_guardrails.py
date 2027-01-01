"""目标 #1177 十三期 CI / E2E 回归稳定性与现网资源错误防复发单测（CR1~CR5 + 5 组反向变异击杀）。"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_ci_regression_guardrails as cr  # noqa: E402
import e2e_shards  # noqa: E402


def _copy_minimal_repo(tmp_path: Path) -> Path:
    """复制护栏扫描所需的最小仓库视图到 tmp_path，用于隔离执行反向变异击杀验证。"""
    dest = tmp_path / "repo"
    dirs_to_copy = (
        "tools",
        "frontend/js",
        "templates_src",
        ".github/workflows",
        "docs/postmortems",
        "docs/history/goal-1177-ci-e2e-stability-guardrails",
        "docs/acceptance",
    )
    for rel in dirs_to_copy:
        src_d = REPO_ROOT / rel
        if src_d.is_dir():
            shutil.copytree(src_d, dest / rel, dirs_exist_ok=True)
    single_files = (
        "frontend/app.js",
        "templates/stage_count.html",
        "backend/tests/test_goal1177_ci_regression_guardrails.py",
        "frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py",
    )
    for rel in single_files:
        src_f = REPO_ROOT / rel
        if src_f.is_file():
            dst_f = dest / rel
            dst_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_f, dst_f)
    return dest


def test_goal1177_cr1_to_cr5_pass_on_current_repo():
    """主仓当前代码必须 0 阻断通过全部 CR1~CR5 十三期严格零债务门禁。"""
    findings = cr.run_all_checks(REPO_ROOT)
    assert findings == [], "\n".join(f"[{f.rule}/{f.code}] {f.path}:{f.line} {f.message}" for f in findings)
    assert cr.main(["--strict-no-debt"]) == 0


def test_goal1177_e2e_file_discovered_by_shards():
    """新增冷启动与稳定性 E2E 文件必须被 tools/e2e_shards.py 动态 100% 发现并纳入 8 分片。"""
    files = e2e_shards.discover_e2e_files()
    names = {p.name for p in files}
    assert "test_goal1177_ci_regression_guardrails_e2e.py" in names
    shards = e2e_shards.plan_shards(files, total_shards=8)
    e2e_shards.verify_shard_coverage(files, shards)


def test_goal1177_mutation_cr1_blocks_early_revoke_in_platform_tts(tmp_path: Path):
    """反向变异 1（#1166 现网 ERR_FILE_NOT_FOUND 回归）：platform-tts.js 提前 revokeObjectURL 必被 CR1 击杀。"""
    repo = _copy_minimal_repo(tmp_path)
    ptts = repo / "frontend/js/platform-tts.js"
    src = ptts.read_text(encoding="utf-8")
    mutated = src.replace(
        "  const prevUrl = track._activeObjectUrl;",
        "  track._revokeObjectUrl();\n  const prevUrl = track._activeObjectUrl;",
        1,
    )
    assert mutated != src
    ptts.write_text(mutated, encoding="utf-8")

    findings = cr.run_all_checks(repo)
    codes = {(f.rule, f.code) for f in findings}
    assert ("CR1", "PLATFORM_TTS_EARLY_TRACK_REVOKE") in codes, findings


def test_goal1177_mutation_cr1_blocks_unlisted_revoke_alias(tmp_path: Path):
    """反向变异 2（CR1 白名单绕过）：在非白名单模块用解构别名调用 revokeObjectURL 必被 CR1 击杀。"""
    repo = _copy_minimal_repo(tmp_path)
    stage_media = repo / "frontend/js/stage-media.js"
    src = stage_media.read_text(encoding="utf-8")
    stage_media.write_text(src + "\nconst { revokeObjectURL: r } = URL; void r;\n", encoding="utf-8")

    findings = cr.run_all_checks(repo)
    codes = {(f.rule, f.code) for f in findings}
    assert ("CR1", "UNSAFE_REVOKE_OUTSIDE_ALLOWLIST") in codes, findings


def test_goal1177_mutation_cr2_blocks_untracked_redraw_timer_regression(tmp_path: Path):
    """反向变异 3（#1039 420ms 全量重绘竞态回归）：math_lab_g35 退回无句柄 Kit.later(redrawEq) 必被 CR2 击杀。"""
    repo = _copy_minimal_repo(tmp_path)
    mlg = repo / "templates_src/math_lab_g35.src.html"
    src = mlg.read_text(encoding="utf-8")
    mutated = src.replace(
        "tiltTimer = Kit.later(function () {",
        "Kit.later(function () { redrawEq(0); }, 420);\n      tiltTimer = Kit.later(function () {",
        1,
    )
    assert mutated != src
    mlg.write_text(mutated, encoding="utf-8")

    findings = cr.run_all_checks(repo)
    codes = {(f.rule, f.code) for f in findings}
    assert ("CR2", "UNTRACKED_TIMER_INPLACE_REDRAW_RACE") in codes, findings


def test_goal1177_mutation_cr3_blocks_missing_echo_guard_in_should_run_asr(tmp_path: Path):
    """反向变异 4（#1166 CI shard 4/8 超时回归）：删除 _shouldRunLocalAsr 中 echoGuardUntil 校验必被 CR3 击杀。"""
    repo = _copy_minimal_repo(tmp_path)
    vr = repo / "frontend/js/speak-voice-router.js"
    src = vr.read_text(encoding="utf-8")
    target = "    if (this.nowFn() < this.echoGuardUntil) return false;\n"
    assert target in src
    vr.write_text(src.replace(target, "", 1), encoding="utf-8")

    findings = cr.run_all_checks(repo)
    codes = {(f.rule, f.code) for f in findings}
    assert ("CR3", "SHOULD_RUN_ASR_GUARD_MISSING") in codes, findings


def test_goal1177_mutation_cr4_blocks_unannotated_fixed_wait(tmp_path: Path):
    """反向变异 5（CR4 反盲等门禁）：在新增 E2E 中插入未标注固定等待 wait_for_timeout 必被 CR4 击杀。"""
    repo = _copy_minimal_repo(tmp_path)
    e2e = repo / "frontend_tests/test_goal1177_ci_regression_guardrails_e2e.py"
    src = e2e.read_text(encoding="utf-8")
    e2e.write_text(src + "\ndef _bad_wait(page):\n    page.wait_for_timeout(500)\n", encoding="utf-8")

    findings = cr.run_all_checks(repo)
    codes = {(f.rule, f.code) for f in findings}
    assert ("CR4", "UNANNOTATED_FIXED_WAIT_IN_E2E") in codes, findings
