#!/usr/bin/env python3
"""小小AI启蒙岛体验质量静态/结构防复发守卫（目标 #924，参照 supai #915 模式）。

系统封闭 #912（3 项活体巡检 P2 缺陷）与 #922（6 项 25 类游戏深审现网体验 Bug）
逃过 307 条 pytest + 212 条 Playwright E2E 的结构性盲区：

- E1 (``E1_NO_EARLY_AGE_IPA``):
  扫描全仓 3–5 岁低龄（``age_range`` 上限 <= 5 或 ``stage_codes`` 仅含 ``preschool_3_4`` /
  ``preschool_4_5``）课程数据及 ``english_phonics_lab.src.html``，严禁向低龄幼儿展示国际音标（IPA）。
- E2 (``E2_NO_ANSWER_SPOILER``):
  扫描全仓数数与答题类课程（``stage_count`` / ``count_bond`` 等），严禁题干或字幕直接剧透本关正确答案。
- E3 (``E3_BLOCK_MAZE_HINT_CONSISTENCY``):
  扫描 ``block_maze.src.html`` 与全仓编程迷宫关卡，确保提示文案提及的积木（如“重复”“如果”“变量”“函数”）
  与关卡实际 ``allow``/``available_blocks`` 严格一致，杜绝第 1 关无重复积木却提示“用重复积木”的矛盾。
- E4 (``E4_SRCDOC_FONT_CORS_AND_401_GUARD``):
  零债务守卫 ``#912`` 成果不退化：``backend/app/main.py`` 仅对 ``/fonts/*`` 下发最小范围 CORS/CORP/MIME；
  ``frontend/js/stage.js`` 在 ``buildTemplateDocument()`` 中无条件剥离 ``srcdoc`` 远程 ``/fonts/`` ``@font-face``
  且不再永久锁死 ``fontEmbedDisabled``；模板不得直连外部字体 CDN；前端保持 401 会话过期停轮询契约。
- E5 (``E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC``):
  静态扫描 390px 手机视口高危裁切/溢出模式：``frontend/styles.css`` 手机顶栏 ``.brand-kid`` 不得退化回
  超出父容器的固定像素 ``max-width``；移动端 ``@media`` 下紧凑按钮条不得盲用 ``flex-wrap:nowrap;overflow-x:auto``
  导致尾项半截裁切；选课抽屉 ``pack-switcher`` 不得无保护居中把左侧 Tab 推出边界。
- E6 (``E6_TEMPLATE_INTERACTION_SAFETY``):
  静态守卫已知交互与引导陷阱：``life_math_studio`` 立体图形实验与选中状态解耦、首页欢迎语与快速开玩卡一致。

运行模式：
- 默认模式（基线记账不扩张）：对照 ``tools/experience_quality_baseline.json``，仅允许记账债务减少或归零，
  严禁任何新增违规或单条债务计数扩张；确保先于 ``#922`` 合入时 ``master`` CI 全绿，``#922`` 合入后同样全绿。
- ``--strict-no-debt`` 模式：忽略基线债表，要求全部规则严格 0 债务，用于 ``#922`` 合入后锁死零债务。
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
DEFAULT_BASELINE = Path(__file__).resolve().parent / "experience_quality_baseline.json"

ALL_RULES = (
    "E1_NO_EARLY_AGE_IPA",
    "E2_NO_ANSWER_SPOILER",
    "E3_BLOCK_MAZE_HINT_CONSISTENCY",
    "E4_SRCDOC_FONT_CORS_AND_401_GUARD",
    "E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC",
    "E6_TEMPLATE_INTERACTION_SAFETY",
)

# 国际音标特征字符（IPA 专用音素符号 + 重音/长音符号），以及标准 /.../ 音标形态
IPA_SPECIAL_RE = re.compile(r"/[^/\n]{1,36}[əɪʊæɑɔʌɜːˈˌθðʃʒŋɒɡ][^/\n]{0,36}/")
IPA_SLASH_RE = re.compile(r"^/[^/\s]{1,36}/$")

CN_NUM_TO_INT = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}
INT_TO_CN_NUMS: dict[int, tuple[str, ...]] = {
    1: ("一",), 2: ("二", "两"), 3: ("三",), 4: ("四",), 5: ("五",),
    6: ("六",), 7: ("七",), 8: ("八",), 9: ("九",), 10: ("十",),
}

# 含以下运算词汇的题干属于“已知其中一部分求总数/差数”，不误判为直接剧透
MATH_OPERATION_EXEMPT_RE = re.compile(
    r"合起来|组成|分成|拿走|再加|减去|多了|少了|还剩|又来|飞走|吃掉|一共要|还要|拆成|分给"
)

SPOILER_UNIT_CLASS = r"[颗个只朵条块把支片根张辆本枚粒座台根]"

# block_maze 题干/提示中的积木关键词 -> 至少需要出现在 lv.allow 中的积木标识前缀/全名
BLOCK_MAZE_KEYWORD_REQUIREMENTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("重复", ("repeat", "rep_var")),
    ("循环", ("repeat", "rep_var")),
    ("左转", ("left",)),
    ("右转", ("right",)),
    ("如果", ("if", "ifelse")),
    ("否则", ("ifelse",)),
    ("变量", ("set_var", "inc_var", "dec_var", "rep_var")),
    ("函数", ("fn_call", "def_fn")),
    ("落笔", ("pen_down",)),
    ("抬笔", ("pen_up",)),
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


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def iter_all_lessons(root: Path) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """统一遍历 courses/**/*.json 中全部课程（兼容 lessons[] 与 weeks[].lessons[] 结构）。"""
    courses_dir = root / "courses"
    if not courses_dir.is_dir():
        return []
    seen: set[tuple[str, str]] = set()
    items: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for jf in sorted(courses_dir.rglob("*.json")):
        try:
            data = json.loads(jf.read_text("utf-8"))
        except Exception:
            continue
        rel = _rel(root, jf)
        pack_meta = data if isinstance(data, dict) else {}

        def _push(lesson: Any) -> None:
            if not isinstance(lesson, dict) or not lesson.get("id"):
                return
            key = (rel, str(lesson["id"]))
            if key in seen:
                return
            seen.add(key)
            items.append((rel, pack_meta, lesson))

        if isinstance(data, dict):
            for les in data.get("lessons") or []:
                _push(les)
            for wk in data.get("weeks") or []:
                if isinstance(wk, dict):
                    for les in wk.get("lessons") or []:
                        _push(les)
        elif isinstance(data, list):
            for les in data:
                _push(les)
    return items


def _is_early_age_lesson(lesson: dict[str, Any], pack_meta: dict[str, Any]) -> bool:
    """判定课程是否面向 3–5 岁低龄（小班/中班）幼儿。"""
    meta = lesson.get("meta") if isinstance(lesson.get("meta"), dict) else {}
    stage_codes = [str(s) for s in (meta.get("stage_codes") or [])]
    if stage_codes:
        if all(s in {"preschool_3_4", "preschool_4_5"} for s in stage_codes):
            return True
        if any(s.startswith("grade") or s == "preschool_5_6" for s in stage_codes):
            return False

    age_raw = str(meta.get("age_range") or lesson.get("age_range") or "").strip()
    m = re.match(r"^(\d+)\s*[-~～]\s*(\d+)$", age_raw)
    if m:
        hi = int(m.group(2))
        if hi <= 5:
            return True
        if hi >= 6:
            return False

    lid = str(lesson.get("id") or "").lower()
    if any(tok in lid for tok in ("k34", "k45", "age-3-4", "age-4-5")):
        return True
    pack_id = str(pack_meta.get("pack_id") or pack_meta.get("id") or "").lower()
    if pack_id in {"age-3-4", "age-4-5"}:
        return True
    return False


def _collect_ipa_entries(obj: Any, path_prefix: str = "") -> list[tuple[str, str]]:
    """递归提取对象中所有国际音标条目（ipa 字段或展示文案中出现的 /.../ 音标）。"""
    hits: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub_path = f"{path_prefix}.{k}" if path_prefix else k
            kl = k.lower()
            if isinstance(v, str):
                s = v.strip()
                if not s:
                    continue
                if "ipa" in kl and (IPA_SLASH_RE.match(s) or IPA_SPECIAL_RE.search(s)):
                    hits.append((sub_path, s))
                elif kl in {"subtitle", "prompt", "chant", "title", "hint", "meaning", "display", "label"}:
                    for m in IPA_SPECIAL_RE.findall(s):
                        hits.append((sub_path, m))
            else:
                hits.extend(_collect_ipa_entries(v, sub_path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_collect_ipa_entries(item, f"{path_prefix}[{idx}]"))
    return hits


def check_e1_no_early_age_ipa(root: Path) -> list[Finding]:
    """E1：3–5 岁低龄课程严禁出现国际音标，且 english_phonics_lab 模板须有低龄段 IPA 隐藏守卫。"""
    findings: list[Finding] = []
    for rel, pack_meta, lesson in iter_all_lessons(root):
        if not _is_early_age_lesson(lesson, pack_meta):
            continue
        lid = str(lesson.get("id") or "")
        # 检查 subtitle / title / args 全部字段
        payload = {
            "title": lesson.get("title"),
            "subtitle": lesson.get("subtitle"),
            "args": lesson.get("args"),
        }
        hits = _collect_ipa_entries(payload)
        if hits:
            samples = [val for _, val in hits[:4]]
            findings.append(
                Finding(
                    rule="E1_NO_EARLY_AGE_IPA",
                    debt_id=f"E1:data:{rel}:{lid}",
                    path=rel,
                    line=1,
                    count=len(hits),
                    message=(
                        f"3–5 岁低龄课程 {lid} 包含 {len(hits)} 处国际音标（示例：{samples}），"
                        "违反低龄段禁国际音标规范"
                    ),
                    details={"lesson_id": lid, "samples": samples},
                )
            )

    tpl_path = root / "templates_src" / "english_phonics_lab.src.html"
    if tpl_path.is_file():
        src = tpl_path.read_text("utf-8")
        # 若模板已实现低龄/K 段显式隐藏 IPA 逻辑（如 hideIpa / showIpa / preschool / k34 分支控制 .ls-ipa）则通过
        has_ipa_render = bool(re.search(r"ls-ipa|c\.ipa", src))
        has_early_age_guard = bool(
            re.search(
                r"(?:hideIpa|hide_ipa|showIpa|show_ipa|isEarlyAge|isPreschool|preschool_3_4|preschool_4_5|k34|k45)",
                src,
                re.I,
            )
        )
        if has_ipa_render and not has_early_age_guard:
            m = re.search(r"ls-ipa", src)
            findings.append(
                Finding(
                    rule="E1_NO_EARLY_AGE_IPA",
                    debt_id="E1:template:templates_src/english_phonics_lab.src.html:missing_early_age_ipa_guard",
                    path="templates_src/english_phonics_lab.src.html",
                    line=_line_no(src, m.start()) if m else 1,
                    count=1,
                    message=(
                        "english_phonics_lab.src.html 无条件渲染 c.ipa（.ls-ipa），"
                        "缺少面向 3–5 岁低龄段的隐藏国际音标守卫"
                    ),
                )
            )
    return findings


def _text_spoils_count(text: str, answer: int) -> str | None:
    """检查数数类文案是否直接泄露了本关正确答案数字。"""
    if not text or answer <= 0:
        return None
    if MATH_OPERATION_EXEMPT_RE.search(text):
        return None
    num_tokens = [str(answer)] + list(INT_TO_CN_NUMS.get(answer, ()))
    token_alt = "|".join(re.escape(t) for t in num_tokens)
    pat = re.compile(
        rf"(?:藏了|共有|一共有|一共|桌上有|这里有|画面里有|图里有|有)\s*(?:{token_alt})\s*{SPOILER_UNIT_CLASS}"
    )
    m = pat.search(text)
    return m.group(0) if m else None


def check_e2_no_answer_spoiler(root: Path) -> list[Finding]:
    """E2：数数与答题类课程题干/字幕严禁直接剧透答案。"""
    findings: list[Finding] = []
    for rel, _, lesson in iter_all_lessons(root):
        tpl = str(lesson.get("template") or "")
        if tpl not in {"stage_count", "count_bond", "visual_count"}:
            continue
        lid = str(lesson.get("id") or "")
        args = lesson.get("args") if isinstance(lesson.get("args"), dict) else {}
        subtitle = str(lesson.get("subtitle") or "")

        # 顶层单题 count（如 stage_count）
        top_count = args.get("count")
        if isinstance(top_count, int):
            hit = _text_spoils_count(subtitle, top_count)
            if hit:
                findings.append(
                    Finding(
                        rule="E2_NO_ANSWER_SPOILER",
                        debt_id=f"E2:subtitle:{rel}:{lid}",
                        path=rel,
                        line=1,
                        count=1,
                        message=(
                            f"课程 {lid}（{tpl}）字幕直接剧透正确答案 {top_count}："
                            f"命中片段 {hit!r}（subtitle={subtitle!r}）"
                        ),
                        details={"lesson_id": lid, "answer": top_count, "match": hit},
                    )
                )

        # 多回合 rounds / questions
        for idx, rd in enumerate(args.get("rounds") or args.get("questions") or [], start=1):
            if not isinstance(rd, dict):
                continue
            rd_type = str(rd.get("type") or "")
            if rd_type in {"bond", "split", "add", "sub", "compare"}:
                continue
            ans = rd.get("count")
            if not isinstance(ans, int):
                ans = rd.get("answer")
            if not isinstance(ans, int):
                continue
            prompt = str(rd.get("prompt") or "")
            hit = _text_spoils_count(prompt, ans)
            if hit:
                findings.append(
                    Finding(
                        rule="E2_NO_ANSWER_SPOILER",
                        debt_id=f"E2:round:{rel}:{lid}:r{idx}",
                        path=rel,
                        line=1,
                        count=1,
                        message=(
                            f"课程 {lid} 第 {idx} 题（{tpl}）题干直接剧透正确答案 {ans}："
                            f"命中片段 {hit!r}（prompt={prompt!r}）"
                        ),
                        details={"lesson_id": lid, "round": idx, "answer": ans, "match": hit},
                    )
                )
    return findings


def check_e3_block_maze_hint_consistency(root: Path) -> list[Finding]:
    """E3：block_maze 模板与全仓关卡文案必须与本关实际可用积木（allow）一致。"""
    findings: list[Finding] = []

    # 1. 模板层检查：若 else if (lv.parBlocks) 直接提“重复”积木却未检查 lv.allow 含 repeat，则报出
    bm_path = root / "templates_src" / "block_maze.src.html"
    if bm_path.is_file():
        src = bm_path.read_text("utf-8")
        # 查找含“用“重复”积木”或“重复”积木的 parBlocks 分支
        for m in re.finditer(r"else\s+if\s*\(([^)]*parBlocks[^)]*)\)\s*tipTxt\s*=\s*([^\n;]+);", src):
            cond = m.group(1)
            body = m.group(2)
            if "重复" in body:
                guards_repeat = bool(
                    re.search(r"allow.*repeat|allowNestedRepeat|hasRepeat", cond)
                )
                if not guards_repeat:
                    findings.append(
                        Finding(
                            rule="E3_BLOCK_MAZE_HINT_CONSISTENCY",
                            debt_id="E3:template:templates_src/block_maze.src.html:par_blocks_mentions_repeat_without_allow_check",
                            path="templates_src/block_maze.src.html",
                            line=_line_no(src, m.start()),
                            count=1,
                            message=(
                                "block_maze.src.html 的 parBlocks 提示分支未检查 lv.allow 含 repeat "
                                f"即输出“重复”积木文案（条件：{cond.strip()}）"
                            ),
                        )
                    )

    # 2. 课程数据层检查：全仓 block_maze 关卡的 prompt / hint 中提及的积木必须在 lv.allow 中存在
    for rel, _, lesson in iter_all_lessons(root):
        if lesson.get("template") != "block_maze":
            continue
        lid = str(lesson.get("id") or "")
        args = lesson.get("args") if isinstance(lesson.get("args"), dict) else {}
        levels = args.get("levels") or []
        for idx, lv in enumerate(levels, start=1):
            if not isinstance(lv, dict):
                continue
            allow = [str(b).strip() for b in (lv.get("allow") or []) if str(b).strip()]
            if not allow:
                continue
            text = f"{lv.get('prompt') or ''} {lv.get('hint') or ''}".strip()
            if not text:
                continue
            for kw, req_blocks in BLOCK_MAZE_KEYWORD_REQUIREMENTS:
                if kw not in text:
                    continue
                if not any(any(rb == a or rb in a for rb in req_blocks) for a in allow):
                    findings.append(
                        Finding(
                            rule="E3_BLOCK_MAZE_HINT_CONSISTENCY",
                            debt_id=f"E3:data:{rel}:{lid}:L{idx}:{kw}",
                            path=rel,
                            line=1,
                            count=1,
                            message=(
                                f"block_maze 关卡 {lid} L{idx} 文案提及「{kw}」，但本关可用积木 allow={allow} "
                                f"不包含 {list(req_blocks)}"
                            ),
                            details={"lesson_id": lid, "level": idx, "keyword": kw, "allow": allow},
                        )
                    )
    return findings


def check_e4_srcdoc_font_cors_and_401_guard(root: Path) -> list[Finding]:
    """E4：零债务守卫 #912 修复（srcdoc 字体剥离防 CORS、/fonts/* 头与 MIME、401 退避）。"""
    findings: list[Finding] = []

    # 1. backend/app/main.py 必须对 /fonts/* 下发 CORS / CORP / font/woff2 MIME
    main_py = root / "backend" / "app" / "main.py"
    if main_py.is_file():
        src = main_py.read_text("utf-8")
        checks = [
            ("font_mime_woff2", r"font/woff2", "缺少 font/woff2 显式 MIME 声明"),
            ("font_acao", r"Access-Control-Allow-Origin", "缺少 /fonts/* Access-Control-Allow-Origin 头"),
            ("font_corp", r"Cross-Origin-Resource-Policy[\"']?\s*[:=]\s*[\"']cross-origin[\"']", "缺少 /fonts/* Cross-Origin-Resource-Policy: cross-origin 头"),
            ("font_methods", r"Access-Control-Allow-Methods", "缺少 /fonts/* Access-Control-Allow-Methods 头"),
        ]
        for key, pat, desc in checks:
            if not re.search(pat, src):
                findings.append(
                    Finding(
                        rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                        debt_id=f"E4:backend:main.py:{key}",
                        path="backend/app/main.py",
                        line=1,
                        count=1,
                        message=f"backend/app/main.py {desc}（#912-1 字体 CORS 防线退化）",
                    )
                )

    # 2. frontend/js/stage.js 必须在 buildTemplateDocument() 中无条件剥离 /fonts/ @font-face，且不得有永久 fontEmbedDisabled
    stage_js = root / "frontend" / "js" / "stage.js"
    if stage_js.is_file():
        src = stage_js.read_text("utf-8")
        if re.search(r"\bfontEmbedDisabled\s*=\s*true\b", src):
            m = re.search(r"\bfontEmbedDisabled\s*=\s*true\b", src)
            findings.append(
                Finding(
                    rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                    debt_id="E4:frontend:stage.js:permanent_font_embed_disabled",
                    path="frontend/js/stage.js",
                    line=_line_no(src, m.start()) if m else 1,
                    count=1,
                    message="stage.js 出现永久锁死 fontEmbedDisabled = true（#912-1 冷却恢复机制退化）",
                )
            )
        fn_m = re.search(r"export\s+function\s+buildTemplateDocument\b([\s\S]{0,1600})", src)
        if fn_m:
            body = fn_m.group(1)
            strip_m = re.search(r"html\s*=\s*html\.replace\(\s*/@font-face[^;]*fonts[^;]*;", body)
            if not strip_m:
                findings.append(
                    Finding(
                        rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                        debt_id="E4:frontend:stage.js:missing_srcdoc_font_strip",
                        path="frontend/js/stage.js",
                        line=_line_no(src, fn_m.start()),
                        count=1,
                        message="stage.js buildTemplateDocument() 缺少剥离远程 /fonts/ @font-face 的防 CORS 守卫",
                    )
                )
            else:
                # 严禁将剥离逻辑包裹在 `if (fontUri)` 条件内（否则冷启动超时时会放行远程 /fonts/ 触发 CORS 报错）
                before = body[: strip_m.start()]
                if re.search(r"if\s*\(\s*fontUri\s*\)\s*\{?\s*$", before.strip()):
                    findings.append(
                        Finding(
                            rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                            debt_id="E4:frontend:stage.js:conditional_srcdoc_font_strip",
                            path="frontend/js/stage.js",
                            line=_line_no(src, fn_m.start() + strip_m.start()),
                            count=1,
                            message="stage.js buildTemplateDocument() 仅在 if (fontUri) 内剥离 /fonts/ @font-face，超时降级时将复发 srcdoc CORS 报错",
                        )
                    )

    # 3. templates_src/*.src.html 严禁直连外部字体 CDN 或用 <link> 加载 /fonts/
    tpl_dir = root / "templates_src"
    if tpl_dir.is_dir():
        for tf in sorted(tpl_dir.glob("*.src.html")):
            tsrc = tf.read_text("utf-8")
            rel = _rel(root, tf)
            for pat, tag, desc in (
                (r"fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net[^\s\"']*font", "external_font_cdn", "禁止模板直连外部字体 CDN"),
                (r"<link[^>]+href=[\"'][^\"']*\/fonts\/", "raw_font_link", "禁止模板使用 <link> 直接引用 /fonts/（在 srcdoc 中会被判 CORS）"),
            ):
                m = re.search(pat, tsrc, re.I)
                if m:
                    findings.append(
                        Finding(
                            rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                            debt_id=f"E4:template:{rel}:{tag}",
                            path=rel,
                            line=_line_no(tsrc, m.start()),
                            count=1,
                            message=f"{rel} {desc}",
                        )
                    )

    # 4. 前端 401 会话过期停轮询契约不可退化（#912-3）
    app_js = root / "frontend" / "app.js"
    if app_js.is_file():
        asrc = app_js.read_text("utf-8")
        for key, pat, desc in (
            ("handleAuthExpired", r"function\s+handleAuthExpired\b", "缺少 handleAuthExpired 统一 401 熔断器"),
            ("session_expired_401", r"session_expired_401", "缺少 401 结构化诊断日志 session_expired_401"),
            ("auth_expired_banner", r"authExpiredBanner", "缺少 401 温和刷新提示条引用"),
        ):
            if not re.search(pat, asrc):
                findings.append(
                    Finding(
                        rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                        debt_id=f"E4:frontend:app.js:{key}",
                        path="frontend/app.js",
                        line=1,
                        count=1,
                        message=f"frontend/app.js {desc}（#912-3 401 轮询熔断防线退化）",
                    )
                )
    api_js = root / "frontend" / "js" / "api.js"
    if api_js.is_file():
        apisrc = api_js.read_text("utf-8")
        if not re.search(r"status\s*===\s*401", apisrc):
            findings.append(
                Finding(
                    rule="E4_SRCDOC_FONT_CORS_AND_401_GUARD",
                    debt_id="E4:frontend:api.js:missing_401_hook",
                    path="frontend/js/api.js",
                    line=1,
                    count=1,
                    message="frontend/js/api.js 缺少 HTTP 401 回调拦截（#912-3 防线退化）",
                )
            )
    return findings


def check_e5_mobile_viewport_css_and_clip_static(root: Path) -> list[Finding]:
    """E5：手机 390px 视口防水平溢出与元素裁切静态守卫。"""
    findings: list[Finding] = []

    # 1. frontend/styles.css 手机端 @media (max-width: 640px) 中 .brand-kid 严禁硬编码固定 px max-width 越界裁切（#912-2）
    styles_css = root / "frontend" / "styles.css"
    if styles_css.is_file():
        css = styles_css.read_text("utf-8")
        m_640 = re.search(r"@media\s*\(\s*max-width\s*:\s*640px\s*\)\s*\{([\s\S]*)", css)
        if m_640:
            block = m_640.group(1)
            bk_m = re.search(r"\.brand-kid\s*\{([^}]*)\}", block)
            if bk_m and re.search(r"max-width\s*:\s*\d+px", bk_m.group(1)):
                findings.append(
                    Finding(
                        rule="E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC",
                        debt_id="E5:css:frontend/styles.css:brand_kid_fixed_px_max_width",
                        path="frontend/styles.css",
                        line=_line_no(css, m_640.start() + bk_m.start()),
                        count=1,
                        message="frontend/styles.css 640px 手机媒体查询中 .brand-kid 使用固定 px max-width，102 星场景将复发文字贴边裁切（#912-2）",
                    )
                )

    # 2. templates_src/*.src.html 移动端 @media 下严禁对紧凑字口袋/多按钮条使用 flex-wrap:nowrap + overflow-x:auto（造成无提示裁切）
    tpl_dir = root / "templates_src"
    if tpl_dir.is_dir():
        for tf in sorted(tpl_dir.glob("*.src.html")):
            src = tf.read_text("utf-8")
            rel = _rel(root, tf)
            for media_m in re.finditer(r"@media\s*\(\s*max-width\s*:\s*(?:720|640|600|540|480)px\s*\)\s*\{", src):
                # 提取该 @media 块（用简单花括号计数）
                start_idx = media_m.end()
                depth = 1
                pos = start_idx
                while pos < len(src) and depth > 0:
                    if src[pos] == "{":
                        depth += 1
                    elif src[pos] == "}":
                        depth -= 1
                    pos += 1
                media_body = src[start_idx : pos - 1]
                for rule_m in re.finditer(r"([^{}\n]+)\{([^}]+)\}", media_body):
                    sel = rule_m.group(1).strip()
                    decls = rule_m.group(2)
                    if (
                        re.search(r"flex-wrap\s*:\s*nowrap", decls)
                        and re.search(r"overflow-x\s*:\s*(?:auto|scroll)", decls)
                    ):
                        norm_sel = re.sub(r"[^a-zA-Z0-9_]+", "_", sel).strip("_") or "selector"
                        if rel == "templates_src/hanzi_grade.src.html" and "hg-pocket" in sel:
                            debt_id = "E5:css:templates_src/hanzi_grade.src.html:hg_pocket_nowrap_overflow"
                        else:
                            debt_id = f"E5:css:{rel}:{norm_sel}_nowrap_overflow"
                        findings.append(
                            Finding(
                                rule="E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC",
                                debt_id=debt_id,
                                path=rel,
                                line=_line_no(src, start_idx + rule_m.start()),
                                count=1,
                                message=(
                                    f"{rel} 手机端 @media 中选择器 {sel!r} 设了 flex-wrap:nowrap + overflow-x:auto，"
                                    "窄屏 390px 下尾部按钮易被右边界硬裁切且无换行（#922 BUG-03 同类风险）"
                                ),
                            )
                        )

    # 3. frontend/js/lesson-drawer.js pack-switcher 居中滚动导致左侧 Tab 半截裁切（#922 BUG-06）
    drawer_js = root / "frontend" / "js" / "lesson-drawer.js"
    if drawer_js.is_file():
        dsrc = drawer_js.read_text("utf-8")
        fn_m = re.search(r"function\s+scrollActivePackTabIntoView\s*\([^)]*\)\s*\{([\s\S]{0,600})\}", dsrc)
        if fn_m:
            body = fn_m.group(1)
            # 若仍使用无条件居中公式 `activeTab.offsetLeft - (sw.clientWidth - activeTab.offsetWidth) / 2` 且未对齐首/整卡左边界
            if re.search(r"activeTab\.offsetLeft\s*-\s*\(\s*sw\.clientWidth\s*-\s*activeTab\.offsetWidth\s*\)\s*/\s*2", body):
                findings.append(
                    Finding(
                        rule="E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC",
                        debt_id="E5:js:frontend/js/lesson-drawer.js:pack_switcher_center_clips_left_tab",
                        path="frontend/js/lesson-drawer.js",
                        line=_line_no(dsrc, fn_m.start()),
                        count=1,
                        message=(
                            "lesson-drawer.js scrollActivePackTabIntoView() 无条件将激活 Tab 居中，"
                            "会把左侧相邻课程包 Tab 推出左边界造成半截裁切（#922 BUG-06）"
                        ),
                    )
                )
    return findings


def check_e6_template_interaction_safety(root: Path) -> list[Finding]:
    """E6：已知交互误触与首页引导文案一致性静态守卫。"""
    findings: list[Finding] = []

    # 1. life_math_studio.src.html lab_roll_stack：点击图形卡片不得同时触发实验与勾选反转（#922 BUG-05）
    lm_path = root / "templates_src" / "life_math_studio.src.html"
    if lm_path.is_file():
        src = lm_path.read_text("utf-8")
        sec_m = re.search(r'if\s*\(\s*round\.type\s*===\s*"lab_roll_stack"\s*\)([\s\S]{0,4500})', src)
        if sec_m:
            sec = sec_m.group(1)
            click_m = re.search(
                r'card\.addEventListener\(\s*"click"\s*,\s*function\s*\(\)\s*\{([\s\S]{0,600})\}\s*\)',
                sec,
            )
            if click_m:
                cbody = click_m.group(1)
                if "picked[sh] = !picked[sh]" in cbody and "runExperiment(sh)" in cbody:
                    findings.append(
                        Finding(
                            rule="E6_TEMPLATE_INTERACTION_SAFETY",
                            debt_id="E6:template:templates_src/life_math_studio.src.html:shapes3d_experiment_pick_coupled",
                            path="templates_src/life_math_studio.src.html",
                            line=_line_no(src, sec_m.start() + click_m.start()),
                            count=1,
                            message=(
                                "life_math_studio.src.html lab_roll_stack 的 shape-card 点击同时执行 "
                                "picked[sh] = !picked[sh] 与 runExperiment(sh)，孩子做斜坡实验会被误判勾选答案（#922 BUG-05）"
                            ),
                        )
                    )

    # 2. frontend/app.js 首页已有 getQuickPlayItems 推荐卡时，欢迎语不应仍仅叫孩子“点一点右上角的「选课」”（#922 BUG-06）
    app_js = root / "frontend" / "app.js"
    if app_js.is_file():
        asrc = app_js.read_text("utf-8")
        has_quick_play = "getQuickPlayItems" in asrc
        wel_m = re.search(r"function\s+showWelcomeCompanion\s*\([^)]*\)\s*\{([\s\S]{0,600})\}", asrc)
        if has_quick_play and wel_m and "点一点右上角的「选课」" in wel_m.group(1):
            findings.append(
                Finding(
                    rule="E6_TEMPLATE_INTERACTION_SAFETY",
                    debt_id="E6:frontend:frontend/app.js:welcome_caption_contradicts_quick_play",
                    path="frontend/app.js",
                    line=_line_no(asrc, wel_m.start()),
                    count=1,
                    message=(
                        "frontend/app.js 首页已提供快速开玩推荐卡，但 showWelcomeCompanion() "
                        "仍仅提示“点一点右上角的「选课」”，造成首屏指引矛盾（#922 BUG-06）"
                    ),
                )
            )
    return findings


RULE_RUNNERS = {
    "E1_NO_EARLY_AGE_IPA": check_e1_no_early_age_ipa,
    "E2_NO_ANSWER_SPOILER": check_e2_no_answer_spoiler,
    "E3_BLOCK_MAZE_HINT_CONSISTENCY": check_e3_block_maze_hint_consistency,
    "E4_SRCDOC_FONT_CORS_AND_401_GUARD": check_e4_srcdoc_font_cors_and_401_guard,
    "E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC": check_e5_mobile_viewport_css_and_clip_static,
    "E6_TEMPLATE_INTERACTION_SAFETY": check_e6_template_interaction_safety,
}


def load_baseline(baseline_path: Path | None) -> dict[str, dict[str, dict[str, Any]]]:
    """加载基线债表，返回 rule -> debt_id -> entry 映射。"""
    if baseline_path is None or not baseline_path.is_file():
        return {}
    raw = json.loads(baseline_path.read_text("utf-8"))
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for rule, entries in (raw.get("rules") or {}).items():
        out[rule] = {}
        for entry in entries or []:
            did = str(entry["id"])
            out[rule][did] = entry
    return out


def evaluate_guardrails(
    root: Path = REPO_ROOT,
    *,
    baseline_path: Path | None = DEFAULT_BASELINE,
    strict_no_debt: bool = False,
    rules: tuple[str, ...] | list[str] = ALL_RULES,
) -> dict[str, Any]:
    """执行指定规则并对照基线分类为 blocking_failures / tracked_debts / retired_debts。"""
    selected = [r for r in rules if r in RULE_RUNNERS]
    baseline = {} if strict_no_debt else load_baseline(baseline_path)

    all_findings: list[Finding] = []
    for rule in selected:
        all_findings.extend(RULE_RUNNERS[rule](root))

    blocking: list[dict[str, Any]] = []
    tracked: list[dict[str, Any]] = []
    seen_debt_ids: set[str] = set()

    for f in all_findings:
        seen_debt_ids.add(f.debt_id)
        item = asdict(f)
        if strict_no_debt:
            item["status"] = "strict_violation"
            blocking.append(item)
            continue
        allowed = (baseline.get(f.rule) or {}).get(f.debt_id)
        if allowed is None:
            item["status"] = "new_violation"
            blocking.append(item)
        else:
            max_cnt = int(allowed.get("max_count", 1))
            if f.count > max_cnt:
                item["status"] = "debt_expanded"
                item["baseline_max_count"] = max_cnt
                blocking.append(item)
            else:
                item["status"] = "tracked_debt"
                item["baseline_max_count"] = max_cnt
                item["owner_goal"] = allowed.get("owner_goal", "")
                tracked.append(item)

    retired: list[dict[str, Any]] = []
    for rule in selected:
        for did, entry in (baseline.get(rule) or {}).items():
            if did not in seen_debt_ids:
                retired.append(
                    {
                        "rule": rule,
                        "debt_id": did,
                        "owner_goal": entry.get("owner_goal", ""),
                        "reason": entry.get("reason", ""),
                    }
                )

    per_rule: dict[str, dict[str, int]] = {}
    for rule in selected:
        per_rule[rule] = {
            "blocking": sum(1 for x in blocking if x["rule"] == rule),
            "tracked_debt": sum(1 for x in tracked if x["rule"] == rule),
            "retired_debt": sum(1 for x in retired if x["rule"] == rule),
        }

    return {
        "ok": len(blocking) == 0,
        "strict_no_debt": strict_no_debt,
        "root": str(root.resolve()),
        "rules_checked": selected,
        "summary": {
            "blocking_count": len(blocking),
            "tracked_debt_count": len(tracked),
            "tracked_debt_items_total": sum(int(x.get("count", 1)) for x in tracked),
            "retired_debt_count": len(retired),
        },
        "per_rule": per_rule,
        "blocking": blocking,
        "tracked_debt": tracked,
        "retired_debt": retired,
    }


def _print_human(report: dict[str, Any]) -> None:
    mode = "STRICT (--strict-no-debt)" if report["strict_no_debt"] else "BASELINE (不扩张模式)"
    s = report["summary"]
    status = "PASS" if report["ok"] else "FAIL"
    print(f"[experience-quality-guardrails] {status} | mode={mode}")
    print(
        f"  blocking={s['blocking_count']} | tracked_debt={s['tracked_debt_count']} "
        f"(items={s['tracked_debt_items_total']}) | retired_debt={s['retired_debt_count']}"
    )
    for rule, counts in report["per_rule"].items():
        print(
            f"  - {rule}: blocking={counts['blocking']}, "
            f"tracked_debt={counts['tracked_debt']}, retired_debt={counts['retired_debt']}"
        )
    if report["blocking"]:
        print("\n[BLOCKING VIOLATIONS]")
        for item in report["blocking"]:
            print(
                f"  ✗ [{item['rule']}] ({item['status']}) {item['path']}:{item['line']} "
                f"id={item['debt_id']} count={item['count']} -> {item['message']}"
            )
    if report["tracked_debt"]:
        print("\n[TRACKED IN-FLIGHT DEBT (non-blocking in baseline mode)]")
        for item in report["tracked_debt"]:
            print(
                f"  • [{item['rule']}] ({item.get('owner_goal', '')}) {item['path']}:{item['line']} "
                f"id={item['debt_id']} count={item['count']}/{item.get('baseline_max_count')} -> {item['message']}"
            )
    if report["retired_debt"]:
        print("\n[RETIRED DEBT (已清零，可在基线中删除并切 --strict-no-debt)]")
        for item in report["retired_debt"]:
            print(f"  ✓ [{item['rule']}] {item['debt_id']} ({item.get('owner_goal', '')})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="小小AI启蒙岛体验质量静态/结构防复发守卫（默认基线不扩张 + --strict-no-debt 锁死零债务）"
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="待检查仓库根目录")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="已知债务基线 JSON 路径")
    parser.add_argument(
        "--strict-no-debt",
        action="store_true",
        help="严格零债务模式：忽略基线债表，任何规则命中即返回非 0",
    )
    parser.add_argument(
        "--rules",
        type=str,
        default="",
        help="仅运行逗号分隔的规则子集（默认全部 E1..E6）",
    )
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结构化结果")
    args = parser.parse_args(argv)

    rules = tuple(r.strip() for r in args.rules.split(",") if r.strip()) if args.rules else ALL_RULES
    unknown = [r for r in rules if r not in RULE_RUNNERS]
    if unknown:
        print(f"Unknown rules: {unknown}. Valid: {list(ALL_RULES)}", file=sys.stderr)
        return 2

    report = evaluate_guardrails(
        root=args.root,
        baseline_path=args.baseline,
        strict_no_debt=args.strict_no_debt,
        rules=rules,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
