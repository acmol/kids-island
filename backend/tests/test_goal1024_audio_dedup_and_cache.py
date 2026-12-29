"""目标 #1024 后端/构建/懒加载防回流/长缓存与反向变异回归单测：
1. 静态防回流硬守卫：所有非打包懒加载模块（frontend/js/*.js 中不在 bundled_modules 的文件）严禁静态
   import 任意已打包进 /dist/app.<hash>.js 的模块（彻底阻断 sdk-context.js -> audio.js 与
   secondary-panels.js -> companion.js 重复下载与双实例化）；
2. 托管站高频按需模块（js/sdk-context.js、js/platform-tts.js）产出独立内容哈希长缓存产物
   /dist/sdk-context.<hash>.js 与 /dist/platform-tts.<hash>.js：
   - 返回 gzip + Cache-Control: public, max-age=31536000, immutable + ETag 304；
   - 不打入 /dist/app.<hash>.js，不放入 sw.js SHELL 预缓存数组；
   - app.<hash>.js 中的动态 import() 指向对应哈希 /dist/* URL；
3. registerServiceWorker() 具备 document.readyState === "complete" 防漏注册保护；
4. 反向变异击杀验证（注入回流 import / 产物漂移 / 过期旧哈希残留均被准确拦截）与安全边界验证。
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


_STATIC_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:[^;]+?\s+from\s+)?["'](\.[^"']+)["']""",
    re.M,
)
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)


def _strip_comments(src: str) -> str:
    return _LINE_COMMENT_RE.sub(r"\1", _BLOCK_COMMENT_RE.sub("", src))


def _scan_lazy_backflow(fe_root: Path, bundled_modules: set[str]) -> list[str]:
    """独立扫描器：检查任意非打包 frontend/js/*.js 是否静态回流导入已打包模块。"""
    hits: list[str] = []
    for fp in sorted((fe_root / "js").glob("*.js")):
        rel = f"js/{fp.name}"
        if rel in bundled_modules:
            continue
        cleaned = _strip_comments(fp.read_text("utf-8"))
        for m in _STATIC_IMPORT_RE.finditer(cleaned):
            spec = m.group(1)
            target = (fp.parent / spec).resolve()
            try:
                target_rel = target.relative_to(fe_root.resolve()).as_posix()
            except ValueError:
                continue
            if target_rel in bundled_modules:
                hits.append(f"{rel} -> {target_rel}")
    return hits


def test_no_non_bundled_module_statically_imports_bundled_modules():
    """全仓非打包懒加载模块对已打包入口模块的静态回流导入必须严格为 0。"""
    manifest = json.loads((REPO_ROOT / "frontend" / "dist" / "manifest.json").read_text("utf-8"))
    bundled = set(manifest["bundled_modules"])
    hits = _scan_lazy_backflow(REPO_ROOT / "frontend", bundled)
    assert hits == [], f"检测到非打包懒加载模块静态回流导入已打包模块（会导致重复下载与双实例化）: {hits}"

    # 构建工具自身也必须提供并执行同口径静态防回流函数
    assert hasattr(build_frontend, "find_lazy_backflow_to_bundled"), "tools/build_frontend.py 缺少 find_lazy_backflow_to_bundled 守卫"
    assert build_frontend.find_lazy_backflow_to_bundled(REPO_ROOT / "frontend", bundled) == []


def test_hashed_lazy_chunks_manifest_headers_and_no_sw_precache(client):
    """托管站高频按需模块产出独立哈希 /dist/* 长缓存，不打入 app bundle，也不进 sw.js SHELL 预缓存。"""
    errs = build_frontend.check_frontend_artifacts(REPO_ROOT)
    assert errs == [], f"frontend/dist/ 漂移: {errs}"

    manifest = json.loads((REPO_ROOT / "frontend" / "dist" / "manifest.json").read_text("utf-8"))
    lazy_chunks = manifest.get("lazy_chunks")
    assert isinstance(lazy_chunks, dict), "manifest.json 缺少 lazy_chunks 字段"
    assert set(lazy_chunks.keys()) >= {"js/sdk-context.js", "js/platform-tts.js"}, lazy_chunks

    bundled_set = set(manifest["bundled_modules"])
    assert "js/sdk-context.js" not in bundled_set
    assert "js/platform-tts.js" not in bundled_set

    app_bundle_src = (REPO_ROOT / "frontend" / manifest["app_js"].lstrip("/")).read_text("utf-8")
    sw_src = (REPO_ROOT / "frontend" / "sw.js").read_text("utf-8")
    shell_m = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\];", sw_src, re.S)
    assert shell_m, "sw.js 缺少 SHELL 列表"
    shell_block = shell_m.group(1)

    for src_rel, dist_url in lazy_chunks.items():
        assert re.match(r"^/dist/[a-zA-Z0-9_-]+\.[0-9a-f]{10}\.js$", dist_url), dist_url
        assert f'import("{dist_url}")' in app_bundle_src, f"app bundle 未重写动态 import 指向 {dist_url}"
        assert dist_url not in shell_block, f"按需懒加载模块严禁写入 sw.js SHELL 预缓存: {dist_url}"

        # 后端 HTTP 长缓存 + gzip + ETag 304 校验
        r = client.get(dist_url, headers={"Accept-Encoding": "gzip"})
        assert r.status_code == 200, dist_url
        assert r.headers.get("content-encoding") == "gzip", f"{dist_url} 缺少 gzip"
        cc = r.headers.get("cache-control") or ""
        assert "public" in cc and "max-age=31536000" in cc and "immutable" in cc, f"{dist_url} 缺少长缓存头: {cc}"
        etag = r.headers.get("etag")
        assert etag
        r304 = client.get(dist_url, headers={"If-None-Match": etag})
        assert r304.status_code == 304

        # 产物字节与源文件一致且零静态导入已打包模块
        src_bytes = (REPO_ROOT / "frontend" / src_rel).read_bytes()
        dist_bytes = (REPO_ROOT / "frontend" / dist_url.lstrip("/")).read_bytes()
        assert dist_bytes == src_bytes

    # 校验 app.js 中 registerServiceWorker 具备 readyState === "complete" 防漏注册保护
    app_src = (REPO_ROOT / "frontend" / "app.js").read_text("utf-8")
    sw_fn = re.search(r"function\s+registerServiceWorker\s*\(\s*\)\s*\{(.*?)\n\}", app_src, re.S)
    assert sw_fn, "app.js 缺少 registerServiceWorker()"
    assert 'document.readyState === "complete"' in sw_fn.group(1), "registerServiceWorker 缺少 readyState === complete 即时注册分支"


def test_goal1024_mutation_negative_checks(tmp_path: Path):
    """反向变异验证：注入回流静态 import、篡改哈希按需产物、残留陈旧按需哈希均被准确击杀。"""
    shutil.copytree(REPO_ROOT / "frontend", tmp_path / "frontend")
    assert build_frontend.check_frontend_artifacts(tmp_path) == []

    # 变异 1：往 sdk-context.js 注入静态 import ./audio.js -> 构建与校验必判红
    sc_p = tmp_path / "frontend" / "js" / "sdk-context.js"
    orig_sc = sc_p.read_text("utf-8")
    sc_p.write_text('import { stripSayPrefix } from "./audio.js";\n' + orig_sc, "utf-8")
    with pytest.raises(ValueError, match="回流导入已打包模块"):
        build_frontend.build_frontend_artifacts(tmp_path)
    sc_p.write_text(orig_sc, "utf-8")

    # 变异 2：往 secondary-panels.js 注入静态 import ./companion.js -> 构建必判红
    sp_p = tmp_path / "frontend" / "js" / "secondary-panels.js"
    orig_sp = sp_p.read_text("utf-8")
    sp_p.write_text('import { BoboView } from "./companion.js";\n' + orig_sp, "utf-8")
    with pytest.raises(ValueError, match="回流导入已打包模块"):
        build_frontend.build_frontend_artifacts(tmp_path)
    sp_p.write_text(orig_sp, "utf-8")

    # 变异 3：修改 sdk-context.js 源码但忘记重新 build -> check_frontend_artifacts 必判红
    sc_p.write_text(orig_sc + "\n// unbuilt lazy chunk mutation\n", "utf-8")
    errs_m3 = build_frontend.check_frontend_artifacts(tmp_path)
    assert errs_m3, "修改 sdk-context.js 未重建未被拦截"
    sc_p.write_text(orig_sc, "utf-8")

    # 变异 4：frontend/dist/ 残留旧版 sdk-context 哈希文件 -> check_frontend_artifacts 必判红
    stale_p = tmp_path / "frontend" / "dist" / "sdk-context.0000000000.js"
    stale_p.write_text("// stale\n", "utf-8")
    errs_m4 = build_frontend.check_frontend_artifacts(tmp_path)
    assert any("过期陈旧文件" in e for e in errs_m4), errs_m4
    stale_p.unlink()


def test_goal1024_security_boundaries(client):
    """安全验证：路径穿越 404、未知哈希 404、sdk-context 保留凭据脱敏规则。"""
    assert client.get("/dist/..%2F..%2Fbackend%2Fapp%2Fconfig.py").status_code == 404
    assert client.get("/dist/sdk-context.deadbeef00.js").status_code == 404
    sc_src = (REPO_ROOT / "frontend" / "js" / "sdk-context.js").read_text("utf-8")
    assert "SENSITIVE_RE" in sc_src and "[已脱敏]" in sc_src
    assert "[say]" in sc_src or "say" in sc_src
