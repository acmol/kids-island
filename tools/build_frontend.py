#!/usr/bin/env python3
"""目标 #1012 前端首屏入口 ESM 打包与内容哈希长缓存构建工具（零 Node 依赖，纯 Python 实现）。

功能：
  1. 从 frontend/app.js 出发，递归解析顶层静态 import 闭包（12 个首屏必载 JS 模块），按拓扑序
     作用域隔离打包为单文件 frontend/dist/app.<sha256前10位>.js，并将模块内相对动态 import()
     重写为根绝对路径 "/js/..."，确保 15 个按需懒加载模块继续按需加载、0 回流首屏；
  2. 为 frontend/styles.css 生成内容哈希产物 frontend/dist/styles.<sha256前10位>.css；
  3. 生成 frontend/dist/manifest.json，并同步更新 frontend/index.html 与 frontend/sw.js；
  4. 支持 --check 模式（CI / 后端单测门禁）：严格校验产物、manifest、index.html、sw.js 与源码 100% 一致。

用法：
  python tools/build_frontend.py          # 构建产物并同步 index.html / sw.js
  python tools/build_frontend.py --check  # 仅校验产物与源码是否一致（不一致返回非 0）
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import posixpath
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = REPO_ROOT / "frontend"
DIST_DIR = FRONTEND_DIR / "dist"

# 严禁回流进首屏打包闭包的按需懒加载模块清单（与 V21 守卫对齐）
FORBIDDEN_LAZY_MODULES = frozenset(
    {
        "js/speak-voice-router.js",
        "js/game-finish-bridge.js",
        "js/sdk-context.js",
        "js/platform-tts.js",
        "js/parent-report.js",
        "js/lesson-result.js",
        "js/voice-stage-bridge.js",
        "js/action-sync.js",
        "js/eyecare-rest.js",
        "js/stage-eval-action.js",
        "js/overlay-styles.js",
        "js/secondary-panels.js",
        "js/lesson-drawer.js",
        "js/daily-quest-overlay.js",
        "js/sdk-actions.js",
        "js/rewards.js",
        "js/stage-media.js",
        "js/voice-trigger-ui.js",
    }
)

# 托管站高频按需模块：保持按需懒加载（严禁打入 app.<hash>.js 或 sw.js SHELL 预缓存），
# 同时产出独立内容哈希不可变长缓存副本 /dist/<name>.<hash>.js，并重写打包产物内的动态 import 指向该哈希 URL（目标 #1024）
HASHED_LAZY_MODULES: tuple[str, ...] = (
    "js/sdk-context.js",
    "js/platform-tts.js",
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*", re.M)
_ANY_STATIC_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:[^;]+?\s+from\s+)?["'](\.[^"']+)["']""",
    re.M,
)

_STATIC_IMPORT_RE = re.compile(
    r"""^[ \t]*import[ \t]+\{([^}]*)\}[ \t]+from[ \t]+["'](\.[^"']+)["'][ \t]*;?[ \t]*$""",
    re.M,
)
_BARE_OR_UNSUPPORTED_IMPORT_RE = re.compile(
    r"""^[ \t]*import[ \t]+(?![(\{])[^\n]*from[ \t]+["'][^"']+["']""",
    re.M,
)
_EXPORT_DECL_RE = re.compile(
    r"""^(?P<indent>[ \t]*)export[ \t]+(?P<decl>(?:async[ \t]+)?function|class|const|let|var)[ \t]+(?P<name>[A-Za-z_$][A-Za-z0-9_$]*)\b""",
    re.M,
)
_EXPORT_LIST_RE = re.compile(
    r"""^[ \t]*export[ \t]+\{([^}]*)\}[ \t]*;?[ \t]*$""",
    re.M,
)
_UNSUPPORTED_EXPORT_RE = re.compile(
    r"""^[ \t]*export[ \t]+(?:default|\*)\b""",
    re.M,
)
_DYNAMIC_IMPORT_RE = re.compile(
    r"""(?<![A-Za-z0-9_$.])import\s*\(\s*(["'])(\.[^"']+)\1\s*\)"""
)

_INDEX_CSS_RE = re.compile(
    r"""(<link\s+rel="stylesheet"\s+href=")(?:/styles\.css|/dist/styles\.[0-9a-f]{8,16}\.css)(")"""
)
_INDEX_JS_RE = re.compile(
    r"""(<script\s+type="module"\s+src=")(?:/app\.js|/dist/app\.[0-9a-f]{8,16}\.js)("></script>)"""
)
_SW_HASHED_BLOCK_RE = re.compile(
    r"""([ \t]*// @hashed-shell-start\n).*?([ \t]*// @hashed-shell-end)""",
    re.S,
)
_SW_TPL_CACHE_BLOCK_RE = re.compile(
    r"""([ \t]*// @tpl-cache-start\n).*?([ \t]*// @tpl-cache-end)""",
    re.S,
)


def _compute_templates_hash(root: Path, length: int = 10) -> str:
    tpl_dir = root / "templates"
    if not tpl_dir.is_dir():
        # 部分隔离单测仅拷贝 frontend/ 目录校验打包一致性；回退读取已有 manifest 中的 templates_hash
        m_path = root / "frontend" / "dist" / "manifest.json"
        if m_path.is_file():
            try:
                existing = json.loads(m_path.read_text("utf-8")).get("templates_hash")
                if isinstance(existing, str) and existing:
                    return existing
            except Exception:
                pass
    h = hashlib.sha256()
    if tpl_dir.is_dir():
        for fp in sorted(tpl_dir.glob("*.html")):
            h.update(fp.name.encode("utf-8"))
            h.update(b"\0")
            h.update(fp.read_bytes())
            h.update(b"\0")
    return h.hexdigest()[:length]


def _sha256_short(data: bytes, length: int = 10) -> str:
    return hashlib.sha256(data).hexdigest()[:length]


def _resolve_rel(current_rel: str, spec: str) -> str:
    base_dir = posixpath.dirname(current_rel)
    joined = posixpath.normpath(posixpath.join(base_dir, spec)) if base_dir else posixpath.normpath(spec)
    if joined.startswith("..") or joined.startswith("/"):
        raise ValueError(f"模块 {current_rel} 的相对路径越界: {spec!r} -> {joined!r}")
    return joined


def _parse_import_bindings(raw_bindings: str) -> str:
    parts: list[str] = []
    for item in raw_bindings.split(","):
        s = " ".join(item.split()).strip()
        if not s:
            continue
        m = re.match(r"^([A-Za-z_$][A-Za-z0-9_$]*)\s+as\s+([A-Za-z_$][A-Za-z0-9_$]*)$", s)
        if m:
            parts.append(f"{m.group(1)}: {m.group(2)}")
        else:
            parts.append(s)
    return ", ".join(parts)


def _strip_js_comments(src: str) -> str:
    return _LINE_COMMENT_RE.sub(r"\1", _BLOCK_COMMENT_RE.sub("", src))


def find_lazy_backflow_to_bundled(fe_root: Path, bundled_modules: set[str] | list[str]) -> list[str]:
    """静态防回流守卫（目标 #1024）：检查所有非打包懒加载 JS 模块严禁静态 import 已打包入口模块。"""
    bundled = set(bundled_modules)
    js_dir = fe_root / "js"
    if not js_dir.is_dir():
        return []
    hits: list[str] = []
    for fp in sorted(js_dir.glob("*.js")):
        rel = f"js/{fp.name}"
        if rel in bundled:
            continue
        cleaned = _strip_js_comments(fp.read_text("utf-8"))
        for m in _ANY_STATIC_IMPORT_RE.finditer(cleaned):
            spec = m.group(1)
            try:
                target_rel = _resolve_rel(rel, spec)
            except ValueError:
                continue
            if target_rel in bundled:
                hits.append(f"{rel} -> {target_rel}")
    return hits


def _rewrite_dynamic_imports(src: str, current_rel: str, lazy_url_map: dict[str, str] | None = None) -> str:
    def _repl(m: re.Match[str]) -> str:
        quote = m.group(1)
        spec = m.group(2)
        resolved = _resolve_rel(current_rel, spec)
        target_url = (lazy_url_map or {}).get(resolved, f"/{resolved}")
        return f"import({quote}{target_url}{quote})"

    return _DYNAMIC_IMPORT_RE.sub(_repl, src)


def _collect_topo_modules(fe_root: Path, entry_rel: str = "app.js") -> list[str]:
    order: list[str] = []
    state: dict[str, int] = {}  # 1=visiting, 2=done

    def dfs(rel: str) -> None:
        st = state.get(rel, 0)
        if st == 2:
            return
        if st == 1:
            raise ValueError(f"检测到首屏 ESM 循环依赖: {rel}")
        fp = fe_root / rel
        if not fp.is_file():
            raise FileNotFoundError(f"找不到静态导入模块: {fp}")
        if rel in FORBIDDEN_LAZY_MODULES:
            raise ValueError(f"严禁将按需懒加载模块静默打入首屏闭包: {rel}")
        state[rel] = 1
        src = fp.read_text("utf-8")
        if _BARE_OR_UNSUPPORTED_IMPORT_RE.search(src):
            raise ValueError(f"模块 {rel} 存在不支持的默认/命名空间静态 import 语法")
        for m in _STATIC_IMPORT_RE.finditer(src):
            dep_rel = _resolve_rel(rel, m.group(2))
            dfs(dep_rel)
        state[rel] = 2
        order.append(rel)

    dfs(entry_rel)
    return order


def _transform_module(
    rel: str,
    src: str,
    mod_var_map: dict[str, str],
    is_entry: bool,
    lazy_url_map: dict[str, str] | None = None,
) -> str:
    if not is_entry and _UNSUPPORTED_EXPORT_RE.search(src):
        raise ValueError(f"模块 {rel} 包含不支持的 export default / export * 语法")

    def _replace_static_import(m: re.Match[str]) -> str:
        bindings = _parse_import_bindings(m.group(1))
        dep_rel = _resolve_rel(rel, m.group(2))
        dep_var = mod_var_map[dep_rel]
        return f"const {{ {bindings} }} = {dep_var};"

    transformed = _STATIC_IMPORT_RE.sub(_replace_static_import, src)
    transformed = _rewrite_dynamic_imports(transformed, rel, lazy_url_map=lazy_url_map)

    if is_entry:
        return f"// --- entry: {rel} ---\n{transformed.rstrip()}\n"

    exported_pairs: list[str] = []
    seen_exports: set[str] = set()

    def _replace_export_decl(m: re.Match[str]) -> str:
        name = m.group("name")
        if name not in seen_exports:
            seen_exports.add(name)
            exported_pairs.append(name)
        return f"{m.group('indent')}{m.group('decl')} {name}"

    transformed = _EXPORT_DECL_RE.sub(_replace_export_decl, transformed)

    def _replace_export_list(m: re.Match[str]) -> str:
        for item in m.group(1).split(","):
            s = " ".join(item.split()).strip()
            if not s:
                continue
            as_m = re.match(r"^([A-Za-z_$][A-Za-z0-9_$]*)\s+as\s+([A-Za-z_$][A-Za-z0-9_$]*)$", s)
            if as_m:
                local_name, exp_name = as_m.group(1), as_m.group(2)
                if exp_name not in seen_exports:
                    seen_exports.add(exp_name)
                    exported_pairs.append(f"{exp_name}: {local_name}")
            else:
                if s not in seen_exports:
                    seen_exports.add(s)
                    exported_pairs.append(s)
        return ""

    transformed = _EXPORT_LIST_RE.sub(_replace_export_list, transformed)
    var_name = mod_var_map[rel]
    ret_expr = ", ".join(exported_pairs)
    return (
        f"// --- module: {rel} ---\n"
        f"const {var_name} = (() => {{\n"
        f"{transformed.rstrip()}\n"
        f"return {{ {ret_expr} }};\n"
        f"}})();\n"
    )


def build_frontend_artifacts(root: Path = REPO_ROOT) -> dict[str, Any]:
    """在内存中构建全部前端哈希产物及更新后的 index.html / sw.js 内容。"""
    fe_root = root / "frontend"
    topo_modules = _collect_topo_modules(fe_root, "app.js")
    if topo_modules[-1] != "app.js":
        raise ValueError(f"拓扑末尾必须是 app.js，实际为 {topo_modules[-1]}")

    backflow = find_lazy_backflow_to_bundled(fe_root, topo_modules)
    if backflow:
        raise ValueError(
            f"检测到非打包懒加载模块静态回流导入已打包模块（会导致重复下载与双实例化）: {', '.join(backflow)}"
        )

    # 构建独立按需哈希长缓存模块（不打入 app bundle，也不写入 sw.js SHELL 预缓存）
    lazy_files: dict[str, bytes] = {}
    lazy_url_map: dict[str, str] = {}
    lazy_chunk_bytes: dict[str, dict[str, int]] = {}
    for lazy_rel in HASHED_LAZY_MODULES:
        fp = fe_root / lazy_rel
        if not fp.is_file():
            raise FileNotFoundError(f"找不到哈希按需模块源文件: {fp}")
        if lazy_rel in topo_modules:
            raise ValueError(f"哈希按需模块严禁进入首屏打包闭包: {lazy_rel}")
        raw_bytes = fp.read_bytes()
        stem = fp.stem
        h10 = _sha256_short(raw_bytes, 10)
        fname = f"{stem}.{h10}.js"
        lazy_files[fname] = raw_bytes
        lazy_url_map[lazy_rel] = f"/dist/{fname}"
        lazy_chunk_bytes[lazy_rel] = {
            "raw_bytes": len(raw_bytes),
            "gzip_bytes": len(gzip.compress(raw_bytes, compresslevel=6)),
        }

    mod_var_map = {rel: f"__kMod_{idx}" for idx, rel in enumerate(topo_modules[:-1])}
    chunks: list[str] = [
        "/* Auto-generated by tools/build_frontend.py — DO NOT EDIT DIRECTLY. */\n"
    ]
    for rel in topo_modules:
        src = (fe_root / rel).read_text("utf-8")
        chunks.append(
            _transform_module(
                rel,
                src,
                mod_var_map,
                is_entry=(rel == "app.js"),
                lazy_url_map=lazy_url_map,
            )
        )

    bundle_js_text = "\n".join(chunks)
    bundle_js_bytes = bundle_js_text.encode("utf-8")
    app_hash = _sha256_short(bundle_js_bytes, 10)
    app_filename = f"app.{app_hash}.js"

    styles_bytes = (fe_root / "styles.css").read_bytes()
    styles_hash = _sha256_short(styles_bytes, 10)
    styles_filename = f"styles.{styles_hash}.css"

    index_src = (fe_root / "index.html").read_text("utf-8")
    if not _INDEX_CSS_RE.search(index_src) or not _INDEX_JS_RE.search(index_src):
        raise ValueError("frontend/index.html 缺少可替换的 styles.css 或 app.js 入口标签")
    index_out = _INDEX_CSS_RE.sub(rf"\g<1>/dist/{styles_filename}\g<2>", index_src, count=1)
    index_out = _INDEX_JS_RE.sub(rf"\g<1>/dist/{app_filename}\g<2>", index_out, count=1)

    templates_hash = _compute_templates_hash(root, 10)
    sw_src = (fe_root / "sw.js").read_text("utf-8")
    if not _SW_HASHED_BLOCK_RE.search(sw_src):
        raise ValueError("frontend/sw.js 缺少 // @hashed-shell-start ... // @hashed-shell-end 标记")
    hashed_lines = (
        f'  "/dist/{styles_filename}",\n'
        f'  "/dist/{app_filename}",\n'
    )
    sw_out = _SW_HASHED_BLOCK_RE.sub(rf"\g<1>{hashed_lines}\g<2>", sw_src, count=1)
    if _SW_TPL_CACHE_BLOCK_RE.search(sw_out):
        tpl_line = f'const TEMPLATE_CACHE = "kids-island-tpl-{templates_hash}";\n'
        sw_out = _SW_TPL_CACHE_BLOCK_RE.sub(rf"\g<1>{tpl_line}\g<2>", sw_out, count=1)

    manifest = {
        "schema": 1,
        "app_js": f"/dist/{app_filename}",
        "styles_css": f"/dist/{styles_filename}",
        "app_hash": app_hash,
        "styles_hash": styles_hash,
        "templates_hash": templates_hash,
        "module_count": len(topo_modules),
        "bundled_modules": topo_modules,
        "lazy_chunks": lazy_url_map,
        "lazy_chunk_bytes": lazy_chunk_bytes,
        "app_raw_bytes": len(bundle_js_bytes),
        "app_gzip_bytes": len(gzip.compress(bundle_js_bytes, compresslevel=6)),
        "styles_raw_bytes": len(styles_bytes),
        "styles_gzip_bytes": len(gzip.compress(styles_bytes, compresslevel=6)),
    }
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"

    return {
        "app_filename": app_filename,
        "app_bytes": bundle_js_bytes,
        "styles_filename": styles_filename,
        "styles_bytes": styles_bytes,
        "lazy_files": lazy_files,
        "manifest": manifest,
        "manifest_text": manifest_text,
        "index_html": index_out,
        "sw_js": sw_out,
    }


def check_frontend_artifacts(root: Path = REPO_ROOT) -> list[str]:
    """校验磁盘上的 frontend/dist/*、index.html、sw.js 与源码完全一致，返回错误列表。"""
    fe_root = root / "frontend"
    dist_dir = fe_root / "dist"
    built = build_frontend_artifacts(root)
    errs: list[str] = []

    expected_files = {
        built["app_filename"]: built["app_bytes"],
        built["styles_filename"]: built["styles_bytes"],
        **built["lazy_files"],
        "manifest.json": built["manifest_text"].encode("utf-8"),
    }

    if not dist_dir.is_dir():
        errs.append("缺少目录 frontend/dist/，请运行 python tools/build_frontend.py")
    else:
        for name, expected_bytes in expected_files.items():
            fp = dist_dir / name
            if not fp.is_file():
                errs.append(f"缺少构建产物 frontend/dist/{name}")
            elif fp.read_bytes() != expected_bytes:
                errs.append(f"构建产物 frontend/dist/{name} 与源码不一致")
        actual_names = {p.name for p in dist_dir.iterdir() if p.is_file()}
        stale = sorted(actual_names - set(expected_files.keys()))
        if stale:
            errs.append(f"frontend/dist/ 存在过期陈旧文件: {', '.join(stale)}")

    if (fe_root / "index.html").read_text("utf-8") != built["index_html"]:
        errs.append("frontend/index.html 未指向最新哈希入口产物")
    if (fe_root / "sw.js").read_text("utf-8") != built["sw_js"]:
        errs.append("frontend/sw.js 未同步最新哈希壳资源清单")
    return errs


def write_frontend_artifacts(root: Path = REPO_ROOT) -> dict[str, Any]:
    fe_root = root / "frontend"
    dist_dir = fe_root / "dist"
    built = build_frontend_artifacts(root)
    dist_dir.mkdir(parents=True, exist_ok=True)

    keep = {built["app_filename"], built["styles_filename"], "manifest.json", *built["lazy_files"].keys()}
    for existing in list(dist_dir.iterdir()):
        if existing.is_file() and existing.name not in keep:
            existing.unlink()

    (dist_dir / built["app_filename"]).write_bytes(built["app_bytes"])
    (dist_dir / built["styles_filename"]).write_bytes(built["styles_bytes"])
    for fname, fbytes in built["lazy_files"].items():
        (dist_dir / fname).write_bytes(fbytes)
    (dist_dir / "manifest.json").write_text(built["manifest_text"], "utf-8")
    (fe_root / "index.html").write_text(built["index_html"], "utf-8")
    (fe_root / "sw.js").write_text(built["sw_js"], "utf-8")
    return built


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建或校验启蒙岛首屏入口哈希打包产物")
    parser.add_argument("--check", action="store_true", help="仅检查产物是否与源码一致")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出构建摘要")
    args = parser.parse_args(argv)

    if args.check:
        errs = check_frontend_artifacts(REPO_ROOT)
        if errs:
            print("frontend/dist/ 与源码不一致，请运行 python tools/build_frontend.py：", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
            return 1
        built = build_frontend_artifacts(REPO_ROOT)
        m = built["manifest"]
        if args.json:
            print(json.dumps({"ok": True, **m}, ensure_ascii=False, indent=2))
        else:
            print(
                f"frontend/dist/ 与源码一致: {m['app_js']} ({m['app_gzip_bytes']/1024:.2f} KB gz, {m['module_count']} modules), "
                f"{m['styles_css']} ({m['styles_gzip_bytes']/1024:.2f} KB gz)"
            )
        return 0

    built = write_frontend_artifacts(REPO_ROOT)
    m = built["manifest"]
    if args.json:
        print(json.dumps({"ok": True, **m}, ensure_ascii=False, indent=2))
    else:
        print(
            f"built {m['app_js']} ({m['app_raw_bytes']/1024:.1f} KB raw / {m['app_gzip_bytes']/1024:.2f} KB gz, "
            f"{m['module_count']} modules) & {m['styles_css']} ({m['styles_gzip_bytes']/1024:.2f} KB gz)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
