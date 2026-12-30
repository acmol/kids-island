#!/usr/bin/env python3
"""目标 #1053 家长看板零工程黑话与全量 skill_tag 中文覆盖静态守卫（零容忍硬门禁）。

防复发覆盖（对应 #1048 v92 巡检 F3 与 F5）：
1. `P1_PARENT_JARGON_ZERO`:
   扫描 `frontend/js/parent-report.js` 与 `frontend/index.html` 家长看板区域中用户可见字符串，
   严禁出现工程黑话与裸露内部标识符：
   `本站数据库`、`AI 导演`、`冷启动`、`skill_tag`、`add_within_`、`profile.md` / `profile_1.md`、
   `keep_score`、`JS 注入`、`ack 校验`、`四大领域`、`双池硬限额`、`细颗粒度`、`反水局`、`审计明细`、`审计流水`。
2. `P2_SKILL_TAG_CHINESE_COVERAGE`:
   校验 `backend/data/knowledge_catalog.json` 全部知识点 `skill_tag` 以及代码/测试常见扩展 `skill_tag`
   经 `backend.app.learning_memory.resolve_skill_label()` 映射后 100% 返回可读中文（含中文字符且不含英文下划线原串）。
3. `P3_PARENT_TAB_AND_SUNDAY_GRID_STRUCTURE`:
   校验 `frontend/js/parent-report.js` 存在 4 分组 Tab 结构、大纲覆盖度默认折叠 `<details>`、
   `#1054` 多孩档案预留扩展槽位 `data-parent-slot="profiles"`，以及周日卡采用自适应网格而非横向溢出裁切条。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@dataclass
class Finding:
    rule: str
    path: str
    line: int
    token: str
    message: str


# 用户可见文案严禁出现的工程黑话（匹配字符串字面量 / HTML 文本节点，跳过代码注释和 data-testid 属性）
FORBIDDEN_JARGON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("本站数据库", re.compile(r"本站数据库")),
    ("AI 导演", re.compile(r"AI\s*导演")),
    ("冷启动", re.compile(r"冷启动")),
    ("skill_tag", re.compile(r"skill_tag")),
    ("add_within_", re.compile(r"add_within_\d+")),
    ("profile.md", re.compile(r"profile(?:_\d+)?\.md")),
    ("keep_score", re.compile(r"keep_score")),
    ("JS 注入", re.compile(r"JS\s*注入")),
    ("ack 校验", re.compile(r"ack\s*校验")),
    ("四大领域", re.compile(r"四大领域")),
    ("双池硬限额", re.compile(r"双池硬限额")),
    ("细颗粒度", re.compile(r"细颗粒度")),
    ("反水局", re.compile(r"反水局")),
    ("审计明细", re.compile(r"审计明细")),
    ("审计流水", re.compile(r"审计流水")),
)

# 额外校验测试与代码里出现过的扩展 skill_tag
EXTRA_KNOWN_SKILL_TAGS: tuple[str, ...] = (
    "add_within_10",
    "add_within_20",
    "add_sub_within_10",
    "mul_div_intro",
    "count_within_5",
    "count_within_10",
    "pinyin_tones",
    "hanzi_sun_moon",
    "hanzi_demo",
    "oral_story",
    "maze_g3_cond_01",
    "maze_g3_cond_02",
    "w08_cap",
)

# 精确提取全部 JS 字符串字面量（单引号/双引号/反引号），跳过注释与 data-testid/api 路径
JS_TOKEN_RE = re.compile(
    r"""(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)|(?P<str>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)"""
)


def _iter_js_string_literals(src: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for m in JS_TOKEN_RE.finditer(src):
        lit = m.group("str")
        if not lit:
            continue
        # 去掉模板字符串里的 ${...} 代码插值，仅保留字面文本段
        literal_text = re.sub(r"\$\{[^}]*\}", "", lit)
        out.append((_line_no(src, m.start("str")), literal_text))
    return out


def _line_no(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def scan_parent_jargon(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    js_path = root / "frontend" / "js" / "parent-report.js"
    if not js_path.is_file():
        findings.append(Finding("P1_PARENT_JARGON_ZERO", "frontend/js/parent-report.js", 1, "missing", "缺少 parent-report.js"))
        return findings

    raw = js_path.read_text("utf-8")
    seen: set[tuple[int, str]] = set()

    for line, literal_text in _iter_js_string_literals(raw):
        # 跳过纯内部枚举/CSS/接口键名（例如 `"js_inject_keep_score"`），只检查面向用户展示的文案或明确黑话
        inner = literal_text[1:-1]
        if inner in ("js_inject_keep_score", "add_within_5", "add_within_10", "add_within_20", "add_sub_within_10", "add_sub_within_20"):
            continue
        for name, pat in FORBIDDEN_JARGON_PATTERNS:
            if pat.search(inner):
                key = (line, name)
                if key not in seen:
                    seen.add(key)
                    findings.append(
                        Finding(
                            rule="P1_PARENT_JARGON_ZERO",
                            path="frontend/js/parent-report.js",
                            line=line,
                            token=name,
                            message=f"家长看板用户可见文案存在工程黑话「{name}」: {literal_text[:80]}",
                        )
                    )

    # 检查 index.html 中 #parent-layer 区域文本
    html_path = root / "frontend" / "index.html"
    if html_path.is_file():
        html = html_path.read_text("utf-8")
        m_layer = re.search(r'<div id="parent-layer"[\s\S]*?<!-- 和波波说话', html)
        if m_layer:
            block = m_layer.group(0)
            base_off = m_layer.start()
            for name, pat in FORBIDDEN_JARGON_PATTERNS:
                for hm in pat.finditer(block):
                    findings.append(
                        Finding(
                            rule="P1_PARENT_JARGON_ZERO",
                            path="frontend/index.html",
                            line=_line_no(html, base_off + hm.start()),
                            token=name,
                            message=f"index.html 家长看板区域存在工程黑话「{name}」",
                        )
                    )

    return findings


def scan_skill_tag_chinese_coverage(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    cat_path = root / "backend" / "data" / "knowledge_catalog.json"
    if not cat_path.is_file():
        findings.append(Finding("P2_SKILL_TAG_CHINESE_COVERAGE", "backend/data/knowledge_catalog.json", 1, "missing", "缺少 knowledge_catalog.json"))
        return findings

    try:
        from backend.app import learning_memory
    except Exception as exc:
        findings.append(Finding("P2_SKILL_TAG_CHINESE_COVERAGE", "backend/app/learning_memory.py", 1, "import", f"无法导入 learning_memory: {exc}"))
        return findings

    resolver = getattr(learning_memory, "resolve_skill_label", None)
    if not callable(resolver):
        findings.append(
            Finding(
                rule="P2_SKILL_TAG_CHINESE_COVERAGE",
                path="backend/app/learning_memory.py",
                line=1,
                token="resolve_skill_label",
                message="backend/app/learning_memory.py 缺少全量中文映射函数 resolve_skill_label()",
            )
        )
        return findings

    cat = json.loads(cat_path.read_text("utf-8"))
    all_tags = sorted({kp["skill_tag"] for kp in cat.get("knowledge_points", []) if kp.get("skill_tag")} | set(EXTRA_KNOWN_SKILL_TAGS))
    for tag in all_tags:
        label = str(resolver(tag) or "").strip()
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", label))
        leaks_snake = bool(re.search(r"[a-z]+_[a-z0-9_]+", label))
        if not label or not has_cjk or label == tag or leaks_snake:
            findings.append(
                Finding(
                    rule="P2_SKILL_TAG_CHINESE_COVERAGE",
                    path="backend/app/learning_memory.py",
                    line=1,
                    token=tag,
                    message=f"skill_tag={tag!r} 映射结果 {label!r} 含英文下划线或缺少可读中文",
                )
            )
    return findings


def scan_parent_structure(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    js_path = root / "frontend" / "js" / "parent-report.js"
    if not js_path.is_file():
        return findings
    txt = js_path.read_text("utf-8")

    for testid in ("parent-tab-overview", "parent-tab-review", "parent-tab-growth", "parent-tab-settings"):
        if testid not in txt:
            findings.append(
                Finding(
                    rule="P3_PARENT_TAB_AND_SUNDAY_GRID_STRUCTURE",
                    path="frontend/js/parent-report.js",
                    line=1,
                    token=testid,
                    message=f"缺少分组 Tab 控件标识 {testid}",
                )
            )
    if 'data-testid": "coverage-fold-details"' not in txt and "'data-testid': 'coverage-fold-details'" not in txt:
        findings.append(
            Finding(
                rule="P3_PARENT_TAB_AND_SUNDAY_GRID_STRUCTURE",
                path="frontend/js/parent-report.js",
                line=1,
                token="coverage-fold-details",
                message="研发向「教学大纲与知识点覆盖度」必须默认折叠（缺 coverage-fold-details）",
            )
        )
    if 'data-parent-slot' not in txt:
        findings.append(
            Finding(
                rule="P3_PARENT_TAB_AND_SUNDAY_GRID_STRUCTURE",
                path="frontend/js/parent-report.js",
                line=1,
                token="data-parent-slot",
                message="缺少供并行任务 #1054 挂载多孩档案管理区的扩展槽位 data-parent-slot",
            )
        )
    if re.search(r"\.sunday-nav\s*\{[^}]*overflow-x\s*:\s*auto", txt):
        findings.append(
            Finding(
                rule="P3_PARENT_TAB_AND_SUNDAY_GRID_STRUCTURE",
                path="frontend/js/parent-report.js",
                line=1,
                token="sunday-nav-overflow",
                message=".sunday-nav 仍使用 overflow-x:auto 横向滑动条（易导致 W10 右缘硬裁切），应改为自适应网格",
            )
        )
    return findings


def run_all(root: Path = REPO_ROOT) -> list[Finding]:
    return [
        *scan_parent_jargon(root),
        *scan_skill_tag_chinese_coverage(root),
        *scan_parent_structure(root),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description="目标 #1053 家长看板零工程黑话与架构守卫")
    ap.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = ap.parse_args()
    findings = run_all(REPO_ROOT)
    if args.json:
        print(json.dumps({"ok": len(findings) == 0, "count": len(findings), "findings": [asdict(f) for f in findings]}, ensure_ascii=False, indent=2))
    else:
        if not findings:
            print("OK: 家长看板零工程黑话、全量 skill_tag 中文映射与分组 Tab/周日卡网格守卫全部通过 (0 findings)")
        else:
            print(f"FAIL: 发现 {len(findings)} 项家长看板守卫违规：")
            for f in findings:
                print(f"  [{f.rule}] {f.path}:{f.line} ({f.token}) - {f.message}")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
