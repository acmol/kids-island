#!/usr/bin/env python3
"""小小AI启蒙岛托管站点发布与代理通道防复发静态/契约门禁（目标 #1088 · SH1~SH5）。

触发背景：
- 平台 `repeated_fault_alerts` 告警（项目：小小AI启蒙岛，域：`site_hosting` 托管站点发布 / 代理与权限，
  近 14 天累计 2 次故障：`#1024`、`#1086`，并关联 `#1067` 双仓定界确认的站点侧代理通道缺陷）。

核心守卫（SH1~SH5）：
  SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD
      — 校验 `site.json` `api[]`、`frontend/js/supai-sdk-bridge.js` `actions` 与
        `frontend/js/sdk-actions.js` 分发分支的动作路由一致性：
        (1) 严禁已摘除/纯前端高频动作（frontend_eval/stage_eval/get_stage_actions/read_aloud/
            stage.act/voice_answer/voice_interact）出现在 `site.json` `api[]`；
        (2) 棘轮追踪高频前台交互动作 `click_stage_action` 挂后端慢 SSE（`/api/agent/stage/interact`）债务；
        (3) 校验 `supai-sdk-bridge.js` 核心直连动作在 `sdk-actions.js` 均有对应分发分支；
        (4) 校验 `site.json` 权限 `site_agent:control`、`sandbox_policy == "allow-scripts-only"`、
            `agent`/`site_agent` prompt 一致性、无重复 API 名称及路径合法性。
  SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT
      — 校验 `frontend/js/voice-stage-bridge.js` 与 `frontend/js/stage-eval-action.js`：
        (1) 棘轮追踪 `stage_eval` 表达式自动 `return` 契约（禁止把原始 `ecode` 裸塞函数体致恒返 `null`）；
        (2) 零二次执行防重入回调锁 `edone` 与回调清理 `delete window[cbk]`；
        (3) 保留只读静态校验 `inspectReadonlyJsSnippet`、运行时 DOM 变异指纹 `dom_mutated`
            以及 `stage-eval-action.js` 对 `readonly_violation` 拦截与 `runtimeMutated` 补标。
  SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT
      — 校验沙箱 DOM 快照桥接兼容降级与安全/隐私边界：
        (1) `frontend/js/stage.js` 严格保持 `sandbox="allow-scripts"` 且严禁 `allow-same-origin`；
        (2) `frontend/js/voice-stage-bridge.js` 保留 `isParentPrivate` 家长私密层拦截；
        (3) 棘轮追踪宿主 `supai-sdk-bridge.js`（可选 `onDomSnapshot` 透传与异常降级）、
            `stage.js`（`snapshotSandboxDom` 与切关取消回调）及 `voice-stage-bridge.js`
            （`kids-island:dom_snapshot` 处理与 `stage.dom_snapshot_result` 回传）。
  SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT（严格零债务）
      — 防 `#1024` 复发：校验全仓非打包懒加载模块 0 静态回流导入已打包入口模块、
        `manifest.json` 含 `lazy_chunks`（`js/sdk-context.js` / `js/platform-tts.js`）且对应 `/dist/*`
        文件存在、不写入 `sw.js` `SHELL` 预缓存、`registerServiceWorker()` 含 `readyState === "complete"`、
        `tools/build_frontend.py` 保留 `find_lazy_backflow_to_bundled`。
  SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY（严格零债务）
      — 校验 `tools/verify_site_release.py` 具备 `verify_site_proxy_contract` 与 `--strict-proxy`、
        `.github/workflows/backend-tests.yml` 已接入本门禁、复盘/验收文档章节齐全、
        且新增 E2E `frontend_tests/test_goal1088_site_hosting_proxy_contract_e2e.py` 0 处未标注固定等待。

运行模式：
- 默认模式（棘轮基线不扩张）：对照 `tools/site_hosting_proxy_baseline.json`，允许存量债务减少或清零
  （输出 `RETIRED DEBT`），严禁任何新增违规或既有债务扩张；确保与并行 PR（#1086 PR #133 / #1083 PR #128）
  零冲突共存。
- `--strict-no-debt` 模式：忽略基线债表，要求 SH1~SH5 全部严格 0 债务。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = Path(__file__).resolve().parent / "site_hosting_proxy_baseline.json"

ALL_RULES: tuple[str, ...] = (
    "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
    "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
    "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
)

# 严禁出现在 site.json api[]（走后端 HTTP/SSE 队列）中的已废弃或纯前端直连动作
HARD_FORBIDDEN_BACKEND_APIS: tuple[str, ...] = (
    "frontend_eval",
    "get_frontend_eval",
    "stage_eval",
    "get_stage_actions",
    "read_aloud",
    "stage.act",
    "stage_act",
    "voice_answer",
    "voice_interact",
)

# 高频前台交互动作：应走直连前端 SDK action，不应再走慢速后端 SSE 队列
SLOW_SSE_INTERACT_API_PATHS: dict[str, str] = {
    "click_stage_action": "/api/agent/stage/interact",
}

# 必须在 supai-sdk-bridge.js 注册并在 sdk-actions.js 落地的核心前端直连动作
REQUIRED_DIRECT_SDK_ACTIONS: tuple[str, ...] = (
    "click_stage_action",
    "stage_eval",
    "get_stage_actions",
    "navigate_stage",
    "stage_command",
    "stage.act",
    "read_aloud",
)

REQUIRED_FILES: tuple[str, ...] = (
    "site.json",
    "frontend/app.js",
    "frontend/sw.js",
    "frontend/dist/manifest.json",
    "frontend/js/supai-sdk-bridge.js",
    "frontend/js/sdk-actions.js",
    "frontend/js/voice-stage-bridge.js",
    "frontend/js/stage-eval-action.js",
    "frontend/js/stage.js",
    "frontend/js/sdk-context.js",
    "tools/build_frontend.py",
    "tools/verify_site_release.py",
    "docs/postmortems/goal-1088-site-hosting-repeated-fault-reflection.md",
    "docs/acceptance/goal-1088-site-hosting-repeated-fault-guardrails.md",
    "backend/tests/test_goal1088_site_hosting_proxy_guardrails.py",
    "frontend_tests/test_goal1088_site_hosting_proxy_contract_e2e.py",
    ".github/workflows/backend-tests.yml",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)
_STATIC_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:[^;]+?\s+from\s+)?["'](\.[^"']+)["']""",
    re.M,
)


@dataclass
class Finding:
    rule: str
    debt_id: str
    path: str
    line: int
    message: str
    count: int = 1
    details: dict[str, Any] | None = None


def _line_no(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _strip_js_comments(src: str) -> str:
    no_block = _BLOCK_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), src)
    return _LINE_COMMENT_RE.sub(lambda m: m.group(1), no_block)


def _extract_braced_block(text: str, start_idx: int) -> str:
    brace_start = text.find("{", start_idx)
    if brace_start < 0:
        return ""
    depth = 0
    in_str: str | None = None
    escaped = False
    for idx in range(brace_start, len(text)):
        ch = text[idx]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[brace_start : idx + 1]
    return text[brace_start:]


def _extract_js_fn_body(text: str, start_idx: int) -> str:
    """跳过函数参数列表 `(...)`（含默认 `{}` 或解构 `{ a }`），提取真正的函数体 `{ ... }`。"""
    paren_start = text.find("(", start_idx)
    if paren_start < 0:
        return _extract_braced_block(text, start_idx)
    p_depth = 0
    in_str: str | None = None
    escaped = False
    pos = paren_start
    for idx in range(paren_start, len(text)):
        ch = text[idx]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "(":
            p_depth += 1
        elif ch == ")":
            p_depth -= 1
            if p_depth == 0:
                pos = idx + 1
                break
    return _extract_braced_block(text, pos)


def _extract_sdk_bridge_actions(bridge_src: str) -> dict[str, str]:
    """提取 frontend/js/supai-sdk-bridge.js 中 `const actions = { ... }` 的 key -> target 映射。"""
    m = re.search(r"\bconst\s+actions\s*=\s*\{", bridge_src)
    if not m:
        return {}
    block = _extract_braced_block(bridge_src, m.start())
    mapping: dict[str, str] = {}
    for item in re.finditer(
        r"""(?:["']([A-Za-z0-9_.-]+)["']|([A-Za-z0-9_]+))\s*:\s*\([^)]*\)\s*=>\s*this\._runAction\(\s*["']([A-Za-z0-9_.-]+)["']""",
        block,
    ):
        key = item.group(1) or item.group(2) or ""
        target = item.group(3) or ""
        if key and target:
            mapping[key] = target
    return mapping


def _extract_sdk_action_handlers(actions_src: str) -> set[str]:
    """提取 frontend/js/sdk-actions.js 中 `runSupaiSdkAction` 处理的 action 名称集合。"""
    m = re.search(r"export\s+async\s+function\s+runSupaiSdkAction\b", actions_src)
    if not m:
        return set()
    body = actions_src[m.start() :]
    names: set[str] = set()
    for hit in re.finditer(r"""\bname\s*===\s*["']([A-Za-z0-9_.-]+)["']""", body):
        names.add(hit.group(1))
    return names


def check_sh1_action_route_and_slow_sse(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    site_path = repo_root / "site.json"
    bridge_path = repo_root / "frontend" / "js" / "supai-sdk-bridge.js"
    actions_path = repo_root / "frontend" / "js" / "sdk-actions.js"

    if not site_path.exists():
        return [Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", "SH1:missing_site_json", "site.json", 1, "缺失 site.json")]

    try:
        site = json.loads(site_path.read_text("utf-8"))
    except Exception as exc:
        return [Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", "SH1:invalid_site_json", "site.json", 1, f"site.json 解析失败: {exc}")]

    apis = site.get("api") or []
    seen_names: set[str] = set()
    api_map: dict[str, dict[str, Any]] = {}
    for idx, entry in enumerate(apis):
        if not isinstance(entry, dict):
            findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", f"SH1:api_entry_invalid:{idx}", "site.json", 1, f"api[{idx}] 不是对象"))
            continue
        name = str(entry.get("name") or "").strip()
        path = str(entry.get("path") or "").strip()
        method = str(entry.get("method") or "").strip().upper()
        if not name:
            findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", f"SH1:api_missing_name:{idx}", "site.json", 1, f"api[{idx}] 缺少 name"))
            continue
        if name in seen_names:
            findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", f"SH1:duplicate_api_name:{name}", "site.json", 1, f"site.json api[] 出现重复接口名: {name}"))
        seen_names.add(name)
        api_map[name] = entry
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", f"SH1:invalid_api_method:{name}", "site.json", 1, f"site.json api `{name}` 非法 HTTP method={method!r}"))
        if not path.startswith("/api/") or "{" in path or "}" in path:
            findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", f"SH1:invalid_api_path:{name}", "site.json", 1, f"site.json api `{name}` 路径非法: {path!r}"))

    if len(apis) > 17:
        findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", "SH1:api_budget_exceeded", "site.json", 1, f"site.json api[] 数量超健康上限 ({len(apis)} > 17)"))

    # 1) 硬禁后端慢队列/纯前端直连动作出现在 site.json api[]
    for forbidden in HARD_FORBIDDEN_BACKEND_APIS:
        if forbidden in api_map:
            findings.append(
                Finding(
                    "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                    f"SH1:forbidden_frontend_api_in_site_json:{forbidden}",
                    "site.json",
                    1,
                    f"纯前端/已摘除动作 `{forbidden}` 严禁注册在 site.json api[] 走后端队列（实际 path={api_map[forbidden].get('path')!r}）",
                )
            )

    # 2) 高频前台交互动作误配后端慢 SSE 队列（当前 master 上 click_stage_action 纳入棘轮待 #1086 清零）
    for act_name, slow_path in SLOW_SSE_INTERACT_API_PATHS.items():
        entry = api_map.get(act_name)
        if entry and str(entry.get("path") or "").strip() == slow_path:
            findings.append(
                Finding(
                    "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                    f"SH1:site_json_slow_sse_api:{act_name}",
                    "site.json",
                    1,
                    f"高频前台交互动作 `{act_name}` 仍经 site.json 路由至后端慢 SSE 队列 `{slow_path}`（应改直连已注册前端 SDK action 避免 1500–3000ms 超时）",
                )
            )

    # 3) 权限、沙箱策略与 prompt 一致性
    perms = set(site.get("permissions") or [])
    if "site_agent:control" not in perms:
        findings.append(Finding("SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD", "SH1:missing_site_agent_control_perm", "site.json", 1, "site.json permissions 缺失 site_agent:control"))
    site_agent = site.get("site_agent") if isinstance(site.get("site_agent"), dict) else {}
    if site_agent.get("sandbox_policy") != "allow-scripts-only":
        findings.append(
            Finding(
                "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                "SH1:invalid_sandbox_policy",
                "site.json",
                1,
                f"site.json site_agent.sandbox_policy 必须为 'allow-scripts-only'，实际={site_agent.get('sandbox_policy')!r}",
            )
        )
    agent = site.get("agent") if isinstance(site.get("agent"), dict) else {}
    p1 = str(agent.get("system_prompt") or "").strip()
    p2 = str(site_agent.get("system_prompt") or "").strip()
    if not p1 or p1 != p2:
        findings.append(
            Finding(
                "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                "SH1:agent_site_agent_prompt_drift",
                "site.json",
                1,
                "site.json 中 agent.system_prompt 与 site_agent.system_prompt 缺失或发生内容漂移",
            )
        )
    if "stage_eval" not in p1 or "publish_site" not in p1:
        findings.append(
            Finding(
                "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                "SH1:prompt_missing_proxy_rules",
                "site.json",
                1,
                "site.json system_prompt 缺失 stage_eval 直连指引或防误发布红线",
            )
        )

    # 4) 前端桥接注册表 <-> sdk-actions.js 分发分支闭环
    if bridge_path.exists() and actions_path.exists():
        bridge_src = bridge_path.read_text("utf-8")
        actions_src = actions_path.read_text("utf-8")
        bridge_actions = _extract_sdk_bridge_actions(bridge_src)
        handled_actions = _extract_sdk_action_handlers(actions_src)

        for req in REQUIRED_DIRECT_SDK_ACTIONS:
            if req not in bridge_actions:
                findings.append(
                    Finding(
                        "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                        f"SH1:bridge_missing_action:{req}",
                        "frontend/js/supai-sdk-bridge.js",
                        1,
                        f"supai-sdk-bridge.js actions 缺失核心直连动作 `{req}`",
                    )
                )
            else:
                target = bridge_actions[req]
                if target not in handled_actions:
                    findings.append(
                        Finding(
                            "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                            f"SH1:sdk_actions_missing_handler:{req}->{target}",
                            "frontend/js/sdk-actions.js",
                            1,
                            f"supai-sdk-bridge.js 注册 `{req}` -> `{target}`，但 sdk-actions.js 无对应处理分支",
                        )
                    )

        for act_key, target in sorted(bridge_actions.items()):
            if target not in handled_actions:
                findings.append(
                    Finding(
                        "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                        f"SH1:dangling_bridge_action:{act_key}->{target}",
                        "frontend/js/sdk-actions.js",
                        1,
                        f"悬空 SDK 动作映射 `{act_key}` -> `{target}` 在 sdk-actions.js 未实现",
                    )
                )
    else:
        findings.append(
            Finding(
                "SH1_ACTION_ROUTE_AND_SLOW_SSE_GUARD",
                "SH1:missing_bridge_or_sdk_actions",
                "frontend/js/supai-sdk-bridge.js",
                1,
                "缺失 supai-sdk-bridge.js 或 sdk-actions.js",
            )
        )

    return findings


def check_sh2_stage_eval_return_and_safety(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    vsb_path = repo_root / "frontend" / "js" / "voice-stage-bridge.js"
    sea_path = repo_root / "frontend" / "js" / "stage-eval-action.js"

    if not vsb_path.exists():
        return [Finding("SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT", "SH2:missing_voice_stage_bridge", "frontend/js/voice-stage-bridge.js", 1, "缺失 voice-stage-bridge.js")]

    vsb_src = vsb_path.read_text("utf-8")
    eval_m = re.search(r"""if\s*\(\s*d\.type\s*===\s*["']kids-island:eval["']\s*\)\s*\{""", vsb_src)
    if not eval_m:
        findings.append(
            Finding(
                "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                "SH2:missing_kids_island_eval_handler",
                "frontend/js/voice-stage-bridge.js",
                1,
                "voice-stage-bridge.js 缺失 kids-island:eval 沙箱处理分支",
            )
        )
    else:
        eval_block = _extract_braced_block(vsb_src, eval_m.start())
        eval_line = _line_no(vsb_src, eval_m.start())
        # 1) 自动 return 契约检查：如果仍然把原始 `ecode` 直接裸插入 `(function(...){",ecode,"})` 且无自动 return 转换函数，则命中缺陷
        has_auto_return_helper = bool(
            re.search(r"\b(?:buildStageEvalBody|wrapStageEvalExpression|autoReturnStageEval)\b", vsb_src)
            or re.search(r"return\s*\(\s*[\"']?\s*\+\s*ecode", eval_block)
            or re.search(r"__evalBody|__kiEvalBody|__compiled", eval_block)
        )
        raw_bare_ecode = bool(
            re.search(r"\(function\s*\(\s*Kit\s*,\s*StageBridge\s*,\s*document\s*,\s*window\s*\)\s*\{\s*[\"']\s*,\s*ecode\s*,", eval_block)
        )
        if raw_bare_ecode or not has_auto_return_helper:
            findings.append(
                Finding(
                    "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                    "SH2:stage_eval_missing_auto_return",
                    "frontend/js/voice-stage-bridge.js",
                    eval_line,
                    "kids-island:eval 将裸代码直接包进函数体且缺少裸表达式/尾表达式自动 return（导致 stage_eval 恒返回 result=null）",
                )
            )
        # 2) 防重入与回调清理
        if "edone" not in eval_block or "delete window[" not in eval_block:
            findings.append(
                Finding(
                    "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                    "SH2:stage_eval_missing_single_exec_guard",
                    "frontend/js/voice-stage-bridge.js",
                    eval_line,
                    "kids-island:eval 缺失单次回调防重入锁(edone)或 window 回调清理(delete window[...])",
                )
            )
        # 3) 运行时 DOM 变异指纹检测
        if "dom_mutated" not in eval_block or "fp0" not in eval_block:
            findings.append(
                Finding(
                    "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                    "SH2:stage_eval_missing_dom_mutated_fingerprint",
                    "frontend/js/voice-stage-bridge.js",
                    eval_line,
                    "kids-island:eval 缺失 readonly 模式下 DOM 变异指纹(fp0 / dom_mutated)回传守卫",
                )
            )

    # 4) 只读静态校验导出
    if "export function inspectReadonlyJsSnippet(" not in vsb_src or "export function isReadonlyJsSnippet(" not in vsb_src:
        findings.append(
            Finding(
                "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                "SH2:missing_readonly_inspector",
                "frontend/js/voice-stage-bridge.js",
                1,
                "voice-stage-bridge.js 缺失 inspectReadonlyJsSnippet / isReadonlyJsSnippet 只读安全校验导出",
            )
        )

    # 5) stage-eval-action.js 安全边界
    if not sea_path.exists():
        findings.append(
            Finding(
                "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                "SH2:missing_stage_eval_action",
                "frontend/js/stage-eval-action.js",
                1,
                "缺失 frontend/js/stage-eval-action.js",
            )
        )
    else:
        sea_src = sea_path.read_text("utf-8")
        if "readonly_violation" not in sea_src or "inspectReadonlyJsSnippet" not in sea_src:
            findings.append(
                Finding(
                    "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                    "SH2:stage_eval_action_missing_readonly_block",
                    "frontend/js/stage-eval-action.js",
                    1,
                    "stage-eval-action.js 缺失只读违例(readonly_violation)硬拦截",
                )
            )
        if "dom_mutated" not in sea_src or "taintedByAi = true" not in sea_src:
            findings.append(
                Finding(
                    "SH2_STAGE_EVAL_RETURN_AND_SAFETY_CONTRACT",
                    "SH2:stage_eval_action_missing_runtime_taint",
                    "frontend/js/stage-eval-action.js",
                    1,
                    "stage-eval-action.js 缺失运行时 dom_mutated 补标 taintedByAi=true 防线",
                )
            )

    return findings


def check_sh3_dom_snapshot_and_privacy(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    bridge_path = repo_root / "frontend" / "js" / "supai-sdk-bridge.js"
    stage_path = repo_root / "frontend" / "js" / "stage.js"
    vsb_path = repo_root / "frontend" / "js" / "voice-stage-bridge.js"

    # 1) stage.js 沙箱隔离红线 + snapshotSandboxDom
    if not stage_path.exists():
        findings.append(Finding("SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT", "SH3:missing_stage_js", "frontend/js/stage.js", 1, "缺失 frontend/js/stage.js"))
    else:
        stage_src = stage_path.read_text("utf-8")
        cleaned_stage = _strip_js_comments(stage_src)
        if 'setAttribute("sandbox", "allow-scripts")' not in cleaned_stage and "setAttribute('sandbox', 'allow-scripts')" not in cleaned_stage:
            findings.append(
                Finding(
                    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                    "SH3:stage_missing_strict_sandbox",
                    "frontend/js/stage.js",
                    1,
                    'frontend/js/stage.js 缺失 iframe.setAttribute("sandbox", "allow-scripts") 严格沙箱隔离',
                )
            )
        if "allow-same-origin" in cleaned_stage:
            findings.append(
                Finding(
                    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                    "SH3:stage_sandbox_forbidden_allow_same_origin",
                    "frontend/js/stage.js",
                    _line_no(stage_src, stage_src.find("allow-same-origin")),
                    "frontend/js/stage.js 严禁为沙箱 iframe 放宽 allow-same-origin（必须经受控 postMessage / onDomSnapshot 穿透）",
                )
            )
        if "snapshotSandboxDom" not in cleaned_stage or "kids-island:dom_snapshot" not in cleaned_stage:
            findings.append(
                Finding(
                    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                    "SH3:stage_missing_snapshot_sandbox_dom",
                    "frontend/js/stage.js",
                    1,
                    "frontend/js/stage.js 缺失 snapshotSandboxDom / kids-island:dom_snapshot 受控沙箱快照协议",
                )
            )

    # 2) supai-sdk-bridge.js onDomSnapshot 兼容降级透传
    if not bridge_path.exists():
        findings.append(Finding("SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT", "SH3:missing_sdk_bridge", "frontend/js/supai-sdk-bridge.js", 1, "缺失 supai-sdk-bridge.js"))
    else:
        bridge_src = bridge_path.read_text("utf-8")
        cleaned_bridge = _strip_js_comments(bridge_src)
        has_on_dom = "onDomSnapshot" in cleaned_bridge
        if not has_on_dom:
            findings.append(
                Finding(
                    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                    "SH3:sdk_bridge_missing_on_dom_snapshot",
                    "frontend/js/supai-sdk-bridge.js",
                    1,
                    "frontend/js/supai-sdk-bridge.js 缺失 onDomSnapshot 可选异步钩子透传（兼容新旧 site-sdk.js）",
                )
            )
        else:
            # 一旦接入 onDomSnapshot，必须验证存在异常捕获降级（避免破坏旧版/异常场景）
            cap_m = re.search(r"async\s+captureDomSnapshot\b", cleaned_bridge)
            if cap_m:
                cap_block = _extract_js_fn_body(cleaned_bridge, cap_m.start())
                if "try" not in cap_block or "catch" not in cap_block:
                    findings.append(
                        Finding(
                            "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                            "SH3:sdk_bridge_on_dom_snapshot_no_try_catch",
                            "frontend/js/supai-sdk-bridge.js",
                            _line_no(bridge_src, cap_m.start()),
                            "captureDomSnapshot 缺失 try/catch 降级保护",
                        )
                    )

    # 3) voice-stage-bridge.js 家长私密层拦截 + kids-island:dom_snapshot 沙箱监听
    if not vsb_path.exists():
        findings.append(Finding("SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT", "SH3:missing_vsb_for_sh3", "frontend/js/voice-stage-bridge.js", 1, "缺失 voice-stage-bridge.js"))
    else:
        vsb_src = vsb_path.read_text("utf-8")
        cleaned_vsb = _strip_js_comments(vsb_src)
        if "function isParentPrivate(" not in cleaned_vsb or "parent-lock-layer" not in cleaned_vsb:
            findings.append(
                Finding(
                    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                    "SH3:missing_parent_private_guard",
                    "frontend/js/voice-stage-bridge.js",
                    1,
                    "voice-stage-bridge.js 缺失 isParentPrivate 家长私密层拦截守卫",
                )
            )
        if "kids-island:dom_snapshot" not in cleaned_vsb or "stage.dom_snapshot_result" not in cleaned_vsb:
            findings.append(
                Finding(
                    "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                    "SH3:sandbox_missing_dom_snapshot_handler",
                    "frontend/js/voice-stage-bridge.js",
                    1,
                    "voice-stage-bridge.js 沙箱引导脚本缺失 kids-island:dom_snapshot 监听与 stage.dom_snapshot_result 回传",
                )
            )
        else:
            # 一旦接入 collectStageDomSnapshot，必须首行拦截家长私密层
            col_m = re.search(r"export\s+async\s+function\s+collectStageDomSnapshot\b", cleaned_vsb)
            if col_m:
                col_block = _extract_js_fn_body(cleaned_vsb, col_m.start())
                if "isParentPrivate" not in col_block:
                    findings.append(
                        Finding(
                            "SH3_DOM_SNAPSHOT_HOOK_AND_PRIVACY_COMPAT",
                            "SH3:dom_snapshot_missing_parent_private_block",
                            "frontend/js/voice-stage-bridge.js",
                            _line_no(vsb_src, col_m.start()),
                            "collectStageDomSnapshot 缺失 isParentPrivate 家长私密层拦截",
                        )
                    )

    return findings


def check_sh4_lazy_backflow_and_dist_cache(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    fe_root = repo_root / "frontend"
    manifest_path = fe_root / "dist" / "manifest.json"
    sw_path = fe_root / "sw.js"
    app_path = fe_root / "app.js"
    build_fe_path = repo_root / "tools" / "build_frontend.py"

    if not manifest_path.exists():
        return [Finding("SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT", "SH4:missing_dist_manifest", "frontend/dist/manifest.json", 1, "缺失 frontend/dist/manifest.json")]

    try:
        manifest = json.loads(manifest_path.read_text("utf-8"))
    except Exception as exc:
        return [Finding("SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT", "SH4:invalid_dist_manifest", "frontend/dist/manifest.json", 1, f"manifest.json 解析失败: {exc}")]

    bundled = set(manifest.get("bundled_modules") or [])
    if not bundled:
        findings.append(Finding("SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT", "SH4:empty_bundled_modules", "frontend/dist/manifest.json", 1, "manifest.json bundled_modules 为空"))

    # 1) 全仓非打包懒加载模块 0 静态回流导入已打包模块（防 #1024 复发）
    js_dir = fe_root / "js"
    if js_dir.is_dir():
        for fp in sorted(js_dir.glob("*.js")):
            rel = f"js/{fp.name}"
            if rel in bundled:
                continue
            cleaned = _strip_js_comments(fp.read_text("utf-8"))
            for m in _STATIC_IMPORT_RE.finditer(cleaned):
                spec = m.group(1)
                target = (fp.parent / spec).resolve()
                try:
                    target_rel = target.relative_to(fe_root.resolve()).as_posix()
                except ValueError:
                    continue
                if target_rel in bundled:
                    findings.append(
                        Finding(
                            "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
                            f"SH4:lazy_static_backflow:{rel}->{target_rel}",
                            f"frontend/{rel}",
                            _line_no(cleaned, m.start()),
                            f"非打包懒加载模块 `{rel}` 静态回流导入已打包入口模块 `{target_rel}`（将导致重复下载与双实例化，复发 #1024）",
                        )
                    )

    # 2) 高频按需模块哈希长缓存与非 SW 预缓存契约
    lazy_chunks = manifest.get("lazy_chunks")
    if not isinstance(lazy_chunks, dict):
        findings.append(Finding("SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT", "SH4:missing_lazy_chunks", "frontend/dist/manifest.json", 1, "manifest.json 缺失 lazy_chunks 映射"))
    else:
        sw_src = sw_path.read_text("utf-8") if sw_path.exists() else ""
        shell_m = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\];", sw_src, re.S)
        shell_block = shell_m.group(1) if shell_m else ""
        for req_lazy in ("js/sdk-context.js", "js/platform-tts.js"):
            dist_url = lazy_chunks.get(req_lazy)
            if not isinstance(dist_url, str) or not re.match(r"^/dist/[a-zA-Z0-9_-]+\.[0-9a-f]{10}\.js$", dist_url):
                findings.append(
                    Finding(
                        "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
                        f"SH4:invalid_lazy_chunk_url:{req_lazy}",
                        "frontend/dist/manifest.json",
                        1,
                        f"高频按需模块 `{req_lazy}` 缺失合规 10 位哈希 /dist/* 长缓存产物 URL: {dist_url!r}",
                    )
                )
                continue
            if not (fe_root / dist_url.lstrip("/")).exists():
                findings.append(
                    Finding(
                        "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
                        f"SH4:missing_lazy_chunk_file:{req_lazy}",
                        f"frontend{dist_url}",
                        1,
                        f"按需长缓存产物文件缺失: frontend{dist_url}",
                    )
                )
            if dist_url in shell_block:
                findings.append(
                    Finding(
                        "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
                        f"SH4:lazy_chunk_in_sw_shell:{req_lazy}",
                        "frontend/sw.js",
                        1,
                        f"按需懒加载产物 `{dist_url}` 不得写入 sw.js SHELL 预缓存",
                    )
                )

    # 3) registerServiceWorker readyState === "complete" 防漏注册保护
    if app_path.exists():
        app_src = app_path.read_text("utf-8")
        sw_fn = re.search(r"function\s+registerServiceWorker\s*\(\s*\)\s*\{(.*?)\n\}", app_src, re.S)
        if not sw_fn or 'document.readyState === "complete"' not in sw_fn.group(1):
            findings.append(
                Finding(
                    "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
                    "SH4:sw_missing_ready_state_complete_guard",
                    "frontend/app.js",
                    1,
                    'frontend/app.js registerServiceWorker() 缺失 document.readyState === "complete" 防漏注册分支',
                )
            )

    # 4) build_frontend.py 保留 find_lazy_backflow_to_bundled
    if not build_fe_path.exists() or "def find_lazy_backflow_to_bundled(" not in build_fe_path.read_text("utf-8"):
        findings.append(
            Finding(
                "SH4_LAZY_BACKFLOW_AND_DIST_CACHE_CONTRACT",
                "SH4:build_frontend_missing_backflow_guard",
                "tools/build_frontend.py",
                1,
                "tools/build_frontend.py 缺失 find_lazy_backflow_to_bundled 防回流守卫函数",
            )
        )

    return findings


def check_sh5_self_integrity_and_release_guard(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []

    # 1) 必检文件齐全
    for rel in REQUIRED_FILES:
        if not (repo_root / rel).exists():
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    f"SH5:missing_required_file:{rel}",
                    rel,
                    1,
                    f"缺失 #1088 必检文件: {rel}",
                )
            )

    # 2) verify_site_release.py 必须具备代理通道契约校验与 --strict-proxy
    vsr_path = repo_root / "tools" / "verify_site_release.py"
    if vsr_path.exists():
        vsr_src = vsr_path.read_text("utf-8")
        if "def verify_site_proxy_contract(" not in vsr_src:
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    "SH5:verify_site_release_missing_proxy_contract",
                    "tools/verify_site_release.py",
                    1,
                    "tools/verify_site_release.py 缺失 verify_site_proxy_contract() 发布前代理通道检项",
                )
            )
        if "--strict-proxy" not in vsr_src:
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    "SH5:verify_site_release_missing_strict_proxy_flag",
                    "tools/verify_site_release.py",
                    1,
                    "tools/verify_site_release.py 缺失 --strict-proxy 严格门禁参数",
                )
            )

    # 3) CI 标准工作流接线（必须开启 --strict-no-debt 与 --strict-proxy，严禁退回仅告警/豁免模式）
    wf_path = repo_root / ".github" / "workflows" / "backend-tests.yml"
    if wf_path.exists():
        wf_src = wf_path.read_text("utf-8")
        if "tools/check_site_hosting_proxy_guardrails.py" not in wf_src:
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    "SH5:ci_workflow_missing_sh_guardrail",
                    ".github/workflows/backend-tests.yml",
                    1,
                    ".github/workflows/backend-tests.yml 尚未接入 tools/check_site_hosting_proxy_guardrails.py",
                )
            )
        elif not re.search(r"tools/check_site_hosting_proxy_guardrails\.py[^\n]*--strict-no-debt", wf_src):
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    "SH5:ci_workflow_missing_strict_no_debt",
                    ".github/workflows/backend-tests.yml",
                    1,
                    ".github/workflows/backend-tests.yml 调用 check_site_hosting_proxy_guardrails.py 必须携带 --strict-no-debt（严禁退回宽松豁免模式）",
                )
            )
        if not re.search(r"tools/verify_site_release\.py[^\n]*--strict-proxy", wf_src):
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    "SH5:ci_workflow_missing_strict_proxy",
                    ".github/workflows/backend-tests.yml",
                    1,
                    ".github/workflows/backend-tests.yml 调用 verify_site_release.py 必须携带 --strict-proxy（防止慢 SSE 仅告警不阻断）",
                )
            )

    # 3b) 基线配额必须永久保持严格零债务（debts == {}）
    base_path = repo_root / "tools" / "site_hosting_proxy_baseline.json"
    if base_path.exists():
        try:
            base_doc = json.loads(base_path.read_text("utf-8"))
            base_debts = base_doc.get("debts") if isinstance(base_doc, dict) else None
            if not isinstance(base_debts, dict) or any(int(v) > 0 for v in base_debts.values()):
                findings.append(
                    Finding(
                        "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                        "SH5:baseline_not_empty",
                        "tools/site_hosting_proxy_baseline.json",
                        1,
                        f"site_hosting_proxy_baseline.json 必须保持零债务 debts={{}}，严禁保留或新增豁免配额（实际={base_debts!r}）",
                    )
                )
        except Exception as exc:
            findings.append(
                Finding(
                    "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                    "SH5:baseline_invalid_json",
                    "tools/site_hosting_proxy_baseline.json",
                    1,
                    f"site_hosting_proxy_baseline.json 解析失败: {exc}",
                )
            )

    # 4) 复盘文档必含章节（引入 commit / 时间线 / 盲区 / 复发排查）
    pm_path = repo_root / "docs" / "postmortems" / "goal-1088-site-hosting-repeated-fault-reflection.md"
    if pm_path.exists():
        pm_src = pm_path.read_text("utf-8")
        for kw, tag in (
            ("引入", "intro_commit"),
            ("时间线", "timeline"),
            ("盲区", "blindspot"),
            ("复发排查", "triage_cmds"),
            ("SH1", "sh1_ref"),
            ("SH5", "sh5_ref"),
        ):
            if kw not in pm_src:
                findings.append(
                    Finding(
                        "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                        f"SH5:postmortem_missing_section:{tag}",
                        "docs/postmortems/goal-1088-site-hosting-repeated-fault-reflection.md",
                        1,
                        f"复盘文档缺少关键内容 `{kw}`",
                    )
                )

    # 5) 新增 E2E 零未标注固定等待（对齐 V25 / V35）
    e2e_path = repo_root / "frontend_tests" / "test_goal1088_site_hosting_proxy_contract_e2e.py"
    if e2e_path.exists():
        for idx, line in enumerate(e2e_path.read_text("utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if ("wait_for_timeout(" in line or "time.sleep(" in line) and "wait-guard:allow" not in line:
                findings.append(
                    Finding(
                        "SH5_RELEASE_VERIFY_PROXY_SELF_INTEGRITY",
                        f"SH5:e2e_fixed_wait:{idx}",
                        "frontend_tests/test_goal1088_site_hosting_proxy_contract_e2e.py",
                        idx,
                        f"新增 E2E 存在未标注原因的固定等待（第 {idx} 行）",
                    )
                )

    return findings


def collect_findings(repo_root: Path = REPO_ROOT) -> list[Finding]:
    root = Path(repo_root).resolve()
    findings: list[Finding] = []
    findings.extend(check_sh1_action_route_and_slow_sse(root))
    findings.extend(check_sh2_stage_eval_return_and_safety(root))
    findings.extend(check_sh3_dom_snapshot_and_privacy(root))
    findings.extend(check_sh4_lazy_backflow_and_dist_cache(root))
    findings.extend(check_sh5_self_integrity_and_release_guard(root))
    return findings


def load_baseline(baseline_path: Path = DEFAULT_BASELINE) -> dict[str, int]:
    p = Path(baseline_path)
    if not p.exists():
        return {}
    doc = json.loads(p.read_text("utf-8"))
    debts = doc.get("debts") if isinstance(doc, dict) else {}
    return {str(k): int(v) for k, v in (debts or {}).items()}


def evaluate_guardrails(
    repo_root: Path = REPO_ROOT,
    *,
    baseline_path: Path = DEFAULT_BASELINE,
    strict_no_debt: bool = False,
) -> dict[str, Any]:
    findings = collect_findings(repo_root)
    baseline = {} if strict_no_debt else load_baseline(baseline_path)

    counts_by_debt: dict[str, int] = {}
    for f in findings:
        counts_by_debt[f.debt_id] = counts_by_debt.get(f.debt_id, 0) + f.count

    blocking: list[Finding] = []
    tracked_debt: list[Finding] = []
    for f in findings:
        allowed = baseline.get(f.debt_id, 0)
        cur = counts_by_debt[f.debt_id]
        if allowed > 0 and cur <= allowed:
            tracked_debt.append(f)
        else:
            blocking.append(f)

    retired_debt = sorted(k for k, v in baseline.items() if v > 0 and k not in counts_by_debt)

    per_rule: dict[str, dict[str, int]] = {}
    for r in ALL_RULES:
        per_rule[r] = {
            "blocking": sum(1 for x in blocking if x.rule == r),
            "tracked_debt": sum(1 for x in tracked_debt if x.rule == r),
        }

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT_NO_DEBT" if strict_no_debt else "RATCHET",
        "blocking_count": len(blocking),
        "tracked_debt_count": len(tracked_debt),
        "retired_debt": retired_debt,
        "per_rule": per_rule,
        "blocking": [asdict(x) for x in blocking],
        "tracked_debt": [asdict(x) for x in tracked_debt],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Site hosting & proxy channel anti-regression guardrails (#1088 SH1~SH5)")
    p.add_argument("--repo-root", default=str(REPO_ROOT), help="Repository root path")
    p.add_argument("--baseline", default=str(DEFAULT_BASELINE), help="Ratchet baseline JSON path")
    p.add_argument("--strict-no-debt", action="store_true", help="Ignore ratchet baseline and require zero debt")
    p.add_argument("--json", dest="as_json", action="store_true", help="Print JSON report")
    p.add_argument("--update-baseline", action="store_true", help="Write current debt counts to baseline JSON")
    args = p.parse_args(argv)

    root = Path(args.repo_root).resolve()
    baseline_path = Path(args.baseline).resolve()

    if args.update_baseline:
        findings = collect_findings(root)
        debts: dict[str, int] = {}
        for f in findings:
            debts[f.debt_id] = debts.get(f.debt_id, 0) + f.count
        payload = {
            "schema": "site-hosting-proxy-guardrails/v1",
            "goal": 1088,
            "note": "仅登记当前 master 等待 #1086(PR #133) 合入清零的存量代理通道债务；严禁新增或扩张。",
            "debts": dict(sorted(debts.items())),
        }
        baseline_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
        print(f"updated baseline {baseline_path} ({len(debts)} debts)")
        return 0

    rep = evaluate_guardrails(root, baseline_path=baseline_path, strict_no_debt=args.strict_no_debt)
    if args.as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if rep["ok"] else "FAIL"
        print(
            f"[site-hosting-proxy-guardrails] {status} | mode={rep['mode']} | "
            f"blocking={rep['blocking_count']} | tracked_debt={rep['tracked_debt_count']} | "
            f"retired_debt={len(rep['retired_debt'])}"
        )
        for rule in ALL_RULES:
            info = rep["per_rule"][rule]
            print(f"  - {rule}: blocking={info['blocking']}, tracked_debt={info['tracked_debt']}")
        if rep["blocking"]:
            print("BLOCKING FINDINGS:")
            for item in rep["blocking"]:
                print(f"  * [{item['debt_id']}] {item['path']}:{item['line']} — {item['message']}")
        if rep["tracked_debt"]:
            print("TRACKED RATCHET DEBT (待 #1086 合入自动清零):")
            for item in rep["tracked_debt"]:
                print(f"  ~ [{item['debt_id']}] {item['path']}:{item['line']} — {item['message']}")
        if rep["retired_debt"]:
            print("RETIRED DEBT (可从基线清理并切换 --strict-no-debt):")
            for d in rep["retired_debt"]:
                print(f"  ✓ {d}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
