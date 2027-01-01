"""Playwright 端到端测试夹具：真实 uvicorn + 真实 SQLite + Chromium。

支持两种运行方式：
1. 本地 / CI：自动启动真实 uvicorn 服务，测试可直查 SQLite。
2. 测试环境：设置环境变量 KIDS_E2E_BASE_URL 指向已部署站点时，复用该站点（不启动本地服务、不直查数据库），
   其余流程断言相同；此时由平台代理注入身份头。
"""
from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from backend.app.config import Settings
from backend.app.main import create_app
from tools.e2e_shards import select_shard_files

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_TESTS_DIR = Path(__file__).resolve().parent


def _resolve_active_shard_files() -> set[Path] | None:
    """当设置了分片环境变量时，返回本分片允许收集的 E2E 测试文件集合；未设置则运行全量。"""
    raw_idx = os.environ.get("KIDS_E2E_SHARD_INDEX")
    raw_total = os.environ.get("KIDS_E2E_SHARD_TOTAL")
    if not raw_idx and not raw_total:
        return None
    if not raw_idx or not raw_total:
        raise pytest.UsageError(
            "KIDS_E2E_SHARD_INDEX 与 KIDS_E2E_SHARD_TOTAL 必须同时设置，禁止只设其一导致漏跑"
        )
    try:
        shard_index = int(raw_idx)
        shard_total = int(raw_total)
    except ValueError as exc:
        raise pytest.UsageError(
            f"分片环境变量必须为整数：index={raw_idx!r}, total={raw_total!r}"
        ) from exc
    return {
        p.resolve()
        for p in select_shard_files(
            FRONTEND_TESTS_DIR, shard_index=shard_index, shard_total=shard_total
        )
    }


_ACTIVE_SHARD_FILES = _resolve_active_shard_files()


def pytest_ignore_collect(collection_path: Path, config):  # noqa: ARG001
    if _ACTIVE_SHARD_FILES is None:
        return False
    resolved = Path(collection_path).resolve()
    if resolved.parent == FRONTEND_TESTS_DIR and resolved.name.startswith("test_") and resolved.suffix == ".py":
        return resolved not in _ACTIVE_SHARD_FILES
    return False


@pytest.fixture(scope="session")
def shots_dir():
    default = REPO_ROOT / "frontend_tests" / "artifacts"
    path = Path(os.environ.get("KIDS_SHOTS_DIR", str(default)))
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture(scope="session")
def server():
    external = os.environ.get("KIDS_E2E_BASE_URL")
    if external:
        yield {"base_url": external.rstrip("/"), "db_path": None, "external": True, "owner": None}
        return
    # 放系统本地临时目录（通常 /tmp）：SQLite WAL 在任务工作区（网络盘 ENAS）上锁会偶发长时间阻塞
    tmp = Path(tempfile.mkdtemp(prefix="kids-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="e2e-parent-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}", "db_path": settings.db_path, "external": False, "owner": None}
    uv.should_exit = True
    thread.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture(scope="session")
def playwright_inst():
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser(playwright_inst):
    # 容器 /dev/shm 仅 64MB，关掉 shm 使用避免多页面/视频解码时渲染进程不稳定
    b = playwright_inst.chromium.launch(headless=True, args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"])
    yield b
    b.close()


def open_page(browser, server, width, height, owner, device_scale_factor=2):
    opts = {
        "viewport": {"width": width, "height": height},
        "device_scale_factor": device_scale_factor,
    }
    if not server.get("external"):
        opts["extra_http_headers"] = {"X-Supai-User": owner}
    context = browser.new_context(**opts)
    context.add_init_script(
        """
        window.__ttsLog = [];
        window.__audioCalls = [];
        window.__msgLog = [];
        window.addEventListener('message', function (e) {
          var d = e.data || {};
          var f = document.querySelector('iframe[data-testid="stage-iframe"]');
          window.__msgLog.push({ stage: d.stage || d.event || d.type || null, sourceMatch: !!(f && e.source === f.contentWindow), sourceNull: e.source == null, origin: e.origin });
        });
        try {
          const proto = SpeechSynthesis.prototype;
          const orig = proto.speak;
          proto.speak = function (u) {
            window.__ttsLog.push({ text: u && u.text, lang: u && u.lang });
            try { return orig.call(this, u); } catch (e) {}
          };
        } catch (e) {}
        try {
          const origPlay = HTMLMediaElement.prototype.play;
          HTMLMediaElement.prototype.play = function () {
            window.__audioCalls.push({ tag: this.tagName, src: this.currentSrc || this.src || "" });
            return origPlay.apply(this, arguments);
          };
        } catch (e) {}
        """
    )
    page = context.new_page()
    page._kids_context = context
    page._kids_logs = []
    page.on("console", lambda m: page._kids_logs.append((m.type, m.text[:300])))
    page.on("pageerror", lambda e: page._kids_logs.append(("pageerror", str(e)[:300])))
    page.on("crash", lambda _: page._kids_logs.append(("crash", "page crashed")))
    page.on("requestfailed", lambda r: page._kids_logs.append(("requestfailed", r.url + " " + str(r.failure))))
    page.on("response", lambda r: page._kids_logs.append(("http", r.status, r.request.method + " " + r.url)) if r.status >= 400 else None)
    return page


def close_page(page):
    logs = getattr(page, "_kids_logs", None)
    if logs:
        print("PAGE_LOGS_TAIL:", logs[-20:])
    try:
        page._kids_context.close()
    except Exception:
        pass


E2E_SLOW = float(os.environ.get("KIDS_E2E_TIMEOUT_SCALE", "1"))  # 经平台代理的线上站每个请求约 1~2 秒，启动链路长，线上实测放大超时


def goto_ready(page, base_url):
    # 不使用 networkidle：页面有 SSE 长连接和 5 秒护眼心跳，networkidle 会偶发永不满足
    page.goto(base_url + "/", wait_until="domcontentloaded", timeout=int(20000 * E2E_SLOW))
    try:
        page.wait_for_selector('body[data-ready="true"]', timeout=int(20000 * E2E_SLOW))
    except Exception as e:
        try:
            diag = page.evaluate("() => ({ready: document.body && document.body.dataset.ready, boot: (document.querySelector('#boot-message')||{}).textContent, html: document.body ? document.body.innerText.slice(0, 200) : ''})")
        except Exception as e2:
            diag = {"eval_error": str(e2)}
        raise AssertionError(f"页面未就绪: {diag} logs={getattr(page, '_kids_logs', [])[-10:]}") from e
    page.wait_for_timeout(350)


def get_state(page):
    return page.evaluate("window.__kidsIsland.getState()")


def wait_eval(page, expr: str, timeout_ms: int = 8000, interval_ms: int = 80):
    """确定性条件轮询：轮询页面 JS 表达式直至返回真值，替代脆弱固定 wait_for_timeout。"""
    deadline = time.time() + (timeout_ms * E2E_SLOW) / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as exc:
            last = exc
        page.wait_for_timeout(interval_ms)
    raise AssertionError(f"wait_eval 超时({timeout_ms}ms): {expr[:140]} last={last!r}")


def wait_until(predicate, timeout_ms: int = 8000, interval_ms: int = 100, desc: str = "condition", page=None):
    """确定性条件轮询：轮询 Python 谓词（如后端 API 查询或 Playwright 事件回调状态）直至返回真值。

    注意：在 Playwright Sync API 中，若谓词依赖 page.on("request"/"response") 等回调更新列表，
    必须传入 page=page，由 page.wait_for_timeout(interval_ms) 驱动 Playwright 事件循环派发回调。
    """
    deadline = time.time() + (timeout_ms * E2E_SLOW) / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = predicate()
            if last:
                return last
        except Exception as exc:
            last = exc
        if page is not None:
            page.wait_for_timeout(interval_ms)
        else:
            time.sleep(interval_ms / 1000.0)
    raise AssertionError(f"wait_until 超时({timeout_ms}ms): {desc} last={last!r}")


def api_fetch(page, method, path, body=None, token=None):
    return page.evaluate(
        """async ({method, path, body, token}) => {
            const headers = {};
            if (body !== undefined && body !== null) headers['Content-Type'] = 'application/json';
            if (token) headers['X-Parent-Token'] = token;
            const res = await fetch(path, {
              method, headers, credentials: 'same-origin',
              body: body === undefined || body === null ? undefined : JSON.stringify(body),
            });
            const ct = res.headers.get('content-type') || '';
            const data = ct.includes('json') ? await res.json() : await res.text();
            return { status: res.status, data };
        }""",
        {"method": method, "path": path, "body": body, "token": token},
    )


def navigate_local(page, *, lesson_id=None, pack_id=None, scene=None):
    """通过当前浏览器标签页自身的本地用户导航入口切关或回首页（携带本 Tab 密钥与 localUserInitiated=true）。"""
    payload = {}
    if lesson_id is not None:
        payload["lesson_id"] = lesson_id
    if pack_id is not None:
        payload["pack_id"] = pack_id
    if scene is not None:
        payload["scene"] = scene
    return page.evaluate("(opts) => window.__kidsIsland.navigateLocal(opts)", payload)


def push_command(page, command):
    st = get_state(page)
    sec = page.evaluate("() => { try { return window.sessionStorage.getItem('kids-island:client-sec') || null; } catch (e) { return null; } }")
    return api_fetch(
        page,
        "POST",
        "/api/stage/command",
        {
            "profile_id": st["profileId"],
            "command": command,
            "target_client_id": st.get("clientId"),
            "client_secret": sec,
        },
    )


def active_frame(page, selector, timeout_ms=10000):
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            try:
                if frame.locator(selector).count() > 0:
                    return frame
            except Exception:
                pass
        page.wait_for_timeout(100)
    raise AssertionError(f"没有找到包含 {selector} 的子 frame")


def open_lesson(page, lesson_id, wait_selector):
    page.click('[data-testid="open-lessons"]')
    page.wait_for_selector('[data-testid="lessons-layer"]:not([hidden])')
    if page.locator(f'[data-testid="lesson-{lesson_id}"]').count() == 0:
        target_tab = "pack-tab-age-4-5" if lesson_id.startswith(("w0", "w1")) else "pack-tab-island"
        tab = page.locator(f'[data-testid="{target_tab}"]')
        if tab.count() > 0:
            tab.click()
    page.wait_for_selector(f'[data-testid="lesson-{lesson_id}"]')
    page.click(f'[data-testid="lesson-{lesson_id}"]')
    page.wait_for_selector(f'[data-testid="lessons-layer"]', state="hidden")
    page.wait_for_selector(wait_selector, timeout=10000)


def layout_metrics(page):
    return page.evaluate(
        """() => {
            const stage = document.querySelector('#main-stage').getBoundingClientRect();
            const rail = document.querySelector('#subtitle-rail').getBoundingClientRect();
            const view = document.querySelector('#stage-view').getBoundingClientRect();
            const selectors = ['.brand', '.corner-btn', '#subtitle-rail', '#subtitle-text', '#audio-status', '#btn-bobo-talk', '#stage-view'];
            const outside = [];
            for (const sel of selectors) {
              for (const el of document.querySelectorAll(sel)) {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && (r.left < -1 || r.right > innerWidth + 1 || r.top < -1 || r.bottom > innerHeight + 1)) {
                  outside.push(sel);
                }
              }
            }
            const bodyStyle = getComputedStyle(document.body);
            const htmlStyle = getComputedStyle(document.documentElement);
            const viewport = document.querySelector('meta[name=viewport]').getAttribute('content');
            return {
              iw: innerWidth, ih: innerHeight,
              scrollW: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
              scrollH: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),
              stage: { top: stage.top, bottom: stage.bottom, left: stage.left, right: stage.right, height: stage.height, width: stage.width },
              rail: { top: rail.top, bottom: rail.bottom, left: rail.left, right: rail.right, height: rail.height, width: rail.width },
              viewHeight: view.height,
              stageRatio: stage.height / innerHeight,
              railRatio: rail.height / innerHeight,
              overlap: stage.bottom > rail.top + 0.5,
              outside,
              bodyOverflow: bodyStyle.overflow,
              htmlOverflow: htmlStyle.overflow,
              userSelect: bodyStyle.userSelect || bodyStyle.webkitUserSelect,
              touchAction: bodyStyle.touchAction,
              viewport,
              fontsReady: document.fonts.check('16px KidsRound'),
            };
        }"""
    )


def assert_layout(page, width, height, label=""):
    m = layout_metrics(page)
    assert m["iw"] == width and m["ih"] == height, f"{label} 视口不对: {m}"
    assert m["scrollW"] <= width, f"{label} 出现横向滚动: {m}"
    assert m["scrollH"] <= height, f"{label} 出现纵向滚动: {m}"
    assert m["bodyOverflow"] == "hidden" and m["htmlOverflow"] == "hidden", f"{label} 页面允许滚动: {m}"
    assert 0.80 <= m["stageRatio"] <= 0.94, f"{label} 主舞台占比不在 80%-94%: {m['stageRatio']}"
    assert 0.04 <= m["railRatio"] <= 0.14, f"{label} 底部语音字幕轨占比不在 4%-14%（#960 紧凑底栏契约）: {m['railRatio']}"
    assert not m["overlap"], f"{label} 主舞台与字幕轨重叠: {m}"
    assert m["stage"]["top"] >= 0 and m["rail"]["bottom"] <= height + 0.5, f"{label} 越界: {m}"
    assert m["outside"] == [], f"{label} 有元素超出视口: {m['outside']}"
    assert m["userSelect"] == "none" or m["touchAction"] == "manipulation", f"{label} 未禁选字/缩放: {m}"
    assert "user-scalable=no" in m["viewport"] and "maximum-scale=1" in m["viewport"], f"{label} viewport 未禁缩放"
    assert m["fontsReady"], f"{label} 中文字体未加载"
    return m


def shot(page, shots_dir, name):
    path = Path(shots_dir) / name
    page.screenshot(path=str(path))
    return path


def db_rows(db_path, sql, params=()):
    assert db_path is not None, "测试环境模式下没有本地数据库，改用 API 核对"
    conn = sqlite3.connect(str(db_path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def get_parent_token_via_api(page):
    ch = api_fetch(page, "POST", "/api/parent/challenge")
    assert ch["status"] == 200, ch
    a, b = [int(x) for x in ch["data"]["question"].split("=")[0].split("×")]
    unlocked = api_fetch(page, "POST", "/api/parent/unlock", {"challenge": ch["data"]["challenge"], "answer": a * b})
    assert unlocked["status"] == 200, unlocked
    return unlocked["data"]["parent_token"]
