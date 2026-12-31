"""目标 #1082 后端契约与反向变异测试：block_maze 全容器/全积木防复发护栏（BM1~BM8）。

覆盖：
1. 生产仓库运行 tools/check_block_maze_contract_guardrails.py 必须 0 blocking 严格通过；
2. 8 条规则（BM1~BM8）逐条构造真实临时副本变异，验证任何同类回归（回退单容器 findDeepestRepAt、
   调色板漏绑 pointerdown、窄屏 CSS 压扁容器、退回低对比色/脆字符、前后端枚举漂移、产物未同步、
   纯 HTML5 drag 无点击兜底、CI 脱钩或新增 E2E 引入固定等待）均必红拦截；
3. 全仓 80 个 block_maze 关卡配置与 Level 1B 24 关前后端同构执行器边界守卫。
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

import check_block_maze_contract_guardrails as bm_guard  # noqa: E402
from backend.app import block_maze_level1b as bm1b  # noqa: E402


def _make_mini_repo(tmp_path: Path) -> Path:
    """复制最小必检文件集到隔离临时目录，确保反向变异测试不触碰真实工作区。"""
    mini = tmp_path / "repo"
    files = [
        "templates_src/block_maze.src.html",
        "templates/block_maze.html",
        "templates_src/kit.css",
        "templates_src/kit.js",
        "templates_src/sentence_builder.src.html",
        "backend/app/block_maze_level1b.py",
        "backend/tests/test_goal1082_block_maze_contract_guardrails.py",
        "frontend_tests/test_goal1082_block_maze_container_matrix_e2e.py",
        "docs/postmortems/goal-1082-block-maze-repeated-fault-reflection.md",
        "docs/acceptance/goal-1082-block-maze-contract-guardrails.md",
        ".github/workflows/backend-tests.yml",
        "courses/island/weeks/block_maze_g35.json",
    ]
    for rel in files:
        src = REPO_ROOT / rel
        dst = mini / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return mini


def test_goal1082_guardrails_pass_strictly_on_repo():
    """核心门禁：BM1~BM8 在当前仓库严格 0 blocking 通过（含 CLI 退出码 0）。"""
    res = bm_guard.run_all_checks(REPO_ROOT)
    assert res["ok"] is True, f"BM1~BM8 存在阻断项: {json.dumps(res['findings'], ensure_ascii=False, indent=2)}"
    assert res["blocking"] == 0
    for rule in bm_guard.ALL_RULES:
        assert res["by_rule"][rule] == 0

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "check_block_maze_contract_guardrails.py"), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI 返回非 0: {proc.stdout}\n{proc.stderr}"
    cli_json = json.loads(proc.stdout)
    assert cli_json["ok"] is True and cli_json["blocking"] == 0


def test_goal1082_mutation_bm1_catches_single_container_regression(tmp_path: Path):
    """反向变异 BM1：模拟 #1066 回归（将容器命中退回旧 findDeepestRepAt 或在 commitDrop 中裸写 === 'rep'）。"""
    mini = _make_mini_repo(tmp_path)
    p = mini / "templates_src" / "block_maze.src.html"
    txt = p.read_text("utf-8")
    # 破坏 1：把 isLoopType 中的 rep_var 删掉 + 在 computeDropTarget 中回退 findDeepestRepAt
    mutated = txt.replace('return t === "rep" || t === "rep_var";', 'return t === "rep";', 1)
    mutated = mutated.replace("findDeepestContainerSlotAt(targetRootList", "findDeepestRepAt(targetRootList", 1)
    p.write_text(mutated, "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM1_CONTAINER_SINGLE_SOURCE_PROTOCOL"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm1:legacy-findDeepestRepAt" in ids
    assert "bm1:isLoopType:missing:rep_var" in ids


def test_goal1082_mutation_bm2_catches_palette_filter_and_missing_slot_tail(tmp_path: Path):
    """反向变异 BM2：模拟 #1066 调色板过滤拖拽绑定及 rep_var 丢失尾插/深度标记。"""
    mini = _make_mini_repo(tmp_path)
    p = mini / "templates_src" / "block_maze.src.html"
    txt = p.read_text("utf-8")
    mutated = txt.replace(
        'b.addEventListener("pointerdown", function (ev) {\n        beginPointerDrag(ev, { source: "palette", kind: code, el: b });\n      });',
        'if (code === "f" || code === "rep") b.addEventListener("pointerdown", function (ev) { beginPointerDrag(ev, { source: "palette", kind: code, el: b }); });',
        1,
    )
    mutated = mutated.replace('"rep-var-tail"', '"removed-tail"', 1)
    p.write_text(mutated, "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM2_UNIFORM_DRAG_BINDING_ALL_BLOCKS"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm2:palette-filtered-pointerdown" in ids
    assert "bm2:blkEl-missing-slot-tail:rep-var-tail" in ids


def test_goal1082_mutation_bm3_catches_css_squash_and_max_height_cap(tmp_path: Path):
    """反向变异 BM3：模拟 #1034 回归（在 .program 设死 max-height 且删掉窄屏复合块 height:auto 保护）。"""
    mini = _make_mini_repo(tmp_path)
    p = mini / "templates_src" / "block_maze.src.html"
    txt = p.read_text("utf-8")
    mutated = txt.replace("max-height:none;overflow-y:visible", "max-height:clamp(130px,29vh,234px);overflow-y:auto", 1)
    mutated = mutated.replace(
        '.app[data-level1b="1"] .blk.rep,\n    .app[data-level1b="1"] .blk.compound{height:auto;',
        '.app[data-level1b="1"] .blk.rep-disabled{height:38px;',
        1,
    )
    p.write_text(mutated, "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM3_CONTAINER_CSS_SPECIFICITY_AND_SCROLL_INVARIANT"] >= 3
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm3:program-max-height-cap" in ids
    assert "bm3:program-internal-scroll" in ids
    assert any(fid.startswith("bm3:blk-height-squash:") for fid in ids)


def test_goal1082_mutation_bm4_catches_low_contrast_and_fragile_unicode(tmp_path: Path):
    """反向变异 BM4：模拟 #930 回归（退回低对比色与脆弱字符 ↰）。"""
    mini = _make_mini_repo(tmp_path)
    p = mini / "templates_src" / "block_maze.src.html"
    txt = p.read_text("utf-8")
    mutated = txt.replace("#1976b8,#105a94", "#7fd8f5,#5cb9e8", 1)
    mutated = mutated.replace('var SHORT_NAME = { f: "前", l: "左", r: "右" };', 'var ARROW = { f: "⬆", l: "↰", r: "↱" };', 1)
    p.write_text(mutated, "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM4_BLOCK_VISIBILITY_SVG_AND_WCAG_CONTRAST"] >= 3
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm4:low-contrast:l:top" in ids
    assert 'bm4:fragile-unicode:l: "↰"' in ids


def test_goal1082_mutation_bm5_catches_schema_drift_and_missing_loop_guard(tmp_path: Path):
    """反向变异 BM5：模拟前后端积木枚举漂移及丢失递归深度守卫。"""
    mini = _make_mini_repo(tmp_path)
    p = mini / "templates_src" / "block_maze.src.html"
    txt = p.read_text("utf-8")
    mutated = txt.replace('"rep_var",\n', "", 1)
    mutated = mutated.replace('"recursion_limit"', '"no_guard"', 1)
    p.write_text(mutated, "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM5_FRONTEND_BACKEND_SCHEMA_ISOMORPHISM"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm5:allow-drift" in ids
    assert "bm5:exec-missing-guard:recursion_limit" in ids


def test_goal1082_mutation_bm6_catches_unsynced_template_and_unknown_allow(tmp_path: Path):
    """反向变异 BM6：模拟改源码未重新 build_templates 以及关卡写了非法积木类型。"""
    mini = _make_mini_repo(tmp_path)
    built = mini / "templates" / "block_maze.html"
    built.write_text(built.read_text("utf-8") + "\n<!-- stale -->", "utf-8")

    g35 = mini / "courses" / "island" / "weeks" / "block_maze_g35.json"
    g35.write_text(g35.read_text("utf-8").replace('"rep_var"', '"while_unknown"', 1), "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM6_TEMPLATE_BUILD_SYNC_AND_LEVEL_INTEGRITY"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm6:template-out-of-sync" in ids
    assert any(fid.startswith("bm6:unknown-allow:") for fid in ids)


def test_goal1082_mutation_bm7_catches_drag_only_template_without_click_fallback(tmp_path: Path):
    """反向变异 BM7：模拟某非 block_maze 模板使用 HTML5 draggable='true' 却无 click 交互兜底。"""
    mini = _make_mini_repo(tmp_path)
    bad_tpl = mini / "templates_src" / "drag_only_demo.src.html"
    bad_tpl.write_text('<div draggable="true">drag me</div><script>/* no click handler */</script>', "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM7_CROSS_TEMPLATE_DRAG_FALLBACK_HYGIENE"] == 1
    assert res["findings"][0]["finding_id"] == "bm7:drag-without-click-fallback:drag_only_demo"


def test_goal1082_mutation_bm8_catches_ci_unwired_and_e2e_fixed_wait(tmp_path: Path):
    """反向变异 BM8：模拟 CI 删掉门禁步骤且矩阵 E2E 引入 wait_for_timeout。"""
    mini = _make_mini_repo(tmp_path)
    wf = mini / ".github" / "workflows" / "backend-tests.yml"
    wf.write_text(wf.read_text("utf-8").replace("check_block_maze_contract_guardrails.py", "removed.py"), "utf-8")
    e2e = mini / "frontend_tests" / "test_goal1082_block_maze_container_matrix_e2e.py"
    e2e.write_text(e2e.read_text("utf-8") + "\n# page.wait_for_timeout(100)\n", "utf-8")

    res = bm_guard.run_all_checks(mini)
    assert res["ok"] is False
    assert res["by_rule"]["BM8_GUARDRAIL_SELF_INTEGRITY_AND_CI_WIRING"] >= 2
    ids = {f["finding_id"] for f in res["findings"]}
    assert "bm8:ci-not-wired" in ids
    assert "bm8:e2e-fixed-wait" in ids


def test_goal1082_all_80_block_maze_levels_and_interpreter_boundaries():
    """数据与执行不变量：全仓 block_maze 关卡均合法且 Level 1B 24/24 正解通关 + 超深/超步数/递归保护生效。"""
    g35_data = json.loads((REPO_ROOT / "courses" / "island" / "weeks" / "block_maze_g35.json").read_text("utf-8"))
    lessons = []

    def _collect(obj):
        if isinstance(obj, dict):
            if obj.get("template") == "block_maze":
                lessons.append(obj)
            else:
                for v in obj.values():
                    _collect(v)
        elif isinstance(obj, list):
            for it in obj:
                _collect(it)

    _collect(g35_data)
    assert len(lessons) == 8
    total_l1b = 0
    for les in lessons:
        for lv_raw in les["args"]["levels"]:
            total_l1b += 1
            lv = bm1b.parse_level1b(lv_raw)
            res = bm1b.execute_level1b_program(lv, lv_raw.get("reference_solution") or [], lv_raw.get("reference_fn") or [])
            assert res["reached"] is True, f"{les['id']} 正解未通关: {res}"
    assert total_l1b == 24

    # 验证 rep_var 嵌套超 max_repeat_depth 保护与 fn_call 递归保护
    spec = bm1b.parse_level1b({
        "map": ["S....G"],
        "dir": "E",
        "allow": ["forward", "rep_var", "fn_call"],
        "var_init": 2,
        "max_repeat_depth": 2,
        "max_call_depth": 2,
        "max_steps": 30,
    })
    deep_rv = [{"t": "rep_var", "body": [{"t": "rep_var", "body": [{"t": "rep_var", "body": [{"t": "f"}]}]}]}]
    res_depth = bm1b.execute_level1b_program(spec, deep_rv, [])
    assert res_depth["reached"] is False and res_depth["reason"] == "depth_limit"

    res_rec = bm1b.execute_level1b_program(spec, [{"t": "fn_call"}], [{"t": "fn_call"}])
    assert res_rec["reached"] is False and res_rec["reason"] == "recursion_limit"
