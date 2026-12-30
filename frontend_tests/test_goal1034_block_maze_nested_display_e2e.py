"""目标 #1034 Playwright 多视口回归 E2E 测试：block_maze 两层及以上重复嵌套代码区完整展示、外层滚动可点击、窄屏标题与提示不截断、安全与反向变异击杀。

覆盖视口：
- 352×626（Task #2100 属主现场复现窄屏）
- 390×844（标准手机竖屏）
- 1024×768（iPad 横屏）

覆盖关卡与场景：
- maze-g3-cond-01 L3（G3 坐标导航 1-3 逆时针坐标寻宝，Level 1B）：两层重复嵌套 + 前进/左转/条件分支；
- maze-stage-6 L4（第 6 阶 6-4 双循环大回廊，旧版嵌套循环）：两层重复嵌套 + 多块动作 + 真实运行；
- maze-g5-fn-01 L1（自定义函数 F1 抽屉 `.fn-body` 两层重复嵌套）；
- maze-g4-var-01 L1（变量循环 `rep_var` 复合块）；
- 安全验证（标题/关卡名/提示语 XSS 注入零执行且不破坏无截断排版）；
- 在线反向变异击杀（向真实 iframe 注入旧版 `max-height:106px;overflow-y:auto` 与 `.blk{height:38px}` 时，审计函数必定红灯拦截）。
"""
from __future__ import annotations

import os
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 多视口回归测试",
)


def _assert_clean_logs(page, label: str) -> None:
    logs = getattr(page, "_kids_logs", [])
    expected_supai_404 = sum(
        1 for x in logs if x[0] == "http" and int(x[1]) == 404 and "/_supai/voice-call/info" in str(x[2])
    )
    bad_crash = [x for x in logs if x[0] in ("pageerror", "crash")]
    console_errors = [
        x for x in logs
        if x[0] == "error" and not (expected_supai_404 > 0 and "status of 404 (Not Found)" in str(x[1]))
    ]
    bad_http = [
        x for x in logs
        if x[0] == "http" and int(x[1]) >= 400 and not (int(x[1]) == 404 and "/_supai/voice-call/info" in str(x[2]))
    ]
    assert bad_crash == [], f"{label} 出现页面异常: {bad_crash}"
    assert console_errors == [], f"{label} 出现控制台错误: {console_errors}"
    assert bad_http == [], f"{label} 出现 HTTP 异常: {bad_http}"


def _open_block_maze_lesson(page, lesson_id: str, level_idx: int = 0):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    page.evaluate(
        """async ([lid]) => {
            const r = await window.__kidsIsland.navigateLocal({ pack_id: 'island', lesson_id: lid });
            if (!r || !r.ok) throw new Error('navigate failed: ' + JSON.stringify(r));
        }""",
        [lesson_id],
    )
    page.wait_for_function(
        """([tok]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return !!(sv && sv.dataset.stageToken !== tok && f && f.dataset.template === 'block_maze');
        }""",
        arg=[prev_tok],
        timeout=15000,
    )
    fr = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
    assert fr is not None, f"未获取到 {lesson_id} 的 iframe"
    fr.locator('[data-testid="block-maze"]').wait_for(state="visible", timeout=15000)
    if level_idx > 0:
        dot = fr.locator(f'[data-testid="level-dot-{level_idx}"]').first
        dot.wait_for(state="visible", timeout=8000)
        dot.click()
        fr.wait_for_function(
            f"() => document.getElementById('app') && document.getElementById('app').dataset.level === '{level_idx}'",
            timeout=10000,
        )
    return fr


def _real_click(fr, tid: str) -> None:
    loc = fr.locator(f'[data-testid="{tid}"]').first
    loc.wait_for(state="visible", timeout=9000)
    loc.scroll_into_view_if_needed()
    loc.click()


def audit_nested_block_maze_layout(fr, container_id: str = "program") -> dict:
    """采集并评估嵌套积木代码区、整页溢出、顶栏徽章与底部提示的完整几何指标。"""
    data = fr.evaluate(
        """(cid) => {
            const box = document.getElementById(cid);
            const pr = box.getBoundingClientRect();
            const pcs = getComputedStyle(box);
            const badge = document.getElementById('badge-text');
            const hint = document.getElementById('hint');
            const mainEl = document.getElementById('main');
            const outerRep = box.querySelector('.blk.rep, .blk.rep_var');
            const outerRepRect = outerRep ? outerRep.getBoundingClientRect() : null;
            const blks = Array.from(box.querySelectorAll('.blk')).map((b) => {
                const r = b.getBoundingClientRect();
                return {
                    t: b.dataset.t || '',
                    w: Math.round(r.width),
                    h: Math.round(r.height),
                    clippedBottom: r.bottom > pr.bottom + 1.5,
                    clippedRight: r.right > pr.right + 1.5,
                };
            });
            const docOverflowX = Math.max(
                0,
                document.documentElement.scrollWidth - window.innerWidth,
                document.body ? (document.body.scrollWidth - window.innerWidth) : 0
            );
            const docOverflowY = Math.max(
                0,
                document.documentElement.scrollHeight - window.innerHeight,
                document.body ? (document.body.scrollHeight - window.innerHeight) : 0
            );
            return {
                iw: window.innerWidth,
                ih: window.innerHeight,
                docOverflowX: Math.round(docOverflowX),
                docOverflowY: Math.round(docOverflowY),
                mainScrollable: mainEl ? (mainEl.scrollHeight > mainEl.clientHeight + 2) : false,
                box: {
                    id: cid,
                    code: box.dataset.code || '',
                    clientHeight: Math.round(box.clientHeight),
                    scrollHeight: Math.round(box.scrollHeight),
                    clippedPx: Math.max(0, Math.round(box.scrollHeight - box.clientHeight)),
                    maxHeightCss: pcs.maxHeight,
                    totalBlks: blks.length,
                    clippedBottomBlks: blks.filter((x) => x.clippedBottom).length,
                    clippedRightBlks: blks.filter((x) => x.clippedRight).length,
                    outerRepHeight: outerRepRect ? Math.round(outerRepRect.height) : 0,
                },
                badge: badge ? {
                    text: badge.textContent || '',
                    clientWidth: Math.round(badge.clientWidth),
                    scrollWidth: Math.round(badge.scrollWidth),
                    clippedPx: Math.max(0, Math.round(badge.scrollWidth - badge.clientWidth)),
                } : null,
                hint: hint ? {
                    text: hint.textContent || '',
                    clientWidth: Math.round(hint.clientWidth),
                    scrollWidth: Math.round(hint.scrollWidth),
                    clippedPx: Math.max(0, Math.round(hint.scrollWidth - hint.clientWidth)),
                } : null,
            };
        }""",
        container_id,
    )
    violations: list[str] = []
    if data["docOverflowX"] > 2:
        violations.append(f"doc_overflow_x:{data['docOverflowX']}")
    if data["docOverflowY"] > 2:
        violations.append(f"doc_overflow_y:{data['docOverflowY']}")
    if data["box"]["clippedPx"] > 2:
        violations.append(
            f"program_clipped:{data['box']['clippedPx']}px({data['box']['clientHeight']}/{data['box']['scrollHeight']})"
        )
    if data["box"]["clippedBottomBlks"] > 0:
        violations.append(f"blocks_clipped_bottom:{data['box']['clippedBottomBlks']}/{data['box']['totalBlks']}")
    if data["box"]["clippedRightBlks"] > 0:
        violations.append(f"blocks_clipped_right:{data['box']['clippedRightBlks']}/{data['box']['totalBlks']}")
    if data["box"]["totalBlks"] >= 3 and data["box"]["outerRepHeight"] > 0 and data["box"]["outerRepHeight"] < 64:
        violations.append(f"compound_squashed:{data['box']['outerRepHeight']}px")
    if data["badge"] and data["badge"]["clippedPx"] > 2:
        violations.append(f"badge_clipped:{data['badge']['clippedPx']}px")
    if data["hint"] and data["hint"]["clippedPx"] > 2:
        violations.append(f"hint_clipped:{data['hint']['clippedPx']}px")
    data["violations"] = violations
    return data


@pytest.mark.parametrize(
    ("vp_name", "vw", "vh"),
    [
        ("narrow_352x626", 352, 626),
        ("mobile_390x844", 390, 844),
        ("ipad_1024x768", 1024, 768),
    ],
)
def test_goal1034_nested_repeat_full_visibility_multi_viewport(server, browser, shots_dir, vp_name, vw, vh):
    """三视口（352×626 / 390×844 / 1024×768）验证两层重复嵌套 + 多块积木完整展示、底栏可点、标题提示不截断。"""
    page = open_page(browser, server, vw, vh, f"goal1034-{vp_name}")
    try:
        goto_ready(page, server["base_url"])

        # 1) Level 1B：maze-g3-cond-01 L3（1-3 逆时针坐标寻宝）两层重复嵌套 + 前进/左转/条件积木
        fr = _open_block_maze_lesson(page, "maze-g3-cond-01", level_idx=2)
        _real_click(fr, "pal-repeat")
        _real_click(fr, "pal-repeat")
        _real_click(fr, "pal-forward")
        _real_click(fr, "pal-forward")
        _real_click(fr, "pal-left")
        _real_click(fr, "pal-if")
        _real_click(fr, "pal-left")

        audit_cond = audit_nested_block_maze_layout(fr, "program")
        assert audit_cond["box"]["code"] == "R2(R2(FFLIF[wall_ahead](L)))", audit_cond
        assert audit_cond["violations"] == [], f"{vp_name} cond01_L3 布局违约: {audit_cond}"
        fr.locator('[data-testid="program"]').scroll_into_view_if_needed()
        shot(page, shots_dir, f"goal1034_{vp_name}_cond01_L3.png")

        # 验证积木盘、撤回、清空、出发按钮均真实可点击
        _real_click(fr, "undo")
        _real_click(fr, "pal-left")
        _real_click(fr, "run")
        fr.wait_for_function(
            "() => !document.getElementById('btn-run').disabled",
            timeout=15000,
        )
        _real_click(fr, "clear")
        assert fr.locator('[data-testid="program"]').get_attribute("data-code") == ""

        # 2) 旧版嵌套循环：maze-stage-6 L4（6-4 双循环大回廊）两层重复嵌套 + 多块动作 + 真实运行
        fr = _open_block_maze_lesson(page, "maze-stage-6", level_idx=3)
        _real_click(fr, "pal-repeat")
        _real_click(fr, "pal-repeat")
        _real_click(fr, "pal-forward")
        _real_click(fr, "pal-forward")
        _real_click(fr, "pal-left")
        _real_click(fr, "pal-forward")
        _real_click(fr, "pal-right")

        audit_s6 = audit_nested_block_maze_layout(fr, "program")
        assert audit_s6["box"]["code"] == "R2(R2(FFLFR))", audit_s6
        assert audit_s6["violations"] == [], f"{vp_name} stage6_L4 布局违约: {audit_s6}"
        fr.locator('[data-testid="program"]').scroll_into_view_if_needed()
        shot(page, shots_dir, f"goal1034_{vp_name}_stage6_L4.png")

        _real_click(fr, "undo")
        _real_click(fr, "run")

        # 3) 窄屏额外覆盖含函数抽屉（maze-g5-fn-01）与变量循环（maze-g4-var-01）
        if vw <= 390:
            fr = _open_block_maze_lesson(page, "maze-g5-fn-01", level_idx=0)
            _real_click(fr, "tab-fn")
            _real_click(fr, "pal-repeat")
            _real_click(fr, "pal-repeat")
            _real_click(fr, "pal-forward")
            _real_click(fr, "pal-right")
            _real_click(fr, "pal-forward")
            audit_fn = audit_nested_block_maze_layout(fr, "fn-body")
            assert audit_fn["violations"] == [], f"{vp_name} fn01_L1 函数抽屉违约: {audit_fn}"

            fr = _open_block_maze_lesson(page, "maze-g4-var-01", level_idx=0)
            _real_click(fr, "pal-set_var")
            _real_click(fr, "pal-rep_var")
            _real_click(fr, "pal-rep_var")
            _real_click(fr, "pal-forward")
            _real_click(fr, "pal-forward")
            audit_var = audit_nested_block_maze_layout(fr, "program")
            assert audit_var["violations"] == [], f"{vp_name} var01_L1 变量嵌套违约: {audit_var}"

        _assert_clean_logs(page, f"goal1034-{vp_name}")
    finally:
        close_page(page)


def test_goal1034_security_xss_and_online_mutation_kill(server, browser):
    """安全验证（XSS 零执行且文本安全换行）+ 在线反向变异击杀（还原旧版截断 CSS 后审计必定变红）。"""
    page = open_page(browser, server, 352, 626, "goal1034-sec-mut")
    try:
        # 1) 安全验证：恶意外部字段注入 badge / prompt / hint 不得执行 XSS
        page.goto(f"{server['base_url']}/templates/block_maze.html", wait_until="domcontentloaded")
        page.wait_for_selector("body[data-ready]", timeout=15000)
        xss = '<img src=x onerror="window.__xss1034=1">长标题测试'
        page.evaluate(
            "(a) => window.StageBridge.init(a)",
            {
                "title": xss,
                "theme": "meadow",
                "levels": [
                    {
                        "mode": "level1b",
                        "stage_label": xss,
                        "title": "安全换行检查",
                        "prompt": xss,
                        "hint": xss + " 提示语完整展示测试",
                        "map": ["S..#", "##.#", "##G#"],
                        "dir": "E",
                        "show_coords": True,
                        "allow": ["forward", "left", "repeat", "if"],
                        "sensors": ["wall_ahead"],
                        "max_blocks": 12,
                    }
                ],
            },
        )
        page.locator('[data-testid="pal-repeat"]').wait_for(state="visible", timeout=10000)
        assert page.evaluate("() => window.__xss1034") is None, "XSS 脚本不得执行"
        assert page.locator("img[src='x']").count() == 0, "XSS 节点不得注入 DOM"

        # 2) 在线反向变异击杀：搭建两层嵌套后，修复版必须通过；注入旧版截断样式后，审计函数必须击杀报红！
        page.locator('[data-testid="pal-repeat"]').click()
        page.locator('[data-testid="pal-repeat"]').click()
        page.locator('[data-testid="pal-forward"]').click()
        page.locator('[data-testid="pal-forward"]').click()
        page.locator('[data-testid="pal-left"]').click()
        page.locator('[data-testid="pal-if"]').click()
        page.locator('[data-testid="pal-left"]').click()

        clean = audit_nested_block_maze_layout(page.main_frame, "program")
        assert clean["violations"] == [], f"修复版基线应零违约: {clean}"

        # 变异 1：模拟旧版 PR #68（max-height:106px + .blk height:38px 压扁复合块）
        page.add_style_tag(
            content="""
            .app[data-level1b="1"] .program { max-height: 106px !important; overflow-y: auto !important; }
            .app[data-level1b="1"] .blk { height: 38px !important; }
            """
        )
        mut1 = audit_nested_block_maze_layout(page.main_frame, "program")
        assert any(v.startswith("program_clipped:") for v in mut1["violations"]), f"变异 1 应捕获代码区截断: {mut1}"
        assert any(v.startswith("compound_squashed:") for v in mut1["violations"]), f"变异 1 应捕获复合块被压扁: {mut1}"

        # 变异 2：模拟旧版 #badge-text 与 #hint 单行硬截断
        page.add_style_tag(
            content="""
            .badge { max-width: 120px !important; overflow: hidden !important; white-space: nowrap !important; }
            #badge-text { overflow: hidden !important; white-space: nowrap !important; }
            .hint { max-width: 160px !important; overflow: hidden !important; white-space: nowrap !important; }
            """
        )
        mut2 = audit_nested_block_maze_layout(page.main_frame, "program")
        assert any(v.startswith("badge_clipped:") for v in mut2["violations"]), f"变异 2 应捕获标题截断: {mut2}"
        assert any(v.startswith("hint_clipped:") for v in mut2["violations"]), f"变异 2 应捕获提示截断: {mut2}"
        _assert_clean_logs(page, "goal1034-sec-mut")
    finally:
        close_page(page)
