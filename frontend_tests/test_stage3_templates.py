"""阶段 3 验收 E2E：6 个通用模板的真实玩通。

两条路径：
1. 直接加载 /templates/<id>.html（iPad 横屏 1024×768），用真点击玩通，断言上报的 stage.wrong / lesson.result 与关键 UI 状态；
2. 在阶段 2 主舞台里经 /api/stage/command 的 stage.show 推送同一份参数，玩通后断言 lesson-result 真实落库。
另有 Schema 校验与反向（非法参数应被拒）。
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from conftest import (
    active_frame,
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
TEMPLATES = ["count_bond", "pattern_strip", "flash_card", "science_lab", "ai_theater", "block_maze", "classify_lab"]


def load_schema(tid):
    return json.loads((ROOT / "templates" / "schemas" / f"{tid}.json").read_text("utf-8"))


def load_examples(tid):
    return json.loads((ROOT / "templates" / "schemas" / "examples" / f"{tid}.json").read_text("utf-8"))


def example(tid, idx=0):
    return load_examples(tid)[idx]["args"]


# ---------------------------------------------------------------- Schema


@pytest.mark.parametrize("tid", TEMPLATES)
def test_schema_valid_and_examples_pass(tid):
    schema = load_schema(tid)
    jsonschema.Draft202012Validator.check_schema(schema)
    exs = load_examples(tid)
    assert len(exs) >= 2, "每个模板至少两组不同主题的样例"
    for ex in exs:
        jsonschema.validate(ex["args"], schema)
    themes = {json.dumps(e["args"], ensure_ascii=False) for e in exs}
    assert len(themes) == len(exs)


BAD_ARGS = {
    "count_bond": {"rounds": [{"type": "count", "count": 99}]},
    "pattern_strip": {"rounds": [{"pattern": "AB1"}]},
    "flash_card": {"cards": []},
    "science_lab": {"lab": "bad_lab"},
    "ai_theater": {"world": "bad_world"},
    "block_maze": {"levels": [{"map": ["SG"], "allow": ["jump"]}]},
    "classify_lab": {"categories": [{"id": "a", "name": "x"}], "features": [], "train": []},
}


@pytest.mark.parametrize("tid", TEMPLATES)
def test_schema_rejects_bad_args(tid):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(BAD_ARGS[tid], load_schema(tid))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**example(tid), "unknown_field": 1}, load_schema(tid))


def test_templates_are_self_contained():
    for tid in TEMPLATES:
        html = (ROOT / "templates" / f"{tid}.html").read_text("utf-8")
        assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
        assert "<script src" not in html and "<link" not in html.replace('rel="icon"', "")
        assert "Kit" in html


# ---------------------------------------------------------------- 玩通驱动


def emitted(fr):
    return fr.evaluate("window.StageBridge._emitted")


def wrongs(fr):
    return [d for n, d in emitted(fr) if n == "stage.wrong"]


def result_of(fr):
    res = [d for n, d in emitted(fr) if n == "lesson.result"]
    assert len(res) == 1, f"lesson.result 应恰好一条: {res}"
    return res[0]


def click(fr, tid):
    # 呼吸动画的按钮 Playwright 永远等不到“稳定”，force 仍是真实坐标点击
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def wait_visible(fr, tid, timeout=9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def play_count_bond(fr, page, shots=None):
    wait_visible(fr, "choice-3")
    click(fr, "choice-3")  # 故意先答错
    assert len(wrongs(fr)) == 1
    for i in range(4):
        click(fr, f"item-{i}")
    assert fr.locator(".item.lit").count() == 4
    assert fr.locator('[data-testid="counter"]').inner_text().strip().endswith("4")
    if shots:
        shots("count")
    click(fr, "choice-4")
    wait_visible(fr, "choice-7")
    for i in range(7):
        click(fr, f"item-{i}")
    click(fr, "choice-7")
    wait_visible(fr, "bond-check")
    click(fr, "bond-check")  # 一个都没放，先错一次
    assert len(wrongs(fr)) == 2
    for j in range(4):
        fr.locator(f'[data-pool="{j}"]').click()
    assert fr.locator('[data-testid="plate-right"] .item').count() == 4
    if shots:
        shots("bond")
    click(fr, "bond-check")
    return 2


def play_pattern_strip(fr, page, shots=None):
    # 样例参数用 sequence 给出，答案已知
    def pick(spec):
        key = fr.evaluate("(s) => Kit.tokenKey(s)", spec)
        fr.locator(f'.opt[data-key="{key}"]').first.click()

    wait_visible(fr, "strip")
    assert fr.locator(".cell.blank").count() == 1
    pick("circle:red")  # 期望 star:yellow，先错
    assert len(wrongs(fr)) == 1
    if shots:
        shots("pattern")
    pick("star:yellow")
    fr.wait_for_function("document.querySelectorAll('.cell.blank').length === 2", timeout=9000)
    pick("star:red")
    pick("heart:pink")
    return 1


def play_flash_card(fr, page, shots=None):
    wait_visible(fr, "bigcard")
    click(fr, "play-evolution")
    page.wait_for_timeout(1200)
    if shots:
        shots("flash-learn")
    click(fr, "hear")
    for _ in range(3):
        click(fr, "next-card")
        page.wait_for_timeout(150)
    wait_visible(fr, "tiles")
    click(fr, "tile-月")  # 题目要日，先错
    assert len(wrongs(fr)) == 1
    click(fr, "tile-日")
    wait_visible(fr, "confirm")  # 第 2 题是多选，才有“选好了”
    click(fr, "tile-月")
    click(fr, "tile-山")
    if shots:
        shots("flash-quiz")
    click(fr, "confirm")
    return 1


def play_science_lab(fr, page, shots=None):
    wait_visible(fr, "lab-act-1")
    click(fr, "lab-act-1")
    page.wait_for_timeout(150)
    click(fr, "lab-act-2")
    page.wait_for_timeout(150)
    if shots:
        shots("science-lab")
    click(fr, "lab-act-3")
    wait_visible(fr, "lab-complete")
    return 0


def play_ai_theater(fr, page, shots=None):
    wait_visible(fr, "prompt-0")
    click(fr, "prompt-0")
    page.wait_for_timeout(150)
    click(fr, "prompt-3")
    page.wait_for_timeout(200)
    if shots:
        shots("ai-theater")
    click(fr, "theater-finish")
    wait_visible(fr, "theater-complete")
    return 0


def build(fr, codes):
    for c in codes:
        click(fr, {"f": "pal-forward", "l": "pal-left", "r": "pal-right"}[c])


def play_block_maze(fr, page, shots=None):
    wait_visible(fr, "pal-forward")
    build(fr, "fff")
    click(fr, "run")
    fr.wait_for_function("document.querySelector('[data-testid=\"robot\"]').dataset.pos === '3,0'", timeout=9000)
    # 第 2 关：迷宫有墙。先撞墙一次
    fr.wait_for_function("document.querySelectorAll('[data-testid=\"grid\"] [data-testid=\"goal\"]').length > 0 && !document.querySelector('[data-testid=\"program\"] .blk')", timeout=12000)
    build(fr, "ff")
    click(fr, "run")
    fr.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'stage.wrong')", timeout=9000)
    assert len(wrongs(fr)) == 1
    page.wait_for_timeout(900)
    click(fr, "clear")
    build(fr, "frflfrf")
    if shots:
        shots("maze")
    click(fr, "run")
    return 1


def play_classify_lab(fr, page, shots=None):
    wait_visible(fr, "sample")
    before = fr.evaluate("window.__lab.weights().W")
    first = True
    for _ in range(4):
        wait_visible(fr, "sample")
        label = fr.locator('[data-testid="sample"]').get_attribute("data-label")
        if first:
            other = fr.locator('[data-testid^="label-"]').evaluate_all("els => els.map(e => e.dataset.cat)")
            wrong = next(c for c in other if c != label)
            click(fr, f"label-{wrong}")
            assert len(wrongs(fr)) == 1
            first = False
        sname = fr.locator('[data-testid="sample-name"]').inner_text()
        click(fr, f"label-{label}")
        fr.wait_for_function("(n) => document.querySelector('[data-testid=\"sample-name\"]') === null || document.querySelector('[data-testid=\"sample-name\"]').textContent !== n || document.querySelector('[data-testid=\"start-test\"]')", arg=sname, timeout=9000)
    mid = fr.evaluate("window.__lab.weights().W")
    assert mid != before
    if shots:
        shots("classify-brain")
    wait_visible(fr, "start-test")
    click(fr, "start-test")
    corrected = 0
    for _ in range(2):
        wait_visible(fr, "agree")
        truth = fr.locator('[data-testid="sample"]').get_attribute("data-label")
        guess = fr.locator('[data-testid="bubble"]').get_attribute("data-guess")
        if guess == truth:
            click(fr, "agree")
        else:
            w0 = fr.evaluate("window.__lab.weights().W")
            click(fr, f"label-{truth}")
            w1 = fr.evaluate("window.__lab.weights().W")
            assert w0 != w1, "纠错必须真的更新权重"
            corrected += 1
            if shots:
                shots("classify-fix")
        fr.wait_for_function("(c) => !document.querySelector('[data-testid=\"agree\"]') || document.querySelector('[data-testid=\"sample-name\"]').textContent !== c", arg=fr.locator('[data-testid="sample-name"]').inner_text(), timeout=9000)
    assert corrected >= 1, "样例应让 AI 至少猜错一次以演示纠错"
    return 1


PLAY = {
    "count_bond": play_count_bond,
    "pattern_strip": play_pattern_strip,
    "flash_card": play_flash_card,
    "science_lab": play_science_lab,
    "ai_theater": play_ai_theater,
    "block_maze": play_block_maze,
    "classify_lab": play_classify_lab,
}

LESSON = {
    "count_bond": "w01-math-count",
    "pattern_strip": "w04-math-pattern",
    "flash_card": "w01-literacy-flash",
    "science_lab": "w01-science-lab",
    "ai_theater": "w03-story-ai",
    "block_maze": "w01-coding-maze",
    "classify_lab": "w04-coding-classify",
}


def pack_lessons():
    pack = json.loads((ROOT / "courses" / "age-4-5" / "course-pack.json").read_text("utf-8"))
    return {les["id"]: les for w in pack["weeks"] for les in w["lessons"]}


# 7 个模板的确定性玩通用例参数（与 PLAY[tid] 精准对应，同时均经 Schema 校验；不依赖已移除的体验关）
ARGS = {
    "count_bond": {
        "title": "数一数小鸡蛋",
        "theme": "meadow",
        "item": "egg",
        "rounds": [
            {"type": "count", "count": 4, "choices": [3, 4, 5]},
            {"type": "count", "count": 7, "choices": [6, 7, 9], "item": "apple:red"},
            {"type": "bond", "total": 6, "given": 2, "extra": 2},
        ],
    },
    "pattern_strip": {
        "title": "排排队",
        "rounds": [
            {"sequence": ["circle:red", "star:yellow", "circle:red", "star:yellow", "circle:red", "star:yellow"], "blanks": [5]},
            {"sequence": ["star:red", "star:red", "heart:pink", "star:red", "star:red", "heart:pink", "star:red", "star:red", "heart:pink"], "blanks": [7, 8]},
        ],
    },
    "flash_card": {
        "title": "象形字小课堂",
        "phase": "both",
        "seed": 3,
        "cards": [
            {"id": "sun", "glyph": "日", "say": "日，太阳的日", "pinyin": "rì", "meaning": "太阳", "evolution": [{"caption": "图画", "token": "sun:yellow"}, {"caption": "今字", "glyph": "日"}]},
            {"id": "moon", "glyph": "月", "say": "月，月亮的月", "pinyin": "yuè", "meaning": "月亮", "evolution": [{"caption": "图画", "token": "moon:yellow"}, {"caption": "今字", "glyph": "月"}]},
            {"id": "mountain", "glyph": "山", "say": "山，大山的山", "pinyin": "shān", "meaning": "山", "evolution": [{"caption": "图画", "token": "mountain:green"}, {"caption": "今字", "glyph": "山"}]},
        ],
        "quiz": {
            "options": 3,
            "questions": [
                {"say": "请找出：日", "answers": ["sun"], "options": ["sun", "moon", "mountain"]},
                {"say": "请找出：月 和 山", "answers": ["moon", "mountain"], "options": ["sun", "moon", "mountain"]},
            ],
        },
    },
    "science_lab": {
        "title": "小水滴造雨机",
        "theme": "meadow",
        "lab": "rain_cycle",
        "intro": "把太阳拖到小河上方晒一晒，一起造一场神奇的小雨吧！",
        "takeaway": "太阳晒水变白云，风吹聚成大乌云，下雨浇花出彩虹，这就是神奇的水循环！",
    },
    "ai_theater": {
        "title": "小熊月球大冒险",
        "theme": "night",
        "world": "meadow",
        "hero": "bear",
        "vehicle": "none",
        "props": [],
        "intro": "小熊乐乐准备去探险啦！开口说“开挖掘机”“飞去月球”或点下面按钮一起编故事！",
        "prompts": [
            {"id": "p-exc", "label": "让小熊开挖掘机", "action": "vehicle:excavator", "say": "酷！黄色大挖掘机开来啦，点一下还能挥动铲斗！"},
            {"id": "p-wings", "label": "装上彩虹大翅膀", "action": "prop:wings", "say": "哇！彩虹大翅膀展开，准备起飞咯！"},
            {"id": "p-dino", "label": "叫上小恐龙一起去", "action": "prop:dino_pal", "say": "小恐龙蹦上副驾驶，大喊出发！"},
            {"id": "p-space", "label": "轰隆隆飞去奶酪月球", "action": "world:space", "say": "3、2、1 点火升空！点右上角奶酪月球挖宝藏吧！"},
        ],
        "min_beats": 2,
    },
    "block_maze": {
        "title": "小机器人回家",
        "theme": "meadow",
        "levels": [
            {"map": ["S..G"], "dir": "E", "allow": ["forward"], "max_blocks": 4, "prompt": "让机器人走到旗子那里"},
            {"map": ["S.#", "#..", "#.G"], "dir": "E", "allow": ["forward", "left", "right"], "max_blocks": 8},
        ],
    },
    "classify_lab": {
        "title": "教小 AI 认动物",
        "theme": "meadow",
        "categories": [
            {"id": "bird", "name": "鸟", "token": "bird:blue"},
            {"id": "pet", "name": "毛毛兽", "token": "paw:brown"},
        ],
        "features": [
            {"id": "wings", "name": "有翅膀"},
            {"id": "fly", "name": "会飞"},
            {"id": "feather", "name": "有羽毛"},
            {"id": "fur", "name": "有毛毛"},
            {"id": "legs", "name": "四条腿"},
        ],
        "train": [
            {"id": "sparrow", "name": "麻雀", "token": "bird:brown", "features": ["wings", "fly", "feather"], "label": "bird"},
            {"id": "dog", "name": "小狗", "token": "dog:brown", "features": ["fur", "legs"], "label": "pet"},
            {"id": "eagle", "name": "老鹰", "token": "eagle:brown", "features": ["wings", "fly", "feather"], "label": "bird"},
            {"id": "cat", "name": "小猫", "token": "cat:orange", "features": ["fur", "legs"], "label": "pet"},
        ],
        "test": [
            {"id": "duck", "name": "小鸭子", "token": "duck:yellow", "features": ["wings", "feather"], "label": "bird"},
            {"id": "bat", "name": "蝙蝠", "token": "bat:purple", "features": ["wings", "fly", "fur"], "label": "pet"},
        ],
    },
}


@pytest.mark.parametrize("tid", TEMPLATES)
def test_pack_lessons_match_schema(tid):
    les = pack_lessons()[LESSON[tid]]
    assert les["template"] == tid
    jsonschema.validate(les["args"], load_schema(tid))
    jsonschema.validate(ARGS[tid], load_schema(tid))


EXPECT_WRONG = {"count_bond": 2, "pattern_strip": 1, "flash_card": 1 + 0, "science_lab": 0, "ai_theater": 0, "block_maze": 1, "classify_lab": 1}


@pytest.mark.parametrize("tid", TEMPLATES)
def test_direct_playthrough_ipad_landscape(server, browser, shots_dir, tid):
    assert not server["external"], "直接加载用例需要本地服务；测试环境见 test_stage3_testenv.py"
    page = open_page(browser, server, 1024, 768, f"s3-direct-{tid}")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(f"{server['base_url']}/templates/{tid}.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        page.evaluate("(a) => window.StageBridge.init(a)", ARGS[tid])
        page.wait_for_timeout(600)
        # 横屏无滚动、无溢出
        m = page.evaluate("() => ({sw: document.documentElement.scrollWidth, sh: document.documentElement.scrollHeight, iw: innerWidth, ih: innerHeight})")
        assert m["sw"] <= m["iw"] and m["sh"] <= m["ih"], m
        shot(page, shots_dir, f"s3-{tid}-00-landscape.png")

        def shots(name):
            shot(page, shots_dir, f"s3-{tid}-{name}.png")

        PLAY[tid](page, page, shots)
        page.wait_for_function("window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout=20000)
        res = result_of(page)
        assert res["template"] == tid
        assert res["wrong_count"] == EXPECT_WRONG[tid], res
        assert len(res["wrong_details"]) == res["wrong_count"]
        if EXPECT_WRONG[tid] == 0:
            assert res["score"] == 100 and res["attempts"] >= 1 and res["duration_sec"] >= 1
        else:
            assert 40 <= res["score"] < 100 and res["attempts"] >= 1 and res["duration_sec"] >= 1
        assert len(wrongs(page)) == res["wrong_count"]
        if tid == "flash_card":
            assert set(res["learned_chars"]) >= {"日", "月", "山"}
        page.wait_for_timeout(500)
        shot(page, shots_dir, f"s3-{tid}-99-done.png")
        assert errors == []
    finally:
        close_page(page)


@pytest.mark.parametrize("tid", TEMPLATES)
def test_second_example_renders_without_errors(server, browser, tid):
    """同一模板换一组完全不同主题的参数，必须能渲染（解耦验证）。"""
    page = open_page(browser, server, 1024, 768, f"s3-ex2-{tid}")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(f"{server['base_url']}/templates/{tid}.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        args = example(tid, 1)
        page.evaluate("(a) => window.StageBridge.init(a)", args)
        page.wait_for_timeout(600)
        badge = page.locator('[data-testid="badge"]').inner_text()
        assert badge == args.get("title", badge)
        assert page.locator("#main *").count() > 3
        assert errors == []
    finally:
        close_page(page)


# ---------------------------------------------------------------- 主舞台内玩通


DOMAIN = {
    "count_bond": "math",
    "pattern_strip": "math",
    "flash_card": "literacy",
    "science_lab": "science",
    "ai_theater": "story",
    "block_maze": "coding",
    "classify_lab": "coding",
}


@pytest.mark.parametrize("tid", TEMPLATES)
def test_playthrough_inside_stage2_main_stage(server, browser, shots_dir, tid):
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, f"s3-stage-{tid}")
    try:
        goto_ready(page, server["base_url"])
        assert push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": tid,
                "args": ARGS[tid],
                "lesson_id": LESSON[tid],
                "pack_id": "age-4-5",
                "domain": DOMAIN[tid],
            },
        )["status"] == 200
        page.wait_for_selector(f'[data-testid="stage-iframe"][data-template="{tid}"]', timeout=15000)
        frame = active_frame(page, '[data-testid="badge"]')
        page.wait_for_timeout(700)
        st = get_state(page)
        assert st["stage"]["kind"] == "template" and st["stage"]["template"] == tid
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        shot(page, shots_dir, f"s3-stage-{tid}-00.png")
        PLAY[tid](frame, page, lambda name: shot(page, shots_dir, f"s3-stage-{tid}-{name}.png"))
        pid = get_state(page)["profileId"]
        try:
            page.wait_for_selector("#reward-pop.show", timeout=25000)
        except Exception:
            print("DIAG emitted", emitted(frame)[-3:], "logs", getattr(page, "_kids_logs", [])[-10:], "msgs", page.evaluate("window.__msgLog")[-6:])
            raise
        deadline_rows = db_rows(server["db_path"], "SELECT lesson_id, score, stars, wrong_count FROM results WHERE profile_id=?", (pid,))
        assert len(deadline_rows) == 1, (deadline_rows, emitted(frame), getattr(page, "_kids_logs", [])[-8:])
        assert deadline_rows[0]["wrong_count"] == EXPECT_WRONG[tid]
        assert deadline_rows[0]["stars"] >= 1
        events = db_rows(server["db_path"], "SELECT COUNT(*) AS n FROM events WHERE profile_id=? AND event='stage.wrong'", (pid,)) if _has_events(server) else None
        if events is not None:
            assert events[0]["n"] >= EXPECT_WRONG[tid]
        page.wait_for_timeout(800)
        shot(page, shots_dir, f"s3-stage-{tid}-99-reward.png")
        if tid == "flash_card":
            known = db_rows(server["db_path"], "SELECT hanzi FROM known_hanzi WHERE profile_id=? ORDER BY hanzi", (pid,))
            assert {r["hanzi"] for r in known} >= {"日", "月", "山"}
    finally:
        close_page(page)


def _has_events(server):
    try:
        rows = db_rows(server["db_path"], "SELECT name FROM sqlite_master WHERE type='table' AND name='events'")
        return bool(rows)
    except Exception:
        return False


def test_stage_act_demo_steps(server, browser, shots_dir):
    """stage.act 能驱动 count_bond 的“波波逐个高亮带数”分步演示。"""
    page = open_page(browser, server, 1024, 768, "s3-act")
    try:
        goto_ready(page, server["base_url"])
        assert push_command(
            page,
            {
                "op": "stage.show",
                "kind": "template",
                "template": "count_bond",
                "args": ARGS["count_bond"],
                "lesson_id": LESSON["count_bond"],
                "pack_id": "age-4-5",
                "domain": "math",
            },
        )["status"] == 200
        page.wait_for_selector('[data-testid="stage-iframe"][data-template="count_bond"]', timeout=15000)
        frame = active_frame(page, '[data-testid="choice-3"]')
        page.wait_for_timeout(500)
        assert push_command(page, {"op": "stage.act", "action": "highlight_steps", "payload": {"steps": [1, 2, 3]}})["status"] == 200
        frame.wait_for_function("document.querySelectorAll('.field .item.lit').length === 3", timeout=9000)
        ticks = frame.evaluate("Array.from(document.querySelectorAll('.field .item.lit .tick')).map(t => t.textContent)")
        assert ticks == ["1", "2", "3"]
        shot(page, shots_dir, "s3-stage-act-highlight-steps.png")
    finally:
        close_page(page)
