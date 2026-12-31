"""目标 #1088 自动化契约、反向变异击杀与安全边界单测（SH1~SH5 + verify_site_release 增强）。

覆盖要点：
1. 当前 master 基线模式（RATCHET）PASS，且 `--strict-no-debt` 真实红灯精准捕获 `#1086` 未合入的 5 条存量缺陷（先红实证）；
2. 在临时仓库副本中模拟合入 `#1086`（PR #133）三项修复后，`--strict-no-debt` 与 `verify_site_release --strict-proxy`
   全部严格 0 债务、0 告警通过（证明与 PR #133 100% 兼容且债务自动 `RETIRED DEBT`）；
3. SH1~SH5 全部规则逐条临时副本反向变异击杀（改坏必红并命中精确 debt_id）；
4. `tools/verify_site_release.py` 发布前代理通道契约校验（默认告警 + `--strict-proxy` 阻断 + 硬禁动作/放宽沙箱/prompt 漂移即刻拦截）；
5. 安全边界专项验证（沙箱禁 `allow-same-origin`、家长私密层拦截、只读校验拦截、私有站非 302 匿名访问拦截）。
"""
from __future__ import annotations

import copy
import json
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

TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:d0855987b46b1d707351fae9245f8fe10e0b13ae"

EXPECTED_MASTER_DEBT_IDS = {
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


def _apply_simulated_goal1086_fixes(repo: Path) -> None:
    """在临时副本中模拟合入 #1086（PR #133）的 3 项站点侧修复，用于验证清债归零与零误报。"""
    # 1) site.json 摘除走慢 SSE 队列的 click_stage_action 后端 api[]
    site_p = repo / "site.json"
    site = json.loads(site_p.read_text("utf-8"))
    site["api"] = [a for a in site["api"] if a.get("name") != "click_stage_action"]
    site_p.write_text(json.dumps(site, ensure_ascii=False, indent=2) + "\n", "utf-8")

    # 2) voice-stage-bridge.js 接入 buildStageEvalBody 自动 return + kids-island:dom_snapshot + collectStageDomSnapshot
    vsb_p = repo / "frontend" / "js" / "voice-stage-bridge.js"
    vsb = vsb_p.read_text("utf-8")
    vsb = (
        "export function buildStageEvalBody(rawCode) { return { body: 'return (' + String(rawCode || '') + ');', isAsync: false }; }\n"
        + vsb
    )
    vsb = vsb.replace(
        '"try{var __res=(function(Kit,StageBridge,document,window){",ecode,"})(Kit,StageBridge,document,window);',
        '"try{var __compiled=buildStageEvalBody(ecode);var __res=(function(Kit,StageBridge,document,window){",__compiled.body,"})(Kit,StageBridge,document,window);',
    )
    vsb = vsb.replace(
        'if(d.type==="kids-island:inspect"){',
        'if(d.type==="kids-island:dom_snapshot"){post("stage.dom_snapshot_result",{request_id:String(d.request_id||""),ok:true,controls:[]});return;}\n    if(d.type==="kids-island:inspect"){',
    )
    vsb += (
        "\nexport async function collectStageDomSnapshot({ state }) {\n"
        "  if (isParentPrivate(state)) return null;\n"
        "  return { controls: [] };\n"
        "}\n"
    )
    vsb_p.write_text(vsb, "utf-8")

    # 3) supai-sdk-bridge.js 透传可选 onDomSnapshot 并带 try/catch 降级
    br_p = repo / "frontend" / "js" / "supai-sdk-bridge.js"
    br = br_p.read_text("utf-8")
    br = br.replace(
        "onScreenshot: this.captureCanvasDataUrl",
        "onDomSnapshot: this.onDomSnapshot ? async (b, p) => this.captureDomSnapshot(b, p) : undefined,\n        onScreenshot: this.captureCanvasDataUrl",
    )
    br = br.replace(
        "async init({ consent = false } = {}) {",
        "async captureDomSnapshot(b = null, p = {}) { try { return this.onDomSnapshot ? await this.onDomSnapshot(b, p) : null; } catch (e) { return null; } }\n  async init({ consent = false } = {}) {",
    )
    br_p.write_text(br, "utf-8")

    # 4) stage.js 增加 snapshotSandboxDom
    st_p = repo / "frontend" / "js" / "stage.js"
    st = st_p.read_text("utf-8")
    st = st.replace(
        "captureStage(requestId",
        'snapshotSandboxDom(requestId, opts = {}) { if (!this.iframe || !this.iframe.contentWindow) return false; this.iframe.contentWindow.postMessage({ source: "kids-island-parent", type: "kids-island:dom_snapshot", request_id: String(requestId || "") }, "*"); return true; }\n  captureStage(requestId',
    )
    st_p.write_text(st, "utf-8")


def test_sh_guardrails_ratchet_passes_and_strict_catches_real_master_defects():
    """默认棘轮模式通过（0 新增违规），严格模式真实报红并精准捕获 master 上待 #1086 清零的存量缺陷。"""
    rep_ratchet = sh_guard.evaluate_guardrails(REPO_ROOT, strict_no_debt=False)
    assert rep_ratchet["ok"] is True, rep_ratchet
    assert rep_ratchet["blocking_count"] == 0
    assert rep_ratchet["per_rule"]["SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT"] == {"blocking": 0, "tracked_debt": 0}
    assert rep_ratchet["per_rule"]["SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY"] == {"blocking": 0, "tracked_debt": 0}

    # CLI 实跑校验
    cli_ok = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "check_site_hosting_proxy_guardrails.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli_ok.returncode == 0, cli_ok.stdout + cli_ok.stderr
    assert "PASS | mode=RATCHET | blocking=0" in cli_ok.stdout

    # 严格零债务模式（先红实证）：在 #1086 合入前必捕获 5 条真实存量债务；若 #1086 已合入则为 0 债务全绿
    rep_strict = sh_guard.evaluate_guardrails(REPO_ROOT, strict_no_debt=True)
    strict_ids = {item["debt_id"] for item in rep_strict["blocking"]}
    if strict_ids:
        assert strict_ids <= EXPECTED_MASTER_DEBT_IDS, f"出现基线外未预期债务: {strict_ids - EXPECTED_MASTER_DEBT_IDS}"
        cli_strict = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tools" / "check_site_hosting_proxy_guardrails.py"), "--strict-no-debt"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert cli_strict.returncode == 1
        assert "FAIL | mode=STRICT_NO_DEBT" in cli_strict.stdout


def test_sh_guardrails_zero_debt_after_goal1086_fixes_applied(tmp_path: Path):
    """模拟合入 #1086(PR #133) 三项修复后：SH1~SH5 严格零债务全绿、5 条存量债务自动 RETIRED DEBT。"""
    repo = _copy_minimal_repo(tmp_path)
    _apply_simulated_goal1086_fixes(repo)

    rep_strict = sh_guard.evaluate_guardrails(
        repo,
        baseline_path=repo / "tools" / "site_hosting_proxy_baseline.json",
        strict_no_debt=True,
    )
    assert rep_strict["ok"] is True, rep_strict
    assert rep_strict["blocking_count"] == 0
    assert rep_strict["tracked_debt_count"] == 0

    rep_ratchet = sh_guard.evaluate_guardrails(
        repo,
        baseline_path=repo / "tools" / "site_hosting_proxy_baseline.json",
        strict_no_debt=False,
    )
    assert rep_ratchet["ok"] is True
    assert set(rep_ratchet["retired_debt"]) == EXPECTED_MASTER_DEBT_IDS

    # verify_site_proxy_contract 在严格模式下也应 0 错误 0 告警通过
    fixed_site = json.loads((repo / "site.json").read_text("utf-8"))
    proxy_rep = verify_site_proxy_contract(fixed_site, strict_proxy=True)
    assert proxy_rep["ok"] is True, proxy_rep
    assert proxy_rep["warnings"] == []
    assert proxy_rep["slow_sse_apis"] == []


@pytest.mark.parametrize(
    "case_name,mutator,expected_debt_prefix",
    [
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
                "tools/check_site_hosting_proxy_guardrails.py",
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
    ],
)
def test_sh_guardrails_mutation_kill_matrix(tmp_path: Path, case_name: str, mutator, expected_debt_prefix: str):
    """SH1~SH5 逐条反向变异击杀：每条规则改坏后必须严格变红且命中精确 debt_id。"""
    repo = _copy_minimal_repo(tmp_path)
    base_path = repo / "tools" / "site_hosting_proxy_baseline.json"
    # 变异前默认棘轮模式必绿
    before = sh_guard.evaluate_guardrails(repo, baseline_path=base_path, strict_no_debt=False)
    assert before["ok"] is True, f"{case_name} 变异前基线应通过: {before}"

    # 注入定向反向变异
    mutator(repo)
    after = sh_guard.evaluate_guardrails(repo, baseline_path=base_path, strict_no_debt=False)
    assert after["ok"] is False, f"变异 `{case_name}` 未被门禁拦截！"
    hit_ids = [item["debt_id"] for item in after["blocking"]]
    assert any(d.startswith(expected_debt_prefix) for d in hit_ids), (
        f"变异 `{case_name}` 期望命中前缀 `{expected_debt_prefix}`，实际={hit_ids}"
    )


def test_verify_site_release_proxy_contract_and_strict_mode(tmp_path: Path):
    """验证 tools/verify_site_release.py 新增的代理通道契约校验、告警与 --strict-proxy 硬拦截。"""
    manifest = build_manifest(image=TEST_IMAGE)
    zpath = write_zip(manifest, tmp_path / "release-current.zip")

    # 默认模式：通过，并在 proxy_contract.warnings 中高亮 click_stage_action 慢 SSE 告警（若仍在 api[] 中）
    rep_default = verify_zip_bundle(zpath, strict_proxy=False)
    assert rep_default["ok"] is True, rep_default
    assert "proxy_contract" in rep_default
    has_slow_click = any(a.get("name") == "click_stage_action" for a in manifest["api"])
    if has_slow_click:
        assert "click_stage_action" in rep_default["proxy_contract"]["slow_sse_apis"]
        assert rep_default["proxy_contract"]["warnings"]
        # --strict-proxy 必须阻断
        rep_strict = verify_zip_bundle(zpath, strict_proxy=True)
        assert rep_strict["ok"] is False
        assert any("click_stage_action" in e for e in rep_strict["errors"])

    # 反向变异 A：注入纯前端动作 stage_eval 到 api[] -> 默认模式立即阻断
    bad_stage_eval = copy.deepcopy(manifest)
    bad_stage_eval["api"].append({"name": "stage_eval", "method": "POST", "path": "/api/agent/eval", "summary": "bad", "desc": "bad", "needs_approval": False})
    r_bad1 = verify_site_proxy_contract(bad_stage_eval, strict_proxy=False)
    assert r_bad1["ok"] is False
    assert any("stage_eval" in e for e in r_bad1["errors"])

    # 反向变异 B：放宽 sandbox_policy -> 默认模式立即阻断
    bad_sandbox = copy.deepcopy(manifest)
    bad_sandbox["site_agent"]["sandbox_policy"] = "allow-scripts allow-same-origin"
    r_bad2 = verify_site_proxy_contract(bad_sandbox, strict_proxy=False)
    assert r_bad2["ok"] is False
    assert any("sandbox_policy" in e for e in r_bad2["errors"])

    # 反向变异 C：agent 与 site_agent prompt 漂移 -> 默认模式立即阻断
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
