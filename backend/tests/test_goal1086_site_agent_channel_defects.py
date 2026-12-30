"""目标 #1086 站点代理通道 3 项站点侧缺陷修复：契约、预算、安全与反向变异击杀单测。

覆盖：
1. P4 路由契约：`site.json api[]` 已摘除慢速后端队列 click_stage_action（api_count=15<=17），
   三处 system_prompt 字节级一致且预算 0 告警，明确引导直调 site_agent_control(kind='action',action='click_stage_action',...)；
2. 后端兼容与安全隔离：/api/agent/stage/interact 标记 deprecated=True 仍兼容保留，跨用户越权严格 404；
3. P1 & P3 源码契约：voice-stage-bridge.js 含 buildStageEvalBody（零 new Function/eval）与 kids-island:dom_snapshot，
   supai-sdk-bridge.js 透传 onDomSnapshot 异步钩子，stage.js 提供 snapshotSandboxDom；
4. 反向变异击杀：故意把 click_stage_action 塞回 site.json api[] 时，build_site_zip / V5 / V8 三重门禁立即红灯拦截。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_voice_wakeup_v5_guardrails as v5  # noqa: E402
import check_voice_wakeup_v8_guardrails as v8  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT  # noqa: E402
from tools.build_site_zip import (  # noqa: E402
    FORBIDDEN_REDUNDANT_APIS,
    build_manifest,
    validate_release_manifest,
    write_zip,
)
from tools.verify_site_release import verify_zip_bundle  # noqa: E402

OWNER_A = {"x-supai-user-id": "owner-1086-a"}
OWNER_B = {"x-supai-user-id": "owner-1086-b"}
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:goal1086test"


def test_goal1086_site_json_click_action_migrated_to_sdk_and_zero_budget_warnings(tmp_path: Path):
    """P4：site.json 摘除后端慢队列 click_stage_action，三处 prompt 一致且 V5/V8 零告警全绿。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    api_names = {a["name"] for a in site["api"]}
    assert "click_stage_action" not in api_names
    assert "click_stage_action" in FORBIDDEN_REDUNDANT_APIS
    assert "frontend_eval" not in api_names

    p1 = site["agent"]["system_prompt"]
    p2 = site["site_agent"]["system_prompt"]
    assert p1 == p2 == SITE_AGENT_SYSTEM_PROMPT
    assert "site_agent_control(kind='action',action='click_stage_action'" in p1
    assert "site_agent_control(kind='action',action='stage_eval'" in p1
    assert "click_stage_action" in site["agent"]["state_summary_hint"]

    v5_rep = v5.evaluate_v5(REPO_ROOT)
    assert v5_rep["ok"] is True, v5_rep["blocking"]
    assert v5_rep["warnings"] == [], f"不应触发预算告警: {v5_rep['warnings']}"

    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    assert validate_release_manifest(manifest) == []
    zpath = write_zip(manifest, tmp_path / "goal1086.zip")
    zrep = verify_zip_bundle(zpath)
    assert zrep["ok"] is True, zrep
    assert zrep["api_count"] == 15


def test_goal1086_frontend_static_contracts_csp_safe_eval_and_dom_snapshot():
    """P1 & P3：buildStageEvalBody 不使用 new Function/eval（CSP 合规），且 onDomSnapshot 链路闭合。"""
    vsb = (REPO_ROOT / "frontend/js/voice-stage-bridge.js").read_text("utf-8")
    sdk_bridge = (REPO_ROOT / "frontend/js/supai-sdk-bridge.js").read_text("utf-8")
    stage_js = (REPO_ROOT / "frontend/js/stage.js").read_text("utf-8")
    app_js = (REPO_ROOT / "frontend/app.js").read_text("utf-8")
    sdk_actions = (REPO_ROOT / "frontend/js/sdk-actions.js").read_text("utf-8")

    assert "export function buildStageEvalBody(" in vsb
    assert "buildStageEvalBody.toString()" in vsb
    assert 'd.type==="kids-island:dom_snapshot"' in vsb
    assert "export async function collectStageDomSnapshot(" in vsb
    assert "export function formatCompactInteractResult(" in vsb
    # CSP 安全：buildStageEvalBody 实现不得依赖 new Function 或 eval
    fn_start = vsb.index("export function buildStageEvalBody(")
    fn_end = vsb.index("export function buildSandboxHeadSnippet(")
    eval_body_src = vsb[fn_start:fn_end]
    assert "new Function" not in eval_body_src
    assert "eval(" not in eval_body_src

    assert "onDomSnapshot" in sdk_bridge
    assert "captureDomSnapshot" in sdk_bridge
    assert "snapshotSandboxDom(" in stage_js
    assert "pendingDomSnapshotWaiters" in app_js
    assert "stage.dom_snapshot_result" in app_js
    assert "formatCompactInteractResult" in sdk_actions


def test_goal1086_deprecated_interact_endpoint_compat_and_cross_owner_404(tmp_path: Path):
    """后端 /api/agent/stage/interact 标记 deprecated 兼容保留，且严格隔离跨 owner 越权访问。"""
    settings = Settings(
        db_path=tmp_path / "goal1086.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        allow_local_owner=False,
        ai_provider="none",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        openapi = client.get("/openapi.json").json()
        op_post = openapi["paths"]["/api/agent/stage/interact"]["post"]
        assert op_post.get("deprecated") is True

        pa = client.post("/api/profiles", json={"nickname": "甲娃"}, headers=OWNER_A)
        pb = client.post("/api/profiles", json={"nickname": "乙娃"}, headers=OWNER_B)
        assert pa.status_code == 201 and pb.status_code == 201
        pid_a = pa.json()["id"]

        # 无身份头 401
        r_unauth = client.post("/api/agent/stage/interact", json={"profile_id": pid_a, "label": "前进"})
        assert r_unauth.status_code == 401

        # Owner B 跨用户操作 Owner A 档案必须 404
        r_cross = client.post(
            "/api/agent/stage/interact",
            json={"profile_id": pid_a, "label": "前进", "wait_ms": 100},
            headers=OWNER_B,
        )
        assert r_cross.status_code == 404


def test_mutation_goal1086_click_stage_action_backflow_killed_by_all_guardrails(tmp_path: Path):
    """反向变异击杀：若把 click_stage_action 重新塞回 site.json api[]，build_site_zip + V5 + V8 三重门禁必须立即拦截。"""
    # 1. 复制最小仓库副本
    rel_files = sorted(
        set(v8.REQUIRED_FILES)
        | {
            "tools/voice_wakeup_v8_baseline.json",
            "docs/history/goal-999-voice-wakeup-guardrails-v5/design.md",
            "docs/acceptance/goal-999-voice-wakeup-guardrails-v5.md",
            "docs/voice-wakeup-cross-repo-guide.md",
        }
    )
    for rel in rel_files:
        src = REPO_ROOT / rel
        if src.is_file():
            dst = tmp_path / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    for tpl in sorted((REPO_ROOT / "templates_src").glob("*.src.html")):
        dst = tmp_path / "templates_src" / tpl.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tpl, dst)

    # 2. 注入变异：把慢速队列 click_stage_action 塞回 site.json api[]
    site_path = tmp_path / "site.json"
    mutated = json.loads(site_path.read_text("utf-8"))
    mutated["api"].append({
        "name": "click_stage_action",
        "method": "POST",
        "path": "/api/agent/stage/interact",
        "summary": "mutated backflow",
        "needs_approval": False,
        "input_schema": {"type": "object"},
    })
    site_path.write_text(json.dumps(mutated, ensure_ascii=False, indent=2), "utf-8")

    # 3. 验证三重门禁全部红灯击杀
    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    manifest["api"].append({
        "name": "click_stage_action",
        "method": "POST",
        "path": "/api/agent/stage/interact",
        "summary": "mutated backflow",
        "needs_approval": False,
    })
    zip_errs = validate_release_manifest(manifest)
    assert any("click_stage_action" in e for e in zip_errs), zip_errs

    v5_rep = v5.evaluate_v5(tmp_path, rules={"V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT"})
    assert v5_rep["ok"] is False
    assert any(f["id"] == "V19:site_json_click_stage_action_backend_queue_backflow" for f in v5_rep["blocking"]), v5_rep["blocking"]

    v8_rep = v8.evaluate_findings(
        v8.run_all_checks(tmp_path),
        baseline_path=tmp_path / "tools/voice_wakeup_v8_baseline.json",
    )
    assert v8_rep["ok"] is False
    assert any(f["debt_id"] == "V34:site_json_reintroduced_backend_click_stage_action" for f in v8_rep["blocking"]), v8_rep["blocking"]
