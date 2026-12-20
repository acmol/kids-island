"""目标 #737 后端分层加载、响应压缩、缓存头与安全隔离契约单测。"""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "owner_lazy_alice"}
BOB = {"x-supai-user-id": "owner_lazy_bob"}


def test_gzip_compression_for_text_assets_and_not_sse(client):
    """HTML/CSS/JS/SVG/JSON/模板开启 Gzip 压缩；SSE 流式响应绝不被 Gzip 缓冲。"""
    for path in ("/", "/styles.css", "/app.js", "/templates/block_maze.html", "/api/courses/island/catalog"):
        r = client.get(path, headers={"Accept-Encoding": "gzip"})
        assert r.status_code == 200, path
        assert r.headers.get("content-encoding") == "gzip", f"{path} missing gzip encoding: {dict(r.headers)}"
        wire_len = int(r.headers.get("content-length") or 0) or r.num_bytes_downloaded
        raw_len = len(r.content)
        assert 0 < wire_len < raw_len * 0.55, f"{path} gzip ratio unexpected: compressed={wire_len} raw={raw_len}"

    # SSE 必须保持 text/event-stream 且不启用 gzip 缓冲
    pid = client.post("/api/profiles", json={"nickname": "流式测试"}, headers=ALICE).json()["id"]
    client.post(
        "/api/stage/command",
        json={"profile_id": pid, "command": {"op": "stage.show", "kind": "companion", "scene": "island"}},
        headers=ALICE,
    )
    sse = client.get(
        f"/api/profiles/{pid}/stage/stream?after=0&max_events=1",
        headers={**ALICE, "Accept-Encoding": "gzip"},
    )
    assert sse.status_code == 200
    assert "text/event-stream" in (sse.headers.get("content-type") or "")
    assert "gzip" not in (sse.headers.get("content-encoding") or "").lower()
    assert "no-cache" in (sse.headers.get("cache-control") or "")


def test_static_cache_control_and_etag_headers(client):
    """入口/SW 保持 no-cache；核心脚本/模板/课程媒体/WOFF2 字体带合理 Cache-Control 与 ETag。"""
    assert client.get("/").headers.get("cache-control") == "no-cache"
    assert client.get("/sw.js").headers.get("cache-control") == "no-cache"
    assert client.get("/manifest.webmanifest").headers.get("cache-control") == "no-cache"

    js = client.get("/app.js")
    assert js.status_code == 200
    assert "max-age=" in (js.headers.get("cache-control") or "")
    assert js.headers.get("etag")

    tpl = client.get("/templates/stage_count.html")
    assert tpl.status_code == 200
    assert "max-age=" in (tpl.headers.get("cache-control") or "")
    assert tpl.headers.get("etag")
    tpl_304 = client.get("/templates/stage_count.html", headers={"If-None-Match": tpl.headers["etag"]})
    assert tpl_304.status_code == 304

    svg = client.get("/courses/island/media/rainbow-scene.svg")
    assert svg.status_code == 200
    assert "max-age=86400" in (svg.headers.get("cache-control") or "")
    assert svg.headers.get("etag")

    wav = client.get("/courses/island/audio/welcome.wav")
    assert wav.status_code == 200
    assert "max-age=86400" in (wav.headers.get("cache-control") or "")

    # 字体分片不可变长效缓存 + CORS
    w2 = client.get("/fonts/kids-shell.woff2")
    assert w2.status_code == 200
    assert "immutable" in (w2.headers.get("cache-control") or "")
    assert w2.headers.get("access-control-allow-origin") == "*"


def test_courses_list_and_catalog_summary_vs_full_and_etag_isolation(client):
    """/api/courses 带轻量 outfits 供首屏使用；/catalog?view=summary 极简且支持 ETag 304 与用户隔离。"""
    packs_resp = client.get("/api/courses")
    assert packs_resp.status_code == 200
    packs = packs_resp.json()["packs"]
    island = next(p for p in packs if p["pack_id"] == "island")
    assert isinstance(island.get("outfits"), list) and len(island["outfits"]) >= 1
    assert "weeks_detail" not in island and "lessons_detail" not in island

    full_r = client.get("/api/courses/age-4-5/catalog")
    sum_r = client.get("/api/courses/age-4-5/catalog?view=summary")
    assert full_r.status_code == 200 and sum_r.status_code == 200
    full_data = full_r.json()
    sum_data = sum_r.json()
    assert len(json.dumps(sum_data, ensure_ascii=False)) < len(json.dumps(full_data, ensure_ascii=False))
    for w in sum_data["weeks"]:
        assert "parent_tips" not in w
        assert "summary" not in w
        for les in w["lessons"]:
            for forbidden in ("args", "html", "src", "audio_url", "subtitle"):
                assert forbidden not in les, f"summary catalog leaked heavy field {forbidden}"
    assert "weekly_rhythm" not in sum_data
    assert "video_manifest" not in sum_data

    # ETag + 304
    etag = sum_r.headers.get("etag")
    assert etag
    r304 = client.get("/api/courses/age-4-5/catalog?view=summary", headers={"If-None-Match": etag})
    assert r304.status_code == 304

    # 安全隔离：Alice 新增动态关后，Alice 与 Bob 的 catalog ETag 与结果互不串号
    client.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "dyn-alice-only",
            "pack_id": "island",
            "week": 99,
            "title": "Alice专属关",
            "domain": "math",
            "kind": "html",
            "html": "<p>secret</p>",
        },
        headers=ALICE,
    )
    cat_a = client.get("/api/courses/island/catalog?view=summary", headers=ALICE)
    cat_b = client.get("/api/courses/island/catalog?view=summary", headers=BOB)
    assert cat_a.status_code == 200 and cat_b.status_code == 200
    assert cat_a.headers.get("etag") != cat_b.headers.get("etag")
    ids_a = {l["id"] for w in cat_a.json()["weeks"] for l in w["lessons"]}
    ids_b = {l["id"] for w in cat_b.json()["weeks"] for l in w["lessons"]}
    assert "dyn-alice-only" in ids_a and "dyn-alice-only" not in ids_b


def test_security_boundaries_under_compression_and_cache(client):
    """安全验证：课程 JSON 仍 404、路径穿越阻断、恶意 view 参数不反射/不崩溃。"""
    assert client.get("/courses/island/course-pack.json", headers={"Accept-Encoding": "gzip"}).status_code == 404
    assert client.get("/courses/island/weeks/arithmetic.json", headers={"Accept-Encoding": "gzip"}).status_code == 404
    assert client.get("/fonts/..%2F..%2Fbackend%2Fapp%2Fmain.py").status_code == 404
    bad_view = client.get("/api/courses/island/catalog?view=<script>alert(1)</script>")
    assert bad_view.status_code == 422
    assert "<script>" not in bad_view.text


def test_font_chunks_manifest_and_sw_shell_guards():
    """字体分片清单完整性 + Service Worker 严禁在 SHELL 中预缓存课件模块与大图标。"""
    manifest_path = REPO_ROOT / "frontend" / "fonts" / "font-chunks.json"
    assert manifest_path.is_file(), "缺少字体分片清单 frontend/fonts/font-chunks.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    shell_chunk = next(c for c in manifest["chunks"] if c["id"] == "shell")
    shell_file = REPO_ROOT / "frontend" / "fonts" / shell_chunk["file"]
    assert shell_file.is_file()
    assert shell_file.stat().st_size <= 60 * 1024, f"首页核心字体分片过大: {shell_file.stat().st_size} B"
    for c in manifest["chunks"]:
        p = REPO_ROOT / "frontend" / "fonts" / c["file"]
        assert p.is_file() and p.stat().st_size > 100, f"缺失分片文件: {c['file']}"

    sw_text = (REPO_ROOT / "frontend" / "sw.js").read_text("utf-8")
    m = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\];", sw_text, re.S)
    assert m, "sw.js 缺少 SHELL 定义"
    shell_block = m.group(1)
    for forbidden in (
        "/js/speak-voice-router.js",
        "/js/game-finish-bridge.js",
        "/icons/icon-512.png",
        "/icons/icon-192.png",
        "/templates/",
        "/courses/",
        "/media/",
        "ZCOOLKuaiLe-Regular.ttf",
    ):
        assert forbidden not in shell_block, f"sw.js SHELL 严禁预载非首屏/课件资源: {forbidden}"


def test_all_templates_match_sources_and_forbid_full_ttf():
    """回归守卫（#737 返修）：全站全部 templates/*.html 必须与 templates_src/ 一致，且严禁任何模板引用 1.5MB 全量 TTF。"""
    from tools.build_templates import build_all

    built = build_all()
    templates_dir = REPO_ROOT / "templates"
    stale = [
        name
        for name, expected in built.items()
        if not (templates_dir / f"{name}.html").is_file()
        or (templates_dir / f"{name}.html").read_text("utf-8") != expected
    ]
    assert stale == [], f"templates/ 与 templates_src/ 不一致，请运行 python tools/build_templates.py: {stale}"

    offenders: list[str] = []
    for p in sorted(templates_dir.glob("*.html")):
        if "ZCOOLKuaiLe-Regular.ttf" in p.read_text("utf-8"):
            offenders.append(f"templates/{p.name}")
    for p in sorted((REPO_ROOT / "templates_src").glob("*")):
        if p.is_file() and "ZCOOLKuaiLe-Regular.ttf" in p.read_text("utf-8"):
            offenders.append(f"templates_src/{p.name}")
    assert offenders == [], f"以下模板仍引用 1.5MB 全量 ZCOOLKuaiLe-Regular.ttf: {offenders}"
