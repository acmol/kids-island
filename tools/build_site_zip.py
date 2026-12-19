#!/usr/bin/env python3
"""生成用于同路 publish_site 的动态站点包（zip，只含 site.json，不含静态 index.html）。

支持两种模式：
- full：完整声明 #699 平台能力（permissions: microphone/voice:call/site_agent:task/site_agent:control，
  platform_scopes: [{scope, purpose}]，agent.voice_default_on 与全部无路径参数 api[]）。
  可配合 --safe-api-only 先激活权限声明（不绕过任何管理员权限审批，四项高敏权限仍默认 403/microphone=()），
  让站长/管理员在同一页一次性审批全部权限。
- compat：兼容不含 #699 的旧平台环境（仅保留 backend 与免审批 api[]）。
"""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _clean_apis(raw_apis: list[dict], *, safe_only: bool = False) -> list[dict]:
    out = []
    for a in raw_apis:
        path = str(a.get("path") or "")
        if not path.startswith("/") or "{" in path or "}" in path:
            continue
        needs = bool(a.get("needs_approval", False))
        if safe_only and needs:
            continue
        out.append(
            {
                "name": a["name"],
                "method": a["method"],
                "path": path,
                "desc": a.get("desc") or a.get("description") or a["name"],
                "needs_approval": needs,
            }
        )
    return out


def build_manifest(
    *,
    image: str,
    mode: str = "compat",
    safe_api_only: bool = False,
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
            "api": _clean_apis(base.get("api", []), safe_only=safe_api_only),
            "backend": backend,
        }
    return {
        "title": title or base.get("title", "小小AI启蒙岛"),
        "spa": False,
        "api": _clean_apis(base.get("api", []), safe_only=True),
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
    p.add_argument("--safe-api-only", action="store_true", help="In full mode, keep only needs_approval=false api[]")
    p.add_argument("--ai-provider", default="tonglu")
    p.add_argument("--ai-fallback", default="director")
    p.add_argument("--tonglu-api-base", default="")
    p.add_argument("--tonglu-site-id", default="")
    p.add_argument("--title", default=None)
    args = p.parse_args()
    manifest = build_manifest(
        image=args.image,
        mode=args.mode,
        safe_api_only=args.safe_api_only,
        ai_provider=args.ai_provider,
        ai_fallback=args.ai_fallback,
        tonglu_api_base=args.tonglu_api_base,
        tonglu_site_id=args.tonglu_site_id,
        title=args.title,
    )
    out = write_zip(manifest, Path(args.out))
    print(
        f"built {out} ({out.stat().st_size} bytes, mode={args.mode}, "
        f"safe_api_only={args.safe_api_only}, perms={len(manifest.get('permissions', []))}, "
        f"scopes={len(manifest.get('platform_scopes', []))}, apis={len(manifest.get('api', []))})"
    )


if __name__ == "__main__":
    main()
