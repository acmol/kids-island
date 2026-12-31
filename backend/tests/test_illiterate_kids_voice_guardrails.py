"""目标 #1079 零识字幼儿全语音静态门禁单测 + 反向变异击杀测试。"""
from __future__ import annotations

import shutil
from pathlib import Path

from tools.check_illiterate_kids_voice_guardrails import (
    REPO_ROOT,
    check_k1_kit_primitives,
    check_k2_early_templates,
    check_k3_host_voice,
    check_k4_architecture_doc,
    run_all,
)


def test_illiterate_kids_voice_guardrails_pass_on_repo() -> None:
    findings = run_all(REPO_ROOT)
    assert findings == [], f"零识字幼儿全语音静态门禁失败: {findings}"


def test_guardrail_catches_removed_option_speaker_mutation(tmp_path: Path) -> None:
    """反向变异：移除 classify_lab 中的防误触小喇叭 Kit.attachSpeakBtn，K2 必须变红拦截。"""
    src_dir = tmp_path / "templates_src"
    tpl_dir = tmp_path / "templates"
    src_dir.mkdir(parents=True)
    tpl_dir.mkdir(parents=True)
    for p in (REPO_ROOT / "templates_src").glob("*.src.html"):
        shutil.copy2(p, src_dir / p.name)
    shutil.copy2(REPO_ROOT / "templates" / "stage_count.html", tpl_dir / "stage_count.html")

    cls_file = src_dir / "classify_lab.src.html"
    mutated = cls_file.read_text("utf-8").replace("Kit.attachSpeakBtn(", "/*MUTATED*/(")
    cls_file.write_text(mutated, "utf-8")

    findings = check_k2_early_templates(tmp_path)
    assert any("classify_lab.src.html" in f.file for f in findings), f"变异未被 K2 捕获: {findings}"


def test_guardrail_catches_removed_post_clear_and_drawer_voice_mutation(tmp_path: Path) -> None:
    """反向变异：移除通关 3 选 1 播报与选课抽屉点读，K3 必须变红拦截。"""
    fe_dir = tmp_path / "frontend"
    js_dir = fe_dir / "js"
    js_dir.mkdir(parents=True)
    for rel in [
        "frontend/app.js",
        "frontend/js/audio.js",
        "frontend/js/daily-quest-overlay.js",
        "frontend/js/lesson-result.js",
        "frontend/js/lesson-drawer.js",
        "frontend/js/stage-media.js",
    ]:
        dst = tmp_path / rel
        shutil.copy2(REPO_ROOT / rel, dst)

    overlay = js_dir / "daily-quest-overlay.js"
    overlay.write_text(overlay.read_text("utf-8").replace("onSpeak(summarySpeech", "/*MUTATED*/("), "utf-8")
    drawer = js_dir / "lesson-drawer.js"
    drawer.write_text(drawer.read_text("utf-8").replace("lesson-read-", "lesson-mute-"), "utf-8")

    findings = check_k3_host_voice(tmp_path)
    files = {f.file for f in findings}
    assert "frontend/js/daily-quest-overlay.js" in files
    assert "frontend/js/lesson-drawer.js" in files


def test_guardrail_catches_removed_kit_primitives_and_doc(tmp_path: Path) -> None:
    """反向变异：破坏 kit.js 防误触点读与 docs/architecture.md 铁律，K1/K4 必须变红拦截。"""
    (tmp_path / "templates_src").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)
    kit_js = tmp_path / "templates_src" / "kit.js"
    kit_css = tmp_path / "templates_src" / "kit.css"
    shutil.copy2(REPO_ROOT / "templates_src" / "kit.js", kit_js)
    shutil.copy2(REPO_ROOT / "templates_src" / "kit.css", kit_css)
    kit_js.write_text(kit_js.read_text("utf-8").replace("Kit.attachSpeakBtn", "Kit.removedBtn"), "utf-8")
    (tmp_path / "docs" / "architecture.md").write_text("# empty\n", "utf-8")

    assert check_k1_kit_primitives(tmp_path), "K1 未捕获 kit.js 变异"
    assert check_k4_architecture_doc(tmp_path), "K4 未捕获 architecture.md 变异"


def test_guardrail_catches_removed_k56_and_island_option_speaker_mutation(tmp_path: Path) -> None:
    """反向变异（Round 2 强化）：移除 5-6 岁 life_math_studio / word_problem_atelier 与 poetry_garden / sentence_builder 点读小喇叭，K2 必须全部变红拦截。"""
    src_dir = tmp_path / "templates_src"
    tpl_dir = tmp_path / "templates"
    src_dir.mkdir(parents=True)
    tpl_dir.mkdir(parents=True)
    for p in (REPO_ROOT / "templates_src").glob("*.src.html"):
        shutil.copy2(p, src_dir / p.name)
    shutil.copy2(REPO_ROOT / "templates" / "stage_count.html", tpl_dir / "stage_count.html")

    mutated_targets = [
        "life_math_studio.src.html",
        "word_problem_atelier.src.html",
        "poetry_garden.src.html",
        "sentence_builder.src.html",
    ]
    for name in mutated_targets:
        fp = src_dir / name
        fp.write_text(fp.read_text("utf-8").replace("Kit.attachSpeakBtn(", "/*MUTATED*/("), "utf-8")

    findings = check_k2_early_templates(tmp_path)
    hit_files = {f.file for f in findings}
    for name in mutated_targets:
        assert f"templates_src/{name}" in hit_files, f"变异未被 K2 捕获: {name} -> {findings}"


def test_guardrail_catches_silent_guidance_and_stale_doc_selector(tmp_path: Path) -> None:
    """反向变异：向 reading_detective 注入 speak: false 且在 architecture.md 注入过期选择器 ki-reread，K2/K4 必须变红拦截。"""
    src_dir = tmp_path / "templates_src"
    tpl_dir = tmp_path / "templates"
    doc_dir = tmp_path / "docs"
    src_dir.mkdir(parents=True)
    tpl_dir.mkdir(parents=True)
    doc_dir.mkdir(parents=True)
    for p in (REPO_ROOT / "templates_src").glob("*.src.html"):
        shutil.copy2(p, src_dir / p.name)
    shutil.copy2(REPO_ROOT / "templates" / "stage_count.html", tpl_dir / "stage_count.html")

    rd = src_dir / "reading_detective.src.html"
    rd.write_text(rd.read_text("utf-8").replace("speak: true", "speak: false", 1), "utf-8")
    doc = doc_dir / "architecture.md"
    doc.write_text(
        (REPO_ROOT / "docs" / "architecture.md").read_text("utf-8").replace('data-testid="kit-read-aloud"', 'data-testid="ki-reread"'),
        "utf-8",
    )

    k2_findings = check_k2_early_templates(tmp_path)
    k4_findings = check_k4_architecture_doc(tmp_path)
    assert any("reading_detective.src.html" in f.file for f in k2_findings), f"speak: false 未被 K2 捕获: {k2_findings}"
    assert any("ki-reread" in f.message or "kit-read-aloud" in f.message for f in k4_findings), f"过期选择器未被 K4 捕获: {k4_findings}"
