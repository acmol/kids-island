"""目标 #992 后端/源码契约与反向变异单测：
默认开启语音通话、进站默认唤醒常驻 Task（短等待 + 唤醒中不可用保护 + 本地语音提示「站点正在启动中」）与手势无感续连。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def verify_goal992_contracts(
    *,
    site_cfg: dict,
    sdk_bridge_src: str,
    voice_call_src: str,
    app_js_src: str,
    assistant_status_src: str,
    sw_src: str,
) -> list[str]:
    """校验 #992 静态契约，返回违背清单（空列表 = 全通过）。"""
    errs: list[str] = []
    if site_cfg.get("agent", {}).get("voice_default_on") is not True:
        errs.append("site.json agent.voice_default_on 必须为 true")
    perms = set(site_cfg.get("permissions") or [])
    for p in ("microphone", "voice:call", "site_agent:task", "site_agent:control"):
        if p not in perms:
            errs.append(f"site.json 缺少权限 {p}")

    for needle, msg in (
        ("WAKING_TASK_STATES", "supai-sdk-bridge.js 缺少 WAKING_TASK_STATES 定义"),
        ("GESTURE_VOICE_STATES", "supai-sdk-bridge.js 缺少 GESTURE_VOICE_STATES 定义"),
        ("serverStalePrefOff", "supai-sdk-bridge.js 缺少服务端残留 voice_enabled_pref=false 自愈"),
        ("defaultStart", "supai-sdk-bridge.js 缺少默认自动开启语音建连分支"),
        ("_armGestureResume", "supai-sdk-bridge.js 缺少手势拦截首次轻触续连 _armGestureResume"),
        ("_scheduleTaskWakePoll", "supai-sdk-bridge.js 缺少 Task 唤醒轮询与超时保护"),
        ("voice_auto_dispatch", "supai-sdk-bridge.js 缺少自动建连诊断日志"),
    ):
        if needle not in sdk_bridge_src:
            errs.append(msg)

    for needle, msg in (
        ('status: "awaiting_gesture"', "voice-call-client.js 缺少 awaiting_gesture 状态映射"),
        ('status: "waking"', "voice-call-client.js 缺少 waking 不可用态映射"),
        ('this.status === "waking"', "voice-call-client.js toggle() 缺少 waking 态防误连保护"),
    ):
        if needle not in voice_call_src:
            errs.append(msg)

    for needle, msg in (
        ("站点正在启动中", "app.js 缺少「站点正在启动中」本地语音提示文本"),
        ("announceSiteStartingOnce", "app.js 缺少单次本地语音播报与手势补播逻辑"),
        ("armWakeSpeechRetry", "app.js 缺少无手势拦截本地语音补播监听"),
        ('aria-disabled', "app.js renderCallButton 缺少 waking 态 aria-disabled 不可用属性"),
        ('dataset.callUnavailable', "app.js renderCallButton 缺少 data-call-unavailable 属性"),
        ('interruptLocalSpeech("voice_call_woke")', "app.js 缺少通话就绪时立刻中止本地启动语音防叠音"),
        ("useBootWakeWait", "app.js boot() 缺少快启短等待窗口逻辑"),
    ):
        if needle not in app_js_src:
            errs.append(msg)

    if 'vcStatus === "awaiting_gesture"' not in assistant_status_src:
        errs.append("assistant-status.js 缺少 awaiting_gesture 状态文案")
    if 'vcStatus === "waking"' not in assistant_status_src:
        errs.append("assistant-status.js 缺少 waking 状态文案")

    m = re.search(r'kids-island-shell-v(\d+)', sw_src)
    if not m or int(m.group(1)) < 25:
        errs.append("frontend/sw.js 缓存版本号未递增至 >= v25")

    return errs


def _load_real_sources() -> dict:
    return {
        "site_cfg": json.loads((REPO_ROOT / "site.json").read_text("utf-8")),
        "sdk_bridge_src": (REPO_ROOT / "frontend/js/supai-sdk-bridge.js").read_text("utf-8"),
        "voice_call_src": (REPO_ROOT / "frontend/js/voice-call-client.js").read_text("utf-8"),
        "app_js_src": (REPO_ROOT / "frontend/app.js").read_text("utf-8"),
        "assistant_status_src": (REPO_ROOT / "frontend/js/assistant-status.js").read_text("utf-8"),
        "sw_src": (REPO_ROOT / "frontend/sw.js").read_text("utf-8"),
    }


def test_goal992_real_repo_contracts_pass():
    """真实仓库全部 #992 静态契约必须 100% 通过。"""
    errs = verify_goal992_contracts(**_load_real_sources())
    assert errs == [], f"#992 契约违背: {errs}"


@pytest.mark.parametrize(
    "field,mutate_fn,expected_substr",
    [
        (
            "site_cfg",
            lambda cfg: {**cfg, "agent": {**cfg["agent"], "voice_default_on": False}},
            "voice_default_on",
        ),
        (
            "sdk_bridge_src",
            lambda s: s.replace("defaultStart", "disabledDefaultStart"),
            "默认自动开启",
        ),
        (
            "sdk_bridge_src",
            lambda s: s.replace("_armGestureResume", "_removedGesture"),
            "_armGestureResume",
        ),
        (
            "app_js_src",
            lambda s: s.replace("站点正在启动中", "加载中"),
            "站点正在启动中",
        ),
        (
            "app_js_src",
            lambda s: s.replace("aria-disabled", "data-noop"),
            "aria-disabled",
        ),
        (
            "voice_call_src",
            lambda s: s.replace('status: "waking"', 'status: "standby"'),
            "waking",
        ),
    ],
)
def test_goal992_mutation_negative_checks(field, mutate_fn, expected_substr):
    """反向变异验证：破坏任一 #992 关键实现后，契约守卫必定判红。"""
    sources = _load_real_sources()
    sources[field] = mutate_fn(sources[field])
    errs = verify_goal992_contracts(**sources)
    assert errs, f"变异 {field} 未被拦截"
    assert any(expected_substr in e for e in errs), f"未命中预期报错 {expected_substr}: {errs}"
