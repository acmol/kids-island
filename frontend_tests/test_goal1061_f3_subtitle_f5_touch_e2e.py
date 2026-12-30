"""目标 #1061 Playwright 真浏览器 E2E 回归测试（P1-F3 切关字幕清零 + P2-F5 英/拼/科三视口触控与屏占比 + XSS 安全边界）。

严格遵守 #1018 V25 E2E 等待治理规范：0 处 wait_for_timeout / time.sleep，全量采用确定性状态等待。
"""
from __future__ import annotations

import os
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1061 本地真实 uvicorn + SQLite + Chromium 回归测试",
)

THREE_VIEWPORTS = [
    ("ipad_1024x768", 1024, 768),
    ("mobile_390x844", 390, 844),
    ("webview_352x626", 352, 626),
]

F5_MATRIX = [
    ("english", "english", "en-k34-rhyme-animals", "english_phonics_lab", '[data-testid="btn-replay-guide"]'),
    ("pinyin", "pinyin", "pinyin-s1-aoe", "pinyin_magic", '[data-testid="btn-hear"]'),
    ("science", "island", "island-lab-rain", "science_lab", '[data-testid="lab-act-1"]'),
]


def _stub_no_sdk(page) -> None:
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    page.route(
        "**/_supai/sdk.js*",
        lambda r: r.fulfill(status=200, content_type="application/javascript", body=""),
    )


def _nav_template(page, pack_id: str, lesson_id: str, expected_tpl: str, ready_selector: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    res = page.evaluate(
        "async ([pk, lid]) => await window.__kidsIsland.navigateLocal({pack_id: pk, lesson_id: lid})",
        [pack_id, lesson_id],
    )
    assert res and res.get("ok"), f"navigateLocal 失败: {pack_id}/{lesson_id} -> {res}"
    page.wait_for_function(
        """([tok, tpl]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return !!(sv && sv.dataset.stageToken !== tok && f && f.dataset.template === tpl);
        }""",
        arg=[prev_tok, expected_tpl],
        timeout=15000,
    )
    fr = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
    assert fr is not None
    fr.wait_for_selector(ready_selector, timeout=12000)
    return fr


def test_goal1061_f3_subtitle_clears_across_lessons_home_and_xss_safe(browser, server, shots_dir):
    """P1-F3：编程迷宫 -> 古诗《咏鹅》-> 返回大厅，底部字幕轨实时同步无残留，且对 XSS 纯文本安全转义。"""
    page = open_page(browser, server, 390, 844, "g1061-f3-subtitle")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        # 1) 进入编程迷宫，等待迷宫字幕就位
        _nav_template(page, "island", "island-tpl-maze", "block_maze", "#program")
        page.wait_for_function(
            "() => (document.getElementById('subtitle-text')?.textContent || '').includes('拼一拼积木')",
            timeout=10000,
        )
        maze_sub = (page.locator("#subtitle-text").text_content() or "").strip()
        assert "拼一拼积木" in maze_sub

        # 2) 切入古诗《咏鹅》pg-g1-poem-01（课程 JSON 无顶层 subtitle，仅 args.intro）
        _nav_template(page, "island", "pg-g1-poem-01", "poetry_garden", ".pg-stage, .pg-board, button")
        page.wait_for_function(
            "() => !(document.getElementById('subtitle-text')?.textContent || '').includes('拼一拼积木')",
            timeout=6000,
        )
        poetry_sub = (page.locator("#subtitle-text").text_content() or "").strip()
        assert "拼一拼积木" not in poetry_sub, f"切入古诗后仍残留迷宫字幕: {poetry_sub!r}"
        assert len(poetry_sub) > 0 and ("白鹅" in poetry_sub or "咏鹅" in poetry_sub), f"古诗关引导字幕异常: {poetry_sub!r}"
        shot(page, shots_dir, "g1061_f3_poetry_390x844.png")

        # 验证后端 stage/state 同样无迷宫字幕残留
        pid = page.evaluate("() => Number(window.localStorage.getItem('kids-island:pid') || 0)")
        if not pid:
            profs = page.request.get(f"{server['base_url']}/api/profiles").json()
            pid = profs[0]["id"]
        cid = page.evaluate("() => window.sessionStorage.getItem('kids-island:client-id') || ''")
        st_poetry = page.request.get(f"{server['base_url']}/api/profiles/{pid}/stage/state?client_id={cid}").json()
        assert st_poetry.get("stage", {}).get("template") == "poetry_garden", f"stage/state 异常: {st_poetry}"
        st_poetry_text = (st_poetry.get("subtitle") or {}).get("text", "")
        assert "拼一拼积木" not in st_poetry_text, f"后端 stage/state 残留迷宫字幕: {st_poetry_text!r}"

        # 3) 再次切到迷宫 -> 返回首页大厅 companion
        _nav_template(page, "island", "island-tpl-maze", "block_maze", "#program")
        page.wait_for_function(
            "() => (document.getElementById('subtitle-text')?.textContent || '').includes('拼一拼积木')",
            timeout=10000,
        )
        page.evaluate("async () => await window.__kidsIsland.navigateLocal({})")
        page.wait_for_function(
            "() => (document.getElementById('subtitle-text')?.textContent || '').includes('舞台上的小冒险')",
            timeout=8000,
        )
        home_sub = (page.locator("#subtitle-text").text_content() or "").strip()
        assert "拼一拼积木" not in home_sub
        st_home = page.request.get(f"{server['base_url']}/api/profiles/{pid}/stage/state?client_id={cid}").json()
        assert st_home["stage"]["kind"] == "companion"
        assert st_home["subtitle"] is None, f"返回大厅后后端 stage/state 残留旧字幕: {st_home['subtitle']}"

        # 4) 安全边界：切关字幕走 textContent，恶意 HTML/XSS 负载不执行不注入 DOM 节点
        xss_text = '<img src=x onerror="window.__xss1061=1">安全字幕测试'
        page.evaluate("() => { window.__xss1061 = 0; }")
        r_xss = page.request.post(
            f"{server['base_url']}/api/stage/command",
            data={
                "profile_id": pid,
                "client_id": cid,
                "command": {"op": "subtitle.speak", "text": xss_text},
            },
        )
        assert r_xss.status == 200, f"stage/command 失败: {r_xss.status} {r_xss.text()}"
        page.wait_for_function(
            "() => (document.getElementById('subtitle-text')?.textContent || '').includes('安全字幕测试')",
            timeout=8000,
        )
        xss_check = page.evaluate(
            """() => {
                const el = document.getElementById('subtitle-text');
                return {
                    fired: window.__xss1061 || 0,
                    imgCount: el ? el.querySelectorAll('img,script,svg').length : -1,
                    text: el ? el.textContent : '',
                };
            }"""
        )
        assert xss_check["fired"] == 0
        assert xss_check["imgCount"] == 0
        assert "<img" in xss_check["text"]
    finally:
        close_page(page)


@pytest.mark.parametrize("vp_name,width,height", THREE_VIEWPORTS)
def test_goal1061_f5_english_pinyin_science_touch_size_and_ratio(browser, server, shots_dir, vp_name, width, height):
    """P2-F5：英/拼/科三模板在 1024×768、390×844、352×626 下核心互动按钮 >=44px、竖屏留白显著压缩、零溢出零遮挡。"""
    page = open_page(browser, server, width, height, f"g1061-f5-{vp_name}")
    try:
        _stub_no_sdk(page)
        goto_ready(page, server["base_url"])

        for short, pack_id, lesson_id, tpl, ready_sel in F5_MATRIX:
            fr = _nav_template(page, pack_id, lesson_id, tpl, ready_sel)
            outer = page.evaluate(
                """() => {
                    const f = document.querySelector('iframe[data-testid="stage-iframe"]');
                    const rail = document.querySelector('#subtitle-rail');
                    const fr = f ? f.getBoundingClientRect() : null;
                    const rr = rail ? rail.getBoundingClientRect() : null;
                    return {
                        outerOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                        overlapRail: (fr && rr) ? Math.max(0, fr.bottom - rr.top) : 0,
                    };
                }"""
            )
            inner = fr.evaluate(
                """() => {
                    const vw = window.innerWidth;
                    const vh = window.innerHeight;
                    const innerOverflow = Math.max(
                        document.documentElement.scrollWidth - vw,
                        document.body ? (document.body.scrollWidth - vw) : 0
                    );
                    const dock = document.querySelector('.dock');
                    const dockRect = dock ? dock.getBoundingClientRect() : null;
                    const btns = Array.from(document.querySelectorAll('button')).filter(el => {
                        const cs = getComputedStyle(el);
                        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0;
                    }).map(el => {
                        const r = el.getBoundingClientRect();
                        const cls = String(el.className || '');
                        const isVoiceCue = cls.includes('voice-cue');
                        let inScroll = false;
                        let p = el.parentElement;
                        while (p && p !== document.body) {
                            const pcs = getComputedStyle(p);
                            if ((pcs.overflowY === 'auto' || pcs.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 2) {
                                inScroll = true;
                                break;
                            }
                            p = p.parentElement;
                        }
                        const dockOv = (!inScroll && dockRect && (!dock || !dock.contains(el)))
                            ? Math.max(0, r.bottom - dockRect.top)
                            : 0;
                        return {
                            text: (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' '),
                            testid: el.dataset.testid || '',
                            cls,
                            isVoiceCue,
                            w: Math.round(r.width * 10) / 10,
                            h: Math.round(r.height * 10) / 10,
                            clippedX: r.left < -2 || r.right > vw + 2,
                            dockOv: Math.round(dockOv * 10) / 10,
                        };
                    });
                    const board = document.querySelector('.ep-board, .pm-board, .lab-shell');
                    let blankBottomPct = 0;
                    if (board) {
                        const br = board.getBoundingClientRect();
                        const kids = Array.from(board.children).filter(c => {
                            const cs = getComputedStyle(c);
                            return cs.display !== 'none' && cs.visibility !== 'hidden' && c.getBoundingClientRect().height > 0;
                        });
                        const maxB = kids.reduce((m, c) => Math.max(m, c.getBoundingClientRect().bottom), br.top);
                        blankBottomPct = br.height > 0 ? Math.round((Math.max(0, br.bottom - maxB) / br.height) * 1000) / 10 : 0;
                    }
                    return { innerOverflow, blankBottomPct, btns };
                }"""
            )

            assert outer["outerOverflow"] <= 2, f"{short} {vp_name} 外壳横向溢出: {outer}"
            assert outer["overlapRail"] <= 2, f"{short} {vp_name} 舞台压盖底部字幕轨: {outer}"
            assert inner["innerOverflow"] <= 2, f"{short} {vp_name} 模板横向溢出: {inner['innerOverflow']}"

            interactive = [b for b in inner["btns"] if not b["isVoiceCue"]]
            assert interactive, f"{short} {vp_name} 未找到可见交互按钮"
            too_small = [b for b in interactive if b["h"] < 43.5]
            assert not too_small, f"{short} {vp_name} 存在 <44px 儿童触控按钮: {too_small}"

            clipped = [b for b in interactive if b["clippedX"]]
            assert not clipped, f"{short} {vp_name} 存在横向裁切按钮: {clipped}"

            dock_ov = [b for b in interactive if b["dockOv"] > 3]
            assert not dock_ov, f"{short} {vp_name} 按钮压盖底部 .dock: {dock_ov}"

            if (width, height) == (390, 844) and short in ("english", "pinyin"):
                assert inner["blankBottomPct"] <= 22.0, (
                    f"{short} 390x844 底部留白仍过高 ({inner['blankBottomPct']}% > 22%)"
                )

            shot(page, shots_dir, f"g1061_f5_{short}_{vp_name}.png")
    finally:
        close_page(page)
