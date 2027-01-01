"""目标 #1146 专项单测与防回归守卫：
1. 绝对红线断言：本地朗读与独立模板语速配置未被调慢（audio.js zh=0.92 / en=0.86，kit.js=0.88，/api/tts 不注入放慢语速参数）；
2. 核心双声互斥机制存在性校验：
   - supai-sdk-bridge.js：extractSdkSpeakerFlags 读取 localSpeech.aiSpeaking / localSpeech.userSpeaking / hearing；probeLiveSpeakerState 探测 engine.activeSources；noteAssistantTranscript / noteAiInterrupt / noteStopPlayback / setLocalSpeechMonitor；
   - audio-arbiter.js：isExternalBusy 同步门禁、setAiSpeaking(true) 重入不清空排队队列、deferWhenAiSpeaking 单槽排队；
   - audio.js / platform-tts.js：_prePlayYielded 起播前最终硬件门禁；
   - app.js：onLocalSpeechInterrupt 区分 ai_speaking 与 user_speaking、onTranscript(assistant) 锁保护窗、handleUserDemoSpeak 无 stopPlayback 钩子时转排队；
   - hanzi_grade.src.html：scheduleAutoSpeak / clearAutoSpeak 清理延迟自动读题定时器。
3. 反向变异测试：模拟把语速改慢、删掉 activeSources 实时探测或删掉 _prePlayYielded 起播前门禁，守卫断言必红。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _check_speech_rate_unchanged(audio_js_text: str, kit_js_text: str) -> list[str]:
    errs: list[str] = []
    if "u.rate = isEn ? 0.86 : 0.92;" not in audio_js_text:
        errs.append("audio.js 语速配置被改动（期望保持 u.rate = isEn ? 0.86 : 0.92;）")
    if "u.rate = 0.88;" not in kit_js_text:
        errs.append("kit.js 语速配置被改动（期望保持 u.rate = 0.88;）")
    return errs


def _check_audio_mutex_wiring(
    sdk_bridge_text: str,
    arbiter_text: str,
    audio_text: str,
    platform_tts_text: str,
    app_text: str,
    hanzi_grade_text: str,
) -> list[str]:
    errs: list[str] = []
    if 'stateName === "hearing"' not in sdk_bridge_text or "ls.aiSpeaking" not in sdk_bridge_text:
        errs.append("supai-sdk-bridge.js extractSdkSpeakerFlags 缺失 hearing 或 localSpeech.aiSpeaking 解析")
    if "probeLiveSpeakerState(" not in sdk_bridge_text or "eng.activeSources" not in sdk_bridge_text:
        errs.append("supai-sdk-bridge.js 缺失 probeLiveSpeakerState / engine.activeSources 尾音实时探测")
    if "noteAssistantTranscript(" not in sdk_bridge_text or "noteAiInterrupt(" not in sdk_bridge_text:
        errs.append("supai-sdk-bridge.js 缺失 noteAssistantTranscript / noteAiInterrupt 保护窗")
    if "const entering = next && !this.aiSpeaking;" not in arbiter_text:
        errs.append("audio-arbiter.js setAiSpeaking(true) 缺失重入保护（重入可能误清 deferredPrompt）")
    if "_syncExternalBusy(" not in arbiter_text or "req.deferWhenAiSpeaking" not in arbiter_text:
        errs.append("audio-arbiter.js 缺失 _syncExternalBusy 或 deferWhenAiSpeaking 排队支持")
    if "_prePlayYielded(" not in audio_text or "_prePlayYielded(" not in platform_tts_text:
        errs.append("audio.js / platform-tts.js 缺失起播前最终音频焦点门禁 _prePlayYielded")
    if 'reason === "ai_speaking"' not in app_text or "noteAssistantTranscript()" not in app_text:
        errs.append("app.js 缺失 onLocalSpeechInterrupt AI 分流或 assistant transcript 保护窗接线")
    if "deferWhenAi = true" not in app_text:
        errs.append("app.js handleUserDemoSpeak 缺失无 stopPlayback 钩子时的排队避让逻辑")
    if "function scheduleAutoSpeak(" not in hanzi_grade_text or "function clearAutoSpeak(" not in hanzi_grade_text:
        errs.append("hanzi_grade.src.html 缺失自动读题延迟定时器清理机制")
    return errs


def test_goal1146_speech_rate_strictly_unchanged():
    """绝对红线：严禁调慢语速，保持现有语速配置一字不变。"""
    audio_js = (REPO_ROOT / "frontend/js/audio.js").read_text("utf-8")
    kit_js = (REPO_ROOT / "templates_src/kit.js").read_text("utf-8")
    main_py = (REPO_ROOT / "backend/app/main.py").read_text("utf-8")
    errs = _check_speech_rate_unchanged(audio_js, kit_js)
    assert errs == [], errs
    assert not re.search(r"speed_ratio\s*[:=]\s*0\.[0-8]", main_py), "后端不应引入调慢语速的 speed_ratio"


def test_goal1146_audio_mutex_wiring_intact():
    """验证 #1146 全部音频焦点互斥与实时探测接线完整。"""
    errs = _check_audio_mutex_wiring(
        (REPO_ROOT / "frontend/js/supai-sdk-bridge.js").read_text("utf-8"),
        (REPO_ROOT / "frontend/js/audio-arbiter.js").read_text("utf-8"),
        (REPO_ROOT / "frontend/js/audio.js").read_text("utf-8"),
        (REPO_ROOT / "frontend/js/platform-tts.js").read_text("utf-8"),
        (REPO_ROOT / "frontend/app.js").read_text("utf-8"),
        (REPO_ROOT / "templates_src/hanzi_grade.src.html").read_text("utf-8"),
    )
    assert errs == [], errs


def test_goal1146_mutation_kills_slowed_rate_and_removed_active_sources_probe():
    """反向变异验证：把语速改慢或删去 activeSources / _prePlayYielded 门禁，守卫必红。"""
    audio_js = (REPO_ROOT / "frontend/js/audio.js").read_text("utf-8")
    kit_js = (REPO_ROOT / "templates_src/kit.js").read_text("utf-8")
    sdk_js = (REPO_ROOT / "frontend/js/supai-sdk-bridge.js").read_text("utf-8")
    arb_js = (REPO_ROOT / "frontend/js/audio-arbiter.js").read_text("utf-8")
    ptts_js = (REPO_ROOT / "frontend/js/platform-tts.js").read_text("utf-8")
    app_js = (REPO_ROOT / "frontend/app.js").read_text("utf-8")
    hg_html = (REPO_ROOT / "templates_src/hanzi_grade.src.html").read_text("utf-8")

    # 变异 1：把中文语速从 0.92 改慢到 0.78 -> 必红
    slow_audio = audio_js.replace("u.rate = isEn ? 0.86 : 0.92;", "u.rate = isEn ? 0.75 : 0.78;")
    assert _check_speech_rate_unchanged(slow_audio, kit_js), "变异1（语速被调慢）未被击杀！"

    # 变异 2：移除 engine.activeSources 尾音探测 -> 必红
    bad_sdk = sdk_js.replace("eng.activeSources", "0")
    assert _check_audio_mutex_wiring(bad_sdk, arb_js, audio_js, ptts_js, app_js, hg_html), "变异2（删 activeSources）未被击杀！"

    # 变异 3：移除 platform-tts 起播前门禁 _prePlayYielded -> 必红
    bad_ptts = ptts_js.replace("_prePlayYielded", "_removedGate")
    assert _check_audio_mutex_wiring(sdk_js, arb_js, audio_js, bad_ptts, app_js, hg_html), "变异3（删 pre-play 门禁）未被击杀！"
