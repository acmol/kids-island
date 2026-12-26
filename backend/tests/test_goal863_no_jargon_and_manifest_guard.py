"""目标 #863 自动化单测守卫：全站面向用户文案零技术黑话 + 防丢权 + system_prompt 三处一致。"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from tools.build_site_zip import (
    REQUIRED_PERMISSIONS,
    REQUIRED_PLATFORM_SCOPES,
    build_manifest,
    write_zip,
)
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:test-goal863"

# 严禁在任何面向用户的界面文案/字符串字面量中回归的技术黑话
FORBIDDEN_USER_JARGON = [
    "智能语音协调中",
    "协调中",
    "同路平台 SDK",
    "Permissions-Policy",
    "待平台 #699",
    "目标 #699",
    "（0帧）",
    "（403）",
    "（502）",
    "HTTP 403",
    "音频引擎",
]

# 仅提取引号中的字符串字面量（跳过单行/多行注释与纯标识符），避免误伤技术注释和变量名
_STRING_LITERAL_RE = re.compile(r'("([^"\\]|\\.)*"|\'([^\'\\]|\\.)*\'|`([^`\\]|\\.)*`)')
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)


def _strip_js_comments(src: str) -> str:
    no_block = _BLOCK_COMMENT_RE.sub("", src)
    return _LINE_COMMENT_RE.sub(r"\1", no_block)


def _extract_user_facing_segments(path: Path) -> list[tuple[int, str]]:
    text = path.read_text("utf-8")
    if path.suffix == ".html":
        # HTML 文件检查完整正文（剔除 HTML 注释与 script 注释）
        cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        cleaned = _strip_js_comments(cleaned)
        return [(idx + 1, line) for idx, line in enumerate(cleaned.splitlines())]

    cleaned = _strip_js_comments(text)
    out: list[tuple[int, str]] = []
    for idx, line in enumerate(cleaned.splitlines(), start=1):
        for m in _STRING_LITERAL_RE.finditer(line):
            lit = m.group(0)
            # 跳过 console 日志标签行，只检面向用户文案字面量
            if "console." in line and "[kids-island]" in line:
                continue
            out.append((idx, lit))
    return out


def test_goal863_no_technical_jargon_in_user_facing_frontend_and_templates():
    """全局守卫：frontend/ 与 templates_src/ 中严禁出现“智能语音协调中”等技术黑话。"""
    targets: list[Path] = [
        REPO_ROOT / "frontend" / "index.html",
        REPO_ROOT / "frontend" / "app.js",
        REPO_ROOT / "templates_src" / "speak_quest.src.html",
        REPO_ROOT / "templates" / "speak_quest.html",
    ]
    for p in sorted((REPO_ROOT / "frontend" / "js").glob("*.js")):
        # assistant-status.js 内部声明了用于清洗底层黑话的正则黑名单，跳过正则定义本身
        if p.name == "assistant-status.js":
            continue
        targets.append(p)

    violations: list[str] = []
    for path in targets:
        assert path.exists(), f"缺少受检文件: {path}"
        for lineno, seg in _extract_user_facing_segments(path):
            for bad in FORBIDDEN_USER_JARGON:
                if bad in seg:
                    rel = path.relative_to(REPO_ROOT)
                    violations.append(f"{rel}:{lineno} 命中禁用技术黑话 {bad!r} -> {seg[:120]}")

    assert not violations, "发现面向用户的技术黑话回归：\n" + "\n".join(violations)


def test_goal863_index_html_contains_anti_stall_status_and_fallback_hooks():
    """index.html 必须包含防哑火状态胶囊、音量波纹、用户回显、人话诊断面板与快捷兜底按钮。"""
    html = (REPO_ROOT / "frontend" / "index.html").read_text("utf-8")
    required_testids = [
        "assistant-status-pill",
        "assistant-status-label",
        "mic-level-meter",
        "quick-wake-btn",
        "user-echo",
        "assistant-diag-panel",
        "diag-wake-btn",
        "diag-open-talk-btn",
        "talk-wake-btn",
        "quick-next-level",
        "quick-read-again",
        "quick-give-hint",
        # 目标 #939 P2-3：移除 #talk-quick 重复的 quick-wake-assistant，仅保留顶部 talk-wake-btn
        "talk-input",
        "talk-send",
    ]
    for tid in required_testids:
        assert f'data-testid="{tid}"' in html, f"index.html 缺少 data-testid={tid!r}"


def test_goal863_manifest_permissions_and_system_prompt_triple_consistency():
    """严守 len(system_prompt) <= 4000 三处字节一致、4 permissions + 4 platform_scopes 零丢失。"""
    site_doc = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    built = build_manifest(image=TEST_IMAGE)

    p_agent = site_doc["agent"]["system_prompt"]
    p_site_agent = site_doc["site_agent"]["system_prompt"]
    p_built = built["agent"]["system_prompt"]
    p_built_site = built["site_agent"]["system_prompt"]

    assert len(p_agent) <= 4000, f"system_prompt 超长: {len(p_agent)}"
    assert p_agent == p_site_agent == p_built == p_built_site, "system_prompt 三处字节不一致"

    assert set(REQUIRED_PERMISSIONS) == set(site_doc.get("permissions") or [])
    scopes = [x.get("scope") for x in (site_doc.get("platform_scopes") or []) if isinstance(x, dict)]
    assert set(REQUIRED_PLATFORM_SCOPES) == set(scopes)

    with tempfile.TemporaryDirectory(prefix="kids-863-zip-") as td:
        zpath = write_zip(built, Path(td) / "site.zip")
        rep = verify_zip_bundle(zpath)
        assert rep["ok"] is True, rep
