"""目标 #1012 Playwright 真浏览器双视口实测：
1. iPad（1024×768）与手机（390×844）1 Mbps 首屏冷加载仅请求 1 个哈希打包 JS + 1 个哈希 CSS（gzip + immutable），
   15 个懒加载模块 0 回流，二次访问 0 RTT 缓存命中且页面交互与布局完全正常；
2. Android WebView（无 speechSynthesis）+ 慢唤醒 + 恢复旧字幕下，`window.load` 完成前自动 POST /api/tts 严格为 0 笔，
   `window.load` 完成后自动补播且并发度 <= 1，同文本二次播报命中客户端内存 Blob 缓存（0 额外网络请求），
   用户显式手势触发播报零延迟放行。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

import pytest

from conftest import assert_layout, close_page, get_state, goto_ready, open_page, shot, wait_until

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #1012 本地真实 uvicorn + 模拟上游 TTS + Playwright 双视口回归实测",
)


def _make_wav_bytes(size: int = 32000) -> bytes:
    payload = max(128, size - 44)
    return (
        b"RIFF"
        + (payload + 36).to_bytes(4, "little")
        + b"WAVEfmt "
        + (16).to_bytes(4, "little")
        + (1).to_bytes(2, "little")
        + (1).to_bytes(2, "little")
        + (16000).to_bytes(4, "little")
        + (32000).to_bytes(4, "little")
        + (2).to_bytes(2, "little")
        + (16).to_bytes(2, "little")
        + b"data"
        + payload.to_bytes(4, "little")
        + b"\x00" * payload
    )


def _attach_cdp_recorder(page, throttle_1mbps: bool = True):
    cdp = page._kids_context.new_cdp_session(page)
    cdp.send("Network.enable")
    if throttle_1mbps:
        cdp.send(
            "Network.emulateNetworkConditions",
            {
                "offline": False,
                "latency": 60,
                "downloadThroughput": 125000,
                "uploadThroughput": 125000,
            },
        )
    records: list[dict] = []
    by_id: dict[str, dict] = {}

    def on_req(params):
        rid = params["requestId"]
        url = params["request"]["url"]
        if url.startswith("data:"):
            path = url.split(",", 1)[0]
        else:
            u = urlparse(url)
            path = u.path + (f"?{u.query}" if u.query else "")
        rec = {
            "id": rid,
            "path": path,
            "method": params["request"]["method"],
            "status": None,
            "encoding": "",
            "cache_control": "",
            "from_cache": False,
            "served_from_memory_cache": False,
            "encoded_bytes": 0,
            "post_data": params["request"].get("postData", ""),
        }
        by_id[rid] = rec
        records.append(rec)

    def on_served_from_cache(params):
        rec = by_id.get(params["requestId"])
        if rec:
            rec["from_cache"] = True
            rec["served_from_memory_cache"] = True

    def on_resp(params):
        rec = by_id.get(params["requestId"])
        if not rec:
            return
        resp = params["response"]
        hdrs = {k.lower(): v for k, v in (resp.get("headers") or {}).items()}
        rec["status"] = resp.get("status")
        rec["encoding"] = hdrs.get("content-encoding", "")
        rec["cache_control"] = hdrs.get("cache-control", "")
        rec["from_cache"] = bool(
            rec["from_cache"]
            or resp.get("fromDiskCache")
            or resp.get("fromMemoryCache")
            or resp.get("fromServiceWorker")
        )
        # Blink Memory Cache 命中时 response.encodedDataLength 填的是历史缓存体积，非本次走网字节
        if not rec["from_cache"]:
            rec["encoded_bytes"] = int(resp.get("encodedDataLength") or 0)

    def on_fin(params):
        rec = by_id.get(params["requestId"])
        if rec:
            fin_bytes = int(params.get("encodedDataLength") or 0)
            rec["encoded_bytes"] = fin_bytes if rec["from_cache"] else max(rec["encoded_bytes"], fin_bytes)

    cdp.on("Network.requestWillBeSent", on_req)
    cdp.on("Network.requestServedFromCache", on_served_from_cache)
    cdp.on("Network.responseReceived", on_resp)
    cdp.on("Network.loadingFinished", on_fin)
    return records


@pytest.mark.parametrize("vp_tag,w,h", [("ipad", 1024, 768), ("mobile", 390, 844)])
def test_1012_bundled_esm_single_request_immutable_and_warm_cache_hit(server, browser, shots_dir, vp_tag, w, h):
    """iPad/手机 1 Mbps 首屏冷加载仅请求 1 个哈希打包 JS 与 1 个哈希 CSS（gzip+immutable），二次访问 0 RTT 命中缓存。"""
    page = open_page(browser, server, w, h, f"g1012_bundle_{vp_tag}")
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        records = _attach_cdp_recorder(page, throttle_1mbps=True)
        goto_ready(page, server["base_url"])
        page.wait_for_timeout(400)

        assert_layout(page, w, h, f"#1012 {vp_tag} 首屏打包后布局")
        shot(page, shots_dir, f"1012-01-{vp_tag}-bundled-home.png")

        js_reqs = [r for r in records if r["path"].endswith(".js") and r["path"] != "/sw.js"]
        css_reqs = [r for r in records if r["path"].endswith(".css")]
        assert len(js_reqs) == 1, f"首屏 JS 模块应合并为 1 笔请求，实际 {len(js_reqs)}: {[r['path'] for r in js_reqs]}"
        assert len(css_reqs) == 1, f"首屏 CSS 应为 1 笔请求，实际 {len(css_reqs)}: {[r['path'] for r in css_reqs]}"
        assert js_reqs[0]["path"].startswith("/dist/app."), js_reqs[0]
        assert css_reqs[0]["path"].startswith("/dist/styles."), css_reqs[0]
        assert js_reqs[0]["encoding"] == "gzip", js_reqs[0]
        assert css_reqs[0]["encoding"] == "gzip", css_reqs[0]
        assert "max-age=31536000" in js_reqs[0]["cache_control"] and "immutable" in js_reqs[0]["cache_control"]
        assert "max-age=31536000" in css_reqs[0]["cache_control"] and "immutable" in css_reqs[0]["cache_control"]

        # 严禁回流原 11 个散碎静态子模块或 15 个按需懒加载模块
        leaked_js = [r["path"] for r in records if r["path"].startswith("/js/")]
        assert leaked_js == [], f"首屏不应再串行请求散碎 /js/* 模块: {leaked_js}"

        total_wire = sum(r["encoded_bytes"] for r in records if not r["path"].startswith("data:"))
        assert total_wire < 160 * 1024, f"首屏传输超预算: {total_wire / 1024:.2f} KB"

        # 二次访问复载：哈希入口 JS 与 CSS 全部命中缓存（0 B 网络下载）
        idx_warm = len(records)
        goto_ready(page, server["base_url"])
        warm_dist = [r for r in records[idx_warm:] if r["path"].startswith("/dist/")]
        warm_paths = {r["path"] for r in warm_dist}
        assert any(p.startswith("/dist/app.") for p in warm_paths) and any(
            p.startswith("/dist/styles.") for p in warm_paths
        ), f"二次访问应复用 2 个哈希入口资源: {warm_dist}"
        for wr in warm_dist:
            assert wr["from_cache"] is True and wr["encoded_bytes"] == 0, f"二次访问未命中长缓存: {wr}"

        # 验证按需懒加载交互仍完全可用（打开选课抽屉 -> 动态 import("/js/lesson-drawer.js")）
        page.click('[data-testid="open-lessons"]')
        page.wait_for_selector('[data-testid="lesson-arith-add-01"]', timeout=12000)
        assert page_errors == [], f"pageerror: {page_errors}"
    finally:
        close_page(page)


@pytest.fixture()
def g1012_tts_env():
    wav_bytes = _make_wav_bytes(48000)
    calls: list[dict] = []
    in_flight = {"cur": 0, "max": 0}
    lock = threading.Lock()

    class MockPlat(BaseHTTPRequestHandler):
        def do_POST(self):
            ln = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(ln).decode("utf-8", "replace")
            with lock:
                in_flight["cur"] += 1
                in_flight["max"] = max(in_flight["max"], in_flight["cur"])
                calls.append({"ts": time.monotonic(), "path": self.path, "body": raw})
            try:
                time.sleep(0.12)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav_bytes)))
                self.end_headers()
                self.wfile.write(wav_bytes)
            finally:
                with lock:
                    in_flight["cur"] -= 1

        def log_message(self, *args):
            pass

    plat = HTTPServer(("127.0.0.1", 0), MockPlat)
    plat_port = plat.server_address[1]
    threading.Thread(target=plat.serve_forever, daemon=True).start()

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp_db.close()
    env = {
        **os.environ,
        "KIDS_DB": tmp_db.name,
        "SUPAI_PLATFORM_URL": f"http://127.0.0.1:{plat_port}",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app_factory", "--factory", "--host", "127.0.0.1", "--port", str(port)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"{base}/healthz", timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.15)
    try:
        yield {"base_url": base, "calls": calls, "in_flight": in_flight}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        plat.shutdown()
        try:
            os.unlink(tmp_db.name)
        except OSError:
            pass


def test_1012_webview_zero_tts_before_load_and_single_flight_dedup_cache(browser, g1012_tts_env, shots_dir):
    """Android WebView 慢唤醒 + 恢复字幕：window.load 前 0 笔自动 POST /api/tts，之后补播单飞行且同文本命中内存缓存。"""
    base = g1012_tts_env["base_url"]
    owner = "g1012_webview_owner"

    # 预置历史舞台与非 silent 字幕，还原真机冷启同时存在恢复字幕与慢唤醒提示的并发场景
    req_p = urllib.request.Request(
        f"{base}/api/profiles",
        data=json.dumps({"nickname": "小探险家", "theme": "island"}).encode(),
        headers={"Content-Type": "application/json", "X-Supai-User": owner},
        method="POST",
    )
    pid = json.loads(urllib.request.urlopen(req_p).read())["id"]
    for cmd in (
        {"op": "stage.show", "kind": "companion", "scene": "island"},
        {"op": "subtitle.speak", "text": "欢迎回来小探险家，今天一起来冒险吧！", "mood": "happy"},
    ):
        req_c = urllib.request.Request(
            f"{base}/api/stage/command",
            data=json.dumps({"profile_id": pid, "command": cmd}).encode(),
            headers={"Content-Type": "application/json", "X-Supai-User": owner},
            method="POST",
        )
        urllib.request.urlopen(req_c).read()

    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 Chrome/124.0.0.0 Mobile Safari/537.36 SupaiApp/0.6.44",
        extra_http_headers={"X-Supai-User": owner, "X-Supai-Token": "tok_g1012_secret"},
    )
    page = ctx.new_page()
    page._kids_context = ctx
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        # 模拟移动弱网下首屏收尾资源（sdk.js 与背景 SVG）仍在加载，延后 window.load 以便精准观测 pre-load 窗口
        def slow_sdk(route):
            time.sleep(0.35)
            route.fulfill(
                status=200,
                content_type="application/javascript",
                body="""
                window.SupaiSiteSDK = {
                  create() {
                    return {
                      clientId: "cli-g1012",
                      isVoiceActive: () => false,
                      async init() {
                        await new Promise(r => setTimeout(r, 60));
                        return {
                          permissions: ["microphone", "voice:call", "site_agent:task"],
                          task_no: 2100,
                          task_state: "starting",
                          woken: true,
                          reused: false,
                          needs_consent: false,
                          voice_default_on: true,
                          voice_enabled_pref: true,
                        };
                      },
                      async startVoice() { return { ok: false }; },
                      stopVoice() {},
                      async pushState() { return { ok: true }; },
                      destroy() {},
                    };
                  }
                };
                """,
            )

        page.route("**/_supai/sdk.js*", slow_sdk)
        page.route("**/assets/companion-valley.svg*", lambda r: (time.sleep(0.55), r.continue_()))

        load_ts = [None]
        tts_reqs: list[dict] = []
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")

        def on_req(ev):
            u = urlparse(ev["request"]["url"])
            if u.path == "/api/tts":
                tts_reqs.append(
                    {
                        "before_load": load_ts[0] is None,
                        "body": ev["request"].get("postData", ""),
                    }
                )

        cdp.on("Network.requestWillBeSent", on_req)
        page.on("load", lambda: load_ts.__setitem__(0, time.monotonic()))

        page.add_init_script(
            """
            (() => {
              if (window.parent !== window) return;
              try { delete window.speechSynthesis; } catch (e) {}
              Object.defineProperty(window, "speechSynthesis", { configurable: true, value: undefined });
              window.__kidsEnableSupaiSdk = true;
              window.__kidsBootWakeWaitMs = 90;
            })();
            """
        )

        page.goto(base + "/", wait_until="load")
        page.wait_for_function("() => document.body.dataset.ready === 'true'", timeout=15000)

        # 1. 硬门槛：window.load 完成前自动触发的 POST /api/tts 严格为 0 笔
        before_load_tts = [r for r in tts_reqs if r["before_load"]]
        assert before_load_tts == [], f"window.load 完成前违规发起了 POST /api/tts: {before_load_tts}"

        # 2. 等待 load 之后延迟补播完成，且只发合并后的最新 1 笔，单飞行 maxInFlight <= 1
        page.wait_for_function(
            "() => window.__kidsIsland.getState().subtitle.platformTtsPlays >= 1",
            timeout=8000,
        )
        st1 = get_state(page)["subtitle"]
        assert st1["platformTtsDeferredForLoad"] >= 1, st1
        assert st1["platformTtsMaxInFlight"] <= 1, st1
        assert len(tts_reqs) == 1, f"首屏自动 TTS 应合并为 1 笔，实际 {len(tts_reqs)}: {tts_reqs}"
        assert g1012_tts_env["in_flight"]["max"] <= 1, g1012_tts_env["in_flight"]

        # 3. 同文本二次播报必须命中客户端 Blob LRU 缓存，0 次额外 /api/tts 网络请求，且等待实际播放完成防与第 4 步竞态
        plays_after_step2 = st1["platformTtsPlays"]
        reqs_before_repeat = len(tts_reqs)
        page.evaluate(
            """() => window.__kidsIsland.subtitle.speakUserDemo(
              { text: "站点正在启动中，波波正在醒来，请稍等一下哦！" },
              { userInitiated: true }
            )"""
        )
        page.wait_for_function(
            f"""() => {{
              const s = window.__kidsIsland.getState().subtitle;
              return s.platformTtsCacheHits >= 1 && s.platformTtsPlays >= {plays_after_step2 + 1};
            }}""",
            timeout=8000,
        )
        assert len(tts_reqs) == reqs_before_repeat, f"同文本二次播报未命中客户端缓存，重复发了网络请求: {tts_reqs}"

        # 4. 连续快速触发 3 笔不同文本播报：始终维持单飞行 maxInFlight <= 1，且最终句抢占胜出并实际播放
        plays_before_step4 = get_state(page)["subtitle"]["platformTtsPlays"]
        page.evaluate(
            """() => {
              const s = window.__kidsIsland.subtitle;
              s.speakUserDemo({ text: "第一句并发测试文本" }, { userInitiated: true });
              s.speakUserDemo({ text: "第二句并发测试文本" }, { userInitiated: true });
              s.speakUserDemo({ text: "第三句最终有效文本" }, { userInitiated: true });
            }"""
        )
        page.wait_for_function(
            f"""() => {{
              const s = window.__kidsIsland.getState().subtitle;
              return s.platformTtsPlays >= {plays_before_step4 + 1} && s.text === "第三句最终有效文本";
            }}""",
            timeout=10000,
        )
        st2 = get_state(page)["subtitle"]
        assert st2["platformTtsMaxInFlight"] <= 1, st2
        assert g1012_tts_env["in_flight"]["max"] <= 1, g1012_tts_env["in_flight"]

        assert_layout(page, 390, 844, "#1012 Android WebView 手机视口")
        shot(page, shots_dir, "1012-02-mobile-webview-deferred-tts.png")
        assert page_errors == [], f"pageerror: {page_errors}"
    finally:
        close_page(page)


def test_1024_hosted_sdk_zero_audio_backflow_and_no_sw_memory_cache_hit(server, browser):
    """目标 #1024 托管站模拟 E2E：
    1. 模拟真实托管站 window.SupaiSiteSDK 启动并触发 sdk-context 懒加载：
       - /dist/sdk-context.<hash>.js 以 gzip + max-age=31536000, immutable 正常加载；
       - /js/audio.js、/js/audio-arbiter.js、/js/sdk-context.js 网络请求严格为 0；
       - sanitizeContextText（[say] 剥离 + 凭据脱敏）在托管站上下文推送中正常工作；
    2. 打开换装间懒加载 /js/secondary-panels.js：/js/companion.js 网络请求严格为 0，波波预览正常渲染；
    3. 禁用 Service Worker（service_workers='block'）模拟线上 SW 尚未激活场景：
       二次导航 /dist/app.<hash>.js、/dist/styles.<hash>.css、/dist/sdk-context.<hash>.js
       均以 from_cache=True、encoded_bytes=0、ResourceTiming.transferSize=0 命中本地缓存。
    """
    context = browser.new_context(
        viewport={"width": 1024, "height": 768},
        device_scale_factor=2,
        service_workers="block",
        extra_http_headers={"X-Supai-User": "g1024_hosted_sdk"},
    )
    context.add_init_script(
        """
        window.__sdkPushes = [];
        window.__kidsEnableSupaiSdk = true;
        window.SupaiSiteSDK = {
          create(opts) {
            window.__sdkOpts = opts;
            return {
              clientId: "e2e-1024-sdk",
              async init() {
                if (opts && typeof opts.onVoiceState === "function") {
                  opts.onVoiceState({ state: "off", active: false, muted: false, explicitOff: true });
                }
                return {
                  permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  task_no: 2100,
                  reused: true,
                };
              },
              isVoiceActive: () => false,
              startVoice: async () => ({ ok: true }),
              stopVoice: () => {},
              reportLocalSpeechStart() {},
              reportLocalSpeechEnd() {},
              async pushState(payload) { window.__sdkPushes.push(payload); return { ok: true }; },
              async reportEvent(payload) { window.__sdkPushes.push(payload); return { ok: true }; },
              destroy() {},
            };
          },
        };
        """
    )
    page = context.new_page()
    page._kids_context = context
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        records = _attach_cdp_recorder(page, throttle_1mbps=False)
        goto_ready(page, server["base_url"])
        wait_until(
            lambda: any(
                r["path"].startswith("/dist/sdk-context.") and r["status"] == 200
                for r in records
            ),
            timeout_ms=10000,
            desc="托管站首屏按需加载 /dist/sdk-context.<hash>.js 完成",
            page=page,
        )

        cold_paths = [r["path"] for r in records]
        assert "/js/audio.js" not in cold_paths, f"首屏重复下载了 /js/audio.js: {cold_paths}"
        assert "/js/audio-arbiter.js" not in cold_paths, f"首屏连锁重复下载了 /js/audio-arbiter.js: {cold_paths}"
        assert "/js/sdk-context.js" not in cold_paths, f"应命中哈希长缓存 /dist/sdk-context.<hash>.js: {cold_paths}"

        sdk_ctx_reqs = [r for r in records if r["path"].startswith("/dist/sdk-context.") and r["path"].endswith(".js")]
        assert len(sdk_ctx_reqs) == 1, f"托管站启动应按需加载 1 笔哈希 sdk-context: {cold_paths}"
        assert sdk_ctx_reqs[0]["encoding"] == "gzip", sdk_ctx_reqs[0]
        assert "max-age=31536000" in sdk_ctx_reqs[0]["cache_control"] and "immutable" in sdk_ctx_reqs[0]["cache_control"], sdk_ctx_reqs[0]

        # 验证哈希 sdk-context 模块导出与 [say] 剥离 / 凭据脱敏行为正常
        sanitized = page.evaluate(
            f"""async () => {{
              const m = await import({json.dumps(sdk_ctx_reqs[0]["path"])});
              return {{
                say: m.sanitizeContextText("[say] 你好 Bearer abcdef123456 朋友"),
                snap: m.buildSdkPushSnapshot({{ stage_kind: "companion", lesson_title: "【say】数恐龙蛋" }}),
              }};
            }}"""
        )
        assert "[say]" not in sanitized["say"] and "abcdef123456" not in sanitized["say"] and "[已脱敏]" in sanitized["say"], sanitized
        assert sanitized["snap"].get("lesson_title") == "数恐龙蛋", sanitized

        # 打开换装间懒加载 secondary-panels.js，验证不回流下载已打包的 /js/companion.js
        page.click('[data-testid="star-jar"]')
        page.wait_for_selector('#dress-layer:not([hidden])', timeout=10000)
        page.wait_for_selector('#dress-preview .bobo', timeout=10000)
        after_dress_paths = [r["path"] for r in records]
        assert "/js/companion.js" not in after_dress_paths, f"换装间回流下载了 /js/companion.js: {after_dress_paths}"
        assert "/js/secondary-panels.js" in after_dress_paths

        # 禁用 SW 场景下二次导航：全部 /dist/* 必须命中 Blink Memory/Disk Cache（0 B 传输）
        idx_warm = len(records)
        goto_ready(page, server["base_url"])
        wait_until(
            lambda: any(
                r["path"].startswith("/dist/sdk-context.") and r["status"] == 200
                for r in records[idx_warm:]
            ),
            timeout_ms=10000,
            desc="禁用 SW 二次导航 /dist/sdk-context.<hash>.js 复载完成",
            page=page,
        )
        warm_dist = [r for r in records[idx_warm:] if r["path"].startswith("/dist/")]
        warm_paths = {r["path"] for r in warm_dist}
        assert any(p.startswith("/dist/app.") for p in warm_paths)
        assert any(p.startswith("/dist/styles.") for p in warm_paths)
        assert any(p.startswith("/dist/sdk-context.") for p in warm_paths)
        for wr in warm_dist:
            assert wr["from_cache"] is True and wr["encoded_bytes"] == 0, f"无 SW 二次导航未命中缓存: {wr}"

        perf_dist = page.evaluate(
            """() => performance.getEntriesByType('resource')
              .filter(e => new URL(e.name).pathname.startsWith('/dist/'))
              .map(e => ({ path: new URL(e.name).pathname, transferSize: e.transferSize }))"""
        )
        assert len(perf_dist) >= 3, perf_dist
        for item in perf_dist:
            assert item["transferSize"] == 0, f"ResourceTiming transferSize 非 0: {item}"

        assert page_errors == [], f"pageerror: {page_errors}"
    finally:
        context.close()
