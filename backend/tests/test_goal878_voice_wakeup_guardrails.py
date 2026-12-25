"""目标 #878 站点侧防复发护栏与跨仓契约回归单测（复盘 #707/#812/#837/#847）。

覆盖范围：
1. 全站 23 套模板（templates_src + templates）与 frontend/ 面向用户文案零技术黑话；
2. SupaiSdkBridge 与 VoiceCallClient 语音连接状态集合 100% 对齐（防止 user_speaking 契约漂移）；
3. tools/verify_site_release.py 线上完整快照守卫（permissions / platform_scopes / agent / dropped_* / tier=private / 匿名 302）；
4. 跨仓联调防踩坑文档与测试环境边界规范防退化校验。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from tools.build_site_zip import REQUIRED_PERMISSIONS, REQUIRED_PLATFORM_SCOPES
from tools.verify_site_release import verify_live_site_snapshot

REPO_ROOT = Path(__file__).resolve().parents[2]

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

_STRING_LITERAL_RE = re.compile(r'("([^"\\]|\\.)*"|\'([^\'\\]|\\.)*\'|`([^`\\]|\\.)*`)')
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)
_SET_LITERAL_RE_TMPL = r"const\s+{name}\s*=\s*new\s+Set\(\[(?P<body>[^\]]+)\]\)"


def _strip_js_comments(src: str) -> str:
    return _LINE_COMMENT_RE.sub(r"\1", _BLOCK_COMMENT_RE.sub("", src))


def _extract_js_set_strings(path: Path, const_name: str) -> set[str]:
    text = path.read_text("utf-8")
    m = re.search(_SET_LITERAL_RE_TMPL.format(name=re.escape(const_name)), text)
    assert m, f"在 {path.relative_to(REPO_ROOT)} 中未找到 {const_name}"
    return set(re.findall(r'"([^"]+)"|\'([^\']+)\'', m.group("body")) and [
        a or b for a, b in re.findall(r'"([^"]+)"|\'([^\']+)\'', m.group("body"))
    ])


def _extract_user_facing_segments(path: Path) -> list[tuple[int, str]]:
    text = path.read_text("utf-8")
    if path.suffix == ".html":
        cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        cleaned = _strip_js_comments(cleaned)
        return [(idx + 1, line) for idx, line in enumerate(cleaned.splitlines())]

    cleaned = _strip_js_comments(text)
    out: list[tuple[int, str]] = []
    for idx, line in enumerate(cleaned.splitlines(), start=1):
        if "console." in line and "[kids-island]" in line:
            continue
        for m in _STRING_LITERAL_RE.finditer(line):
            out.append((idx, m.group(0)))
    return out


def _healthy_live_site_snapshot() -> dict:
    return {
        "id": "c6a10e8f-ff03-465b-94ca-3adf9a3e682a",
        "label": "kids-island",
        "title": "小小AI启蒙岛",
        "status": "active",
        "permanent": True,
        "version": 49,
        "staged_version": None,
        "tier": "private",
        "paused": False,
        "taken_down": False,
        "approved": True,
        "pending_approval": [],
        "runtime_status": "running",
        "runtime_error": None,
        "permissions": list(REQUIRED_PERMISSIONS),
        "approved_permissions": list(REQUIRED_PERMISSIONS),
        "platform_scopes": list(REQUIRED_PLATFORM_SCOPES),
        "approved_platform_scopes": list(REQUIRED_PLATFORM_SCOPES),
        "has_agent": True,
        "agent": {
            "enabled": True,
            "voice_default_on": True,
            "has_system_prompt": True,
            "system_prompt_length": 3522,
        },
        "warnings": [],
        "dropped_permissions": [],
        "dropped_platform_scopes": [],
        "dropped_agent": False,
        "backend": {
            "image": "ghcr.io/acmol/kids-island-backend:fd44543ebcd74cb8680875176e19b1be641e70c5",
            "port": 8000,
            "health": "/healthz",
            "env": {
                "KIDS_DB": "/data/kids.db",
                "KIDS_ALLOW_LOCAL_OWNER": "0",
                "KIDS_AI_PROVIDER": "tonglu",
                "KIDS_AI_FALLBACK": "director",
            },
        },
    }


def _healthy_scopes_payload() -> dict:
    return {
        "scopes": [
            {"scope": s, "approved": True, "granted": True, "mode": "always"}
            for s in REQUIRED_PLATFORM_SCOPES
        ]
    }


def test_goal878_all_templates_and_frontend_zero_jargon():
    """全站无黑话门禁：覆盖 frontend/ 全文件与全部 templates_src/*.src.html。"""
    targets: list[Path] = [
        REPO_ROOT / "frontend" / "index.html",
        REPO_ROOT / "frontend" / "app.js",
        REPO_ROOT / "templates_src" / "kit.js",
    ]
    for p in sorted((REPO_ROOT / "frontend" / "js").glob("*.js")):
        if p.name == "assistant-status.js":
            continue
        targets.append(p)
    src_templates = sorted((REPO_ROOT / "templates_src").glob("*.src.html"))
    assert len(src_templates) >= 20, f"预期至少 20 套模板源码，实际 {len(src_templates)}"
    targets.extend(src_templates)

    violations: list[str] = []
    for path in targets:
        for lineno, seg in _extract_user_facing_segments(path):
            for bad in FORBIDDEN_USER_JARGON:
                if bad in seg:
                    rel = path.relative_to(REPO_ROOT)
                    violations.append(f"{rel}:{lineno} 命中技术黑话 {bad!r} -> {seg[:100]}")

    assert not violations, "全站无黑话门禁发现违规：\n" + "\n".join(violations)


def test_goal878_sdk_and_voice_call_connected_state_sets_strictly_aligned():
    """契约一致性门禁：supai-sdk-bridge.js 与 voice-call-client.js 的语音活跃态集合必须完全一致。"""
    bridge_set = _extract_js_set_strings(
        REPO_ROOT / "frontend" / "js" / "supai-sdk-bridge.js",
        "CONNECTED_VOICE_STATES",
    )
    client_set = _extract_js_set_strings(
        REPO_ROOT / "frontend" / "js" / "voice-call-client.js",
        "SDK_CONNECTED_STATES",
    )
    assert "user_speaking" in bridge_set and "user-speaking" in bridge_set
    assert bridge_set == client_set, (
        f"语音活跃态集合漂移！bridge={sorted(bridge_set)} vs client={sorted(client_set)}"
    )


def test_goal878_verify_live_site_snapshot_catches_drops_and_passes_healthy():
    """升级版线上快照守卫：校验权限、platform_scopes、agent、防丢权、私有态与匿名 302。"""
    ok_rep = verify_live_site_snapshot(
        _healthy_live_site_snapshot(),
        scopes_payload=_healthy_scopes_payload(),
        anon_http_status=302,
    )
    assert ok_rep["ok"] is True, ok_rep
    assert ok_rep["errors"] == []

    # 1. 丢失 voice:tts scope 必须判红
    dropped_scope = _healthy_live_site_snapshot()
    dropped_scope["approved_platform_scopes"] = ["profile:read", "tasks:read", "voice:asr"]
    rep1 = verify_live_site_snapshot(dropped_scope, anon_http_status=302)
    assert rep1["ok"] is False
    assert any("voice:tts" in e for e in rep1["errors"])

    # 2. 丢失常驻助手或关闭 voice_default_on 必须判红
    no_agent = _healthy_live_site_snapshot()
    no_agent["has_agent"] = False
    no_agent["agent"]["voice_default_on"] = False
    rep2 = verify_live_site_snapshot(no_agent, anon_http_status=302)
    assert rep2["ok"] is False
    assert any("agent" in e.lower() for e in rep2["errors"])

    # 3. 私有访问属性被误改或匿名返回 200 必须判红
    leaked_public = _healthy_live_site_snapshot()
    leaked_public["tier"] = "public"
    rep3 = verify_live_site_snapshot(leaked_public, anon_http_status=200)
    assert rep3["ok"] is False
    assert any("private" in e for e in rep3["errors"])
    assert any("302" in e for e in rep3["errors"])

    # 4. my_scopes 未授权（granted=False）或存在 dropped_permissions 必须判红
    ungranted_scopes = _healthy_scopes_payload()
    ungranted_scopes["scopes"][2]["granted"] = False
    dropped_perm = _healthy_live_site_snapshot()
    dropped_perm["dropped_permissions"] = ["microphone"]
    rep4 = verify_live_site_snapshot(dropped_perm, scopes_payload=ungranted_scopes, anon_http_status=302)
    assert rep4["ok"] is False
    assert any("dropped_permissions" in e for e in rep4["errors"])
    assert any("granted" in e or "voice:tts" in e for e in rep4["errors"])

    # 5. KIDS_DB 偏离 /data/kids.db 必须判红
    bad_db = _healthy_live_site_snapshot()
    bad_db["backend"]["env"]["KIDS_DB"] = "/tmp/ephemeral.db"
    rep5 = verify_live_site_snapshot(bad_db, anon_http_status=302)
    assert rep5["ok"] is False
    assert any("/data/kids.db" in e for e in rep5["errors"])


def test_goal878_verify_site_release_cli_supports_live_snapshot_and_anon_status(tmp_path):
    """CLI 集成验证：--site-json + --scopes-json + --anon-http-status 正反两面均准确生效。"""
    site_file = tmp_path / "site.json"
    scopes_file = tmp_path / "scopes.json"
    site_file.write_text(json.dumps(_healthy_live_site_snapshot(), ensure_ascii=False), encoding="utf-8")
    scopes_file.write_text(json.dumps(_healthy_scopes_payload(), ensure_ascii=False), encoding="utf-8")

    proc_ok = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "verify_site_release.py"),
            "--site-json",
            str(site_file),
            "--scopes-json",
            str(scopes_file),
            "--anon-http-status",
            "302",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr + proc_ok.stdout
    out_ok = json.loads(proc_ok.stdout)
    assert out_ok["ok"] is True

    proc_bad = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "verify_site_release.py"),
            "--site-json",
            str(site_file),
            "--anon-http-status",
            "200",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_bad.returncode != 0
    out_bad = json.loads(proc_bad.stdout)
    assert out_bad["ok"] is False


def test_goal878_cross_repo_guide_and_deploy_doc_guardrails():
    """文档门禁：跨仓联调规范已落盘，覆盖 4 次故障并严禁借用 test.simishu.ai / acquire_test_env / compat 剥权。"""
    guide = REPO_ROOT / "docs" / "voice-wakeup-cross-repo-guide.md"
    assert guide.exists(), "缺少跨仓联调防踩坑规范 docs/voice-wakeup-cross-repo-guide.md"
    text = guide.read_text("utf-8")
    for token in ("#707", "#812", "#837", "#847", "kids-island.tonglu.ai", "acquire_test_env", "test.simishu.ai", "--mode compat", "verify_site_release.py", "user_speaking"):
        assert token in text, f"跨仓规范文档缺少关键条目: {token}"

    deploy_doc = (REPO_ROOT / "docs" / "deploy-testenv.md").read_text("utf-8")
    assert "严禁" in deploy_doc and "acquire_test_env" in deploy_doc, (
        "docs/deploy-testenv.md 必须明确标注严禁对启蒙岛使用 acquire_test_env / test.simishu.ai"
    )
