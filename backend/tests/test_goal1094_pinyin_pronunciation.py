"""目标 #1094 后端与静态防复发专项测试（含反向变异验证）：
1. 全站 18 节拼音课（126 条 speak）零裸拉丁字母，全部采用《汉语拼音方案》标准普通话汉字呼读音；
2. pinyin_to_mandarin_speech 覆盖 6 单韵母 / 23 声母 / 18 复鼻特殊韵母 / 16 整体认读音节 / 四声调与连字符拼读串；
3. 反向变异守卫：若课程包注入裸拉丁字母（如 'a，张大嘴巴 a a a'），validate_pinyin_pack_coverage 必须直接失败；
4. 静态契约守卫：tonglu.py ↔ site.json 三处 system_prompt 字节一致且 <=3400 字、pinyin_magic 无 quizOrder/wordRounds 笔误、kit.js 与 app.js 保留用户主动点击直放与拼音 localDirect 分流。
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from backend.app.pinyin_rules import (
    FINALS_24,
    INITIALS_23,
    PINYIN_MANDARIN_SPEECH_MAP,
    SINGLE_FINALS_6,
    WHOLE_SYLLABLES_16,
    has_bare_latin_pinyin,
    pinyin_to_mandarin_speech,
    validate_pinyin_pack_coverage,
)
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

REPO_ROOT = Path(__file__).resolve().parents[2]
PINYIN_PACK_PATH = REPO_ROOT / "courses" / "pinyin" / "course-pack.json"


def test_pinyin_mandarin_speech_map_covers_full_inventory_without_latin():
    """6 单韵母 + 23 声母 + 24 韵母 + 16 整体认读音节均具备纯中文普通话呼读映射且无裸拉丁字母。"""
    for sym in (*SINGLE_FINALS_6, *INITIALS_23, *FINALS_24, *WHOLE_SYLLABLES_16):
        assert sym in PINYIN_MANDARIN_SPEECH_MAP, f"缺少普通话呼读映射: {sym}"
        mapped = PINYIN_MANDARIN_SPEECH_MAP[sym]
        assert mapped and not has_bare_latin_pinyin(mapped), f"{sym} 映射仍含拉丁字母: {mapped!r}"

    # 代表性真实输入（原 Task #3194 故障文本 + 声母/拼读/短句）转换后彻底无裸拉丁字母
    samples = [
        ("a，张大嘴巴 a a a，阿姨的 ā", "啊"),
        ("o，圆圆嘴巴 o o o，公鸡喔喔叫", "喔"),
        ("e，扁扁嘴巴 e e e，白鹅的 é", "婀"),
        ("b，右下半圆 b b b，菠萝的 b", "玻"),
        ("g，u，ā，guā，西瓜的 guā！", "哥"),
        ("xī guā，西瓜！g-u-ā 是三拼音节哦！", "西瓜"),
        ("无 h 是平舌（z c s 舌尖平伸），带 h 是翘舌（zh ch sh 舌尖轻翘）！", "资"),
        ("前鼻音 -n 舌尖抵上牙床，后鼻音 -ng 舌根后缩！", "前鼻音"),
    ]
    for raw, expect_sub in samples:
        converted = pinyin_to_mandarin_speech(raw)
        assert not has_bare_latin_pinyin(converted), f"转换后仍残留裸拉丁字母: {raw!r} -> {converted!r}"
        assert expect_sub in converted, f"缺少预期呼读汉字 {expect_sub!r}: {converted!r}"


def test_pinyin_pack_all_126_speaks_zero_bare_latin_and_mutation_guard():
    """courses/pinyin 全部 126 条 speak 严禁含裸拉丁字母；反向变异注入 'a，张大嘴巴 a a a' 必被拦下。"""
    pack = json.loads(PINYIN_PACK_PATH.read_text("utf-8"))
    cov = validate_pinyin_pack_coverage(pack)
    assert cov["complete"] is True, cov
    assert cov["speech_clean"]["ok"] is True, cov["speech_clean"]
    assert cov["speech_clean"]["total"] >= 120
    assert cov["speech_clean"]["bare_latin_count"] == 0

    # 反向变异验证：把 pinyin-s1-aoe 的 card[a].speak 改回故障前的裸拉丁字母
    mutated = copy.deepcopy(pack)
    mutated["weeks"][0]["lessons"][0]["args"]["cards"][0]["speak"] = "a，张大嘴巴 a a a，阿姨的 ā"
    cov_bad = validate_pinyin_pack_coverage(mutated)
    assert cov_bad["speech_clean"]["ok"] is False
    assert cov_bad["speech_clean"]["bare_latin_count"] == 1
    assert "pinyin-s1-aoe:card:a" in cov_bad["speech_clean"]["bare_latin_samples"]
    assert cov_bad["complete"] is False


def test_goal1094_static_routing_prompt_and_template_contracts():
    """静态防复发护栏：三处 system_prompt 一致且不超预算，pinyin_magic 无旧变量笔误，分流契约完整。"""
    # 1. 三处 system_prompt 字节一致且严守 3400 字上限
    site_json = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert site_json["agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert site_json["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 3400, f"system_prompt 超预算: {len(SITE_AGENT_SYSTEM_PROMPT)}"
    assert "禁AI念裸拼音字母" in SITE_AGENT_SYSTEM_PROMPT

    # 2. pinyin_magic.src.html 彻底消除 quizOrder / cfg.wordRounds 笔误，并内置 localDirect 与普通话呼读转换
    pm_src = (REPO_ROOT / "templates_src" / "pinyin_magic.src.html").read_text("utf-8")
    assert "quizOrder" not in pm_src, "pinyin_magic 残留未定义变量 quizOrder"
    assert "cfg.wordRounds" not in pm_src, "pinyin_magic 残留错误属性 cfg.wordRounds"
    assert "localDirect: true" in pm_src
    assert "toMandarinPinyinSpeech" in pm_src

    # 3. kit.js 保留用户点击读题的 userInitiated 透传上下文
    kit_src = (REPO_ROOT / "templates_src" / "kit.js").read_text("utf-8")
    assert "_actUserInitiatedDepth" in kit_src
    assert "localDirect: localDirect" in kit_src

    # 4. app.js 精准分流（#1134 废除常规关方案 A）：仅开放式 AI 剧场连麦自动开场才转波波，常规关与主动点播一律本地直出，且带可检索诊断日志
    app_src = (REPO_ROOT / "frontend" / "app.js").read_text("utf-8")
    assert "if (inCall && !userInitiated && !localDirect && isAiHostedIntro)" in app_src
    assert "[kids-island][audio-route] local_direct_in_call" in app_src

    # 5. action-sync.js 不再把通用 btn-hear 误判为 user_help_hint
    act_sync = (REPO_ROOT / "frontend" / "js" / "action-sync.js").read_text("utf-8")
    assert "btn-.*hear" not in act_sync, "过宽正则 btn-.*hear 会把听示范/听读音误判为唤醒 AI 的听提示求助"
    assert re.search(r'template\s*===\s*"pinyin_magic"', act_sync)
