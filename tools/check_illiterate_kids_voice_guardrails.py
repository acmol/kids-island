#!/usr/bin/env python3
"""目标 #1079 零识字幼儿全语音防复发静态门禁（K1~K5，严格零容忍）。

守护「零识字幼儿全语音原则」：
- K1_KIT_FULL_VOICE_PRIMITIVES: 公共引擎 templates_src/kit.js / kit.css 必须提供全语音基元
  （cleanSpeechText / setReadAloud / readCurrent / makeSpeakBtn / attachSpeakBtn / kit-read-aloud / stage.stop_speech / read_aloud 兜底 / Kit.say 透传）；
- K2_EARLY_TEMPLATES_VOICE_COVERAGE: 全部前序、低龄及 island 课程包模板均必须具备语音播报、read_aloud 能力，
  且全部 16 个带文字选项/操作按钮/步骤/卡片的模板必须挂载防误触小喇叭（Kit.attachSpeakBtn / Kit.makeSpeakBtn）与 Kit.setReadAloud；
- K3_HOST_POST_CLEAR_AND_DRAWER_VOICE: 宿主通关 3 选 1 推荐卡、选课抽屉卡片、图片舞台与切关语音清零完备；
- K4_ARCHITECTURE_IRON_LAW_DOC: docs/architecture.md 必须沉淀「零识字幼儿全语音原则」与 6 大强制语音环节；
- K5_E2E_AND_CI_INTEGRATION: 专用 Playwright E2E 回归测试与 GitHub Actions CI 门禁接线完备。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EARLY_TEMPLATES = (
    "count_bond",
    "classify_lab",
    "pattern_strip",
    "flash_card",
    "hanzi_magic",
    "hanzi_grade",
    "pinyin_magic",
    "english_phonics_lab",
    "english_reader",
    "story_theater",
    "poetry_garden",
    "block_maze",
    "science_lab",
    "geometry_sandbox",
    "sentence_builder",
    "speak_quest",
    "ai_theater",
    "life_math_studio",
    "word_problem_atelier",
    "data_chart_lab",
    "math_lab_g35",
    "reading_detective",
    "idiom_vocab_arena",
    "ai_roleplay_world",
    "ai_magic_studio",
    "ai_brain_teaser",
    "ai_tutor_bot",
    "ai_detective",
)

OPTION_SPEAK_REQUIRED_TEMPLATES = (
    "classify_lab",
    "pattern_strip",
    "ai_theater",
    "block_maze",
    "science_lab",
    "story_theater",
    "english_reader",
    "life_math_studio",
    "word_problem_atelier",
    "poetry_garden",
    "sentence_builder",
    "geometry_sandbox",
    "data_chart_lab",
    "math_lab_g35",
    "reading_detective",
    "idiom_vocab_arena",
    "ai_magic_studio",
    "ai_brain_teaser",
)

NO_SILENT_GUIDANCE_TEMPLATES = (
    "reading_detective",
    "idiom_vocab_arena",
)


@dataclass
class Finding:
    rule: str
    file: str
    message: str


def check_k1_kit_primitives(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    kit_js = root / "templates_src" / "kit.js"
    kit_css = root / "templates_src" / "kit.css"
    if not kit_js.is_file() or not kit_css.is_file():
        return [Finding("K1_KIT_FULL_VOICE_PRIMITIVES", "templates_src/kit.js", "缺少 kit.js 或 kit.css")]
    js = kit_js.read_text("utf-8")
    css = kit_css.read_text("utf-8")
    required_js = [
        ("Kit.cleanSpeechText", "缺少幼儿口语清洗器 Kit.cleanSpeechText"),
        ("Kit.setReadAloud", "缺少重读注册接口 Kit.setReadAloud"),
        ("Kit.readCurrent", "缺少当前题干重读方法 Kit.readCurrent"),
        ("Kit.makeSpeakBtn", "缺少防误触点读小喇叭工厂 Kit.makeSpeakBtn"),
        ("Kit.attachSpeakBtn", "缺少防误触点读小喇叭挂载器 Kit.attachSpeakBtn"),
        ('data-testid="kit-read-aloud"', "顶栏缺少显眼重读按钮 kit-read-aloud"),
        ('Kit.emit("stage.stop_speech"', "Kit.stopSpeech 缺少托管态向父窗口发 stage.stop_speech"),
        ('actName === "read_aloud"', "Kit.bridge.onAct 缺少全模板 read_aloud 统一兜底"),
        ("spOpts.essentialPrompt = true", "Kit.say 缺少 essentialPrompt/userInitiated 透传"),
    ]
    for tok, msg in required_js:
        if tok not in js:
            findings.append(Finding("K1_KIT_FULL_VOICE_PRIMITIVES", "templates_src/kit.js", msg))
    for tok, msg in [(".kit-read-btn", "kit.css 缺少 .kit-read-btn 样式"), (".ki-spk-btn", "kit.css 缺少 .ki-spk-btn 样式")]:
        if tok not in css:
            findings.append(Finding("K1_KIT_FULL_VOICE_PRIMITIVES", "templates_src/kit.css", msg))
    return findings


def check_k2_early_templates(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for tpl in EARLY_TEMPLATES:
        p = root / "templates_src" / f"{tpl}.src.html"
        if not p.is_file():
            findings.append(Finding("K2_EARLY_TEMPLATES_VOICE_COVERAGE", f"templates_src/{tpl}.src.html", "模板源码不存在"))
            continue
        src = p.read_text("utf-8")
        has_speak = bool(re.search(r"Kit\.speak\(|speak\s*:\s*true", src))
        if not has_speak:
            findings.append(Finding("K2_EARLY_TEMPLATES_VOICE_COVERAGE", f"templates_src/{tpl}.src.html", "模板缺少任何语音播报调用"))
        if tpl in OPTION_SPEAK_REQUIRED_TEMPLATES:
            if "Kit.attachSpeakBtn(" not in src and "Kit.makeSpeakBtn(" not in src:
                findings.append(
                    Finding(
                        "K2_EARLY_TEMPLATES_VOICE_COVERAGE",
                        f"templates_src/{tpl}.src.html",
                        "带文字选项/操作按钮/步骤/卡片的模板未挂载防误触点读小喇叭 Kit.attachSpeakBtn/Kit.makeSpeakBtn",
                    )
                )
            if "Kit.setReadAloud(" not in src:
                findings.append(
                    Finding(
                        "K2_EARLY_TEMPLATES_VOICE_COVERAGE",
                        f"templates_src/{tpl}.src.html",
                        "带文字选项/操作按钮的模板缺少 Kit.setReadAloud 注册（顶栏读题按钮无法完整重读）",
                    )
                )
        if tpl in NO_SILENT_GUIDANCE_TEMPLATES and re.search(r"speak\s*:\s*false", src):
            findings.append(
                Finding(
                    "K2_EARLY_TEMPLATES_VOICE_COVERAGE",
                    f"templates_src/{tpl}.src.html",
                    "模板仍残留 speak: false 的静默提示/纠错调用",
                )
            )
    # 独立底座模板 stage_count.html 也必须具备完整语音与重读
    sc = root / "templates" / "stage_count.html"
    if sc.is_file():
        sc_src = sc.read_text("utf-8")
        for tok, msg in [
            ("stage.demo_speak", "stage_count.html 缺少托管态语音播报 stage.demo_speak"),
            ('data-testid="kit-read-aloud"', "stage_count.html 缺少听题目重读按钮"),
            ('action === "read_aloud"', "stage_count.html 缺少 read_aloud 指令处理"),
        ]:
            if tok not in sc_src:
                findings.append(Finding("K2_EARLY_TEMPLATES_VOICE_COVERAGE", "templates/stage_count.html", msg))
    else:
        findings.append(Finding("K2_EARLY_TEMPLATES_VOICE_COVERAGE", "templates/stage_count.html", "缺少 stage_count.html"))
    return findings


def check_k3_host_voice(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    checks = [
        ("frontend/js/daily-quest-overlay.js", "post-clear-read-all", "通关 3 选 1 面板缺少「听推荐」重播按钮"),
        ("frontend/js/daily-quest-overlay.js", "post-clear-read-", "通关 3 选 1 推荐卡缺少卡片点读小喇叭"),
        ("frontend/js/daily-quest-overlay.js", "onSpeak(summarySpeech", "通关 3 选 1 面板缺少自动播报推荐关名"),
        ("frontend/js/lesson-result.js", "onSpeak", "lesson-result 未透传 onSpeak 给通关推荐面板"),
        ("frontend/js/lesson-drawer.js", "lesson-read-", "选课抽屉关卡卡片缺少防误触点读小喇叭"),
        ("frontend/js/lesson-drawer.js", "hanzi-unit-read-", "选课抽屉分年级识字单元卡缺少点读小喇叭"),
        ("frontend/js/stage-media.js", "image-read-btn", "图片舞台缺少点读喇叭按钮"),
        ("frontend/app.js", 'name === "stage.stop_speech"', "app.js 未处理 iframe 发出的 stage.stop_speech"),
        ("frontend/js/audio.js", "this.arbiter._clearDeferred(reason)", "audio.js stopSpeech 未清空延迟排队语音"),
    ]
    for rel, tok, msg in checks:
        p = root / rel
        if not p.is_file() or tok not in p.read_text("utf-8"):
            findings.append(Finding("K3_HOST_POST_CLEAR_AND_DRAWER_VOICE", rel, msg))
    return findings


def check_k4_architecture_doc(root: Path) -> list[Finding]:
    doc = root / "docs" / "architecture.md"
    if not doc.is_file():
        return [Finding("K4_ARCHITECTURE_IRON_LAW_DOC", "docs/architecture.md", "缺少 docs/architecture.md")]
    txt = doc.read_text("utf-8")
    findings: list[Finding] = []
    for tok, msg in [
        ("零识字幼儿全语音原则", "docs/architecture.md 未沉淀「零识字幼儿全语音原则」铁律"),
        ("Kit.attachSpeakBtn", "docs/architecture.md 未记录防误触点读基元 Kit.attachSpeakBtn"),
        ('data-testid="kit-read-aloud"', "docs/architecture.md 顶栏读题按钮选择器应为 data-testid=\"kit-read-aloud\""),
        ("check_illiterate_kids_voice_guardrails.py", "docs/architecture.md 未指向零识字全语音自动化护栏脚本"),
    ]:
        if tok not in txt:
            findings.append(Finding("K4_ARCHITECTURE_IRON_LAW_DOC", "docs/architecture.md", msg))
    if 'data-testid="ki-reread"' in txt:
        findings.append(Finding("K4_ARCHITECTURE_IRON_LAW_DOC", "docs/architecture.md", "docs/architecture.md 残留过期选择器 data-testid=\"ki-reread\"，应统一为 kit-read-aloud"))
    return findings


def check_k5_e2e_and_ci(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    e2e = root / "frontend_tests" / "test_goal1079_illiterate_kids_full_voice_e2e.py"
    if not e2e.is_file():
        findings.append(Finding("K5_E2E_AND_CI_INTEGRATION", str(e2e.relative_to(root)), "缺少目标 #1079 专用 Playwright E2E 回归测试"))
    else:
        src = e2e.read_text("utf-8")
        for tok, msg in [
            ("post-clear-read-", "E2E 缺少通关 3 选 1 推荐卡点读断言"),
            ("lesson-read-", "E2E 缺少选课抽屉卡片点读断言"),
            ("cat-speak-", "E2E 缺少 classify_lab 分类选项防误触点读断言"),
            ("lm-spk-", "E2E 缺少 life_math_studio 5-6岁操作按钮防误触点读断言"),
            ("wpa-spk-", "E2E 缺少 word_problem_atelier 5-6岁操作按钮防误触点读断言"),
            ("pg-spk-", "E2E 缺少 poetry_garden 选项防误触点读断言"),
            ("sb-spk-", "E2E 缺少 sentence_builder 词块防误触点读断言"),
            ("kit-read-aloud", "E2E 缺少顶栏「读题」重读按钮断言"),
            ("stage.stop_speech", "E2E 缺少切关语音打断清零断言"),
        ]:
            if tok not in src:
                findings.append(Finding("K5_E2E_AND_CI_INTEGRATION", "frontend_tests/test_goal1079_illiterate_kids_full_voice_e2e.py", msg))
    ci = root / ".github" / "workflows" / "backend-tests.yml"
    if not ci.is_file() or "check_illiterate_kids_voice_guardrails.py" not in ci.read_text("utf-8"):
        findings.append(Finding("K5_E2E_AND_CI_INTEGRATION", ".github/workflows/backend-tests.yml", "CI 未接入 check_illiterate_kids_voice_guardrails.py"))
    return findings


def run_all(root: Path = REPO_ROOT) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_k1_kit_primitives(root))
    findings.extend(check_k2_early_templates(root))
    findings.extend(check_k3_host_voice(root))
    findings.extend(check_k4_architecture_doc(root))
    findings.extend(check_k5_e2e_and_ci(root))
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description="目标 #1079 零识字幼儿全语音防复发静态门禁（K1~K5）")
    ap.add_argument("--root", default=str(REPO_ROOT))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    findings = run_all(root)
    if args.json:
        print(json.dumps({"ok": not findings, "blocking": len(findings), "findings": [asdict(f) for f in findings]}, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if not findings else "FAIL"
        print(f"[illiterate-kids-voice-guardrails] {status} | checked_early_templates={len(EARLY_TEMPLATES) + 1} | blocking={len(findings)}")
        for f in findings:
            print(f"  - [{f.rule}] {f.file}: {f.message}")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
