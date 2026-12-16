#!/usr/bin/env python3
"""把 templates_src/*.src.html 与共享 kit.css / kit.js 内联成独立自包含的 templates/<id>.html。

用法：python tools/build_templates.py          # 生成
      python tools/build_templates.py --check  # 仅检查 templates/ 是否与源一致（CI 用）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "templates_src"
OUT = ROOT / "templates"
CSS_MARK = "<!--@kit-css-->"
JS_MARK = "<!--@kit-js-->"


def build_all() -> dict[str, str]:
    css = (SRC / "kit.css").read_text("utf-8").strip()
    js = (SRC / "kit.js").read_text("utf-8").strip()
    out: dict[str, str] = {}
    for p in sorted(SRC.glob("*.src.html")):
        text = p.read_text("utf-8")
        if CSS_MARK not in text or JS_MARK not in text:
            raise SystemExit(f"{p.name} 缺少 {CSS_MARK} 或 {JS_MARK}")
        text = text.replace(CSS_MARK, f"<style>\n{css}\n</style>").replace(JS_MARK, f"<script>\n{js}\n</script>")
        out[p.name.removesuffix(".src.html")] = text
    return out


def main() -> int:
    built = build_all()
    if "--check" in sys.argv:
        stale = [k for k, v in built.items() if not (OUT / f"{k}.html").is_file() or (OUT / f"{k}.html").read_text("utf-8") != v]
        if stale:
            print("templates/ 与 templates_src/ 不一致，请运行 python tools/build_templates.py：", ", ".join(stale))
            return 1
        print("templates/ 与源一致：", ", ".join(built))
        return 0
    for k, v in built.items():
        (OUT / f"{k}.html").write_text(v, "utf-8")
        print(f"built templates/{k}.html ({len(v.encode()) // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
