"""目标 #1033 专项单测与防复发静态契约校验。

覆盖 2026-12-30 早间 v84（#1032）巡检捕获的两处线上 P2 UI/UX 一致性缺陷：
1. 问题 1：显式关麦后冷启动/刷新，顶栏 #btn-call 不得误显「准备中」(standby)，
   必须从 SupaiSdkBridge 初始化起即同步 localStorage 关麦偏好，并在 VoiceCallClient / app.js
   全链路以本地显式关麦偏好守卫 requestedEnabled，防止误落入 standby。
2. 问题 2：3 星通关解锁配饰同时展示 #quest-next-banner 与 #toast 时，通过纯 CSS 兄弟选择器
   body:not(.parent-open) #quest-next-banner:not([hidden]) ~ .toast 将 .toast 避让至顶部安全区
   （桌面与手机窄屏均置 bottom: auto），确保三选一全部 3 张推荐卡与动作按钮零遮挡。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"
VOICE_CALL_CLIENT_JS = FRONTEND_DIR / "js" / "voice-call-client.js"
SUPAI_SDK_BRIDGE_JS = FRONTEND_DIR / "js" / "supai-sdk-bridge.js"
APP_JS = FRONTEND_DIR / "app.js"
STYLES_CSS = FRONTEND_DIR / "styles.css"
INDEX_HTML = FRONTEND_DIR / "index.html"
MANIFEST_JSON = FRONTEND_DIR / "dist" / "manifest.json"


def test_goal1033_voice_call_client_respects_local_pref_when_sdk_owned():
    """问题 1 契约：VoiceCallClient 在 __kidsSupaiSdkVoiceOwned 分支必须综合本端 readPreference()。"""
    src = VOICE_CALL_CLIENT_JS.read_text(encoding="utf-8")

    # init() 中不得退回仅传 requestedEnabled: !sdkState.voiceExplicitOff
    init_m = re.search(r"async init\(\)\s*\{(?P<body>.*?)\n  \}\n", src, re.S)
    assert init_m, "未找到 VoiceCallClient.init()"
    init_body = init_m.group("body")
    assert "window.__kidsSupaiSdkVoiceOwned" in init_body
    assert "readPreference()" in init_body, "VoiceCallClient.init() 必须结合 readPreference() 判断本端关麦偏好"
    assert re.search(
        r"requestedEnabled\s*:\s*(?:localPrefEnabled|readPreference\(\))\s*&&\s*!sdkState\.voiceExplicitOff",
        init_body,
    ), "VoiceCallClient.init() 必须以 localPrefEnabled && !sdkState.voiceExplicitOff 传入 applySdkVoiceState"

    # connect() 中同样不得仅看 !sdkState.voiceExplicitOff
    conn_m = re.search(r"async connect\(\{ auto = false \} = \{\}\)\s*\{(?P<body>.*?)\n  \}\n", src, re.S)
    assert conn_m, "未找到 VoiceCallClient.connect()"
    conn_body = conn_m.group("body")
    assert "requestedEnabled: !sdkState.voiceExplicitOff" not in conn_body
    assert "requestedEnabled: !latestSdk.voiceExplicitOff" not in conn_body
    assert "readPreference() && !sdkState.voiceExplicitOff" in conn_body
    assert "readPreference() && !latestSdk.voiceExplicitOff" in conn_body


def test_goal1033_supai_sdk_bridge_syncs_explicit_off_from_boot():
    """问题 1 契约：SupaiSdkBridge 构造与 init() 均须在未激活语音时同步本地关麦偏好至 voiceExplicitOff。"""
    src = SUPAI_SDK_BRIDGE_JS.read_text(encoding="utf-8")

    cls_idx = src.find("export class SupaiSdkBridge")
    assert cls_idx >= 0, "未找到 export class SupaiSdkBridge"
    ctor_m = re.search(r"constructor\(\{(?P<body>.*?)\n  \}\n", src[cls_idx:], re.S)
    assert ctor_m, "未找到 SupaiSdkBridge.constructor()"
    ctor_body = ctor_m.group("body")
    assert "isUserExplicitOffPref()" in ctor_body, "SupaiSdkBridge 构造期必须读取 isUserExplicitOffPref()"
    assert re.search(r"voiceExplicitOff\s*:\s*(?:initialExplicitOff|isUserExplicitOffPref\(\))", ctor_body), (
        "SupaiSdkBridge.state.voiceExplicitOff 构造初值不得硬编码为 false"
    )
    assert re.search(r"this\._sessionExplicitOff\s*=\s*(?:initialExplicitOff|isUserExplicitOffPref\(\))", ctor_body)

    # init() 中计算 userClosedNow 后须写回 this.state.voiceExplicitOff = true
    assert re.search(
        r"const userClosedNow\s*=.*?\n\s*if\s*\(\s*userClosedNow\s*&&\s*!this\.state\.voiceActive\s*\)\s*\{\s*this\.state\.voiceExplicitOff\s*=\s*true;\s*\}",
        src,
        re.S,
    ), "SupaiSdkBridge.init() 在 userClosedNow && !this.state.voiceActive 时必须同步置位 voiceExplicitOff = true"

    # 确保用户主动开麦时仍即时清除 _sessionExplicitOff 与 voiceExplicitOff（守住 #979 E7 与 #985）
    req_m = re.search(r"requestVoiceStartPending\(\)\s*\{(?P<body>.*?)\n  \}\n", src, re.S)
    assert req_m and "this._sessionExplicitOff = false;" in req_m.group("body")
    assert "this.state.voiceExplicitOff = false;" in req_m.group("body")

    set_m = re.search(r"async setVoiceEnabled\(enabled.*?\)\s*\{(?P<body>.*?)\n  \}\n", src, re.S)
    assert set_m
    set_body = set_m.group("body")
    assert "this._sessionExplicitOff = false;" in set_body
    clear_idx = set_body.find("this.state.voiceExplicitOff = false;")
    start_idx = set_body.find("this.sdk.startVoice(")
    assert 0 <= clear_idx < start_idx, "setVoiceEnabled(true) 必须在 startVoice() 前即时清零 voiceExplicitOff"


def test_goal1033_app_js_voice_callbacks_guard_local_explicit_off():
    """问题 1 契约：app.js 接收 SDK 状态/语音回调时不得把本地显式关麦冲回 standby。"""
    src = APP_JS.read_text(encoding="utf-8")
    assert "const effectiveExplicitOff = !!(vs && vs.explicitOff) || (sdkStateName === \"off\" && isLocalExplicitVoiceOffPref());" in src
    assert "state.voiceCall.applySdkVoiceState(vs, { requestedEnabled: !effectiveExplicitOff });" in src
    assert "requestedEnabled: !isLocalExplicitVoiceOffPref() && !sdkSt.voiceExplicitOff" in src


def test_goal1033_toast_avoids_quest_next_banner_css_and_dom_order():
    """问题 2 契约：DOM 兄弟顺序与 styles.css/dist 样式确保 #quest-next-banner 可见时 .toast 避让至顶部安全区。"""
    html = INDEX_HTML.read_text(encoding="utf-8")
    banner_pos = html.find('id="quest-next-banner"')
    toast_pos = html.find('id="toast"')
    assert 0 < banner_pos < toast_pos, "index.html 中 #quest-next-banner 必须位于 #toast 之前以支持通用兄弟选择器 ~"

    css = STYLES_CSS.read_text(encoding="utf-8")
    # 桌面/iPad 规则
    desktop_rule = re.search(
        r"body:not\(\.parent-open\)\s+#quest-next-banner:not\(\[hidden\]\)\s*~\s*\.toast\s*\{(?P<body>[^}]+)\}",
        css,
        re.S,
    )
    assert desktop_rule, "styles.css 缺少 body:not(.parent-open) #quest-next-banner:not([hidden]) ~ .toast 避让规则"
    body = desktop_rule.group("body")
    assert "bottom: auto" in body, "避让规则必须重置 bottom: auto"
    assert "top:" in body and "safe-area-inset-top" in body, "避让规则必须设置顶部安全区 top 偏移"

    # 手机窄屏 @media (max-width: 640px) 规则
    mobile_media = re.search(r"@media\s*\(max-width:\s*640px\)\s*\{(?P<block>.*?\n\})", css, re.S)
    assert mobile_media, "未找到 @media (max-width: 640px) 媒体查询块"
    m_rule = re.search(
        r"body:not\(\.parent-open\)\s+#quest-next-banner:not\(\[hidden\]\)\s*~\s*\.toast\s*\{(?P<body>[^}]+)\}",
        mobile_media.group("block"),
        re.S,
    )
    assert m_rule, "手机端 @media (max-width: 640px) 必须包含 #quest-next-banner 可见时 .toast 顶部避让规则"
    assert "bottom: auto" in m_rule.group("body") and "top:" in m_rule.group("body")

    # 校验构建产物 dist 同步包含最新规则
    manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    css_file = FRONTEND_DIR / manifest["styles_css"].lstrip("/")
    assert css_file.is_file(), f"缺少构建产物 {css_file}"
    dist_css = css_file.read_text(encoding="utf-8")
    assert "#quest-next-banner:not([hidden]) ~ .toast" in dist_css
