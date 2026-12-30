"""目标 #1045 前端真实 Chromium E2E 与双端镜像一致性回归测试：
1. 在真实 uvicorn + SQLite + Chromium 沙箱页面上验证 Task 2100 真实纯读取代码经 stage-eval-action.js 及后端 /api/agent/frontend/eval 执行放行、返回真实结果、零污点且不弹角标；
2. 验证写操作与绕过代码经 stage-eval-action.js 拦截返回 readonly_violation，携带 matched_rule / matched_token / reasons / matches 及含命中片段的 message，且绝不污染会话；
3. 验证前后端双层分类器（backend/app/eval_safety.py 与 frontend/js/voice-stage-bridge.js）在全部正反用例上 100% 镜像一致。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from backend.app.eval_safety import classify_eval_code
from backend.tests.test_goal1045_readonly_eval_safety import (
    MUTATION_AND_BYPASS_SAMPLES,
    READONLY_SAMPLES,
    TASK2100_REAL_SNIPPET_1,
    TASK2100_REAL_SNIPPET_2,
)
from frontend_tests.conftest import active_frame, assert_layout, close_page, get_state, goto_ready, shot


def _api(server: dict, method: str, path: str, owner: str, body: dict | None = None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"x-supai-user-id": owner, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(server["base_url"] + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw": raw}
        return e.code, parsed


def test_goal1045_stage_eval_readonly_e2e_and_be_fe_parity(server, browser, shots_dir):
    """真实 Chromium 页面：Task 2100 纯读取放行零污点 + 写操作拦截返回命中词 + 前后端 100% 一致。"""
    owner = "g1045-readonly-e2e"
    ctx = browser.new_context(viewport={"width": 1024, "height": 768}, extra_http_headers={"x-supai-user-id": owner})
    page = ctx.new_page()
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        goto_ready(page, server["base_url"])
        pid = get_state(page)["profileId"]

        st_nav, nav = _api(
            server,
            "POST",
            "/api/agent/navigate",
            owner,
            {"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        )
        assert st_nav == 200, nav
        active_frame(page, '[data-testid="label-flyer"]', timeout_ms=10000)

        # 1. 经前端 stage-eval-action.js（主通道）在真实 iframe 沙箱执行 Task 2100 真实纯读取探测 -> 放行、拿到真实结果、零污点
        ro_res = page.evaluate(
            """async ({ s1, s2 }) => {
              const { inspectReadonlyJsSnippet } = await import('/js/voice-stage-bridge.js');
              const { runStageEvalAction } = await import('/js/stage-eval-action.js');
              const appSt = window.__kidsIsland.getState();
              const check1 = inspectReadonlyJsSnippet(s1);
              const check2 = inspectReadonlyJsSnippet(s2);
              const iframe = document.querySelector('#stage-view iframe');
              const pending = new Map();
              const onMsg = (ev) => {
                const d = ev.data;
                if (d && d.source === 'kids-island-stage' && d.stage === 'stage.eval_result' && d.data && d.data.request_id) {
                  const fn = pending.get(d.data.request_id);
                  if (fn) fn(d.data);
                }
              };
              window.addEventListener('message', onMsg);
              const state = {
                clientId: 'e2e-1045',
                profile: { id: appSt.profileId },
                currentLesson: appSt.currentLesson || { id: 'w08-coding-classify' },
                gameSession: { sessionId: appSt.gameSession.sessionId, taintedByAi: false, jsInjected: false, playMode: 'normal', taintReason: '' },
                stage: {
                  getState: () => ({ kind: 'template', template: 'classify_lab' }),
                  evalInSandbox: (rid, code, ro) => {
                    iframe.contentWindow.postMessage({ source: 'kids-island-parent', type: 'kids-island:eval', request_id: rid, code, readonly: ro }, '*');
                    return { sent: true };
                  },
                },
                api: { post: async () => ({}) },
              };
              try {
                const r1 = await runStageEvalAction({ state, params: { code: s1, readonly: true }, pendingEvalWaiters: pending, renderStageTaintBadge: () => {} });
                const r2 = await runStageEvalAction({ state, params: { code: s2, readonly: true }, pendingEvalWaiters: pending, renderStageTaintBadge: () => {} });
                return { check1, check2, r1, r2, taintedAfter: state.gameSession.taintedByAi };
              } finally {
                window.removeEventListener('message', onMsg);
              }
            }""",
            {"s1": TASK2100_REAL_SNIPPET_1, "s2": TASK2100_REAL_SNIPPET_2},
        )
        assert ro_res["check1"]["readonly"] is True
        assert ro_res["check2"]["readonly"] is True
        for key in ("r1", "r2"):
            r = ro_res[key]
            assert r["ok"] is True and r["ack"] is True and r["readonly"] is True, r
            assert r["tainted_by_ai"] is False
            assert isinstance(r["result"], dict) and "url" in r["result"] and "head" in r["result"], r
            assert len(r["result"]["head"]) > 20
        assert ro_res["taintedAfter"] is False

        # 2. 同步经后端 /api/agent/frontend/eval 真实派发到该 iframe 执行 Task 2100 代码 + 验证 422 命中词
        st_be_ro, r_be_ro = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"profile_id": pid, "code": TASK2100_REAL_SNIPPET_1, "readonly": True, "wait_ms": 3500},
        )
        assert st_be_ro == 200 and r_be_ro["ack"] is True and r_be_ro["readonly"] is True, r_be_ro
        assert r_be_ro["game_session"]["tainted_by_ai"] is False
        assert isinstance(r_be_ro["result"], dict) and "url" in r_be_ro["result"] and r_be_ro["result"]["txt"] > 100

        st_be_bad, r_be_bad = _api(
            server,
            "POST",
            "/api/agent/frontend/eval",
            owner,
            {"profile_id": pid, "code": "location.href = 'https://evil.example';", "readonly": True, "wait_ms": 2000},
        )
        assert st_be_bad == 422
        assert r_be_bad["detail"]["error"] == "readonly_violation"
        assert r_be_bad["detail"]["matched_rule"] == "navigation_mutation"
        assert "location.href =" in r_be_bad["detail"]["matched_token"]
        assert get_state(page)["gameSession"]["taintedByAi"] is False
        assert page.locator('[data-testid="stage-taint-badge"]').is_hidden()

        # 3. 验证前后端全部 11 条纯读取 + 46 条写操作/绕过用例 100% 镜像一致 + stage-eval-action 报错含命中词
        parity = page.evaluate(
            """async ({ roList, mutList }) => {
              const { inspectReadonlyJsSnippet } = await import('/js/voice-stage-bridge.js');
              const { runStageEvalAction } = await import('/js/stage-eval-action.js');
              const state = { stage: { getState: () => ({}), evalInSandbox: () => ({ sent: false }) }, gameSession: {} };
              const roResults = roList.map(([name, code]) => ({ name, res: inspectReadonlyJsSnippet(code) }));
              const mutResults = [];
              for (const [name, code] of mutList) {
                const res = await runStageEvalAction({ state, params: { code, readonly: true }, pendingEvalWaiters: new Map(), renderStageTaintBadge: () => {} });
                mutResults.push({ name, res });
              }
              return { roResults, mutResults };
            }""",
            {
                "roList": [[n, c] for n, c in READONLY_SAMPLES],
                "mutList": [[n, c] for n, c, _, _ in MUTATION_AND_BYPASS_SAMPLES],
            },
        )
        for item, (name, code) in zip(parity["roResults"], READONLY_SAMPLES):
            be_v = classify_eval_code(code)
            assert item["res"]["readonly"] is True and be_v.is_readonly is True, f"RO mismatch {name}: {item}"

        for item, (name, code, exp_rule, exp_tok) in zip(parity["mutResults"], MUTATION_AND_BYPASS_SAMPLES):
            be_v = classify_eval_code(code)
            r = item["res"]
            assert r["ok"] is False and r["error"] == "readonly_violation", f"FE not blocked {name}: {r}"
            assert r["matched_rule"] == be_v.matched_rule == exp_rule, f"rule mismatch {name}: fe={r['matched_rule']} be={be_v.matched_rule}"
            assert r["matched_token"] == be_v.matched_token, f"token mismatch {name}: fe={r['matched_token']} be={be_v.matched_token}"
            assert exp_tok in r["matched_token"]
            assert exp_rule in r["message"] and exp_tok in r["message"], f"message missing hit {name}: {r['message']}"
            assert isinstance(r["matches"], list) and r["matches"][0]["rule"] == exp_rule

        assert_layout(page, 1024, 768, "#1045 只读探查零污点舞台")
        shot(page, shots_dir, "goal1045_readonly_probe_clean_stage_ipad.png")
        assert page_errors == [], page_errors
    finally:
        close_page(page)
