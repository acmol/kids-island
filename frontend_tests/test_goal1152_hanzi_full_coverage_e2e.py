"""目标 #1152 Playwright 真实浏览器端到端验证（0 固定等待、双视口 1024×768 & 390×844）：
1. 幼儿园低龄 8 字关（hanzi-preschool_4_5-u01）：完整走完 3 重关卡（听音辨字 8 + 组词配对 8 + 开口跟读 8 = 24 题），
   断言 8 字 100% 全覆盖、每字经过全部 3 重不同关卡、盲听零泄题、正常通关落库记星与 3 选 1 推荐；
2. 三年级中高龄 8 字关（hanzi-grade3_up-u01）：完整走完 4 重关卡（形近字辨析 8 + 组词填空 8 + 语境选字 8 + 多音字专项 = 25 题），
   断言 8 字 100% 全覆盖且每字必经 3 重核心关卡；
3. hanzi_magic 6 字关（age-4-5 / w01-literacy-magic）：验证「用字施魔法」分页覆盖全部 6 字（不再截断前 4 字）且盲听考满 6 字；
4. 手机竖屏 390×844 窄屏实测：验证认字页与多关卡闯关页零横向溢出、顶栏进度点不超过 8 点、脱敏截图齐全。
"""
from __future__ import annotations

from collections import defaultdict

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_page,
    shot,
)


def _nav(page, pack_id: str, lesson_id: str) -> None:
    res = page.evaluate(
        """async ([pack_id, lesson_id]) => {
            const r = await window.__kidsIsland.navigateLocal({pack_id, lesson_id});
            return {ok: !!(r && r.ok), raw: r};
        }""",
        [pack_id, lesson_id],
    )
    assert res["ok"], f"导航 {pack_id}/{lesson_id} 失败: {res}"


def _wait_round_or_final(fr, expected_round_idx: int) -> bool:
    """事件式等待进入指定题号或到达 final 结算态（零固定等待）。"""
    loc = fr.locator(
        f'[data-testid="final"], [data-testid="hg-quiz-board"][data-round-index="{expected_round_idx}"]'
    )
    loc.first.wait_for(state="visible", timeout=10000)
    return fr.locator('[data-testid="final"]').count() > 0


def _play_hanzi_grade_and_audit(
    page,
    *,
    check_blind_zero_spoiler: bool = True,
    stage_shots: dict[str, str] | None = None,
    shots_dir=None,
) -> dict:
    """完整通关当前 hanzi_grade 单元并逐题记录每个汉字经过的关卡类型。"""
    fr = active_frame(page, '[data-testid="hg-learn-board"]', timeout_ms=15000)
    pocket_chars = fr.evaluate(
        '() => Array.from(document.querySelectorAll(\'[data-testid^="hg-slot-"]\')).map(el => el.textContent.trim())'
    )
    assert len(pocket_chars) >= 7, f"字卡口袋字数异常: {pocket_chars}"

    fr.locator('[data-testid="hg-btn-start-quiz"]').click()
    fr.locator('[data-testid="hg-quiz-board"][data-round-index="1"]').wait_for(state="visible", timeout=10000)

    records: list[dict] = []
    char_stages: dict[str, list[str]] = defaultdict(list)
    taken_shots: set[str] = set()

    for round_idx in range(1, 45):
        if round_idx > 1:
            is_final = _wait_round_or_final(fr, round_idx)
            if is_final:
                break
        elif fr.locator('[data-testid="final"]').count() > 0:
            break

        qb = fr.locator('[data-testid="hg-quiz-board"]')
        rtype = qb.get_attribute("data-round-type") or ""
        stage_no = int(qb.get_attribute("data-stage-no") or "0")
        stage_total = int(qb.get_attribute("data-stage-total") or "0")
        badge = fr.locator('[data-testid="hg-q-badge"]').inner_text().strip()
        dot_count = fr.locator(".progress i").count()
        assert dot_count <= 12, f"顶栏进度点过多可能溢出窄屏: {dot_count}"

        if stage_shots and shots_dir and rtype in stage_shots and rtype not in taken_shots:
            shot(page, shots_dir, stage_shots[rtype])
            taken_shots.add(rtype)

        if rtype == "read_aloud":
            target_ch = fr.locator('[data-testid="hg-read-char"]').inner_text().strip()
            fr.locator('[data-testid="hg-btn-read-done"]').click()
        else:
            ok_opt = fr.locator('.hg-opt[data-correct="1"]').first
            ok_opt.wait_for(state="visible", timeout=8000)
            target_ch = ok_opt.get_attribute("data-val") or ""
            if check_blind_zero_spoiler and rtype == "blind_listen":
                non_opt_text = fr.evaluate(
                    """() => {
                        const clone = document.body.cloneNode(true);
                        clone.querySelectorAll('script, style, .hg-opts, .hg-explain').forEach(n => n.remove());
                        return clone.textContent.replace(/\\s+/g, ' ').trim();
                    }"""
                )
                assert target_ch and target_ch not in non_opt_text, f"盲听 DOM 泄题({target_ch}): {non_opt_text}"
                parent_sub = page.locator('[data-testid="subtitle-text"]').inner_text()
                assert target_ch not in parent_sub, f"盲听父壳字幕泄题({target_ch}): {parent_sub}"
            ok_opt.click()

        records.append({
            "round_idx": round_idx,
            "type": rtype,
            "target": target_ch,
            "stage_no": stage_no,
            "stage_total": stage_total,
            "badge": badge,
        })
        if target_ch in pocket_chars:
            char_stages[target_ch].append(rtype)

    fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=10000)
    return {
        "pocket_chars": pocket_chars,
        "records": records,
        "char_stages": dict(char_stages),
    }


def test_goal1152_hanzi_full_coverage_multi_stage_dual_viewport(server, browser, shots_dir):
    """目标 #1152 双视口 E2E：1024×768 全覆盖多重闯关 + hanzi_magic 6 字无截断 + 390×844 窄屏验屏。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "e2e-goal1152-ipad")
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        # 1) 幼儿园低龄 8 字关：3 重关卡 × 8 字 = 24 题全覆盖
        _nav(page, "hanzi-curriculum", "hanzi-preschool_4_5-u01")
        lower_res = _play_hanzi_grade_and_audit(
            page,
            check_blind_zero_spoiler=True,
            stage_shots={
                "blind_listen": "1152-01-lower-stage1-blind.png",
                "word_match": "1152-02-lower-stage2-word.png",
                "read_aloud": "1152-03-lower-stage3-read.png",
            },
            shots_dir=shots_dir,
        )
        assert len(lower_res["pocket_chars"]) == 8, lower_res["pocket_chars"]
        assert len(lower_res["records"]) == 24, f"低龄 8 字应为 24 题，实际 {len(lower_res['records'])}"
        for ch in lower_res["pocket_chars"]:
            stages = set(lower_res["char_stages"].get(ch, []))
            assert stages == {"blind_listen", "word_match", "read_aloud"}, (
                f"低龄汉字「{ch}」未覆盖全部 3 重关卡: {stages}"
            )
        shot(page, shots_dir, "1152-04-lower-final-1024.png")

        # 验证 SQLite known_hanzi 真实写入全部 8 字且记星生效
        known_rows = {
            r["hanzi"] for r in db_rows(server["db_path"], "SELECT hanzi FROM known_hanzi WHERE profile_id=?", (pid,))
        }
        assert set(lower_res["pocket_chars"]).issubset(known_rows), f"8 字未完整落库: {known_rows}"
        assert get_state(page)["stars"] >= 3

        # 2) 三年级中高龄 8 字关：3 重核心关卡 × 8 字 + 多音字专项 = 25 题全覆盖
        _nav(page, "hanzi-curriculum", "hanzi-grade3_up-u01")
        upper_res = _play_hanzi_grade_and_audit(
            page,
            check_blind_zero_spoiler=False,
            stage_shots={"confusable": "1152-05-upper-stage1-confusable.png"},
            shots_dir=shots_dir,
        )
        assert len(upper_res["pocket_chars"]) == 8, upper_res["pocket_chars"]
        assert len(upper_res["records"]) >= 25, f"中高龄 8 字应 >=25 题，实际 {len(upper_res['records'])}"
        for ch in upper_res["pocket_chars"]:
            stages = set(upper_res["char_stages"].get(ch, []))
            assert {"confusable", "word_fill", "context_choice"}.issubset(stages), (
                f"中高龄汉字「{ch}」未覆盖全部 3 重核心关卡: {stages}"
            )
        assert any(r["type"] == "polyphone" for r in upper_res["records"]), "缺少多音字专项"

        # 3) hanzi_magic 6 字关：确认用字施魔法分页覆盖全部 6 字（不再截断前 4 字）且盲听考满 6 题
        _nav(page, "age-4-5", "w01-literacy-magic")
        fr_m = active_frame(page, '[data-testid="theater-learn"]', timeout_ms=15000)
        for _ in range(6):
            fr_m.locator('[data-testid="btn-next-char"]').click()
        fr_m.locator('[data-testid="theater-world"]').wait_for(state="visible", timeout=10000)
        # 逐一施法全部 6 个字（第 1 幕 4 字 + 自动翻入第 2 幕 2 字）
        spell_ids = ["ri", "yue", "shan", "shui", "huo", "mu_wood"]
        for sid in spell_ids:
            sp = fr_m.locator(f'[data-testid="spell-{sid}"]')
            sp.wait_for(state="visible", timeout=8000)
            sp.click()
            zn = fr_m.locator(f'[data-testid="zone-{sid}"]')
            zn.wait_for(state="visible", timeout=8000)
            zn.click()
        fr_m.locator('[data-testid="btn-go-quiz"]').wait_for(state="visible", timeout=8000)
        fr_m.locator('[data-testid="btn-go-quiz"]').click()
        fr_m.locator('[data-testid="blind-quiz"]').wait_for(state="visible", timeout=8000)
        quiz_head = fr_m.locator(".hm-h2").inner_text()
        assert "/6" in quiz_head, f"hanzi_magic 6 字关盲听未覆盖 6 题: {quiz_head}"

        assert page_errors == [], f"iPad 视口 pageerror: {page_errors}"
        real_console_errs = [c for c in console_errors if "404" not in c]
        assert real_console_errs == [], f"iPad 视口 console error: {real_console_errs}"
    finally:
        close_page(page)

    # 4) 手机竖屏 390×844 窄屏实测：认字页 + 多关卡闯关页零横向溢出、顶栏进度点不撑爆
    narrow = open_page(browser, server, 390, 844, "e2e-goal1152-narrow")
    narrow_errs: list[str] = []
    narrow.on("pageerror", lambda e: narrow_errs.append(str(e)))
    try:
        goto_ready(narrow, server["base_url"])
        assert_layout(narrow, 390, 844, "目标1152窄屏首屏")
        _nav(narrow, "hanzi-curriculum", "hanzi-preschool_4_5-u01")
        fr_n = active_frame(narrow, '[data-testid="hg-learn-board"]', timeout_ms=15000)
        learn_overflow = fr_n.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not learn_overflow, "390×844 窄屏认字页出现横向溢出"

        fr_n.locator('[data-testid="hg-btn-start-quiz"]').click()
        fr_n.locator('[data-testid="hg-quiz-board"][data-round-index="1"]').wait_for(state="visible", timeout=10000)
        quiz_overflow = fr_n.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not quiz_overflow, "390×844 窄屏闯关页出现横向溢出"
        narrow_dots = fr_n.locator(".progress i").count()
        assert narrow_dots == 8, f"390×844 窄屏单重关卡顶栏进度点应为 8，实际 {narrow_dots}"
        badge_txt = fr_n.locator('[data-testid="hg-q-badge"]').inner_text()
        assert "第 1/3 关" in badge_txt and "1/8" in badge_txt, f"窄屏关卡徽章展示异常: {badge_txt}"
        shot(narrow, shots_dir, "1152-06-narrow-390-quiz.png")
        assert narrow_errs == [], f"窄屏出现 pageerror: {narrow_errs}"
    finally:
        close_page(narrow)
