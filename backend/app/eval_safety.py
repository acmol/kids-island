"""沙箱/前端 JS 注入代码的严格保守只读分类器（目标 #987 / #1045）。

职责：
- 区分「纯只读探查查询」与「会修改 DOM/状态/导航/存储/触发点击或上报的写操作注入」；
- 仅当代码严格证明无写操作、无副作用、无动态绕过时，才判定为 readonly=True；
- 精准放行合法纯只读属性读取（如 document.title、el.outerHTML、el.innerHTML、
  location.href/pathname/search/hash/origin、history.length/state、
  localStorage/sessionStorage.getItem/key/length、无默认值解构与模板插值）；
- 严防任何写操作与别名/解构绕过（如 location = / location.href = / location.assign(...) /
  const l = location / document.title = / el.outerHTML = / localStorage.setItem / fetch 等）；
- 若调用方显式声明 readonly=True 但命中拦截规则，抛出 ReadonlyViolationError(ValueError)，
  并在结构化字段（matched_rule / matched_token / matches）与可读 message 中明确指出命中规则与代码片段，
  防止助手盲猜或改走写通道误污染计分会话。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_ASSIGN_OP_LOOKAHEAD = r"(?:=(?![=>])|\+\+|--|(?:[+\-*/%&|^]|<<|>>|>>>|\*\*|&&|\|\||\?\?)=)"

# 危险写操作、DOM 变更、事件触发、通信、动态代码执行、游戏协议作弊关键字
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
        re.compile(
            r"\.\s*(?:createElement|createElementNS|createTextNode|createDocumentFragment|importNode|adoptNode)\s*\("
        ),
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
        "storage_write",
        re.compile(
            r"\.\s*(?:setItem|removeItem|deleteDatabase)\s*\("
            r"|\bindexedDB(?:\s*\.\s*[\w$]+\s*\(?)?"
            r"|(?:\bdocument\s*\.\s*)?\bcookie\b(?:\s*(?:=(?![=>])|[+\-*/%&|^]=))?"
        ),
    ),
    (
        "messaging_or_network",
        re.compile(
            r"\b(?:postMessage|fetch|sendBeacon|open)\s*\(|\b(?:XMLHttpRequest|WebSocket|EventSource)\b"
        ),
    ),
    (
        "dynamic_exec_or_timer",
        re.compile(
            r"\b(?:eval|Function|setTimeout|setInterval|requestAnimationFrame|queueMicrotask|importScripts)\s*\("
        ),
    ),
    (
        "navigation_mutation",
        re.compile(r"\.\s*(?:pushState|replaceState|reload)\s*\("),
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
        re.compile(r"[\w$.\[\]\"\s+]{0,24}\]\s*\("),
    ),
    (
        "increment_decrement",
        re.compile(r"(?:[\w$.]{0,24}\s*)?(?:\+\+|--)(?:\s*[\w$.]{0,24})?"),
    ),
    (
        "compound_assignment",
        re.compile(
            r"(?:[\w$.]{0,32}\s*)?(?:\+=|-=|\*=|/=|%=|\*\*=|<<=|>>=|>>>=|&=|\^=|\|=|&&=|\|\|=|\?\?=)"
        ),
    ),
)

# 受保护全局对象的严格只读白名单校验（裸引用/写方法/赋值/解构别名一律拦截）
_GUARDED_OBJECTS: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "navigation_mutation",
        re.compile(r"\blocation\b"),
        re.compile(
            r"^\s*(?:\?\.|\.)\s*(?:href|pathname|search|hash|origin|protocol|host|hostname|port)\b"
            rf"(?!\s*{_ASSIGN_OP_LOOKAHEAD})"
        ),
    ),
    (
        "navigation_mutation",
        re.compile(r"\bhistory\b"),
        re.compile(
            r"^\s*(?:\?\.|\.)\s*(?:length|state|scrollRestoration)\b"
            rf"(?!\s*{_ASSIGN_OP_LOOKAHEAD})"
        ),
    ),
    (
        "storage_write",
        re.compile(r"\b(?:localStorage|sessionStorage)\b"),
        re.compile(
            r"^\s*(?:\?\.|\.)\s*(?:(?:getItem|key)\s*\(|length\b"
            rf"(?!\s*{_ASSIGN_OP_LOOKAHEAD}))"
        ),
    ),
)

_GUARDED_SNIPPET_TAIL_RE = re.compile(
    r"^\s*(?:"
    r"(?:\?\.|\.)\s*[\w$]+\s*(?:\(|=(?![=>])|(?:[+\-*/%&|^]|<<|>>|>>>|\*\*|&&|\|\||\?\?)=|\+\+|--)?"
    r"|\[[^\]]{0,24}\]\s*(?:=(?![=>])|\()?"
    r"|=(?![=>])"
    r"|(?:[+\-*/%&|^]|<<|>>|>>>|\*\*|&&|\|\||\?\?)="
    r")"
)

# 显式 DOM/元素常见属性赋值（在 assignment_expression 前提供更具可读性的规则名与代码片段）
_DOM_PROP_WRITE_RE = re.compile(
    r"(?:[\w$]+\s*(?:\?\.|\.)\s*)+(?:innerHTML|outerHTML|textContent|innerText|value|checked|"
    r"disabled|selected|src|href|title|className|id|style(?:\s*\.\s*[\w$]+)*|dataset(?:\s*\.\s*[\w$]+)*)"
    r"\s*(?<![=!<>])=(?![=>])"
)

# 剥离局部变量声明中的合法单等号初始化：
# 1) 简单标识符声明：const/let/var x = ...
# 2) 无默认值对象解构：const/let/var { a, b: c, ...rest } = ...
# 3) 无默认值数组解构：const/let/var [a, b, ...rest] = ...
_LOCAL_DECL_SIMPLE_RE = re.compile(r"\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=(?!=)")
_LOCAL_DECL_OBJ_DESTRUCT_RE = re.compile(
    r"\b(?:const|let|var)\s*\{\s*(?:\.\.\.\s*)?[A-Za-z_$][\w$]*(?:\s*:\s*[A-Za-z_$][\w$]*)?"
    r"(?:\s*,\s*(?:\.\.\.\s*)?[A-Za-z_$][\w$]*(?:\s*:\s*[A-Za-z_$][\w$]*)?)*\s*,?\s*\}\s*=(?!=)"
)
_LOCAL_DECL_ARR_DESTRUCT_RE = re.compile(
    r"\b(?:const|let|var)\s*\[\s*(?:(?:\.\.\.\s*)?[A-Za-z_$][\w$]*)?"
    r"(?:\s*,\s*(?:(?:\.\.\.\s*)?[A-Za-z_$][\w$]*)?)*\s*\]\s*=(?!=)"
)

# 匹配任意剩余的单个赋值等号 `=`（排除 ==, ===, !=, !==, <=, >=, =>）并捕获左侧上下文片段
_BARE_ASSIGN_RE = re.compile(r"(?<![=!<>])=(?![=>])")
_ASSIGN_SNIPPET_RE = re.compile(r"([^\s;{}(),?][^\n;{}(),?]{0,36}\s*)?(?<![=!<>])=(?![=>])")


def _norm_token(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip())[:60]


def _strip_js_segment(code: str, start: int, stop_on_rbrace: bool = False) -> tuple[str, int]:
    """扫描 JS 源码：剥离注释、单双引号字符串与模板字面量静态文本，保留模板插值 ${...} 内真实表达式。"""
    out: list[str] = []
    i = start
    n = len(code)
    brace_depth = 0
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if stop_on_rbrace:
            if ch == "{":
                brace_depth += 1
                out.append(ch)
                i += 1
                continue
            if ch == "}":
                if brace_depth == 0:
                    return "".join(out), i + 1
                brace_depth -= 1
                out.append(ch)
                i += 1
                continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and code[i] != "\n":
                i += 1
            out.append(" ")
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (code[i] == "*" and code[i + 1] == "/"):
                i += 1
            i = min(n, i + 2)
            out.append(" ")
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            while i < n:
                if code[i] == "\\":
                    i += 2
                    continue
                if code[i] == quote:
                    i += 1
                    break
                i += 1
            out.append('""')
            continue
        if ch == "`":
            i += 1
            out.append('""')
            while i < n:
                if code[i] == "\\":
                    i += 2
                    continue
                if code[i] == "`":
                    i += 1
                    break
                if code[i] == "$" and i + 1 < n and code[i + 1] == "{":
                    expr, next_i = _strip_js_segment(code, i + 2, stop_on_rbrace=True)
                    out.append(" ${")
                    out.append(expr)
                    out.append("} ")
                    i = next_i
                    continue
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), i


def _strip_comments_and_strings(code: str) -> str:
    stripped, _ = _strip_js_segment(code, 0, stop_on_rbrace=False)
    return stripped


def _strip_local_decls(stripped: str) -> str:
    res = _LOCAL_DECL_SIMPLE_RE.sub(lambda m: " " * len(m.group(0)), stripped)
    res = _LOCAL_DECL_OBJ_DESTRUCT_RE.sub(lambda m: " " * len(m.group(0)), res)
    res = _LOCAL_DECL_ARR_DESTRUCT_RE.sub(lambda m: " " * len(m.group(0)), res)
    return res


@dataclass(frozen=True)
class EvalSafetyMatch:
    rule: str
    token: str

    def to_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "token": self.token}


@dataclass(frozen=True)
class EvalSafetyVerdict:
    is_readonly: bool
    has_mutation: bool
    reasons: tuple[str, ...]
    requested_readonly: bool | None
    matches: tuple[EvalSafetyMatch, ...] = ()

    @property
    def matched_rule(self) -> str | None:
        return self.matches[0].rule if self.matches else (self.reasons[0] if self.reasons else None)

    @property
    def matched_token(self) -> str | None:
        return self.matches[0].token if self.matches else None


class ReadonlyViolationError(ValueError):
    """声明 readonly=True 但检测到写操作/副作用时抛出的结构化异常（兼容 ValueError）。"""

    def __init__(
        self,
        message: str,
        *,
        reasons: tuple[str, ...],
        matches: tuple[EvalSafetyMatch, ...],
    ) -> None:
        super().__init__(message)
        self.reasons = reasons
        self.matches = matches
        self.matched_rule = matches[0].rule if matches else (reasons[0] if reasons else None)
        self.matched_token = matches[0].token if matches else None


def _collect_matches(stripped: str) -> tuple[tuple[str, ...], tuple[EvalSafetyMatch, ...]]:
    matches: list[EvalSafetyMatch] = []
    seen_pairs: set[tuple[str, str]] = set()
    covered_assign_pos: set[int] = set()

    def _add(rule: str, token: str, span_start: int | None = None, span_end: int | None = None) -> None:
        tok = _norm_token(token) or rule
        key = (rule, tok)
        if key not in seen_pairs:
            seen_pairs.add(key)
            matches.append(EvalSafetyMatch(rule=rule, token=tok))
        if span_start is not None and span_end is not None:
            for eq_m in _BARE_ASSIGN_RE.finditer(stripped, span_start, span_end):
                covered_assign_pos.add(eq_m.start())

    # 1. 受保护全局对象（location / history / localStorage / sessionStorage）白名单检查
    for rule, obj_re, allowed_re in _GUARDED_OBJECTS:
        for m in obj_re.finditer(stripped):
            tail = stripped[m.end():]
            if allowed_re.match(tail):
                continue
            tm = _GUARDED_SNIPPET_TAIL_RE.match(tail)
            end_pos = m.end() + (tm.end() if tm else 0)
            _add(rule, stripped[m.start():end_pos], m.start(), end_pos)

    # 2. 常规黑名单写操作/副作用模式
    for rule, pat in _FORBIDDEN_PATTERNS:
        for m in pat.finditer(stripped):
            _add(rule, m.group(0), m.start(), m.end())

    # 3. 先等长消去局部声明初始化，再识别 DOM 属性赋值与剩余通用赋值表达式
    without_local_decl = _strip_local_decls(stripped)

    for m in _DOM_PROP_WRITE_RE.finditer(without_local_decl):
        eq_positions = [eq.start() for eq in _BARE_ASSIGN_RE.finditer(without_local_decl, m.start(), m.end())]
        if eq_positions and all(pos in covered_assign_pos for pos in eq_positions):
            continue
        _add("dom_property_write", m.group(0), m.start(), m.end())

    for m in _ASSIGN_SNIPPET_RE.finditer(without_local_decl):
        eq_pos = m.end() - 1
        if eq_pos in covered_assign_pos:
            continue
        _add("assignment_expression", m.group(0), m.start(), m.end())

    unique_reasons: list[str] = []
    for item in matches:
        if item.rule not in unique_reasons:
            unique_reasons.append(item.rule)
    return tuple(unique_reasons), tuple(matches)


def format_readonly_violation_message(
    reasons: tuple[str, ...],
    matches: tuple[EvalSafetyMatch, ...],
) -> str:
    if matches:
        parts = [f"{m.rule}: `{m.token}`" for m in matches[:3]]
        return (
            f"readonly_violation: 声明为只读探查的代码包含写操作或副作用 "
            f"(命中 {', '.join(parts)})"
        )
    return f"readonly_violation: 声明为只读探查的代码包含写操作或副作用 ({', '.join(reasons[:4])})"


def classify_eval_code(code: str, *, requested_readonly: bool | None = None) -> EvalSafetyVerdict:
    """分析沙箱/前端 JS 代码是否为纯只读查询。

    规则：
    1. 严格保守：命中任意写操作/副作用/非局部声明赋值模式，均视为 has_mutation=True；
    2. requested_readonly=True 且 has_mutation=True：抛出 ReadonlyViolationError（继承 ValueError），
       明确携带 matched_rule / matched_token / matches 防止绕过安全阀并便于助手定位修正；
    3. requested_readonly=False：强制按写操作处理（is_readonly=False）；
    4. requested_readonly=None：自动分类，仅严格无写操作时判 is_readonly=True。
    """
    raw = str(code or "")
    stripped = _strip_comments_and_strings(raw)
    reasons, matches = _collect_matches(stripped)
    has_mutation = bool(reasons)

    if requested_readonly is True:
        if has_mutation:
            raise ReadonlyViolationError(
                format_readonly_violation_message(reasons, matches),
                reasons=reasons,
                matches=matches,
            )
        return EvalSafetyVerdict(
            is_readonly=True,
            has_mutation=False,
            reasons=(),
            requested_readonly=True,
            matches=(),
        )

    if requested_readonly is False:
        return EvalSafetyVerdict(
            is_readonly=False,
            has_mutation=has_mutation,
            reasons=reasons,
            requested_readonly=False,
            matches=matches,
        )

    return EvalSafetyVerdict(
        is_readonly=not has_mutation,
        has_mutation=has_mutation,
        reasons=reasons,
        requested_readonly=None,
        matches=matches,
    )
