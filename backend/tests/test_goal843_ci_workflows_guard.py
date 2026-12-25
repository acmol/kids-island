"""目标 #843 / #886 GitHub Actions 工作流防回归守卫单测。

覆盖已实证 CI 缺陷及全仓安全护栏：
1. `.github/workflows/image.yml`（#843）：
   - 严禁在 `docker/build-push-action` 中静态硬编码 `:latest`；
   - 仅当 `GITHUB_REF == "refs/heads/master"` 时才追加 `ghcr.io/acmol/kids-island-backend:latest`；
   - 真实执行 `image.yml` 中的标签解析 bash 步骤，回放历史故障分支 `feat/821-audio-arbiter-remove-voice-switch`
     （提交 `1d6affe08145709723f9e0d27d48d008347dc56e`）与伪装分支/恶意分支名，验证不推 `:latest` 且无命令注入；
   - 验证 `master` 分支仍同时输出 `:<sha>` 与 `:latest`，不破坏正式构建流；
   - 校验 `concurrency` 配置对非 `master` 允许中断、对 `master` 不中断。
2. `.github/workflows/frontend-tests.yml`（#843）：
   - `on.push.branches` 与 `backend-tests.yml` 对齐为仅 `["master"]`，绝不含 `feat/**`；
   - 保留 `pull_request` 触发器，消除 PR 同提交双跑 Chromium E2E；
   - 具备 `concurrency` 配置，PR 允许 `cancel-in-progress: true`，`master` 永不中断。
3. 全仓 `.github/workflows/*.yml|*.yaml` 最小权限与超时护栏（#886）：
   - 动态扫描全仓全部 GitHub Actions 工作流（不依赖静态白名单，新增工作流自动纳入守卫）；
   - 每个工作流顶层必须显式声明 `permissions` 映射（严禁缺失、严禁 `write-all` / `read-all` 放宽）；
   - `backend-tests.yml` 与 `frontend-tests.yml` 严格限定为 `permissions: { contents: read }`；
   - `image.yml` 保持最小推送权限 `permissions: { contents: read, packages: write }`，不破坏 GHCR 推镜像；
   - 除白名单（仅 `image.yml` 的 `packages: write`）外，全仓顶层及各 job 均严禁出现任何 `write` 权限提权；
   - 全仓所有工作流的每一个 job 均必须显式声明合法的 `timeout-minutes`（整数且 `1 <= timeout <= 30`）。
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
IMAGE_WF = WORKFLOWS_DIR / "image.yml"
FRONTEND_WF = WORKFLOWS_DIR / "frontend-tests.yml"
BACKEND_WF = WORKFLOWS_DIR / "backend-tests.yml"
IMAGE_REPO = "ghcr.io/acmol/kids-island-backend"


def _load_workflow(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} 顶层必须是 YAML 映射"
    return data


def _get_on_section(wf: dict) -> dict:
    # PyYAML 1.1 会将未加引号的 `on:` 解析为布尔键 True
    on_cfg = wf.get("on")
    if on_cfg is None:
        on_cfg = wf.get(True)
    assert isinstance(on_cfg, dict), "workflow 必须包含 on 触发器映射"
    return on_cfg


def _parse_github_output(output_file: Path) -> dict[str, str]:
    """按 GitHub Actions GITHUB_OUTPUT 规范解析单行与 heredoc 多行输出。"""
    lines = output_file.read_text(encoding="utf-8").splitlines()
    result: dict[str, str] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        if "<<" in line:
            key, delim = line.split("<<", 1)
            i += 1
            buf: list[str] = []
            while i < len(lines) and lines[i] != delim:
                buf.append(lines[i])
                i += 1
            assert i < len(lines), f"GITHUB_OUTPUT 缺少结束分隔符 {delim}"
            result[key] = "\n".join(buf)
        elif "=" in line:
            key, val = line.split("=", 1)
            result[key] = val
        i += 1
    return result


def _find_tag_resolver_step(image_wf: dict) -> tuple[dict, dict]:
    jobs = image_wf.get("jobs") or {}
    build_job = jobs.get("build") or {}
    steps = build_job.get("steps") or []

    build_push_step = None
    for step in steps:
        uses = str(step.get("uses") or "")
        if uses.startswith("docker/build-push-action@"):
            build_push_step = step
            break
    assert build_push_step is not None, "image.yml 必须保留 docker/build-push-action 步骤"

    tags_expr = str((build_push_step.get("with") or {}).get("tags") or "")
    assert ":latest" not in tags_expr, (
        f"image.yml 的 docker/build-push-action.with.tags 严禁硬编码 :latest，实际值：{tags_expr!r}"
    )

    m = re.fullmatch(r"\$\{\{\s*steps\.([A-Za-z0-9_-]+)\.outputs\.([A-Za-z0-9_-]+)\s*\}\}", tags_expr.strip())
    assert m is not None, (
        f"docker/build-push-action.with.tags 必须引用前置标签解析步骤的输出（steps.<id>.outputs.<name>），实际：{tags_expr!r}"
    )
    step_id, output_name = m.group(1), m.group(2)

    resolver_step = None
    for step in steps:
        if step.get("id") == step_id:
            resolver_step = step
            break
    assert resolver_step is not None, f"未找到 id={step_id!r} 的镜像标签解析步骤"
    assert isinstance(resolver_step.get("run"), str) and resolver_step["run"].strip(), "标签解析步骤必须包含 run 脚本"
    return resolver_step, {"step_id": step_id, "output_name": output_name, "build_push_step": build_push_step}


def _run_image_tag_resolver(run_script: str, github_ref: str, github_sha: str, tmp_path: Path) -> list[str]:
    out_file = tmp_path / "github_output.txt"
    out_file.write_text("", encoding="utf-8")
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GITHUB_REF": github_ref,
        "GITHUB_SHA": github_sha,
        "GITHUB_OUTPUT": str(out_file),
    }
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", run_script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"标签解析脚本执行失败：{proc.stderr}\nstdout={proc.stdout}"
    outputs = _parse_github_output(out_file)
    assert "tags" in outputs, f"GITHUB_OUTPUT 缺少 tags 键：{outputs}"
    return [t.strip() for t in outputs["tags"].splitlines() if t.strip()]


def test_image_workflow_pushes_latest_only_on_master(tmp_path):
    """回放真实故障分支与 master 分支，验证仅 master 推 :latest、非 master 仅推 :<sha>。"""
    wf = _load_workflow(IMAGE_WF)
    resolver_step, meta = _find_tag_resolver_step(wf)
    assert meta["output_name"] == "tags"
    run_script = resolver_step["run"]

    # 1. 真实历史故障回放：2026-12-23 feat/821 在 E2E 红灯期间推过的真实提交 1d6affe081...
    real_feat_sha = "1d6affe08145709723f9e0d27d48d008347dc56e"
    feat_tags = _run_image_tag_resolver(
        run_script,
        github_ref="refs/heads/feat/821-audio-arbiter-remove-voice-switch",
        github_sha=real_feat_sha,
        tmp_path=tmp_path / "feat821",
    ) if (tmp_path / "feat821").mkdir() is None else []
    assert feat_tags == [f"{IMAGE_REPO}:{real_feat_sha}"], f"feat 分支绝不能推送 :latest，实际：{feat_tags}"

    # 2. 正常 master 构建：必须同时保留 :<sha> 与 :latest
    master_sha = "3624e206f221d1c3d74e68234e5d9934d3cdc7f1"
    (tmp_path / "master").mkdir()
    master_tags = _run_image_tag_resolver(
        run_script,
        github_ref="refs/heads/master",
        github_sha=master_sha,
        tmp_path=tmp_path / "master",
    )
    assert master_tags == [
        f"{IMAGE_REPO}:{master_sha}",
        f"{IMAGE_REPO}:latest",
    ], f"master 分支必须保留 :<sha> 和 :latest，实际：{master_tags}"

    # 3. 容易被子串/前缀匹配绕过的边界分支：全都不允许推送 :latest
    for idx, sneaky_ref in enumerate(
        [
            "refs/heads/feat/master",
            "refs/heads/master-hotfix",
            "refs/heads/fix/master-sync",
            "refs/tags/master",
            "refs/pull/46/merge",
        ]
    ):
        case_dir = tmp_path / f"sneaky_{idx}"
        case_dir.mkdir()
        tags = _run_image_tag_resolver(run_script, github_ref=sneaky_ref, github_sha=real_feat_sha, tmp_path=case_dir)
        assert tags == [f"{IMAGE_REPO}:{real_feat_sha}"], f"非精确 master ref ({sneaky_ref}) 误推 :latest：{tags}"


def test_image_workflow_concurrency_and_injection_safety(tmp_path):
    """安全与并发守卫：防分支名脚本注入 + 非 master 并发取消且 master 不中断。"""
    wf = _load_workflow(IMAGE_WF)
    concurrency = wf.get("concurrency")
    assert isinstance(concurrency, dict), "image.yml 应配置 concurrency 避免同分支重复构建浪费"
    assert "github.ref" in str(concurrency.get("group") or "")
    cancel_expr = str(concurrency.get("cancel-in-progress") or "")
    assert "github.ref != 'refs/heads/master'" in cancel_expr, (
        f"image.yml concurrency.cancel-in-progress 必须保护 master 不被中断，实际：{cancel_expr!r}"
    )

    # 检查所有 run 脚本均禁止直接用 ${{ github.ref / head_ref / event.* }} 插值，杜绝脚本注入
    steps = (wf.get("jobs") or {}).get("build", {}).get("steps") or []
    forbidden_expr = re.compile(r"\$\{\{\s*github\.(ref|ref_name|head_ref|event\.)")
    for step in steps:
        run_code = str(step.get("run") or "")
        assert not forbidden_expr.search(run_code), f"发现不安全的 GitHub 表达式直接插值到 run 脚本：{run_code}"

    # 真实注入 payload 测试：带命令替换与分号的恶意分支名绝不能执行命令
    resolver_step, _ = _find_tag_resolver_step(wf)
    pwn_marker = tmp_path / "pwned_marker"
    inject_dir = tmp_path / "inject"
    inject_dir.mkdir()
    malicious_ref = f"refs/heads/feat/$(touch {pwn_marker});echo_bad"
    tags = _run_image_tag_resolver(
        resolver_step["run"],
        github_ref=malicious_ref,
        github_sha="abcdef1234567890abcdef1234567890abcdef12",
        tmp_path=inject_dir,
    )
    assert not pwn_marker.exists(), "恶意分支名触发了 shell 命令执行！"
    assert tags == [f"{IMAGE_REPO}:abcdef1234567890abcdef1234567890abcdef12"]


def test_frontend_tests_workflow_aligned_with_backend_and_no_pr_double_run():
    """校验 frontend-tests.yml 与 backend-tests.yml 触发口径一致、无 feat/** push 双跑且含 concurrency。"""
    fe = _load_workflow(FRONTEND_WF)
    be = _load_workflow(BACKEND_WF)

    fe_on = _get_on_section(fe)
    be_on = _get_on_section(be)

    fe_push_branches = (fe_on.get("push") or {}).get("branches")
    be_push_branches = (be_on.get("push") or {}).get("branches")

    assert fe_push_branches == ["master"], (
        f"frontend-tests.yml on.push.branches 必须仅为 ['master']（消除 feat/** PR 双跑），实际：{fe_push_branches!r}"
    )
    assert fe_push_branches == be_push_branches, (
        f"frontend-tests.yml 与 backend-tests.yml 的 push.branches 必须保持一致：{fe_push_branches!r} vs {be_push_branches!r}"
    )
    assert "pull_request" in fe_on, "frontend-tests.yml 必须保留 pull_request 触发器"

    # 校验 concurrency：PR 可取消旧运行，master 永不中断
    concurrency = fe.get("concurrency")
    assert isinstance(concurrency, dict), "frontend-tests.yml 必须配置 concurrency"
    group_expr = str(concurrency.get("group") or "")
    assert "github.event.pull_request.number" in group_expr and "github.ref" in group_expr, (
        f"frontend-tests.yml concurrency.group 应按 PR 号或 ref 隔离，实际：{group_expr!r}"
    )
    cancel_expr = str(concurrency.get("cancel-in-progress") or "")
    assert "github.ref != 'refs/heads/master'" in cancel_expr, (
        f"frontend-tests.yml concurrency.cancel-in-progress 必须保护 master 不被中断，实际：{cancel_expr!r}"
    )

    # 确认核心校验步骤未被意外删减
    steps = (fe.get("jobs") or {}).get("e2e", {}).get("steps") or []
    all_runs = "\n".join(str(s.get("run") or "") for s in steps)
    assert "build_templates.py --check" in all_runs
    assert "pytest frontend_tests" in all_runs


# ---------------------------------------------------------------------------
# 目标 #886：全仓 GitHub Actions 工作流最小权限 permissions 与 timeout-minutes 守卫
# ---------------------------------------------------------------------------

VALID_PERMISSION_LEVELS = {"read", "write", "none"}
# 全仓最小权限白名单：仅 image.yml 因推送 GHCR 镜像需要 packages: write，其余工作流一律禁止任何 write 权限
ALLOWED_WRITE_SCOPES_BY_WORKFLOW: dict[str, set[str]] = {
    "image.yml": {"packages"},
}
MIN_JOB_TIMEOUT_MINUTES = 1
MAX_JOB_TIMEOUT_MINUTES = 30


def _discover_all_workflows(workflows_dir: Path = WORKFLOWS_DIR) -> list[Path]:
    files = sorted(
        p for p in workflows_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".yml", ".yaml"}
    )
    assert files, f"{workflows_dir} 下未发现任何 GitHub Actions 工作流文件"
    return files


def _validate_permissions_mapping(
    wf_name: str,
    perms: object,
    *,
    scope_label: str,
    allowed_write_scopes: set[str],
) -> dict[str, str]:
    assert isinstance(perms, dict) and perms, (
        f"{wf_name} ({scope_label}) 必须显式声明非空 permissions 映射（禁止缺省或 write-all/read-all），"
        f"实际：{perms!r}"
    )
    normalized: dict[str, str] = {}
    for key, value in perms.items():
        assert isinstance(key, str) and key.strip(), f"{wf_name} ({scope_label}) 权限键非法：{key!r}"
        assert isinstance(value, str) and value in VALID_PERMISSION_LEVELS, (
            f"{wf_name} ({scope_label}) 权限值非法：{key}={value!r}（仅允许 {sorted(VALID_PERMISSION_LEVELS)}）"
        )
        if value == "write":
            assert key in allowed_write_scopes, (
                f"{wf_name} ({scope_label}) 出现未授权写权限 `{key}: write`（允许的写权限白名单：{sorted(allowed_write_scopes)}）"
            )
        normalized[key] = value
    return normalized


def _assert_workflow_min_permissions(wf_name: str, wf: dict) -> None:
    allowed_writes = ALLOWED_WRITE_SCOPES_BY_WORKFLOW.get(wf_name, set())
    top_perms = _validate_permissions_mapping(
        wf_name,
        wf.get("permissions"),
        scope_label="top-level",
        allowed_write_scopes=allowed_writes,
    )
    assert top_perms.get("contents") in {"read", "none"}, (
        f"{wf_name} 顶层 permissions.contents 必须为 'read' 或 'none'（严禁写权限或缺失），实际：{top_perms!r}"
    )

    jobs = wf.get("jobs")
    assert isinstance(jobs, dict) and jobs, f"{wf_name} 必须包含至少一个 job"
    for job_id, job in jobs.items():
        assert isinstance(job, dict), f"{wf_name} job `{job_id}` 定义必须是映射"
        if "permissions" in job:
            _validate_permissions_mapping(
                wf_name,
                job.get("permissions"),
                scope_label=f"job:{job_id}",
                allowed_write_scopes=allowed_writes,
            )


def _assert_workflow_job_timeouts(wf_name: str, wf: dict) -> None:
    jobs = wf.get("jobs")
    assert isinstance(jobs, dict) and jobs, f"{wf_name} 必须包含至少一个 job"
    for job_id, job in jobs.items():
        assert isinstance(job, dict), f"{wf_name} job `{job_id}` 定义必须是映射"
        timeout = job.get("timeout-minutes")
        # 注意：Python 中 bool 是 int 的子类，必须显式排除 True/False
        assert (
            isinstance(timeout, int)
            and not isinstance(timeout, bool)
            and MIN_JOB_TIMEOUT_MINUTES <= timeout <= MAX_JOB_TIMEOUT_MINUTES
        ), (
            f"{wf_name} job `{job_id}` 必须显式配置合法 timeout-minutes"
            f"（{MIN_JOB_TIMEOUT_MINUTES}..{MAX_JOB_TIMEOUT_MINUTES} 整数），实际：{timeout!r}"
        )


def test_all_workflows_declare_least_privilege_permissions():
    """全仓扫描 .github/workflows/*.yml|*.yaml，强制显式最小权限且不破坏 image.yml 推 GHCR。"""
    workflow_files = _discover_all_workflows()
    discovered_names = {p.name for p in workflow_files}
    assert {"backend-tests.yml", "frontend-tests.yml", "image.yml"}.issubset(discovered_names), (
        f"核心工作流缺失，当前发现：{sorted(discovered_names)}"
    )

    loaded: dict[str, dict] = {}
    for wf_path in workflow_files:
        wf = _load_workflow(wf_path)
        _assert_workflow_min_permissions(wf_path.name, wf)
        loaded[wf_path.name] = wf

    # 精确锁定三个核心工作流的最小权限声明
    assert loaded["backend-tests.yml"].get("permissions") == {"contents": "read"}, (
        f"backend-tests.yml 顶层 permissions 必须严格为 {{'contents': 'read'}}，"
        f"实际：{loaded['backend-tests.yml'].get('permissions')!r}"
    )
    assert loaded["frontend-tests.yml"].get("permissions") == {"contents": "read"}, (
        f"frontend-tests.yml 顶层 permissions 必须严格为 {{'contents': 'read'}}，"
        f"实际：{loaded['frontend-tests.yml'].get('permissions')!r}"
    )
    assert loaded["image.yml"].get("permissions") == {
        "contents": "read",
        "packages": "write",
    }, (
        f"image.yml 顶层 permissions 必须保留 {{'contents': 'read', 'packages': 'write'}} 以支持推送 GHCR，"
        f"实际：{loaded['image.yml'].get('permissions')!r}"
    )


def test_all_workflows_jobs_declare_explicit_timeout_minutes():
    """全仓扫描 .github/workflows/*.yml|*.yaml，确保每个 job 均声明合理 timeout-minutes。"""
    workflow_files = _discover_all_workflows()
    total_jobs = 0
    for wf_path in workflow_files:
        wf = _load_workflow(wf_path)
        _assert_workflow_job_timeouts(wf_path.name, wf)
        total_jobs += len(wf.get("jobs") or {})

    assert total_jobs >= 4, f"预期至少 4 个 CI job（pytest/e2e/e2e-summary/build），实际仅 {total_jobs}"


def test_workflow_guard_rejects_privilege_escalation_and_invalid_timeouts():
    """安全边界负向单测：验证缺权限、write-all、非白名单 write、job 提权及非法 timeout 均被拦截。"""
    # 1. 缺顶层 permissions
    with pytest.raises(AssertionError, match="必须显式声明非空 permissions"):
        _assert_workflow_min_permissions("new-ci.yml", {"jobs": {"t": {"timeout-minutes": 10}}})

    # 2. 字符串通配 write-all / read-all
    for bad_perm in ("write-all", "read-all", {}):
        with pytest.raises(AssertionError, match="必须显式声明非空 permissions"):
            _assert_workflow_min_permissions(
                "new-ci.yml",
                {"permissions": bad_perm, "jobs": {"t": {"timeout-minutes": 10}}},
            )

    # 3. 测试工作流越权申请写权限（contents: write 或 packages: write）
    with pytest.raises(AssertionError, match="未授权写权限"):
        _assert_workflow_min_permissions(
            "backend-tests.yml",
            {"permissions": {"contents": "write"}, "jobs": {"pytest": {"timeout-minutes": 15}}},
        )
    with pytest.raises(AssertionError, match="未授权写权限"):
        _assert_workflow_min_permissions(
            "frontend-tests.yml",
            {"permissions": {"contents": "read", "packages": "write"}, "jobs": {"e2e": {"timeout-minutes": 20}}},
        )

    # 4. image.yml 越权申请白名单外的写权限（如 contents: write / id-token: write）
    with pytest.raises(AssertionError, match="未授权写权限"):
        _assert_workflow_min_permissions(
            "image.yml",
            {
                "permissions": {"contents": "read", "packages": "write", "id-token": "write"},
                "jobs": {"build": {"timeout-minutes": 20}},
            },
        )

    # 5. job 级悄悄提权
    with pytest.raises(AssertionError, match="未授权写权限"):
        _assert_workflow_min_permissions(
            "backend-tests.yml",
            {
                "permissions": {"contents": "read"},
                "jobs": {"pytest": {"timeout-minutes": 15, "permissions": {"contents": "write"}}},
            },
        )

    # 6. 缺失或越界或布尔值 timeout-minutes
    for bad_timeout in (None, 0, -5, 31, 60, True, "15"):
        job_cfg = {} if bad_timeout is None else {"timeout-minutes": bad_timeout}
        with pytest.raises(AssertionError, match="timeout-minutes"):
            _assert_workflow_job_timeouts("new-ci.yml", {"jobs": {"check": job_cfg}})
