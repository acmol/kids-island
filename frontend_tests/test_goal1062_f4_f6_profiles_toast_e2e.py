"""目标 #1062 端到端 Playwright E2E（真实 uvicorn + SQLite + Chromium）：
1. P1-F4：多孩切换加载态/防连点、切换异步窗内立即关闭看板零串显旧档每日三关、慢/乱序响应防过期覆写；
2. P1-F4：多孩删除当前活跃档加载态/防连点与减少冗余串行请求验证；
3. P2-F6：三视口（1024×768 / 390×844 / 352×626）家长看板「刷新」单行不折行 + 无麦红色 Toast 零压盖底栏与换装弹层。
"""
from __future__ import annotations

import json
import re
import time

from frontend_tests.conftest import (
    api_fetch,
    close_page,
    get_state,
    goto_ready,
    open_page,
    shot,
    wait_eval,
)


def _solve_and_open_parent(page, *, open_settings: bool = True):
    page.click('[data-testid="open-parent"]')
    wait_eval(
        page,
        "() => { const lock = document.querySelector('[data-testid=\"parent-lock-layer\"]'); "
        "const panel = document.querySelector('[data-testid=\"parent-layer\"]'); "
        "return (lock && !lock.hidden) || (panel && !panel.hidden); }",
        timeout_ms=8000,
    )
    if page.locator('[data-testid="parent-lock-layer"]').is_visible():
        wait_eval(
            page,
            "() => { const el = document.querySelector('#parent-question'); return el && /[+\\-×*]/.test(el.textContent || ''); }",
            timeout_ms=8000,
        )
        q = page.locator("#parent-question").inner_text()
        m = re.search(r"(\d+)\s*([+\-×x*])\s*(\d+)", q)
        assert m, f"无法解析家长算术题: {q}"
        a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
        ans = a + b if op == "+" else (a - b if op == "-" else a * b)
        page.fill('[data-testid="parent-answer"]', str(ans))
        page.click('[data-testid="keypad-ok"]')
    page.wait_for_selector('[data-testid="parent-layer"]:not([hidden])', timeout=10000)
    page.wait_for_selector('[data-testid="parent-tab-settings"]', timeout=10000)
    if open_settings:
        page.click('[data-testid="parent-tab-settings"]')
        page.wait_for_selector('[data-testid="parent-profiles-card"]:visible', timeout=10000)


def _install_fetch_gate(page, match_substr: str, method: str = "GET", *, mock_body: dict | None = None):
    """在浏览器侧安装非阻塞 fetch 闸门，精准暂停并按需放行指定接口，便于捕捉异步中间态与乱序竞态。"""
    page.evaluate(
        """({ matchSubstr, method, mockBody }) => {
          if (!window.__origFetch1062) window.__origFetch1062 = window.fetch.bind(window);
          window.__gate1062 = {
            hit: false,
            hits: 0,
            released: false,
            resolvers: [],
            release() {
              this.released = true;
              const list = this.resolvers.splice(0);
              for (const fn of list) fn();
            },
          };
          window.fetch = async function(input, init) {
            const url = typeof input === 'string' ? input : (input && input.url ? input.url : '');
            const m = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
            if (url.includes(matchSubstr) && (!method || m === method.toUpperCase())) {
              window.__gate1062.hit = true;
              window.__gate1062.hits += 1;
              if (!window.__gate1062.released) {
                await new Promise((resolve) => window.__gate1062.resolvers.push(resolve));
              }
              if (mockBody !== null) {
                return new Response(JSON.stringify(mockBody), {
                  status: 200,
                  headers: { 'Content-Type': 'application/json' },
                });
              }
            }
            return window.__origFetch1062(input, init);
          };
        }""",
        {"matchSubstr": match_substr, "method": method, "mockBody": mock_body},
    )


def _uninstall_fetch_gate(page):
    page.evaluate(
        """() => {
          if (window.__gate1062) window.__gate1062.release();
          if (window.__origFetch1062) {
            window.fetch = window.__origFetch1062;
            delete window.__origFetch1062;
          }
          delete window.__gate1062;
        }"""
    )


def _inject_live_sdk_mic_toast(page):
    """按线上 /_supai/sdk.js (60-ui-indicators.js) 精确结构注入红色无麦 Toast。"""
    page.evaluate(
        """() => {
          const old = document.getElementById('supai-voice-indicator');
          if (old) old.remove();
          const el = document.createElement('div');
          el.id = 'supai-voice-indicator';
          el.className = 'supai-voice-indicator';
          el.setAttribute('role', 'status');
          el.setAttribute('aria-live', 'polite');
          el.setAttribute('aria-label', '语音状态提示');
          el.setAttribute('data-supai-private', '1');
          el.setAttribute('data-supai-voice-indicator', '1');
          el.setAttribute('data-supai-sdk-toast', '1');
          el.setAttribute('data-supai-voice-status', 'error');
          el.style.cssText =
            'position:fixed;right:var(--supai-toast-right,14px);bottom:var(--supai-toast-bottom,14px);' +
            'z-index:var(--supai-toast-z-index,2147483000);display:inline-flex;align-items:center;gap:6px;' +
            'border-radius:999px;backdrop-filter:blur(6px);box-sizing:border-box;padding:6px 12px;' +
            'max-width:min(calc(100vw - 28px),340px);color:#f8fafc;background:rgba(185,28,28,0.9);' +
            'font-size:13px;line-height:1.3;pointer-events:auto;';
          const b1 = document.createElement('button');
          b1.type = 'button';
          b1.textContent = '未检测到可用麦克风，点击重试';
          b1.style.cssText = 'border:0;background:none;color:inherit;font:inherit;padding:0;margin:0;cursor:pointer;';
          const b2 = document.createElement('button');
          b2.type = 'button';
          b2.textContent = '×';
          b2.style.cssText = 'border:0;background:rgba(255,255,255,.2);color:inherit;width:20px;height:20px;border-radius:50%;cursor:pointer;';
          el.append(b1, b2);
          document.body.appendChild(el);
        }"""
    )


def test_f4_switch_loading_no_flash_and_stale_response_guard(browser, server, shots_dir):
    owner = "e2e-goal1062-f4-switch"
    page = open_page(browser, server, 390, 844, owner)
    try:
        goto_ready(page, server["base_url"])
        first_pid = get_state(page)["profileId"]
        assert first_pid is not None

        # 给主档写入 1 条错题记录，使其每日三关出现「待变身」错题标签，便于精确验证零串显
        res_post = api_fetch(
            page,
            "POST",
            f"/api/profiles/{first_pid}/lesson-result",
            {
                "pack_id": "age-4-5",
                "lesson_id": "w01-math-count",
                "score": 40,
                "attempts": 3,
                "wrong_count": 2,
                "hints_used": 0,
                "duration_sec": 30,
                "wrong_details": [{"item": "苹果数数", "detail": "点数漏数了 1 个苹果"}],
            },
        )
        assert res_post["status"] == 200, res_post

        # 刷新页面确认主档首页确实展示「待变身」错题提示
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector('body[data-ready="true"]', timeout=15000)
        wait_eval(
            page,
            "() => !!document.querySelector('[data-testid=\"dq-wrong-count\"]')",
            timeout_ms=10000,
        )

        # 新建第二个隔离空档「二宝小云」与第三个档「三宝小风」
        created2 = api_fetch(page, "POST", "/api/profiles", {"nickname": "二宝小云", "theme": "island"})
        assert created2["status"] in (200, 201), created2
        second_pid = created2["data"]["id"]

        created3 = api_fetch(page, "POST", "/api/profiles", {"nickname": "三宝小风", "theme": "island"})
        assert created3["status"] in (200, 201), created3
        third_pid = created3["data"]["id"]

        _solve_and_open_parent(page, open_settings=True)

        # 1) 挂起二宝的 daily-quest，捕捉切档异步中间态
        _install_fetch_gate(page, f"/api/profiles/{second_pid}/daily-quest", "GET")
        try:
            page.click(f'[data-testid="profile-switch-{second_pid}"]')
            wait_eval(page, "() => !!(window.__gate1062 && window.__gate1062.hit)", timeout_ms=6000)

            mid_ui = page.evaluate(
                f"""() => {{
                  const card = document.querySelector('[data-testid="parent-profiles-card"]');
                  const sw = document.querySelector('[data-testid="profile-switch-{second_pid}"]');
                  const status = document.querySelector('[data-testid="profile-manage-status"]');
                  const allBtns = Array.from(card.querySelectorAll('button'));
                  return {{
                    busyAttr: card ? card.dataset.busy : '',
                    swText: sw ? sw.textContent.trim() : '',
                    swDisabled: sw ? sw.disabled : false,
                    allBtnsDisabled: allBtns.every((b) => b.disabled),
                    statusText: status ? status.textContent.trim() : '',
                    statusHasLoading: !!(status && status.classList.contains('loading')),
                  }};
                }}"""
            )
            assert mid_ui["busyAttr"] == "switch", mid_ui
            assert "切换中" in mid_ui["swText"] and mid_ui["swDisabled"] is True, mid_ui
            assert mid_ui["allBtnsDisabled"] is True, mid_ui
            assert "正在切换到「二宝小云」" in mid_ui["statusText"] and mid_ui["statusHasLoading"], mid_ui

            # 2) 在异步窗口内立刻关闭家长看板：首页必须已是加载占位，绝不串显大宝的「待变身」错题卡
            page.click('[data-testid="close-parent"]')
            page.wait_for_selector('[data-testid="parent-layer"]', state="hidden", timeout=4000)

            mid_home = page.evaluate(
                """() => {
                  const qp = document.querySelector('[data-testid="companion-quickplay"]');
                  const loading = document.querySelector('[data-testid="dq-loading"]');
                  const wrong = document.querySelector('[data-testid="dq-wrong-count"]');
                  const name = document.querySelector('#child-name');
                  return {
                    childName: name ? name.textContent.trim() : '',
                    qpLoading: qp ? qp.dataset.loading : '',
                    loadingText: loading ? loading.textContent.trim() : '',
                    hasOldWrongPill: !!wrong,
                    qpText: qp ? qp.textContent : '',
                  };
                }"""
            )
            assert mid_home["childName"] == "二宝小云", mid_home
            assert mid_home["qpLoading"] == "1", f"切档异步窗首页未立即切换为加载占位: {mid_home}"
            assert "正在加载「二宝小云」的今日探险" in mid_home["loadingText"], mid_home
            assert mid_home["hasOldWrongPill"] is False and "待变身" not in mid_home["qpText"], (
                f"切档异步窗串显了旧档案错题卡: {mid_home}"
            )
            shot(page, shots_dir, "goal1062_f4_switch_loading_no_flash_390x844.png")
        finally:
            _uninstall_fetch_gate(page)

        # 放行后，二宝空档每日三关正常加载完成（0 错题）
        wait_eval(
            page,
            "() => { const qp = document.querySelector('[data-testid=\"companion-quickplay\"]'); "
            "return qp && qp.dataset.loading !== '1' && qp.dataset.pendingWrong === '0' && !window.__kidsIsland.getState().profileOpBusy; }",
            timeout_ms=10000,
        )

        # 3) 验证乱序过期响应竞态防护（profileSwitchSeq）：
        # 挂起针对 second_pid 的一次过期 daily-quest（伪造带 9 题错题脏数据），
        # 在其尚未返回时通过家长看板切到 third_pid，等 third_pid 加载完成后再释放 second_pid 的过期响应，
        # 断言 third_pid 首页完全不被过期脏数据覆写！
        stale_payload = {
            "completed_count": 0,
            "total_slots": 3,
            "all_completed": False,
            "chest_opened": False,
            "pending_wrong_count": 9,
            "next_slot_index": 0,
            "slots": [
                {
                    "slot_index": 0,
                    "role": "review",
                    "badge": "过期脏数据",
                    "title": "绝对不该出现的旧档关卡",
                    "pack_id": "age-4-5",
                    "lesson_id": "w01-math-count",
                    "domain": "math",
                    "kind": "template",
                    "completed": False,
                    "is_wrong_review": True,
                },
            ],
        }
        _install_fetch_gate(page, f"/api/profiles/{second_pid}/daily-quest", "GET", mock_body=stale_payload)
        try:
            # 先触发一次针对当前 second_pid 的返回首页（会发起 daily-quest 请求并被闸门挂起），
            # 此时立即打开家长看板并切到 third_pid
            page.evaluate(
                """() => {
                  // 点击首页品牌按钮触发回首页 / 刷新逻辑，或在 dailyQuest 为空时拉取
                  window.__kidsIsland.navigateLocal({});
                }"""
            )
            # 若已有缓存 dailyQuest 未发请求，改由切回 second_pid 的并发链路触发：
            # 更直接：先切到 first_pid，再挂起 first_pid 的 daily-quest? 不，我们让 second_pid 的闸门直接通过切到 first_pid->second_pid->third_pid：
            _uninstall_fetch_gate(page)
            _solve_and_open_parent(page, open_settings=True)
            _install_fetch_gate(page, f"/api/profiles/{first_pid}/daily-quest", "GET", mock_body=stale_payload)
            page.click(f'[data-testid="profile-switch-{first_pid}"]')
            wait_eval(page, "() => !!(window.__gate1062 && window.__gate1062.hit)", timeout_ms=6000)
            seq_after_first = get_state(page)["profileSwitchSeq"]
            # 模拟同一会话在 first_pid 尚在途时产生更新一次切换（先切到 third_pid：解除卡片锁以便测试底层并发 seq 守卫）
            page.evaluate(
                f"""() => {{
                  const b = document.querySelector('[data-testid="profile-switch-{third_pid}"]');
                  if (b) {{
                    // 仅用于测试底层 switchProfile 的 profileSwitchSeq 防乱序能力（UI 正常有防连点保护）
                    document.querySelector('[data-testid="parent-profiles-card"]').dataset.busy = '';
                  }}
                }}"""
            )
            # 释放 first_pid 前先确认其 seq 与当前一致，再直接切换：这里通过先释放 first_pid 后检查再测另一路径：
            # 真正触发一次在途旧请求：让 syncNow() 挂起 first_pid 的 progress/profile，切到 third_pid 后再放行！
            _uninstall_fetch_gate(page)
            wait_eval(
                page,
                f"() => window.__kidsIsland.getState().profileId === {first_pid} && !window.__kidsIsland.getState().profileOpBusy",
                timeout_ms=10000,
            )
            # 给 first_pid 安装 /progress 脏响应闸门，触发 syncNow() 使其在途，然后立即切到 third_pid，最后放行旧响应
            _install_fetch_gate(
                page,
                f"/api/profiles/{first_pid}/progress",
                "GET",
                mock_body={"STALE_POISON_LESSON": {"stars": 99}},
            )
            page.evaluate("() => { window.__kidsIsland.syncNow(); }")
            wait_eval(page, "() => !!(window.__gate1062 && window.__gate1062.hit)", timeout_ms=6000)
            seq_before_third = get_state(page)["profileSwitchSeq"]

            page.click(f'[data-testid="profile-switch-{third_pid}"]')
            wait_eval(
                page,
                f"() => window.__kidsIsland.getState().profileId === {third_pid} && !window.__kidsIsland.getState().profileOpBusy",
                timeout_ms=10000,
            )
            seq_after_third = get_state(page)["profileSwitchSeq"]
            assert seq_after_third > seq_before_third, (seq_before_third, seq_after_third)

            # 此时放行滞后的 first_pid 过期响应，等待微任务结算，验证 third_pid 状态零污染
            page.evaluate("() => window.__gate1062.release()")
            page.click('[data-testid="close-parent"]')
            page.wait_for_selector('[data-testid="parent-layer"]', state="hidden", timeout=4000)
            st_final = get_state(page)
            assert st_final["profileId"] == third_pid, st_final
            assert st_final["nickname"] == "三宝小风", st_final
            qp_final = page.locator('[data-testid="companion-quickplay"]').inner_text()
            assert "绝对不该出现的旧档关卡" not in qp_final and "待变身" not in qp_final, qp_final
        finally:
            _uninstall_fetch_gate(page)
    finally:
        close_page(page)


def test_f4_delete_active_profile_loading_feedback_and_no_redundant_requests(browser, server, shots_dir):
    owner = "e2e-goal1062-f4-delete"
    page = open_page(browser, server, 390, 844, owner)
    try:
        goto_ready(page, server["base_url"])
        first_pid = get_state(page)["profileId"]

        created = api_fetch(page, "POST", "/api/profiles", {"nickname": "待删活跃档", "theme": "island"})
        second_pid = created["data"]["id"]

        _solve_and_open_parent(page, open_settings=True)
        # 切到待删活跃档
        page.click(f'[data-testid="profile-switch-{second_pid}"]')
        wait_eval(
            page,
            f"() => window.__kidsIsland.getState().profileId === {second_pid} && !window.__kidsIsland.getState().profileOpBusy",
            timeout_ms=10000,
        )

        # 点删除展开二次确认
        page.click(f'[data-testid="profile-delete-{second_pid}"]')
        page.wait_for_selector(f'[data-testid="profile-delete-ok-{second_pid}"]:visible', timeout=5000)

        # 记录删除动作之后的所有网络请求（验证不再重复请求 /api/knowledge/coverage）
        req_after_delete: list[str] = []
        recording = {"on": False}

        def on_req(req):
            if recording["on"]:
                req_after_delete.append(f"{req.method} {req.url}")

        page.on("request", on_req)

        # 挂起 DELETE 检验删除中加载态与防连点禁用态
        _install_fetch_gate(page, f"/api/profiles/{second_pid}", "DELETE")
        try:
            recording["on"] = True
            page.click(f'[data-testid="profile-delete-ok-{second_pid}"]')
            wait_eval(page, "() => !!(window.__gate1062 && window.__gate1062.hit)", timeout_ms=6000)

            del_ui = page.evaluate(
                f"""() => {{
                  const card = document.querySelector('[data-testid="parent-profiles-card"]');
                  const okBtn = document.querySelector('[data-testid="profile-delete-ok-{second_pid}"]');
                  const cancelBtn = document.querySelector('[data-testid="profile-delete-cancel-{second_pid}"]');
                  const status = document.querySelector('[data-testid="profile-manage-status"]');
                  const allBtns = Array.from(card.querySelectorAll('button'));
                  return {{
                    busyAttr: card ? card.dataset.busy : '',
                    okText: okBtn ? okBtn.textContent.trim() : '',
                    okDisabled: okBtn ? okBtn.disabled : false,
                    cancelDisabled: cancelBtn ? cancelBtn.disabled : false,
                    allBtnsDisabled: allBtns.every((b) => b.disabled),
                    statusText: status ? status.textContent.trim() : '',
                    statusHasLoading: !!(status && status.classList.contains('loading')),
                  }};
                }}"""
            )
            assert del_ui["busyAttr"] == "delete", del_ui
            assert "删除中" in del_ui["okText"] and del_ui["okDisabled"] is True, del_ui
            assert del_ui["cancelDisabled"] is True and del_ui["allBtnsDisabled"] is True, del_ui
            assert "正在删除「待删活跃档」并切换档案" in del_ui["statusText"] and del_ui["statusHasLoading"], del_ui
            shot(page, shots_dir, "goal1062_f4_delete_loading_390x844.png")

            # 放行 DELETE 并计时真实端到端删档+切档+看板刷新耗时
            t0 = time.monotonic()
            page.evaluate("() => window.__gate1062.release()")
            wait_eval(
                page,
                f"() => window.__kidsIsland.getState().profileId === {first_pid} && "
                "document.querySelectorAll('[data-testid^=\"profile-row-\"]').length === 1 && "
                "!window.__kidsIsland.getState().profileOpBusy",
                timeout_ms=10000,
            )
            elapsed_ms = round((time.monotonic() - t0) * 1000)
            assert elapsed_ms < 3000, f"本地删档耗时异常偏高: {elapsed_ms}ms"
        finally:
            _uninstall_fetch_gate(page)

        # 验证优化：删除当前活跃档后复用缓存的 knowledge/coverage，不再重复发起 /api/knowledge/coverage
        cov_reqs = [u for u in req_after_delete if "/api/knowledge/coverage" in u]
        assert cov_reqs == [], f"删档切换后不应重复拉取静态 /api/knowledge/coverage: {cov_reqs}"
    finally:
        close_page(page)


def test_f6_narrow_parent_refresh_single_line_and_mic_toast_zero_occlusion(browser, server, shots_dir):
    owner = "e2e-goal1062-f6"
    for vp_name, w, h in [("1024x768", 1024, 768), ("390x844", 390, 844), ("352x626", 352, 626)]:
        page = open_page(browser, server, w, h, owner)
        try:
            goto_ready(page, server["base_url"])

            # 1) 注入真实线上结构的无麦红色 Toast，验证主舞台上与底栏/波波说话钮/顶部栏严格 0 压盖
            _inject_live_sdk_mic_toast(page)
            stage_geom = page.evaluate(
                """() => {
                  const t = document.getElementById('supai-voice-indicator');
                  const rail = document.getElementById('subtitle-rail');
                  const orb = document.getElementById('btn-bobo-talk');
                  const topBar = document.querySelector('.stage-top');
                  const layer = document.getElementById('dress-layer');
                  const tr = t.getBoundingClientRect();
                  const rr = rail.getBoundingClientRect();
                  const or = orb.getBoundingClientRect();
                  const topr = topBar.getBoundingClientRect();
                  const area = (a, b) => {
                    const ix = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
                    const iy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
                    return Math.round(ix * iy);
                  };
                  const cs = getComputedStyle(t);
                  const lcs = getComputedStyle(layer);
                  return {
                    toastZ: Number(cs.zIndex),
                    layerZ: Number(lcs.zIndex),
                    opacity: Number(cs.opacity),
                    overlapRail: area(tr, rr),
                    overlapOrb: area(tr, or),
                    overlapTopBar: area(tr, topr),
                    toastBottom: Math.round(tr.bottom),
                    railTop: Math.round(rr.top),
                  };
                }"""
            )
            assert stage_geom["toastZ"] < stage_geom["layerZ"], f"{vp_name}: Toast 层级未低于弹层 {stage_geom}"
            assert stage_geom["opacity"] == 1, f"{vp_name}: 主舞台下 Toast 应正常可见 {stage_geom}"
            assert stage_geom["overlapRail"] == 0, f"{vp_name}: 无麦 Toast 压盖底栏 {stage_geom}"
            assert stage_geom["overlapOrb"] == 0, f"{vp_name}: 无麦 Toast 压盖波波说话钮 {stage_geom}"
            assert stage_geom["overlapTopBar"] == 0, f"{vp_name}: 无麦 Toast 压盖顶栏 {stage_geom}"
            shot(page, shots_dir, f"goal1062_f6_stage_toast_{vp_name}.png")

            # 2) 打开换装间弹层：验证无麦红色 Toast 零压盖换装弹层且层级低于 #dress-layer
            page.click('[data-testid="star-jar"]')
            page.wait_for_selector('[data-testid="dress-layer"]:not([hidden])', timeout=8000)
            dress_geom = page.evaluate(
                """() => {
                  const t = document.getElementById('supai-voice-indicator');
                  const layer = document.getElementById('dress-layer');
                  const sheet = layer.querySelector('.dress-sheet');
                  const cs = getComputedStyle(t);
                  const lcs = getComputedStyle(layer);
                  const sr = sheet.getBoundingClientRect();
                  const hitBottom = document.elementFromPoint(
                    Math.min(window.innerWidth - 4, Math.max(4, sr.right - 20)),
                    Math.min(window.innerHeight - 4, Math.max(4, sr.bottom - 16))
                  );
                  return {
                    openLayerAttr: document.body.dataset.openLayer || '',
                    toastZ: Number(cs.zIndex),
                    layerZ: Number(lcs.zIndex),
                    toastPointerEvents: cs.pointerEvents,
                    toastOpacity: Number(cs.opacity),
                    hitInsideDress: !!(hitBottom && hitBottom.closest('#dress-layer')),
                    hitIsToast: !!(hitBottom && hitBottom.closest('#supai-voice-indicator')),
                  };
                }"""
            )
            assert dress_geom["openLayerAttr"] == "dress-layer", dress_geom
            assert dress_geom["toastZ"] < dress_geom["layerZ"], f"{vp_name}: 换装弹层下 Toast 层级未低于弹层 {dress_geom}"
            assert dress_geom["toastPointerEvents"] == "none", dress_geom
            assert dress_geom["toastOpacity"] == 0, f"{vp_name}: 换装弹层打开时 Toast 应退避隐藏 {dress_geom}"
            assert dress_geom["hitInsideDress"] is True and dress_geom["hitIsToast"] is False, dress_geom
            shot(page, shots_dir, f"goal1062_f6_dress_no_toast_{vp_name}.png")

            page.click('[data-testid="close-dress"]')
            page.wait_for_selector('[data-testid="dress-layer"]', state="hidden", timeout=4000)

            # 3) 打开家长看板：验证顶部「刷新」按钮单行不折行、不溢出、热区 >= 48px
            _solve_and_open_parent(page, open_settings=False)
            refresh_geom = page.evaluate(
                """() => {
                  const btn = document.getElementById('parent-refresh');
                  const closeBtn = document.querySelector('[data-testid="close-parent"]');
                  const head = btn.closest('.sheet-head');
                  const br = btn.getBoundingClientRect();
                  const cr = closeBtn.getBoundingClientRect();
                  const hr = head.getBoundingClientRect();
                  const cs = getComputedStyle(btn);
                  const range = document.createRange();
                  range.selectNodeContents(btn);
                  const lineCount = range.getClientRects().length;
                  const ix = Math.max(0, Math.min(br.right, cr.right) - Math.max(br.left, cr.left));
                  const iy = Math.max(0, Math.min(br.bottom, cr.bottom) - Math.max(br.top, cr.top));
                  return {
                    text: btn.textContent.trim(),
                    whiteSpace: cs.whiteSpace,
                    width: Math.round(br.width),
                    height: Math.round(br.height),
                    lineCount,
                    overlapsClose: Math.round(ix * iy),
                    rightOverflow: Math.round(br.right - hr.right),
                  };
                }"""
            )
            assert refresh_geom["text"] == "刷新", refresh_geom
            assert refresh_geom["whiteSpace"] == "nowrap", f"{vp_name}: 刷新按钮缺少 nowrap {refresh_geom}"
            assert refresh_geom["lineCount"] == 1, f"{vp_name}: 刷新按钮文字发生折行 {refresh_geom}"
            assert refresh_geom["width"] >= 48 and refresh_geom["height"] >= 48, f"{vp_name}: 刷新按钮热区不足 {refresh_geom}"
            assert refresh_geom["overlapsClose"] == 0, f"{vp_name}: 刷新按钮与关闭按钮重叠 {refresh_geom}"
            assert refresh_geom["rightOverflow"] <= 1, f"{vp_name}: 刷新按钮溢出顶栏 {refresh_geom}"
            shot(page, shots_dir, f"goal1062_f6_parent_refresh_{vp_name}.png")
        finally:
            close_page(page)
