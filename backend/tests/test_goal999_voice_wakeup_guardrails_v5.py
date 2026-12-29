"""目标 #999 启蒙岛语音通话与唤醒链路五期防复发静态守卫（V18~V22）单测与反向变异验证。

覆盖：
1. 当前真实仓库五期守卫 V18~V22 100% 全绿 + 资源预算结构化体检输出合法；
2. 逐条规则反向变异验证（临时副本破坏被守卫条件 -> 对应规则立即红灯阻断）：
   - V18: site.json 回流 frontend_eval；StageManager._cleanup() 静默清空 _pendingEvals 丢失 onEvalCancelled；
   - V19: stage-eval-action.js 运行时 ev.dom_mutated 漏掉后端 /game-sessions/taint；main.py next_choices 重新误绑 not js_injected；
   - V20: deliverSilentUserAction 误设 notifyAgent: true；SupaiSdkBridge.syncUserAction 丢失 _canOutboundToAgent() 关麦门控；
   - V21: frontend/app.js 静态 import 按需模块 lesson-result.js / voice-stage-bridge.js；site.json system_prompt 超 4000 字或 api[] 超 20 个；
   - V22: 缺失五期复盘文档或 backend-tests.yml 缺失五期门禁接线；
3. 后端交互桥协同与只读/污点/快退契约集成回归：
   - 离线/无活跃前端时 /api/agent/frontend/eval 0ms 快退（timed_out=False, failure_reason="no_active_client"）；
   - 只读 eval 零污点、运行时 dom_mutated 同步后端补标污点、通关三关推荐 next_choices 与 js_injected 解耦且暴露给 get_stage_state。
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

import check_voice_wakeup_v3_guardrails as v3  # noqa: E402
import check_voice_wakeup_v5_guardrails as v5  # noqa: E402
from backend.app.main import app_factory  # noqa: E402


def _copy_guardrail_files(dst: Path) -> None:
    rel_files = (
        "site.json",
        ".github/workflows/backend-tests.yml",
        "backend/app/agent_bridge.py",
        "backend/app/eval_safety.py",
        "backend/app/main.py",
        "backend/app/tonglu.py",
        "docs/history/goal-999-voice-wakeup-guardrails-v5/design.md",
        "docs/acceptance/goal-999-voice-wakeup-guardrails-v5.md",
        "docs/voice-wakeup-cross-repo-guide.md",
    )
    for rel in rel_files:
        src = REPO_ROOT / rel
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
    shutil.copytree(REPO_ROOT / "frontend", dst / "frontend")


def test_v5_guardrails_pass_clean_on_repo_and_emit_structured_budgets():
    rep = v5.evaluate_v5(REPO_ROOT)
    assert rep["ok"] is True, f"五期守卫必须全绿: {rep['blocking']}"
    assert rep["blocking_count"] == 0

    b = rep["budgets"]
    assert b["system_prompt"]["all_three_equal"] is True
    assert b["system_prompt"]["length"] <= v5.SYSTEM_PROMPT_HARD_LIMIT
    assert b["state_summary_hint"]["length"] <= v5.STATE_SUMMARY_HINT_HARD_LIMIT
    assert b["api_count"]["count"] <= v5.API_COUNT_HARD_LIMIT
    assert b["first_screen_shell"]["leaked_lazy_modules"] == []
    assert b["first_screen_shell"]["total_wire_bytes"] <= v5.SHELL_WIRE_HARD_LIMIT_BYTES
    assert b["first_screen_shell"]["lazy_modules_count"] == len(v5.ALL_LAZY_MODULES)

    # 同步确认三期 V9 也覆盖新拆懒加载模块且全绿
    v3_rep = v3.evaluate_v3_guardrails(REPO_ROOT)
    assert v3_rep["ok"] is True, f"三期守卫必须保持全绿: {v3_rep['blocking']}"
    for mod in ("js/lesson-result.js", "js/voice-stage-bridge.js", "js/action-sync.js"):
        assert mod in v3.FORBIDDEN_FIRST_SCREEN_IMPORTS


def test_v18_mutation_catches_legacy_eval_api_and_silent_cleanup_drop(tmp_path: Path):
    _copy_guardrail_files(tmp_path)
    assert v5.evaluate_v5(tmp_path, rules={"V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT"})["ok"] is True

    # 变异 1：site.json 回流 frontend_eval
    site_p = tmp_path / "site.json"
    site = json.loads(site_p.read_text("utf-8"))
    site["api"].append({"name": "frontend_eval", "path": "/api/agent/frontend/eval", "method": "POST", "summary": "legacy"})
    site_p.write_text(json.dumps(site, ensure_ascii=False), "utf-8")
    r1 = v5.evaluate_v5(tmp_path, rules={"V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT"})
    assert r1["ok"] is False
    assert any("V18:forbidden_legacy_eval_api:frontend_eval" == f["id"] for f in r1["blocking"])

    # 变异 2：StageManager._cleanup() 静默丢弃 _pendingEvals（丢失 onEvalCancelled）
    stage_p = tmp_path / "frontend" / "js" / "stage.js"
    stage_p.write_text(
        stage_p.read_text("utf-8").replace("this.options.onEvalCancelled", "null"),
        "utf-8",
    )
    r2 = v5.evaluate_v5(tmp_path, rules={"V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT"})
    assert r2["ok"] is False
    assert any("stage_cleanup_silent_drop_pending_evals" in f["id"] for f in r2["blocking"])


def test_v19_mutation_catches_dom_mutated_missing_backend_taint_and_post_clear_coupling(tmp_path: Path):
    _copy_guardrail_files(tmp_path)
    assert v5.evaluate_v5(tmp_path, rules={"V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT"})["ok"] is True

    # 变异 1：删掉 stage-eval-action.js 中 ev.dom_mutated 时的后端 /game-sessions/taint 补标
    sea_p = tmp_path / "frontend" / "js" / "stage-eval-action.js"
    sea_src = sea_p.read_text("utf-8")
    idx = sea_src.index("ev.dom_mutated")
    mutated_sea = sea_src[:idx] + sea_src[idx:].replace("/game-sessions/taint", "/noop", 1)
    sea_p.write_text(mutated_sea, "utf-8")
    r1 = v5.evaluate_v5(tmp_path, rules={"V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT"})
    assert r1["ok"] is False
    assert any(f["id"] == "V19:dom_mutated_missing_backend_taint_post" for f in r1["blocking"])

    # 变异 2：backend/app/main.py 通关三关推荐重新误绑 not js_injected
    main_p = tmp_path / "backend" / "app" / "main.py"
    main_src = main_p.read_text("utf-8")
    main_p.write_text(
        main_src.replace(
            'if r.score >= 40 and play_mode == "normal":',
            'if r.score >= 40 and play_mode == "normal" and not js_injected:',
            1,
        ),
        "utf-8",
    )
    r2 = v5.evaluate_v5(tmp_path, rules={"V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT"})
    assert r2["ok"] is False
    assert any(f["id"] == "V19:post_clear_choices_coupled_to_js_injected" for f in r2["blocking"])


def test_v20_mutation_catches_silent_sync_forcing_speech_and_voice_off_leak(tmp_path: Path):
    _copy_guardrail_files(tmp_path)
    assert v5.evaluate_v5(tmp_path, rules={"V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT"})["ok"] is True

    # 变异 1：deliverSilentUserAction 错改 notifyAgent: true（强触发语音说话）
    sc_p = tmp_path / "frontend" / "js" / "sdk-context.js"
    sc_src = sc_p.read_text("utf-8")
    sc_p.write_text(
        sc_src.replace('notifyAgent: false, silent: true, eventType: "user_action"', 'notifyAgent: true, silent: true, eventType: "user_action"', 1),
        "utf-8",
    )
    r1 = v5.evaluate_v5(tmp_path, rules={"V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT"})
    assert r1["ok"] is False
    assert any(f["id"] == "V20:deliverSilentUserAction_forces_notifyAgent_true" for f in r1["blocking"])

    # 变异 2：SupaiSdkBridge.syncUserAction 去掉关麦门控 _canOutboundToAgent
    sb_p = tmp_path / "frontend" / "js" / "supai-sdk-bridge.js"
    sb_src = sb_p.read_text("utf-8")
    sync_pos = sb_src.index("syncUserAction(ev = {}")
    sb_p.write_text(
        sb_src[:sync_pos] + sb_src[sync_pos:].replace("if (!this._canOutboundToAgent())", "if (false)", 1),
        "utf-8",
    )
    r2 = v5.evaluate_v5(tmp_path, rules={"V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT"})
    assert r2["ok"] is False
    assert any(f["id"] == "V20:syncUserAction_unprotected_when_voice_off" for f in r2["blocking"])

    # 变异 3：app.js 将 voice_call_woke 打断条件收窄回 prevStatus === "waking"（经 standby/connecting 中转时叠音漏打断）
    app_p = tmp_path / "frontend" / "app.js"
    app_src = app_p.read_text("utf-8")
    app_p.write_text(
        app_src.replace(
            'nextVc.status === "connected" && prevStatus !== "connected"',
            'nextVc.status === "connected" && prevStatus === "waking"',
            1,
        ),
        "utf-8",
    )
    r3 = v5.evaluate_v5(tmp_path, rules={"V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT"})
    assert r3["ok"] is False
    assert any(f["id"] == "V20:app_narrow_waking_interrupt_condition" for f in r3["blocking"])


def test_v21_mutation_catches_lazy_module_backflow_and_site_json_budget_overflow(tmp_path: Path):
    _copy_guardrail_files(tmp_path)
    assert v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})["ok"] is True

    # 变异 1：app.js 静态 import 懒加载模块 lesson-result.js 与 voice-stage-bridge.js
    app_p = tmp_path / "frontend" / "app.js"
    app_p.write_text(
        'import { createLessonResultHandlers } from "./js/lesson-result.js";\n'
        'import { isReadonlyJsSnippet } from "./js/voice-stage-bridge.js";\n'
        + app_p.read_text("utf-8"),
        "utf-8",
    )
    r1 = v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})
    assert r1["ok"] is False
    ids1 = {f["id"] for f in r1["blocking"]}
    assert "V21:lazy_module_leaked_into_first_screen:js/lesson-result.js" in ids1
    assert "V21:lazy_module_leaked_into_first_screen:js/voice-stage-bridge.js" in ids1

    # 变异 2：site.json 超健康上限（>3400 字 / >17 API）与超平台硬上限（>4000 字 / >20 API）
    site_p = tmp_path / "site.json"
    site = json.loads(site_p.read_text("utf-8"))
    site["agent"]["system_prompt"] += "超" * (4050 - len(site["agent"]["system_prompt"]))
    while len(site["api"]) <= 20:
        idx = len(site["api"]) + 1
        site["api"].append({"name": f"extra_api_{idx}", "path": f"/api/extra/{idx}", "method": "GET", "summary": "overflow"})
    site_p.write_text(json.dumps(site, ensure_ascii=False), "utf-8")
    r2 = v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})
    assert r2["ok"] is False
    ids2 = {f["id"] for f in r2["blocking"]}
    assert "V21:system_prompt_exceeds_3400" in ids2
    assert "V21:system_prompt_exceeds_4000" in ids2
    assert "V21:api_count_exceeds_17" in ids2
    assert "V21:api_count_exceeds_20" in ids2


def test_v22_mutation_catches_missing_ci_wiring(tmp_path: Path):
    _copy_guardrail_files(tmp_path)
    assert v5.evaluate_v5(tmp_path, rules={"V22_VOICE_WAKEUP_V5_DOCS_AND_CI_INTEGRATION_GUARD"})["ok"] is True

    wf_p = tmp_path / ".github" / "workflows" / "backend-tests.yml"
    wf_p.write_text(wf_p.read_text("utf-8").replace("check_voice_wakeup_v5_guardrails.py", "removed.py"), "utf-8")
    r = v5.evaluate_v5(tmp_path, rules={"V22_VOICE_WAKEUP_V5_DOCS_AND_CI_INTEGRATION_GUARD"})
    assert r["ok"] is False
    assert any("backend-tests.yml" in f["id"] for f in r["blocking"])


def test_backend_eval_fast_fail_readonly_taint_and_post_clear_choices_contract(tmp_path: Path, monkeypatch):
    """端到端后端契约：无活跃前端 0ms 快退 + 运行时 dom_mutated 补标污点 + 通关三关推荐与 js_injected 解耦。"""
    monkeypatch.setenv("KIDS_DB", str(tmp_path / "v5_contract.db"))
    monkeypatch.setenv("KIDS_ALLOW_LOCAL_OWNER", "1")
    app = app_factory()
    with TestClient(app) as client:
        created = client.post("/api/profiles", json={"nickname": "五期测试宝", "theme": "sun"})
        assert created.status_code == 201
        pid = created.json()["id"]

        # 1. 无活跃前端时 /api/agent/frontend/eval 必须 0ms 快速失败，绝不 timed_out=True
        ev_fail = client.post(
            "/api/agent/frontend/eval",
            json={"profile_id": pid, "code": "document.title", "readonly": True, "wait_ms": 1500},
        )
        assert ev_fail.status_code == 200
        d = ev_fail.json()
        assert d["status"] == "failed"
        assert d["timed_out"] is False
        assert d["failure_reason"] == "no_active_client"
        assert d["elapsed_ms"] < 500

        # 2. 启动 w08-coding-classify 会话 -> 运行时 dom_mutated 补标污点 -> 结算仍必须返回 3 关推荐 next_choices
        started = client.post(
            f"/api/profiles/{pid}/game-sessions/start",
            json={"lesson_id": "w08-coding-classify", "title": "给小动物分一分", "domain": "coding", "template": "classify_lab", "source_type": "builtin"},
        )
        assert started.status_code == 200
        s_body = started.json()
        sid = (s_body.get("session") or s_body)["session_id"]

        taint_res = client.post(
            f"/api/profiles/{pid}/frontend/eval/result",
            json={
                "request_id": "eval-sdk-dom-mutated-test",
                "client_id": "tab-v5",
                "ok": True,
                "result": "sneaky",
                "dom_mutated": True,
            },
        )
        assert taint_res.status_code == 200

        settled = client.post(
            f"/api/profiles/{pid}/lesson-result",
            json={
                "lesson_id": "w08-coding-classify",
                "pack_id": "age-4-5",
                "domain": "coding",
                "template": "classify_lab",
                "score": 100,
                "attempts": 6,
                "wrong_count": 0,
                "duration_sec": 30,
                "game_session_id": sid,
            },
        )
        assert settled.status_code == 200
        sdata = settled.json()
        # 防作弊默认清零仍在，但通关三关推荐绝不被 js_injected 吞掉！
        assert sdata["stars_awarded"] == 0
        assert sdata["decision_status"] == "default_zero_js_injected"
        nc = sdata.get("next_choices")
        assert nc and len(nc.get("items") or []) == 3
        assert nc["items"][0]["lesson_id"] == "w12-coding-eco"
