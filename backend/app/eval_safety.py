"""沙箱/前端 JS 注入代码的严格保守只读分类器（目标 #987）。

职责：
- 区分「纯只读探查查询」与「会修改 DOM/状态/触发点击或上报的写操作注入」；
- 仅当代码严格证明无写操作、无副作用、无动态绕过时，才判定为 readonly=True；
- 若调用方显式声明 readonly=True 但夹带任何写操作或可疑副作用，抛出 ValueError 拒绝，
  防止绕过 #714 默认清零防作弊安全阀。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# 剥离注释与字符串字面量（保留引号骨架，避免字符串内出现 = / click 等字样误判）
_JS_TOKEN_RE = re.compile(
    r"""
    (?P<line_comment>//[^\n]*)
    | (?P<block_comment>/\*[\s\S]*?\*/)
    | (?P<squote>'(?:\\.|[^'\\])*')
    | (?P<dquote>"(?:\\.|[^"\\])*")
    | (?P<tmpl>`(?:\\.|[^`\\])*`)
    """,
    re.VERBOSE,
)

# 危险写操作、DOM 变更、事件触发、通信、存储、动态代码执行、游戏协议作弊关键字
_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "dom_mutation_method",
        re.compile(
            r"\.\s*(?:appendChild|append|prepend|insertBefore|insertAdjacentHTML|insertAdjacentElement|"
            r"insertAdjacentText|replaceChild|replaceChildren|replaceWith|removeChild|remove|"
            r"setAttribute|setAttributeNS|removeAttribute|toggleAttribute|setProperty|removeProperty|"
            r"animate|scrollIntoView|write|writeln)\s*\("
        ),
    ),
    (
        "dom_creation_method",
        re.compile(r"\.\s*(?:createElement|createElementNS|createTextNode|createDocumentFragment|importNode|adoptNode)\s*\("),
    ),
    (
        "classlist_mutation",
        re.compile(r"\bclassList\s*\.\s*(?:add|remove|toggle|replace)\s*\("),
    ),
    (
        "dom_event_trigger",
        re.compile(r"\.\s*(?:click|dispatchEvent|submit|reset|focus|blur|select|showModal|close)\s*\("),
    ),
    (
        "game_or_bridge_write",
        re.compile(
            r"\b(?:KidsGame|StageBridge\s*\.\s*(?:emit|onAct|init)|"
            r"Kit\s*\.\s*(?:emit|say|flash|confetti|speak|bobo|progress|theme|chrome|sfx|tone|later|clearTimers))\b"
        ),
    ),
    (
        "messaging_or_network",
        re.compile(r"\b(?:postMessage|fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|open)\s*\("),
    ),
    (
        "dynamic_exec_or_timer",
        re.compile(r"\b(?:eval|Function|setTimeout|setInterval|requestAnimationFrame|queueMicrotask|importScripts)\s*\("),
    ),
    (
        "storage_or_navigation",
        re.compile(r"\b(?:localStorage|sessionStorage|indexedDB|cookie|history|location)\b"),
    ),
    (
        "object_or_collection_mutation",
        re.compile(
            r"\b(?:Object\s*\.\s*(?:assign|defineProperty|defineProperties|setPrototypeOf)|"
            r"Reflect\s*\.\s*(?:set|deleteProperty|defineProperty)|"
            r"delete\s+[A-Za-z_$])"
        ),
    ),
    (
        "array_or_map_mutator",
        re.compile(r"\.\s*(?:push|pop|splice|shift|unshift|sort|reverse|fill|copyWithin|set|clear)\s*\("),
    ),
    (
        "computed_member_call",
        re.compile(r"\]\s*\("),
    ),
    (
        "increment_decrement",
        re.compile(r"\+\+|--"),
    ),
    (
        "compound_assignment",
        re.compile(r"(?:\+=|-=|\*=|/=|%=|\*\*=|<<=|>>=|>>>=|&=|\^=|\|=|&&=|\|\|=|\?\?=)"),
    ),
)

# 剥离局部变量声明中的合法单等号初始化：const/let/var x = ...（支持解构前先保守仅放行简单标识符声明）
_LOCAL_DECL_ASSIGN_RE = re.compile(r"\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=(?!=)")

# 匹配任意剩余的单个赋值等号 `=`（排除 ==, ===, !=, !==, <=, >=, =>）
_BARE_ASSIGN_RE = re.compile(r"(?<![=!<>])=(?![=>])")

# 匹配模板字符串中的 ${...} 表达式（模板字符串里可能藏写操作，保守检查原始代码里 ${...} 内部）
_TMPL_INTERP_RE = re.compile(r"`(?:\\.|[^`\\])*?\$\{")


def _strip_comments_and_strings(code: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        if m.group("line_comment") or m.group("block_comment"):
            return " "
        if m.group("tmpl"):
            # 若模板字符串不含插值，安全替换为空串；含插值则保留原样以便黑名单审计其内部表达式
            raw = m.group("tmpl")
            return '""' if "${" not in raw else raw
        return '""'

    return _JS_TOKEN_RE.sub(_repl, code)


@dataclass(frozen=True)
class EvalSafetyVerdict:
    is_readonly: bool
    has_mutation: bool
    reasons: tuple[str, ...]
    requested_readonly: bool | None


def classify_eval_code(code: str, *, requested_readonly: bool | None = None) -> EvalSafetyVerdict:
    """分析沙箱/前端 JS 代码是否为纯只读查询。

    规则：
    1. 严格保守：命中任意写操作/副作用/非局部声明赋值模式，均视为 has_mutation=True；
    2. requested_readonly=True 且 has_mutation=True：抛出 ValueError（阻止借 readonly 绕过安全阀）；
    3. requested_readonly=False：强制按写操作处理（is_readonly=False）；
    4. requested_readonly=None：自动分类，仅严格无写操作时判 is_readonly=True。
    """
    raw = str(code or "")
    stripped = _strip_comments_and_strings(raw)
    reasons: list[str] = []

    if _TMPL_INTERP_RE.search(raw):
        # 模板插值仍经过完整黑名单检查，不直接拒绝，只在里面真有写操作时拒绝
        pass

    for name, pat in _FORBIDDEN_PATTERNS:
        if pat.search(stripped):
            reasons.append(name)

    # 先消去 `const/let/var ident =` 局部声明初始化，再检测是否还存在任意赋值 `=`
    without_local_decl = _LOCAL_DECL_ASSIGN_RE.sub("var __decl__ ", stripped)
    if _BARE_ASSIGN_RE.search(without_local_decl):
        reasons.append("assignment_expression")

    has_mutation = bool(reasons)

    if requested_readonly is True:
        if has_mutation:
            raise ValueError(
                f"readonly_violation: 声明为只读探查的代码包含写操作或副作用 ({', '.join(reasons[:4])})"
            )
        return EvalSafetyVerdict(
            is_readonly=True,
            has_mutation=False,
            reasons=(),
            requested_readonly=True,
        )

    if requested_readonly is False:
        return EvalSafetyVerdict(
            is_readonly=False,
            has_mutation=has_mutation,
            reasons=tuple(reasons),
            requested_readonly=False,
        )

    return EvalSafetyVerdict(
        is_readonly=not has_mutation,
        has_mutation=has_mutation,
        reasons=tuple(reasons),
        requested_readonly=None,
    )
