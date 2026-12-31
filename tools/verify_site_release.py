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
    REQUIRED_PLATFORM_SCOPES,
    validate_release_manifest,
)

# 严禁进入发布包 site.json api[]（后端 HTTP/SSE 慢队列）的已摘除或纯前端直连动作（目标 #1088）
FORBIDDEN_PROXY_SLOW_APIS: tuple[str, ...] = (
    "frontend_eval",
    "get_frontend_eval",
    "stage_eval",
    "get_stage_actions",
    "read_aloud",
    "stage.act",
    "stage_act",
    "voice_answer",
    "voice_interact",
)

# 高频前台交互动作：应走直连前端 SDK action；若仍挂后端慢 SSE 路径则默认告警、--strict-proxy 下直接阻断
HIGH_FREQ_FRONTEND_SSE_APIS: dict[str, str] = {
    "click_stage_action": "/api/agent/stage/interact",
}

ALLOWED_HTTP_METHODS: frozenset[str] = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})


def verify_site_proxy_contract(
    manifest: dict[str, Any],
    *,
    strict_proxy: bool = False,
) -> dict[str, Any]:
    """发布前站点代理通道契约校验（目标 #1088）。

    检查项：
    1. 权限含 `site_agent:control`，且 `site_agent.sandbox_policy == "allow-scripts-only"`；
    2. `agent.system_prompt` 与 `site_agent.system_prompt` 一致且保留 `stage_eval` 直连引导；
    3. `api[]` 无重复 name、method 合法、path 以 `/api/` 开头且不含路径参数；
    4. 硬拦截纯前端/已废弃后端队列动作（`FORBIDDEN_PROXY_SLOW_APIS`）进入 `api[]`；
    5. 检测高频前台交互动作（如 `click_stage_action`）误挂慢 SSE 队列（默认记录 warnings，
       `strict_proxy=True` 时升级为硬错误阻断）。
    """
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(manifest, dict):
        return {"ok": False, "errors": ["manifest 必须是 JSON 对象"], "warnings": [], "slow_sse_apis": []}

    perms = set(manifest.get("permissions") or [])
    if "site_agent:control" not in perms:
        errors.append("代理契约失败：permissions 缺失 site_agent:control")

    site_agent = manifest.get("site_agent")
    if isinstance(site_agent, dict):
        sb_policy = site_agent.get("sandbox_policy")
        if sb_policy != "allow-scripts-only":
            errors.append(
                f"代理契约失败：site_agent.sandbox_policy 必须为 'allow-scripts-only'，实际={sb_policy!r}"
            )

    agent = manifest.get("agent")
    if isinstance(agent, dict) and isinstance(site_agent, dict):
        ap = str(agent.get("system_prompt") or "").strip()
        sp = str(site_agent.get("system_prompt") or "").strip()
        if ap and sp and ap != sp:
            errors.append("代理契约失败：agent.system_prompt 与 site_agent.system_prompt 内容不一致（配置漂移）")
        if ap and "stage_eval" not in ap:
            errors.append("代理契约失败：system_prompt 缺失 stage_eval 直连沙箱协议指引")

    apis = manifest.get("api")
    slow_sse_apis: list[str] = []
    if isinstance(apis, list):
        seen: set[str] = set()
        for idx, item in enumerate(apis):
            if not isinstance(item, dict):
                errors.append(f"代理契约失败：api[{idx}] 不是对象")
                continue
            name = str(item.get("name") or "").strip()
            method = str(item.get("method") or "").strip().upper()
            path = str(item.get("path") or "").strip()
            if not name:
                errors.append(f"代理契约失败：api[{idx}] 缺失 name")
                continue
            if name in seen:
                errors.append(f"代理契约失败：api[] 存在重复接口名 {name!r}")
            seen.add(name)
            if method not in ALLOWED_HTTP_METHODS:
                errors.append(f"代理契约失败：api `{name}` 非法 method={method!r}")
            if not path.startswith("/api/") or "{" in path or "}" in path:
                errors.append(f"代理契约失败：api `{name}` 非法 path={path!r}")
            if name in FORBIDDEN_PROXY_SLOW_APIS:
                errors.append(
                    f"代理契约失败：纯前端/已废弃动作 `{name}` 严禁注册在 site.json api[] 走后端慢队列（path={path!r}）"
                )
            slow_path = HIGH_FREQ_FRONTEND_SSE_APIS.get(name)
            if slow_path and path == slow_path:
                slow_sse_apis.append(name)
                msg = (
                    f"高频前台交互动作 `{name}` 仍挂在后端慢 SSE 路径 `{slow_path}`，"
                    "存在 1500-3000ms 超时风险（应改直连前端 SDK action）"
                )
                if strict_proxy:
                    errors.append(f"代理契约失败（strict-proxy）：{msg}")
                else:
                    warnings.append(msg)

    return {
        "ok": len(errors) == 0,
        "strict_proxy": bool(strict_proxy),
        "errors": errors,
        "warnings": warnings,
        "slow_sse_apis": slow_sse_apis,
    }


def verify_zip_bundle(zip_path: Path, *, strict_proxy: bool = False) -> dict[str, Any]:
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
    proxy_rep = verify_site_proxy_contract(manifest, strict_proxy=strict_proxy)
    errors.extend(proxy_rep["errors"])
    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": list(proxy_rep["warnings"]),
        "proxy_contract": proxy_rep,
        "site_json_bytes": size_bytes,
        "permissions": list(manifest.get("permissions") or []),
        "platform_scopes": [
            x.get("scope") for x in (manifest.get("platform_scopes") or []) if isinstance(x, dict)
        ],
        "api_count": len(manifest.get("api") or []),
        "system_prompt_length": len(str((manifest.get("agent") or {}).get("system_prompt") or "")),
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


def verify_live_site_snapshot(
    site_payload: dict[str, Any],
    *,
    scopes_payload: dict[str, Any] | None = None,
    anon_http_status: int | None = None,
) -> dict[str, Any]:
    """线上完整只读快照硬守卫（目标 #878）：校验权限、platform_scopes、agent、防丢权、私有态与匿名 302。"""
    errors: list[str] = []
    if not isinstance(site_payload, dict):
        return {"ok": False, "errors": ["get_site 返回必须为 JSON 对象"]}

    if site_payload.get("status") != "active":
        errors.append(f"站点 status 必须为 active，实际={site_payload.get('status')!r}")
    if site_payload.get("permanent") is not True:
        errors.append(f"正式站 permanent 必须为 true，实际={site_payload.get('permanent')!r}")
    if site_payload.get("tier") != "private":
        errors.append(f"正式站 tier 必须保持 private，实际={site_payload.get('tier')!r}")
    if site_payload.get("paused") is True or site_payload.get("taken_down") is True:
        errors.append("正式站处于 paused 或 taken_down 异常态")
    if site_payload.get("staged_version") is not None:
        errors.append(f"存在未清理的 staged_version={site_payload.get('staged_version')!r}")
    if site_payload.get("runtime_status") != "running" or site_payload.get("runtime_error"):
        errors.append(
            f"后端运行态异常：runtime_status={site_payload.get('runtime_status')!r}, "
            f"runtime_error={site_payload.get('runtime_error')!r}"
        )
    if site_payload.get("approved") is not True or (site_payload.get("pending_approval") or []):
        errors.append(
            f"存在未审批项：approved={site_payload.get('approved')!r}, "
            f"pending_approval={site_payload.get('pending_approval')!r}"
        )

    perms = set(site_payload.get("permissions") or [])
    approved_perms = set(site_payload.get("approved_permissions") or [])
    missing_perms = [p for p in REQUIRED_PERMISSIONS if p not in perms]
    unapproved_perms = [p for p in REQUIRED_PERMISSIONS if p not in approved_perms]
    if missing_perms:
        errors.append(f"线上 permissions 缺失: {missing_perms}")
    if unapproved_perms:
        errors.append(f"线上 approved_permissions 缺失: {unapproved_perms}")

    scopes = set(site_payload.get("platform_scopes") or [])
    approved_scopes = set(site_payload.get("approved_platform_scopes") or [])
    missing_scopes = [s for s in REQUIRED_PLATFORM_SCOPES if s not in scopes]
    unapproved_scopes = [s for s in REQUIRED_PLATFORM_SCOPES if s not in approved_scopes]
    if missing_scopes:
        errors.append(f"线上 platform_scopes 缺失: {missing_scopes}")
    if unapproved_scopes:
        errors.append(f"线上 approved_platform_scopes 缺失: {unapproved_scopes}")

    if site_payload.get("has_agent") is not True:
        errors.append("线上 has_agent 必须为 true")
    agent = site_payload.get("agent")
    if not isinstance(agent, dict):
        errors.append("线上 agent 摘要缺失")
    else:
        if agent.get("enabled") is not True:
            errors.append("线上 agent.enabled 必须为 true")
        if agent.get("voice_default_on") is not True:
            errors.append("线上 agent.voice_default_on 必须为 true")
        plen = agent.get("system_prompt_length")
        if not isinstance(plen, int) or plen <= 0 or plen > 4000:
            errors.append(f"线上 agent.system_prompt_length 异常: {plen!r}（需 1..4000）")

    for field in ("warnings", "dropped_permissions", "dropped_platform_scopes"):
        val = site_payload.get(field) or []
        if val:
            errors.append(f"线上存在防丢权告警 {field}={val!r}")
    if site_payload.get("dropped_agent") is True:
        errors.append("线上存在防丢权告警 dropped_agent=True")

    env = (site_payload.get("backend") or {}).get("env") or {}
    if env.get("KIDS_DB") != "/data/kids.db":
        errors.append(f"线上 backend.env.KIDS_DB 必须为 /data/kids.db，实际={env.get('KIDS_DB')!r}")
    if str(env.get("KIDS_ALLOW_LOCAL_OWNER")) != "0":
        errors.append(
            f"线上 backend.env.KIDS_ALLOW_LOCAL_OWNER 必须为 '0'，实际={env.get('KIDS_ALLOW_LOCAL_OWNER')!r}"
        )

    if scopes_payload is not None:
        s_items = scopes_payload.get("scopes") if isinstance(scopes_payload, dict) else None
        if not isinstance(s_items, list):
            errors.append("my_scopes 返回格式异常：缺少 scopes 列表")
        else:
            s_map = {str(it.get("scope")): it for it in s_items if isinstance(it, dict) and it.get("scope")}
            for req_scope in REQUIRED_PLATFORM_SCOPES:
                it = s_map.get(req_scope)
                if not it:
                    errors.append(f"my_scopes 缺失 scope: {req_scope}")
                else:
                    if it.get("approved") is not True:
                        errors.append(f"my_scopes 未经管理员批准: {req_scope}")
                    if it.get("granted") is not True:
                        errors.append(f"my_scopes 未经属主授权 (granted!=true): {req_scope}")

    if anon_http_status is not None and int(anon_http_status) != 302:
        errors.append(f"私有站匿名访问必须返回 HTTP 302 重定向登录，实际={anon_http_status}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "version": site_payload.get("version"),
        "tier": site_payload.get("tier"),
        "approved_permissions": sorted(approved_perms),
        "approved_platform_scopes": sorted(approved_scopes),
        "has_agent": bool(site_payload.get("has_agent")),
        "anon_http_status": anon_http_status,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Verify kids-island release zip and/or live permissions, scopes & headers")
    p.add_argument("--zip", dest="zip_path", default=None, help="Path to built site.zip")
    p.add_argument(
        "--strict-proxy",
        action="store_true",
        help="Strict proxy contract mode: block high-frequency frontend actions routed via backend SSE queue",
    )
    p.add_argument("--permissions-policy", default=None, help="HTTP Permissions-Policy response header value")
    p.add_argument("--permissions-json", default=None, help="Path to JSON file from site_permissions_view")
    p.add_argument("--site-json", default=None, help="Path to JSON file from get_site")
    p.add_argument("--scopes-json", default=None, help="Path to JSON file from my_scopes")
    p.add_argument("--anon-http-status", type=int, default=None, help="Anonymous GET HTTP status (must be 302)")
    args = p.parse_args()

    if (
        not args.zip_path
        and args.permissions_policy is None
        and not args.permissions_json
        and not args.site_json
    ):
        p.error("至少需要提供 --zip、--permissions-policy、--permissions-json 或 --site-json 之一")

    all_errors: list[str] = []
    summary: dict[str, Any] = {}

    if args.zip_path:
        zrep = verify_zip_bundle(Path(args.zip_path), strict_proxy=args.strict_proxy)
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

    if args.site_json:
        site_doc = json.loads(Path(args.site_json).read_text("utf-8"))
        scopes_doc = json.loads(Path(args.scopes_json).read_text("utf-8")) if args.scopes_json else None
        srep = verify_live_site_snapshot(
            site_doc,
            scopes_payload=scopes_doc,
            anon_http_status=args.anon_http_status,
        )
        summary["site_snapshot"] = srep
        all_errors.extend(srep["errors"])

    summary["ok"] = len(all_errors) == 0
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
