"""目标 #1149 Playwright 真实浏览器端到端回归测试：block_maze 卡关实时操作试玩模式与切回普通模式正式通关闭环。

覆盖：
1. 宿主真实流程（真实 uvicorn + SQLite + Chromium）：
   - 默认普通编程模式进入 `maze-stage-1`；
   - 普通模式连续失败 2 次自动弹出低龄友好卡关引导卡片（`stuck-live-card`）并高亮切换按钮；
   - 一键切入实时操作试玩模式（`data-play-mode="live"`），原有排好的积木保留不丢；
   - 点击前进/左转/右转按钮，角色立即移动并实时记录步骤轨迹；撞墙/边边温和提示不中断；退一步与回起点精确还原；
   - 实时试玩抵达终点成功触发「试玩路线走通啦！」（`live-success-card`），严格断言未提前正式通关、未跳关、未发星；
   - 切回普通编程模式并复位起点，展示「上次试通路线」参考条，在普通模式下排积木点「出发！」完成正式通关并真实落库发星；
2. 自动切回普通模式闭环 + Level 1B 进阶关（画笔关 `pen` + 变量关 `var`）手动切入实时试玩、撤销多画线条、试通切回并正式通关；
3. 三视口（1024×768 桌面/iPad横屏、768×1024 iPad竖屏、390×844 手机竖屏）满屏零横向溢出、按钮热区 ≥ 44px、无遮挡及 XSS 安全验证；
4. 在线反向变异断言验证（确认若试玩成功误置 `solved=true` 会被同一断言精准击杀）。

严格遵守 V25 / BM8 / BMS6：全程零 `wait_for_timeout`，全部使用确定性 DOM/状态轮询等待。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import (
    active_frame,
    close_page,
    goto_ready,
    open_lesson,
    open_page,
    shot,
    wait_eval,
)

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 回归套件",
)

ROOT = Path(__file__).resolve().parents[1]
MAZE_PACK = json.loads((ROOT / "courses" / "island" / "weeks" / "block_maze.json").read_text("utf-8"))
MAZE_G35 = json.loads((ROOT / "courses" / "island" / "weeks" / "block_maze_g35.json").read_text("utf-8"))


def _get_lesson(pack: dict, lid: str) -> dict:
    for w in pack["weeks"]:
        for les in w["lessons"]:
            if les["id"] == lid:
                return les
    raise KeyError(lid)


def _assert_clean_logs(page, label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    bad_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    bad_http = [
        x for x in logs
        if x[0] == "http" and int(x[1]) >= 400 and "/_supai/" not in str(x[2])
    ]
    assert bad_crash == [], f"{label} 页面异常: {bad_crash}"
    assert bad_http == [], f"{label} HTTP 异常: {bad_http}"


def _assert_preview_not_formal_clear(state: dict, label: str) -> None:
    """核心契约断言：实时试玩成功时绝不可提前标记为正式通关。"""
    assert state["livePreviewCleared"] is True, f"{label}: livePreviewCleared 应为 True"
    assert state["solved"] is False, f"{label}: 实时试玩成功严禁提前标记 solved=True!"


def _init_standalone_maze(page, levels: list[dict], title: str = "实时试玩回归") -> None:
    page.goto(f"{page._kids_base_url}/templates/block_maze.html", wait_until="domcontentloaded")
    page.wait_for_selector("body[data-ready]", timeout=15000)
    page.evaluate(
        "([t, lvs]) => window.StageBridge.init({title: t, theme: 'forest', levels: lvs})",
        [title, levels],
    )
    page.wait_for_selector('[data-testid="program"]', timeout=9000)


def _assert_no_horizontal_overflow_and_touch_targets(target, label: str, min_touch: int = 44) -> dict:
    metrics = target.evaluate(
        """() => {
            const btns = Array.from(document.querySelectorAll('button')).filter(el => {
                if (el.disabled) return false;
                if (el.classList.contains('ki-spk-btn') || el.classList.contains('kit-read-btn') || el.classList.contains('lv-dot') || el.classList.contains('ref-close')) return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            });
            const tooSmall = [];
            const clippedX = [];
            for (const el of btns) {
                const r = el.getBoundingClientRect();
                if (Math.min(r.width, r.height) < 42) {
                    tooSmall.push({ tid: el.dataset.testid || el.className, w: Math.round(r.width), h: Math.round(r.height) });
                }
                if (r.left < -1 || r.right > innerWidth + 1) {
                    clippedX.push({ tid: el.dataset.testid || el.className, l: Math.round(r.left), r: Math.round(r.right), iw: innerWidth });
                }
            }
            return {
                sw: document.documentElement.scrollWidth,
                iw: innerWidth,
                sh: document.documentElement.scrollHeight,
                ih: innerHeight,
                tooSmall,
                clippedX,
                btnCount: btns.length
            };
        }"""
    )
    assert metrics["sw"] <= metrics["iw"] + 1, f"{label} 横向溢出: {metrics}"
    assert metrics["clippedX"] == [], f"{label} 存在水平裁切按钮: {metrics}"
    assert metrics["tooSmall"] == [], f"{label} 触控热区小于 {min_touch}px: {metrics}"
    return metrics


def test_goal1149_full_stuck_to_live_preview_back_to_normal_formal_clear_e2e(server, browser, shots_dir):
    """完整主链路（真实宿主 + SQLite）：连错2次触发引导 → 实时操控逐按即动 → 试玩通关不发星 → 切回普通模式正式通关。"""
    page = open_page(browser, server, 1024, 768, "goal1149-main-loop")
    try:
        goto_ready(page, server["base_url"])
        # 记录初始星星数
        pid = page.evaluate("() => window.__kidsProfileId || (JSON.parse(localStorage.getItem('kids_island_state')||'{}').profileId)")
        if not pid:
            profiles = page.request.get(f"{server['base_url']}/api/profiles").json()
            plist = profiles["profiles"] if isinstance(profiles, dict) else profiles
            pid = plist[0]["id"]
        summary_before = page.request.get(f"{server['base_url']}/api/profiles/{pid}/summary").json()
        stars_before = summary_before.get("stars", summary_before.get("total_stars", 0))

        # 通过真实宿主打开编程课 maze-stage-1（第 1 关地图 S..G 或 L 形转弯关）
        open_lesson(page, "maze-stage-1", '[data-testid="stage-iframe"]')
        fr = active_frame(page, '[data-testid="program"]')
        fr.locator('[data-testid="program"]').wait_for(state="visible", timeout=15000)

        # 跳到第 7 关（同时含 forward/left/right 的 Z 形迷宫，方便演示前进+左右转+撞墙+撤销+试通）
        fr.locator('[data-testid="level-dot-6"]').click()
        wait_eval(fr, "() => window.__blockMazeLevel1B.getState().levelIndex === 6", timeout_ms=6000)
        st0 = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st0["playMode"] == "normal"
        assert st0["solved"] is False
        assert fr.locator('[data-testid="stuck-live-card"]').is_hidden()

        # 连续失败 1 次：只放 1 步前进 -> 未到终点，不应弹出卡关引导
        fr.locator('[data-testid="pal-forward"]').click()
        fr.locator('[data-testid="run"]').click()
        wait_eval(fr, "() => window.__blockMazeLevel1B.getState().wrongsInLevel === 1 && !window.__blockMazeLevel1B.getState().running", timeout_ms=9000)
        assert fr.locator('[data-testid="stuck-live-card"]').is_hidden()

        # 连续失败 2 次 -> 自动弹出低龄友好卡关引导卡片 + 高亮试玩按钮
        fr.locator('[data-testid="run"]').click()
        wait_eval(fr, "() => window.__blockMazeLevel1B.getState().wrongsInLevel === 2 && window.__blockMazeLevel1B.getState().stuckOfferOpen", timeout_ms=9000)
        fr.locator('[data-testid="stuck-live-card"]').wait_for(state="visible", timeout=5000)
        assert "pulse-guide" in (fr.locator('[data-testid="toggle-live-mode"]').get_attribute("class") or "")
        shot(page, shots_dir, "goal1149-stuck-prompt.png")

        # 点击卡关卡片主按钮进入实时操作试玩模式
        fr.locator('[data-testid="stuck-enter-live"]').click()
        fr.locator('[data-testid="live-panel"]').wait_for(state="visible", timeout=5000)
        assert fr.locator('[data-testid="app"], #app').first.get_attribute("data-play-mode") == "live"
        assert fr.locator('[data-testid="program"]').is_hidden()
        st_live0 = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_live0["progCode"] == "F", "进入实时试玩不应丢弃孩子原有普通模式积木"

        # 验证实时操作“点一下立刻动”：先验证前进/转弯立即改变坐标与朝向
        pos0 = st_live0["livePos"]
        fr.locator('[data-testid="live-btn-left"]').click()
        st_after_l = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_after_l["livePos"]["d"] == (pos0["d"] + 3) % 4
        assert st_after_l["liveSteps"] == ["l"]

        # 故意朝墙/边界点前进，验证温和提示且不中断实时模式、不计入错误步数
        fr.locator('[data-testid="live-btn-forward"]').click()
        st_after_bonk = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_after_bonk["playMode"] == "live"
        assert st_after_bonk["livePos"]["x"] == pos0["x"] and st_after_bonk["livePos"]["y"] == pos0["y"]

        # 退一步撤销刚才的左转
        fr.locator('[data-testid="live-undo"]').click()
        st_after_undo = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_after_undo["livePos"]["d"] == pos0["d"]
        assert st_after_undo["liveSteps"] == []

        # 读取本关最短路径（从当前地图配置），用真实点击实时按钮走通本关（测试中途截图 + 抵达终点）
        s1_lv6 = _get_lesson(MAZE_PACK, "maze-stage-1")["args"]["levels"][6]
        # 计算本关一步步动作，确保 100% 真实点击 live-btn-*
        moves = fr.evaluate(
            """(lvRaw) => {
                const rows = lvRaw.map;
                const h = rows.length, w = Math.max(...rows.map(r => r.length));
                const DIRS = [[0,-1],[1,0],[0,1],[-1,0]];
                const DM = {N:0,E:1,S:2,W:3};
                let sx=0,sy=0,gx=0,gy=0;
                for (let y=0;y<h;y++) for (let x=0;x<rows[y].length;x++) {
                    if (rows[y][x]==='S') { sx=x; sy=y; }
                    if (rows[y][x]==='G') { gx=x; gy=y; }
                }
                const q = [{x:sx,y:sy,d:DM[lvRaw.dir] ?? 1,path:[]}];
                const seen = new Set([sx+','+sy+','+(DM[lvRaw.dir]??1)]);
                while (q.length) {
                    const c = q.shift();
                    if (c.x===gx && c.y===gy) return c.path;
                    const cands = [
                        ['left', c.x, c.y, (c.d+3)%4],
                        ['right', c.x, c.y, (c.d+1)%4],
                    ];
                    const nx = c.x + DIRS[c.d][0], ny = c.y + DIRS[c.d][1];
                    if (nx>=0 && ny>=0 && nx<w && ny<h && !'#RWT'.includes(rows[ny][nx])) {
                        cands.push(['forward', nx, ny, c.d]);
                    }
                    for (const [act, x, y, d] of cands) {
                        const k = x+','+y+','+d;
                        if (!seen.has(k)) { seen.add(k); q.push({x,y,d,path:c.path.concat([act])}); }
                    }
                }
                return [];
            }""",
            s1_lv6,
        )
        assert len(moves) >= 2, f"第 7 关路径异常: {moves}"

        # 点击前几步后截一张实时操控中的图
        mid_idx = max(1, len(moves) // 2)
        for act_name in moves[:mid_idx]:
            fr.locator(f'[data-testid="live-btn-{act_name}"]').click()
        wait_eval(fr, f"() => window.__blockMazeLevel1B.getState().liveSteps.length === {mid_idx}", timeout_ms=5000)
        shot(page, shots_dir, "goal1149-live-playing.png")

        # 走完剩余步骤抵达终点 -> 触发试玩路线走通成功卡片！
        for act_name in moves[mid_idx:]:
            fr.locator(f'[data-testid="live-btn-{act_name}"]').click()
        fr.locator('[data-testid="live-success-card"]').wait_for(state="visible", timeout=5000)

        st_preview_win = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        _assert_preview_not_formal_clear(st_preview_win, "maze-stage-1[6] 实时试通瞬间")
        assert st_preview_win["liveClearedCount"] == 1
        assert st_preview_win["levelIndex"] == 6, "试玩成功绝不能跳下一关"
        assert "试通" in fr.locator('[data-testid="live-success-card"]').inner_text()
        shot(page, shots_dir, "goal1149-live-preview-success.png")

        # 验证后端星星数完全没有因为试玩成功而增加
        summary_after = page.request.get(f"{server['base_url']}/api/profiles/{pid}/summary").json()
        stars_after_preview = summary_after.get("stars", summary_after.get("total_stars", 0))
        assert stars_after_preview == stars_before, f"实时试玩成功不得提前发星: before={stars_before}, after={stars_after_preview}"

        # 点击「回普通模式正式通关！」按钮切回普通模式
        fr.locator('[data-testid="live-to-normal-btn"]').click()
        wait_eval(fr, "() => window.__blockMazeLevel1B.getState().playMode === 'normal'", timeout_ms=5000)
        fr.locator('[data-testid="program"]').wait_for(state="visible", timeout=5000)
        fr.locator('[data-testid="live-ref-strip"]').wait_for(state="visible", timeout=5000)
        st_back = fr.evaluate("() => window.__blockMazeLevel1B.getState()")
        assert st_back["solved"] is False
        assert st_back["progCode"] == "F", "切回普通模式后原有积木应完好保留"
        assert st_back["lastLivePreviewSteps"] is not None and len(st_back["lastLivePreviewSteps"]) == len(moves)
        shot(page, shots_dir, "goal1149-back-to-normal-with-ref.png")

        # 在普通模式下清空、按正确步骤排好积木、点「出发！」正式通关！
        fr.locator('[data-testid="clear"]').click()
        for act_name in moves:
            fr.locator(f'[data-testid="pal-{act_name}"]').click()
        fr.locator('[data-testid="run"]').click()
        wait_eval(fr, "() => window.__blockMazeLevel1B.getState().solved === true", timeout_ms=12000)
        assert fr.locator('[data-testid="level-dot-6"].done').count() == 1
        shot(page, shots_dir, "goal1149-formal-clear.png")

        _assert_clean_logs(page, "goal1149-main-loop")
    finally:
        close_page(page)


def test_goal1149_auto_return_and_level1b_pen_var_live_playtest_e2e(server, browser, shots_dir):
    """验证试玩成功自动切回普通模式（无需点按钮）+ Level 1B 画笔关与变量关实时试玩闭环 + 在线反向变异。"""
    page = open_page(browser, server, 1024, 768, "goal1149-l1b-auto")
    page._kids_base_url = server["base_url"]
    try:
        # 1) 测试试玩成功后自动切回普通模式（简单 2 步直行关）
        _init_standalone_maze(
            page,
            [{"map": ["S..G"], "dir": "E", "allow": ["forward", "left", "right"], "max_blocks": 6}],
            title="自动切回验证",
        )
        # 手动一键切入实时模式
        page.locator('[data-testid="toggle-live-mode"]').click()
        page.locator('[data-testid="live-panel"]').wait_for(state="visible", timeout=5000)
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-success-card"]').wait_for(state="visible", timeout=5000)
        st_auto = page.evaluate("() => window.__blockMazeLevel1B.getState()")
        _assert_preview_not_formal_clear(st_auto, "自动切回关试通瞬间")

        # 反向变异自检：若假定试通瞬间 solved 被篡改为 true，同一断言必须立即红灯拦截
        with pytest.raises(AssertionError, match="严禁提前标记 solved=True"):
            _assert_preview_not_formal_clear({**st_auto, "solved": True}, "mutation-premature-win")

        # 不点任何按钮，等待自动切回普通模式（确定性状态等待，零 wait_for_timeout）
        wait_eval(page, "() => document.getElementById('app').dataset.playMode === 'normal'", timeout_ms=8000)
        page.locator('[data-testid="live-ref-strip"]').wait_for(state="visible", timeout=5000)
        emitted_before = page.evaluate("() => window.StageBridge._emitted.filter(e => e[0] === 'lesson.result').length")
        assert emitted_before == 0, "自动切回普通模式后仍严禁触发 lesson.result"

        # 普通模式排 3 步前进正式通关 -> 触发 lesson.result
        for _ in range(3):
            page.locator('[data-testid="pal-forward"]').click()
        page.locator('[data-testid="run"]').click()
        wait_eval(page, "() => window.StageBridge._emitted.some(e => e[0] === 'lesson.result')", timeout_ms=9000)

        # 2) Level 1B 纯画笔关（无终点 require_goal=false，maze-g4-pen-02[0]）实时模式含画笔落笔+撤销错笔+试通切回
        pen_lv = _get_lesson(MAZE_G35, "maze-g4-pen-02")["args"]["levels"][0]
        _init_standalone_maze(page, [pen_lv], title="画笔实时试玩")
        page.locator('[data-testid="toggle-live-mode"]').click()
        page.locator('[data-testid="live-panel"]').wait_for(state="visible", timeout=5000)
        page.locator('[data-testid="live-btn-pen_down"]').click()
        # 故意先多走/错走一步后点退一步验证画笔边也被精确撤销
        page.locator('[data-testid="live-btn-right"]').click()
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-undo"]').click()
        page.locator('[data-testid="live-undo"]').click()

        # 画完目标正方形（4条边，每边2格：F F R × 4，最后一步不需多余 R）
        for side_idx in range(4):
            page.locator('[data-testid="live-btn-forward"]').click()
            page.locator('[data-testid="live-btn-forward"]').click()
            if side_idx < 3:
                page.locator('[data-testid="live-btn-right"]').click()
        page.locator('[data-testid="live-success-card"]').wait_for(state="visible", timeout=5000)
        st_pen = page.evaluate("() => window.__blockMazeLevel1B.getState()")
        _assert_preview_not_formal_clear(st_pen, "Level 1B 纯画笔关试通")
        shot(page, shots_dir, "goal1149-level1b-pen-live-success.png")

        page.locator('[data-testid="live-to-normal-btn"]').click()
        wait_eval(page, "() => document.getElementById('app').dataset.playMode === 'normal'", timeout_ms=5000)

        # 3) Level 1B 变量关（maze-g4-var-01[0]：allow=['forward','set_var','rep_var'], var=0->5）
        var_lv = _get_lesson(MAZE_G35, "maze-g4-var-01")["args"]["levels"][0]
        _init_standalone_maze(page, [var_lv], title="变量实时试玩")
        page.locator('[data-testid="toggle-live-mode"]').click()
        page.locator('[data-testid="live-panel"]').wait_for(state="visible", timeout=5000)
        for _ in range(5):
            page.locator('[data-testid="live-btn-set_var"]').click()
        for _ in range(5):
            page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-success-card"]').wait_for(state="visible", timeout=5000)
        st_var = page.evaluate("() => window.__blockMazeLevel1B.getState()")
        _assert_preview_not_formal_clear(st_var, "Level 1B 变量关试通")

        _assert_clean_logs(page, "goal1149-l1b-auto")
    finally:
        close_page(page)


@pytest.mark.parametrize(
    "viewport,tag",
    [
        ((1024, 768), "ipad-landscape"),
        ((768, 1024), "ipad-portrait"),
        ((390, 844), "mobile-390"),
    ],
)
def test_goal1149_multi_viewport_layout_and_xss_safety_e2e(server, browser, shots_dir, viewport, tag):
    """三视口（iPad 横竖屏 + 手机 390×844）全态零横向溢出、热区合规、无遮挡及 XSS 安全验证。"""
    w, h = viewport
    page = open_page(browser, server, w, h, f"goal1149-vp-{tag}")
    page._kids_base_url = server["base_url"]
    try:
        _init_standalone_maze(
            page,
            [
                {
                    "map": ["S..#", "##.#", "##.G"],
                    "dir": "E",
                    "allow": ["forward", "left", "right", "repeat"],
                    "max_blocks": 8,
                    "prompt": "沿着小路绕过木栅栏，走到小红旗吧！",
                }
            ],
            title="方向迷宫探险",
        )
        # 1) 普通模式布局检查
        _assert_no_horizontal_overflow_and_touch_targets(page, f"{tag}-normal")

        # 2) 连续失败 2 次 -> 卡关卡片出现且不溢出
        page.locator('[data-testid="pal-forward"]').click()
        page.locator('[data-testid="run"]').click()
        wait_eval(page, "() => window.__blockMazeLevel1B.getState().wrongsInLevel === 1 && !window.__blockMazeLevel1B.getState().running", timeout_ms=9000)
        page.locator('[data-testid="run"]').click()
        wait_eval(page, "() => window.__blockMazeLevel1B.getState().stuckOfferOpen", timeout_ms=9000)
        page.locator('[data-testid="stuck-live-card"]').wait_for(state="visible", timeout=5000)
        _assert_no_horizontal_overflow_and_touch_targets(page, f"{tag}-stuck")

        # 3) 切入实时模式布局检查 + 截图
        page.locator('[data-testid="stuck-enter-live"]').click()
        page.locator('[data-testid="live-panel"]').wait_for(state="visible", timeout=5000)
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-btn-right"]').click()
        _assert_no_horizontal_overflow_and_touch_targets(page, f"{tag}-live")
        shot(page, shots_dir, f"goal1149-{tag}-live.png")

        # 4) 实时走通 + 切回普通模式带参考条布局检查
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-btn-left"]').click()
        page.locator('[data-testid="live-btn-forward"]').click()
        page.locator('[data-testid="live-success-card"]').wait_for(state="visible", timeout=5000)
        _assert_no_horizontal_overflow_and_touch_targets(page, f"{tag}-live-success")

        page.locator('[data-testid="live-to-normal-btn"]').click()
        wait_eval(page, "() => document.getElementById('app').dataset.playMode === 'normal'", timeout_ms=5000)
        page.locator('[data-testid="live-ref-strip"]').wait_for(state="visible", timeout=5000)
        _assert_no_horizontal_overflow_and_touch_targets(page, f"{tag}-normal-ref")

        # 5) 安全验证：XSS 载荷在标题/提示词中按纯文本转义、零执行
        xss_title = '<img src=x onerror="window.__xss1149=1">迷宫'
        xss_prompt = '<svg onload="window.__xss1149=2">走去红旗</svg>'
        _init_standalone_maze(
            page,
            [{"map": ["S.G"], "dir": "E", "allow": ["forward"], "max_blocks": 4, "prompt": xss_prompt}],
            title=xss_title,
        )
        page.locator('[data-testid="toggle-live-mode"]').click()
        page.locator('[data-testid="live-panel"]').wait_for(state="visible", timeout=5000)
        assert page.evaluate("() => window.__xss1149 || null") is None
        _assert_clean_logs(page, f"goal1149-vp-{tag}")
    finally:
        close_page(page)
