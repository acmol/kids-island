#!/usr/bin/env python3
"""目标 #999 小小AI启蒙岛 · 语音通话与唤醒链路五期防复发静态守卫（V18~V22）。

针对四期 #953（V13~V17）完成后新增的 #987（纯语音代点交互桥缺失与只读 eval 误判 AI 注入不计分）、
#989（frontend_eval 在游戏结算后回执超时 ack:false,timed_out:true 导致语音卡顿），
以及 #986 / #988 / #992 / #993 密集合入 v75 过程中暴露的跨特性叠加风险与资源预算逼近问题，
落地 5 条零债务静态硬门禁（V18~V22）与结构化资源预算体检：

  V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT
      — 锁定 site.json 严禁回流已废弃重叠后端队列接口 frontend_eval/get_frontend_eval；
        锁定后端活跃 Tab 路由（CLIENT_ALIVE_SEC + asyncio.Event + 离线/失活快退诊断）
        及前端切关挂载缓冲 _pendingEvals 在 _cleanup() 必经 onEvalCancelled 0ms 快退
  V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT
      — 锁定前后端双层只读分类器（eval_safety.py + voice-stage-bridge.js）与运行时
        dom_mutated 同步后端 /game-sessions/taint 闭环；锁定通关三关推荐 next_choices
        与 js_injected 解耦、跨关旧会话防串污，以及 click_stage_action / post_clear_choices 契约
  V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT
      — 锁定「默认开启语音通话 + 进站唤醒常驻 Task 与本地启动提示 + 日常操作静默同步
        (recordUserAction 不强触发语音说话) + 主动关麦零外发」四态联合静态契约
  V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD
      — 结构化体检并守卫 4 项资源预算：
        (1) site.json agent/site_agent 与 tonglu.py system_prompt 三处一致且 <=4000 字（预警 3850）
        (2) site.json state_summary_hint <=500 字（预警 460）
        (3) site.json api[] 数量 <=20（预警 18）
        (4) 首屏静态外壳 gzip <=154 KB（预警 148 KB）且 15 个按需懒加载模块（含 lesson-result.js /
            voice-stage-bridge.js / action-sync.js / eyecare-rest.js / stage-eval-action.js 等）严禁回流首屏静态 import
  V22_VOICE_WAKEUP_V5_DOCS_AND_CI_INTEGRATION_GUARD
      — 校验五期复盘设计文档、验收文档、跨仓规范第十一章与 backend-tests.yml CI 接线齐全
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_V5_RULES = (
    "V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT",
    "V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT",
    "V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT",
    "V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD",
    "V22_VOICE_WAKEUP_V5_DOCS_AND_CI_INTEGRATION_GUARD",
)

# 平台硬配额与 #1002 锁定健康预算硬上限 / 预警线
PLATFORM_SYSTEM_PROMPT_LIMIT = 4000
PLATFORM_API_COUNT_LIMIT = 20
SYSTEM_PROMPT_HARD_LIMIT = 3400
SYSTEM_PROMPT_WARN_LIMIT = 3250
STATE_SUMMARY_HINT_HARD_LIMIT = 500
STATE_SUMMARY_HINT_WARN_LIMIT = 460
API_COUNT_HARD_LIMIT = 17
API_COUNT_WARN_LIMIT = 17
SHELL_WIRE_HARD_LIMIT_BYTES = 154 * 1024
SHELL_WIRE_WARN_LIMIT_BYTES = 148 * 1024

# #1002 已兼容合并的冗余 site.json API 名称（后端保留旧路径，但严禁回流 site.json 消耗槽位）
MERGED_REDUNDANT_SITE_APIS = (
    "navigate_lesson",
    "push_stage_command",
    "get_knowledge_catalog",
    "get_agent_screenshot",
)

# 全量按需懒加载模块清单（严禁回流至首屏 index.html + app.js 顶层静态 import 闭包）
ALL_LAZY_MODULES = (
    "js/speak-voice-router.js",
    "js/game-finish-bridge.js",
    "js/sdk-context.js",
    "js/platform-tts.js",
    "js/parent-report.js",
    "js/lesson-result.js",
    "js/voice-stage-bridge.js",
    "js/action-sync.js",
    "js/eyecare-rest.js",
    "js/stage-eval-action.js",
    "js/overlay-styles.js",
    "js/secondary-panels.js",
    "js/lesson-drawer.js",
    "js/daily-quest-overlay.js",
    "js/sdk-actions.js",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)
_STATIC_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:[^;]+?\s+from\s+)?["'](\.[^"']+)["']""",
    re.M,
)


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


def _extract_method_body(src: str, pattern: str) -> str | None:
    m = re.search(pattern, src)
    if not m:
        return None
    brace_idx = src.find("{", m.end() - 1)
    if brace_idx < 0:
        return None
    return _extract_brace_block(src, brace_idx)


def _extract_tonglu_system_prompt(tonglu_src: str) -> str | None:
    """从 backend/app/tonglu.py 安全解析 SITE_AGENT_SYSTEM_PROMPT 字符串值（零副作用）。"""
    import ast

    try:
        tree = ast.parse(tonglu_src)
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "SITE_AGENT_SYSTEM_PROMPT":
                    try:
                        val = ast.literal_eval(node.value)
                        if isinstance(val, str):
                            return val
                    except Exception:
                        return None
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "SITE_AGENT_SYSTEM_PROMPT" and node.value is not None:
                try:
                    val = ast.literal_eval(node.value)
                    if isinstance(val, str):
                        return val
                except Exception:
                    return None
    return None


def measure_v5_resource_budgets(root: Path) -> dict[str, Any]:
    """结构化体检五期四大资源预算：system_prompt / state_summary_hint / api_count / 首屏外壳与懒加载模块。"""
    fe_root = root / "frontend"
    files: list[str] = []
    for seed in ("index.html", "styles.css", "app.js"):
        if (fe_root / seed).is_file():
            files.append(seed)

    idx = 0
    while idx < len(files):
        rel = files[idx]
        idx += 1
        if not rel.endswith(".js"):
            continue
        fp = fe_root / rel
        if not fp.is_file():
            continue
        cleaned = _strip_js_comments(fp.read_text("utf-8"))
        for m in _STATIC_IMPORT_RE.finditer(cleaned):
            spec = m.group(1)
            target = (fp.parent / spec).resolve()
            try:
                child_rel = target.relative_to(fe_root.resolve()).as_posix()
            except ValueError:
                continue
            if child_rel not in files and target.is_file():
                files.append(child_rel)

    if (fe_root / "fonts" / "kids-shell.woff2").is_file():
        files.append("fonts/kids-shell.woff2")

    breakdown: list[dict[str, Any]] = []
    total_raw = 0
    total_wire = 0
    for rel in files:
        raw_bytes = (fe_root / rel).read_bytes()
        wire_bytes = len(raw_bytes) if rel.endswith(".woff2") else len(gzip.compress(raw_bytes, compresslevel=6))
        total_raw += len(raw_bytes)
        total_wire += wire_bytes
        breakdown.append({"file": rel, "raw_bytes": len(raw_bytes), "wire_bytes": wire_bytes})
    breakdown.sort(key=lambda x: (-x["wire_bytes"], x["file"]))

    leaked_lazy = [m for m in ALL_LAZY_MODULES if m in files]
    lazy_sizes = {}
    for mod in ALL_LAZY_MODULES:
        mp = fe_root / mod
        if mp.is_file():
            rb = mp.read_bytes()
            lazy_sizes[mod] = {
                "raw_bytes": len(rb),
                "wire_bytes": len(gzip.compress(rb, compresslevel=6)),
            }

    site_path = root / "site.json"
    site = json.loads(site_path.read_text("utf-8")) if site_path.is_file() else {}
    agent = site.get("agent") if isinstance(site.get("agent"), dict) else {}
    site_agent = site.get("site_agent") if isinstance(site.get("site_agent"), dict) else {}
    apis = site.get("api") if isinstance(site.get("api"), list) else []

    agent_prompt = str(agent.get("system_prompt") or "")
    site_agent_prompt = str(site_agent.get("system_prompt") or "")
    hint = str(agent.get("state_summary_hint") or "")
    tonglu_path = root / "backend" / "app" / "tonglu.py"
    tonglu_prompt = _extract_tonglu_system_prompt(tonglu_path.read_text("utf-8")) if tonglu_path.is_file() else None

    return {
        "system_prompt": {
            "length": len(agent_prompt),
            "site_agent_length": len(site_agent_prompt),
            "tonglu_length": len(tonglu_prompt) if tonglu_prompt is not None else None,
            "all_three_equal": (
                bool(agent_prompt)
                and agent_prompt == site_agent_prompt
                and tonglu_prompt == agent_prompt
            ),
            "hard_limit": SYSTEM_PROMPT_HARD_LIMIT,
            "warn_limit": SYSTEM_PROMPT_WARN_LIMIT,
            "platform_limit": PLATFORM_SYSTEM_PROMPT_LIMIT,
            "headroom": SYSTEM_PROMPT_HARD_LIMIT - len(agent_prompt),
            "platform_headroom": PLATFORM_SYSTEM_PROMPT_LIMIT - len(agent_prompt),
            "usage_pct": round(len(agent_prompt) * 100.0 / PLATFORM_SYSTEM_PROMPT_LIMIT, 2),
            "warn_exceeded": len(agent_prompt) >= SYSTEM_PROMPT_WARN_LIMIT,
            "hard_exceeded": len(agent_prompt) > SYSTEM_PROMPT_HARD_LIMIT,
            "platform_exceeded": len(agent_prompt) > PLATFORM_SYSTEM_PROMPT_LIMIT,
        },
        "state_summary_hint": {
            "length": len(hint),
            "hard_limit": STATE_SUMMARY_HINT_HARD_LIMIT,
            "warn_limit": STATE_SUMMARY_HINT_WARN_LIMIT,
            "headroom": STATE_SUMMARY_HINT_HARD_LIMIT - len(hint),
            "usage_pct": round(len(hint) * 100.0 / STATE_SUMMARY_HINT_HARD_LIMIT, 2),
            "warn_exceeded": len(hint) >= STATE_SUMMARY_HINT_WARN_LIMIT,
            "hard_exceeded": len(hint) > STATE_SUMMARY_HINT_HARD_LIMIT,
        },
        "api_count": {
            "count": len(apis),
            "hard_limit": API_COUNT_HARD_LIMIT,
            "warn_limit": API_COUNT_WARN_LIMIT,
            "platform_limit": PLATFORM_API_COUNT_LIMIT,
            "headroom": API_COUNT_HARD_LIMIT - len(apis),
            "platform_headroom": PLATFORM_API_COUNT_LIMIT - len(apis),
            "usage_pct": round(len(apis) * 100.0 / PLATFORM_API_COUNT_LIMIT, 2),
            "warn_exceeded": len(apis) >= API_COUNT_WARN_LIMIT,
            "hard_exceeded": len(apis) > API_COUNT_HARD_LIMIT,
            "platform_exceeded": len(apis) > PLATFORM_API_COUNT_LIMIT,
            "merged_backflow": [
                str(a.get("name") or "")
                for a in apis
                if isinstance(a, dict) and str(a.get("name") or "") in MERGED_REDUNDANT_SITE_APIS
            ],
        },
        "first_screen_shell": {
            "file_count": len(files),
            "total_raw_bytes": total_raw,
            "total_wire_bytes": total_wire,
            "total_wire_kb": round(total_wire / 1024.0, 2),
            "hard_limit_kb": round(SHELL_WIRE_HARD_LIMIT_BYTES / 1024.0, 2),
            "warn_limit_kb": round(SHELL_WIRE_WARN_LIMIT_BYTES / 1024.0, 2),
            "headroom_kb": round((SHELL_WIRE_HARD_LIMIT_BYTES - total_wire) / 1024.0, 2),
            "usage_pct": round(total_wire * 100.0 / SHELL_WIRE_HARD_LIMIT_BYTES, 2),
            "warn_exceeded": total_wire > SHELL_WIRE_WARN_LIMIT_BYTES,
            "hard_exceeded": total_wire > SHELL_WIRE_HARD_LIMIT_BYTES,
            "leaked_lazy_modules": leaked_lazy,
            "top_files": breakdown[:6],
            "lazy_modules_count": len(lazy_sizes),
            "lazy_modules_wire_kb": round(sum(x["wire_bytes"] for x in lazy_sizes.values()) / 1024.0, 2),
        },
    }


def _check_v18_eval_channel_dedup_and_fast_fail(root: Path) -> list[dict[str, Any]]:
    """V18：重叠 frontend_eval 禁回流 + 活跃 tab 路由快退 + 前端切关 _pendingEvals 0ms 快退。"""
    findings: list[dict[str, Any]] = []
    rule = "V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT"

    # 1. site.json 严禁暴露已废弃的慢速队列 frontend_eval / get_frontend_eval
    site_path = root / "site.json"
    if not site_path.is_file():
        findings.append({"rule": rule, "id": "V18:site_json_missing", "file": "site.json", "detail": "缺少 site.json"})
    else:
        site = json.loads(site_path.read_text("utf-8"))
        api_names = {str(a.get("name") or "") for a in (site.get("api") or []) if isinstance(a, dict)}
        for forbidden in ("frontend_eval", "get_frontend_eval"):
            if forbidden in api_names:
                findings.append({
                    "rule": rule,
                    "id": f"V18:forbidden_legacy_eval_api:{forbidden}",
                    "file": "site.json",
                    "detail": f"site.json api[] 违规重新暴露已废弃重叠后端队列接口 {forbidden}，请统一走平台 site_agent_control(action='stage_eval')",
                })

    # 2. backend/app/agent_bridge.py 必须保留 CLIENT_ALIVE_SEC 与事件驱动唤醒
    ab_path = root / "backend" / "app" / "agent_bridge.py"
    if not ab_path.is_file():
        findings.append({"rule": rule, "id": "V18:agent_bridge_missing", "file": "backend/app/agent_bridge.py", "detail": "缺少 agent_bridge.py"})
    else:
        ab_src = ab_path.read_text("utf-8")
        for token, desc in (
            ("CLIENT_ALIVE_SEC", "活跃 Tab 判定窗口 CLIENT_ALIVE_SEC"),
            ("asyncio.Event", "eval 回执事件驱动 asyncio.Event 唤醒"),
            ("subscribe_eval_waiter", "注册 eval 异步等待器 subscribe_eval_waiter"),
        ):
            if token not in ab_src:
                findings.append({
                    "rule": rule,
                    "id": f"V18:agent_bridge_missing:{token}",
                    "file": "backend/app/agent_bridge.py",
                    "detail": f"backend/app/agent_bridge.py 缺失 {desc}",
                })

    # 3. backend/app/main.py 必须保留离线/失活 tab 快速失败诊断
    main_path = root / "backend" / "app" / "main.py"
    if main_path.is_file():
        main_src = main_path.read_text("utf-8")
        for token, desc in (
            ("no_active_client", "无活跃前端时 0ms 快退 failure_reason=no_active_client"),
            ("target_client_stale", "显式过期 client_id 诊断 target_client_stale"),
            ("fallback_used", "自动回退活跃 tab 标记 fallback_used"),
        ):
            if token not in main_src:
                findings.append({
                    "rule": rule,
                    "id": f"V18:main_missing_eval_diag:{token}",
                    "file": "backend/app/main.py",
                    "detail": f"backend/app/main.py 缺失 {desc}",
                })

    # 4. frontend/js/stage.js 必须缓冲挂载中 eval 并在 _cleanup() 立即通过 onEvalCancelled 快退
    stage_path = root / "frontend" / "js" / "stage.js"
    if not stage_path.is_file():
        findings.append({"rule": rule, "id": "V18:stage_js_missing", "file": "frontend/js/stage.js", "detail": "缺少 stage.js"})
    else:
        stage_src = _strip_js_comments(stage_path.read_text("utf-8"))
        for token in ("_pendingEvals", "_flushPendingEvals", "onEvalCancelled"):
            if token not in stage_src:
                findings.append({
                    "rule": rule,
                    "id": f"V18:stage_js_missing:{token}",
                    "file": "frontend/js/stage.js",
                    "detail": f"frontend/js/stage.js 缺失 {token}，切关或挂载期 eval 可能丢包或悬空超时",
                })
        cleanup_body = _extract_method_body(stage_src, r"\b_cleanup\s*\(\s*\)\s*\{")
        if not cleanup_body or "onEvalCancelled" not in cleanup_body:
            findings.append({
                "rule": rule,
                "id": "V18:stage_cleanup_silent_drop_pending_evals",
                "file": "frontend/js/stage.js",
                "detail": "StageManager._cleanup() 清理 _pendingEvals 时必须回调 onEvalCancelled 0ms 快退，严禁静默丢弃导致调用方硬等超时",
            })

    # 5. frontend/app.js 必须给 StageManager 接入 onEvalCancelled
    app_path = root / "frontend" / "app.js"
    if app_path.is_file():
        app_src = _strip_js_comments(app_path.read_text("utf-8"))
        if "onEvalCancelled" not in app_src:
            findings.append({
                "rule": rule,
                "id": "V18:app_missing_onEvalCancelled_wiring",
                "file": "frontend/app.js",
                "detail": "frontend/app.js 实例化 StageManager 时必须接入 onEvalCancelled 唤醒 pendingEvalWaiters 实现 0ms 快退",
            })

    # 6. frontend/js/stage-eval-action.js 必须返回完整诊断字段并精准区分 stage_changed
    sea_path = root / "frontend" / "js" / "stage-eval-action.js"
    if not sea_path.is_file():
        findings.append({"rule": rule, "id": "V18:stage_eval_action_missing", "file": "frontend/js/stage-eval-action.js", "detail": "缺少 stage-eval-action.js"})
    else:
        sea_src = _strip_js_comments(sea_path.read_text("utf-8"))
        for token in ("elapsed_ms", "failure_reason", "stage_kind", "stage_changed"):
            if token not in sea_src:
                findings.append({
                    "rule": rule,
                    "id": f"V18:stage_eval_action_missing:{token}",
                    "file": "frontend/js/stage-eval-action.js",
                    "detail": f"frontend/js/stage-eval-action.js 缺失诊断字段或快退分支 {token}",
                })

    return findings


def _check_v19_readonly_taint_and_post_clear_decouple(root: Path) -> list[dict[str, Any]]:
    """V19：只读 eval 零污点 + 运行时 dom_mutated 同步后端 taint + 通关三关推荐与 js_injected 解耦 + 跨关零串污。"""
    findings: list[dict[str, Any]] = []
    rule = "V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT"

    # 1. 后端 eval_safety.py 与前端 voice-stage-bridge.js 双层只读分类器
    es_path = root / "backend" / "app" / "eval_safety.py"
    if not es_path.is_file():
        findings.append({"rule": rule, "id": "V19:eval_safety_missing", "file": "backend/app/eval_safety.py", "detail": "缺少 backend/app/eval_safety.py"})
    else:
        es_src = es_path.read_text("utf-8")
        for tok in ("dom_mutation_method", "dom_event_trigger", "game_or_bridge_write", "computed_member_call", "classify_eval_code"):
            if tok not in es_src:
                findings.append({
                    "rule": rule,
                    "id": f"V19:eval_safety_missing:{tok}",
                    "file": "backend/app/eval_safety.py",
                    "detail": f"backend/app/eval_safety.py 缺失只读安全分类规则 {tok}",
                })

    vsb_path = root / "frontend" / "js" / "voice-stage-bridge.js"
    if not vsb_path.is_file():
        findings.append({"rule": rule, "id": "V19:voice_stage_bridge_missing", "file": "frontend/js/voice-stage-bridge.js", "detail": "缺少 voice-stage-bridge.js"})
    else:
        vsb_src = _strip_js_comments(vsb_path.read_text("utf-8"))
        for tok in ("isReadonlyJsSnippet", "runStageInteract", "handleStageEvalResultEvent"):
            if tok not in vsb_src:
                findings.append({
                    "rule": rule,
                    "id": f"V19:voice_stage_bridge_missing:{tok}",
                    "file": "frontend/js/voice-stage-bridge.js",
                    "detail": f"frontend/js/voice-stage-bridge.js 缺失核心导出 {tok}",
                })

    # 2. stage-eval-action.js：拒绝 readonly_violation + 运行时 dom_mutated 必同步上报后端 /game-sessions/taint
    sea_path = root / "frontend" / "js" / "stage-eval-action.js"
    if sea_path.is_file():
        sea_src = _strip_js_comments(sea_path.read_text("utf-8"))
        if "readonly_violation" not in sea_src:
            findings.append({
                "rule": rule,
                "id": "V19:stage_eval_action_missing_readonly_violation",
                "file": "frontend/js/stage-eval-action.js",
                "detail": "stage-eval-action.js 必须对伪装只读的写代码返回 readonly_violation 拒绝执行",
            })
        dom_mut_idx = sea_src.find("ev.dom_mutated")
        if dom_mut_idx < 0:
            findings.append({
                "rule": rule,
                "id": "V19:stage_eval_action_missing_dom_mutated",
                "file": "frontend/js/stage-eval-action.js",
                "detail": "stage-eval-action.js 缺失运行时 ev.dom_mutated 捕获回填污点逻辑",
            })
        else:
            dom_mut_block = _extract_brace_block(sea_src, sea_src.find("{", dom_mut_idx))
            if "/game-sessions/taint" not in dom_mut_block:
                findings.append({
                    "rule": rule,
                    "id": "V19:dom_mutated_missing_backend_taint_post",
                    "file": "frontend/js/stage-eval-action.js",
                    "detail": "stage-eval-action.js 捕获运行时 ev.dom_mutated 时必须同步 POST /game-sessions/taint 落库，防止前后端防作弊会话态失同步",
                })

    # 3. backend/app/main.py：通关三关推荐 next_choices 严禁误绑 not js_injected，且必须拦截跨关旧会话串污
    main_path = root / "backend" / "app" / "main.py"
    if main_path.is_file():
        main_src = main_path.read_text("utf-8")
        if "stale_session_ignored" not in main_src:
            findings.append({
                "rule": rule,
                "id": "V19:main_missing_stale_session_isolation",
                "file": "backend/app/main.py",
                "detail": "backend/app/main.py 缺失跨关旧会话隔离逻辑 stale_session_ignored（防旧关 js_injected 污点连坐新关）",
            })
        if re.search(r"if\s+r\.score\s*>=\s*40\s+and\s+[^\n]*not\s+js_injected", main_src):
            findings.append({
                "rule": rule,
                "id": "V19:post_clear_choices_coupled_to_js_injected",
                "file": "backend/app/main.py",
                "detail": "通关三关推荐 next_choices 违规重新绑定了 not js_injected，会导致 AI 交互/改题后吞掉通关推荐面板（#988 回归）",
            })
        if "post_clear_choices" not in main_src or "build_post_clear_choices" not in main_src:
            findings.append({
                "rule": rule,
                "id": "V19:main_missing_post_clear_choices",
                "file": "backend/app/main.py",
                "detail": "backend/app/main.py 缺失 post_clear_choices / build_post_clear_choices 暴露",
            })

    # 4. site.json：目标 #1086 禁止回流慢速后端队列 click_stage_action，统一走平台直连 SDK action
    site_path = root / "site.json"
    if site_path.is_file():
        site = json.loads(site_path.read_text("utf-8"))
        api_map = {str(a.get("name") or ""): a for a in (site.get("api") or []) if isinstance(a, dict)}
        csa = api_map.get("click_stage_action")
        if csa is not None:
            findings.append({
                "rule": rule,
                "id": "V19:site_json_click_stage_action_backend_queue_backflow",
                "file": "site.json",
                "detail": "site.json api[] 不应重新暴露慢速后端 SSE 队列接口 click_stage_action，请统一走平台 site_agent_control(kind='action',action='click_stage_action')",
            })
        prompt_txt = str((site.get("agent") or {}).get("system_prompt") or "")
        if "site_agent_control(kind='action',action='click_stage_action'" not in prompt_txt:
            findings.append({
                "rule": rule,
                "id": "V19:site_json_click_stage_action_prompt_missing",
                "file": "site.json",
                "detail": "site.json system_prompt 缺少直连 SDK action click_stage_action 指引",
            })

    return findings


def _check_v20_default_voice_wakeup_silent_sync_four_state(root: Path) -> list[dict[str, Any]]:
    """V20：默认开启语音通话 + 进站唤醒常驻 Task 与本地提示 + 静默操作同步 + 主动关麦四态联合契约。"""
    findings: list[dict[str, Any]] = []
    rule = "V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT"

    # 1. site.json 默认开麦双开关
    site_path = root / "site.json"
    if site_path.is_file():
        site = json.loads(site_path.read_text("utf-8"))
        if not (site.get("agent") or {}).get("voice_default_on"):
            findings.append({"rule": rule, "id": "V20:agent_voice_default_on_false", "file": "site.json", "detail": "site.json agent.voice_default_on 必须为 true"})
        if not (site.get("site_agent") or {}).get("voice_call_default_on"):
            findings.append({"rule": rule, "id": "V20:site_agent_voice_call_default_on_false", "file": "site.json", "detail": "site.json site_agent.voice_call_default_on 必须为 true"})

    # 2. supai-sdk-bridge.js：四态闭环（默认开麦自愈 + 手势续连 + taskWaking 追踪 + 关麦零外发）
    sb_path = root / "frontend" / "js" / "supai-sdk-bridge.js"
    if not sb_path.is_file():
        findings.append({"rule": rule, "id": "V20:supai_sdk_bridge_missing", "file": "frontend/js/supai-sdk-bridge.js", "detail": "缺少 supai-sdk-bridge.js"})
    else:
        sb_src = _strip_js_comments(sb_path.read_text("utf-8"))
        for tok, desc in (
            ("/_supai/agent/voice-pref", "默认开麦服务端 voice_enabled_pref 自愈"),
            ("_armGestureResume", "无手势软拦截进入 awaiting_gesture 并绑定首触续连"),
            ("taskWaking", "进站常驻 Task 唤醒状态 taskWaking 追踪"),
            ("syncUserAction", "静默用户操作同步入口 syncUserAction"),
            ("_canOutboundToAgent", "主动关麦严格零外发门控 _canOutboundToAgent"),
        ):
            if tok not in sb_src:
                findings.append({
                    "rule": rule,
                    "id": f"V20:supai_sdk_bridge_missing:{tok}",
                    "file": "frontend/js/supai-sdk-bridge.js",
                    "detail": f"frontend/js/supai-sdk-bridge.js 缺失 {desc}",
                })
        sync_body = _extract_method_body(sb_src, r"\bsyncUserAction\s*\([^)]*\)\s*\{")
        if not sync_body or "_canOutboundToAgent" not in sync_body:
            findings.append({
                "rule": rule,
                "id": "V20:syncUserAction_unprotected_when_voice_off",
                "file": "frontend/js/supai-sdk-bridge.js",
                "detail": "SupaiSdkBridge.syncUserAction 必须首先检查 _canOutboundToAgent()，确保关麦时零外发（#972）",
            })

    # 3. app.js：慢唤醒不可用保护 + 本地启动提示 + 就绪瞬停防叠音
    app_path = root / "frontend" / "app.js"
    if app_path.is_file():
        app_src = _strip_js_comments(app_path.read_text("utf-8"))
        for tok, desc in (
            ("isSiteTaskWaking", "常驻 Task 慢唤醒判定函数 isSiteTaskWaking"),
            ("callUnavailable", "慢唤醒通话按钮不可用保护 data-call-unavailable"),
            ("interruptLocalSpeech", "通话就绪瞬间打断本地启动提示防叠音"),
            ("recordUserAction", "统一用户操作静默记录入口 recordUserAction"),
        ):
            if tok not in app_src:
                findings.append({
                    "rule": rule,
                    "id": f"V20:app_missing:{tok}",
                    "file": "frontend/app.js",
                    "detail": f"frontend/app.js 缺失 {desc}",
                })
        if re.search(r'nextVc\.status\s*===\s*"connected"\s*&&\s*prevStatus\s*===\s*"waking"', app_src):
            findings.append({
                "rule": rule,
                "id": "V20:app_narrow_waking_interrupt_condition",
                "file": "frontend/app.js",
                "detail": "voice_call_woke 瞬停本地启动提示严禁仅匹配 prevStatus==='waking'（经 standby/connecting 中转到 connected 时会漏打断致叠音）",
            })

    # 4. action-sync.js + sdk-context.js：静默操作同步绝不强制发声 + 家长隐私区脱敏
    as_path = root / "frontend" / "js" / "action-sync.js"
    if not as_path.is_file():
        findings.append({"rule": rule, "id": "V20:action_sync_missing", "file": "frontend/js/action-sync.js", "detail": "缺少 action-sync.js"})
    else:
        as_src = _strip_js_comments(as_path.read_text("utf-8"))
        for tok, desc in (
            ("parent_private", "家长锁/家长看板隐私脱敏 parent_private"),
            ("user_help_hint", "仅显式「听提示」求助走 user_help_hint 唤醒波波"),
            ("HELP_HINT_BTN_RE", "求助按钮正则白名单 HELP_HINT_BTN_RE"),
        ):
            if tok not in as_src:
                findings.append({
                    "rule": rule,
                    "id": f"V20:action_sync_missing:{tok}",
                    "file": "frontend/js/action-sync.js",
                    "detail": f"frontend/js/action-sync.js 缺失 {desc}",
                })

    sc_path = root / "frontend" / "js" / "sdk-context.js"
    if not sc_path.is_file():
        findings.append({"rule": rule, "id": "V20:sdk_context_missing", "file": "frontend/js/sdk-context.js", "detail": "缺少 sdk-context.js"})
    else:
        sc_src = _strip_js_comments(sc_path.read_text("utf-8"))
        deliver_body = _extract_method_body(sc_src, r"\bexport\s+async\s+function\s+deliverSilentUserAction\s*\([^)]*\)\s*\{")
        if not deliver_body:
            findings.append({
                "rule": rule,
                "id": "V20:deliverSilentUserAction_missing",
                "file": "frontend/js/sdk-context.js",
                "detail": "frontend/js/sdk-context.js 缺失 deliverSilentUserAction",
            })
        else:
            if re.search(r"notifyAgent\s*:\s*true", deliver_body):
                findings.append({
                    "rule": rule,
                    "id": "V20:deliverSilentUserAction_forces_notifyAgent_true",
                    "file": "frontend/js/sdk-context.js",
                    "detail": "deliverSilentUserAction 严禁设置 notifyAgent: true（日常操作同步必须保持静默不强触发语音说话）",
                })
            if "notifyAgent: false" not in deliver_body and "notifyAgent:false" not in deliver_body:
                findings.append({
                    "rule": rule,
                    "id": "V20:deliverSilentUserAction_missing_notifyAgent_false",
                    "file": "frontend/js/sdk-context.js",
                    "detail": "deliverSilentUserAction 回退 pushState 时必须显式声明 notifyAgent: false",
                })
            if "_canOutboundToAgent" not in deliver_body:
                findings.append({
                    "rule": rule,
                    "id": "V20:deliverSilentUserAction_missing_voice_off_guard",
                    "file": "frontend/js/sdk-context.js",
                    "detail": "deliverSilentUserAction 投递前必须复核 _canOutboundToAgent()，防防抖期间关麦泄漏外发",
                })
        for tok in ("force_speech: false", "allow_silence: true", "silent: true"):
            if tok not in sc_src:
                findings.append({
                    "rule": rule,
                    "id": f"V20:sdk_context_missing_silent_flag:{tok}",
                    "file": "frontend/js/sdk-context.js",
                    "detail": f"frontend/js/sdk-context.js 缺失静默同步载荷标记 {tok}",
                })

    return findings


def _check_v21_resource_budget_and_lazy_modules(root: Path, budgets: dict[str, Any]) -> list[dict[str, Any]]:
    """V21：资源预算硬门禁（#1002 健康硬上限 3400 字 / 500 字 / 17 API / 154 KB 外壳）与 15 个懒加载模块防回流守卫。"""
    findings: list[dict[str, Any]] = []
    rule = "V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"

    sp = budgets["system_prompt"]
    if not sp["all_three_equal"]:
        findings.append({
            "rule": rule,
            "id": "V21:system_prompt_drift_across_three_places",
            "file": "site.json",
            "detail": (
                f"system_prompt 三处不一致：agent={sp['length']}, "
                f"site_agent={sp['site_agent_length']}, tonglu.py={sp['tonglu_length']}"
            ),
        })
    if sp["hard_exceeded"]:
        findings.append({
            "rule": rule,
            "id": "V21:system_prompt_exceeds_3400",
            "file": "site.json",
            "detail": (
                f"site.json system_prompt 长度 {sp['length']} 超过健康预算硬上限 {sp['hard_limit']} 字"
                f"（平台硬配额 {sp['platform_limit']}，须保留 >=600 字安全余量）"
            ),
        })
    if sp["platform_exceeded"]:
        findings.append({
            "rule": rule,
            "id": "V21:system_prompt_exceeds_4000",
            "file": "site.json",
            "detail": f"site.json system_prompt 长度 {sp['length']} 超过平台硬上限 {sp['platform_limit']} 字",
        })

    sh = budgets["state_summary_hint"]
    if sh["hard_exceeded"]:
        findings.append({
            "rule": rule,
            "id": "V21:state_summary_hint_exceeds_500",
            "file": "site.json",
            "detail": f"site.json state_summary_hint 长度 {sh['length']} 超过硬上限 {sh['hard_limit']} 字",
        })

    ac = budgets["api_count"]
    for backflow in ac.get("merged_backflow") or []:
        findings.append({
            "rule": rule,
            "id": f"V21:merged_redundant_api_backflow:{backflow}",
            "file": "site.json",
            "detail": f"site.json api[] 违规回流已兼容合并的冗余端点 {backflow}（后端旧路径仍保留兼容，但严禁再占 site.json 槽位）",
        })
    if ac["hard_exceeded"]:
        findings.append({
            "rule": rule,
            "id": "V21:api_count_exceeds_17",
            "file": "site.json",
            "detail": (
                f"site.json api[] 数量 {ac['count']} 超过健康预算硬上限 {ac['hard_limit']} 个"
                f"（平台硬配额 {ac['platform_limit']}，须保留 >=3 槽安全余量）"
            ),
        })
    if ac["platform_exceeded"]:
        findings.append({
            "rule": rule,
            "id": "V21:api_count_exceeds_20",
            "file": "site.json",
            "detail": f"site.json api[] 数量 {ac['count']} 超过平台硬上限 {ac['platform_limit']} 个",
        })

    fs = budgets["first_screen_shell"]
    for leaked in fs["leaked_lazy_modules"]:
        findings.append({
            "rule": rule,
            "id": f"V21:lazy_module_leaked_into_first_screen:{leaked}",
            "file": f"frontend/{leaked}",
            "detail": f"按需懒加载模块 frontend/{leaked} 违规被首屏静态 import 闭包引入，必须保持按需 dynamic import()",
        })
    if fs["hard_exceeded"]:
        top_desc = ", ".join(f"{x['file']}={x['wire_bytes']/1024:.1f}KB" for x in fs["top_files"][:4])
        findings.append({
            "rule": rule,
            "id": "V21:first_screen_shell_exceeds_154kb",
            "file": "frontend/app.js",
            "detail": f"首屏静态外壳 gzip 体积 {fs['total_wire_kb']} KB 超过硬上限 {fs['hard_limit_kb']} KB（Top: {top_desc}）",
        })

    return findings


def _check_v22_docs_and_ci_integration(root: Path) -> list[dict[str, Any]]:
    """V22：五期深度反思设计文档、验收文档、跨仓规范第十一章与 CI 接线守卫。"""
    findings: list[dict[str, Any]] = []
    rule = "V22_VOICE_WAKEUP_V5_DOCS_AND_CI_INTEGRATION_GUARD"

    for rel, must_tokens in (
        (
            "docs/history/goal-999-voice-wakeup-guardrails-v5/design.md",
            ("#999", "#987", "#989", "V18", "V19", "V20", "V21", "V22"),
        ),
        (
            "docs/acceptance/goal-999-voice-wakeup-guardrails-v5.md",
            ("#999", "check_voice_wakeup_v5_guardrails.py", "V18", "V21"),
        ),
        (
            "docs/voice-wakeup-cross-repo-guide.md",
            ("十一、五期深度复盘", "#999", "V18", "V21"),
        ),
        (
            ".github/workflows/backend-tests.yml",
            ("check_voice_wakeup_v5_guardrails.py",),
        ),
    ):
        fp = root / rel
        if not fp.is_file():
            findings.append({"rule": rule, "id": f"V22:missing_file:{rel}", "file": rel, "detail": f"缺少五期必需文件 {rel}"})
            continue
        text = fp.read_text("utf-8")
        missing = [t for t in must_tokens if t not in text]
        if missing:
            findings.append({
                "rule": rule,
                "id": f"V22:doc_missing_tokens:{rel}",
                "file": rel,
                "detail": f"{rel} 缺少五期关键内容标记: {missing}",
            })

    return findings


def collect_v5_findings(root: Path = REPO_ROOT, rules: set[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    budgets = measure_v5_resource_budgets(root)
    checkers = {
        "V18_EVAL_CHANNEL_DEDUP_AND_FAST_FAIL_CONTRACT": lambda r: _check_v18_eval_channel_dedup_and_fast_fail(r),
        "V19_READONLY_TAINT_AND_POST_CLEAR_DECOUPLE_CONTRACT": lambda r: _check_v19_readonly_taint_and_post_clear_decouple(r),
        "V20_DEFAULT_VOICE_WAKEUP_SILENT_SYNC_FOUR_STATE_CONTRACT": lambda r: _check_v20_default_voice_wakeup_silent_sync_four_state(r),
        "V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD": lambda r: _check_v21_resource_budget_and_lazy_modules(r, budgets),
        "V22_VOICE_WAKEUP_V5_DOCS_AND_CI_INTEGRATION_GUARD": lambda r: _check_v22_docs_and_ci_integration(r),
    }
    findings: list[dict[str, Any]] = []
    for name in ALL_V5_RULES:
        if rules and name not in rules:
            continue
        findings.extend(checkers[name](root))
    return findings, budgets


def evaluate_v5(root: Path = REPO_ROOT, rules: set[str] | None = None) -> dict[str, Any]:
    findings, budgets = collect_v5_findings(root, rules=rules)
    warnings: list[str] = []
    sp = budgets["system_prompt"]
    if sp["warn_exceeded"] and not sp["hard_exceeded"]:
        warnings.append(
            f"[BUDGET-WARN] site.json system_prompt={sp['length']}/{sp['hard_limit']} 字"
            f"（使用率 {sp['usage_pct']}%，仅余 {sp['headroom']} 字，超预警线 {sp['warn_limit']}）"
        )
    sh = budgets["state_summary_hint"]
    if sh["warn_exceeded"] and not sh["hard_exceeded"]:
        warnings.append(
            f"[BUDGET-WARN] site.json state_summary_hint={sh['length']}/{sh['hard_limit']} 字"
            f"（使用率 {sh['usage_pct']}%，仅余 {sh['headroom']} 字，超预警线 {sh['warn_limit']}）"
        )
    ac = budgets["api_count"]
    if ac["warn_exceeded"] and not ac["hard_exceeded"]:
        warnings.append(
            f"[BUDGET-WARN] site.json api[]={ac['count']}/{ac['hard_limit']} 个"
            f"（使用率 {ac['usage_pct']}%，余量 {ac['headroom']} 个，达预警线 {ac['warn_limit']}）"
        )
    fs = budgets["first_screen_shell"]
    if fs["warn_exceeded"] and not fs["hard_exceeded"]:
        warnings.append(
            f"[BUDGET-WARN] 首屏静态外壳={fs['total_wire_kb']}KB/{fs['hard_limit_kb']}KB"
            f"（使用率 {fs['usage_pct']}%，仅余 {fs['headroom_kb']}KB，超预警线 {fs['warn_limit_kb']}KB）"
        )
    return {
        "ok": len(findings) == 0,
        "rules": list(sorted(rules)) if rules else list(ALL_V5_RULES),
        "blocking_count": len(findings),
        "blocking": findings,
        "warnings": warnings,
        "budgets": budgets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="目标 #999 启蒙岛语音交互桥、默认四态与预算预警五期静态守卫（V18~V22）")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    parser.add_argument("--rule", action="append", choices=ALL_V5_RULES, help="仅运行指定规则（可重复）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 体检报告")
    args = parser.parse_args(argv)

    selected = set(args.rule) if args.rule else None
    report = evaluate_v5(args.root, rules=selected)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        b = report["budgets"]
        print(
            f"[voice-wakeup-guardrails-v5] ok={report['ok']} blocking={report['blocking_count']} "
            f"prompt={b['system_prompt']['length']}/{b['system_prompt']['hard_limit']} "
            f"hint={b['state_summary_hint']['length']}/{b['state_summary_hint']['hard_limit']} "
            f"api={b['api_count']['count']}/{b['api_count']['hard_limit']} "
            f"shell_wire={b['first_screen_shell']['total_wire_kb']}KB/{b['first_screen_shell']['hard_limit_kb']:.0f}KB"
        )
        for w in report["warnings"]:
            print(f"  {w}")
        for f in report["blocking"]:
            print(f"  [BLOCK] {f['id']} ({f['file']}): {f['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
