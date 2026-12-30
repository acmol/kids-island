"""目标 #1062 自动化单测：验证 P1-F4（多孩切/删防串显、请求序号、加载反馈、删档提速）与 P2-F6（窄屏刷新单行、无麦红 Toast 避让）。"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_f4_profile_switch_seq_and_immediate_placeholder_contract():
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    sec_js = (REPO_ROOT / "frontend" / "js" / "secondary-panels.js").read_text(encoding="utf-8")
    dq_js = (REPO_ROOT / "frontend" / "js" / "daily-quest.js").read_text(encoding="utf-8")

    # 1. app.js 必须维护 profileSwitchSeq / dailyQuestLoading / profileOpBusy 并在 loadDailyQuest / loadProgress 中校验过期响应
    assert "profileSwitchSeq: 0" in app_js
    assert "dailyQuestLoading: false" in app_js
    assert "profileOpBusy: null" in app_js
    assert "isSameProfileSeq" in app_js
    assert "refreshCompanionQuestView" in app_js

    # 2. secondary-panels.js 切档必须递增 profileSwitchSeq、置 dailyQuestLoading = true、立即调用 refreshCompanionQuestView() 并并发加载看板
    assert "state.profileSwitchSeq = seq;" in sec_js
    assert "state.dailyQuestLoading = true;" in sec_js
    assert "refreshCompanionQuestView()" in sec_js
    assert "skipCoverageIfCached: true" in sec_js
    assert "skipProfilesRefresh: true" in sec_js
    # 删档必须先乐观过滤 state.profiles，而不是先串行 await refreshProfilesList()
    del_m = re.search(r"async function deleteProfile\(pid\)\s*\{([\s\S]*?)\n  \}", sec_js)
    assert del_m, "未找到 deleteProfile 函数"
    del_body = del_m.group(1)
    assert "state.profiles.filter(" in del_body
    # 乐观过滤必须位于调用 switchProfile 之前
    assert del_body.index("state.profiles.filter(") < del_body.index("switchProfile(")

    # 3. daily-quest.js + secondary-panels.js 必须支持 loading 占位视图且不渲染旧档内容
    assert "renderLoading" in dq_js
    assert '"data-loading": "1"' in sec_js
    assert '"data-testid": "dq-loading"' in sec_js
    assert "的今日探险…" in sec_js


def test_f4_parent_report_busy_lock_and_loading_feedback_contract():
    pr_js = (REPO_ROOT / "frontend" / "js" / "parent-report.js").read_text(encoding="utf-8")
    assert "lockCardForBusy" in pr_js
    assert '"切换中…"' in pr_js
    assert '"删除中…"' in pr_js
    assert "正在切换到「" in pr_js
    assert "正在删除「" in pr_js
    assert 'card.querySelectorAll("button, input")' in pr_js


def test_f6_narrow_refresh_nowrap_and_sdk_mic_toast_positioning():
    ov_js = (REPO_ROOT / "frontend" / "js" / "overlay-styles.js").read_text(encoding="utf-8")
    styles_css = (REPO_ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")

    # 1. overlay-styles.js 保证 .mini-btn 单行不折行与 .head-actions 不被挤压
    assert "white-space: nowrap;" in ov_js
    assert "flex-shrink: 0;" in ov_js
    assert ".sheet-head > div:first-child" in ov_js
    assert "@media (max-width: 480px)" in ov_js

    # 2. styles.css 与 overlay-styles.js 设置 SDK Toast CSS 变量（默认层级 < .layer=60，且抬高于底栏）并覆盖全部弹层打开态
    assert "--supai-toast-bottom:" in styles_css
    assert "--supai-toast-z-index: 52;" in styles_css
    assert "[data-supai-sdk-toast]" in styles_css
    assert 'body[data-open-layer]:not([data-open-layer=\\"\\"])' in ov_js
    # 保留 E10 要求的 body.parent-open SDK z-index 压低规则
    assert 'body.parent-open [id*="supai-voice" i]' in styles_css
