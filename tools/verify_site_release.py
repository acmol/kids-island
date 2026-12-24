#!/usr/bin/env python3
"""启蒙岛发布前后只读验收硬守卫（目标 #837）。

用途：
1. 发布前校验待上传 zip 包（`--zip`）：
   - zip 仅包含 `site.json`（绝不包含静态 `index.html` 覆盖动态后端）；
   - `site.json` 大小 >= 8000 B（防止静默退化为 5KB compat 残废包）；
   - 通过 `validate_release_manifest()` 全部字段检查（4 项权限、4 项 platform_scopes、agent/site_agent、KIDS_DB）。
2. 上线后校验线上响应头与权限接口（`--permissions-policy` + `--permissions-json`）：
   - `Permissions-Policy` 必须包含 `microphone=(self)` 且不含 `microphone=()`；
   - `site_permissions_view` 返回中 4 项权限（microphone / voice:call / site_agent:task / site_agent:control）
     必须全部存在且 `approved == true`。
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.build_site_zip import (
    MIN_FULL_MANIFEST_BYTES,
    REQUIRED_PERMISSIONS,
    validate_release_manifest,
)


def verify_zip_bundle(zip_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    p = Path(zip_path)
    if not p.exists():
        return {"ok": False, "errors": [f"zip 文件不存在: {p}"], "site_json_bytes": 0}

    with zipfile.ZipFile(p) as zf:
        names = zf.namelist()
        if names != ["site.json"]:
            errors.append(f"zip 必须且仅包含 site.json，实际={names}")
        if "site.json" not in names:
            return {"ok": False, "errors": errors, "site_json_bytes": 0}
        raw = zf.read("site.json")
        size_bytes = len(raw)
        if size_bytes < MIN_FULL_MANIFEST_BYTES:
            errors.append(
                f"site.json 体积过小 ({size_bytes} < {MIN_FULL_MANIFEST_BYTES} bytes)，疑似退化为剥离权限的 compat 包"
            )
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            return {"ok": False, "errors": errors + [f"site.json 解析失败: {exc}"], "site_json_bytes": size_bytes}

    errors.extend(validate_release_manifest(manifest))
    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "site_json_bytes": size_bytes,
        "permissions": list(manifest.get("permissions") or []),
        "platform_scopes": [
            x.get("scope") for x in (manifest.get("platform_scopes") or []) if isinstance(x, dict)
        ],
        "api_count": len(manifest.get("api") or []),
    }


def verify_live_headers_and_permissions(
    *,
    permissions_policy: str | None = None,
    site_permissions_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []

    if permissions_policy is not None:
        pp = str(permissions_policy).strip()
        low = pp.lower()
        if "microphone=()" in low:
            errors.append(f"Permissions-Policy 封禁了麦克风 (microphone=()): {pp}")
        if "microphone=(self)" not in low:
            errors.append(f"Permissions-Policy 未放行 microphone=(self): {pp}")

    approved_map: dict[str, bool] = {}
    if site_permissions_payload is not None:
        items = site_permissions_payload.get("permissions")
        if not isinstance(items, list):
            errors.append("site_permissions_view 返回格式异常：缺少 permissions 列表")
        else:
            for item in items:
                if isinstance(item, dict) and item.get("permission"):
                    approved_map[str(item["permission"])] = bool(item.get("approved"))
            missing = [p for p in REQUIRED_PERMISSIONS if p not in approved_map]
            unapproved = [p for p in REQUIRED_PERMISSIONS if p in approved_map and not approved_map[p]]
            if missing:
                errors.append(f"site_permissions_view 缺失权限声明: {missing}")
            if unapproved:
                errors.append(f"site_permissions_view 存在未批准权限: {unapproved}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "approved_permissions": sorted(k for k, v in approved_map.items() if v),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Verify kids-island release zip and/or live permissions & headers")
    p.add_argument("--zip", dest="zip_path", default=None, help="Path to built site.zip")
    p.add_argument("--permissions-policy", default=None, help="HTTP Permissions-Policy response header value")
    p.add_argument("--permissions-json", default=None, help="Path to JSON file from site_permissions_view")
    args = p.parse_args()

    if not args.zip_path and args.permissions_policy is None and not args.permissions_json:
        p.error("至少需要提供 --zip、--permissions-policy 或 --permissions-json 之一")

    all_errors: list[str] = []
    summary: dict[str, Any] = {}

    if args.zip_path:
        zrep = verify_zip_bundle(Path(args.zip_path))
        summary["zip"] = zrep
        all_errors.extend(zrep["errors"])

    if args.permissions_policy is not None or args.permissions_json:
        payload = None
        if args.permissions_json:
            payload = json.loads(Path(args.permissions_json).read_text("utf-8"))
        lrep = verify_live_headers_and_permissions(
            permissions_policy=args.permissions_policy,
            site_permissions_payload=payload,
        )
        summary["live"] = lrep
        all_errors.extend(lrep["errors"])

    summary["ok"] = len(all_errors) == 0
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
