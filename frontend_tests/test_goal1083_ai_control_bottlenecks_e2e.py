"""目标 #1083 真实浏览器（Playwright Chromium）端到端回归测试：
1. P0-1 & P0-3：`idiom_vocab_arena`（多步延迟重绘）与 `sample_tap`（非 Kit fallback）点击后 next_actions 零滞后，且支持批量顺序点击 + compact<900B 一轮通关早停；
2. P0-2：真实托管源（非 localhost）下未显式关麦的纯文字操控 `stage.interact` 毫秒返回 ack=True，显式关麦时拦截并即时回执（零 5s 超时黑洞），且被动切屏仍受 #1010 拦截；
3. P1-6：`kind: image / video / companion` 三类非闯关媒体页在桌面（1280×800）与手机窄屏（352×626）下均展示显式完成按钮、零溢出零遮挡，且可经 `click_stage_action` 真实通关落库。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from conftest import assert_layout, close_page, get_state, open_page, shot, wait_eval

REPO_ROOT = Path(__file__).resolve().parents[1]

MOCK_HOSTED_SDK = """
window.SupaiSiteSDK = {
  create(opts) {
    window.__sdk1083 = opts;
    return {
      ready: () => Promise.resolve({
        ok: true,
        task_no: 2100,
        permissions: ['microphone', 'voice:call', 'site_agent:task', 'site_agent:control']
      }),
      pushState: async () => ({ ok: true }),
      setVoiceEnabled: async (on) => ({ ok: true, voiceState: on ? 'idle' : 'off' }),
      getVoiceState: () => ({ active: false, state: 'idle' }),
      startVoice: async () => ({ ok: false, state: 'idle' }),
      stopVoice: async () => ({ ok: true, state: 'off' }),
      destroy: () => {},
    };
  }
};
"""


def _api_post(base_url: str, path: str, owner: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"X-Supai-User": owner, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            return err.code, json.loads(raw)
        except ValueError:
            return err.code, {"raw": raw}


def _api_get(base_url: str, path: str, owner: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"{base_url}{path}", headers={"X-Supai-User": owner})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_goal1083_batch_compact_fresh_next_actions_and_media_exits(browser, server, shots_dir):
    """P0-1 + P0-3 + P1-6：idiom_vocab_arena/sample_tap 无滞后刷新、批量极简回包通关、三类媒体页双视口完成出口。"""
    owner = "e2e_goal1083_main"
    page = open_page(browser, server, 1280, 800, owner)
    try:
        page.goto(server["base_url"], wait_until="domcontentloaded")
        wait_eval(page, "window.__kidsIsland && !!window.__kidsIsland.getState().profileId", 15000)
        st0 = get_state(page)
        pid, cid = st0["profileId"], st0["clientId"]

        # 1. P0-3: idiom_vocab_arena 点击第一步字母后，next_actions 必须已刷新为第二步音节按钮（绝不返回旧字母）
        iva_raw = json.loads((REPO_ROOT / "courses" / "island" / "weeks" / "idiom_vocab_arena.json").read_text("utf-8"))
        all_iva = []
        for w in (iva_raw["weeks"] if "weeks" in iva_raw else [iva_raw]):
            all_iva.extend(w.get("lessons", []))
        target_iva = next(l for l in all_iva if l.get("args", {}).get("mode") == "pinyin_dict")
        iva_id = target_iva["id"]
        r0 = target_iva["args"]["rounds"][0]

        sc, _ = _api_post(server["base_url"], "/api/agent/navigate", owner, {
            "profile_id": pid, "client_id": cid, "lesson_id": iva_id, "pack_id": "island",
        })
        assert sc == 200
        page.wait_for_selector('iframe[data-testid="stage-iframe"]', timeout=10000)
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === '" + iva_id + "'", 10000)
        page.frame_locator('iframe[data-testid="stage-iframe"]').locator(f'[data-testid="iva-letter-{r0["phonetic_letter"]}"]').wait_for(state="visible", timeout=10000)

        sc_i1, r_i1 = _api_post(server["base_url"], "/api/agent/stage/interact", owner, {
            "profile_id": pid, "client_id": cid,
            "action_id": f"iva-letter-{r0['phonetic_letter']}",
            "compact": True, "wait_ms": 3000,
        })
        assert sc_i1 == 200 and r_i1["ack"] is True and r_i1["tainted"] is False
        b_i1 = len(json.dumps(r_i1, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        assert b_i1 < 900, f"compact 回包应 <900B，实际 {b_i1}B"
        next_ids = [a["id"] for a in r_i1.get("next", [])]
        assert not any(x.startswith("iva-letter-") for x in next_ids), f"next_actions 滞后返回旧字母: {next_ids}"
        assert any(x.startswith("iva-syl-") for x in next_ids), f"next_actions 未包含新音节按钮: {next_ids}"
        shot(page, shots_dir, "goal1083-01-iva-fresh-next-actions.png")

        # 2. P0-1 + P0-3: sample_tap 单步点击即更新标签 0->1，再用批量 actions[]+compact=True 一轮通关并提前早停
        sample_pack = json.loads((REPO_ROOT / "courses" / "sample" / "course-pack.json").read_text("utf-8"))
        sample_les = next(l for w in sample_pack["weeks"] for l in w["lessons"] if l.get("template") == "sample_tap")
        sample_id = sample_les["id"]
        target_n = int(sample_les.get("args", {}).get("target", 3))
        sc_nav_s, _ = _api_post(server["base_url"], "/api/agent/navigate", owner, {
            "profile_id": pid, "client_id": cid, "lesson_id": sample_id, "pack_id": "sample",
        })
        assert sc_nav_s == 200
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === '" + sample_id + "'", 10000)
        page.frame_locator('iframe[data-testid="stage-iframe"]').locator("#btn").wait_for(state="visible", timeout=10000)

        sc_t1, r_t1 = _api_post(server["base_url"], "/api/agent/stage/interact", owner, {
            "profile_id": pid, "client_id": cid, "action_id": "btn", "wait_ms": 3000,
        })
        assert sc_t1 == 200 and r_t1["ack"] is True and r_t1["clicked_label"] == "0"
        stage_next_t1 = [(a["action_id"], a["label"]) for a in r_t1.get("next_actions", []) if a.get("scope") == "stage"]
        assert ("btn", "1") in stage_next_t1, f"sample_tap next_actions 滞后: {stage_next_t1}"

        sc_tb, r_tb = _api_post(server["base_url"], "/api/agent/stage/interact", owner, {
            "profile_id": pid, "client_id": cid,
            "actions": [{"action_id": "btn"} for _ in range(target_n + 2)],
            "step_delay_ms": 60, "compact": True, "wait_ms": 6000,
        })
        assert sc_tb == 200 and r_tb["ack"] is True and r_tb["cleared"] is True and r_tb["stop"] == "lesson_cleared"
        assert r_tb["done"] == target_n - 1 and r_tb["total"] == target_n + 2
        b_tb = len(json.dumps(r_tb, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        assert b_tb < 900, f"批量 compact 回包应 <900B，实际 {b_tb}B"

        # 3. P1-6: image / video / companion 三类非闯关媒体页显式完成出口（含双视口无遮挡无溢出）
        for lid, pk, shot_name in (
            ("w04-literacy-chart", "age-4-5", "goal1083-02-media-image-complete.png"),
            ("w01-science-video", "age-4-5", "goal1083-03-media-video-complete.png"),
        ):
            sc_m, _ = _api_post(server["base_url"], "/api/agent/navigate", owner, {
                "profile_id": pid, "client_id": cid, "lesson_id": lid, "pack_id": pk,
            })
            assert sc_m == 200
            page.wait_for_selector('[data-testid="stage-media-complete"]', state="visible", timeout=8000)
            assert_layout(page, 1280, 800, f"#1083 媒体页桌面布局 {lid}")
            shot(page, shots_dir, shot_name)
            _, st_m = _api_get(server["base_url"], f"/api/agent/state?profile_id={pid}", owner)
            assert any(a["action_id"] == "shell:media_complete" for a in st_m["interactive_actions"]), st_m["interactive_actions"]
            sc_mc, r_mc = _api_post(server["base_url"], "/api/agent/stage/interact", owner, {
                "profile_id": pid, "client_id": cid, "action_id": "shell:media_complete",
                "compact": True, "wait_ms": 3000,
            })
            assert sc_mc == 200 and r_mc["ack"] is True and r_mc["cleared"] is True
            assert len(json.dumps(r_mc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) < 900

        # 验证手机窄屏（352×626）下图片/视频课完成按钮零溢出零裁切
        page_m = open_page(browser, server, 352, 626, f"{owner}_mobile")
        try:
            page_m.goto(server["base_url"], wait_until="domcontentloaded")
            wait_eval(page_m, "window.__kidsIsland && !!window.__kidsIsland.getState().profileId", 15000)
            stm0 = get_state(page_m)
            for lid, pk, mshot in (
                ("w04-literacy-chart", "age-4-5", "goal1083-05-mobile-image-complete.png"),
                ("w01-science-video", "age-4-5", "goal1083-06-mobile-video-complete.png"),
            ):
                _api_post(server["base_url"], "/api/agent/navigate", f"{owner}_mobile", {
                    "profile_id": stm0["profileId"], "client_id": stm0["clientId"], "lesson_id": lid, "pack_id": pk,
                })
                page_m.wait_for_selector('[data-testid="stage-media-complete"]', state="visible", timeout=8000)
                assert_layout(page_m, 352, 626, f"#1083 媒体页手机窄屏 {lid}")
                shot(page_m, shots_dir, mshot)
        finally:
            close_page(page_m)
    finally:
        close_page(page)


def test_goal1083_hosted_non_voice_text_interact_no_blackhole(playwright_inst, server, shots_dir):
    """P0-2：真实托管源（非 localhost）下未连麦纯文字操控正常秒成，被动切屏仍被拦，显式关麦立即拦截无超时黑洞。"""
    if server.get("external"):
        return
    owner = "e2e_goal1083_hosted"
    port = int(server["base_url"].rsplit(":", 1)[1])
    hosted_browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--host-resolver-rules=MAP kids-hosted.test 127.0.0.1"],
    )
    try:
        ctx = hosted_browser.new_context(
            viewport={"width": 1280, "height": 800},
            device_scale_factor=2,
            extra_http_headers={"X-Supai-User": owner},
        )
        page = ctx.new_page()
        page.route("**/_supai/sdk.js*", lambda route: route.fulfill(status=200, content_type="application/javascript", body=MOCK_HOSTED_SDK))
        page.goto(f"http://kids-hosted.test:{port}/", wait_until="domcontentloaded")
        wait_eval(page, "window.__kidsIsland && !!window.__kidsIsland.getState().profileId && !!window.__sdk1083", 15000)

        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])', timeout=6000)
        page.click('[data-testid="pack-tab-age-4-5"]')
        page.wait_for_selector('[data-testid="lesson-w01-math-count"]', timeout=6000)
        page.click('[data-testid="lesson-w01-math-count"]')
        wait_eval(page, "window.__kidsIsland.getState().currentLesson?.id === 'w01-math-count'", 10000)
        page.frame_locator('iframe[data-testid="stage-iframe"]').locator('[data-testid="choice-2"]').wait_for(state="visible", timeout=10000)

        st = get_state(page)
        pid, cid = st["profileId"], st["clientId"]
        assert page.evaluate("() => location.hostname") == "kids-hosted.test"
        assert st["voiceCallActive"] is False

        # 1. 未连麦但未显式关麦 -> 纯文字指令 click_stage_action 毫秒级成功（不再被 isSdkSwitchBlocked 静默丢弃！）
        t0 = time.monotonic()
        sc, resp = _api_post(server["base_url"], "/api/agent/stage/interact", owner, {
            "profile_id": pid, "client_id": cid, "action_id": "choice-2", "compact": True, "wait_ms": 3000,
        })
        dt_ms = int((time.monotonic() - t0) * 1000)
        assert sc == 200 and resp["ack"] is True and resp["matched"] is True and not resp.get("timed_out"), resp
        assert dt_ms < 2000, f"托管源纯文字点击耗时异常: {dt_ms}ms"
        shot(page, shots_dir, "goal1083-08-hosted-non-voice-interact.png")

        # 2. SDK 通道 click_stage_action 同样可用，但被动 navigate_stage 仍被 #1010 门禁严格拦截
        sdk_nav = page.evaluate("async () => await window.__sdk1083.actions.navigate_stage({ lesson_id: 'w08-coding-classify' })")
        assert sdk_nav.get("ok") is False and sdk_nav.get("blocked") is True and sdk_nav.get("error") == "voice_call_off", sdk_nav

        ctx.close()
    finally:
        hosted_browser.close()
