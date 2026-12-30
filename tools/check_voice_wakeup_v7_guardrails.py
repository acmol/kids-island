#!/usr/bin/env python3
"""小小AI启蒙岛语音导航、状态入口暴露与结算字幕一致性防复发守卫七期（目标 #1046 · V27~V30 棘轮基线）。

承接一期 #878 至六期 #1018（V1~V26），复盘六期之后在真机与午间巡检中新暴露的两类结构性盲区：
1. `#1043`（首页 `stage=companion` 语音说「帮我打开编程游戏」卡 30 秒且 `site_agent_get_state` 未暴露可点入口）：
   - `site.json` 中 `navigate_stage` 的 8 个入参全部裸空无 `description`，Agent 不敢直调 `navigate_stage(query=...)`；
   - `supai-sdk-bridge.js` 把 <=200 字符被动 Push 裁剪器 `getCompactSnapshot()` 直接绑给 `site_agent_get_state`，导致首页退化为裸 `{"stage":"companion"}` 且 `interactive_actions` 缺失；
   - `backend/app/main.py` `_find_lesson_for_agent_navigate` 的 `query_template_aliases` 缺少「数学」「语文」等核心口语学科词，导致 `query="数学游戏"` / `"语文"` 404 或错路由。
2. `#1040 问题 1`（JS 注入未保分 / 示范局 `stars_awarded == 0` 通关时，底部波波字幕误报「拿到 N 颗星星」）：
   - `backend/app/director.py`（`handle_signal("lesson.completed")`）与 `backend/app/ai.py`（`MockProvider.on_signal("lesson.completed")`）只读理论 `stars`，忽略 `stars_awarded`、`tainted_by_ai`、`play_mode`。

4 条自动化规则（`V27~V30`）：
- `V27_VOICE_NAV_STAGE_REACHABILITY_AND_SCHEMA`:
  校验 `site.json` `navigate_stage` 核心参数自描述完整、后端口语别名表覆盖核心学科矩阵、前端 SDK 导航动作注册完整。
- `V28_STATE_EXPOSES_EXECUTABLE_ENTRYPOINTS`:
  校验 `site_agent_get_state`（前端 `getState`）与 `get_stage_state`（`/api/agent/state` + `collectShellActions`）在全 `stage`（含 `companion` 首页）均暴露可执行导航入口，严禁退化为裸 `{"stage":"companion"}` 且零入口。
- `V29_SUBTITLE_SETTLEMENT_CONSISTENCY_STATIC`:
  AST 强检 `DirectorEngine.handle_signal` 与 `MockProvider.on_signal` 在 `lesson.completed` 分支必须读取并校验 `stars_awarded`、`tainted_by_ai`、`play_mode`，严禁仅按理论 `stars` 播报得星。
- `V30_V7_GUARDRAIL_SELF_INTEGRITY`（零债务）:
  强检必检文件存在性（禁止静默跳过）、CI 接线、配套后端单测与 Playwright E2E 覆盖。

运行模式：
- 默认模式（棘轮基线不扩张）：对照 `tools/voice_wakeup_v7_baseline.json`，允许存量债务减少或归零（自动标记 `RETIRED DEBT`），严禁任何新增违规或单条计数扩张；支持与并行业务修复 PR（#1040/#1043）零冲突共存。
- `--strict-no-debt` 模式：忽略基线债表，要求 V27~V30 全部严格 0 债务。
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = Path(__file__).resolve().parent / "voice_wakeup_v7_baseline.json"

ALL_RULES = (
    "V27_VOICE_NAV_STAGE_REACHABILITY_AND_SCHEMA",
    "V28_STATE_EXPOSES_EXECUTABLE_ENTRYPOINTS",
    "V29_SUBTITLE_SETTLEMENT_CONSISTENCY_STATIC",
    "V30_V7_GUARDRAIL_SELF_INTEGRITY",
)

REQUIRED_FILES: tuple[str, ...] = (
    "site.json",
    "backend/app/main.py",
    "backend/app/director.py",
    "backend/app/ai.py",
    "frontend/app.js",
    "frontend/js/supai-sdk-bridge.js",
    "frontend/js/sdk-context.js",
    "frontend/js/sdk-actions.js",
    "frontend/js/voice-stage-bridge.js",
    "backend/tests/test_goal1046_reflection_guardrails_v7_e4.py",
    "frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py",
    ".github/workflows/backend-tests.yml",
)

# navigate_stage 关键入参必须具备非空 description，避免 Agent 盲猜不敢调用
REQUIRED_NAV_SCHEMA_DESCRIBED_PARAMS: tuple[str, ...] = (
    "query",
    "template",
    "lesson_id",
    "kind",
)

# 核心学科口语导航词矩阵：用户在首页说“打开 XX 游戏”时，别名表必须覆盖每个主学科
CORE_SPOKEN_DOMAIN_ALIASES: dict[str, tuple[str, ...]] = {
    "coding": ("编程", "迷宫", "积木"),
    "math_general": ("数学",),
    "math_arithmetic": ("算术", "数数", "加法"),
    "math_life": ("生活数学", "钟表", "人民币"),
    "math_geometry": ("几何沙盒", "量角器"),
    "math_chart": ("统计图", "概率"),
    "chinese_general": ("语文",),
    "chinese_hanzi": ("识字", "汉字"),
    "chinese_pinyin": ("拼音",),
    "chinese_poetry": ("古诗", "小古文"),
    "chinese_sentence": ("造句",),
    "english_phonics": ("英语", "自然拼读"),
    "english_reader": ("英语绘本", "英文绘本"),
    "science": ("科学", "实验", "物理实验"),
    "speaking": ("开口", "说话"),
    "story": ("故事", "剧场"),
}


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


def _find_function_node(tree: ast.AST, func_name: str, *, class_name: str | None = None) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    if class_name:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == func_name:
                        return item
        return None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            return node
    return None


def _extract_dict_literal_keys(fn_node: ast.AST, var_name: str) -> tuple[set[str], int]:
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == var_name and isinstance(node.value, ast.Dict):
                    keys: set[str] = set()
                    for k in node.value.keys:
                        if isinstance(k, ast.Constant) and isinstance(k.value, str):
                            keys.add(k.value.strip().lower())
                    return keys, node.lineno
    return set(), getattr(fn_node, "lineno", 1)


def _find_lesson_completed_if(fn_node: ast.AST) -> ast.If | None:
    for node in ast.walk(fn_node):
        if isinstance(node, ast.If):
            test = node.test
            if isinstance(test, ast.Compare) and len(test.comparators) == 1:
                comp = test.comparators[0]
                if isinstance(comp, ast.Constant) and comp.value == "lesson.completed":
                    return node
    return None


def _collect_string_constants(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            out.add(sub.value)
    return out


def check_v27_voice_nav_reachability_and_schema(root: Path) -> list[Finding]:
    """V27：语音导航工具自描述 Schema、全学科口语别名矩阵与前端 SDK 导航动作契约。"""
    findings: list[Finding] = []
    rule = "V27_VOICE_NAV_STAGE_REACHABILITY_AND_SCHEMA"

    # 1) site.json navigate_stage input_schema 参数描述完备性
    site_path = root / "site.json"
    if site_path.is_file():
        site_raw = site_path.read_text("utf-8")
        try:
            site = json.loads(site_raw)
        except Exception as e:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V27:site_json_parse_error",
                    path="site.json",
                    line=1,
                    message=f"site.json 解析失败: {e}",
                )
            )
            site = {}
        apis = site.get("api") if isinstance(site.get("api"), list) else []
        nav_api = next((a for a in apis if isinstance(a, dict) and a.get("name") == "navigate_stage"), None)
        if not nav_api:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V27:site_json_missing_navigate_stage",
                    path="site.json",
                    line=1,
                    message="site.json api[] 缺少 navigate_stage 工具声明",
                )
            )
        else:
            props = ((nav_api.get("input_schema") or {}).get("properties")) or {}
            nav_off = site_raw.find('"name": "navigate_stage"')
            nav_line = _line_no(site_raw, nav_off if nav_off >= 0 else 0)
            missing_desc = [
                p for p in REQUIRED_NAV_SCHEMA_DESCRIBED_PARAMS
                if not isinstance(props.get(p), dict) or not str(props[p].get("description") or "").strip()
            ]
            if missing_desc:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V27:site_json_navigate_stage_missing_param_descriptions",
                        path="site.json",
                        line=nav_line,
                        message=(
                            f"site.json navigate_stage 关键入参缺少 description: {missing_desc}；"
                            "无参数说明会导致站点助手在语音通话中不敢直调 navigate_stage(query=...) 而卡住"
                        ),
                        details={"missing_params": missing_desc},
                    )
                )

    # 2) backend/app/main.py _find_lesson_for_agent_navigate 核心学科口语别名覆盖矩阵
    main_path = root / "backend/app/main.py"
    if main_path.is_file():
        main_text = main_path.read_text("utf-8")
        tree = ast.parse(main_text, filename="backend/app/main.py")
        fn = _find_function_node(tree, "_find_lesson_for_agent_navigate")
        if fn is None:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V27:main_missing_find_lesson_for_agent_navigate",
                    path="backend/app/main.py",
                    line=1,
                    message="backend/app/main.py 缺少 _find_lesson_for_agent_navigate 路由解析函数",
                )
            )
        else:
            alias_keys, alias_line = _extract_dict_literal_keys(fn, "query_template_aliases")
            for group_id, required_any in CORE_SPOKEN_DOMAIN_ALIASES.items():
                if not any(kw.lower() in alias_keys for kw in required_any):
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id=f"V27:nav_alias_missing:{group_id}",
                            path="backend/app/main.py",
                            line=alias_line,
                            message=(
                                f"_find_lesson_for_agent_navigate 的 query_template_aliases 缺少核心学科口语词组 "
                                f"{group_id}（至少包含 {list(required_any)} 之一），易导致语音说“打开{required_any[0]}游戏”返回 404 或错路由"
                            ),
                            details={"group": group_id, "expected_any": list(required_any)},
                        )
                    )

    # 3) 前端 SDK 导航动作契约（supai-sdk-bridge.js + sdk-actions.js）
    sdk_bridge_path = root / "frontend/js/supai-sdk-bridge.js"
    if sdk_bridge_path.is_file():
        sb_text = sdk_bridge_path.read_text("utf-8")
        for action_name in ("navigate_stage", "click_stage_action", "get_stage_actions"):
            if f"{action_name}:" not in sb_text:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V27:sdk_bridge_missing_action:{action_name}",
                        path="frontend/js/supai-sdk-bridge.js",
                        line=1,
                        message=f"supai-sdk-bridge.js 未向平台 SDK 注册动作 {action_name}",
                    )
                )

    sdk_actions_path = root / "frontend/js/sdk-actions.js"
    if sdk_actions_path.is_file():
        sa_text = sdk_actions_path.read_text("utf-8")
        if 'name === "navigate_stage"' not in sa_text or "/api/agent/navigate" not in sa_text:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V27:sdk_actions_missing_navigate_stage_handler",
                    path="frontend/js/sdk-actions.js",
                    line=1,
                    message="frontend/js/sdk-actions.js 缺少 navigate_stage → /api/agent/navigate 路由实现",
                )
            )

    return findings


def check_v28_state_exposes_executable_entrypoints(root: Path) -> list[Finding]:
    """V28：site_agent_get_state 与 get_stage_state 在全 stage（含首页 companion）必含可执行入口。"""
    findings: list[Finding] = []
    rule = "V28_STATE_EXPOSES_EXECUTABLE_ENTRYPOINTS"

    # 1) 检查 supai-sdk-bridge.js 中给平台 SDK 的 getState 是否裸绑了丢弃 interactive_actions 的 getCompactSnapshot()
    sdk_bridge_path = root / "frontend/js/supai-sdk-bridge.js"
    sdk_ctx_path = root / "frontend/js/sdk-context.js"
    if sdk_bridge_path.is_file() and sdk_ctx_path.is_file():
        sb_text = sdk_bridge_path.read_text("utf-8")
        ctx_text = sdk_ctx_path.read_text("utf-8")
        m_get_state = re.search(r"getState\s*:\s*\(\)\s*=>\s*([^\n,]+)", sb_text)
        if not m_get_state:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V28:sdk_bridge_missing_getState_callback",
                    path="frontend/js/supai-sdk-bridge.js",
                    line=1,
                    message="supai-sdk-bridge.js 未向平台 SDK 注册 getState 回调",
                )
            )
        else:
            expr = m_get_state.group(1).strip()
            line_no = _line_no(sb_text, m_get_state.start())
            uses_compact_only = "getCompactSnapshot" in expr
            # 检查 buildSdkPushSnapshot 或 getState 专用构造器是否保留可执行入口：
            # 1) 显式入口字段（interactive_actions / nav_actions / quick_entries / entrypoints / actions）；或
            # 2) #1043/#917 紧凑契约：在 <=200 字符预算内，buildSdkPushSnapshot 针对 stage === "companion"
            #    基于 recommendations 与 src.dq 输出 out.btns，且 frontend/app.js 将 dq 透传给 SupaiSdkBridge。
            ctx_body = (
                ctx_text[ctx_text.find("export function buildSdkPushSnapshot") : ctx_text.find("export function sdkSnapshotSignature")]
                if "export function buildSdkPushSnapshot" in ctx_text and "export function sdkSnapshotSignature" in ctx_text
                else ""
            )
            ctx_has_entrypoints = bool(
                re.search(
                    r"\b(interactive_actions|nav_actions|quick_entries|entrypoints|actions)\b",
                    ctx_body,
                )
            )
            ctx_has_companion_btns = (
                'stage === "companion"' in ctx_body
                and "pc.recommendations" in ctx_body
                and "src.dq" in ctx_body
                and "out.btns" in ctx_body
            )
            app_js_path = root / "frontend/app.js"
            app_js_text = app_js_path.read_text("utf-8") if app_js_path.is_file() else ""
            m_sdk_ctor = re.search(r"new\s+SupaiSdkBridge\s*\(\s*\{[\s\S]{0,600}", app_js_text)
            app_passes_dq = bool(m_sdk_ctor and re.search(r"\bdq\s*:", m_sdk_ctor.group(0)))
            sb_has_entrypoints = bool(
                re.search(r"\b(interactive_actions|nav_actions|quick_entries|entrypoints)\b", sb_text)
            )
            if uses_compact_only and not ctx_has_entrypoints and not sb_has_entrypoints and not (ctx_has_companion_btns and app_passes_dq):
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V28:site_agent_get_state_drops_interactive_actions",
                        path="frontend/js/supai-sdk-bridge.js",
                        line=line_no,
                        message=(
                            f"api.create({{ getState: () => {expr} }}) 直接复用 <=200 字符 Push 极简快照，"
                            "且未保留首页 companion 入口（interactive_actions / out.btns + recommendations + src.dq + app.js dq 透传）；"
                            "会导致首页 stage=companion 调 site_agent_get_state 退化为裸 {\"stage\":\"companion\"} 且 ACTIONS=null（#1043 根因）"
                        ),
                    )
                )

    # 2) 检查 backend/app/main.py agent_state (/api/agent/state) 必须兜底注入全局可执行入口（shell:home / shell:lessons）
    main_path = root / "backend/app/main.py"
    if main_path.is_file():
        main_text = main_path.read_text("utf-8")
        tree = ast.parse(main_text, filename="backend/app/main.py")
        fn = _find_function_node(tree, "agent_state")
        if fn is None:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V28:main_missing_agent_state",
                    path="backend/app/main.py",
                    line=1,
                    message="backend/app/main.py 缺少 /api/agent/state (agent_state) 端点",
                )
            )
        else:
            consts = _collect_string_constants(fn)
            missing_keys = [k for k in ("interactive_actions", "shell:home", "shell:lessons") if k not in consts]
            if missing_keys:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V28:agent_state_missing_fallback_shell_actions",
                        path="backend/app/main.py",
                        line=fn.lineno,
                        message=f"/api/agent/state (agent_state) 缺少兜底可执行入口字段或动作: {missing_keys}",
                        details={"missing": missing_keys},
                    )
                )

    # 3) 检查 frontend/js/voice-stage-bridge.js collectShellActions 在 companion 态必须收集快捷卡与 shell:lessons
    vsb_path = root / "frontend/js/voice-stage-bridge.js"
    if vsb_path.is_file():
        vsb_text = vsb_path.read_text("utf-8")
        for req_tok in ('stageKind === "companion"', "shell:lessons", "shell:home", "mergeInteractiveActions"):
            if req_tok not in vsb_text:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V28:voice_stage_bridge_missing:{re.sub(r'[^a-zA-Z0-9_]+', '_', req_tok)}",
                        path="frontend/js/voice-stage-bridge.js",
                        line=1,
                        message=f"voice-stage-bridge.js 缺少首页/壳层动作收集契约: {req_tok}",
                    )
                )

    return findings


def check_v29_subtitle_settlement_consistency_static(root: Path) -> list[Finding]:
    """V29：结算-字幕一致性 AST 静态守卫（杜绝 stars_awarded==0 / demo / tainted 时误报得星）。"""
    findings: list[Finding] = []
    rule = "V29_SUBTITLE_SETTLEMENT_CONSISTENCY_STATIC"

    # 1) backend/app/director.py DirectorEngine.handle_signal("lesson.completed")
    dir_path = root / "backend/app/director.py"
    if dir_path.is_file():
        dir_text = dir_path.read_text("utf-8")
        tree = ast.parse(dir_text, filename="backend/app/director.py")
        fn = _find_function_node(tree, "handle_signal", class_name="DirectorEngine")
        if fn is None:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V29:director_missing_handle_signal",
                    path="backend/app/director.py",
                    line=1,
                    message="backend/app/director.py 缺少 DirectorEngine.handle_signal",
                )
            )
        else:
            if_node = _find_lesson_completed_if(fn)
            if if_node is None:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V29:director_missing_lesson_completed_branch",
                        path="backend/app/director.py",
                        line=fn.lineno,
                        message="DirectorEngine.handle_signal 缺少 lesson.completed 分支",
                    )
                )
            else:
                consts = _collect_string_constants(if_node)
                missing_guards = [k for k in ("stars_awarded", "tainted_by_ai", "play_mode") if k not in consts]
                if missing_guards:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id="V29:director_lesson_completed_ignores_awarded_taint_demo",
                            path="backend/app/director.py",
                            line=if_node.lineno,
                            message=(
                                f"DirectorEngine.handle_signal('lesson.completed') 未读取关键结算真相字段 {missing_guards}，"
                                "当 stars_awarded==0（AI 未保分/示范局）时会按理论 stars 误报「拿到 N 颗星星」（#1040 问题 1 根因）"
                            ),
                            details={"missing_fields": missing_guards},
                        )
                    )

    # 2) backend/app/ai.py MockProvider.on_signal("lesson.completed")
    ai_path = root / "backend/app/ai.py"
    if ai_path.is_file():
        ai_text = ai_path.read_text("utf-8")
        tree = ast.parse(ai_text, filename="backend/app/ai.py")
        fn = _find_function_node(tree, "on_signal", class_name="MockProvider")
        if fn is not None:
            if_node = _find_lesson_completed_if(fn)
            if if_node is not None:
                consts = _collect_string_constants(if_node)
                if "stars_awarded" not in consts:
                    findings.append(
                        Finding(
                            rule=rule,
                            debt_id="V29:mock_provider_lesson_completed_ignores_stars_awarded",
                            path="backend/app/ai.py",
                            line=if_node.lineno,
                            message=(
                                "MockProvider.on_signal('lesson.completed') 仅读取理论 stars 未读取 stars_awarded，"
                                "在 stars_awarded==0 时会误报「拿到 N 颗星星」"
                            ),
                        )
                    )

    # 3) backend/app/main.py 派发 lesson.completed 时必须透传 stars_awarded / tainted_by_ai / play_mode
    main_path = root / "backend/app/main.py"
    if main_path.is_file():
        main_text = main_path.read_text("utf-8")
        m_sig = re.search(r'signal\([^)]*"lesson\.completed"\s*,\s*\{[\s\S]{0,700}\}', main_text)
        if not m_sig:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V29:main_missing_lesson_completed_signal_dispatch",
                    path="backend/app/main.py",
                    line=1,
                    message='backend/app/main.py 未找到 signal(..., "lesson.completed", {...}) 派发点',
                )
            )
        else:
            chunk = m_sig.group(0)
            missing_pass = [k for k in ("stars_awarded", "tainted_by_ai", "play_mode") if f'"{k}"' not in chunk]
            if missing_pass:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id="V29:main_lesson_completed_missing_context_fields",
                        path="backend/app/main.py",
                        line=_line_no(main_text, m_sig.start()),
                        message=f'main.py 派发 "lesson.completed" 缺少结算上下文透传字段: {missing_pass}',
                        details={"missing_fields": missing_pass},
                    )
                )

    return findings


def check_v30_self_integrity(root: Path) -> list[Finding]:
    """V30：七期防复发守卫自完备与 CI 接线校验（严格零债务）。"""
    findings: list[Finding] = []
    rule = "V30_V7_GUARDRAIL_SELF_INTEGRITY"

    for rel in REQUIRED_FILES:
        p = root / rel
        if not p.is_file():
            findings.append(
                Finding(
                    rule=rule,
                    debt_id=f"V30:missing_file:{rel}",
                    path=rel,
                    line=1,
                    message=f"七期防复发守卫必检文件缺失: {rel}",
                )
            )

    wf_path = root / ".github/workflows/backend-tests.yml"
    if wf_path.is_file():
        wf_text = wf_path.read_text("utf-8")
        if "tools/check_voice_wakeup_v7_guardrails.py" not in wf_text:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V30:ci_missing_v7_guardrail",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 未接线运行 tools/check_voice_wakeup_v7_guardrails.py",
                )
            )
        elif "tools/check_voice_wakeup_v7_guardrails.py --strict-no-debt" not in wf_text:
            findings.append(
                Finding(
                    rule=rule,
                    debt_id="V30:ci_missing_v7_strict_no_debt",
                    path=".github/workflows/backend-tests.yml",
                    line=1,
                    message=".github/workflows/backend-tests.yml 运行 tools/check_voice_wakeup_v7_guardrails.py 未锁死 --strict-no-debt（严禁从零债务硬门禁退回宽松棘轮）",
                )
            )

    e2e_path = root / "frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py"
    if e2e_path.is_file():
        e2e_text = e2e_path.read_text("utf-8")
        for tok, desc in (
            ("companion", "首页 companion 状态入口与导航契约覆盖"),
            ("stars_awarded", "结算-字幕一致性契约覆盖"),
        ):
            if tok not in e2e_text:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V30:e2e_missing:{tok}",
                        path="frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py",
                        line=1,
                        message=f"七期配套 E2E 缺少必要覆盖项: {desc}（{tok}）",
                    )
                )
        # V25 对齐：新增 E2E 严禁未标注的 wait_for_timeout / time.sleep
        for idx, line in enumerate(e2e_text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if ("wait_for_timeout(" in stripped or "time.sleep(" in stripped) and "negative-window:" not in stripped:
                findings.append(
                    Finding(
                        rule=rule,
                        debt_id=f"V30:e2e_unannotated_fixed_wait:L{idx}",
                        path="frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py",
                        line=idx,
                        message="新增 E2E 文件出现未标注的固定等待（违反 #1018 V25 零新增债务规则）",
                    )
                )

    return findings


def run_all_checks(
    root: Path = REPO_ROOT,
    *,
    baseline_path: Path | None = DEFAULT_BASELINE,
    strict_no_debt: bool = False,
) -> dict[str, Any]:
    all_findings: list[Finding] = []
    all_findings.extend(check_v27_voice_nav_reachability_and_schema(root))
    all_findings.extend(check_v28_state_exposes_executable_entrypoints(root))
    all_findings.extend(check_v29_subtitle_settlement_consistency_static(root))
    all_findings.extend(check_v30_self_integrity(root))

    baseline_debts: dict[str, dict[str, Any]] = {}
    if not strict_no_debt and baseline_path and baseline_path.is_file():
        raw = json.loads(baseline_path.read_text("utf-8"))
        baseline_debts = raw.get("debts") or {}

    blocking: list[Finding] = []
    tracked: list[Finding] = []
    seen_ids: set[str] = set()

    for f in all_findings:
        seen_ids.add(f.debt_id)
        if f.rule == "V30_V7_GUARDRAIL_SELF_INTEGRITY" or strict_no_debt:
            blocking.append(f)
            continue
        b_entry = baseline_debts.get(f.debt_id)
        if b_entry is not None and f.count <= int(b_entry.get("max_count", 1)):
            tracked.append(f)
        else:
            blocking.append(f)

    retired = sorted(did for did in baseline_debts if did not in seen_ids)

    by_rule: dict[str, dict[str, int]] = {
        r: {"blocking": 0, "tracked_debt": 0} for r in ALL_RULES
    }
    for f in blocking:
        by_rule[f.rule]["blocking"] += 1
    for f in tracked:
        by_rule[f.rule]["tracked_debt"] += 1

    return {
        "ok": len(blocking) == 0,
        "mode": "STRICT" if strict_no_debt else "RATCHET",
        "blocking_count": len(blocking),
        "tracked_debt_count": len(tracked),
        "retired_debt_count": len(retired),
        "retired_debts": retired,
        "by_rule": by_rule,
        "blocking": [asdict(f) for f in blocking],
        "tracked_debt": [asdict(f) for f in tracked],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="小小AI启蒙岛七期语音导航/状态入口/字幕一致性防复发静态守卫（V27~V30）")
    ap.add_argument("--root", type=Path, default=REPO_ROOT, help="仓库根目录")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="棘轮基线 JSON 路径")
    ap.add_argument("--strict-no-debt", action="store_true", help="严格零债务模式（忽略基线债表）")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式输出完整报告")
    args = ap.parse_args(argv)

    res = run_all_checks(args.root, baseline_path=args.baseline, strict_no_debt=args.strict_no_debt)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res["ok"] else "FAIL"
        print(
            f"[voice-wakeup-v7-guardrails] {status} | mode={res['mode']} | "
            f"blocking={res['blocking_count']} | tracked_debt={res['tracked_debt_count']} | "
            f"retired_debt={res['retired_debt_count']}"
        )
        for r, cnts in res["by_rule"].items():
            print(f"  - {r}: blocking={cnts['blocking']}, tracked_debt={cnts['tracked_debt']}")
        if res["retired_debts"]:
            print("  RETIRED DEBT (已由业务修复清零，可收紧基线):")
            for did in res["retired_debts"]:
                print(f"    * {did}")
        for f in res["blocking"]:
            print(f"  [BLOCK] {f['rule']} ({f['debt_id']}) {f['path']}:{f['line']} -> {f['message']}")
        for f in res["tracked_debt"]:
            print(f"  [DEBT]  {f['rule']} ({f['debt_id']}) {f['path']}:{f['line']} -> {f['message']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
