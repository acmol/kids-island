"""目标 #1088 真浏览器 Playwright 契约 E2E（真实 uvicorn + SQLite + Chromium）：
1. iPad 横屏（1024×768）：验证托管站点代理通道核心契约——
   - 沙箱模板 iframe 严格 `sandbox="allow-scripts"`（无 `allow-same-origin`）；
   - 模拟旧版无 `onDomSnapshot` 的 `SupaiSiteSDK` 初始化零异常降级；
   - `click_stage_action` 走前端直连 SDK action 通道毫秒级点击模板按钮并回传 `ok: true, matched: true, tainted_by_ai: false`；
   - `stage_eval(readonly: true)` 拦截写操作（`.click()` 返回 `readonly_violation` 且 `tainted_by_ai: false`），并验证显式 return 正常返回结果；
2. 手机竖屏（375×812）：验证托管站点 `/dist/*` 哈希长缓存与首屏 0 回流下载 `/js/audio.js`（防 `#1024` 复发）。

严格遵守 V25 / V35 / SH5 等待治理红线：0 处 wait_for_timeout / time.sleep。
"""
from __future__ import annotations

import os
import pytest

from conftest import close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1088 本地真实 uvicorn + SQLite + Chromium 契约回归守卫",
)


def _install_legacy_sdk_stub(page) -> None:
    """注入不含 onDomSnapshot 的旧版 SupaiSiteSDK 桩，验证宿主降级兼容与直连 action 通道。"""
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    stub_js = """
    window.__g1088LegacySdkOpts = null;
    window.__g1088LegacySdkErrors = [];
    window.SupaiSiteSDK = {
      create(opts) {
        window.__g1088LegacySdkOpts = opts;
        return {
          clientId: 'cl-g1088-test',
          async init() {
            return {
              ok: true,
              permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control'],
              task_no: 9999,
              task_state: 'idle',
              task_ready: true,
              voice_default_on: false,
            };
          },
          async pushState() { return { ok: true }; },
          async startVoice() { return { ok: true, state: 'listening', active: true }; },
          stopVoice() {},
          isVoiceActive() { return false; },
          destroy() {},
        };
      },
    };
    """
    page.add_init_script(stub_js)
    page.route(
        "**/_supai/sdk.js*",
        lambda r: r.fulfill(status=200, content_type="application/javascript", body=stub_js),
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


def test_goal1088_ipad_landscape_proxy_channel_and_safety_contract(browser, server, shots_dir):
    """iPad 横屏（1024×768）：验旧版 SDK 降级、沙箱隔离、直连 click_stage_action 与 stage_eval 安全边界。"""
    page = open_page(browser, server, 1024, 768, "g1088-ipad-proxy")
    page_errors: list[str] = []
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    try:
        _install_legacy_sdk_stub(page)
        goto_ready(page, server["base_url"])

        # 等待旧版 SDK 桩初始化完成且零崩溃
        page.wait_for_function(
            "() => !!(window.__g1088LegacySdkOpts && window.__kidsSupaiSdk && window.__kidsSupaiSdk.state.status === 'connected')",
            timeout=10000,
        )

        # 导航进入真实互动模板关卡（classify_lab：会飞 vs 不会飞）
        _nav_template(page, "age-4-5", "w08-coding-classify", "classify_lab", '[data-testid="label-flyer"]')

        # 1) 沙箱隔离严格校验：必须为 allow-scripts 且绝不含 allow-same-origin
        sandbox_attr = page.evaluate(
            "() => document.querySelector('iframe[data-testid=\"stage-iframe\"]')?.getAttribute('sandbox') || ''"
        )
        assert sandbox_attr == "allow-scripts", f"沙箱属性异常: {sandbox_attr!r}"
        assert "allow-same-origin" not in sandbox_attr

        # 2) 验证旧版 SDK 注册表含核心直连动作且直连 click_stage_action 毫秒级执行、零污染
        direct_check = page.evaluate(
            """async () => {
                const opts = window.__g1088LegacySdkOpts;
                const keys = Object.keys(opts.actions || {});
                // 拉取当前模板可交互动作列表
                const acts = await opts.actions.get_stage_actions({});
                const firstOpt = (acts.interactive_actions || []).find(a => a.scope === 'stage' && !a.disabled);
                const t0 = performance.now();
                const clickRes = firstOpt
                  ? await opts.actions.click_stage_action({ action_id: firstOpt.action_id })
                  : { ok: false, error: 'no_stage_action' };
                const elapsedMs = Math.round(performance.now() - t0);

                // stage_eval 只读安全拦截（写操作 .click() 必须被拦并返回 readonly_violation）
                const roBlocked = await opts.actions.stage_eval({
                    code: "document.querySelector('button').click()",
                    readonly: true,
                });

                // stage_eval 显式 return 正常取回结果且不污染计分
                const roOk = await opts.actions.stage_eval({
                    code: "return document.querySelectorAll('button').length",
                    readonly: true,
                });

                return { keys, firstOpt, clickRes, elapsedMs, roBlocked, roOk };
            }"""
        )

        for req in ("click_stage_action", "stage_eval", "get_stage_actions", "navigate_stage", "stage.act", "read_aloud"):
            assert req in direct_check["keys"], f"SDK 动作注册表缺失 {req}: {direct_check['keys']}"

        assert direct_check["clickRes"]["ok"] is True, direct_check
        assert direct_check["clickRes"]["matched"] is True, direct_check
        assert direct_check["clickRes"].get("tainted_by_ai") is False, direct_check
        assert direct_check["elapsedMs"] < 1500, f"直连 SDK action 延迟异常: {direct_check['elapsedMs']}ms"

        assert direct_check["roBlocked"]["ok"] is False, direct_check["roBlocked"]
        assert direct_check["roBlocked"]["error"] == "readonly_violation", direct_check["roBlocked"]
        assert direct_check["roOk"]["ok"] is True, direct_check["roOk"]
        assert isinstance(direct_check["roOk"]["result"], int) and direct_check["roOk"]["result"] > 0

        assert page_errors == [], f"旧版 SDK 降级或代理通道存在页面异常: {page_errors}"
        shot(page, shots_dir, "goal1088-ipad-landscape-proxy-contract.png")
    finally:
        close_page(page)


def test_goal1088_mobile_portrait_zero_audio_backflow_and_dist_cache(browser, server, shots_dir):
    """手机竖屏（375×812）：验证托管站启动 SDK 后 0 次网络下载 /js/audio.js 且 /dist/* 命中长缓存头。"""
    page = open_page(browser, server, 375, 812, "g1088-mobile-cache")
    seen_urls: list[str] = []
    dist_headers: dict[str, str] = {}
    page.on("response", lambda resp: (
        seen_urls.append(resp.url),
        dist_headers.__setitem__(resp.url, resp.headers.get("cache-control", "")) if "/dist/" in resp.url else None,
    ))
    try:
        _install_legacy_sdk_stub(page)
        goto_ready(page, server["base_url"])
        page.wait_for_function(
            "() => !!(window.__kidsSupaiSdk && window.__kidsSupaiSdk.state.status === 'connected')",
            timeout=10000,
        )

        # 触发 getCompactSnapshot（内部依赖 sdk-context 懒加载哈希块）
        snap = page.evaluate("() => window.__kidsSupaiSdk.getCompactSnapshot()")
        assert isinstance(snap, dict) and snap.get("stage")

        # 严禁二次网络请求已打包的 /js/audio.js 或 /js/audio-arbiter.js（防 #1024 复发）
        bad_backflow = [u for u in seen_urls if u.endswith("/js/audio.js") or u.endswith("/js/audio-arbiter.js")]
        assert bad_backflow == [], f"检测到首屏/SDK 启动回流重复下载已打包音频模块: {bad_backflow}"

        # /dist/app.<hash>.js 与 /dist/sdk-context.<hash>.js 必须带 immutable 长缓存头
        assert any("/dist/app." in u and "max-age=31536000" in cc and "immutable" in cc for u, cc in dist_headers.items()), dist_headers
        assert any("/dist/sdk-context." in u and "max-age=31536000" in cc and "immutable" in cc for u, cc in dist_headers.items()), dist_headers

        shot(page, shots_dir, "goal1088-mobile-portrait-cache-contract.png")
    finally:
        close_page(page)
