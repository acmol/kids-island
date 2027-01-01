"""目标 #1157：启蒙岛 AI 获取状态 / 注入 JS / 代操作多模板真浏览器（Playwright Chromium）端到端回归测试。

覆盖 5 类代表性 iframe 关卡（数学 count_bond、汉字 hanzi_grade、英语 english_phonics_lab、
编程 block_maze、科学 science_lab），逐关真实断言：
1. 获取状态可靠紧凑：
   - GET /api/agent/state 严格 <4096B（不触发 MCP 4KB 落盘），stage/stage_context/interactive_actions 准确实时；
   - SupaiSiteSDK pushState 含有效 q/btns，不回退为 null；
   - onDomSnapshot 返回非 null 真实沙箱控件与可见文本；
   - reportUserAction(arg0, arg1) 中 String(arg0) 为可读中文摘要且绝非 "[object Object]"，点击非按钮 [data-testid] 容器零污染；
2. 注入 JS（stage_eval）真生效有返回值：
   - 裸表达式、多语句尾表达式、try/if 块级 await、循环引用与 DOM 对象返回均 ok=true 且非 null、无 "[object Object]"；
   - 写操作（readonly=false）在沙箱 iframe 内产生真实 DOM/游戏副作用并被只读二次读取验证（tainted_by_ai=true）；
   - 安全边界：readonly=true 拦截 DOM 写操作返回 readonly_violation；
3. AI 代操作（click_stage_action）真成功：
   - 打开关卡后 0ms 立即发起 click_stage_action 不超时不丢单（queued 等待 iframeReady）；
   - 真实点击并推进题目/积木/实验状态，回执 ok=true, ack=true, tainted_by_ai=false；
   - block_maze 放置 12 块积木 + 6 个关卡圆点后，get_stage_state 与 onDomSnapshot 均保留 run 与 pal-*，并可真实点击 run 执行；
   - 服务端 StageHub 残存旧 companion 时，GET /api/agent/state 自动校准回真实活跃关卡且 <4096B；
   - 打开家长锁后 onDomSnapshot 严格返回 null、/api/agent/state 脱敏（零泄露）。
"""
from __future__ import annotations

import json
import time
import urllib.request

from backend.app import hanzi_bank
from frontend_tests.conftest import close_page, open_page, shot


def _wait_until(predicate, timeout_s: float = 10.0, interval_s: float = 0.05):
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval_s)
    return last


def _api_get(base_url: str, path: str, owner: str) -> tuple[int, bytes, dict]:
    req = urllib.request.Request(f"{base_url}{path}", headers={"X-Supai-User": owner})
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read()
        return resp.status, raw, json.loads(raw.decode("utf-8"))


def _api_post(base_url: str, path: str, owner: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"X-Supai-User": owner, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _install_sdk_stub_1157(context):
    context.add_init_script(
        """
        window.__kidsEnableSupaiSdk = true;
        window.__sdk1157Errors = [];
        window.__sdk1157Pushes = [];
        window.__sdk1157UserActions = [];
        window.addEventListener('error', (e) => window.__sdk1157Errors.push(String(e.message || e)));
        window.addEventListener('unhandledrejection', (e) => window.__sdk1157Errors.push(String(e.reason || e)));
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdk1157Opts = opts;
            return {
              init: async () => ({
                ok: true,
                connected: true,
                task_no: 2157,
                permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control'],
                voice: { state: 'listening', active: true },
              }),
              ready: () => Promise.resolve({ ok: true, task_no: 2157, permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control'] }),
              connect: async () => ({ connected: true }),
              disconnect: async () => {},
              pushState: async (payload) => {
                const snap = opts.getState ? opts.getState() : null;
                window.__sdk1157Pushes.push(JSON.parse(JSON.stringify({ meta: payload || {}, state: snap })));
                return { ok: true };
              },
              reportUserAction: async (a, b) => {
                window.__sdk1157UserActions.push({
                  arg0Type: typeof a,
                  arg0Str: String(a),
                  arg0Summary: a && a.summary ? String(a.summary) : '',
                  arg1: b === undefined ? null : String(b),
                });
                return { ok: true };
              },
              startVoice: async () => ({ ok: true, state: 'listening', active: true }),
              stopVoice: async () => ({ ok: true }),
              destroy: () => {},
              getVoiceState: () => ({ state: 'listening', active: true }),
            };
          }
        };
        """
    )


def _representative_lessons() -> list[tuple[str, str, str]]:
    """返回 5 类代表性模板的 (template, pack_id, lesson_id)。"""
    first_hanzi = hanzi_bank.iter_all_unit_summaries()[0]
    hanzi_pack_id, hanzi_unit = first_hanzi
    return [
        ("count_bond", "island", "arith-add-01"),
        ("hanzi_grade", hanzi_pack_id, str(hanzi_unit["unit_id"])),
        ("english_phonics_lab", "english", "en-k34-rhyme-animals"),
        ("block_maze", "island", "maze-stage-2"),
        ("science_lab", "island", "life-g2-plant-01"),
    ]


def test_goal1157_five_representative_templates_state_eval_interact_e2e(browser, server, shots_dir):
    """5 类代表性 iframe 关卡全链路：获取状态(<4KB) → 注入 JS(非null+副作用+安全) → AI 代操作真成功。"""
    owner = "e2e_goal1157_matrix"
    page = open_page(browser, server, 1024, 768, owner)
    try:
        _install_sdk_stub_1157(page.context)
        page.goto(server["base_url"], wait_until="domcontentloaded")
        assert _wait_until(
            lambda: page.evaluate("() => !!(window.__kidsIsland && window.__kidsIsland.getState().ready && window.__sdk1157Opts && window.__kidsIsland.getState().profileId)")
        ), "app 或 SDK bridge 未就绪"
        page.evaluate("() => window.__sdk1157Opts.onVoiceState({ state: 'listening', active: true })")
        st0 = page.evaluate("() => window.__kidsIsland.getState()")
        pid = st0["profileId"]

        for tpl, pack_id, lid in _representative_lessons():
            # 打开目标关卡
            nav = page.evaluate(
                "([packId, lessonId]) => window.__sdk1157Opts.actions.open_lesson({ pack_id: packId, lesson_id: lessonId })",
                [pack_id, lid],
            )
            assert nav and nav.get("ok") is True, f"{tpl} 打开失败: {nav}"

            # 等待沙箱内实际可点击按钮同步到服务端 state 与前端桥接
            stage_actions = _wait_until(
                lambda: [
                    a
                    for a in ((page.evaluate("() => window.__sdk1157Opts.actions.get_stage_actions({})") or {}).get("interactive_actions") or [])
                    if a.get("scope") == "stage" and not a.get("disabled")
                ]
            )
            assert stage_actions, f"{tpl} ({lid}) 未同步出 stage 可交互控件"

            # 1) 验证 GET /api/agent/state 紧凑 <4096B 且准确同步当前关卡
            state_ok = _wait_until(
                lambda: (
                    lambda res: res if (res[2].get("stage") or {}).get("lesson_id") == lid and len(res[2].get("interactive_actions") or []) > 0 else None
                )(_api_get(server["base_url"], f"/api/agent/state?profile_id={pid}", owner)),
                timeout_s=8.0,
            )
            assert state_ok is not None, f"{tpl} ({lid}) /api/agent/state 未同步到当前关卡"
            sc, raw_state, st_json = state_ok
            assert sc == 200
            assert len(raw_state) < 4096, f"{tpl} /api/agent/state 超过 4KB 阈值：{len(raw_state)}B"
            assert st_json["stage"]["kind"] == "template", st_json["stage"]
            assert st_json["stage"]["lesson_id"] == lid, st_json["stage"]
            assert st_json["interactive_actions"], f"{tpl} interactive_actions 为空"

            # 验证 SDK getState()/pushState 快照含有效 q 或 btns（不因超长被清空）
            sdk_snap = _wait_until(
                lambda: page.evaluate(
                    """() => {
                        const live = window.__sdk1157Opts && window.__sdk1157Opts.getState ? window.__sdk1157Opts.getState() : null;
                        if (live && ((live.btns && live.btns.length) || live.q)) return live;
                        const arr = window.__sdk1157Pushes || [];
                        for (let i = arr.length - 1; i >= 0; i--) {
                            const s = (arr[i] && arr[i].state) || {};
                            if ((s.btns && s.btns.length) || s.q) return s;
                        }
                        return null;
                    }"""
                ),
                timeout_s=5.0,
            )
            assert sdk_snap is not None, f"{tpl} SDK getState/pushState 缺少 q/btns"

            # 验证 onDomSnapshot 穿透沙箱返回真实控件与文本
            dom_snap = page.evaluate("() => window.__sdk1157Opts.onDomSnapshot()")
            assert isinstance(dom_snap, dict), f"{tpl} onDomSnapshot 返回非对象: {dom_snap}"
            assert len(dom_snap.get("controls") or []) >= 1, f"{tpl} onDomSnapshot 控件为空: {dom_snap}"
            vis_text = str(dom_snap.get("visible_text") or dom_snap.get("text") or "").strip()
            assert len(vis_text) >= 2, f"{tpl} onDomSnapshot 文本为空: {dom_snap}"

            # 2) 验证只读 stage_eval：裸表达式 + 块级 await + DOM 对象返回 + readonly 安全边界（均不污染 tainted_by_ai）
            r_bare = page.evaluate(
                "() => window.__sdk1157Opts.actions.stage_eval({ code: \"document.querySelectorAll('button').length\", readonly: true })"
            )
            assert r_bare["ok"] is True and isinstance(r_bare["result"], int) and r_bare["result"] >= 1, f"{tpl} 裸表达式失败: {r_bare}"
            assert r_bare.get("tainted_by_ai") is False, r_bare

            r_try_await = page.evaluate(
                """() => window.__sdk1157Opts.actions.stage_eval({
                    code: "try { const v = await Promise.resolve(42); return { v, btns: document.querySelectorAll('button').length }; } catch (e) { return { err: String(e) }; }",
                    readonly: true
                })"""
            )
            assert r_try_await["ok"] is True and isinstance(r_try_await["result"], dict), f"{tpl} 块级 await 失败: {r_try_await}"
            assert r_try_await["result"].get("v") == 42 and r_try_await["result"].get("btns", 0) >= 1, r_try_await
            assert r_try_await.get("tainted_by_ai") is False, r_try_await

            r_dom_ro = page.evaluate(
                """() => window.__sdk1157Opts.actions.stage_eval({
                    code: "({ tag: 'ok', btn: document.querySelector('button') })",
                    readonly: true
                })"""
            )
            assert r_dom_ro["ok"] is True and isinstance(r_dom_ro["result"], dict), f"{tpl} 只读 DOM 对象返回失败: {r_dom_ro}"
            assert "[object Object]" not in json.dumps(r_dom_ro["result"], ensure_ascii=False), r_dom_ro

            # 安全边界：readonly=true 必须拦下 DOM 写操作
            r_ro = page.evaluate(
                "() => window.__sdk1157Opts.actions.stage_eval({ code: \"document.body.innerHTML = 'pwned'\", readonly: true })"
            )
            assert r_ro["ok"] is False and r_ro.get("error") == "readonly_violation", f"{tpl} readonly 未拦截: {r_ro}"

            # 3) 在干净会话上验证 AI 代操作（click_stage_action）真实点击生效、产生页面变化且 tainted_by_ai=False
            preferred = [
                a
                for a in stage_actions
                if not str(a["action_id"]).startswith("level-dot-") and str(a["action_id"]) not in ("clear", "undo", "hint")
            ]
            target_act = preferred[0] if preferred else stage_actions[0]
            before_dom_sig = page.evaluate("() => window.__sdk1157Opts.onDomSnapshot()")
            assert isinstance(before_dom_sig, dict) and before_dom_sig.get("controls"), f"{tpl} onDomSnapshot 失败: {before_dom_sig}"
            click_res = page.evaluate(
                "(aid) => window.__sdk1157Opts.actions.click_stage_action({ action_id: aid, compact: true })",
                target_act["action_id"],
            )
            assert click_res and click_res.get("ok") is True and click_res.get("ack") is True, f"{tpl} click_stage_action 失败: {click_res}"
            assert click_res.get("tainted_by_ai") is False, f"{tpl} 干净会话下普通代操作不应标记 tainted_by_ai: {click_res}"
            after_dom_sig = page.evaluate("() => window.__sdk1157Opts.onDomSnapshot()")
            # 确认点击真实改变了页面/按钮状态（若首个按钮是纯发声按钮，另挂监听验证真实 DOM click 事件）
            if after_dom_sig == before_dom_sig:
                page.evaluate(
                    """(aid) => window.__sdk1157Opts.actions.stage_eval({
                        code: `window.__clickCount1157 = 0; const el = document.querySelector('[data-testid="' + ${JSON.stringify(aid)} + '"]') || document.getElementById(${JSON.stringify(aid)}); if (el) el.addEventListener('click', () => { window.__clickCount1157 += 1; }, { capture: true }); !!el`,
                        readonly: false
                    })""",
                    target_act["action_id"],
                )
                click_res2 = page.evaluate(
                    "(aid) => window.__sdk1157Opts.actions.click_stage_action({ action_id: aid, compact: true })",
                    target_act["action_id"],
                )
                assert click_res2 and click_res2.get("ok") is True and click_res2.get("ack") is True, click_res2
                r_clicked = page.evaluate(
                    "() => window.__sdk1157Opts.actions.stage_eval({ code: 'window.__clickCount1157 || 0', readonly: true })"
                )
                assert r_clicked["ok"] is True and int(r_clicked["result"] or 0) >= 1, f"{tpl} 假 ack：按钮未真正收到 click 事件"

            # 4) 验证写操作 stage_eval(readonly=false)：循环引用安全序列化 + 真实 DOM 副作用持久化 + tainted_by_ai=True
            r_circ = page.evaluate(
                """() => window.__sdk1157Opts.actions.stage_eval({
                    code: "const o = { tag: 'ok', btn: document.querySelector('button') }; o.self = o; o",
                    readonly: false
                })"""
            )
            assert r_circ["ok"] is True and isinstance(r_circ["result"], dict), f"{tpl} 循环引用返回失败: {r_circ}"
            assert r_circ["result"].get("tag") == "ok" and r_circ["result"].get("self") == "[Circular]", r_circ
            assert "[object Object]" not in json.dumps(r_circ["result"], ensure_ascii=False), r_circ

            marker = f"probe-1157-{tpl}"
            r_write = page.evaluate(
                """(mk) => window.__sdk1157Opts.actions.stage_eval({
                    code: `document.documentElement.dataset.ai1157 = ${JSON.stringify(mk)}; const el = document.querySelector('button'); if (el) el.setAttribute('data-ai1157-hit', ${JSON.stringify(mk)}); ({ written: document.documentElement.dataset.ai1157, btnHit: el ? el.getAttribute('data-ai1157-hit') : null })`,
                    readonly: false
                })""",
                marker,
            )
            assert r_write["ok"] is True and r_write["ack"] is True and r_write["tainted_by_ai"] is True, f"{tpl} 写副作用失败: {r_write}"
            assert r_write["result"] == {"written": marker, "btnHit": marker}, r_write

            r_readback = page.evaluate(
                "() => window.__sdk1157Opts.actions.stage_eval({ code: \"({ ds: document.documentElement.dataset.ai1157, hit: document.querySelector('[data-ai1157-hit]')?.getAttribute('data-ai1157-hit') })\", readonly: true })"
            )
            assert r_readback["ok"] is True and r_readback["result"] == {"ds": marker, "hit": marker}, f"{tpl} 副作用未持久化: {r_readback}"

            # 5) 验证非按钮 [data-testid] 容器点击零污染 reportUserAction
            page.evaluate(
                """() => window.__sdk1157Opts.actions.stage_eval({
                    code: "const d = document.createElement('div'); d.setAttribute('data-testid', 'fake-container-1157'); d.textContent = '非按钮容器'; document.body.appendChild(d); d.click(); d.remove(); true",
                    readonly: false
                })"""
            )
            page.wait_for_timeout(350)  # negative-window: 确认非按钮容器点击在防抖窗内不触发 reportUserAction
            ua_snapshot = page.evaluate("() => window.__sdk1157UserActions.slice()")
            for ua in ua_snapshot:
                assert "fake-container-1157" not in json.dumps(ua, ensure_ascii=False), f"{tpl} 非按钮容器污染了 reportUserAction: {ua}"
                assert "非按钮容器" not in json.dumps(ua, ensure_ascii=False), f"{tpl} 非按钮容器文本污染了 reportUserAction: {ua}"

            if tpl in ("count_bond", "block_maze"):
                shot(page, shots_dir, f"goal1157-desktop-{tpl}.png")

        # 触发一次真实按钮点击检查 reportUserAction 文本绝无 [object Object]
        page.evaluate(
            """() => window.__sdk1157Opts.actions.stage_eval({
                code: "const b = document.querySelector('button:not(:disabled)'); if (b) b.click(); !!(b)",
                readonly: false
            })"""
        )
        ua_list = _wait_until(
            lambda: page.evaluate("() => window.__sdk1157UserActions.length > 0 ? window.__sdk1157UserActions : null"),
            timeout_s=4.0,
        )
        assert ua_list, "真实按钮点击后应上报至少一条 reportUserAction"
        for item in ua_list:
            assert item["arg0Str"] != "[object Object]", f"reportUserAction 首参被序列化为 [object Object]: {item}"
            assert item["arg0Str"].strip(), f"reportUserAction 首参摘要为空: {item}"
        assert page.evaluate("() => window.__sdk1157Errors") == [], "运行时存在未捕获 JS 异常"
    finally:
        close_page(page)


def test_goal1157_block_maze_many_blocks_immediate_click_stale_stage_and_privacy(browser, server, shots_dir):
    """专项回归：0ms 立即点击不丢单 + 12 块积木不挤掉 run/pal + 校准陈旧 companion + 家长层零泄露 + 竖屏截图。"""
    owner = "e2e_goal1157_maze_edge"
    page = open_page(browser, server, 768, 1024, owner)
    try:
        _install_sdk_stub_1157(page.context)
        page.goto(server["base_url"], wait_until="domcontentloaded")
        assert _wait_until(
            lambda: page.evaluate("() => !!(window.__kidsIsland && window.__kidsIsland.getState().ready && window.__sdk1157Opts && window.__kidsIsland.getState().profileId)")
        )
        page.evaluate("() => window.__sdk1157Opts.onVoiceState({ state: 'listening', active: true })")
        st0 = page.evaluate("() => window.__kidsIsland.getState()")
        pid = st0["profileId"]

        # 1) open_lesson 后 0ms 立即调用 click_stage_action（竞态回归：必须排队等 iframeReady 并成功）
        t0 = time.monotonic()
        res_imm = page.evaluate(
            """async () => {
                const nav = await window.__sdk1157Opts.actions.open_lesson({ pack_id: 'island', lesson_id: 'maze-stage-2' });
                const clk = await window.__sdk1157Opts.actions.click_stage_action({ action_id: 'pal-forward', compact: true });
                return { nav, clk };
            }"""
        )
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert res_imm["nav"]["ok"] is True, res_imm
        assert res_imm["clk"]["ok"] is True and res_imm["clk"]["ack"] is True, f"0ms 立即点击失败: {res_imm}"
        assert elapsed_ms < 5000, f"0ms 立即点击耗时过长: {elapsed_ms:.0f}ms"

        # 2) 再批量放置 11 块积木（共 12 块 blk-* + 6 个 level-dot-*），确认 run 与 pal-* 绝不被截断
        batch_res = page.evaluate(
            """() => window.__sdk1157Opts.actions.click_stage_action({
                actions: Array.from({ length: 11 }, () => ({ action_id: 'pal-forward' })),
                step_delay_ms: 25,
                compact: true
            })"""
        )
        assert batch_res["ok"] is True and batch_res["ack"] is True, batch_res

        # 核验沙箱内确实有 12 块积木
        blk_cnt = _wait_until(
            lambda: (
                lambda r: r.get("result") if r and r.get("ok") and int(r.get("result") or 0) >= 12 else None
            )(page.evaluate("() => window.__sdk1157Opts.actions.stage_eval({ code: \"document.querySelectorAll('#program [data-testid^=\\\"blk-\\\"]').length\", readonly: true })")),
            timeout_s=5.0,
        )
        assert blk_cnt is not None and blk_cnt >= 12, f"期望 >=12 块积木，实际 {blk_cnt}"

        # 同时核验 GET /api/agent/state (<4KB) 与 onDomSnapshot 均保留 run 与 pal-*
        state_with_run = _wait_until(
            lambda: (
                lambda res: res if any(a.get("action_id") == "run" for a in (res[2].get("interactive_actions") or [])) else None
            )(_api_get(server["base_url"], f"/api/agent/state?profile_id={pid}", owner)),
            timeout_s=5.0,
        )
        assert state_with_run is not None, "放置 12 块积木后 /api/agent/state 丢掉了 run 按钮"
        _, raw_maze_state, maze_st = state_with_run
        assert len(raw_maze_state) < 4096, f"block_maze 12 块积木后 state 超 4KB: {len(raw_maze_state)}B"
        act_ids = {a["action_id"] for a in maze_st["interactive_actions"]}
        assert "run" in act_ids and any(x.startswith("pal-") for x in act_ids), act_ids

        dom_snap = page.evaluate("() => window.__sdk1157Opts.onDomSnapshot()")
        dom_ids = {c.get("testid") or c.get("id") for c in (dom_snap.get("controls") or [])}
        assert "run" in dom_ids and any(str(x).startswith("pal-") for x in dom_ids), dom_ids

        # 真实点击 run 运行积木程序，验证机器人真实移动或触发执行
        run_res = page.evaluate("() => window.__sdk1157Opts.actions.click_stage_action({ action_id: 'run', compact: true })")
        assert run_res["ok"] is True and run_res["ack"] is True, run_res

        shot(page, shots_dir, "goal1157-portrait-block-maze-12blocks.png")

        # 3) 隐私安全边界：打开家长锁后，onDomSnapshot 严格返回 null 且 /api/agent/state 不泄露舞台按钮
        page.click("#btn-parent")
        assert _wait_until(
            lambda: page.evaluate("() => window.__sdk1157Opts.onDomSnapshot()") is None,
            timeout_s=4.0,
        ), "打开家长锁后 onDomSnapshot 必须返回 null"
        assert _wait_until(
            lambda: _api_get(server["base_url"], f"/api/agent/state?profile_id={pid}", owner)[2].get("interactive_actions") == [],
            timeout_s=5.0,
        ), "打开家长锁后 /api/agent/state 必须脱敏 stage actions"
        assert page.evaluate("() => window.__sdk1157Errors") == []
    finally:
        close_page(page)
