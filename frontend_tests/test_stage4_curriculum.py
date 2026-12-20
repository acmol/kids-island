"""目标 #622：4～5 岁 12 周课程包 + 多包选课筛选 + 改大纲重生成直通前端主舞台 Playwright E2E。"""
from __future__ import annotations

import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn
import yaml

from backend.app.config import Settings
from backend.app.main import create_app
from generator.build_course import build_course_pack, parse_week_selector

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

REPO_ROOT = Path(__file__).resolve().parents[1]
CURRICULUM_PATH = REPO_ROOT / "curriculum" / "age-4-5.yaml"


def _click(fr, tid: str):
    fr.locator(f'[data-testid="{tid}"]').first.click(force=True)


def _wait(fr, tid: str, timeout: int = 9000):
    fr.locator(f'[data-testid="{tid}"]').first.wait_for(state="visible", timeout=timeout)


def _switch_to_age_4_5(page):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
    page.wait_for_selector('[data-testid="pack-tab-age-4-5"]')
    page.click('[data-testid="pack-tab-age-4-5"]')
    page.wait_for_selector('[data-testid="pack-tab-age-4-5"].active', timeout=8000)
    page.wait_for_selector('[data-testid="lesson-w12-science-lab"]', timeout=8000)


@pytest.mark.parametrize("viewport", [(1024, 768, "landscape"), (768, 1024, "portrait")])
def test_ipad_dual_viewport_age_4_5_catalog_filter_and_stages(server, browser, shots_dir, viewport):
    """iPad 横屏(1024×768)与竖屏(768×1024)：向后兼容 island + 切换 age-4-5 + 按周/领域筛选 + 4 领域代表课实测与截图。"""
    assert not server["external"]
    w, h, tag = viewport
    page = open_page(browser, server, w, h, f"stage4-vp-{tag}")
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        assert_layout(page, w, h, f"s4-home-{tag}")

        # 1. 默认包仍是 island，确保已有算术 28 关与编程 24 关完全保留
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        assert page.locator('[data-testid="lesson-arith-add-01"]').count() == 1
        assert page.locator('[data-testid="lesson-maze-stage-1"]').count() == 1

        # 2. 切换至 4～5 岁 12 周课程包，验证 12 周、阶段徽章、新字条与亲子延伸卡
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="pack-tab-age-4-5"].active', timeout=8000)
        page.wait_for_selector('[data-testid="lesson-w12-science-lab"]', timeout=8000)
        assert get_state(page)["packId"] == "age-4-5"
        total_cards = page.locator(".lesson-card").count()
        assert total_cards >= 77
        assert "日" in page.locator('[data-testid="week-hanzi-1"]').inner_text()
        page.locator('[data-testid="parent-tips-w1"] summary').click()
        page.wait_for_timeout(200)
        shot(page, shots_dir, f"stage4-catalog-{tag}.png")

        # 3. 按周次筛选（第 9 周）+ 按领域筛选（识字与表达）
        page.click('[data-testid="filter-week-9"]')
        page.wait_for_timeout(150)
        assert page.locator(".week-block").count() == 1
        assert page.locator('[data-testid="week-block-9"]').count() == 1
        page.click('[data-testid="filter-domain-literacy"]')
        page.wait_for_timeout(150)
        assert page.locator(".lesson-card").count() == 2
        assert page.locator('[data-testid="lesson-w09-literacy-flash"]').count() == 1

        # 切回全部周次 + 全部领域
        page.click('[data-testid="filter-week-all"]')
        page.click('[data-testid="filter-domain-all"]')
        page.wait_for_timeout(150)
        assert page.locator(".lesson-card").count() == total_cards

        # 4. 点播识字象形演变卡（w01-literacy-flash）
        page.click('[data-testid="lesson-w01-literacy-flash"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        fr = active_frame(page, '[data-testid="bigcard"]')
        page.wait_for_timeout(450)
        assert_layout(page, w, h, f"s4-flash-{tag}")
        assert "日" in fr.locator('[data-testid="meta"]').inner_text()
        assert fr.locator('[data-testid="bigcard"] svg').count() >= 1
        shot(page, shots_dir, f"stage4-flash-{tag}.png")

        # 5. 点播科普图卡 SVG（w01-science-svg）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.click('[data-testid="lesson-w01-science-lab"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        active_frame(page, '[data-testid="science-lab"]')
        page.wait_for_timeout(350)
        assert_layout(page, w, h, f"s4-science-svg-{tag}")
        shot(page, shots_dir, f"stage4-science-svg-{tag}.png")

        # 6. 点播 L3 循环迷宫（w09-coding-loop）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.click('[data-testid="filter-week-9"]')
        page.click('[data-testid="lesson-w09-coding-loop"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        active_frame(page, '[data-testid="grid"]')
        page.wait_for_timeout(400)
        assert_layout(page, w, h, f"s4-maze-{tag}")
        shot(page, shots_dir, f"stage4-maze-{tag}.png")

        assert not page_errors, f"控制台页面异常: {page_errors}"
    finally:
        close_page(page)


def test_age_4_5_math_and_literacy_clear_persists_stars_and_hanzi(server, browser, shots_dir):
    """在主舞台真实通关 age-4-5 数学点数与象形识字课，验证星星与已认汉字写入 SQLite。"""
    assert not server["external"]
    page = open_page(browser, server, 1024, 768, "stage4-play-db")
    try:
        goto_ready(page, server["base_url"])
        _switch_to_age_4_5(page)

        # 1) 通关 w01-math-count（3 轮：2、4、5）
        page.click('[data-testid="lesson-w01-math-count"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        fr = active_frame(page, '[data-testid="choice-2"]')
        for r_idx, ans in enumerate((2, 4, 5)):
            fr.wait_for_function(
                f"document.querySelectorAll('#progress i.done').length === {r_idx}",
                timeout=8000,
            )
            _wait(fr, f"choice-{ans}")
            _click(fr, f"choice-{ans}")
        page.wait_for_selector("#reward-pop.show", timeout=10000)
        page.wait_for_timeout(350)
        st = get_state(page)
        assert st["stars"] == 3
        pid = st["profileId"]
        rows = db_rows(server["db_path"], "SELECT pack_id, lesson_id, stars FROM results WHERE profile_id=?", (pid,))
        assert any(r["pack_id"] == "age-4-5" and r["lesson_id"] == "w01-math-count" and r["stars"] == 3 for r in rows)

        # 2) 通关 w01-literacy-flash（6 张象形卡片 + 5 道听音题），验证已认汉字写入 SQLite
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
        page.click('[data-testid="lesson-w01-literacy-flash"]')
        page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
        fr2 = active_frame(page, '[data-testid="next-card"]')
        # 逐张浏览 6 个汉字演变卡片进入听音挑战
        for _ in range(6):
            _wait(fr2, "next-card")
            _click(fr2, "next-card")
            page.wait_for_timeout(120)
        # 听音辨认 5 题（日、月、山、水 + 火和木双选）
        for q_idx, answers in enumerate((["日"], ["月"], ["山"], ["水"], ["火", "木"])):
            fr2.wait_for_function(
                f"document.querySelectorAll('#progress i.done').length === {q_idx}",
                timeout=8000,
            )
            for glyph in answers:
                _wait(fr2, f"tile-{glyph}")
                _click(fr2, f"tile-{glyph}")
                page.wait_for_timeout(120)
            if len(answers) > 1:
                _wait(fr2, "confirm")
                _click(fr2, "confirm")
        page.wait_for_function("window.__kidsIsland.getState().stars === 6", timeout=10000)
        hanzi_rows = db_rows(server["db_path"], "SELECT hanzi FROM known_hanzi WHERE profile_id=?", (pid,))
        known = {r["hanzi"] for r in hanzi_rows}
        assert set("日月山水火木") <= known, f"6 字应已写入 known_hanzi，实际={known}"
        shot(page, shots_dir, "stage4-literacy-cleared.png")
    finally:
        close_page(page)


def test_edit_curriculum_rebuild_and_play_in_stage_with_xss_safety(browser, shots_dir):
    """端到端核心验收：仅修改大纲 YAML 某周主题与汉字后重跑 build_course.py，不改任何框架代码直接在前台加载游玩，且防 XSS。"""
    tmp = Path(tempfile.mkdtemp(prefix="kids-s4-rebuild-"))
    uv = None
    thread = None
    try:
        courses_dir = tmp / "courses"
        # 先编译原始 12 周课程包
        build_course_pack(CURRICULUM_PATH, courses_dir)

        # 修改大纲副本第 3 周主题（带 XSS 探针）和汉字表，增量重生成第 3 周
        cur = yaml.safe_load(CURRICULUM_PATH.read_text("utf-8"))
        cur["require_full_hanzi_bank"] = False
        cur["weeks"][2]["title"] = "第 3 周 · 改大纲闪电课 <img src=x onerror=window.__xss=1>"
        cur["weeks"][2]["hanzi"] = ["电", "光", "云"]
        cur["hanzi_bank"].extend([
            {"id": "dian", "glyph": "电", "stage": "L1", "week": 3, "pinyin": "diàn", "meaning": "闪电", "say": "电，闪电的电"},
            {"id": "guang", "glyph": "光", "stage": "L1", "week": 3, "pinyin": "guāng", "meaning": "阳光", "say": "光，阳光的光"},
        ])
        edited_yaml = tmp / "edited-age-4-5.yaml"
        edited_yaml.write_text(yaml.safe_dump(cur, allow_unicode=True, sort_keys=False), "utf-8")
        res = build_course_pack(edited_yaml, courses_dir, weeks=parse_week_selector("3"))
        assert res["mode"] == "incremental" and res["rebuilt_weeks"] == [3]

        # 启动独立真实 FastAPI 服务（零修改框架代码）
        settings = Settings(
            db_path=tmp / "kids.db",
            courses_dir=courses_dir,
            templates_dir=REPO_ROOT / "templates",
            media_dir=REPO_ROOT / "media",
            frontend_dir=REPO_ROOT / "frontend",
            secret="rebuild-test-secret",
            allow_local_owner=True,
            ai_provider="none",
        )
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        app = create_app(settings)
        uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=uv.run, daemon=True)
        thread.start()
        for _ in range(120):
            if uv.started:
                break
            time.sleep(0.05)
        assert uv.started

        srv = {"base_url": f"http://127.0.0.1:{port}", "external": False}
        page = open_page(browser, srv, 1024, 768, "stage4-rebuild-user")
        try:
            goto_ready(page, srv["base_url"] + "/?pack=age-4-5")
            page.click('[data-testid="open-lessons"]')
            page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
            page.click('[data-testid="filter-week-3"]')
            page.wait_for_timeout(200)

            # XSS 探针绝不能执行，且应作为纯文本展示
            assert page.evaluate("Boolean(window.__xss)") is False
            w3_text = page.locator('[data-testid="week-block-3"]').inner_text()
            assert "改大纲闪电课" in w3_text and "<img" in w3_text
            assert "电" in page.locator('[data-testid="week-hanzi-3"]').inner_text()

            # 点播重新生成的第 3 周识字课，验证主舞台加载新字「电」并截图
            page.click('[data-testid="lesson-w03-literacy-flash"]')
            page.wait_for_selector('[data-testid="stage-iframe"]', timeout=10000)
            fr = active_frame(page, '[data-testid="bigcard"]')
            page.wait_for_timeout(400)
            assert "电" in fr.locator('[data-testid="meta"]').inner_text()
            assert "闪电" in fr.locator('[data-testid="meta"]').inner_text()
            assert fr.evaluate("Boolean(window.__xss)") is False
            shot(page, shots_dir, "stage4-rebuilt-week3-flash.png")
        finally:
            close_page(page)
    finally:
        if uv is not None:
            uv.should_exit = True
        if thread is not None:
            thread.join(5)
        shutil.rmtree(tmp, ignore_errors=True)
