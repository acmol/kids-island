"""目标 #1088 自动化契约、反向变异击杀与安全边界单测（SH1~SH5 严格零债务 + verify_site_release --strict-proxy）。

覆盖要点：
1. 当前 master 在默认模式与 `--strict-no-debt` 下均严格 0 债务全绿，且 `site_hosting_proxy_baseline.json` `debts == {}`；
2. 在临时仓库副本中把 `#1086`（PR #133）的全部 5 项修复回退到 `d085598` 历史故障态时，
   无论默认模式还是 `--strict-no-debt` CLI 子进程都立即非零退出阻断（实证零静默豁免）；
3. SH1~SH5 全部 21 项独立反向变异击杀（含 `#1086` 5 项历史缺陷复发回退 + 13 项结构/安全规则 + 3 项 CI 严格参数与零基线自锁），
   逐条在真实仓库文件临时副本上改坏并断言默认模式与 `--strict-no-debt` 模式双重红灯命中精确 debt_id；
4. `tools/verify_site_release.py --strict-proxy` 真实 CLI 子进程实证：健康包退出码 0（0 warning），
   注入慢 SSE `click_stage_action -> /api/agent/stage/interact` 后退出码 1 阻断；
5. 安全边界专项验证（沙箱禁 `allow-same-origin`、家长私密层拦截、只读校验拦截、私有站非 302 匿名访问拦截）。
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_site_hosting_proxy_guardrails as sh_guard  # noqa: E402
from tools.build_site_zip import build_manifest, write_zip  # noqa: E402
from tools.verify_site_release import (  # noqa: E402
    verify_live_site_snapshot,
    verify_site_proxy_contract,
    verify_zip_bundle,
)

TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:11f66ae44bf50358f1e0a0bf150394ef9895f01f"

RETIRED_GOAL1086_DEBT_IDS = {
    "SH1:site_json_slow_sse_api:click_stage_action",
    "SH2:stage_eval_missing_auto_return",
    "SH3:sdk_bridge_missing_on_dom_snapshot",
    "SH3:stage_missing_snapshot_sandbox_dom",
    "SH3:sandbox_missing_dom_snapshot_handler",
}


def _copy_minimal_repo(tmp_path: Path) -> Path:
    """复制 SH1~SH5 检查所需的最小仓库镜像到临时目录，确保反向变异隔离且零污染。"""
    dst = tmp_path / "repo"
    for rel in (
        "site.json",
        ".github/workflows/backend-tests.yml",
        "tools/build_frontend.py",
        "tools/build_site_zip.py",
        "tools/verify_site_release.py",
        "tools/check_site_hosting_proxy_guardrails.py",
        "tools/site_hosting_proxy_baseline.json",
        "docs/postmortems/goal-1088-site-hosting-repeated-fault-reflection.md",
        "docs/acceptance/goal-1088-site-hosting-repeated-fault-guardrails.md",
        "backend/tests/test_goal1088_site_hosting_proxy_guardrails.py",
        "frontend_tests/test_goal1088_site_hosting_proxy_contract_e2e.py",
    ):
        src_p = REPO_ROOT / rel
        out_p = dst / rel
        out_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, out_p)
    shutil.copytree(REPO_ROOT / "frontend", dst / "frontend")
    return dst


def _revert_click_stage_action_to_slow_sse(repo: Path) -> None:
    """回退 #1086 P4：把 click_stage_action 重新挂回 site.json api[] 后端慢 SSE 路径。"""
    _mutate_json(
        repo / "site.json",
        lambda d: d["api"].append(
            {
                "name": "click_stage_action",
                "method": "POST",
                "path": "/api/agent/stage/interact",
                "summary": "回退慢 SSE 队列",
                "desc": "回退慢 SSE 队列",
                "needs_approval": False,
            }
        ),
    )


def _revert_stage_eval_auto_return(repo: Path) -> None:
    """回退 #1086 P1：移除 buildStageEvalBody 自动 return 包装，恢复裸插 ecode 致恒返 null。"""
    p = repo / "frontend" / "js" / "voice-stage-bridge.js"
    src = p.read_text("utf-8")
    assert "buildStageEvalBody" in src
    # 移除 buildStageEvalBody 导出定义并把 kids-island:eval 退化回原始裸插 ecode
    src = src.replace("buildStageEvalBody", "removedLegacyEvalHelper")
    src = re.sub(
        r'if\s*\(\s*d\.type\s*===\s*"kids-island:eval"\s*\)\s*\{',
        'if(d.type==="kids-island:eval"){var __legacy="(function(Kit,StageBridge,document,window){",ecode,"})";',
        src,
        count=1,
    )
    p.write_text(src, "utf-8")


def _revert_sdk_bridge_on_dom_snapshot(repo: Path) -> None:
    """回退 #1086 P3（宿主桥）：移除 supai-sdk-bridge.js 中全部 onDomSnapshot 接线。"""
    p = repo / "frontend" / "js" / "supai-sdk-bridge.js"
    src = p.read_text("utf-8")
    assert "onDomSnapshot" in src
    p.write_text(src.replace("onDomSnapshot", "removedDomHook"), "utf-8")


def _revert_stage_snapshot_sandbox_dom(repo: Path) -> None:
    """回退 #1086 P3（舞台层）：移除 stage.js 中 snapshotSandboxDom 与 kids-island:dom_snapshot 协议。"""
    p = repo / "frontend" / "js" / "stage.js"
    src = p.read_text("utf-8")
    assert "snapshotSandboxDom" in src and "kids-island:dom_snapshot" in src
    src = src.replace("snapshotSandboxDom", "removedSandboxSnap").replace("kids-island:dom_snapshot", "kids-island:removed_snap")
    p.write_text(src, "utf-8")


def _revert_sandbox_dom_snapshot_handler(repo: Path) -> None:
    """回退 #1086 P3（沙箱层）：移除 voice-stage-bridge.js 中 kids-island:dom_snapshot 监听与回传。"""
    p = repo / "frontend" / "js" / "voice-stage-bridge.js"
    src = p.read_text("utf-8")
    assert "kids-island:dom_snapshot" in src and "stage.dom_snapshot_result" in src
    src = src.replace("kids-island:dom_snapshot", "kids-island:removed_snap").replace(
        "stage.dom_snapshot_result", "stage.removed_snap_result"
    )
    p.write_text(src, "utf-8")


def test_sh_guardrails_strict_zero_debt_on_master():
    """当前 master 必须在默认模式与 --strict-no-debt 下均严格 0 债务通过，且基线 debts 必须为空 {}。"""
    baseline_doc = json.loads((REPO_ROOT / "tools" / "site_hosting_proxy_baseline.json").read_text("utf-8"))
    assert baseline_doc.get("debts") == {}, f"已退役债务未清零，baseline 仍含豁免配额: {baseline_doc}"

    for strict in (False, True):
        rep = sh_guard.evaluate_guardrails(REPO_ROOT, strict_no_debt=strict)
        assert rep["ok"] is True, rep
        assert rep["blocking_count"] == 0, rep
        assert rep["tracked_debt_count"] == 0, rep
        assert rep["retired_debt"] == [], rep
        for rule in sh_guard.ALL_RULES:
            assert rep["per_rule"][rule] == {"blocking": 0, "tracked_debt": 0}

    cli_strict = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "check_site_hosting_proxy_guardrails.py"), "--strict-no-debt"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_strict.returncode == 0, cli_strict.stdout + cli_strict.stderr
    assert "PASS | mode=STRICT_NO_DEBT | blocking=0 | tracked_debt=0 | retired_debt=0" in cli_strict.stdout


def test_reverting_all_goal1086_fixes_fails_both_default_and_strict_cli(tmp_path: Path):
    """实证：若将 #1086(PR #133) 5 项修复全部回退，默认零基线模式与 --strict-no-debt CLI 均立即返回非零阻断。"""
    repo = _copy_minimal_repo(tmp_path)
    _revert_click_stage_action_to_slow_sse(repo)
    _revert_stage_eval_auto_return(repo)
    _revert_sdk_bridge_on_dom_snapshot(repo)
    _revert_stage_snapshot_sandbox_dom(repo)
    _revert_sandbox_dom_snapshot_handler(repo)

    # 1) 不带 --strict-no-debt（默认模式 + 零基线）也必须全部阻断，绝不归入 tracked_debt 放行
    rep_default = sh_guard.evaluate_guardrails(
        repo,
        baseline_path=repo / "tools" / "site_hosting_proxy_baseline.json",
        strict_no_debt=False,
    )
    assert rep_default["ok"] is False
    assert rep_default["tracked_debt_count"] == 0
    assert {item["debt_id"] for item in rep_default["blocking"]} >= RETIRED_GOAL1086_DEBT_IDS

    # 2) CI 实际执行的 --strict-no-debt 子进程命令必须返回非零退出码 1
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "check_site_hosting_proxy_guardrails.py"),
            "--repo-root",
            str(repo),
            "--baseline",
            str(repo / "tools" / "site_hosting_proxy_baseline.json"),
            "--strict-no-debt",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "FAIL | mode=STRICT_NO_DEBT" in proc.stdout
    for debt_id in RETIRED_GOAL1086_DEBT_IDS:
        assert debt_id in proc.stdout, f"CLI 输出遗漏阻断项 {debt_id}:\n{proc.stdout}"


@pytest.mark.parametrize(
    "case_name,mutator,expected_debt_prefix",
    [
        # === 新增 5 项：直接击杀 #1086(PR #133) 全部历史缺陷复发回退（G1 补齐） ===
        (
            "sh1_click_stage_action_slow_sse_regression",
            _revert_click_stage_action_to_slow_sse,
            "SH1:site_json_slow_sse_api:click_stage_action",
        ),
        (
            "sh2_stage_eval_auto_return_regression",
            _revert_stage_eval_auto_return,
            "SH2:stage_eval_missing_auto_return",
        ),
        (
            "sh3_sdk_bridge_on_dom_snapshot_regression",
            _revert_sdk_bridge_on_dom_snapshot,
            "SH3:sdk_bridge_missing_on_dom_snapshot",
        ),
        (
            "sh3_stage_snapshot_sandbox_dom_regression",
            _revert_stage_snapshot_sandbox_dom,
            "SH3:stage_missing_snapshot_sandbox_dom",
        ),
        (
            "sh3_sandbox_dom_snapshot_handler_regression",
            _revert_sandbox_dom_snapshot_handler,
            "SH3:sandbox_missing_dom_snapshot_handler",
        ),
        # === 原有 13 项：SH1~SH5 结构、安全与缓存防回流变异 ===
        (
            "sh1_stage_eval_in_site_json_api",
            lambda r: _mutate_json(
                r / "site.json",
                lambda d: d["api"].append({"name": "stage_eval", "method": "POST", "path": "/api/agent/eval", "summary": "bad"}),
            ),
            "SH1:forbidden_frontend_api_in_site_json:stage_eval",
        ),
        (
            "sh1_duplicate_api_name",
            lambda r: _mutate_json(
                r / "site.json",
                lambda d: d["api"].append(copy.deepcopy(d["api"][0])),
            ),
            "SH1:duplicate_api_name:",
        ),
        (
            "sh1_prompt_drift",
            lambda r: _mutate_json(
                r / "site.json",
                lambda d: d["site_agent"].__setitem__("system_prompt", d["agent"]["system_prompt"] + " DRIFT"),
            ),
            "SH1:agent_site_agent_prompt_drift",
        ),
        (
            "sh1_sdk_actions_missing_click_handler",
            lambda r: _replace_text(
                r / "frontend" / "js" / "sdk-actions.js",
                'if (name === "click_stage_action" || name === "voice_interact") {',
                'if (name === "removed_action_placeholder") {',
            ),
            "SH1:sdk_actions_missing_handler:click_stage_action->click_stage_action",
        ),
        (
            "sh2_missing_dom_mutated_fingerprint",
            lambda r: _replace_text(
                r / "frontend" / "js" / "voice-stage-bridge.js",
                "dom_mutated:mut",
                "dom_flag:false",
            ),
            "SH2:stage_eval_missing_dom_mutated_fingerprint",
        ),
        (
            "sh2_stage_eval_action_missing_readonly_violation",
            lambda r: _replace_text(
                r / "frontend" / "js" / "stage-eval-action.js",
                'error: "readonly_violation"',
                'error: "ignored_violation"',
            ),
            "SH2:stage_eval_action_missing_readonly_block",
        ),
        (
            "sh3_sandbox_allow_same_origin_regression",
            lambda r: _replace_text(
                r / "frontend" / "js" / "stage.js",
                'iframe.setAttribute("sandbox", "allow-scripts");',
                'iframe.setAttribute("sandbox", "allow-scripts allow-same-origin");',
            ),
            "SH3:stage_sandbox_forbidden_allow_same_origin",
        ),
        (
            "sh3_remove_parent_private_guard",
            lambda r: _replace_text(
                r / "frontend" / "js" / "voice-stage-bridge.js",
                "function isParentPrivate(state) {",
                "function isOtherLayer(state) {",
            ),
            "SH3:missing_parent_private_guard",
        ),
        (
            "sh4_lazy_backflow_audio_js_regression",
            lambda r: _prepend_text(
                r / "frontend" / "js" / "sdk-context.js",
                'import { stripSayPrefix } from "./audio.js";\n',
            ),
            "SH4:lazy_static_backflow:js/sdk-context.js->js/audio.js",
        ),
        (
            "sh4_sw_ready_state_guard_removed",
            lambda r: _replace_text(
                r / "frontend" / "app.js",
                'document.readyState === "complete"',
                'document.readyState === "never"',
            ),
            "SH4:sw_missing_ready_state_complete_guard",
        ),
        (
            "sh5_verify_site_release_missing_proxy_contract",
            lambda r: _replace_text(
                r / "tools" / "verify_site_release.py",
                "def verify_site_proxy_contract(",
                "def verify_removed_contract(",
            ),
            "SH5:verify_site_release_missing_proxy_contract",
        ),
        (
            "sh5_ci_missing_sh_guardrail",
            lambda r: _replace_text(
                r / ".github" / "workflows" / "backend-tests.yml",
                "tools/check_site_hosting_proxy_guardrails.py --strict-no-debt",
                "tools/removed_guardrail.py",
            ),
            "SH5:ci_workflow_missing_sh_guardrail",
        ),
        (
            "sh5_e2e_unannotated_fixed_wait",
            lambda r: _append_text(
                r / "frontend_tests" / "test_goal1088_site_hosting_proxy_contract_e2e.py",
                "\n# mutation\npage.wait_for_timeout(1200)\n",
            ),
            "SH5:e2e_fixed_wait:",
        ),
        # === 新增 3 项：自锁 CI 严格参数与零基线配额（防静默降级回宽松模式） ===
        (
            "sh5_ci_drop_strict_no_debt_flag",
            lambda r: _replace_text(
                r / ".github" / "workflows" / "backend-tests.yml",
                "tools/check_site_hosting_proxy_guardrails.py --strict-no-debt",
                "tools/check_site_hosting_proxy_guardrails.py",
            ),
            "SH5:ci_workflow_missing_strict_no_debt",
        ),
        (
            "sh5_ci_drop_strict_proxy_flag",
            lambda r: _replace_text(
                r / ".github" / "workflows" / "backend-tests.yml",
                "tools/verify_site_release.py --zip /tmp/ci-site-release.zip --strict-proxy",
                "tools/verify_site_release.py --zip /tmp/ci-site-release.zip",
            ),
            "SH5:ci_workflow_missing_strict_proxy",
        ),
        (
            "sh5_baseline_reintroduce_debt",
            lambda r: _mutate_json(
                r / "tools" / "site_hosting_proxy_baseline.json",
                lambda d: d["debts"].__setitem__("SH1:site_json_slow_sse_api:click_stage_action", 1),
            ),
            "SH5:baseline_not_empty",
        ),
    ],
)
def test_sh_guardrails_mutation_kill_matrix(tmp_path: Path, case_name: str, mutator, expected_debt_prefix: str):
    """21 项全量反向变异击杀：每条规则改坏后在默认模式与 --strict-no-debt 下均必须严格变红且命中精确 debt_id。"""
    repo = _copy_minimal_repo(tmp_path)
    base_path = repo / "tools" / "site_hosting_proxy_baseline.json"
    # 变异前默认模式与严格模式均必绿（0 债务）
    before = sh_guard.evaluate_guardrails(repo, baseline_path=base_path, strict_no_debt=True)
    assert before["ok"] is True and before["tracked_debt_count"] == 0, f"{case_name} 变异前应严格全绿: {before}"

    # 注入定向反向变异
    mutator(repo)
    for strict in (False, True):
        after = sh_guard.evaluate_guardrails(repo, baseline_path=base_path, strict_no_debt=strict)
        assert after["ok"] is False, f"变异 `{case_name}` 在 strict={strict} 下未被门禁拦截！"
        assert after["tracked_debt_count"] == 0, f"变异 `{case_name}` 不应被基线豁免放行: {after}"
        hit_ids = [item["debt_id"] for item in after["blocking"]]
        assert any(d.startswith(expected_debt_prefix) for d in hit_ids), (
            f"变异 `{case_name}` (strict={strict}) 期望命中前缀 `{expected_debt_prefix}`，实际={hit_ids}"
        )


def test_verify_site_release_proxy_contract_and_strict_mode_cli(tmp_path: Path):
    """验证 tools/verify_site_release.py --strict-proxy：健康包返回 0，慢 SSE 回流包 CLI 真实返回非零退出码 1。"""
    manifest = build_manifest(image=TEST_IMAGE)
    good_zip = write_zip(manifest, tmp_path / "release-clean.zip")

    # 1) 当前 master 健康 zip 在 --strict-proxy 下严格 0 错误 0 告警、CLI 退出码 0
    rep_good = verify_zip_bundle(good_zip, strict_proxy=True)
    assert rep_good["ok"] is True, rep_good
    assert rep_good["warnings"] == []
    assert rep_good["proxy_contract"]["slow_sse_apis"] == []

    cli_good = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "verify_site_release.py"), "--zip", str(good_zip), "--strict-proxy"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_good.returncode == 0, cli_good.stdout + cli_good.stderr

    # 2) G2 反向变异实证：构造包含 click_stage_action -> /api/agent/stage/interact 慢 SSE 的 zip，
    #    CLI 带 --strict-proxy 必须返回非零退出码 1 阻断 CI！
    slow_manifest = copy.deepcopy(manifest)
    slow_manifest["api"].append(
        {
            "name": "click_stage_action",
            "method": "POST",
            "path": "/api/agent/stage/interact",
            "summary": "回退慢 SSE 路径",
            "desc": "回退慢 SSE 路径",
            "needs_approval": False,
        }
    )
    slow_zip = write_zip(slow_manifest, tmp_path / "release-slow-sse.zip")
    cli_slow = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "verify_site_release.py"), "--zip", str(slow_zip), "--strict-proxy"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_slow.returncode == 1, f"慢 SSE zip 在 --strict-proxy 下应返回 1，实际 {cli_slow.returncode}: {cli_slow.stdout}"
    slow_json = json.loads(cli_slow.stdout)
    assert slow_json["ok"] is False
    assert any("click_stage_action" in e for e in slow_json["zip"]["errors"])

    # 3) 反向变异 A：注入纯前端动作 stage_eval 到 api[] -> 默认模式立即阻断
    bad_stage_eval = copy.deepcopy(manifest)
    bad_stage_eval["api"].append({"name": "stage_eval", "method": "POST", "path": "/api/agent/eval", "summary": "bad", "desc": "bad", "needs_approval": False})
    r_bad1 = verify_site_proxy_contract(bad_stage_eval, strict_proxy=False)
    assert r_bad1["ok"] is False
    assert any("stage_eval" in e for e in r_bad1["errors"])

    # 4) 反向变异 B：放宽 sandbox_policy -> 默认模式立即阻断
    bad_sandbox = copy.deepcopy(manifest)
    bad_sandbox["site_agent"]["sandbox_policy"] = "allow-scripts allow-same-origin"
    r_bad2 = verify_site_proxy_contract(bad_sandbox, strict_proxy=False)
    assert r_bad2["ok"] is False
    assert any("sandbox_policy" in e for e in r_bad2["errors"])

    # 5) 反向变异 C：agent 与 site_agent prompt 漂移 -> 默认模式立即阻断
    bad_drift = copy.deepcopy(manifest)
    bad_drift["site_agent"]["system_prompt"] = bad_drift["agent"]["system_prompt"] + " EXTRA"
    r_bad3 = verify_site_proxy_contract(bad_drift, strict_proxy=False)
    assert r_bad3["ok"] is False
    assert any("不一致" in e for e in r_bad3["errors"])


def test_security_boundaries_live_snapshot_private_and_anon_302():
    """安全验证：正式站快照守卫必须拦住公开越权(tier!=private)、非 302 匿名放行与丢权告警。"""
    good_snapshot = {
        "status": "active",
        "permanent": True,
        "tier": "private",
        "paused": False,
        "taken_down": False,
        "staged_version": None,
        "runtime_status": "running",
        "runtime_error": None,
        "approved": True,
        "pending_approval": [],
        "permissions": ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
        "approved_permissions": ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
        "platform_scopes": ["profile:read", "tasks:read", "voice:tts", "voice:asr"],
        "approved_platform_scopes": ["profile:read", "tasks:read", "voice:tts", "voice:asr"],
        "has_agent": True,
        "agent": {"enabled": True, "voice_default_on": True, "system_prompt_length": 3200},
        "warnings": [],
        "dropped_permissions": [],
        "dropped_platform_scopes": [],
        "dropped_agent": False,
        "backend": {"env": {"KIDS_DB": "/data/kids.db", "KIDS_ALLOW_LOCAL_OWNER": "0"}},
    }
    assert verify_live_site_snapshot(good_snapshot, anon_http_status=302)["ok"] is True

    # 变异 1：匿名访问返回 200（未鉴权泄露）-> 必拦
    bad_anon = verify_live_site_snapshot(good_snapshot, anon_http_status=200)
    assert bad_anon["ok"] is False and any("302" in e for e in bad_anon["errors"])

    # 变异 2：tier 被误改为 public -> 必拦
    pub_snap = copy.deepcopy(good_snapshot)
    pub_snap["tier"] = "public"
    bad_pub = verify_live_site_snapshot(pub_snap, anon_http_status=302)
    assert bad_pub["ok"] is False and any("private" in e for e in bad_pub["errors"])

    # 变异 3：KIDS_ALLOW_LOCAL_OWNER 泄露为 '1' -> 必拦
    dev_snap = copy.deepcopy(good_snapshot)
    dev_snap["backend"]["env"]["KIDS_ALLOW_LOCAL_OWNER"] = "1"
    bad_dev = verify_live_site_snapshot(dev_snap, anon_http_status=302)
    assert bad_dev["ok"] is False and any("KIDS_ALLOW_LOCAL_OWNER" in e for e in bad_dev["errors"])


def _mutate_json(path: Path, fn) -> None:
    doc = json.loads(path.read_text("utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", "utf-8")


def _replace_text(path: Path, old: str, new: str) -> None:
    src = path.read_text("utf-8")
    assert old in src, f"测试变异目标文本不存在于 {path}: {old!r}"
    path.write_text(src.replace(old, new, 1), "utf-8")


def _prepend_text(path: Path, prefix: str) -> None:
    path.write_text(prefix + path.read_text("utf-8"), "utf-8")


def _append_text(path: Path, suffix: str) -> None:
    path.write_text(path.read_text("utf-8") + suffix, "utf-8")
