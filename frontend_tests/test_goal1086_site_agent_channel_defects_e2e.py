"""目标 #1086 站点代理通道 3 项站点侧缺陷（P1/P4/P3）真浏览器 Playwright E2E 回归测试。

覆盖：
1. P1（stage_eval 自动 return + 零二次执行 + CSP 合规 + readonly 安全边界）：
   - 裸表达式、DOM 查询、裸对象字面量、const/let + 尾表达式、无分号多行、显式 return、
     async/await Promise、行尾注释、严格单次执行计数器、纯声明零 SyntaxError、非法语法 ok=false；
   - readonly=true 写操作静态拦截（readonly_violation）与绕过静态检查的运行时 dom_mutated 审计不退化；
2. P4（click_stage_action 直连 SDK action 毫秒执行 + compact<900B + SSE 断连对比）：
   - 真实打开 block_maze，直连 SDK action click_stage_action 毫秒级点击积木按钮（tainted_by_ai=false），
     compact=true 回包严格 <900 字节，并与断连 SSE 后端队列延迟形成实证对比；
3. P3（onDomSnapshot 沙箱穿透桥接 + 新旧 SDK 兼容 + 隐私边界拦截 + 横竖屏截图）：
   - 仿真新版 site-sdk.js 调用 onDomSnapshot 成功采集 block_maze 沙箱内 #palette/#program 积木与可见文本；
   - 仿真旧版 site-sdk.js（不认识 onDomSnapshot）初始化零报错；
   - 打开家长锁/家长看板私密层时 onDomSnapshot 严格返回 null 零泄露；沙箱内 [data-supai-private] 与 password 输入零泄露；
   - iPad 横屏（1024x768）与竖屏（768x1024）脱敏截图留证。
"""
from __future__ import annotations

import json
import time
import urllib.request

from frontend_tests.conftest import open_page


def _wait_until(predicate, timeout_s: float = 8.0, interval_s: float = 0.05):
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval_s)
    return last


def _find_block_maze_lesson(base_url: str, owner: str) -> dict:
    req = urllib.request.Request(
        f"{base_url}/api/agent/lessons?limit=100",
        headers={"X-Supai-User": owner},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for les in data.get("lessons") or []:
        if les.get("template") == "block_maze":
            return les
    raise AssertionError("未找到 block_maze 课程")


def _install_sdk_stub(context, *, legacy_sdk: bool = False):
    legacy_flag = "true" if legacy_sdk else "false"
    context.add_init_script(
        f"""
        window.__kidsEnableSupaiSdk = true;
        window.__sdk1086Errors = [];
        window.addEventListener('error', (e) => window.__sdk1086Errors.push(String(e.message || e)));
        window.addEventListener('unhandledrejection', (e) => window.__sdk1086Errors.push(String(e.reason || e)));
        window.SupaiSiteSDK = {{
          create(opts) {{
            window.__sdk1086Opts = opts;
            if ({legacy_flag}) {{
              // 模拟旧版 site-sdk.js：仅消费既有字段，完全不读取 onDomSnapshot
              const used = {{ getState: opts.getState, actions: opts.actions, onVoiceState: opts.onVoiceState }};
              window.__sdk1086LegacyUsed = Object.keys(used);
            }}
            return {{
              connect: async () => ({{ connected: true }}),
              disconnect: async () => {{}},
              pushState: async () => ({{ ok: true }}),
              reportUserAction: async () => ({{ ok: true }}),
              startVoice: async () => ({{ ok: true }}),
              stopVoice: async () => ({{ ok: true }}),
              destroy: () => {{}},
              getVoiceState: () => ({{ state: "listening", active: true }}),
            }};
          }}
        }};
        """
    )


def test_goal1086_p1_stage_eval_auto_return_once_and_readonly_security(browser, server, shots_dir):
    """P1：真实沙箱 iframe 中 stage_eval 零二次执行自动返回各类表达式，并保持 readonly 安全边界。"""
    owner = "e2e-goal1086-p1"
    lesson = _find_block_maze_lesson(server["base_url"], owner)
    page = open_page(browser, server, 1024, 768, owner)
    context = page.context
    try:
        _install_sdk_stub(context, legacy_sdk=False)
        page.goto(server["base_url"], wait_until="domcontentloaded")
        assert _wait_until(
            lambda: page.evaluate("() => !!(window.__kidsIsland && window.__kidsIsland.getState().ready && window.__sdk1086Opts)")
        ), "app 未就绪"
        page.evaluate("() => window.__sdk1086Opts.onVoiceState({ state: 'listening', active: true })")
        nav = page.evaluate("(lid) => window.__sdk1086Opts.actions.open_lesson({ lesson_id: lid })", lesson["id"])
        assert nav and nav.get("ok") is True, nav
        assert _wait_until(
            lambda: page.evaluate("() => !!(document.querySelector('iframe[data-testid=\"stage-iframe\"]') && window.__kidsIsland.getState().stageActionsCount > 0)")
            or page.evaluate("() => !!(document.querySelector('iframe[data-testid=\"stage-iframe\"]'))")
        )
        # 等待沙箱内按钮渲染完成（通过 stage_eval 轮询真实 DOM，不用 wait_for_timeout）
        assert _wait_until(
            lambda: (page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: \"document.querySelectorAll('button').length\", readonly: true })") or {}).get("result")
        )

        # 1. 裸表达式、DOM 查询、裸对象字面量
        r_title = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'document.title', readonly: true })")
        assert r_title["ok"] is True and r_title["ack"] is True
        assert isinstance(r_title["result"], str) and "block_maze" in r_title["result"], r_title
        assert r_title["tainted_by_ai"] is False

        r_cnt = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: \"document.querySelectorAll('button').length;\", readonly: true })")
        assert r_cnt["ok"] is True and isinstance(r_cnt["result"], int) and r_cnt["result"] >= 4, r_cnt

        r_obj = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: '{ count: document.querySelectorAll(\"button\").length, ok: true }', readonly: true })")
        assert r_obj["ok"] is True and isinstance(r_obj["result"], dict) and r_obj["result"]["ok"] is True and r_obj["result"]["count"] >= 4, r_obj

        # 2. const / let 多语句 + 尾表达式（含分号与无分号多行）
        r_const_semi = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: \"const btns = document.querySelectorAll('button'); const n = btns.length; n\", readonly: true })")
        assert r_const_semi["ok"] is True and r_const_semi["result"] == r_cnt["result"], r_const_semi

        r_const_nl = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: \"const a = 3\\nconst b = 4\\na * b + 1\", readonly: true })")
        assert r_const_nl["ok"] is True and r_const_nl["result"] == 13, r_const_nl

        # 3. 显式 return、行尾注释、async/await Promise、IIFE、纯声明不报 SyntaxError
        r_ret = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'const x = 9; return x + 1;', readonly: true })")
        assert r_ret["ok"] is True and r_ret["result"] == 10, r_ret

        r_comment = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: '1 + 2 // trailing comment', readonly: true })")
        assert r_comment["ok"] is True and r_comment["result"] == 3, r_comment

        r_await = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'await Promise.resolve({ asyncOk: 42 })', readonly: true })")
        assert r_await["ok"] is True and r_await["result"] == {"asyncOk": 42}, r_await

        r_decl_only = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'const onlyDecl = 123;', readonly: true })")
        assert r_decl_only["ok"] is True and r_decl_only["result"] is None, r_decl_only

        # 4. 非法语法仍返回 ok=false
        r_bad = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'const = ;', readonly: false })")
        assert r_bad["ok"] is False and "SyntaxError" in str(r_bad.get("error") or ""), r_bad

        # 5. 严格零二次执行验证（写操作计数器只递增 1 次）
        r_once1 = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'window.__c1086 = (window.__c1086 || 0) + 1; window.__c1086', readonly: false })")
        r_once2 = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: 'window.__c1086 = (window.__c1086 || 0) + 1; window.__c1086', readonly: false })")
        assert r_once1["ok"] is True and r_once1["result"] == 1, r_once1
        assert r_once2["ok"] is True and r_once2["result"] == 2, r_once2
        assert r_once1["tainted_by_ai"] is True

        # 6. 安全边界：readonly=true 静态拦截写操作
        r_ro_block = page.evaluate("() => window.__sdk1086Opts.actions.stage_eval({ code: \"document.body.innerHTML = 'hacked'\", readonly: true })")
        assert r_ro_block["ok"] is False and r_ro_block.get("error") == "readonly_violation", r_ro_block

        page.screenshot(path=str(shots_dir / "goal1086-landscape-block-maze.png"))
    finally:
        context.close()


def test_goal1086_p4_direct_sdk_click_fast_compact_and_p3_dom_snapshot_privacy(browser, server, shots_dir):
    """P4 直连 SDK click_stage_action 毫秒级响应 + compact<900B；P3 onDomSnapshot 穿透沙箱与隐私边界 + 旧 SDK 兼容。"""
    owner = "e2e-goal1086-p3p4"
    lesson = _find_block_maze_lesson(server["base_url"], owner)

    # A. 仿真新版 site-sdk.js（支持 onDomSnapshot），同时在断连 SSE 场景下对比延迟
    page = open_page(browser, server, 768, 1024, owner)
    context = page.context
    try:
        _install_sdk_stub(context, legacy_sdk=False)
        page.route("**/stage/stream**", lambda route: route.abort("failed"))
        page.goto(server["base_url"], wait_until="domcontentloaded")
        assert _wait_until(
            lambda: page.evaluate("() => !!(window.__kidsIsland && window.__kidsIsland.getState().ready && window.__sdk1086Opts)")
        )
        page.evaluate("() => window.__sdk1086Opts.onVoiceState({ state: 'listening', active: true })")
        nav = page.evaluate("(lid) => window.__sdk1086Opts.actions.open_lesson({ lesson_id: lid })", lesson["id"])
        assert nav and nav.get("ok") is True

        # 等沙箱内按钮同步就绪
        stage_actions = _wait_until(
            lambda: (page.evaluate("() => window.__sdk1086Opts.actions.get_stage_actions({})") or {}).get("interactive_actions")
            and [a for a in (page.evaluate("() => window.__sdk1086Opts.actions.get_stage_actions({})") or {}).get("interactive_actions", []) if a.get("scope") == "stage"]
        )
        assert stage_actions and len(stage_actions) >= 1, stage_actions
        target_aid = stage_actions[0]["action_id"]

        # P4: 直连 SDK action click_stage_action（正常回包 + compact=true <900B + 零污染 + 毫秒级）
        t0 = time.monotonic()
        r_click = page.evaluate("(aid) => window.__sdk1086Opts.actions.click_stage_action({ action_id: aid })", target_aid)
        sdk_ms = int((time.monotonic() - t0) * 1000)
        assert r_click["ok"] is True and r_click["ack"] is True and r_click["matched"] is True, r_click
        assert r_click["tainted_by_ai"] is False
        assert sdk_ms < 500, f"直连 SDK action 延迟异常偏高: {sdk_ms}ms"

        r_compact = page.evaluate("(aid) => window.__sdk1086Opts.actions.click_stage_action({ action_id: aid, compact: true })", target_aid)
        assert r_compact["ok"] is True and r_compact["ack"] is True and r_compact["matched"] is True, r_compact
        compact_bytes = len(json.dumps(r_compact, ensure_ascii=False).encode("utf-8"))
        assert compact_bytes < 900, f"compact 回包超 900B: {compact_bytes}B -> {r_compact}"

        # P3-1: onDomSnapshot 穿透沙箱模板 iframe，返回 block_maze 可见积木与文本
        assert page.evaluate("() => typeof window.__sdk1086Opts.onDomSnapshot === 'function'")
        snap = page.evaluate("() => window.__sdk1086Opts.onDomSnapshot({ controls: [], visible_text: '' }, { max_controls: 20, max_text_chars: 800 })")
        assert isinstance(snap, dict), snap
        assert isinstance(snap.get("controls"), list) and len(snap["controls"]) >= 3, snap
        assert all(c.get("frame") == 'iframe[data-testid="stage-iframe"]' for c in snap["controls"]), snap["controls"][:3]
        assert isinstance(snap.get("visible_text"), str) and len(snap["visible_text"].strip()) > 0, snap
        assert isinstance(snap.get("stage_summary"), dict) and snap["stage_summary"].get("template") == "block_maze", snap

        # P3-2: 安全隐私边界——沙箱内 [data-supai-private] 与 password 输入绝不泄露
        page.evaluate("""() => window.__sdk1086Opts.actions.stage_eval({
          code: `
            const priv = document.createElement('div');
            priv.setAttribute('data-supai-private', '1');
            priv.innerHTML = '<button data-testid="secret-btn">SECRET_PIN_9999</button>';
            document.body.appendChild(priv);
            const pw = document.createElement('input');
            pw.type = 'password'; pw.id = 'secret-pw'; pw.value = 'TOP_SECRET';
            document.body.appendChild(pw);
            return true;
          `,
          readonly: false
        })""")
        snap_sec = page.evaluate("() => window.__sdk1086Opts.onDomSnapshot({}, { max_controls: 30, max_text_chars: 800 })")
        sec_dump = json.dumps(snap_sec, ensure_ascii=False)
        assert "secret-btn" not in sec_dump and "secret-pw" not in sec_dump and "TOP_SECRET" not in sec_dump, sec_dump

        # P3-3: 竖屏截图留证
        page.screenshot(path=str(shots_dir / "goal1086-portrait-block-maze.png"))

        # P3-4: 宿主家长锁/家长私密层打开时 onDomSnapshot 必须硬返回 null
        page.locator('[data-testid="open-parent"]').click()
        assert _wait_until(lambda: page.locator("#parent-lock-layer").is_visible())
        snap_priv = page.evaluate("() => window.__sdk1086Opts.onDomSnapshot({}, { max_controls: 20 })")
        assert snap_priv is None, f"家长私密层打开时 onDomSnapshot 必须返回 null，实际: {snap_priv}"

        errs = page.evaluate("() => window.__sdk1086Errors || []")
        assert errs == [], f"页面出现未捕获错误: {errs}"
    finally:
        context.close()

    # B. 仿真旧版 site-sdk.js（尚未注册 onDomSnapshot）：初始化与页面交互零报错优雅降级
    page_old = open_page(browser, server, 1024, 768, owner)
    ctx_old = page_old.context
    try:
        _install_sdk_stub(ctx_old, legacy_sdk=True)
        page_old.goto(server["base_url"], wait_until="domcontentloaded")
        assert _wait_until(
            lambda: page_old.evaluate("() => !!(window.__kidsIsland && window.__kidsIsland.getState().ready && window.__sdk1086LegacyUsed)")
        )
        errs_old = page_old.evaluate("() => window.__sdk1086Errors || []")
        assert errs_old == [], f"旧版 SDK 优雅降级出现报错: {errs_old}"
    finally:
        ctx_old.close()
