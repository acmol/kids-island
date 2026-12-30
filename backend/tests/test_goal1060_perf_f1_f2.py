"""目标 #1060 (P1-F1 + P1-F2) 后端/静态契约单测与反向防回归守卫。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from tools.build_frontend import _compute_templates_hash, check_frontend_artifacts

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_f1_global_css_declares_only_shell_font_and_covers_home_glyphs():
    """P1-F1：首屏全局 CSS 严禁声明 kids-ui/kids-cjk 大切片；kids-shell.woff2 须覆盖首页核心字符且 ≤40KB。"""
    styles_css = (REPO_ROOT / "frontend" / "styles.css").read_text("utf-8")
    kids_font_css = (REPO_ROOT / "frontend" / "fonts" / "kids-font.css").read_text("utf-8")

    for name, css in (("frontend/styles.css", styles_css), ("frontend/fonts/kids-font.css", kids_font_css)):
        font_urls = re.findall(r'url\(["\']?(/fonts/[^"\')]+)["\']?\)', css)
        assert font_urls == ["/fonts/kids-shell.woff2"], f"{name} 仅允许声明 kids-shell.woff2，发现多余字体声明: {font_urls}"
        assert "kids-cjk-" not in css, f"{name} 严禁声明 kids-cjk 分片引发雪崩"
        assert "kids-ui.woff2" not in css, f"{name} 严禁全局声明 kids-ui.woff2"

    # 选课抽屉与家长看板使用系统无衬线栈，避免重文本区触发中文字体回源
    assert "--ui-sans-font:" in styles_css
    assert "#lessons-layer .sheet-body" in styles_css
    assert "#parent-layer .sheet-body" in styles_css

    # kids-shell.woff2 体积受控且覆盖冷首屏可见汉字（含动态状态文案）
    manifest = json.loads((REPO_ROOT / "frontend" / "fonts" / "font-chunks.json").read_text("utf-8"))
    shell_chunk = next(c for c in manifest["chunks"] if c["id"] == "shell")
    shell_path = REPO_ROOT / "frontend" / "fonts" / shell_chunk["file"]
    assert shell_path.stat().st_size <= 40 * 1024, f"kids-shell.woff2 超 40KB: {shell_path.stat().st_size}B"

    shell_cps: set[int] = set()
    for a, b in shell_chunk["ranges"]:
        shell_cps.update(range(a, b + 1))

    for phrase in ("小小AI启蒙岛", "小探险家", "准备中", "首页", "正在叫醒小助手", "正在唤醒小岛", "选课", "换装", "家长", "星星"):
        miss = [ch for ch in phrase if ord(ch) not in shell_cps]
        assert miss == [], f"首屏核心文案 {phrase!r} 缺少字形: {miss}"


def test_f2_state_report_coalescer_and_agent_commands_single_flight_contract():
    """P1-F2：验证状态上报微批合并防抖、agent/commands 单飞护栏与 boot() 并行初始化契约。"""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text("utf-8")

    # 1. 状态上报合并防抖 + 在途单飞补发
    assert "STATE_REPORT_IMMEDIATE_COALESCE_MS" in app_js
    assert "function flushStateReport(" in app_js
    assert "state.stateReportInFlight" in app_js
    assert "state.stateReportPending" in app_js
    assert "state.stateReportCoalesced" in app_js

    # 2. GET /_supai/agent/commands 防重入单飞锁
    assert "AGENT_COMMANDS_RE" in app_js
    assert "AGENT_COMMANDS_STALE_MS" in app_js
    assert "state.agentCommandsInFlight" in app_js
    assert "state.agentCommandsDeduped" in app_js
    assert '"deduped":"in_flight"' in app_js

    # 3. boot() 并行加载 daily-quest 与 stage/state，同时保持 restoreStageState() 既有签名与安全门禁
    assert "Promise.all([loadDailyQuest(), bootStagePromise])" in app_js
    assert "async function restoreStageState()" in app_js


def test_f2_sw_template_runtime_cache_versioned_and_auth_safe():
    """P1-F2：sw.js 模板按需运行时缓存绑定内容哈希、严禁进 install SHELL、严禁缓存 API/非200/重定向。"""
    sw_js = (REPO_ROOT / "frontend" / "sw.js").read_text("utf-8")
    manifest = json.loads((REPO_ROOT / "frontend" / "dist" / "manifest.json").read_text("utf-8"))
    expected_hash = _compute_templates_hash(REPO_ROOT, 10)

    assert manifest.get("templates_hash") == expected_hash
    assert f'const TEMPLATE_CACHE = "kids-island-tpl-{expected_hash}";' in sw_js
    assert "TEMPLATE_HTML_RE = /^\\/templates\\/[a-zA-Z0-9_.-]+\\.html$/" in sw_js
    assert "!res.redirected" in sw_js
    assert 'includes("text/html")' in sw_js
    assert 'url.pathname.startsWith("/api/") || url.pathname.startsWith("/_supai/")' in sw_js
    assert "new Set([CACHE, TEMPLATE_CACHE])" in sw_js

    # SHELL 仍严禁预缓存 /templates/
    m = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\];", sw_js, re.S)
    assert m and "/templates/" not in m.group(1)

    # 构建校验通过
    assert check_frontend_artifacts(REPO_ROOT) == []
