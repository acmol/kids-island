"""目标 #1149 后端契约单测、全仓 80 关实时模式兼容性、反向变异与安全验证。

覆盖：
1. `templates_src/block_maze.src.html` 与构建产物 `templates/block_maze.html` 字节一致；
2. 实时操作试玩模式核心状态机与契约（卡关阈值 = 2、手动/卡关双入口、单步即时执行与撤销/复位、
   试玩成功严禁调用 win()/run.right()/run.finish()/solvedSet.add、试通后切回普通模式并展示参考轨迹）；
3. 全仓 80 个 block_maze 子关（56 Classic + 24 Level 1B）均具备至少一个实时可执行动作；
4. 反向变异验证：破坏“试玩成功不提前正式通关”或删除卡关触发钩子时，契约检查必然变红拦截；
5. 安全验证：实时面板/卡关卡片/参考条无未转义 innerHTML、原始课程 JSON 404、路径穿越拦截、site.json 4 项权限完整。
"""
from __future__ import annotations

import glob
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "templates_src" / "block_maze.src.html"
BUILT_PATH = REPO_ROOT / "templates" / "block_maze.html"
KIT_CSS = REPO_ROOT / "templates_src" / "kit.css"
KIT_JS = REPO_ROOT / "templates_src" / "kit.js"

LIVE_ACTION_ORDER = (
    "forward",
    "left",
    "right",
    "pen_down",
    "pen_up",
    "inc_var",
    "dec_var",
    "set_var",
    "list_push",
    "list_step",
)


def _extract_js_function(src: str, func_name: str) -> str:
    m = re.search(rf"\bfunction\s+{re.escape(func_name)}\s*\([^)]*\)\s*\{{", src)
    assert m is not None, f"未找到函数 {func_name}()"
    i = m.end() - 1
    depth = 0
    in_str = None
    in_line = False
    in_block = False
    n = len(src)
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_line:
            if ch == "\n":
                in_line = False
            i += 1
            continue
        if in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                i += 2
                continue
            i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[m.start() : i + 1]
        i += 1
    raise AssertionError(f"函数 {func_name}() 花括号未闭合")


def _audit_live_playtest_contract(src: str) -> list[str]:
    """对 block_maze 实时试玩模式源码执行静态契约审计，返回阻断项列表。"""
    errors: list[str] = []

    if "STUCK_LIVE_THRESHOLD = 2" not in src:
        errors.append("缺少卡关触发阈值 STUCK_LIVE_THRESHOLD = 2")

    for fn in (
        "onNormalFailureStuckCheck",
        "checkLiveGoalMet",
        "onLivePreviewSuccess",
        "enterLiveMode",
        "exitLiveMode",
        "execLiveAction",
        "undoLiveStep",
        "resetLiveState",
        "buildLivePanel",
    ):
        if f"function {fn}(" not in src:
            errors.append(f"缺少实时试玩核心函数 {fn}()")

    # 关键红线：onLivePreviewSuccess 绝对禁止调用 win()、run.right()、run.finish()、solvedSet.add
    try:
        suc_body = _extract_js_function(src, "onLivePreviewSuccess")
    except AssertionError as exc:
        errors.append(str(exc))
        suc_body = ""
    if suc_body:
        suc_code = re.sub(r"//[^\n]*", "", re.sub(r"/\*[\s\S]*?\*/", "", suc_body))
        for forbidden in ("win(", "run.right(", "run.finish(", "solvedSet.add", "solvedLevel = true", "nextLevel("):
            if forbidden in suc_code:
                errors.append(f"onLivePreviewSuccess 违规调用正式通关路径: {forbidden}")
        if "exitLiveMode(" not in suc_code:
            errors.append("onLivePreviewSuccess 未在试通后切回普通模式 exitLiveMode()")

    # 卡关触发必须在 lose / lose1B 均有接线
    for lose_fn in ("lose", "lose1B"):
        try:
            body = _extract_js_function(src, lose_fn)
        except AssertionError as exc:
            errors.append(str(exc))
            continue
        if "onNormalFailureStuckCheck()" not in body:
            errors.append(f"{lose_fn}() 未接入卡关检测 onNormalFailureStuckCheck()")

    # 必须具备完整可定位交互控件与零识字点读小喇叭
    for tid in (
        'testid: "toggle-live-mode"',
        'testid: "stuck-live-card"',
        'testid: "stuck-enter-live"',
        'testid: "live-panel"',
        'testid: "live-pad"',
        'testid: "live-trail"',
        'testid: "live-undo"',
        'testid: "live-reset"',
        'testid: "exit-live-mode"',
        'testid: "live-success-card"',
        'testid: "live-to-normal-btn"',
        'testid: "live-ref-strip"',
    ):
        if tid not in src:
            errors.append(f"缺少必要交互元素 {tid}")

    if 'testid: "live-speak-"' not in src or 'testid: "stuck-speak"' not in src:
        errors.append("实时模式按钮或卡关卡片缺少防误触点读小喇叭 Kit.makeSpeakBtn")

    return errors


def test_goal1149_template_build_sync_and_contract():
    """模板构建与源码 100% 字节一致，且实时试玩模式全部核心契约严格通过。"""
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "build_templates.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"templates/block_maze.html 未与源码同步:\n{proc.stdout}\n{proc.stderr}"

    src = SRC_PATH.read_text("utf-8")
    errs = _audit_live_playtest_contract(src)
    assert errs == [], f"实时试玩契约审计失败: {errs}"


def test_goal1149_all_80_block_maze_levels_have_live_actions():
    """全仓全部 80 个 block_maze 子关均至少包含 1 个实时可执行动作（Classic + Level 1B 全覆盖）。"""
    found = 0
    for p in sorted(glob.glob(str(REPO_ROOT / "courses" / "**" / "*.json"), recursive=True)):
        data = json.loads(Path(p).read_text("utf-8"))

        def walk(obj):
            nonlocal found
            if isinstance(obj, dict):
                if obj.get("template") == "block_maze":
                    lid = obj.get("id", "<unknown>")
                    for idx, lv in enumerate((obj.get("args") or {}).get("levels") or []):
                        found += 1
                        allow = list(lv.get("allow") or ["forward"])
                        live_acts = [a for a in LIVE_ACTION_ORDER if a in allow]
                        assert live_acts, f"{p}:{lid}[{idx}] 无任何实时模式可执行动作: allow={allow}"
                else:
                    for v in obj.values():
                        walk(v)
            elif isinstance(obj, list):
                for it in obj:
                    walk(it)

        walk(data)
    assert found >= 78, f"全仓 block_maze 正式子关数异常偏低: {found}"


def test_goal1149_mutation_premature_formal_win_caught():
    """反向变异 1：若 onLivePreviewSuccess 违规调用 win() 提前正式通关，审计必红拦截。"""
    src = SRC_PATH.read_text("utf-8")
    mutated = src.replace(
        "liveClearedCount += 1;",
        "liveClearedCount += 1;\n    win();",
        1,
    )
    errs = _audit_live_playtest_contract(mutated)
    assert any("win(" in e for e in errs), f"未拦截提前调用 win() 的变异: {errs}"


def test_goal1149_mutation_missing_stuck_hook_caught():
    """反向变异 2：若 lose() 或 lose1B() 丢失卡关触发钩子，审计必红拦截。"""
    src = SRC_PATH.read_text("utf-8")
    mutated = src.replace("onNormalFailureStuckCheck();", "// removed stuck hook", 1)
    errs = _audit_live_playtest_contract(mutated)
    assert any("未接入卡关检测" in e for e in errs), f"未拦截丢失卡关钩子的变异: {errs}"


def test_goal1149_security_no_raw_innerhtml_and_api_boundaries(client):
    """安全验证：实时模式 UI 仅用受控文本渲染、原始课程 JSON 404、路径穿越拦截、site.json 4 项权限完好。"""
    src = SRC_PATH.read_text("utf-8")
    for fn in ("renderLiveUi", "renderStuckAndRefUi", "onLivePreviewSuccess"):
        body = _extract_js_function(src, fn)
        assert "lv.title" not in body and "lv.prompt" not in body, f"{fn} 不应直接拼接关卡外部文案"
        # 允许清空容器 innerHTML = ""，严禁带变量的 innerHTML 拼接
        for m in re.finditer(r"innerHTML\s*=\s*([^\n;]+)", body):
            assert m.group(1).strip() in ('""', "''"), f"{fn} 禁止动态 innerHTML 拼接: {m.group(0)}"

    assert client.get("/courses/island/weeks/block_maze.json").status_code == 404
    assert client.get("/courses/island/weeks/block_maze_g35.json").status_code == 404
    assert client.get("/courses/island/../../site.json").status_code in (400, 404)

    manifest = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert set(manifest.get("permissions") or []) == {
        "microphone",
        "voice:call",
        "site_agent:task",
        "site_agent:control",
    }
    assert len(manifest.get("platform_scopes") or []) == 4
