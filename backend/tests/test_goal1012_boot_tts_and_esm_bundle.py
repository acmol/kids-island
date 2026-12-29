"""目标 #1012 后端/构建/缓存/安全与反向变异回归单测：
1. 前端首屏 12 模块 ESM 构建产物（frontend/dist/app.<hash>.js、styles.<hash>.css、manifest.json）与源码 100% 一致；
2. /dist/<name>.<hash>.(js|css) 返回 Cache-Control: public, max-age=31536000, immutable + ETag 304 + gzip；
   入口 index.html / sw.js / manifest.webmanifest 保持 no-cache；非哈希 /dist/manifest.json 严禁误标 immutable；
3. 安全边界：路径穿越返回 404、懒加载模块 0 回流首屏 bundle、sw.js 严禁预缓存按需模块；
4. 首屏自动 POST /api/tts 延迟门控与单飞行去重缓存契约 + 4 项反向变异击杀验证。
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import build_frontend  # noqa: E402


def verify_goal1012_tts_contracts(*, audio_js_src: str, platform_tts_src: str, app_js_src: str) -> list[str]:
    """校验 #1012 首屏 POST /api/tts 延迟门控、单飞行并发与同文本缓存静态契约。"""
    errs: list[str] = []
    if 'document.readyState !== "complete"' not in audio_js_src:
        errs.append("frontend/js/audio.js 缺少首屏 document.readyState !== 'complete' 延迟门控")
    if "_schedulePlatformTtsAfterLoad" not in audio_js_src:
        errs.append("frontend/js/audio.js 缺少 _schedulePlatformTtsAfterLoad 首屏后置调度")
    if "platformTtsDeferredForLoad" not in audio_js_src:
        errs.append("frontend/js/audio.js 缺少 platformTtsDeferredForLoad 诊断计数")
    if "platformTtsMaxInFlight" not in audio_js_src:
        errs.append("frontend/js/audio.js 缺少 platformTtsMaxInFlight 并发诊断指标")
    if "inPlatformTts" not in app_js_src or "platform-tts-deferred" not in app_js_src:
        errs.append("frontend/app.js announceSiteStartingOnce 缺少 platform-tts 请求/延迟态豁免，会导致 140ms 误复位重发")
    if "let _inFlight = null" not in platform_tts_src or "_fetchSingleFlightBlob" not in platform_tts_src:
        errs.append("frontend/js/platform-tts.js 缺少单飞行（max in-flight <= 1）并发门控")
    if "_blobCache" not in platform_tts_src or "platformTtsCacheHits" not in platform_tts_src:
        errs.append("frontend/js/platform-tts.js 缺少客户端同文本 Blob LRU 去重缓存")
    return errs


def test_frontend_dist_matches_sources_and_has_zero_lazy_leak():
    """构建产物、manifest、index.html 与 sw.js 必须与源码 100% 一致，且 15 个按需模块 0 回流首屏。"""
    errs = build_frontend.check_frontend_artifacts(REPO_ROOT)
    assert errs == [], f"frontend/dist/ 漂移: {errs}"

    manifest = json.loads((REPO_ROOT / "frontend" / "dist" / "manifest.json").read_text("utf-8"))
    assert manifest["module_count"] == 12
    assert manifest["bundled_modules"][-1] == "app.js"
    assert re.match(r"^/dist/app\.[0-9a-f]{10}\.js$", manifest["app_js"])
    assert re.match(r"^/dist/styles\.[0-9a-f]{10}\.css$", manifest["styles_css"])

    bundled = set(manifest["bundled_modules"])
    leaked = bundled & set(build_frontend.FORBIDDEN_LAZY_MODULES)
    assert not leaked, f"按需懒加载模块回流至首屏打包产物: {sorted(leaked)}"

    index_html = (REPO_ROOT / "frontend" / "index.html").read_text("utf-8")
    assert f'href="{manifest["styles_css"]}"' in index_html
    assert f'src="{manifest["app_js"]}"' in index_html

    sw_js = (REPO_ROOT / "frontend" / "sw.js").read_text("utf-8")
    assert manifest["app_js"] in sw_js
    assert manifest["styles_css"] in sw_js
    assert "HASHED_DIST_RE" in sw_js


def test_hashed_dist_immutable_cache_etag_gzip_and_security_boundaries(client):
    """哈希打包产物返回 immutable 长缓存 + gzip + ETag 304；入口保持 no-cache；安全边界严守。"""
    manifest = json.loads((REPO_ROOT / "frontend" / "dist" / "manifest.json").read_text("utf-8"))
    for asset_path in (manifest["app_js"], manifest["styles_css"]):
        r = client.get(asset_path, headers={"Accept-Encoding": "gzip"})
        assert r.status_code == 200, asset_path
        assert r.headers.get("content-encoding") == "gzip", f"{asset_path} 缺失 gzip"
        cc = r.headers.get("cache-control") or ""
        assert "public" in cc and "max-age=31536000" in cc and "immutable" in cc, f"{asset_path} 缺少 immutable 长缓存: {cc}"
        etag = r.headers.get("etag")
        assert etag, f"{asset_path} 缺少 ETag"
        r304 = client.get(asset_path, headers={"If-None-Match": etag})
        assert r304.status_code == 304

    # 入口与 SW 严格保持 no-cache，确保发版切换新哈希即时生效
    for nocache_path in ("/", "/index.html", "/sw.js", "/manifest.webmanifest"):
        r = client.get(nocache_path)
        assert r.status_code == 200
        assert r.headers.get("cache-control") == "no-cache", f"{nocache_path} cache-control 异常: {r.headers.get('cache-control')}"

    # 安全边界：非哈希 /dist/manifest.json 严禁被误赋予 immutable；路径穿越返回 404
    m_resp = client.get("/dist/manifest.json")
    assert m_resp.status_code == 200
    assert "immutable" not in (m_resp.headers.get("cache-control") or "")
    assert client.get("/dist/..%2F..%2Fbackend%2Fapp%2Fmain.py").status_code == 404
    assert client.get("/dist/app.deadbeef00.js").status_code == 404


def test_goal1012_tts_static_contracts_pass_on_repo():
    errs = verify_goal1012_tts_contracts(
        audio_js_src=(REPO_ROOT / "frontend/js/audio.js").read_text("utf-8"),
        platform_tts_src=(REPO_ROOT / "frontend/js/platform-tts.js").read_text("utf-8"),
        app_js_src=(REPO_ROOT / "frontend/app.js").read_text("utf-8"),
    )
    assert errs == [], f"#1012 TTS 契约违背: {errs}"


def test_goal1012_mutation_negative_checks(tmp_path: Path):
    """反向变异验证：4 类破坏均能被构建校验 / 懒加载守卫 / TTS 契约守卫准确击杀。"""
    shutil.copytree(REPO_ROOT / "frontend", tmp_path / "frontend")
    assert build_frontend.check_frontend_artifacts(tmp_path) == []

    # 变异 1：改源码 app.js 但忘记重新打包 -> check 必定判红
    app_p = tmp_path / "frontend" / "app.js"
    orig_app = app_p.read_text("utf-8")
    app_p.write_text(orig_app + "\n// unbundled mutation\n", "utf-8")
    errs_m1 = build_frontend.check_frontend_artifacts(tmp_path)
    assert errs_m1, "修改源码未打包未被 check_frontend_artifacts 拦截"
    app_p.write_text(orig_app, "utf-8")

    # 变异 2：向 app.js 顶层静默引入懒加载模块 platform-tts.js -> 打包器必定拒绝
    app_p.write_text('import { clearPlatformTtsCache } from "./js/platform-tts.js";\n' + orig_app, "utf-8")
    with pytest.raises(ValueError, match="严禁将按需懒加载模块"):
        build_frontend.build_frontend_artifacts(tmp_path)
    app_p.write_text(orig_app, "utf-8")

    # 变异 3：frontend/dist/ 残留陈旧旧哈希文件 -> check 必定判红
    stale_p = tmp_path / "frontend" / "dist" / "app.0000000000.js"
    stale_p.write_text("// stale\n", "utf-8")
    errs_m3 = build_frontend.check_frontend_artifacts(tmp_path)
    assert any("过期陈旧文件" in e for e in errs_m3), f"残留旧哈希未被拦截: {errs_m3}"
    stale_p.unlink()

    # 变异 4：破坏首屏 load 门控或单飞行门控 -> TTS 契约守卫必定判红
    audio_src = (REPO_ROOT / "frontend/js/audio.js").read_text("utf-8")
    plat_src = (REPO_ROOT / "frontend/js/platform-tts.js").read_text("utf-8")
    app_src = (REPO_ROOT / "frontend/app.js").read_text("utf-8")
    errs_m4a = verify_goal1012_tts_contracts(
        audio_js_src=audio_src.replace('document.readyState !== "complete"', "false"),
        platform_tts_src=plat_src,
        app_js_src=app_src,
    )
    assert any("readyState" in e for e in errs_m4a), errs_m4a

    errs_m4b = verify_goal1012_tts_contracts(
        audio_js_src=audio_src,
        platform_tts_src=plat_src.replace("let _inFlight = null", "let _disabled = null"),
        app_js_src=app_src,
    )
    assert any("单飞行" in e for e in errs_m4b), errs_m4b
