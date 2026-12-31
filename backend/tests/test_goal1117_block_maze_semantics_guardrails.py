"""目标 #1117 后端语义不变量与反向变异守卫测试：block_maze 执行引擎 BMS1~BMS6 严格零债务。

覆盖：
1. 生产仓库运行 tools/check_block_maze_semantics_guardrails.py（Python API + CLI --json）必须 0 blocking 通过，
   覆盖全仓 >= 80 个 block_maze 子关（56 Classic + 24 Level 1B）；
2. BMS1~BMS6 逐条在隔离临时副本中注入真实语义/契约/配置/CI 破坏变异，验证 100% 红灯拦截：
   - BMS1 变异：回退后端 `allow_early_win` 为旧 `not has_end_checks`（精确重演 #1113 故障），必在 6 关触发红灯；
   - BMS2 变异：将 `allow_early_win` 误放开为恒 `True` 导致纯画笔关漏判 `pen_extra`，必在 6 个纯画笔关触发红灯；
   - BMS3 变异：破坏致命水洼中断（不设 `st.halted = True`）与取消递归栈上限，必被 BMS3 拦截；
   - BMS4 变异：篡改前端 `allowEarlyWin` 契约与 `checkGoals1B` 失败原因码优先级顺序，必被 BMS4 拦截；
   - BMS5 变异：破坏某关卡地图连通性（封死终点）及截断关卡数量低于 80，必被 BMS5 拦截；
   - BMS6 变异：从 CI 工作流移除门禁命令并在 #1117 E2E 中注入 `wait_for_timeout`，必被 BMS6 拦截；
3. 安全验证：原始课程包 JSON 静态访问返回 404、路径穿越拦截、site.json 4 项权限与 4 项 scopes 完好。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_block_maze_semantics_guardrails as bms_guard  # noqa: E402


def _make_mini_repo(tmp_path: Path) -> Path:
    """复制最小完整运行集（含全仓 courses JSON + 前后端源码 + 门禁文件）到隔离临时目录。"""
    mini = tmp_path / "repo"
    files = [
        "tools/check_block_maze_semantics_guardrails.py",
        "tools/block_maze_solver.py",
        "backend/app/block_maze_level1b.py",
        "templates_src/block_maze.src.html",
        "templates/block_maze.html",
        "templates_src/kit.css",
        "templates_src/kit.js",
        "backend/tests/test_goal1117_block_maze_semantics_guardrails.py",
        "frontend_tests/test_goal1117_block_maze_semantics_e2e.py",
        "docs/postmortems/goal-1117-block-maze-semantics-reflection.md",
        "docs/acceptance/goal-1117-block-maze-semantics-guardrails.md",
        ".github/workflows/backend-tests.yml",
    ]
    for rel in files:
        src = REPO_ROOT / rel
        dst = mini / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    # 完整复制 courses/ 以支持全仓 >= 80 关真实执行扫描
    shutil.copytree(REPO_ROOT / "courses", mini / "courses")
    return mini


def test_goal1117_semantics_guardrails_pass_strictly_on_repo():
    """核心门禁：BMS1~BMS6 在当前仓库严格 0 blocking 通过（含 CLI --json 退出码 0）。"""
    res = bms_guard.run_all_checks(REPO_ROOT)
    assert res["ok"] is True, f"BMS1~BMS6 存在阻断项:\n{json.dumps(res['findings'], ensure_ascii=False, indent=2)}"
    assert res["blocking"] == 0
    assert res["levels_checked"] >= 80
    assert res["classic_levels"] >= 56
    assert res["level1b_levels"] >= 24
    for rule in bms_guard.ALL_RULES:
        assert res["by_rule"][rule] == 0

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "check_block_maze_semantics_guardrails.py"), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI 返回非 0:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    cli_json = json.loads(proc.stdout)
    assert cli_json["ok"] is True and cli_json["blocking"] == 0 and cli_json["levels_checked"] >= 80


def test_goal1117_mutation_bms1_catches_goal1113_instant_win_regression(tmp_path: Path):
    """反向变异 BMS1：回退 allow_early_win 为旧 not has_end_checks，精准击杀 6 个 var/list 关 + #1113 场景。"""
    mini = _make_mini_repo(tmp_path)
    py_path = mini / "backend" / "app" / "block_maze_level1b.py"
    txt = py_path.read_text("utf-8")
    assert "allow_early_win = (not has_end_checks) or lv.require_goal" in txt
    mutated = txt.replace(
        "allow_early_win = (not has_end_checks) or lv.require_goal",
        "allow_early_win = not has_end_checks",
        1,
    )
    py_path.write_text(mutated, "utf-8")

    res = bms_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BMS1_GOAL_ARRIVAL_INSTANT_WIN_ALL_80_LEVELS"] >= 7
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bms1:goal1113-maze-g4-list-01-midloop-win" in ids
    assert any(fid.startswith("bms1:l1b-instant-win-broken:maze-g4-var-01[0]:") for fid in ids)
    assert any(fid.startswith("bms1:l1b-instant-win-broken:maze-g4-list-01[1]:") for fid in ids)


def test_goal1117_mutation_bms2_catches_pure_pen_premature_win_leak(tmp_path: Path):
    """反向变异 BMS2：把 allow_early_win 误设为恒 True，导致纯画笔关漏判 pen_extra，必被 BMS2 击杀。"""
    mini = _make_mini_repo(tmp_path)
    py_path = mini / "backend" / "app" / "block_maze_level1b.py"
    txt = py_path.read_text("utf-8")
    mutated = txt.replace(
        "allow_early_win = (not has_end_checks) or lv.require_goal",
        "allow_early_win = True",
        1,
    )
    py_path.write_text(mutated, "utf-8")

    res = bms_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BMS2_END_CONDITION_AND_PURE_PEN_STRICTNESS"] >= 6
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bms2:pen-extra-leaked:maze-g4-pen-02[0]" in ids
    assert "bms2:pen-extra-leaked:maze-g4-pen-02[1]" in ids


def test_goal1117_mutation_bms3_catches_broken_hazard_and_recursion_guards(tmp_path: Path):
    """反向变异 BMS3：破坏水洼致命截断（不设 halted=True）并破坏递归栈深度上限，必被 BMS3 击杀。"""
    mini = _make_mini_repo(tmp_path)
    py_path = mini / "backend" / "app" / "block_maze_level1b.py"
    txt = py_path.read_text("utf-8")
    mutated = txt.replace(
        '        if wch in HAZARD_CHARS:\n            st.halted = True\n            st.halt_reason = "water"',
        '        if wch in HAZARD_CHARS:\n            st.bumper_hits += 1\n            return  # mutated: non-fatal water',
        1,
    )
    mutated = mutated.replace(
        "if call_depth + 1 > lv.max_call_depth:",
        "if call_depth + 1 > 999:",
        1,
    )
    py_path.write_text(mutated, "utf-8")

    res = bms_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BMS3_HAZARD_BOUNDARY_AND_RESOURCE_GUARDS"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bms3:hazard-fatal-halt:water" in ids
    assert "bms3:recursion-limit-guard-broken" in ids


def test_goal1117_mutation_bms4_catches_fe_be_semantic_drift(tmp_path: Path):
    """反向变异 BMS4：破坏前端 allowEarlyWin 门控并颠倒 checkGoals1B 原因优先级，必被 BMS4 击杀。"""
    mini = _make_mini_repo(tmp_path)
    src_path = mini / "templates_src" / "block_maze.src.html"
    txt = src_path.read_text("utf-8")
    mutated = txt.replace(
        "var allowEarlyWin = !hasEndChecks || lv.requireGoal;",
        "var allowEarlyWin = !hasEndChecks;",
        1,
    )
    mutated = mutated.replace(
        'if (st.mask !== lv.allItemsMask) return { ok: false, reason: "missing_items" };\n    if (lv.requireGoal && (!lv.goal || st.x !== lv.goal.x || st.y !== lv.goal.y)) return { ok: false, reason: "short" };',
        'if (lv.requireGoal && (!lv.goal || st.x !== lv.goal.x || st.y !== lv.goal.y)) return { ok: false, reason: "short" };\n    if (st.mask !== lv.allItemsMask) return { ok: false, reason: "missing_items" };',
        1,
    )
    src_path.write_text(mutated, "utf-8")

    res = bms_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BMS4_FRONTEND_BACKEND_SEMANTIC_ISOMORPHISM"] >= 3
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bms4:fe-missing-allowEarlyWin-contract" in ids
    assert "bms4:fe-goal-reason-order-drift" in ids
    assert "bms4:template-out-of-sync" in ids


def test_goal1117_mutation_bms5_catches_unsolvable_level_and_silent_drop(tmp_path: Path):
    """反向变异 BMS5：破坏某 Classic 关连通性并删除 G3-G5 关卡文件，必被 BMS5 击杀。"""
    mini = _make_mini_repo(tmp_path)
    pack = mini / "courses" / "island" / "weeks" / "block_maze.json"
    data = json.loads(pack.read_text("utf-8"))
    data["weeks"][0]["lessons"][0]["args"]["levels"][0]["map"] = ["S##G"]
    pack.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    (mini / "courses" / "island" / "weeks" / "block_maze_g35.json").unlink()

    res = bms_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BMS5_ALL_LEVELS_DISCOVERY_AND_SOLVABILITY"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bms5:level-count-dropped" in ids
    assert any(fid.startswith("bms5:classic-invalid:") for fid in ids)


def test_goal1117_mutation_bms6_catches_ci_unwired_and_fixed_wait(tmp_path: Path):
    """反向变异 BMS6：移除 CI 门禁命令并在 #1117 E2E 注入 wait_for_timeout，必被 BMS6 击杀。"""
    mini = _make_mini_repo(tmp_path)
    wf = mini / ".github" / "workflows" / "backend-tests.yml"
    wf.write_text(wf.read_text("utf-8").replace("check_block_maze_semantics_guardrails.py", "removed.py"), "utf-8")
    e2e = mini / "frontend_tests" / "test_goal1117_block_maze_semantics_e2e.py"
    e2e.write_text(e2e.read_text("utf-8") + "\n# page.wait_for_timeout(50)\n", "utf-8")

    res = bms_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BMS6_CI_WIRING_AND_E2E_HYGIENE"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bms6:ci-not-wired" in ids
    assert "bms6:e2e-fixed-wait" in ids


def test_goal1117_security_course_json_isolation_and_site_permissions(client):
    """安全验证：原始课程包 JSON 禁止静态暴露、路径穿越被拦截、site.json 权限与 scopes 完整无缩水。"""
    assert client.get("/courses/island/weeks/block_maze_g35.json").status_code == 404
    assert client.get("/courses/island/weeks/block_maze.json").status_code == 404
    assert client.get("/courses/island/../../site.json").status_code in (400, 404)

    manifest = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert set(manifest.get("permissions") or []) == {
        "microphone",
        "voice:call",
        "site_agent:task",
        "site_agent:control",
    }
    assert len(manifest.get("platform_scopes") or []) == 4
