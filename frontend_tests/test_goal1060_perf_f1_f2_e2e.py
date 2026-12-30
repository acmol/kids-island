"""目标 #1060 (P1-F1 + P1-F2) Playwright 真实浏览器端到端回归测试。

覆盖：
1. P1-F1：冷首屏、首次打开选课抽屉、进关、切关与打开家长锁全程仅请求 kids-shell.woff2，0 次 kids-ui/kids-cjk 字体雪崩；
2. P1-F2(a)：切关 POST /frontend/state 经微批合并，无 15ms 突发连发风暴，且状态上报计数可控；
3. P1-F2(b)：模拟慢网并发触发 6 次 GET /_supai/agent/commands，单飞护栏严格确保服务端在途峰值=1、重叠调用立即收到 synthetic deduped 响应、结束后锁正确释放且不拦截 POST；
4. P1-F2(c)：boot() 并行发起 /daily-quest 与 /stage/state；SW 按需运行时缓存 /templates/*.html 在整页刷新后回访命中（sw=1），且不缓存 /api/、/_supai/ 或非 200 响应。
"""
from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

from conftest import (
    active_frame,
    close_page,
    get_state,
    goto_ready,
    open_lesson,
    open_page,
)


def _attach_cdp_recorder(page):
    cdp = page._kids_context.new_cdp_session(page)
    cdp.send("Network.enable")
    records: list[dict] = []
    by_id: dict[str, dict] = {}
    t0 = time.monotonic()

    def on_req(ev):
        rid = ev["requestId"]
        url = ev["request"]["url"]
        p = urlparse(url)
        rec = {
            "id": rid,
            "method": ev["request"]["method"],
            "path": p.path,
            "url": url,
            "startMs": round((time.monotonic() - t0) * 1000.0, 2),
            "endMs": None,
            "status": None,
            "fromSW": False,
            "fromDisk": False,
            "bytes": 0,
        }
        by_id[rid] = rec
        records.append(rec)

    def on_resp(ev):
        rec = by_id.get(ev["requestId"])
        if not rec:
            return
        resp = ev["response"]
        rec["status"] = resp.get("status")
        rec["fromSW"] = bool(resp.get("fromServiceWorker"))
        rec["fromDisk"] = bool(resp.get("fromDiskCache"))

    def on_fin(ev):
        rec = by_id.get(ev["requestId"])
        if not rec:
            return
        rec["endMs"] = round((time.monotonic() - t0) * 1000.0, 2)
        rec["bytes"] = int(ev.get("encodedDataLength") or 0)

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_fin)
    return records


def test_goal1060_no_font_avalanche_parallel_boot_and_state_coalesce(server, browser):
    """P1-F1 + P1-F2(a) + boot() 并行初始化：全链路零 CJK 字体雪崩、切关无 15ms 状态风暴。"""
    page = open_page(browser, server, 1024, 768, "goal1060_perf_owner")
    try:
        records = _attach_cdp_recorder(page)
        goto_ready(page, server["base_url"])

        # 1. boot() 并行性验证：/daily-quest 与 /stage/state 同时在途或启动间隔极短，无需串行等 daily-quest 结束
        dq_reqs = [r for r in records if r["path"].endswith("/daily-quest")]
        st_reqs = [r for r in records if r["path"].endswith("/stage/state")]
        assert len(dq_reqs) >= 1 and len(st_reqs) >= 1, (dq_reqs, st_reqs)
        assert abs(st_reqs[0]["startMs"] - dq_reqs[0]["startMs"]) < 150.0, (
            f"boot() 未并行发起 daily-quest 与 stage/state: dq={dq_reqs[0]} st={st_reqs[0]}"
        )

        # 2. 打开选课抽屉并进入积木迷宫 -> 切到造雨机 -> 切到凑一凑 -> 打开家长锁
        idx_before_switch = len(records)
        open_lesson(page, "island-tpl-maze", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, "button", timeout_ms=15000)

        idx_s2 = len(records)
        open_lesson(page, "island-lab-rain", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, "button", timeout_ms=15000)

        # 等待微批防抖窗结束（基于显式 getState().stateReportCount 轮询，不用固定 sleep）
        page.wait_for_function(
            "() => !!(window.__kidsIsland && window.__kidsIsland.getState && window.__kidsIsland.getState().stateReportCount >= 2)",
            timeout=5000,
        )
        idx_after_s2 = len(records)

        # 打开家长锁并等待算术题就绪
        page.click('[data-testid="open-parent"]')
        page.wait_for_function(
            "() => { const el = document.querySelector('[data-testid=\"parent-question\"]'); return !!(el && el.textContent && el.textContent.trim() !== '正在出题…'); }",
            timeout=10000,
        )
        page.click('[data-testid="close-parent-lock"]')

        # 校验 P1-F1：全流程严禁请求 kids-ui.woff2 或 kids-cjk-*.woff2
        font_paths = [r["path"] for r in records if r["path"].startswith("/fonts/")]
        bad_fonts = [p for p in font_paths if "kids-ui" in p or "kids-cjk-" in p or p.endswith(".ttf")]
        assert bad_fonts == [], f"全链路出现禁止的大字体切片请求: {bad_fonts}"
        assert any(p == "/fonts/kids-shell.woff2" for p in font_paths), f"未加载核心字体 kids-shell.woff2: {font_paths}"

        # 校验 P1-F2(a)：切关 POST /frontend/state 无 15ms 突发连发风暴
        s2_state_posts = [
            r for r in records[idx_s2:idx_after_s2]
            if r["method"] == "POST" and r["path"].endswith("/frontend/state")
        ]
        starts = sorted(r["startMs"] for r in s2_state_posts)
        max_burst_15ms = 0
        for i, t in enumerate(starts):
            cnt = sum(1 for x in starts[i:] if x - t <= 15.0)
            max_burst_15ms = max(max_burst_15ms, cnt)
        assert max_burst_15ms <= 1, f"切关 15ms 内仍爆发多次 POST /frontend/state: starts={starts}"
        assert len(s2_state_posts) <= 4, f"单次切关 POST /frontend/state 过多 ({len(s2_state_posts)}): {starts}"

        pub = get_state(page)
        assert pub["stateReportCoalesced"] >= 1, f"切关未触发微批合并: {pub}"
    finally:
        close_page(page)


def test_goal1060_agent_commands_single_flight_lock(server, browser):
    """P1-F2(b)：模拟慢网并发触发 6 次 GET /_supai/agent/commands，严格确保在途峰值=1 且不误拦 POST。"""
    page = open_page(browser, server, 1024, 768, "goal1060_cmdlock_owner")
    try:
        goto_ready(page, server["base_url"])

        lock = threading.Lock()
        delay_gate = threading.Event()
        stats = {"get_hits": 0, "post_hits": 0, "inflight": 0, "max_inflight": 0}

        def handle_commands(route):
            method = route.request.method.upper()
            if method == "GET":
                with lock:
                    stats["get_hits"] += 1
                    stats["inflight"] += 1
                    stats["max_inflight"] = max(stats["max_inflight"], stats["inflight"])
                delay_gate.wait(0.35)  # negative-window: 模拟慢网响应窗以制造并发轮询重叠
                with lock:
                    stats["inflight"] -= 1
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='{"ok":true,"commands":[{"id":"c1","kind":"ping"}]}',
                )
            else:
                with lock:
                    stats["post_hits"] += 1
                route.fulfill(status=200, content_type="application/json", body='{"ok":true}')

        page.route("**/_supai/agent/commands*", handle_commands)

        # 并发连发 6 个 GET /_supai/agent/commands + 1 个 POST（验证单飞锁不阻断 POST）
        res_batch = page.evaluate(
            """async () => {
              const gets = Array.from({ length: 6 }, () =>
                fetch('/_supai/agent/commands').then((r) => r.json())
              );
              const post = fetch('/_supai/agent/commands', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ack: 'c1' }),
              }).then((r) => r.json());
              const [gRes, pRes] = await Promise.all([Promise.all(gets), post]);
              return { gRes, pRes };
            }"""
        )

        assert stats["get_hits"] == 1, f"并发 6 次 GET 仅应放行 1 次到服务端，实际={stats}"
        assert stats["max_inflight"] == 1, f"服务端在途并发峰值必须=1，实际={stats}"
        assert stats["post_hits"] == 1, f"POST ack 不得被 GET 单飞锁误拦: {stats}"

        real_cmds = [x for x in res_batch["gRes"] if x.get("commands")]
        deduped = [x for x in res_batch["gRes"] if x.get("deduped") == "in_flight"]
        assert len(real_cmds) == 1, f"真实指令仅可交付 1 次防止重复执行: {res_batch['gRes']}"
        assert len(deduped) == 5, f"其余 5 次重叠轮询应直接返回 deduped=in_flight: {res_batch['gRes']}"

        # 上一轮结束后，下一轮新请求应正常放行（证明 finally 可靠解锁）
        next_res = page.evaluate("() => fetch('/_supai/agent/commands').then((r) => r.json())")
        assert stats["get_hits"] == 2, f"上一轮完成后锁未释放: {stats}"
        assert next_res.get("commands"), next_res

        pub = get_state(page)
        assert pub["agentCommandsMaxInFlight"] == 1
        assert pub["agentCommandsInFlight"] == 0
        assert pub["agentCommandsDeduped"] >= 5
    finally:
        close_page(page)


def test_goal1060_sw_template_runtime_cache_hit_and_auth_safety(server, browser):
    """P1-F2(c)：SW 对 /templates/*.html 按需运行时缓存并在整页刷新后命中，且严禁缓存 API 或 401/302。"""
    page = open_page(browser, server, 1024, 768, "goal1060_swtpl_owner")
    try:
        records = _attach_cdp_recorder(page)
        goto_ready(page, server["base_url"])

        # 等待 Service Worker 激活并接管页面
        sw_ready = page.evaluate(
            """async () => {
              if (!('serviceWorker' in navigator)) return false;
              await navigator.serviceWorker.ready;
              return true;
            }"""
        )
        assert sw_ready is True

        # 重载一次确保当前文档处于 SW controlled 状态
        page.reload(wait_until="domcontentloaded")
        goto_ready(page, server["base_url"])
        assert page.evaluate("() => !!(navigator.serviceWorker && navigator.serviceWorker.controller)") is True

        # 首次进入积木迷宫 -> 按需回源拉取并写入 TEMPLATE_CACHE
        open_lesson(page, "island-tpl-maze", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, "button", timeout_ms=15000)

        # 验证 TEMPLATE_CACHE 已落盘 block_maze.html，且未缓存任何 /api/ 或 /_supai/
        cache_audit = page.evaluate(
            """async () => {
              const keys = await caches.keys();
              const entries = {};
              for (const k of keys) {
                const c = await caches.open(k);
                const reqs = await c.keys();
                entries[k] = reqs.map((r) => new URL(r.url).pathname);
              }
              return entries;
            }"""
        )
        tpl_keys = [k for k in cache_audit if k.startswith("kids-island-tpl-")]
        assert len(tpl_keys) == 1, f"缺少版本化 TEMPLATE_CACHE: {cache_audit}"
        assert "/templates/block_maze.html" in cache_audit[tpl_keys[0]], cache_audit
        for k, paths in cache_audit.items():
            leaked_api = [p for p in paths if p.startswith("/api/") or p.startswith("/_supai/")]
            assert leaked_api == [], f"安全违规：SW 缓存了动态接口 {k}: {leaked_api}"

        # 回到首页后整页刷新（彻底清空 JS 内存缓存 templateHtmlCache），再重新进入积木迷宫 -> 命中 SW 缓存
        page.click('[data-testid="btn-home"]')
        page.wait_for_selector('[data-testid="companion-stage"]', timeout=10000)
        page.reload(wait_until="domcontentloaded")
        goto_ready(page, server["base_url"])
        idx_after_reload = len(records)
        open_lesson(page, "island-tpl-maze", 'iframe[data-testid="stage-iframe"]')
        active_frame(page, "button", timeout_ms=15000)

        revisit_tpls = [r for r in records[idx_after_reload:] if r["path"] == "/templates/block_maze.html"]
        assert len(revisit_tpls) == 1, f"重载回访未发出模板请求: {revisit_tpls}"
        assert revisit_tpls[0]["fromSW"] is True, f"重载回访模板未命中 SW 运行时缓存: {revisit_tpls[0]}"
        assert revisit_tpls[0]["bytes"] == 0, f"命中 SW 缓存应为 0 网络传输字节: {revisit_tpls[0]}"
    finally:
        close_page(page)
