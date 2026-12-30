"""目标 #1037 静态/契约测试：治理全仓跨模板 352×626 窄屏存量隐患（11 条三期棘轮债务清零）。

覆盖全部 5 组模板 / 11 条存量债务的静态防回归契约：
1. `english_reader.src.html`：`.er-body` 禁止 `overflow:hidden`（改为可纵向滚动），`.er-book-title` 禁止单行截断且窄屏禁止 `display:none` 隐藏；
2. `speak_quest.src.html`：`.magic-card` 禁止 `overflow:hidden`（改为可纵向滚动），`.magic-halo` 禁止负外扩 `inset:-20%` 撑破滚动盒；
3. `kit.css`：全局 `.badge` 与 `.hint` 禁止写死 `white-space:nowrap; overflow:hidden; text-overflow:ellipsis`；
4. `science_lab.src.html`：`.phys-body` 禁止 `overflow:hidden`（改为可纵向滚动）并保留 352×626 窄矮屏自适应配比；
5. `hanzi_magic.src.html` & `english_phonics_lab.src.html`：`.hm-guide-text` 禁止 `overflow:hidden; text-overflow:ellipsis`，`@media (max-width:480px)` 禁止对 `.wd-dock .hm-bag-lbl`、`.ep-head`、`.tr-clue-sub` 设置 `display:none`；
6. 全部受影响编译产物 `templates/*.html` 与 `templates_src/` 严格一致。
"""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "templates_src"
BUILT_DIR = REPO_ROOT / "templates"


def _extract_style(src_path: Path) -> str:
    text = src_path.read_text(encoding="utf-8")
    if src_path.suffix == ".css":
        return text
    m = re.search(r"<style[^>]*>(.*?)</style>", text, flags=re.S | re.I)
    assert m is not None, f"未找到样式块: {src_path}"
    return m.group(1)


def _find_rule_bodies(css: str, selector_regex: str) -> list[str]:
    return [m.group(1) for m in re.finditer(rf"(?:^|[}}\n])\s*{selector_regex}\s*\{{([^}}]*)\}}", css, flags=re.M)]


def test_goal1037_english_reader_narrow_contract():
    """契约 1：english_reader 消除 .er-body overflow:hidden、.er-book-title 单行截断与窄屏 display:none。"""
    css = _extract_style(SRC_DIR / "english_reader.src.html")

    body_rules = _find_rule_bodies(css, r"\.er-body")
    assert body_rules, "未找到 .er-body 规则"
    for body in body_rules:
        assert not re.search(r"(?<![a-z-])overflow(?:-y)?\s*:\s*hidden\b", body, re.I), (
            f".er-body 禁止 overflow:hidden 导致 352×626 阅读区挤压: {body}"
        )
    assert any(re.search(r"overflow-y\s*:\s*auto\b", b, re.I) for b in body_rules), (
        ".er-body 必须支持 overflow-y:auto"
    )

    title_rules = _find_rule_bodies(css, r"\.er-book-title")
    assert title_rules, "未找到 .er-book-title 规则"
    for body in title_rules:
        assert not re.search(r"display\s*:\s*none\b", body, re.I), (
            f".er-book-title 禁止窄屏 display:none 隐藏书名: {body}"
        )
        assert not (
            re.search(r"(?<![a-z-])overflow(?:-x)?\s*:\s*hidden\b", body, re.I)
            and re.search(r"white-space\s*:\s*nowrap\b|text-overflow\s*:\s*ellipsis\b", body, re.I)
        ), f".er-book-title 禁止单行静默截断: {body}"


def test_goal1037_speak_quest_magic_card_contract():
    """契约 2：speak_quest .magic-card 禁止 overflow:hidden 静默纵裁，且 .magic-halo 不得负外扩撑破滚动盒。"""
    css = _extract_style(SRC_DIR / "speak_quest.src.html")

    card_rules = _find_rule_bodies(css, r"\.magic-card")
    assert card_rules, "未找到 .magic-card 规则"
    for body in card_rules:
        assert not re.search(r"(?<![a-z-])overflow(?:-y)?\s*:\s*hidden\b", body, re.I), (
            f".magic-card 禁止 overflow:hidden 导致 352×626 静默纵裁: {body}"
        )
    assert any(re.search(r"overflow-y\s*:\s*auto\b", b, re.I) for b in card_rules), (
        ".magic-card 必须支持 overflow-y:auto"
    )

    halo_rules = _find_rule_bodies(css, r"\.magic-halo")
    assert halo_rules, "未找到 .magic-halo 规则"
    for body in halo_rules:
        assert not re.search(r"inset\s*:\s*-", body, re.I), (
            f".magic-halo 禁止负 inset 外扩撑破 .magic-card 滚动尺寸: {body}"
        )


def test_goal1037_kit_css_badge_and_hint_unclipped_contract():
    """契约 3：kit.css 全局 .badge 与 .hint 必须允许安全换行，禁止单行 overflow:hidden + nowrap/ellipsis。"""
    css = _extract_style(SRC_DIR / "kit.css")

    for sel_re, label in ((r"\.badge", ".badge"), (r"\.hint", ".hint")):
        rules = _find_rule_bodies(css, sel_re)
        assert rules, f"kit.css 未找到 {label} 规则"
        for body in rules:
            has_ovf = bool(re.search(r"(?<![a-z-])overflow(?:-x)?\s*:\s*hidden\b", body, re.I))
            has_clip = bool(re.search(r"white-space\s*:\s*nowrap\b|text-overflow\s*:\s*ellipsis\b", body, re.I))
            assert not (has_ovf and has_clip), f"kit.css {label} 禁止写死单行静默截断: {body}"
        assert any(re.search(r"white-space\s*:\s*normal\b", b, re.I) for b in rules), (
            f"kit.css {label} 必须显式声明 white-space:normal 允许窄屏安全换行"
        )


def test_goal1037_science_lab_phys_body_contract():
    """契约 4：science_lab .phys-body 禁止 overflow:hidden，并具备 352×626 窄矮屏自适应布局。"""
    css = _extract_style(SRC_DIR / "science_lab.src.html")

    body_rules = _find_rule_bodies(css, r"\.phys-body")
    assert body_rules, "未找到 .phys-body 规则"
    for body in body_rules:
        assert not re.search(r"(?<![a-z-])overflow(?:-y)?\s*:\s*hidden\b", body, re.I), (
            f".phys-body 禁止 overflow:hidden 挤压控制面板: {body}"
        )
    assert any(re.search(r"overflow-y\s*:\s*auto\b", b, re.I) for b in body_rules), (
        ".phys-body 必须支持 overflow-y:auto"
    )
    assert re.search(r"@media\s*\(max-width\s*:\s*440px\)\s*and\s*\(max-height\s*:\s*560px\)", css, re.I), (
        "science_lab 必须保留面向 352×626 窄矮屏的自适应媒体查询"
    )


def test_goal1037_hanzi_magic_and_phonics_narrow_visibility_contract():
    """契约 5：hanzi_magic 与 english_phonics_lab 消除窄屏文本截断与 display:none 隐藏文字标签。"""
    hm_css = _extract_style(SRC_DIR / "hanzi_magic.src.html")
    guide_rules = _find_rule_bodies(hm_css, r"\.hm-guide-text")
    assert guide_rules, "未找到 .hm-guide-text 规则"
    for body in guide_rules:
        assert not (
            re.search(r"(?<![a-z-])overflow(?:-x)?\s*:\s*hidden\b", body, re.I)
            and re.search(r"text-overflow\s*:\s*ellipsis\b|white-space\s*:\s*nowrap\b", body, re.I)
        ), f".hm-guide-text 禁止静默截断: {body}"

    bag_lbl_rules = _find_rule_bodies(hm_css, r"\.wd-dock\s+\.hm-bag-lbl")
    for body in bag_lbl_rules:
        assert not re.search(r"display\s*:\s*none\b", body, re.I), (
            f".wd-dock .hm-bag-lbl 禁止在窄屏下 display:none 隐藏: {body}"
        )

    ep_css = _extract_style(SRC_DIR / "english_phonics_lab.src.html")
    for sel_re, label in ((r"\.ep-head", ".ep-head"), (r"\.tr-clue-sub", ".tr-clue-sub")):
        rules = _find_rule_bodies(ep_css, sel_re)
        assert rules, f"未找到 {label} 规则"
        for body in rules:
            assert not re.search(r"display\s*:\s*none\b", body, re.I), (
                f"{label} 禁止在窄屏下 display:none 隐藏: {body}"
            )


def test_goal1037_all_built_templates_in_sync():
    """契约 6：修改 kit.css 与 5 个模板源码后，全仓 23 个 templates/*.html 编译产物全部严格同步。"""
    css = (SRC_DIR / "kit.css").read_text("utf-8").strip()
    js = (SRC_DIR / "kit.js").read_text("utf-8").strip()
    src_files = sorted(SRC_DIR.glob("*.src.html"))
    assert len(src_files) >= 23
    mismatched: list[str] = []
    for src in src_files:
        stem = src.name.removesuffix(".src.html")
        built = BUILT_DIR / f"{stem}.html"
        expected = (
            src.read_text("utf-8")
            .replace("<!--@kit-css-->", f"<style>\n{css}\n</style>")
            .replace("<!--@kit-js-->", f"<script>\n{js}\n</script>")
        )
        if not built.is_file() or built.read_text("utf-8") != expected:
            mismatched.append(stem)
    assert mismatched == [], f"以下编译产物未同步，请运行 python tools/build_templates.py: {mismatched}"


def test_goal1037_v3_guardrails_strict_zero_debt_and_empty_baseline():
    """契约 7：三期守卫基线 20 条存量债务（#1037 11 条 + #1034 9 条）全部清零，严格模式 --strict-no-debt 全绿且 CI 已锁死。"""
    import json
    from tools import check_experience_quality_v3_guardrails as v3

    baseline_data = json.loads((REPO_ROOT / "tools" / "experience_quality_v3_baseline.json").read_text("utf-8"))
    for rule_name, entries in baseline_data["rules"].items():
        assert entries == [], f"基线规则 {rule_name} 仍有未清零债务: {entries}"

    rep = v3.run_guardrails(REPO_ROOT, strict_no_debt=True)
    assert rep["ok"] and rep["blocking"] == [], f"三期守卫严格零债务模式未通过: {rep['blocking']}"

    ci_yml = (REPO_ROOT / ".github" / "workflows" / "backend-tests.yml").read_text("utf-8")
    assert "check_experience_quality_v3_guardrails.py --strict-no-debt" in ci_yml, (
        "backend-tests.yml 必须切换为 --strict-no-debt 锁死零债务"
    )
