#!/usr/bin/env python3
"""目标 #1018 小小AI启蒙岛 · 语音通话与舞台控制链路六期防复发静态/AST 守卫（V23~V26）。

针对五期 #999（V18~V22）完成 5.5 小时后即爆发 #1010（2026-12-29 04:29–04:34 UTC
关语音游玩被巡检串台强行切屏）、#1010 历经 3 轮人工排查仍留有第 4 处漏网路由
（POST /api/profiles/{pid}/bridge/remix 缺关语音门禁），以及前端 E2E 固定短等待
引发 master push 频繁假红的问题，落地 4 条零债务架构/AST/CI 自动化硬门禁：

  V23_STAGE_MUTATION_ENTRYPOINTS_AST_COVERAGE_GUARD（护栏 A）
      — 使用 Python AST 扫描 backend/app/*.py 全部 FastAPI 路由与调用图，强制任何能够触发
        emit / stage.publish / parse_command / build_remix_commands / lesson_command / signal
        或引用 stage.show / stage.interact / stage_by_client 的路由必须全部登记在受控白名单中，
        并 AST 校验：
          (1) 全部切屏/交互/改题路由必须调用 _guard_agent_stage_switch_voice_on；
          (2) 本地直写路由（/api/stage/navigate、/api/stage/command）额外必须校验 client_secret；
          (3) 声明为非切屏的路由函数体严禁出现 stage.show / stage.interact / StageShow / StageInteract；
          (4) signal() 与 director.py:handle_signal() 必须过滤关语音态 stage.show/stage.interact 且绝不发 sleepy 切屏；
          (5) stage.py 为全仓唯一 stage_by_client 写入点且严禁恢复 allow_untargeted_* 豁免；
        同步扫描 frontend/app.js 与 frontend/js/*.js 全部舞台切屏/交互/恢复/SDK 入口，
        强制 localUserInitiated:true 全仓仅限 navigateToLesson() 唯一一处、restoreStageState()
        仅放行 local_nav、applyCommand() 严格守卫定向/关语音/TTL、SDK 与 voice-stage-bridge 守卫关语音。

  V24_PROBE_AND_LIVE_TEST_SESSION_ISOLATION_GUARD（护栏 B）
      — 校验隔离巡检守卫模块 tools/probe_session_guard.py 完备；
        AST 扫描所有 live/testenv 脚本（frontend_tests/*live*.py、*testenv*.py）与 tools/*.py，
        强制任何发往舞台/代理写端点的请求必须显式携带 client_id / target_client_id，严禁无定向广播；
        校验 conftest.py push_command 透传 target_client_id + client_secret；
        校验 docs/deploy-testenv.md 与 docs/voice-wakeup-cross-repo-guide.md 载明巡检隔离铁律。

  V25_E2E_FLAKY_FIXED_WAIT_GOVERNANCE_GUARD（护栏 C）
      — 使用 Python AST 扫描 frontend_tests/*.py 全部 wait_for_timeout / time.sleep / asyncio.sleep：
        仅豁免确定性轮询辅助体内部步进 sleep、显式标注 `# negative-window:`（负向防误触发窗口）
        与 `# mock-delay:`（模拟延迟）；其余固定等待受 tools/e2e_wait_guard_baseline.json 基线锁定：
          (1) 任何新增 E2E 测试文件必须严格 0 处未标注固定等待；
          (2) 既有文件只减不增，严禁突破文件上限与总上限；
          (3) 已治理核心高危文件锁定治理后低水位，防脆弱短等待回流。

  V26_VOICE_STAGE_V6_DOCS_AND_CI_INTEGRATION_GUARD
      — 校验六期反思设计文档、验收文档、跨仓规范第十二章、专项单测及 backend-tests.yml CI 接线齐全。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_V6_RULES: tuple[str, ...] = (
    "V23_STAGE_MUTATION_ENTRYPOINTS_AST_COVERAGE_GUARD",
    "V24_PROBE_AND_LIVE_TEST_SESSION_ISOLATION_GUARD",
    "V25_E2E_FLAKY_FIXED_WAIT_GOVERNANCE_GUARD",
    "V26_VOICE_STAGE_V6_DOCS_AND_CI_INTEGRATION_GUARD",
)

# ---------------------------------------------------------------------------
# V23 后端路由分类登记表（AST 扫描到任何未登记路由即直接红灯拦截）
# ---------------------------------------------------------------------------

# 1. 可直接发起 stage.show / stage.interact 的远端/通用路由：必须调用 _guard_agent_stage_switch_voice_on
STAGE_SWITCH_VOICE_GUARDED_ROUTES: dict[str, str] = {
    "POST /api/courses/dynamic/lessons": "upsert_dynamic_lesson",
    "POST /api/stage/command": "push_command",
    "POST /api/profiles/{pid}/bridge/remix": "bridge_remix",
    "POST /api/agent/navigate": "agent_navigate",
    "POST /api/agent/command": "agent_command",
    "POST /api/agent/remix": "agent_remix",
    "POST /api/agent/stage/interact": "agent_stage_interact",
}

# 2. 本端浏览器直写舞台路由：必须校验每 Tab client_secret（其中 /api/stage/navigate 服务于本端人工选课，关语音时本端仍可用，防伪造靠 client_secret + remote_stage_navigate_blocked + local_nav/remote_nav 来源分离）
LOCAL_CLIENT_SECRET_GUARDED_ROUTES: dict[str, str] = {
    "POST /api/stage/navigate": "navigate",
    "POST /api/stage/command": "push_command",
}

# 3. 仅发字幕/演示角标/加星/截屏/eval/回执的非切屏受控路由（AST 强校验函数体不含 stage.show/stage.interact）
NON_STAGE_SWITCH_CONTROLLED_ROUTES: dict[str, str] = {
    "POST /api/parent/profiles/{pid}/note/deliver": "deliver_parent_note",
    "POST /api/parent/profiles/{pid}/stars/adjust": "parent_stars_adjust",
    "POST /api/profiles/{pid}/bridge/screenshot/request": "bridge_screenshot_request",
    "POST /api/agent/stage/demo-mode": "agent_set_demo_mode",
    "POST /api/agent/stars/award": "agent_award_stars",
    "POST /api/agent/stars/keep-score": "agent_keep_score_after_js_inject",
    "POST /api/profiles/{pid}/frontend/screenshot/request": "request_frontend_screenshot",
    "POST /api/profiles/{pid}/frontend/eval/result": "submit_stage_eval_result",
    "POST /api/profiles/{pid}/frontend/interact/result": "submit_stage_interact_result",
    "POST /api/agent/frontend/eval": "agent_frontend_eval",
    "POST /api/profiles/{pid}/frontend/eval": "request_frontend_eval",
}

# 4. 仅通过 signal() 间接分发 AI 指令的路由（由 signal() + director.py 统一过滤关语音切屏）
SIGNAL_FILTERED_ROUTES: dict[str, str] = {
    "PATCH /api/parent/profiles/{pid}/settings": "parent_settings",
    "POST /api/profiles/{pid}/events": "up_event",
    "POST /api/profiles/{pid}/playtime": "add_playtime",
    "POST /api/profiles/{pid}/bridge/sync": "bridge_sync",
    "POST /api/profiles/{pid}/results": "post_result",
    "POST /api/profiles/{pid}/lesson-result": "lesson_result",
    "POST /api/profiles/{pid}/bridge/talk": "bridge_talk",
}

# 允许直接写入舞台写接口的前端文件白名单
ALLOWED_FRONTEND_STAGE_API_FILES: dict[str, set[str]] = {
    "frontend/app.js": {"/api/stage/navigate"},
    "frontend/js/sdk-actions.js": {
        "/api/agent/navigate",
        "/api/agent/command",
        "/api/agent/stage/interact",
        "/api/agent/remix",
    },
    "frontend/js/voice-stage-bridge.js": {"/api/agent/stage/interact"},
}

# ---------------------------------------------------------------------------
# V24 巡检/测试隔离路径集合
# ---------------------------------------------------------------------------
ISOLATION_SENSITIVE_STAGE_PATHS: tuple[str, ...] = (
    "/api/agent/navigate",
    "/api/agent/command",
    "/api/agent/stage/interact",
    "/api/agent/remix",
    "/api/agent/screenshot",
    "/api/stage/navigate",
    "/api/stage/command",
    "/bridge/remix",
    "/api/courses/dynamic/lessons",
)

# ---------------------------------------------------------------------------
# 通用工具函数
# ---------------------------------------------------------------------------
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)


def _strip_js_comments(src: str) -> str:
    return _LINE_COMMENT_RE.sub(r"\1", _BLOCK_COMMENT_RE.sub("", src))


def _extract_brace_block(src: str, start_brace_idx: int) -> str:
    depth = 0
    for idx in range(start_brace_idx, len(src)):
        ch = src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start_brace_idx : idx + 1]
    return src[start_brace_idx:]


def _extract_js_function_body(src: str, pattern: str) -> str | None:
    """精确跳过函数参数圆括号（含默认值 = {} 或解构参数 {...}），再提取函数体花括号块。"""
    m = re.search(pattern, src)
    if not m:
        return None
    paren_idx = src.find("(", m.start())
    if paren_idx < 0:
        return None
    p_depth = 0
    close_paren = -1
    for idx in range(paren_idx, len(src)):
        ch = src[idx]
        if ch == "(":
            p_depth += 1
        elif ch == ")":
            p_depth -= 1
            if p_depth == 0:
                close_paren = idx
                break
    if close_paren < 0:
        return None
    brace_idx = src.find("{", close_paren + 1)
    if brace_idx < 0:
        return None
    return _extract_brace_block(src, brace_idx)


def _violation(rule: str, file_rel: str, detail: str) -> dict[str, Any]:
    return {"rule": rule, "file": file_rel, "detail": detail}


def _collect_call_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            fn = sub.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                if isinstance(fn.value, ast.Name):
                    names.add(f"{fn.value.id}.{fn.attr}")
                elif isinstance(fn.value, ast.Attribute):
                    names.add(f"{fn.value.attr}.{fn.attr}")
                else:
                    names.add(f".{fn.attr}")
    return names


def _collect_string_literals(node: ast.AST) -> set[str]:
    vals: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            vals.add(sub.value)
    return vals


# ===========================================================================
# V23：舞台入口全覆盖 AST/静态契约门禁（护栏 A）
# ===========================================================================
def check_v23_stage_mutation_entrypoints(repo_root: Path) -> list[dict[str, Any]]:
    rule = "V23_STAGE_MUTATION_ENTRYPOINTS_AST_COVERAGE_GUARD"
    violations: list[dict[str, Any]] = []

    main_path = repo_root / "backend/app/main.py"
    stage_path = repo_root / "backend/app/stage.py"
    director_path = repo_root / "backend/app/director.py"
    ai_path = repo_root / "backend/app/ai.py"
    app_js_path = repo_root / "frontend/app.js"
    sdk_bridge_path = repo_root / "frontend/js/supai-sdk-bridge.js"
    voice_bridge_path = repo_root / "frontend/js/voice-stage-bridge.js"

    for req_p in (main_path, stage_path, director_path, ai_path, app_js_path, sdk_bridge_path, voice_bridge_path):
        if not req_p.exists():
            violations.append(_violation(rule, str(req_p.relative_to(repo_root)), "核心文件缺失"))
            return violations

    # --- 1. 后端 main.py AST 路由全量扫描 ---
    main_src = main_path.read_text(encoding="utf-8")
    main_tree = ast.parse(main_src, filename=str(main_path))

    routes_found: dict[str, tuple[str, ast.AST]] = {}
    helper_funcs: dict[str, ast.AST] = {}
    for node in ast.walk(main_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "create_app":
                continue
            r_decs: list[str] = []
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if dec.func.attr in {"get", "post", "put", "delete", "patch", "websocket"}:
                        if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                            r_decs.append(f"{dec.func.attr.upper()} {dec.args[0].value}")
            if r_decs:
                for r in r_decs:
                    routes_found[r] = (node.name, node)
            else:
                helper_funcs[node.name] = node

    # 计算哪些 helper 间接调用了舞台写入（emit / hub.publish / parse_command / signal / build_remix_commands / lesson_command）
    stage_sink_calls = {
        "emit",
        "hub.publish",
        "stage.publish",
        "parse_command",
        "build_remix_commands",
        "lesson_command",
        "signal",
        "StageShow",
        "StageInteract",
    }
    helper_calls = {name: _collect_call_names(n) for name, n in helper_funcs.items()}
    tainted_helpers: set[str] = set()
    changed = True
    while changed:
        changed = False
        for hname, hcalls in helper_calls.items():
            if hname in tainted_helpers:
                continue
            if (hcalls & stage_sink_calls) or (hcalls & tainted_helpers):
                tainted_helpers.add(hname)
                changed = True

    all_registered = (
        set(STAGE_SWITCH_VOICE_GUARDED_ROUTES)
        | set(LOCAL_CLIENT_SECRET_GUARDED_ROUTES)
        | set(NON_STAGE_SWITCH_CONTROLLED_ROUTES)
        | set(SIGNAL_FILTERED_ROUTES)
    )

    # 扫描所有 FastAPI 路由：任何触及舞台发布/指令/stage.show/stage.interact/stage_by_client 的路由必须登记
    discovered_stage_routes: set[str] = set()
    for route_key, (fn_name, fn_node) in sorted(routes_found.items()):
        cnames = _collect_call_names(fn_node)
        lits = _collect_string_literals(fn_node)
        touches_sink = bool(cnames & (stage_sink_calls | tainted_helpers))
        touches_stage_lit = bool(lits & {"stage.show", "stage.interact"}) or (
            "stage_by_client" in (ast.get_source_segment(main_src, fn_node) or "")
        )
        # 排除只读 stage.state / stage.since / stage.subscribe GET 路由
        if route_key.startswith("GET "):
            if touches_sink and (cnames & {"emit", "hub.publish", "stage.publish"}):
                violations.append(
                    _violation(rule, "backend/app/main.py", f"GET 只读路由 {route_key} ({fn_name}) 严禁发布舞台命令")
                )
            continue

        if touches_sink or touches_stage_lit:
            discovered_stage_routes.add(route_key)
            if route_key not in all_registered:
                violations.append(
                    _violation(
                        rule,
                        "backend/app/main.py",
                        f"发现未登记的舞台相关写路由 {route_key} (fn={fn_name}, calls={sorted(cnames & (stage_sink_calls | tainted_helpers))})；"
                        "新增路由必须接入统一关语音/隔离门禁并在 check_voice_wakeup_v6_guardrails.py 登记",
                    )
                )

    # 校验所有已登记的切屏路由都存在且具备对应 AST 门禁
    for route_key, expected_fn in STAGE_SWITCH_VOICE_GUARDED_ROUTES.items():
        if route_key not in routes_found:
            violations.append(
                _violation(rule, "backend/app/main.py", f"已登记受控切屏路由缺失: {route_key} ({expected_fn})")
            )
            continue
        fn_name, fn_node = routes_found[route_key]
        cnames = _collect_call_names(fn_node)
        if "_guard_agent_stage_switch_voice_on" not in cnames:
            violations.append(
                _violation(
                    rule,
                    "backend/app/main.py",
                    f"受控舞台切屏/交互路由 {route_key} ({fn_name}) 缺少关语音硬门禁调用 _guard_agent_stage_switch_voice_on",
                )
            )
        if "_validate_optional_client_id" not in cnames:
            violations.append(
                _violation(
                    rule,
                    "backend/app/main.py",
                    f"受控舞台切屏/交互路由 {route_key} ({fn_name}) 缺少 client_id 格式校验调用 _validate_optional_client_id",
                )
            )

    # 校验本端直写舞台路由必须校验 client_secret + client_id + 伪造 409 拦截
    for route_key, expected_fn in LOCAL_CLIENT_SECRET_GUARDED_ROUTES.items():
        if route_key not in routes_found:
            violations.append(
                _violation(rule, "backend/app/main.py", f"已登记本端直写舞台路由缺失: {route_key} ({expected_fn})")
            )
            continue
        fn_name, fn_node = routes_found[route_key]
        cnames = _collect_call_names(fn_node)
        lits = _collect_string_literals(fn_node)
        if "_validate_optional_client_id" not in cnames:
            violations.append(
                _violation(rule, "backend/app/main.py", f"本地直写舞台路由 {route_key} ({fn_name}) 缺少 _validate_optional_client_id")
            )
        if "_read_client_secret" not in cnames or not any(c.endswith("verify_client_secret") for c in cnames):
            violations.append(
                _violation(
                    rule,
                    "backend/app/main.py",
                    f"本地直写舞台路由 {route_key} ({fn_name}) 缺少本 Tab client_secret 校验 (_read_client_secret + verify_client_secret)",
                )
            )
        if route_key == "POST /api/stage/navigate":
            for req_lit in ("remote_stage_navigate_blocked", "local_nav", "remote_nav"):
                if req_lit not in lits:
                    violations.append(
                        _violation(rule, "backend/app/main.py", f"POST /api/stage/navigate 缺失来源/防伪造锚点: {req_lit}")
                    )

    # 校验声明为“非切屏受控路由”的函数体严禁偷发 stage.show / stage.interact
    for route_key, expected_fn in NON_STAGE_SWITCH_CONTROLLED_ROUTES.items():
        if route_key not in routes_found:
            continue
        fn_name, fn_node = routes_found[route_key]
        cnames = _collect_call_names(fn_node)
        lits = _collect_string_literals(fn_node)
        # submit_stage_interact_result 只是接收回执（不调用 emit/hub.publish）
        if route_key == "POST /api/profiles/{pid}/frontend/interact/result":
            if cnames & {"emit", "hub.publish", "stage.publish"}:
                violations.append(
                    _violation(rule, "backend/app/main.py", f"回执路由 {route_key} ({fn_name}) 严禁直接发布舞台指令")
                )
            continue
        forbidden_lits = lits & {"stage.show", "stage.interact"}
        forbidden_calls = cnames & {"StageShow", "StageInteract", "build_remix_commands", "lesson_command"}
        if forbidden_lits or forbidden_calls:
            violations.append(
                _violation(
                    rule,
                    "backend/app/main.py",
                    f"非切屏路由 {route_key} ({fn_name}) 违规包含切屏/交互字面量或构造调用: lits={sorted(forbidden_lits)} calls={sorted(forbidden_calls)}",
                )
            )

    # 校验 signal() 关语音过滤门禁
    signal_node = helper_funcs.get("signal")
    if signal_node is None:
        violations.append(_violation(rule, "backend/app/main.py", "缺失 signal() 核心分发函数"))
    else:
        sig_seg = ast.get_source_segment(main_src, signal_node) or ""
        for token in (
            "is_voice_explicitly_off",
            "_voice_explicit_off",
            "signal.stage_switch.blocked_voice_off",
            '"stage.show"',
            '"stage.interact"',
        ):
            if token not in sig_seg:
                violations.append(
                    _violation(rule, "backend/app/main.py", f"signal() 缺失关语音切屏过滤锚点: {token}")
                )

    # --- 2. 后端跨文件 AST 检查：stage_by_client 写入单一收口 + 严禁单端豁免 + director/ai 禁 sleepy 切屏 ---
    for py_path in sorted((repo_root / "backend/app").glob("*.py")):
        rel = str(py_path.relative_to(repo_root))
        src = py_path.read_text(encoding="utf-8")
        if py_path.name != "stage.py" and "stage_by_client" in src:
            violations.append(
                _violation(rule, rel, "严禁在 backend/app/stage.py 之外直接访问或写入 stage_by_client")
            )
        if py_path.name != "stage.py":
            tree = ast.parse(src, filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "publish":
                    if py_path.name != "main.py":
                        violations.append(
                            _violation(rule, rel, f"L{node.lineno} 禁止在 main.py 之外绕过统一门禁直接调用 .publish()")
                        )

    stage_src = stage_path.read_text(encoding="utf-8")
    for forbidden in ("allow_untargeted_show", "allow_untargeted_stage"):
        if forbidden in stage_src:
            violations.append(
                _violation(rule, "backend/app/stage.py", f"严禁恢复单端无定向放行豁免参数: {forbidden}")
            )
    stage_tree = ast.parse(stage_src, filename=str(stage_path))
    ev_vis_node = None
    for node in ast.walk(stage_tree):
        if isinstance(node, ast.FunctionDef) and node.name == "event_visible_to":
            ev_vis_node = node
            break
    if ev_vis_node is None:
        violations.append(_violation(rule, "backend/app/stage.py", "缺失 StageHub.event_visible_to 严格隔离过滤器"))
    else:
        ev_vis_seg = ast.get_source_segment(stage_src, ev_vis_node) or ""
        if '"stage.show"' not in ev_vis_seg or '"stage.interact"' not in ev_vis_seg or "return False" not in ev_vis_seg:
            violations.append(
                _violation(rule, "backend/app/stage.py", "StageHub.event_visible_to 必须对无定向 stage.show / stage.interact 返回 False")
            )

    director_src = director_path.read_text(encoding="utf-8")
    ai_src = ai_path.read_text(encoding="utf-8")
    for fname, fsrc in (("backend/app/director.py", director_src), ("backend/app/ai.py", ai_src)):
        if re.search(r'"op"\s*:\s*"stage\.show"[^}\n]{0,120}"scene"\s*:\s*"sleepy"', fsrc):
            violations.append(_violation(rule, fname, "严禁重新引入护眼到点 stage.show(scene='sleepy') 强切舞台"))
    if "_voice_call_off" not in director_src:
        violations.append(_violation(rule, "backend/app/director.py", "director.py 缺失 _voice_call_off 关语音过滤门禁"))

    # --- 3. 前端全仓舞台切屏/交互/恢复入口覆盖检查 ---
    fe_files = [app_js_path] + sorted((repo_root / "frontend/js").glob("*.js"))
    local_init_hits: list[str] = []
    stage_show_call_hits: list[str] = []
    stage_api_re = re.compile(r"""["'](/api/(?:stage/(?:navigate|command)|agent/(?:navigate|command|stage/interact|remix)))["']""")

    for jf in fe_files:
        rel = str(jf.relative_to(repo_root))
        raw = jf.read_text(encoding="utf-8")
        clean = _strip_js_comments(raw)

        # 检查 localUserInitiated: true 出现位置（全仓只能出现在 frontend/app.js 唯一一处）
        for m in re.finditer(r"localUserInitiated\s*:\s*true", clean):
            ln = clean[: m.start()].count("\n") + 1
            local_init_hits.append(f"{rel}:L{ln}")

        # 检查 state.stage.show( 调用位置
        for m in re.finditer(r"\.stage\.show\s*\(", clean):
            ln = clean[: m.start()].count("\n") + 1
            stage_show_call_hits.append(f"{rel}:L{ln}")

        # 检查前端调用舞台写 API 的文件白名单
        allowed_apis = ALLOWED_FRONTEND_STAGE_API_FILES.get(rel, set())
        for m in stage_api_re.finditer(clean):
            api_path = m.group(1)
            if api_path not in allowed_apis:
                ln = clean[: m.start()].count("\n") + 1
                violations.append(
                    _violation(
                        rule,
                        rel,
                        f"L{ln} 未登记的前端文件直接调用舞台写接口 {api_path}；必须收敛至白名单入口并接入关语音/client_secret 门禁",
                    )
                )

    if len(local_init_hits) != 1 or not local_init_hits[0].startswith("frontend/app.js:"):
        violations.append(
            _violation(
                rule,
                "frontend/app.js",
                f"localUserInitiated: true 全仓仅允许出现在 frontend/app.js navigateToLesson() 唯一一处，实际命中: {local_init_hits}",
            )
        )

    app_clean = _strip_js_comments(app_js_path.read_text(encoding="utf-8"))
    # restoreStageState 严禁传 localUserInitiated:true，必须校验 stage_source === "local_nav"
    restore_body = _extract_js_function_body(app_clean, r"async\s+function\s+restoreStageState\s*\(")
    if not restore_body:
        violations.append(_violation(rule, "frontend/app.js", "缺失 restoreStageState() 函数"))
    else:
        if "localUserInitiated" in restore_body:
            violations.append(
                _violation(rule, "frontend/app.js", "restoreStageState() 严禁设置 localUserInitiated 绕过关语音/定向门禁")
            )
        if 'stSrc === "local_nav"' not in restore_body and "restoreVerifiedLocal" not in restore_body:
            violations.append(
                _violation(rule, "frontend/app.js", "restoreStageState() 必须基于 stage_source === 'local_nav' 校验 restoreVerifiedLocal")
            )

    # applyCommand 必须保留定向、禁 stream user_nav、关语音、TTL、以及 stage.interact 关语音门禁
    apply_body = _extract_js_function_body(app_clean, r"function\s+applyCommand\s*\(")
    if not apply_body:
        violations.append(_violation(rule, "frontend/app.js", "缺失 applyCommand() 核心舞台指令消费函数"))
    else:
        if 'src !== "user_nav"' in apply_body or "src !== 'user_nav'" in apply_body:
            violations.append(
                _violation(rule, "frontend/app.js", "applyCommand() 严禁恢复 src !== 'user_nav' 门禁豁免")
            )
        for token in (
            'blockStageSwitch("cross_client"',
            'blockStageSwitch("unverified_restore"',
            'blockStageSwitch("remote_nav_via_stream"',
            'blockStageSwitch("voice_call_off"',
            'blockStageSwitch("stale_replay"',
            'blockStageSwitch("interact_cross_client"',
            'blockStageSwitch("interact_voice_off"',
        ):
            if token not in apply_body:
                violations.append(
                    _violation(rule, "frontend/app.js", f"applyCommand() 缺失核心门禁分支: {token}")
                )

    # 所有 .stage.show( 调用仅允许位于 frontend/app.js 的 applyCommand / showWelcomeCompanion 两处
    non_app_stage_shows = [h for h in stage_show_call_hits if not h.startswith("frontend/app.js:")]
    if non_app_stage_shows or len(stage_show_call_hits) > 2:
        violations.append(
            _violation(
                rule,
                "frontend/app.js",
                f".stage.show() 调用超出受控范围（仅限 app.js showWelcomeCompanion 与 applyCommand 两处），实际: {stage_show_call_hits}",
            )
        )

    # SDK 桥与语音舞台桥关语音硬拒
    sdk_clean = _strip_js_comments(sdk_bridge_path.read_text(encoding="utf-8"))
    for token in ("STAGE_SWITCH_SDK_ACTIONS", '"click_stage_action"', '"voice_interact"', "voice_call_off"):
        if token not in sdk_clean:
            violations.append(
                _violation(rule, "frontend/js/supai-sdk-bridge.js", f"supai-sdk-bridge.js 缺失关语音硬拒锚点: {token}")
            )

    vb_clean = _strip_js_comments(voice_bridge_path.read_text(encoding="utf-8"))
    for fn_pat, label in (
        (r"async\s+function\s+execShellEntry\s*\(", "execShellEntry"),
        (r"export\s+async\s+function\s+runStageInteract\s*\(", "runStageInteract"),
    ):
        body = _extract_js_function_body(vb_clean, fn_pat)
        if not body or "voice_call_off" not in body:
            violations.append(
                _violation(rule, "frontend/js/voice-stage-bridge.js", f"{label}() 缺失关语音硬拒 voice_call_off 门禁")
            )

    return violations


# ===========================================================================
# V24：活体巡检与测试会话隔离防串台门禁（护栏 B）
# ===========================================================================
def _dict_has_any_key(dict_node: ast.Dict, keys: set[str]) -> bool:
    for k in dict_node.keys:
        if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value in keys:
            return True
    return False


def check_v24_probe_and_live_isolation(repo_root: Path) -> list[dict[str, Any]]:
    rule = "V24_PROBE_AND_LIVE_TEST_SESSION_ISOLATION_GUARD"
    violations: list[dict[str, Any]] = []

    # 1. 校验隔离守卫核心工具模块存在且导出完整原语
    guard_mod = repo_root / "tools/probe_session_guard.py"
    if not guard_mod.exists():
        violations.append(_violation(rule, "tools/probe_session_guard.py", "缺失活体巡检会话隔离守卫模块"))
    else:
        g_src = guard_mod.read_text(encoding="utf-8")
        g_tree = ast.parse(g_src, filename=str(guard_mod))
        defined = {
            n.name
            for n in ast.walk(g_tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }
        for sym in (
            "ProbeIsolationViolation",
            "is_isolated_client_id",
            "new_isolated_client_id",
            "new_isolated_client_secret",
            "ensure_isolated_stage_payload",
        ):
            if sym not in defined:
                violations.append(
                    _violation(rule, "tools/probe_session_guard.py", f"缺少必需导出符号: {sym}")
                )

    # 2. 校验 conftest.py 的 push_command 显式透传 target_client_id + client_secret
    conftest_p = repo_root / "frontend_tests/conftest.py"
    if conftest_p.exists():
        c_src = conftest_p.read_text(encoding="utf-8")
        c_tree = ast.parse(c_src, filename=str(conftest_p))
        push_fn = next((n for n in ast.walk(c_tree) if isinstance(n, ast.FunctionDef) and n.name == "push_command"), None)
        if push_fn is None:
            violations.append(_violation(rule, "frontend_tests/conftest.py", "缺失 push_command() 辅助函数"))
        else:
            p_seg = ast.get_source_segment(c_src, push_fn) or ""
            if "target_client_id" not in p_seg or "client_secret" not in p_seg:
                violations.append(
                    _violation(
                        rule,
                        "frontend_tests/conftest.py",
                        "push_command() 必须显式携带 target_client_id 与 client_secret 防止无定向广播",
                    )
                )

    # 3. AST 扫描所有线上/测试环境脚本（*_live.py、*_testenv.py、直接引用 kids-island.tonglu.ai
    #    或以 skipif(not os.environ.get("KIDS_E2E_BASE_URL")) 标记仅面向外部站运行的脚本）
    #    对舞台/代理写端点的调用必须显式传递 client_id / target_client_id
    live_files = []
    for p in sorted((repo_root / "frontend_tests").glob("*.py")):
        if p.name == "conftest.py":
            continue
        low = p.name.lower()
        txt_head = p.read_text(encoding="utf-8")
        if (
            low.endswith("_live.py")
            or low.endswith("_testenv.py")
            or "kids-island.tonglu.ai" in txt_head
            or 'not os.environ.get("KIDS_E2E_BASE_URL")' in txt_head
        ):
            live_files.append(p)
    for lf in live_files:
        rel = str(lf.relative_to(repo_root))
        src = lf.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(lf))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            # 检查函数调用参数中是否存在受控舞台写路径字面量
            hit_path = None
            for arg in list(node.args) + [kw.value for kw in node.keywords]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    if any(sp in arg.value for sp in ISOLATION_SENSITIVE_STAGE_PATHS):
                        hit_path = arg.value
                        break
            if not hit_path:
                continue
            # 若调用的是 api_fetch / requests.post / client.post 等，检查同调用中是否有 dict 携带 client_id / target_client_id
            # 或通过 ensure_isolated_stage_payload 包装
            seg = ast.get_source_segment(src, node) or ""
            has_guard_call = "ensure_isolated_stage_payload" in seg
            dict_args = [a for a in list(node.args) + [kw.value for kw in node.keywords] if isinstance(a, ast.Dict)]
            has_cid_key = any(_dict_has_any_key(d, {"client_id", "target_client_id"}) for d in dict_args)
            if not (has_guard_call or has_cid_key or "client_id" in seg or "target_client_id" in seg):
                violations.append(
                    _violation(
                        rule,
                        rel,
                        f"L{node.lineno} 线上/测试环境脚本调用 {hit_path!r} 未显式携带 client_id / target_client_id（存在跨端串台风险）",
                    )
                )

    # 4. 校验文档中已写入活体巡检会话隔离硬红线
    for doc_rel, markers in (
        ("docs/deploy-testenv.md", ("probe_session_guard", "client_id", "严禁")),
        ("docs/voice-wakeup-cross-repo-guide.md", ("probe_session_guard", "client_id", "串台")),
    ):
        dp = repo_root / doc_rel
        if not dp.exists():
            violations.append(_violation(rule, doc_rel, "缺失文档"))
            continue
        txt = dp.read_text(encoding="utf-8")
        missing = [m for m in markers if m not in txt]
        if missing:
            violations.append(
                _violation(rule, doc_rel, f"缺少活体巡检会话隔离规范锚点: {missing}")
            )

    return violations


# ===========================================================================
# V25：全仓 E2E 脆弱短等待治理与防新增 AST 门禁（护栏 C）
# ===========================================================================
_POLL_HELPER_NAMES: set[str] = {
    "wait_eval",
    "_wait_eval",
    "wait_until",
    "_wait_until",
    "active_frame",
    "_wait_for_actions",
    "_wait_actions",
    "wait_actions",
    "_poll",
}


def scan_e2e_fixed_waits(frontend_tests_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """用 Python AST 扫描 frontend_tests/*.py 中所有未标注豁免的固定等待调用。

    自动豁免（不计入脆弱等待债务）：
    1. 明确处于轮询辅助函数定义体内部（如 wait_eval / wait_until / active_frame）或服务启动轮询循环（for _ in range(...) + break）中的步进等待；
    2. 同行或前一行带有 `# negative-window:`（负向防误触发观察窗口，如确认未发生切屏/未发消息）
       或 `# mock-delay:`（模拟慢网/异步延迟）注释；
    3. 位于 lambda / route 模拟网络延迟回调中（page.route(..., lambda ... time.sleep(...))）。
    """
    results: dict[str, list[dict[str, Any]]] = {}
    for py in sorted(frontend_tests_dir.glob("*.py")):
        src = py.read_text(encoding="utf-8")
        lines = src.splitlines()
        tree = ast.parse(src, filename=str(py))

        # 建立父节点映射以识别轮询函数体、启动循环与 route 模拟延迟
        parent_map: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parent_map[child] = parent

        def _is_exempt(call_node: ast.Call) -> bool:
            lineno = getattr(call_node, "lineno", 0)
            # 检查同行和前一行注释
            for check_ln in (lineno, lineno - 1):
                if 1 <= check_ln <= len(lines):
                    ltxt = lines[check_ln - 1]
                    if "# negative-window:" in ltxt or "# mock-delay:" in ltxt:
                        return True
            # 沿父链检查是否在轮询辅助函数 / lambda 路由延迟 / 带 break 的轮询循环内
            cur: ast.AST | None = call_node
            while cur is not None:
                if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if cur.name in _POLL_HELPER_NAMES or cur.name.startswith("_wait_") or cur.name.startswith("wait_"):
                        return True
                if isinstance(cur, ast.Lambda):
                    return True
                if isinstance(cur, (ast.While, ast.For)):
                    # 循环体内同时含 break 或 return（即条件轮询退出循环，不是盲等）
                    has_early_exit = any(isinstance(sub, (ast.Break, ast.Return)) for sub in ast.walk(cur))
                    if has_early_exit:
                        return True
                cur = parent_map.get(cur)
            return False

        hits: list[dict[str, Any]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            kind = None
            if isinstance(node.func, ast.Attribute):
                if node.func.attr == "wait_for_timeout":
                    kind = "wait_for_timeout"
                elif node.func.attr == "sleep" and isinstance(node.func.value, ast.Name) and node.func.value.id in {"time", "asyncio"}:
                    kind = f"{node.func.value.id}.sleep"
            if kind is None:
                continue
            if _is_exempt(node):
                continue
            hits.append(
                {
                    "line": node.lineno,
                    "kind": kind,
                    "code": lines[node.lineno - 1].strip() if 1 <= node.lineno <= len(lines) else "",
                }
            )
        hits.sort(key=lambda x: x["line"])
        if hits:
            results[py.name] = hits
    return results


def check_v25_e2e_flaky_wait_governance(repo_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rule = "V25_E2E_FLAKY_FIXED_WAIT_GOVERNANCE_GUARD"
    violations: list[dict[str, Any]] = []
    ft_dir = repo_root / "frontend_tests"
    baseline_path = repo_root / "tools/e2e_wait_guard_baseline.json"

    scanned = scan_e2e_fixed_waits(ft_dir)
    current_counts = {fn: len(items) for fn, items in sorted(scanned.items())}
    current_total = sum(current_counts.values())

    summary: dict[str, Any] = {
        "current_total": current_total,
        "files_with_waits": len(current_counts),
        "baseline_total": None,
    }

    if not baseline_path.exists():
        violations.append(_violation(rule, "tools/e2e_wait_guard_baseline.json", "缺失 E2E 固定等待基线文件"))
        return violations, summary

    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    allowed_by_file: dict[str, int] = baseline.get("files", {})
    max_total = int(baseline.get("max_total", 0))
    summary["baseline_total"] = max_total

    # 1. 新文件零容忍 + 既有文件只减不增
    for fn, count in current_counts.items():
        if fn not in allowed_by_file:
            first_ln = scanned[fn][0]["line"]
            violations.append(
                _violation(
                    rule,
                    f"frontend_tests/{fn}",
                    f"L{first_ln} 新增 E2E 文件严禁引入未标注固定等待（发现 {count} 处，上限 0）；"
                    "请改用 wait_eval/wait_for_function/wait_for_selector，负向防误触发观察窗口请显式标注 `# negative-window:`",
                )
            )
        elif count > int(allowed_by_file[fn]):
            violations.append(
                _violation(
                    rule,
                    f"frontend_tests/{fn}",
                    f"未标注固定等待数量扩张：{count} > 基线上限 {allowed_by_file[fn]}（严禁新增脆弱 wait_for_timeout/sleep）",
                )
            )

    if current_total > max_total:
        violations.append(
            _violation(
                rule,
                "tools/e2e_wait_guard_baseline.json",
                f"全仓未标注固定等待总数扩张：{current_total} > 基线总上限 {max_total}",
            )
        )

    # 2. 校验 conftest.py 已导出统一确定性轮询辅助 wait_eval / wait_until
    conftest_p = ft_dir / "conftest.py"
    if conftest_p.exists():
        c_tree = ast.parse(conftest_p.read_text(encoding="utf-8"), filename=str(conftest_p))
        c_defs = {n.name for n in ast.walk(c_tree) if isinstance(n, ast.FunctionDef)}
        for helper in ("wait_eval", "wait_until"):
            if helper not in c_defs:
                violations.append(
                    _violation(rule, "frontend_tests/conftest.py", f"缺少统一确定性轮询辅助函数 {helper}()")
                )

    return violations, summary


# ===========================================================================
# V26：六期文档、单测与 CI 强制接线守卫
# ===========================================================================
def check_v26_docs_and_ci_integration(repo_root: Path) -> list[dict[str, Any]]:
    rule = "V26_VOICE_STAGE_V6_DOCS_AND_CI_INTEGRATION_GUARD"
    violations: list[dict[str, Any]] = []

    required_files = (
        ("docs/history/goal-1018-voice-stage-guardrails-v6/design.md", ("#999", "#1010", "bridge/remix", "V23", "V24", "V25")),
        ("docs/acceptance/goal-1018-voice-stage-guardrails-v6.md", ("#1018", "V23", "V24", "V25", "V26")),
        ("docs/voice-wakeup-cross-repo-guide.md", ("十二、六期深度复盘", "#1018", "V23", "V24", "V25")),
        ("backend/tests/test_goal1018_voice_stage_guardrails_v6.py", ("check_voice_wakeup_v6_guardrails", "bridge_remix", "ProbeIsolationViolation")),
        (".github/workflows/backend-tests.yml", ("check_voice_wakeup_v6_guardrails.py",)),
    )
    for rel, tokens in required_files:
        p = repo_root / rel
        if not p.exists():
            violations.append(_violation(rule, rel, "缺少六期必需文档/测试/CI 接线文件"))
            continue
        txt = p.read_text(encoding="utf-8")
        missing = [t for t in tokens if t not in txt]
        if missing:
            violations.append(_violation(rule, rel, f"缺少必需内容锚点: {missing}"))

    return violations


# ===========================================================================
# 汇总入口
# ===========================================================================
def run_all_v6_checks(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    v23 = check_v23_stage_mutation_entrypoints(repo_root)
    v24 = check_v24_probe_and_live_isolation(repo_root)
    v25, wait_summary = check_v25_e2e_flaky_wait_governance(repo_root)
    v26 = check_v26_docs_and_ci_integration(repo_root)
    all_v = [*v23, *v24, *v25, *v26]
    by_rule = {r: sum(1 for x in all_v if x["rule"] == r) for r in ALL_V6_RULES}
    return {
        "ok": len(all_v) == 0,
        "blocking": len(all_v),
        "rules": list(ALL_V6_RULES),
        "counts_by_rule": by_rule,
        "wait_governance": wait_summary,
        "violations": all_v,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="目标 #1018 语音与舞台控制六期防复发静态/AST 守卫（V23~V26）")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON")
    ap.add_argument("--repo-root", default=str(REPO_ROOT), help="仓库根目录")
    args = ap.parse_args(argv)

    report = run_all_v6_checks(Path(args.repo_root).resolve())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        wg = report["wait_governance"]
        print(
            f"[voice-wakeup-guardrails-v6] ok={report['ok']} blocking={report['blocking']} "
            f"e2e_unannotated_waits={wg['current_total']}/{wg['baseline_total']} "
            f"by_rule={report['counts_by_rule']}"
        )
        for v in report["violations"]:
            print(f"  FAIL [{v['rule']}] {v['file']}: {v['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
