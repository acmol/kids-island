"""目标 #686 算术动画小游戏（加/减/乘/除 + 28 关模块化课程）端到端测试。

覆盖：
1. 全部 28 关（6 阶 87 回合）的 JSON Schema 严格校验与数学答案一致性校验；
2. 非法参数（加/减/乘/除越界、缺必填项、多余字段）反向拒绝；
3. 独立模板（1024×768）：加（含凑十法）、减（含退位）、乘（盘子跳数）、除（轮流平分）真点击通关 + 答错自动分步引导 + 动画重播 + StageBridge 上报；
4. 主舞台（1024×768 横屏 & 768×1024 竖屏）：选课目录展示全部 28 关、连续玩通四则综合关 + 记分落库 + 错题本记录 + stage.act 联动 + 密集关卡零溢出校验 + 清晰脱敏截图；
5. 安全验证：prompt / title HTML 注入以纯文本渲染、不执行脚本。
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from conftest import (
    active_frame,
    assert_layout,
    close_page,
    db_rows,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
    push_command,
    shot,
)

ROOT = Path(__file__).resolve().parents[1]
ARITH_FILE = ROOT / "courses" / "island" / "weeks" / "arithmetic.json"
SCHEMA_FILE = ROOT / "templates" / "schemas" / "count_bond.json"


def load_schema():
    return json.loads(SCHEMA_FILE.read_text("utf-8"))


def load_arith_weeks():
    return json.loads(ARITH_FILE.read_text("utf-8"))["weeks"]


def emitted(fr):
    return fr.evaluate("window.StageBridge._emitted")


def wrongs(fr):
    return [d for n, d in emitted(fr) if n == "stage.wrong"]


def click(fr, tid):
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def wait_visible(fr, tid, timeout=9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def assert_frame_no_overflow(fr, label=""):
    m = fr.evaluate(
        "() => ({sw: document.documentElement.scrollWidth, sh: document.documentElement.scrollHeight, iw: innerWidth, ih: innerHeight})"
    )
    assert m["sw"] <= m["iw"] + 1 and m["sh"] <= m["ih"] + 1, f"{label} 模板内部溢出: {m}"
    # 触控热区 ≥ 56px
    boxes = fr.evaluate(
        "() => Array.from(document.querySelectorAll('.choice')).map(b => { const r = b.getBoundingClientRect(); return {w: r.width, h: r.height}; })"
    )
    for b in boxes:
        assert b["w"] >= 56 and b["h"] >= 56, f"{label} 选项按钮热区不足 56px: {b}"


# ---------------------------------------------------------------- 1. Schema 与数学完整性


def test_all_28_arithmetic_lessons_schema_and_math_integrity():
    schema = load_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    weeks = load_arith_weeks()
    assert len(weeks) == 6, "应分为 6 个递进阶段"
    lessons = [les for w in weeks for les in w["lessons"]]
    assert len(lessons) == 28, f"期望 28 关，实际 {len(lessons)}"

    seen_ids = set()
    ops_seen = set()
    has_make_ten = has_borrow_ten = has_plates = has_grid = False

    for les in lessons:
        assert les["id"] not in seen_ids
        seen_ids.add(les["id"])
        assert les["domain"] == "math" and les["kind"] == "template" and les["template"] == "count_bond"
        jsonschema.validate(les["args"], schema)

        for r in les["args"]["rounds"]:
            t = r["type"]
            ops_seen.add(t)
            if t == "add":
                ans = r["a"] + r["b"]
                assert ans in r["choices"], (les["id"], r)
                if r.get("make_ten"):
                    assert r["a"] < 10 and r["b"] < 10 and ans > 10
                    has_make_ten = True
            elif t == "sub":
                assert r["total"] > r["take"]
                ans = r["total"] - r["take"]
                assert ans in r["choices"], (les["id"], r)
                if r.get("borrow_ten"):
                    assert r["total"] > 10 and (r["total"] % 10) < r["take"]
                    has_borrow_ten = True
            elif t == "mul":
                ans = r["groups"] * r["per_group"]
                assert ans in r["choices"], (les["id"], r)
                if r.get("layout", "plates") == "plates":
                    has_plates = True
                elif r.get("layout") == "grid":
                    has_grid = True
            elif t == "div":
                assert r["total"] % r["groups"] == 0, (les["id"], r)
                ans = r["total"] // r["groups"]
                assert ans in r["choices"], (les["id"], r)
            elif t == "bond":
                assert 1 <= r["given"] < r["total"]

    assert {"add", "sub", "mul", "div", "bond"} <= ops_seen
    assert has_make_ten and has_borrow_ten and has_plates and has_grid


@pytest.mark.parametrize(
    "bad_round",
    [
        {"type": "add", "a": 3},
        {"type": "add", "a": 0, "b": 3},
        {"type": "add", "a": 20, "b": 3},
        {"type": "add", "a": 2, "b": 3, "extra_bad": 1},
        {"type": "sub", "total": 1, "take": 1},
        {"type": "sub", "total": 8, "take": 0},
        {"type": "mul", "groups": 0, "per_group": 3},
        {"type": "mul", "groups": 3, "per_group": 2, "layout": "circle"},
        {"type": "div", "total": 8, "groups": 1},
        {"type": "div", "total": 99, "groups": 3},
    ],
)
def test_schema_rejects_invalid_arithmetic_args(bad_round):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"rounds": [bad_round]}, load_schema())


# ---------------------------------------------------------------- 2. 独立模板四则动画通关（含错答引导与重播）


def test_arithmetic_direct_four_ops_playthrough_landscape(server, browser, shots_dir):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "arith-direct")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    args = {
        "title": "四则动画全体验",
        "theme": "meadow",
        "item": "strawberry:red",
        "rounds": [
            {"type": "add", "a": 8, "b": 5, "choices": [12, 13, 14], "make_ten": True, "item": "star:yellow"},
            {"type": "sub", "total": 13, "take": 5, "choices": [7, 8, 9], "borrow_ten": True, "item": "cookie:brown"},
            {"type": "mul", "groups": 3, "per_group": 2, "choices": [5, 6, 8], "layout": "plates", "item": "strawberry:red"},
            {"type": "div", "total": 12, "groups": 3, "choices": [3, 4, 5], "item": "apple:red"},
        ],
    }
    try:
        page.goto(f"{server['base_url']}/templates/count_bond.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        page.evaluate("(a) => window.StageBridge.init(a)", args)

        # Round 0: 加法 + 凑十法动画 + 答错引导
        wait_visible(page, "add-arena")
        assert_frame_no_overflow(page, "direct-add")
        click(page, "anim-action")
        page.wait_for_function("document.querySelector('[data-testid=\"add-arena\"]').dataset.merged === 'make-ten'", timeout=6000)
        assert page.locator('[data-testid="add-group-a"] .item').count() == 10
        assert page.locator('[data-testid="add-group-b"] .item').count() == 3
        shot(page, shots_dir, "arith-direct-01-add-maketen.png")
        click(page, "choice-12")  # 错答一次
        assert len(wrongs(page)) == 1
        page.wait_for_function("document.querySelectorAll('.add-arena .item.lit').length >= 3", timeout=6000)
        click(page, "choice-13")

        # Round 1: 减法 + 退位十框 + 拿走动画 + 答错引导
        wait_visible(page, "sub-arena")
        page.wait_for_function("document.querySelector('[data-testid=\"sub-arena\"]').dataset.taken === '5'", timeout=6000)
        assert_frame_no_overflow(page, "direct-sub")
        assert page.locator('[data-testid="sub-main"] .item.taking').count() == 5
        assert page.locator('[data-testid="sub-away"] .ghost-away').count() == 5
        for i in range(3):
            click(page, f"item-{i}")
        assert page.locator('[data-testid="counter"]').inner_text().endswith("3")
        shot(page, shots_dir, "arith-direct-02-sub-borrow.png")
        click(page, "choice-7")  # 错答一次
        assert len(wrongs(page)) == 2
        page.wait_for_function("document.querySelector('[data-testid=\"sub-arena\"]').dataset.taken === '5'", timeout=6000)
        click(page, "choice-8")

        # Round 2: 乘法盘子分组 + 按组跳数累加 + 答错引导
        wait_visible(page, "mul-arena")
        assert_frame_no_overflow(page, "direct-mul")
        for g in range(3):
            click(page, f"mul-group-{g}")
        assert page.locator(".mul-group.lit").count() == 3
        assert "2 → 4 → 6" in page.locator('[data-testid="counter"]').inner_text()
        shot(page, shots_dir, "arith-direct-03-mul-plates.png")
        click(page, "choice-5")  # 错答一次
        assert len(wrongs(page)) == 3
        click(page, "choice-6")

        # Round 3: 除法平均分装动画 + 重播 + 点击第 1 篮数数 + 答错引导
        wait_visible(page, "div-arena")
        page.wait_for_function("document.querySelector('[data-testid=\"div-arena\"]').dataset.dealt === '12'", timeout=8000)
        assert_frame_no_overflow(page, "direct-div")
        for b in range(3):
            assert page.locator(f'[data-testid="div-basket-{b}"] .item').count() == 4
        # 点击第 1 篮前 2 个实物数一数
        first_basket_items = page.locator('[data-testid="div-basket-0"] .item')
        first_basket_items.nth(0).click(force=True)
        first_basket_items.nth(1).click(force=True)
        assert "2" in page.locator('[data-testid="counter"]').inner_text()
        shot(page, shots_dir, "arith-direct-04-div-share.png")
        # 重播平分动画
        click(page, "anim-action")
        page.wait_for_function("document.querySelector('[data-testid=\"div-arena\"]').dataset.dealt === '12'", timeout=8000)
        click(page, "choice-3")  # 错答一次
        assert len(wrongs(page)) == 4
        click(page, "choice-4")

        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=15000)
        res = [d for n, d in emitted(page) if n == "lesson.result"]
        assert len(res) == 1
        r = res[0]
        assert r["template"] == "count_bond" and r["wrong_count"] == 4 and len(r["wrong_details"]) == 4
        assert {d["type"] for d in r["wrong_details"]} == {"add", "sub", "mul", "div"}
        assert 40 <= r["score"] < 100 and r["hints_used"] >= 4
        assert errors == []
    finally:
        close_page(page)


# ---------------------------------------------------------------- 3. 主舞台横屏 1024×768 选关、游玩、落库、错题与 stage.act


def test_arithmetic_main_stage_landscape_and_db_scoring(server, browser, shots_dir):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "arith-stage-land")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 1024, 768, "横屏首页")

        # 选课抽屉检查全部 28 个算术关卡可见
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.wait_for_timeout(300)
        arith_cards = page.locator('[data-testid^="lesson-arith-"]')
        assert arith_cards.count() == 28
        # 滚动到算术章节区域截图
        page.locator('[data-testid="lesson-arith-add-01"]').scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shot(page, shots_dir, "arith-land-00-lessons.png")
        page.click('[data-testid="close-lessons"]')

        # 打开「海底四则探险家」arith-all-02（覆盖 add凑十 / sub退位 / mul阵列 / div平分）
        open_lesson(page, "arith-all-02", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="add-arena"]')
        page.wait_for_timeout(450)
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        assert_layout(page, 1024, 768, "横屏四则加法")
        assert_frame_no_overflow(frame, "stage-land-add")

        # stage.act 联动触发加法凑十演示
        assert push_command(page, {"op": "stage.act", "action": "highlight_steps", "payload": {}})["status"] == 200
        frame.wait_for_function("document.querySelector('[data-testid=\"add-arena\"]').dataset.merged === 'make-ten'", timeout=6000)
        shot(page, shots_dir, "arith-land-01-add.png")
        # 故意错答 1 次（12），进错题本，再答对（13）
        click(frame, "choice-12")
        page.wait_for_timeout(300)
        click(frame, "choice-13")

        # Round 2: sub 12-5=7
        wait_visible(frame, "sub-arena")
        frame.wait_for_function("document.querySelector('[data-testid=\"sub-arena\"]').dataset.taken === '5'", timeout=6000)
        assert_frame_no_overflow(frame, "stage-land-sub")
        shot(page, shots_dir, "arith-land-02-sub.png")
        click(frame, "choice-7")

        # Round 3: mul grid 3×4=12
        wait_visible(frame, "mul-arena")
        click(frame, "mul-group-0")
        click(frame, "mul-group-1")
        assert_frame_no_overflow(frame, "stage-land-mul")
        shot(page, shots_dir, "arith-land-03-mul-grid.png")
        click(frame, "choice-12")

        # Round 4: div 12÷4=3
        wait_visible(frame, "div-arena")
        frame.wait_for_function("document.querySelector('[data-testid=\"div-arena\"]').dataset.dealt === '12'", timeout=8000)
        assert_frame_no_overflow(frame, "stage-land-div")
        shot(page, shots_dir, "arith-land-04-div.png")
        click(frame, "choice-3")

        # 等待落库与星星奖励弹窗
        page.wait_for_selector("#reward-pop.show", timeout=20000)
        page.wait_for_timeout(300)
        shot(page, shots_dir, "arith-land-05-reward.png")
        st = get_state(page)
        pid = st["profileId"]
        rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars, wrong_count FROM results WHERE profile_id=? ORDER BY id", (pid,))
        assert len(rows) == 1 and rows[0]["lesson_id"] == "arith-all-02"
        assert rows[0]["wrong_count"] == 1 and rows[0]["stars"] >= 1
        wb = db_rows(server["db_path"], "SELECT lesson_id, detail FROM wrong_items WHERE profile_id=?", (pid,))
        assert len(wb) >= 1 and wb[0]["lesson_id"] == "arith-all-02"
        assert json.loads(wb[0]["detail"])["type"] == "add"

        # 连续玩第 2 关：arith-add-01（0 错通关拿 3 星，验证无 AI 连续闯关攒星）
        open_lesson(page, "arith-add-01", '[data-testid="stage-iframe"]')
        frame2 = active_frame(page, '[data-testid="count-bond"][data-round="0"]')
        wait_visible(frame2, "choice-3")
        click(frame2, "choice-3")
        frame2.wait_for_selector('[data-testid="count-bond"][data-round="1"]', timeout=9000)
        click(frame2, "choice-4")
        frame2.wait_for_selector('[data-testid="count-bond"][data-round="2"]', timeout=9000)
        click(frame2, "choice-5")
        page.wait_for_function("window.__kidsIsland.getState().rewards.celebrateCount >= 2", timeout=20000)
        rows2 = db_rows(server["db_path"], "SELECT lesson_id, score, stars, wrong_count FROM results WHERE profile_id=? ORDER BY id", (pid,))
        assert len(rows2) == 2 and rows2[1] == {"lesson_id": "arith-add-01", "score": 100, "stars": 3, "wrong_count": 0}
        assert get_state(page)["stars"] == rows2[0]["stars"] + 3
        assert errors == []
    finally:
        close_page(page)


# ---------------------------------------------------------------- 4. iPad 竖屏 768×1024 四则全流程 + 密集关卡零溢出


def test_arithmetic_ipad_portrait_and_dense_levels(server, browser, shots_dir):
    assert not server["external"]
    page = open_page(browser, server, 768, 1024, "arith-stage-port")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, 768, 1024, "竖屏首页")

        # 竖屏选课抽屉
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.locator('[data-testid="lesson-arith-mul-01"]').scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        shot(page, shots_dir, "arith-port-00-lessons.png")
        page.click('[data-testid="close-lessons"]')

        # 竖屏玩通 arith-all-01（6+4, 9-4, 3×2 plates, 6÷2）
        open_lesson(page, "arith-all-01", '[data-testid="stage-iframe"]')
        frame = active_frame(page, '[data-testid="add-arena"]')
        page.wait_for_timeout(450)
        assert_layout(page, 768, 1024, "竖屏四则加法")
        assert_frame_no_overflow(frame, "port-add")
        click(frame, "anim-action")
        frame.wait_for_function("document.querySelector('[data-testid=\"add-arena\"]').dataset.merged === '1'", timeout=5000)
        shot(page, shots_dir, "arith-port-01-add.png")
        click(frame, "choice-10")

        wait_visible(frame, "sub-arena")
        frame.wait_for_function("document.querySelector('[data-testid=\"sub-arena\"]').dataset.taken === '4'", timeout=6000)
        assert_layout(page, 768, 1024, "竖屏四则减法")
        assert_frame_no_overflow(frame, "port-sub")
        shot(page, shots_dir, "arith-port-02-sub.png")
        click(frame, "choice-5")

        wait_visible(frame, "mul-arena")
        click(frame, "mul-group-0")
        click(frame, "mul-group-1")
        assert_layout(page, 768, 1024, "竖屏四则乘法")
        assert_frame_no_overflow(frame, "port-mul")
        shot(page, shots_dir, "arith-port-03-mul.png")
        click(frame, "choice-6")

        wait_visible(frame, "div-arena")
        frame.wait_for_function("document.querySelector('[data-testid=\"div-arena\"]').dataset.dealt === '6'", timeout=6000)
        assert_layout(page, 768, 1024, "竖屏四则除法")
        assert_frame_no_overflow(frame, "port-div")
        shot(page, shots_dir, "arith-port-04-div.png")
        click(frame, "choice-3")

        page.wait_for_selector("#reward-pop.show", timeout=20000)

        # 密集关卡压力测试：5×6 阵列 & 20÷4 除法在横竖屏均零溢出
        for w, h, tag in [(768, 1024, "port"), (1024, 768, "land")]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(250)
            open_lesson(page, "arith-mul-05", '[data-testid="stage-iframe"]')
            fm = active_frame(page, '[data-testid="mul-arena"]')
            page.wait_for_timeout(350)
            assert_frame_no_overflow(fm, f"dense-mul-05-{tag}")
            open_lesson(page, "arith-div-04", '[data-testid="stage-iframe"]')
            fd = active_frame(page, '[data-testid="div-arena"]')
            fd.wait_for_function("document.querySelector('[data-testid=\"div-arena\"]').dataset.dealt === '15'", timeout=8000)
            assert_frame_no_overflow(fd, f"dense-div-04-{tag}")
        assert errors == []
    finally:
        close_page(page)


# ---------------------------------------------------------------- 5. 安全验证：prompt / title XSS 注入纯文本渲染


def test_arithmetic_xss_prompt_safety(server, browser):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "arith-xss")
    try:
        page.goto(f"{server['base_url']}/templates/count_bond.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        evil = '<img src=x onerror="window.__arithXss=1">3+2=?'
        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {"title": evil[:30], "rounds": [{"type": "add", "a": 3, "b": 2, "choices": [4, 5, 6], "prompt": evil}]},
        )
        page.wait_for_timeout(400)
        assert page.locator("img").count() == 0
        assert page.evaluate("window.__arithXss") is None
        assert page.locator('[data-testid="prompt"]').inner_text() == evil
    finally:
        close_page(page)
