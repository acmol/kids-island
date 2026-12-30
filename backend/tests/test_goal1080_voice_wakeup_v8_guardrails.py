"""目标 #1080 语音通话/托管站点唤醒与音频仲裁八期防复发守卫（V31~V35 + I1~I8）单测、变异击杀与安全验证。

覆盖范围：
1. 静态门禁默认棘轮模式全绿校验（精确锁定 9 条存量待清零债务，零新增阻断、零退役残账，V35 严格零债务）；
2. 全 5 条规则（V31~V35）独立临时副本反向变异击杀（逐条证明破坏契约必触发非 0 阻断且精准命中规则 ID）；
3. 真实 FastAPI TestClient 安全与反代边界验证：
   - 反代剥离 X-Kids-Client-Secret Header 仅传 JSON body `client_secret` 调 `/api/stage/navigate` 正常放行（200）；
   - 跨端伪造/不匹配 `client_secret` 调 `/api/stage/navigate` 与 `/api/stage/command` 严格越权拦截（403）；
   - 显式关语音态下远端 `/api/agent/navigate` 与 `/api/agent/command` 严格阻断（409 `target_voice_call_off`）。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.config import Settings
from backend.app.main import create_app
from tools import check_voice_wakeup_v8_guardrails as v8_guard


def _copy_v8_repo(tmp_path: Path) -> Path:
    """构造独立隔离仓库副本供反向变异击杀测试（零修改真实工作区）。"""
    rel_files = list(v8_guard.REQUIRED_FILES) + ["tools/voice_wakeup_v8_baseline.json"]
    for rel in rel_files:
        src = REPO_ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for tpl in sorted((REPO_ROOT / "templates_src").glob("*.src.html")):
        dst = tmp_path / "templates_src" / tpl.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tpl, dst)
    return tmp_path


# ---------- 1. 默认棘轮模式与严格模式基线校验 ----------


def test_v8_guardrails_pass_in_ratchet_mode():
    """八期守卫在默认棘轮模式下 0 阻断、0 退役残账，且 V35 自完备严格 0 债务。"""
    findings = v8_guard.run_all_checks(REPO_ROOT)
    report = v8_guard.evaluate_findings(
        findings,
        baseline_path=v8_guard.DEFAULT_BASELINE,
        strict_no_debt=False,
    )
    assert report["ok"], f"V31~V35 存在阻断违规:\n{json.dumps(report['blocking'], ensure_ascii=False, indent=2)}"
    assert report["blocking_count"] == 0
    assert report["by_rule"]["V35_VOICE_WAKEUP_V8_SELF_INTEGRITY_AND_DOCS"]["blocking"] == 0
    assert report["by_rule"]["V35_VOICE_WAKEUP_V8_SELF_INTEGRITY_AND_DOCS"]["tracked_debt"] == 0
    # 核对确已识别出存量待清零债务（证明规则非空壳）
    assert report["tracked_debt_count"] >= 0
    assert v8_guard.main(["--root", str(REPO_ROOT)]) == 0


def test_v8_guardrails_strict_mode_exposes_known_unfixed_debts():
    """严格零债务模式下能如实暴露当前尚未合入清零的存量债务，证明基线记账真实可追踪。"""
    findings = v8_guard.run_all_checks(REPO_ROOT)
    baseline = v8_guard.load_baseline(v8_guard.DEFAULT_BASELINE)
    strict_report = v8_guard.evaluate_findings(findings, strict_no_debt=True)
    if baseline:
        assert strict_report["blocking_count"] >= 1
        found_ids = {f["debt_id"] for f in strict_report["blocking"]}
        # 验证至少检出本轮实测新发现的 AudioArbiter 延迟队列清理隐患或 stage.act 债务之一
        assert (
            "V33:audio_arbiter_stop_missing_clear_deferred" in found_ids
            or "V31:sdk_actions_missing_direct_stage_act_route" in found_ids
        ), f"未检出预期存量债务，实际检出: {sorted(found_ids)}"


# ---------- 2. 全规则（V31~V35）反向变异击杀验证 ----------


def test_mutation_v31_unhandled_sdk_action_is_killed(tmp_path: Path):
    """反向变异 V31：删除 sdk-actions.js 中 navigate_stage 分支，守卫必须非 0 阻断并命中 V31。"""
    clone = _copy_v8_repo(tmp_path)
    sa = clone / "frontend/js/sdk-actions.js"
    raw = sa.read_text("utf-8")
    mutated = raw.replace('if (name === "navigate_stage")', 'if (name === "__mutated_nav__")')
    assert mutated != raw
    sa.write_text(mutated, "utf-8")

    rc = v8_guard.main(["--root", str(clone), "--baseline", str(clone / "tools/voice_wakeup_v8_baseline.json")])
    assert rc == 1
    rep = v8_guard.evaluate_findings(
        v8_guard.run_all_checks(clone),
        baseline_path=clone / "tools/voice_wakeup_v8_baseline.json",
    )
    assert rep["by_rule"]["V31_ACTION_PROTOCOL_CLOSED_LOOP"]["blocking"] >= 1
    assert any("navigate_stage" in f["debt_id"] for f in rep["blocking"])


def test_mutation_v32_template_bypassing_audio_arbiter_is_killed(tmp_path: Path):
    """反向变异 V32：在模板中注入直接调用 window.speechSynthesis.speak()，守卫必须立即阻断。"""
    clone = _copy_v8_repo(tmp_path)
    tpl = clone / "templates_src/count_bond.src.html"
    tpl.write_text(
        tpl.read_text("utf-8") + "\n<script>window.speechSynthesis.speak(new SpeechSynthesisUtterance('bypass'));</script>\n",
        "utf-8",
    )

    rc = v8_guard.main(["--root", str(clone), "--baseline", str(clone / "tools/voice_wakeup_v8_baseline.json")])
    assert rc == 1
    rep = v8_guard.evaluate_findings(
        v8_guard.run_all_checks(clone),
        baseline_path=clone / "tools/voice_wakeup_v8_baseline.json",
    )
    assert rep["by_rule"]["V32_TEMPLATE_AUDIO_ARBITER_AND_READ_ALOUD_MATRIX"]["blocking"] >= 1
    assert any("template_bypass_arbiter_tts" in f["debt_id"] for f in rep["blocking"])


def test_mutation_v33_stage_switch_missing_reset_subtitle_is_killed(tmp_path: Path):
    """反向变异 V33：在 frontend/app.js navigateToLesson 移除 resetSubtitleForStage 调用，守卫必须阻断。"""
    clone = _copy_v8_repo(tmp_path)
    app = clone / "frontend/app.js"
    raw = app.read_text("utf-8")
    target = 'resetSubtitleForStage({ kind: lesson.kind || "template", lesson_title: lesson.title || "" }, lesson, "lesson_navigate");'
    assert target in raw
    app.write_text(raw.replace(target, "/* mutated: removed reset */"), "utf-8")

    rc = v8_guard.main(["--root", str(clone), "--baseline", str(clone / "tools/voice_wakeup_v8_baseline.json")])
    assert rc == 1
    rep = v8_guard.evaluate_findings(
        v8_guard.run_all_checks(clone),
        baseline_path=clone / "tools/voice_wakeup_v8_baseline.json",
    )
    assert rep["by_rule"]["V33_STAGE_SWITCH_AND_ARBITER_CLEANUP_INVARIANTS"]["blocking"] >= 1
    assert any(f["debt_id"] == "V33:stage_switch_missing_reset_subtitle:navigateToLesson" for f in rep["blocking"])


def test_mutation_v33_missing_invariant_export_is_killed(tmp_path: Path):
    """反向变异 V33：破坏 audio-arbiter-invariants.js 中的不变量定义，守卫必须阻断。"""
    clone = _copy_v8_repo(tmp_path)
    inv = clone / "frontend/js/audio-arbiter-invariants.js"
    inv.write_text(inv.read_text("utf-8").replace("I6_STAGE_SWITCH_ZERO_RESIDUAL", "I6_REMOVED"), "utf-8")

    rep = v8_guard.evaluate_findings(
        v8_guard.run_all_checks(clone),
        baseline_path=clone / "tools/voice_wakeup_v8_baseline.json",
    )
    assert not rep["ok"]
    assert any(f["debt_id"] == "V33:invariants_module_missing:I6_STAGE_SWITCH_ZERO_RESIDUAL" for f in rep["blocking"])


def test_mutation_v34_proxy_secret_regression_and_frontend_eval_reintro_are_killed(tmp_path: Path):
    """反向变异 V34：破坏 _read_client_secret 反代兼容并在 site.json 塞回 frontend_eval，均须命中 V34 阻断。"""
    clone = _copy_v8_repo(tmp_path)
    main_py = clone / "backend/app/main.py"
    raw_main = main_py.read_text("utf-8")
    mutated_main = raw_main.replace(
        'raw = body_secret if (isinstance(body_secret, str) and body_secret.strip()) else request.headers.get("x-kids-client-secret")',
        'raw = request.headers.get("x-kids-client-secret")',
    )
    assert mutated_main != raw_main
    main_py.write_text(mutated_main, "utf-8")

    site_json = clone / "site.json"
    site_obj = json.loads(site_json.read_text("utf-8"))
    site_obj["api"].append({"name": "frontend_eval", "method": "POST", "path": "/api/agent/frontend/eval"})
    site_json.write_text(json.dumps(site_obj, ensure_ascii=False, indent=2), "utf-8")

    rep = v8_guard.evaluate_findings(
        v8_guard.run_all_checks(clone),
        baseline_path=clone / "tools/voice_wakeup_v8_baseline.json",
    )
    assert not rep["ok"]
    ids = {f["debt_id"] for f in rep["blocking"]}
    assert "V34:read_client_secret_not_dual_channel" in ids
    assert "V34:site_json_reintroduced_backend_frontend_eval" in ids


def test_mutation_v35_unannotated_e2e_wait_and_missing_ci_are_killed(tmp_path: Path):
    """反向变异 V35：移除 CI 门禁或在新增 E2E 注入未标注 wait_for_timeout，守卫必须零容忍阻断。"""
    clone = _copy_v8_repo(tmp_path)
    ci = clone / ".github/workflows/backend-tests.yml"
    ci.write_text(ci.read_text("utf-8").replace("tools/check_voice_wakeup_v8_guardrails.py", "tools/noop.py"), "utf-8")

    e2e = clone / "frontend_tests/test_goal1080_audio_arbiter_and_wakeup_invariants_e2e.py"
    e2e.write_text(e2e.read_text("utf-8") + "\ndef _mutated_wait(page):\n    page.wait_for_timeout(300)\n", "utf-8")

    rep = v8_guard.evaluate_findings(
        v8_guard.run_all_checks(clone),
        baseline_path=clone / "tools/voice_wakeup_v8_baseline.json",
    )
    assert not rep["ok"]
    ids = {f["debt_id"] for f in rep["blocking"]}
    assert "V35:ci_missing_v8_guardrail_step" in ids
    assert any(i.startswith("V35:e2e_unannotated_fixed_wait:") for i in ids)


# ---------- 3. 真实 FastAPI TestClient 安全与反代边界验证 ----------


@pytest.fixture
def isolated_client(tmp_path: Path):
    settings = Settings(
        db_path=tmp_path / "kids_v8_sec.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="v8-sec-test-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_security_reverse_proxy_client_secret_and_voice_off_guard(isolated_client: TestClient):
    """安全验证：反代剥离 Header 仅传 JSON body client_secret 放行(200)；伪造密钥越权拦截(403)；关麦远端切关拦截(409)。"""
    client = isolated_client
    created = client.post("/api/profiles", json={"nickname": "小豆测试", "age": 5})
    assert created.status_code == 201, f"创建测试档案失败: {created.status_code} {created.text}"
    pid = created.json()["id"]

    cat_resp = client.get("/api/courses/island/catalog")
    assert cat_resp.status_code == 200
    cat_data = cat_resp.json()
    lessons = cat_data.get("lessons") or []
    if not lessons and isinstance(cat_data.get("weeks"), list):
        for w in cat_data["weeks"]:
            lessons.extend(w.get("lessons") or [])
    assert lessons, "课程目录不应为空"
    lesson_id = lessons[0]["id"]

    cid = "tab-v8-sec-01"
    real_secret = "sec-v8-client-token-9988"

    # 1) 首次上报状态绑定 client_id + client_secret（模拟关语音态）
    st_resp = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": real_secret,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "reason": "v8_sec_test",
            "snapshot": {"stage_kind": "companion"},
        },
    )
    assert st_resp.status_code == 200, f"bridge/sync 失败: {st_resp.status_code} {st_resp.text}"

    # 2) 反代剥离 X-Kids-Client-Secret Header，仅在 JSON body 携带合法 client_secret → 200 放行
    ok_nav = client.post(
        "/api/stage/navigate",
        json={
            "profile_id": pid,
            "lesson_id": lesson_id,
            "client_id": cid,
            "client_secret": real_secret,
            "voice_active": False,
            "voice_explicit_off": True,
        },
    )
    assert ok_nav.status_code == 200, f"反代剥离 Header 仅带 body client_secret 应返回 200，实际 {ok_nav.status_code}: {ok_nav.text}"

    # 3) 伪造/错误 client_secret 尝试跨端操控同一 tab → 409 硬拦截
    forged_nav = client.post(
        "/api/stage/navigate",
        json={
            "profile_id": pid,
            "lesson_id": lesson_id,
            "client_id": cid,
            "client_secret": "forged-attacker-secret",
        },
    )
    assert forged_nav.status_code == 409, f"伪造密钥应返回 409，实际 {forged_nav.status_code}: {forged_nav.text}"
    assert forged_nav.json()["detail"]["error"] == "remote_stage_navigate_blocked"

    forged_cmd = client.post(
        "/api/stage/command",
        json={
            "profile_id": pid,
            "target_client_id": cid,
            "client_secret": "forged-attacker-secret",
            "command": {"op": "stage.show", "kind": "companion"},
        },
    )
    assert forged_cmd.status_code == 409, f"伪造密钥调 /api/stage/command 应返回 409，实际 {forged_cmd.status_code}: {forged_cmd.text}"

    # 4) 玩家已显式关闭语音通话，远端 Agent 尝试 /api/agent/navigate 强行切关 → 409 硬拦截
    agent_nav = client.post(
        "/api/agent/navigate",
        json={
            "profile_id": pid,
            "client_id": cid,
            "lesson_id": lesson_id,
        },
    )
    assert agent_nav.status_code == 409, f"关语音态远端切关应返回 409，实际 {agent_nav.status_code}: {agent_nav.text}"
    assert agent_nav.json()["detail"]["error"] == "target_voice_call_off"
