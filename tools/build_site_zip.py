#!/usr/bin/env python3
"""生成用于同路 publish_site 的动态站点包（zip，只含 site.json，不含静态 index.html）。

支持两种模式：
- compat（默认）：兼容当前尚未部署 #699 的同路线上平台（保留 backend 配置与无需人工逐条审批的安全 api[]，
  后端通过 KIDS_AI_PROVIDER=tonglu + KIDS_AI_FALLBACK=director 运行完整状态注入桥与降级导演闭环）。
- full：包含仓库 site.json 全部 #699 权限声明（mic/voice:call/site_agent:task/site_agent:control）与全部 api[]，
  待平台 #699 部署上线后零改造切换。
"""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_manifest(
    *,
    image: str,
    mode: str = "compat",
    ai_provider: str = "tonglu",
    ai_fallback: str = "director",
    tonglu_api_base: str = "",
    tonglu_site_id: str = "",
    allow_local_owner: str = "0",
    title: str | None = None,
) -> dict:
    base = json.loads((ROOT / "site.json").read_text("utf-8"))
    env = {
        "KIDS_DB": "/data/kids.db",
        "KIDS_TZ": "Asia/Shanghai",
        "KIDS_AI_PROVIDER": ai_provider,
        "KIDS_AI_FALLBACK": ai_fallback,
        "KIDS_ALLOW_LOCAL_OWNER": allow_local_owner,
    }
    if tonglu_api_base:
        env["KIDS_TONGLU_API_BASE"] = tonglu_api_base
    if tonglu_site_id:
        env["KIDS_TONGLU_SITE_ID"] = tonglu_site_id

    backend = {
        "image": image,
        "port": 8000,
        "health": "/healthz",
        "env": env,
        "secrets": [],
    }
    if mode == "full":
        return {
            **base,
            "title": title or base.get("title", "小小AI启蒙岛"),
            "spa": False,
            "backend": backend,
        }
    # compat：只保留当前线上平台接受的字段与免审批、无路径参数的安全接口，避免 400/409 阻塞线上发布
    safe_apis = [
        {
            "name": a["name"],
            "method": a["method"],
            "path": a["path"],
            "desc": a.get("desc") or a.get("description") or a["name"],
            "needs_approval": False,
        }
        for a in base.get("api", [])
        if not a.get("needs_approval") and "{" not in a.get("path", "")
    ]
    return {
        "title": title or base.get("title", "小小AI启蒙岛"),
        "spa": False,
        "api": safe_apis,
        "backend": backend,
    }


def write_zip(manifest: dict, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("site.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return out_path


def main() -> None:
    p = argparse.ArgumentParser(description="Build kids-island site.zip for tonglu publish_site")
    p.add_argument("--image", required=True, help="GHCR image with commit sha tag")
    p.add_argument("--out", required=True, help="Output zip file path")
    p.add_argument("--mode", choices=("compat", "full"), default="compat")
    p.add_argument("--ai-provider", default="tonglu")
    p.add_argument("--ai-fallback", default="director")
    p.add_argument("--tonglu-api-base", default="")
    p.add_argument("--tonglu-site-id", default="")
    p.add_argument("--title", default=None)
    args = p.parse_args()
    manifest = build_manifest(
        image=args.image,
        mode=args.mode,
        ai_provider=args.ai_provider,
        ai_fallback=args.ai_fallback,
        tonglu_api_base=args.tonglu_api_base,
        tonglu_site_id=args.tonglu_site_id,
        title=args.title,
    )
    out = write_zip(manifest, Path(args.out))
    print(f"built {out} ({out.stat().st_size} bytes, mode={args.mode}, apis={len(manifest.get('api', []))})")


if __name__ == "__main__":
    main()
